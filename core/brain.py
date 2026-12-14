import os
import json
import re
import google.generativeai as genai

# ---------------------------------------------------------------------------
# Tool declarations for Gemini function calling
# ---------------------------------------------------------------------------
# These tell Gemini what system actions Caspian can perform. When the model
# decides to use one, it returns a structured function_call rather than raw
# JSON text — much more reliable than the old prompt-hack approach.

CASPIAN_TOOLS = [
    genai.protos.Tool(
        function_declarations=[
            genai.protos.FunctionDeclaration(
                name="open_app",
                description="Opens a macOS application by name.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={
                        "app_name": genai.protos.Schema(
                            type=genai.protos.Type.STRING,
                            description="The name of the application to open (e.g. Safari, Spotify, Terminal).",
                        )
                    },
                    required=["app_name"],
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="get_time",
                description="Returns the current local time.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="get_date",
                description="Returns today's date.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="set_volume",
                description="Sets the macOS system volume to a given percentage.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={
                        "level": genai.protos.Schema(
                            type=genai.protos.Type.INTEGER,
                            description="Volume level from 0 to 100.",
                        )
                    },
                    required=["level"],
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="get_battery",
                description="Returns the current battery percentage and charging status.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="take_screenshot",
                description="Takes a screenshot and saves it to the Desktop.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="search_web",
                description="Searches the web for a given query by opening Google in the default browser.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={
                        "query": genai.protos.Schema(
                            type=genai.protos.Type.STRING,
                            description="The search query.",
                        )
                    },
                    required=["query"],
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="set_brightness",
                description="Sets the display brightness to a given percentage.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={
                        "level": genai.protos.Schema(
                            type=genai.protos.Type.INTEGER,
                            description="Brightness level from 0 to 100.",
                        )
                    },
                    required=["level"],
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="lock_screen",
                description="Locks the Mac screen immediately.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="empty_trash",
                description="Empties the macOS Trash.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="toggle_dark_mode",
                description="Toggles between light mode and dark mode on macOS.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
            genai.protos.FunctionDeclaration(
                name="get_system_stats",
                description="Returns CPU usage, memory usage, and disk usage statistics.",
                parameters=genai.protos.Schema(
                    type=genai.protos.Type.OBJECT,
                    properties={},
                ),
            ),
        ]
    )
]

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

LOCAL_COMMANDS = {
    "get_time": {"time", "what time is it", "tell me the time", "what's the time"},
    "get_date": {"date", "what's the date", "what is the date", "what's today's date"},
    "get_battery": {"battery", "battery status", "how's my battery", "how is my battery"},
    "take_screenshot": {"take a screenshot", "take screenshot", "screenshot"},
    "lock_screen": {"lock my screen", "lock the screen", "lock screen"},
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


# ---------------------------------------------------------------------------
# CaspianBrain class
# ---------------------------------------------------------------------------

class CaspianBrain:
    """Manages the Gemini model, chat session, and conversation history."""

    def __init__(self):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            print(
                "\033[93mGEMINI_API_KEY not found. "
                "Common system commands are still available locally.\033[0m"
            )
            self.model = None
            self.chat = None
            return

        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel(
            "gemini-2.0-flash",
            system_instruction=SYSTEM_PROMPT,
            tools=CASPIAN_TOOLS,
        )
        self.chat = self.model.start_chat(enable_automatic_function_calling=False)
        print("\033[92m✓ Brain online (Gemini 2.0 Flash)\033[0m")

    @property
    def is_online(self) -> bool:
        return self.model is not None

    def think(self, user_input: str) -> dict:
        """
        Send *user_input* to the model and return a structured response.

        Returns a dict with:
            type        – "chat" or "action"
            response    – text the assistant wants to say
            action_name – function name (if type == "action")
            action_args – dict of args  (if type == "action")
        """
        if not self.is_online:
            local_intention = _local_intention(user_input)
            if local_intention is not None:
                return local_intention
            return {
                "type": "chat",
                "response": "Gemini is unavailable, so I can only handle common system commands. "
                            "Set GEMINI_API_KEY in your .env file to enable general conversation.",
            }

        try:
            response = self.chat.send_message(user_input)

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
            part = parts[0]

            if hasattr(part, "function_call") and part.function_call.name:
                fc = part.function_call
                args = dict(fc.args) if fc.args else {}
                return {
                    "type": "action",
                    "action_name": fc.name,
                    "action_args": args,
                    "response": "",  # will be filled after execution
                }
            else:
                text = getattr(part, "text", "").strip()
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
        if not self.is_online:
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
                )
            )
            text = getattr(response, "text", "").strip()
            return text or result
        except Exception:
            # Fallback: just return the raw result
            return result
