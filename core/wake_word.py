"""Offline wake-word detection using Vosk.

Keeps one small speech-recognition model in memory and listens to the
microphone continuously until the configured wake word (default: "caspian")
is heard. The command that follows is still transcribed by the normal speech
recognizer so accuracy for app names and numbers stays high.
"""

import difflib
import json
import os
import re
from pathlib import Path

from core.audio_io import VoiceInputError, _microphone

DEFAULT_WAKE_WORD = "caspian"
DEFAULT_VOSK_MODEL = "models/vosk-model-small-en-us-0.15"
WAKE_SAMPLE_RATE = 16000
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_model = None


def wake_word_setting() -> str:
    return (
        os.getenv("CASPIAN_WAKE_WORD", DEFAULT_WAKE_WORD).strip().lower()
        or DEFAULT_WAKE_WORD
    )


def _keyword(wake_word: str) -> str:
    """Use the last word so 'hey caspian' still matches 'caspian'."""
    words = re.findall(r"[a-z']+", wake_word.lower())
    return words[-1] if words else DEFAULT_WAKE_WORD


def wake_word_matches(text: str, wake_word: str | None = None) -> bool:
    """Return True when *text* contains the wake word or a close homophone."""
    keyword = _keyword(wake_word or wake_word_setting())
    for token in re.findall(r"[a-z']+", text.lower()):
        if token == keyword:
            return True
        if len(keyword) >= 5 and len(token) >= 5:
            if token.startswith(keyword) or keyword.startswith(token):
                return True
            if difflib.SequenceMatcher(None, token, keyword).ratio() >= 0.82:
                return True
    return False


def _model_path() -> Path:
    configured = os.getenv("CASPIAN_VOSK_MODEL", DEFAULT_VOSK_MODEL).strip()
    path = Path(configured).expanduser()
    if not path.is_absolute():
        path = _PROJECT_ROOT / path
    return path


def _load_model():
    global _model
    if _model is not None:
        return _model
    try:
        import vosk
    except ImportError as error:
        raise VoiceInputError(
            "Wake-word detection needs the 'vosk' package. "
            "Install it with: ./venv/bin/python -m pip install vosk"
        ) from error

    path = _model_path()
    if not path.is_dir():
        raise VoiceInputError(
            f"Vosk wake-word model was not found at {path}. "
            "Download vosk-model-small-en-us-0.15 into the models folder "
            "(see README: Offline wake word)."
        )
    vosk.SetLogLevel(-1)
    _model = vosk.Model(str(path))
    return _model


def _create_recognizer():
    import vosk

    model = _load_model()
    return vosk.KaldiRecognizer(model, WAKE_SAMPLE_RATE)


def wait_for_wake_word(wake_word: str | None = None) -> bool:
    """Block until the wake word is heard, then return True.

    Raises VoiceInputError if the microphone or model is unavailable.
    """
    keyword = wake_word or wake_word_setting()
    recognizer = _create_recognizer()
    try:
        # Vosk needs 16 kHz audio; the default mic stream opens at 48 kHz.
        with _microphone(sample_rate=WAKE_SAMPLE_RATE) as source:
            while True:
                try:
                    data = source.stream.read(4000)
                except (OSError, AttributeError) as error:
                    raise VoiceInputError(
                        f"Microphone stream failed while waiting for the wake word: {error}"
                    ) from error
                if not data:
                    continue
                try:
                    if recognizer.AcceptWaveform(data):
                        text = json.loads(recognizer.Result()).get("text", "")
                    else:
                        text = json.loads(recognizer.PartialResult()).get("partial", "")
                except Exception:
                    continue
                if wake_word_matches(text, keyword):
                    print(f"\033[94mYou:\033[0m {text}")
                    return True
    except VoiceInputError:
        raise
    except (OSError, AttributeError, ImportError) as error:
        raise VoiceInputError(
            f"Could not open the microphone for wake-word listening ({error}). "
            "Check microphone permissions and input selection in macOS "
            "System Settings > Privacy & Security > Microphone."
        ) from error
