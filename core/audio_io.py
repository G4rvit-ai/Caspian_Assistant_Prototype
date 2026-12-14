import importlib
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path

import speech_recognition as sr

# Voice to use for macOS text-to-speech.
# "Samantha" is a natural-sounding female voice available on all Macs.
# You can list available voices by running: say -v '?'
VOICE = os.getenv("CASPIAN_VOICE", os.getenv("FRIDAY_VOICE", "Samantha"))
TTS_ENGINE = os.getenv("CASPIAN_TTS_ENGINE", "macos").strip().lower()
PIPER_MODEL = os.getenv("CASPIAN_PIPER_MODEL", "").strip()
MICROPHONE_DEVICE = os.getenv("CASPIAN_MIC_DEVICE", "").strip()
_piper_voice = None

# Words that trigger activation
WAKE_WORD_PATTERN = re.compile(
    r"^\s*(?:(?:hey|hi)[\s,]+)?caspian\b(?:[\s,!?;:.]+(.*))?\s*$",
    re.IGNORECASE,
)


class VoiceInputError(RuntimeError):
    """Raised when the microphone or speech-recognition service is unavailable."""


def list_microphones() -> list[str]:
    """Return microphone device names in PortAudio index order."""
    return sr.Microphone.list_microphone_names()


def _microphone():
    """Create the configured microphone, using the system default when unset."""
    if not MICROPHONE_DEVICE:
        return sr.Microphone()

    devices = list_microphones()
    try:
        device_index = int(MICROPHONE_DEVICE)
    except ValueError:
        matching_devices = [
            index
            for index, name in enumerate(devices)
            if name.casefold() == MICROPHONE_DEVICE.casefold()
        ]
        if not matching_devices:
            raise VoiceInputError(
                f"Microphone '{MICROPHONE_DEVICE}' was not found. "
                "Run 'python main.py --list-mics' to see available inputs."
            )
        device_index = matching_devices[0]

    if device_index < 0 or device_index >= len(devices):
        raise VoiceInputError(
            f"Microphone index {device_index} is out of range. "
            "Run 'python main.py --list-mics' to see available inputs."
        )
    return sr.Microphone(device_index=device_index)


def _command_after_wake_word(text: str) -> str | None:
    """Return speech following a leading wake phrase, or None if not activated."""
    match = WAKE_WORD_PATTERN.match(text)
    if match is None:
        return None
    return (match.group(1) or "").strip()


def _load_piper_voice():
    """Load and cache the configured Piper model."""
    global _piper_voice

    if _piper_voice is not None:
        return _piper_voice
    if not PIPER_MODEL:
        raise ValueError("Set CASPIAN_PIPER_MODEL to a Piper .onnx model file.")

    model_path = Path(PIPER_MODEL).expanduser()
    if not model_path.is_file():
        raise FileNotFoundError(f"Piper model file does not exist: {model_path}")
    config_path = Path(f"{model_path}.json")
    if not config_path.is_file():
        raise FileNotFoundError(f"Piper model configuration does not exist: {config_path}")

    try:
        piper_module = importlib.import_module("piper_tts")
    except ImportError as error:
        raise RuntimeError(
            "Piper is not installed. Install it with "
            "'python -m pip install -r requirements-piper.txt'."
        ) from error

    _piper_voice = piper_module.PiperVoice.load(str(model_path))
    return _piper_voice


def _speak_with_piper(text):
    """Synthesize speech with Piper and play the temporary WAV on macOS."""
    voice = _load_piper_voice()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as audio_file:
        audio_path = audio_file.name

    try:
        with wave.open(audio_path, "wb") as wav_file:
            voice.synthesize_wav(text, wav_file)
        subprocess.run(["afplay", audio_path], check=True)
    finally:
        Path(audio_path).unlink(missing_ok=True)


def speak(text):
    """Speak with the configured local text-to-speech engine."""
    print(f"\033[96mCaspian:\033[0m {text}")
    try:
        if TTS_ENGINE == "macos":
            subprocess.run(["say", "-v", VOICE, text], check=True)
        elif TTS_ENGINE == "piper":
            _speak_with_piper(text)
        else:
            raise ValueError(
                f"Unknown CASPIAN_TTS_ENGINE '{TTS_ENGINE}'. Use 'macos' or 'piper'."
            )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
        print(f"Speech output error: {e}")


def _play_chime():
    """Plays a short system sound to indicate Caspian is listening."""
    try:
        # Use a built-in macOS sound as an activation chime
        sound_path = "/System/Library/Sounds/Tink.aiff"
        if os.path.exists(sound_path):
            subprocess.Popen(
                ["afplay", sound_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception:
        pass  # Not critical if the chime fails


def wait_for_wake_word():
    """
    Listen in short bursts until a wake phrase is detected.
    Returns any command spoken immediately after the wake phrase.
    """
    recognizer = sr.Recognizer()
    try:
        with _microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            print("\033[90mWaiting for wake word ('Hey Caspian')...\033[0m")
            while True:
                try:
                    audio = recognizer.listen(source, timeout=3, phrase_time_limit=4)
                    text = recognizer.recognize_google(audio)
                    command = _command_after_wake_word(text)
                    if command is not None:
                        print("\033[93m✦ Wake word detected!\033[0m")
                        _play_chime()
                        if command:
                            print(f"\033[94mYou:\033[0m {command}")
                        return command
                except sr.WaitTimeoutError:
                    continue
                except sr.UnknownValueError:
                    continue
                except sr.RequestError as e:
                    raise VoiceInputError(
                        "Speech recognition service is unavailable. Check your internet connection."
                    ) from e
    except (OSError, AttributeError, ImportError) as e:
        raise VoiceInputError(
            f"Could not open the microphone ({e}). Check microphone permissions and "
            "input selection in macOS System Settings > Privacy & Security > Microphone."
        ) from e


def listen():
    """Listens to the microphone and returns the transcribed text of the user's command."""
    recognizer = sr.Recognizer()
    try:
        with _microphone() as source:
            print("\033[92m● Listening for your command...\033[0m")
            recognizer.adjust_for_ambient_noise(source, duration=0.3)
            try:
                audio = recognizer.listen(source, timeout=7, phrase_time_limit=15)
                print("Processing...")
                text = recognizer.recognize_google(audio)
                print(f"\033[94mYou:\033[0m {text}")
                return text.strip()
            except sr.WaitTimeoutError:
                print("I didn't hear anything.")
                return ""
            except sr.UnknownValueError:
                print("Sorry, I couldn't understand that.")
                return ""
            except sr.RequestError as e:
                raise VoiceInputError(
                    "Speech recognition service is unavailable. Check your internet connection."
                ) from e
    except (OSError, AttributeError, ImportError) as e:
        raise VoiceInputError(
            f"Could not open the microphone ({e}). Check microphone permissions and "
            "input selection in macOS System Settings > Privacy & Security > Microphone."
        ) from e
