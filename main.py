#!/usr/bin/env python3
"""
Caspian Assistant — A local macOS AI assistant.

Usage:
    python main.py           # Voice mode (mic + speaker)
    python main.py --text    # Text mode  (type commands in terminal)
"""

import datetime
import fcntl
import os
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from dotenv import load_dotenv

# Load configuration before importing modules that read environment variables.
load_dotenv()

if TYPE_CHECKING:
    from core.brain import CaspianBrain

from core.audio_io import (
    VoiceInputError,
    _play_chime,
    listen,
    list_microphones,
    listen_push_to_talk,
    speak,
    test_microphone,
)
from core.actions import run_system_action
from core.wake_word import wait_for_wake_word


def _time_greeting() -> str:
    """Returns a time-of-day greeting like 'Good morning'."""
    hour = datetime.datetime.now().hour
    if hour < 12:
        return "Good morning"
    elif hour < 17:
        return "Good afternoon"
    elif hour < 21:
        return "Good evening"
    else:
        return "Good evening"


@dataclass
class AssistantSession:
    pending_confirmation: tuple[str, dict] | None = None


def handle_input(
    brain: "CaspianBrain",
    user_input: str,
    session: AssistantSession | None = None,
) -> bool:
    """
    Process a single user input through the brain and action system.
    Returns False if the user wants to exit, True otherwise.
    """
    if not user_input:
        return True

    if session and session.pending_confirmation:
        confirmation = user_input.lower().strip().strip(".!?")
        if confirmation in {"yes", "yes please", "confirm", "do it"}:
            action_name, action_args = session.pending_confirmation
            session.pending_confirmation = None
            action_result = run_system_action(action_name, action_args)
            brain.report_action_result(action_name, action_result)
            speak(action_result)
            return True
        if confirmation in {"no", "no thanks", "cancel", "don't"}:
            action_name, _ = session.pending_confirmation
            session.pending_confirmation = None
            brain.report_action_result(
                action_name, "Action cancelled by the user; no changes were made."
            )
            speak("Okay, I won't empty the Trash.")
            return True
        action_name, _ = session.pending_confirmation
        session.pending_confirmation = None
        brain.report_action_result(
            action_name, "Action cancelled because confirmation was not given."
        )

    # Exit commands
    exit_words = {"sleep", "exit", "quit", "goodbye", "shut down", "power down"}
    if user_input.lower().strip().strip(".!?") in exit_words:
        speak("Powering down. Goodbye.")
        return False

    # Think
    intention = brain.think(user_input)

    if intention.get("type") == "action":
        action_name = intention.get("action_name", "")
        action_args = intention.get("action_args", {})

        if action_name == "empty_trash":
            if session is None:
                brain.report_action_result(
                    action_name,
                    "Action was not run because it requires user confirmation.",
                )
                speak("I need a yes-or-no confirmation before emptying the Trash.")
            else:
                session.pending_confirmation = (action_name, action_args)
                speak(
                    "Emptying the Trash permanently deletes its contents. "
                    "Say yes to confirm or no to cancel."
                )
            return True

        # Execute the action
        try:
            action_result = run_system_action(action_name, action_args)
        except (TypeError, ValueError, OSError) as error:
            print(f"\033[91mAction {action_name!r} failed: {error}\033[0m")
            action_result = f"I couldn't complete that action: {error}"

        brain.report_action_result(action_name, action_result)
        speak(action_result)
    else:
        speak(intention.get("response", "I'm not sure what to say."))

    return True


def run_voice_mode(brain: "CaspianBrain"):
    """Main loop for voice control using the push-to-talk shortcut."""
    session = AssistantSession()
    greeting = _time_greeting()
    speak(f"{greeting}. Caspian is online and ready.")

    while True:
        try:
            user_input = listen_push_to_talk()

            if not user_input:
                if session.pending_confirmation:
                    speak("I didn't catch that. Say yes to confirm or no to cancel.")
                else:
                    speak("I didn't catch that. Hold Control, Option, and Space to try again.")
                continue

            if not handle_input(brain, user_input, session):
                break

        except KeyboardInterrupt:
            print()
            speak("Shutting down. See you later.")
            break
        except VoiceInputError as e:
            print(f"\033[91mVoice input error: {e}\033[0m")
            speak(
                "I can't use voice input right now. Check keyboard and microphone "
                "permissions, the selected input, and your internet connection."
            )
            break


_WAKE_COMMAND_CALIBRATION_SECONDS = 0.3
_VOICE_RETRY_SECONDS = 5.0


def run_wake_word_mode(brain: "CaspianBrain"):
    """Siri-style loop: wait for 'Hey Caspian', chime, then capture a command."""
    session = AssistantSession()
    greeting = _time_greeting()
    speak(f"{greeting}. Caspian is online. Say Hey Caspian to talk.")

    while True:
        try:
            print("\033[90mWaiting for wake word 'Hey Caspian'...\033[0m")
            wait_for_wake_word()
            _play_chime()
            user_input = listen(
                calibration_seconds=_WAKE_COMMAND_CALIBRATION_SECONDS
            )

            if not user_input:
                if session.pending_confirmation:
                    speak("I didn't catch that. Say yes to confirm or no to cancel.")
                else:
                    speak("I didn't catch that. Say Hey Caspian and try again.")
                continue

            if not handle_input(brain, user_input, session):
                break
        except KeyboardInterrupt:
            print()
            speak("Shutting down. See you later.")
            break
        except VoiceInputError as e:
            print(f"\033[91mVoice input error: {e}\033[0m")
            time.sleep(_VOICE_RETRY_SECONDS)
        except Exception as e:
            print(f"\033[91mUnexpected voice error: {e}\033[0m")
            time.sleep(_VOICE_RETRY_SECONDS)


def run_text_mode(brain: "CaspianBrain"):
    """Main loop for text-based mode (useful for testing without a mic)."""
    session = AssistantSession()
    greeting = _time_greeting()
    speak(f"{greeting}. Caspian is online in text mode.")

    while True:
        try:
            user_input = input("\033[94mYou: \033[0m").strip()

            if not handle_input(brain, user_input, session):
                break

        except (KeyboardInterrupt, EOFError):
            print()
            speak("Shutting down. See you later.")
            break


def _acquire_instance_lock(lock_path: str | os.PathLike | None = None):
    """Hold an exclusive lock so only one Caspian voice process runs at once."""
    path = (
        Path(lock_path)
        if lock_path is not None
        else Path(tempfile.gettempdir()) / "caspian-assistant.lock"
    )
    handle = open(path, "w")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def main():
    if "--list-mics" in sys.argv:
        for index, name in list_microphones():
            print(f"{index}: {name}")
        return

    if "--test-mic" in sys.argv:
        try:
            result = test_microphone()
        except VoiceInputError as error:
            print(f"\033[91mMicrophone test failed: {error}\033[0m")
            raise SystemExit(1) from error
        print(f"Microphone test result: {result}")
        return

    instance_lock = _acquire_instance_lock()
    if instance_lock is None:
        print("Caspian is already running in the background.")
        return

    print(
        "\n"
        "\033[96m"
        "╔══════════════════════════════════════════╗\n"
        "║         C A S P I A N   A . I .          ║\n"
        "║       Local macOS AI Assistant           ║\n"
        "╚══════════════════════════════════════════╝"
        "\033[0m\n"
    )

    from core.brain import CaspianBrain

    brain = CaspianBrain()

    text_mode = "--text" in sys.argv

    voice_mode = os.getenv("CASPIAN_VOICE_MODE", "ptt").strip().lower()
    if text_mode:
        print("\033[93mMode: Text (type your commands below)\033[0m\n")
        run_text_mode(brain)
    elif "--wake" in sys.argv:
        print("\033[93mMode: Voice wake word (say 'Hey Caspian' to talk)\033[0m\n")
        run_wake_word_mode(brain)
    elif "--ptt" in sys.argv or voice_mode == "ptt":
        print("\033[93mMode: Voice push-to-talk (hold Control+Option+Space)\033[0m\n")
        run_voice_mode(brain)
    else:
        print("\033[93mMode: Voice wake word (say 'Hey Caspian' to talk)\033[0m\n")
        run_wake_word_mode(brain)


if __name__ == "__main__":
    main()
