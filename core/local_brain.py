"""Local Ollama chat backend for Caspian Brain.

Uses only the Python standard library so the local model can run without a
cloud API key or extra packages. Proxies are bypassed because Ollama listens
on localhost and environment proxy variables (for example on iCloud or VPN
setups) otherwise route localhost HTTP requests incorrectly.
"""

import json
import urllib.error
import urllib.request

DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"
DEFAULT_OLLAMA_TIMEOUT_SECONDS = "90"


class OllamaError(RuntimeError):
    """Raised when the local Ollama server cannot complete a request."""


def _tool(name, description, properties=None, required=None):
    parameters = {"type": "object", "properties": properties or {}}
    if required:
        parameters["required"] = list(required)
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": parameters,
        },
    }


_STRING = {"type": "string"}
_INTEGER = {"type": "integer"}

OLLAMA_TOOLS = [
    _tool(
        "open_app",
        "Opens a macOS application by name.",
        {
            "app_name": {
                **_STRING,
                "description": "The name of the application to open (e.g. Safari, Spotify, Terminal).",
            }
        },
        ["app_name"],
    ),
    _tool("get_time", "Returns the current local time."),
    _tool("get_date", "Returns today's date."),
    _tool(
        "set_volume",
        "Sets the macOS system volume to a given percentage.",
        {"level": {**_INTEGER, "description": "Volume level from 0 to 100."}},
        ["level"],
    ),
    _tool(
        "get_battery",
        "Returns the current battery percentage and charging status.",
    ),
    _tool("take_screenshot", "Takes a screenshot and saves it to the Desktop."),
    _tool(
        "search_web",
        "Searches the web for a given query by opening Google in the default browser.",
        {"query": {**_STRING, "description": "The search query."}},
        ["query"],
    ),
    _tool(
        "set_brightness",
        "Sets the display brightness to a given percentage.",
        {"level": {**_INTEGER, "description": "Brightness level from 0 to 100."}},
        ["level"],
    ),
    _tool("lock_screen", "Locks the Mac screen immediately."),
    _tool("empty_trash", "Empties the macOS Trash."),
    _tool(
        "toggle_dark_mode",
        "Toggles between light mode and dark mode on macOS.",
    ),
    _tool(
        "get_system_stats",
        "Returns CPU usage, memory usage, and disk usage statistics.",
    ),
]


class OllamaClient:
    """Minimal client for Ollama's /api/tags and /api/chat endpoints."""

    def __init__(
        self,
        host: str = DEFAULT_OLLAMA_HOST,
        model: str = DEFAULT_OLLAMA_MODEL,
        timeout_seconds: float = float(DEFAULT_OLLAMA_TIMEOUT_SECONDS),
    ):
        self.host = host.rstrip("/")
        self.model = model
        self.timeout_seconds = float(timeout_seconds)
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(self, path: str, payload: dict | None = None, timeout: float | None = None) -> dict:
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.host}{path}", data=data, headers=headers
        )
        try:
            with self._opener.open(
                request, timeout=self.timeout_seconds if timeout is None else timeout
            ) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace").strip()
            try:
                detail = json.loads(detail).get("error", detail)
            except (ValueError, AttributeError):
                pass
            raise OllamaError(f"Ollama returned {error.code}: {detail}") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise OllamaError(f"Could not reach Ollama at {self.host}: {reason}") from error

        try:
            parsed = json.loads(body)
        except ValueError as error:
            raise OllamaError("Ollama returned an invalid JSON response.") from error
        if not isinstance(parsed, dict):
            raise OllamaError("Ollama returned an unexpected response.")
        return parsed

    def list_models(self) -> list[str]:
        response = self._request("/api/tags", timeout=3.0)
        return [
            str(model.get("name", ""))
            for model in response.get("models", [])
            if isinstance(model, dict)
        ]

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        response = self._request("/api/chat", payload)
        message = response.get("message")
        if not isinstance(message, dict):
            raise OllamaError("Ollama returned a response without a message.")
        return message
