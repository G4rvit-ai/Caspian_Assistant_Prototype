import importlib
import json
import os
import re

from core.local_brain import (
    DEFAULT_OLLAMA_HOST,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_TIMEOUT_SECONDS,
    OLLAMA_TOOLS,
    OllamaClient,
)

# ---------------------------------------------------------------------------
# System prompt — Caspian's personality
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = (
    "You are Caspian, a highly intelligent AI assistant that operates directly "
    "on the user's macOS system. You are confident, efficient, occasionally witty, and always "
    "loyal to the user. You address the user respectfully.\n\n"
    "BEHAVIOUR RULES:\n"
    "• Keep spoken responses SHORT (1-2 sentences max) because they are read "
    "aloud via text-to-speech.\n"
    "• When the user asks you to perform a system action, use the tools "
    "available to you. Do NOT describe how to do it — just do it.\n"
    "• After executing an action, give a brief, natural confirmation.\n"
    "• If the user is just chatting, respond warmly but concisely.\n"
    "• You may add a touch of personality, but never be annoying about it.\n"
)
GEMINI_API_KEY_PLACEHOLDERS = {
    "your_api_key_here",
    "your_actual_api_key_here",
    "your_gemini_api_key",
    "<your_api_key>",
}

LOCAL_COMMANDS = {
    "get_time": {"time", "what time is it", "tell me the time", "what's the time"},
    "get_date": {"date", "what's the date", "what is the date", "what's today's date"},
    "get_battery": {"battery", "battery status", "how's my battery", "how is my battery"},
    "take_screenshot": {"take a screenshot", "take screenshot", "screenshot"},
    "lock_screen": {"lock my screen", "lock the screen", "lock screen"},
    "empty_trash": {"empty trash", "empty the trash", "empty my trash", "clear trash"},
    "toggle_dark_mode": {"toggle dark mode", "switch dark mode", "switch to dark mode"},
    "get_system_stats": {
        "system stats",
        "how's my system doing",
        "how is my system doing",
        "cpu usage",
    },
}


def _local_intention(user_input: str) -> dict | None:
    """Resolve common, unambiguous system commands without calling Gemini."""
    text = re.sub(r"[?.!,]+$", "", user_input.strip().lower())
    for action_name, phrases in LOCAL_COMMANDS.items():
        if text in phrases:
            return {
                "type": "action",
                "action_name": action_name,
                "action_args": {},
                "response": "",
            }

    match = re.fullmatch(r"(?:please\s+)?(?:open|launch|start)\s+(.+)", text)
    if match:
        return {
            "type": "action",
            "action_name": "open_app",
            "action_args": {"app_name": match.group(1).strip()},
            "response": "",
        }

    for action_name, pattern in (
        (
            "set_volume",
            r"(?:set|change|turn)?\s*(?:the\s+)?volume(?:\s+(?:up|down))?(?:\s+to)?\s+(\d{1,3})",
        ),
        ("set_brightness", r"(?:set|change)?\s*(?:the\s+)?brightness(?:\s+to)?\s+(\d{1,3})"),
    ):
        match = re.fullmatch(pattern, text)
        if match:
            return {
                "type": "action",
                "action_name": action_name,
                "action_args": {"level": int(match.group(1))},
                "response": "",
            }

    match = re.fullmatch(r"(?:search(?:\s+the\s+web)?\s+for|google)\s+(.+)", text)
    if match:
        return {
            "type": "action",
            "action_name": "search_web",
            "action_args": {"query": match.group(1).strip()},
            "response": "",
        }

    return None


def _parse_tool_arguments(arguments) -> dict:
    """Normalize tool arguments returned by Ollama (dict or JSON string)."""
    if isinstance(arguments, dict):
        return arguments
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


_THINK_BLOCK = re.compile(
    "<" + "think" + ">.*?</" + "think" + ">", flags=re.DOTALL
)


def _clean_local_text(text) -> str:
    """Remove any leaked reasoning blocks from spoken local-model text."""
    content = _THINK_BLOCK.sub("", str(text or ""))
    return content.strip()


LOCAL_MESSAGE_LIMIT = 24


# ---------------------------------------------------------------------------
# CaspianBrain class
# ---------------------------------------------------------------------------

class CaspianBrain:
    """Manages the local Ollama or Gemini model, chat session, and history."""

    def __init__(self):
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.api_key = (
            None
            if api_key.casefold() in GEMINI_API_KEY_PLACEHOLDERS
            else api_key or None
        )
        self.gemini_timeout_seconds = os.getenv(
            "CASPIAN_GEMINI_TIMEOUT_SECONDS", "30"
        ).strip()
        self.backend = (
            os.getenv("CASPIAN_BRAIN_BACKEND", "gemini").strip().lower() or "gemini"
        )
        if self.backend not in {"gemini", "local", "auto"}:
            print(
                f"\033[93mUnknown CASPIAN_BRAIN_BACKEND '{self.backend}'. "
                "Use 'gemini', 'local', or 'auto'; falling back to gemini.\033[0m"
            )
            self.backend = "gemini"
        self.ollama_host = (
            os.getenv("CASPIAN_OLLAMA_HOST", DEFAULT_OLLAMA_HOST).strip()
            or DEFAULT_OLLAMA_HOST
        )
        self.ollama_model = (
            os.getenv("CASPIAN_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL).strip()
            or DEFAULT_OLLAMA_MODEL
        )
        self.ollama_timeout_seconds = os.getenv(
            "CASPIAN_OLLAMA_TIMEOUT_SECONDS", DEFAULT_OLLAMA_TIMEOUT_SECONDS
        ).strip()
        self.model = None
        self.chat = None
        self.genai = None
        self.local_client = None
        self.local_messages = []
        self._gemini_initialization_attempted = False
        self._local_initialization_attempted = False
        self._active_backend = None
        self._pending_action = None

        if self.backend == "gemini":
            if not self.api_key:
                print(
                    "\033[93mGEMINI_API_KEY is missing or still a template placeholder. "
                    "Common system commands are still available locally.\033[0m"
                )
            else:
                print("Gemini is configured and will load when needed.")
        elif self.backend == "local":
            print(
                f"Local model '{self.ollama_model}' via Ollama is configured "
                "and will load when needed."
            )
        else:
            print(
                f"Local model '{self.ollama_model}' via Ollama is preferred; "
                "Gemini is used only if Ollama is unavailable."
            )

    def _initialize_local(self) -> bool:
        if self.local_client is not None:
            return True
        if self._local_initialization_attempted:
            return False

        self._local_initialization_attempted = True
        try:
            timeout = float(self.ollama_timeout_seconds)
            if not 1 <= timeout <= 300:
                raise ValueError(
                    "CASPIAN_OLLAMA_TIMEOUT_SECONDS must be between 1 and 300."
                )
            client = OllamaClient(
                self.ollama_host, self.ollama_model, timeout
            )
            models = client.list_models()
        except Exception as error:
            print(
                f"\033[93mLocal model could not initialize: {str(error).rstrip('. ')}. "
                "Common system commands remain available locally.\033[0m"
            )
            return False

        model_installed = any(
            name == self.ollama_model
            or name.split(":", 1)[0] == self.ollama_model
            for name in models
        )
        if not model_installed:
            print(
                f"\033[93mOllama model '{self.ollama_model}' is not installed. "
                f"Run: ollama pull {self.ollama_model}\033[0m"
            )
            return False

        self.local_client = client
        print(f"\033[92m✓ Brain online (local Ollama · {self.ollama_model})\033[0m")
        return True

    def _initialize_gemini(self) -> bool:
        if self.model is not None and self.chat is not None:
            return True
        if not self.api_key or self._gemini_initialization_attempted:
            return False

        self._gemini_initialization_attempted = True
        try:
            timeout = float(self.gemini_timeout_seconds)
            if not 1 <= timeout <= 120:
                raise ValueError(
                    "CASPIAN_GEMINI_TIMEOUT_SECONDS must be between 1 and 120."
                )
            genai = importlib.import_module("google.generativeai")
            tools = importlib.import_module("core.gemini_tools").CASPIAN_TOOLS
            genai.configure(api_key=self.api_key)
            model = genai.GenerativeModel(
                "gemini-2.0-flash",
                system_instruction=SYSTEM_PROMPT,
                tools=tools,
            )
            chat = model.start_chat(enable_automatic_function_calling=False)
        except Exception as error:
            print(
                f"\033[93mGemini could not initialize: {str(error).rstrip('. ')}. "
                "Common system commands remain available locally.\033[0m"
            )
            return False

        self.genai = genai
        self.model = model
        self.chat = chat
        self._active_backend = "gemini"
        print("\033[92m✓ Brain online (Gemini 2.0 Flash)\033[0m")
        return True

    @property
    def is_online(self) -> bool:
        return self.model is not None or self.local_client is not None

    def _trim_local_messages(self) -> None:
        """Keep recent turns and always start history with a user message."""
        while len(self.local_messages) > LOCAL_MESSAGE_LIMIT:
            self.local_messages.pop(0)
        while self.local_messages and self.local_messages[0].get("role") != "user":
            self.local_messages.pop(0)

    def _think_local(self, user_input: str) -> dict:
        self.local_messages.append({"role": "user", "content": user_input})
        try:
            message = self.local_client.chat(
                [{"role": "system", "content": SYSTEM_PROMPT}, *self.local_messages],
                tools=OLLAMA_TOOLS,
            )
        except Exception as error:
            self.local_messages.pop()
            print(f"\033[91mLocal brain error: {error}\033[0m")
            return {
                "type": "chat",
                "response": "The local model had a brief interruption. Could you try again?",
            }

        tool_calls = message.get("tool_calls") or []
        for tool_call in tool_calls:
            function = tool_call.get("function") or {}
            action_name = str(function.get("name") or "").strip()
            if not action_name:
                continue
            self.local_messages.append(
                {
                    "role": "assistant",
                    "content": message.get("content", ""),
                    "tool_calls": [tool_call],
                }
            )
            self._trim_local_messages()
            self._pending_action = action_name
            self._active_backend = "local"
            return {
                "type": "action",
                "action_name": action_name,
                "action_args": _parse_tool_arguments(function.get("arguments")),
                "response": "",
            }

        content = _clean_local_text(message.get("content", ""))
        self.local_messages.append({"role": "assistant", "content": content})
        self._trim_local_messages()
        self._active_backend = "local"
        return {
            "type": "chat",
            "response": content or "I'm not sure what to say.",
        }

    def _report_local_action_result(self, action_name: str, result: str) -> str:
        self.local_messages.append(
            {"role": "tool", "tool_name": action_name, "content": result}
        )
        self._trim_local_messages()
        try:
            message = self.local_client.chat(
                [{"role": "system", "content": SYSTEM_PROMPT}, *self.local_messages],
                tools=OLLAMA_TOOLS,
            )
        except Exception as error:
            print(
                f"\033[93mCould not return the action result to the local model: {error}\033[0m"
            )
            self.local_messages = []
            return result

        content = _clean_local_text(message.get("content", ""))
        if content:
            self.local_messages.append({"role": "assistant", "content": content})
            self._trim_local_messages()
            return content
        return result

    def think(self, user_input: str) -> dict:
        """
        Send *user_input* to the model and return a structured response.

        Returns a dict with:
            type        – "chat" or "action"
            response    – text the assistant wants to say
            action_name – function name (if type == "action")
            action_args – dict of args  (if type == "action")
        """
        local_intention = _local_intention(user_input)
        if local_intention is not None:
            return local_intention

        backend = getattr(self, "backend", "gemini")
        if backend in {"local", "auto"}:
            if self._initialize_local():
                self._active_backend = "local"
                return self._think_local(user_input)
            if backend == "local":
                return {
                    "type": "chat",
                    "response": "The local Ollama model is unavailable. Make sure Ollama is "
                                f"running and the '{self.ollama_model}' model is installed "
                                f"(run: ollama pull {self.ollama_model}).",
                }

        if not self._initialize_gemini():
            return {
                "type": "chat",
                "response": "Gemini is unavailable, so I can only handle common system commands. "
                            "Set GEMINI_API_KEY in your .env file to enable general conversation.",
            }

        try:
            response = self.chat.send_message(
                user_input,
                request_options={
                    "timeout": float(self.gemini_timeout_seconds)
                },
            )

            # Check if the model wants to call a function
            candidates = getattr(response, "candidates", [])
            if not candidates:
                return {
                    "type": "chat",
                    "response": "I didn't receive a response. Could you try again?",
                }

            parts = getattr(candidates[0].content, "parts", [])
            if not parts:
                return {
                    "type": "chat",
                    "response": "I didn't receive a response. Could you try again?",
                }
            for part in parts:
                function_call = getattr(part, "function_call", None)
                action_name = getattr(function_call, "name", "")
                if action_name:
                    self._pending_action = action_name
                    return {
                        "type": "action",
                        "action_name": action_name,
                        "action_args": (
                            dict(function_call.args) if function_call.args else {}
                        ),
                        "response": "",
                    }

            text = next(
                (getattr(part, "text", "").strip() for part in parts
                 if getattr(part, "text", "").strip()),
                "",
            )
            return {
                "type": "chat",
                "response": text or "I'm not sure what to say.",
            }

        except Exception as e:
            print(f"\033[91mBrain error: {e}\033[0m")
            return {
                "type": "chat",
                "response": "I had a brief interruption. Could you say that again?",
            }

    def report_action_result(self, action_name: str, result: str) -> str:
        """
        Feed the result of a function call back to the model so it can
        generate a natural-language confirmation to speak aloud.
        """
        if getattr(self, "_pending_action", None) != action_name:
            return result
        if (
            getattr(self, "_active_backend", None) == "local"
            and self.local_client is not None
        ):
            try:
                return self._report_local_action_result(action_name, result)
            finally:
                self._pending_action = None

        genai = self.genai
        if not self.is_online or genai is None:
            return result

        try:
            response = self.chat.send_message(
                genai.protos.Content(
                    parts=[
                        genai.protos.Part(
                            function_response=genai.protos.FunctionResponse(
                                name=action_name,
                                response={"result": result},
                            )
                        )
                    ]
                ),
                request_options={
                    "timeout": float(self.gemini_timeout_seconds)
                },
            )
            text = getattr(response, "text", "").strip()
            return text or result
        except Exception as error:
            print(f"\033[93mCould not return the action result to Gemini: {error}\033[0m")
            try:
                self.chat = self.model.start_chat(
                    enable_automatic_function_calling=False
                )
            except Exception as reset_error:
                print(f"\033[91mCould not reset Gemini chat: {reset_error}\033[0m")
                self.chat = None
            return result
        finally:
            self._pending_action = None
