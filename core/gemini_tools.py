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

