import os
import subprocess
import datetime
import webbrowser
import urllib.parse
import re

import psutil


# ---------------------------------------------------------------------------
# App control
# ---------------------------------------------------------------------------

def open_app(app_name: str) -> str:
    """Opens a macOS application by name."""
    try:
        result = subprocess.run(
            ["open", "-a", app_name],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            return f"Opening {app_name}."
        else:
            return f"Sorry, I couldn't find an application called {app_name}."
    except Exception as e:
        return f"Sorry, I couldn't open {app_name}. Error: {e}"


# ---------------------------------------------------------------------------
# Date & time
# ---------------------------------------------------------------------------

def get_time() -> str:
    """Returns the current time."""
    now = datetime.datetime.now()
    return f"The current time is {now.strftime('%I:%M %p')}."


def get_date() -> str:
    """Returns the current date."""
    now = datetime.datetime.now()
    return f"Today is {now.strftime('%A, %B %d, %Y')}."


# ---------------------------------------------------------------------------
# Volume
# ---------------------------------------------------------------------------

def set_volume(level: int) -> str:
    """Sets the system volume to *level* (0–100)."""
    parsed_level = _percentage_level(level)
    if parsed_level is None:
        return "Volume must be a whole number."
    level = parsed_level
    try:
        result = subprocess.run(
            ["osascript", "-e", f"set volume output volume {level}"],
            capture_output=True,
        )
        if result.returncode != 0:
            return "Couldn't set the volume."
        return f"Volume set to {level}%."
    except Exception as e:
        return f"Couldn't set the volume. Error: {e}"


# ---------------------------------------------------------------------------
# Battery
# ---------------------------------------------------------------------------

def get_battery() -> str:
    """Returns current battery percentage and charging status."""
    battery = psutil.sensors_battery()
    if battery is None:
        return "I couldn't detect a battery. You might be on a desktop Mac."
    percent = round(battery.percent)
    status = "charging" if battery.power_plugged else "on battery"
    return f"Battery is at {percent}%, currently {status}."


# ---------------------------------------------------------------------------
# Screenshot
# ---------------------------------------------------------------------------

def take_screenshot() -> str:
    """Captures the screen and saves it to the Desktop."""
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    desktop = os.path.expanduser("~/Desktop")
    filepath = os.path.join(desktop, f"caspian_screenshot_{timestamp}.png")
    try:
        result = subprocess.run(["screencapture", filepath], capture_output=True)
        if result.returncode != 0:
            return "Couldn't take the screenshot."
        return f"Screenshot saved to your Desktop as caspian_screenshot_{timestamp}.png."
    except Exception as e:
        return f"Couldn't take a screenshot. Error: {e}"


# ---------------------------------------------------------------------------
# Web search
# ---------------------------------------------------------------------------

def search_web(query: str) -> str:
    """Opens a Google search for *query* in the default browser."""
    query = query.strip()
    if not query:
        return "Please provide a search query."
    encoded = urllib.parse.quote_plus(query)
    url = f"https://www.google.com/search?q={encoded}"
    try:
        if not webbrowser.open(url):
            return "Couldn't open a browser for the web search."
    except (OSError, webbrowser.Error) as error:
        return f"Couldn't open a browser for the web search: {error}"
    return f"Searching the web for '{query}'."


# ---------------------------------------------------------------------------
# Brightness
# ---------------------------------------------------------------------------

def set_brightness(level: int) -> str:
    """Sets the display brightness (0–100) via AppleScript."""
    parsed_level = _percentage_level(level)
    if parsed_level is None:
        return "Brightness must be a whole number."
    level = parsed_level
    value = round(level / 100, 2)
    try:
        result = subprocess.run(
            ["brightness", str(value)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return "Couldn't set brightness because the brightness utility is not available."
        return f"Brightness set to {level}%."
    except Exception as e:
        return f"Couldn't adjust the brightness. Error: {e}"


def _percentage_level(level: int | str) -> int | None:
    if isinstance(level, bool):
        return None
    if isinstance(level, int):
        value = level
    elif isinstance(level, str) and re.fullmatch(r"[+-]?\d+", level.strip()):
        value = int(level)
    else:
        return None
    return max(0, min(100, value))


# ---------------------------------------------------------------------------
# Lock screen
# ---------------------------------------------------------------------------

def lock_screen() -> str:
    """Locks the Mac immediately."""
    try:
        result = subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to keystroke "q" using {control down, command down}'],
            capture_output=True,
        )
        if result.returncode != 0:
            return "Couldn't lock the screen. Check macOS Accessibility permissions."
        return "Locking the screen now."
    except Exception as e:
        return f"Couldn't lock the screen. Error: {e}"


# ---------------------------------------------------------------------------
# Empty Trash
# ---------------------------------------------------------------------------

def empty_trash() -> str:
    """Empties the Trash via AppleScript."""
    try:
        result = subprocess.run(
            ["osascript", "-e",
             'tell application "Finder" to empty trash'],
            capture_output=True,
        )
        if result.returncode != 0:
            return "Couldn't empty the trash."
        return "Trash has been emptied."
    except Exception as e:
        return f"Couldn't empty the trash. Error: {e}"


# ---------------------------------------------------------------------------
# Dark mode
# ---------------------------------------------------------------------------

def toggle_dark_mode() -> str:
    """Toggles between light and dark mode on macOS."""
    try:
        result = subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to tell appearance preferences to set dark mode to not dark mode'],
            capture_output=True,
        )
        if result.returncode != 0:
            return "Couldn't toggle dark mode. Check macOS Automation permissions."
        return "Dark mode toggled."
    except Exception as e:
        return f"Couldn't toggle dark mode. Error: {e}"


# ---------------------------------------------------------------------------
# System stats
# ---------------------------------------------------------------------------

def get_system_stats() -> str:
    """Returns CPU usage, memory usage, and available disk space."""
    cpu = psutil.cpu_percent(interval=1)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    return (
        f"CPU usage is {cpu}%. "
        f"Memory: {mem.percent}% used out of "
        f"{round(mem.total / (1024 ** 3), 1)} GB. "
        f"Disk: {round(disk.used / (1024 ** 3), 1)} GB used out of "
        f"{round(disk.total / (1024 ** 3), 1)} GB "
        f"({disk.percent}% full)."
    )


# ---------------------------------------------------------------------------
# Action router
# ---------------------------------------------------------------------------

# Map of action names to their handler functions.
ACTION_REGISTRY = {
    "open_app": lambda args: open_app(args.get("app_name", "")),
    "get_time": lambda _args: get_time(),
    "get_date": lambda _args: get_date(),
    "set_volume": lambda args: set_volume(args.get("level", 50)),
    "get_battery": lambda _args: get_battery(),
    "take_screenshot": lambda _args: take_screenshot(),
    "search_web": lambda args: search_web(args.get("query", "")),
    "set_brightness": lambda args: set_brightness(args.get("level", 50)),
    "lock_screen": lambda _args: lock_screen(),
    "empty_trash": lambda _args: empty_trash(),
    "toggle_dark_mode": lambda _args: toggle_dark_mode(),
    "get_system_stats": lambda _args: get_system_stats(),
}


def run_system_action(action_name: str, args: dict = None) -> str:
    """Runs the system action matching *action_name*, passing *args* to it."""
    if args is None:
        args = {}
    handler = ACTION_REGISTRY.get(action_name)
    if handler:
        return handler(args)
    return f"I don't know how to do '{action_name}' yet."
