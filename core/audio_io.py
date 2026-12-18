import array
import importlib
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import speech_recognition as sr

VOICE = os.getenv("CASPIAN_VOICE", os.getenv("FRIDAY_VOICE", "Samantha"))
ACCENT = os.getenv("CASPIAN_ACCENT", "").strip().lower()
ACCENT_VOICES = {
    "american": "Samantha",
    "british": "Daniel",
    "australian": "Karen",
    "aussie": "Karen",
}
TTS_ENGINE = os.getenv("CASPIAN_TTS_ENGINE", "macos").strip().lower()
PIPER_MODEL = os.getenv("CASPIAN_PIPER_MODEL", "").strip()
MICROPHONE_DEVICE = os.getenv("CASPIAN_MIC_DEVICE", "").strip()
MICROPHONE_CALIBRATION_SECONDS = os.getenv(
    "CASPIAN_MIC_CALIBRATION_SECONDS", "1.0"
).strip()
MICROPHONE_ENERGY_THRESHOLD = os.getenv("CASPIAN_MIC_ENERGY_THRESHOLD", "").strip()
RECOGNITION_LANGUAGE = os.getenv("CASPIAN_STT_LANGUAGE", "en-IN").strip() or "en-IN"
SPEECH_RECOGNITION_TIMEOUT_SECONDS = os.getenv(
    "CASPIAN_STT_TIMEOUT_SECONDS", "15"
).strip()
_piper_voice = None

# Words that trigger activation
WAKE_WORD_PATTERN = re.compile(
    r"^\s*(?:(?:hey|hi)[\s,]+)?"
    r"(?:caspian|caspain)\b(?:[\s,!?;:.]+(.*))?\s*$",
    re.IGNORECASE,
)


class VoiceInputError(RuntimeError):
    """Raised when the microphone or speech-recognition service is unavailable."""


def list_microphones() -> list[tuple[int, str]]:
    """Return input-capable devices as PortAudio index/name pairs."""
    audio = sr.Microphone.get_pyaudio().PyAudio()
    try:
        devices = []
        for index in range(audio.get_device_count()):
            info = audio.get_device_info_by_index(index)
            if info["maxInputChannels"] > 0:
                devices.append((index, info["name"]))
        return devices
    finally:
        audio.terminate()


def _configured_microphone_index(
    devices: list[tuple[int, str]],
) -> int | None:
    if not MICROPHONE_DEVICE:
        return None

    try:
        device_index = int(MICROPHONE_DEVICE)
    except ValueError:
        matching_devices = [
            index
            for index, name in devices
            if name.casefold() == MICROPHONE_DEVICE.casefold()
        ]
        if not matching_devices:
            raise VoiceInputError(
                f"Microphone '{MICROPHONE_DEVICE}' was not found or has no input channels. "
                "Run 'python main.py --list-mics' to see available inputs."
            )
        return matching_devices[0]

    if device_index not in {index for index, _ in devices}:
        raise VoiceInputError(
            f"Microphone index {device_index} is not an input device. "
            "Run 'python main.py --list-mics' to see available inputs."
        )
    return device_index


def _microphone():
    """Create the configured microphone, using the system default when unset."""
    devices = list_microphones()
    device_index = _configured_microphone_index(devices)
    if device_index is None:
        return sr.Microphone()
    return sr.Microphone(device_index=device_index)


def _new_recognizer() -> sr.Recognizer:
    """Create a recognizer tuned for adaptive headset and room-mic input."""
    recognizer = sr.Recognizer()
    try:
        recognition_timeout = float(SPEECH_RECOGNITION_TIMEOUT_SECONDS)
    except ValueError as error:
        raise VoiceInputError(
            "CASPIAN_STT_TIMEOUT_SECONDS must be between 1 and 120."
        ) from error
    if not 1 <= recognition_timeout <= 120:
        raise VoiceInputError(
            "CASPIAN_STT_TIMEOUT_SECONDS must be between 1 and 120."
        )
    recognizer.operation_timeout = recognition_timeout
    recognizer.dynamic_energy_threshold = not bool(MICROPHONE_ENERGY_THRESHOLD)
    recognizer.pause_threshold = 1.0
    recognizer.phrase_threshold = 0.25
    recognizer.non_speaking_duration = 0.4
    if MICROPHONE_ENERGY_THRESHOLD:
        try:
            recognizer.energy_threshold = float(MICROPHONE_ENERGY_THRESHOLD)
        except ValueError as error:
            raise VoiceInputError(
                "CASPIAN_MIC_ENERGY_THRESHOLD must be a positive number."
            ) from error
        if recognizer.energy_threshold <= 0:
            raise VoiceInputError(
                "CASPIAN_MIC_ENERGY_THRESHOLD must be a positive number."
            )
    return recognizer


def _calibrate_microphone(recognizer: sr.Recognizer, source) -> None:
    try:
        duration = float(MICROPHONE_CALIBRATION_SECONDS)
    except ValueError as error:
        raise VoiceInputError(
            "CASPIAN_MIC_CALIBRATION_SECONDS must be between 0 and 5."
        ) from error
    if not 0 <= duration <= 5:
        raise VoiceInputError(
            "CASPIAN_MIC_CALIBRATION_SECONDS must be between 0 and 5."
        )
    if duration:
        recognizer.adjust_for_ambient_noise(source, duration=duration)


def _audio_signal_rms(audio: sr.AudioData) -> int:
    """Calculate 16-bit PCM RMS without relying on removed audioop APIs."""
    raw_audio = audio.get_raw_data(convert_width=2)
    samples = array.array("h")
    samples.frombytes(raw_audio)
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return 0
    return round(math.sqrt(sum(sample * sample for sample in samples) / len(samples)))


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


def _macos_voice() -> str:
    if not ACCENT:
        return VOICE
    try:
        return ACCENT_VOICES[ACCENT]
    except KeyError as error:
        raise ValueError(
            "Unknown CASPIAN_ACCENT. Use 'american', 'british', or "
            "'australian' (also accepted: 'aussie')."
        ) from error

_KOKORO_PIPELINE = None

def _speak_with_kokoro(text: str):
    global _KOKORO_PIPELINE
    from kokoro import KPipeline
    import soundfile as sf

    if sys.platform == "darwin":
        from phonemizer.backend.espeak.wrapper import EspeakWrapper

        importlib.import_module("misaki.espeak")
        for root in (
            Path("/opt/homebrew/opt/espeak-ng"),
            Path("/usr/local/opt/espeak-ng"),
        ):
            library = root / "lib/libespeak-ng.dylib"
            data_path = root / "share/espeak-ng-data"
            if library.is_file() and (data_path / "phontab").is_file():
                EspeakWrapper.set_library(str(library))
                EspeakWrapper.set_data_path(str(data_path))
                break

    if _KOKORO_PIPELINE is None:
        _KOKORO_PIPELINE = KPipeline(lang_code="b")  # 'b' = British English

    voice = os.getenv("CASPIAN_KOKORO_VOICE", "bm_george").strip()
    chunks = [audio for _, _, audio in _KOKORO_PIPELINE(text, voice=voice, speed=1.05)]
    if not chunks:
        return

    import numpy as np
    full_audio = np.concatenate(chunks)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        sf.write(tmp_path, full_audio, 24000)
        subprocess.run(["afplay", tmp_path], check=True)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def speak(text):
    """Speak with the configured local text-to-speech engine."""
    print(f"\033[96mCaspian:\033[0m {text}")
    try:
        if TTS_ENGINE == "macos":
            subprocess.run(["say", "-v", _macos_voice(), text], check=True)
        elif TTS_ENGINE == "piper":
            _speak_with_piper(text)
        elif TTS_ENGINE == "kokoro":
            _speak_with_kokoro(text)
        else:
            raise ValueError(
                f"Unknown CASPIAN_TTS_ENGINE '{TTS_ENGINE}'. Use 'macos', 'piper', or 'kokoro'."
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
    recognizer = _new_recognizer()
    try:
        with _microphone() as source:
            _calibrate_microphone(recognizer, source)
            print(
                "\033[90mWaiting for wake word "
                "('Hey Caspain', 'Hey Caspian', or 'Caspian')...\033[0m"
            )
            while True:
                try:
                    audio = recognizer.listen(source, timeout=3, phrase_time_limit=4)
                    text = recognizer.recognize_google(
                        audio,
                        language=RECOGNITION_LANGUAGE,
                    )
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
                        f"Speech recognition failed or timed out: {e}. "
                        "Check your internet connection and "
                        "CASPIAN_STT_TIMEOUT_SECONDS."
                    ) from e
    except (OSError, AttributeError, ImportError) as e:
        raise VoiceInputError(
            f"Could not open the microphone ({e}). Check microphone permissions and "
            "input selection in macOS System Settings > Privacy & Security > Microphone."
        ) from e


def listen():
    """Listens to the microphone and returns the transcribed text of the user's command."""
    recognizer = _new_recognizer()
    try:
        with _microphone() as source:
            print("\033[92m● Listening for your command...\033[0m")
            for attempt in range(2):
                _calibrate_microphone(recognizer, source)
                try:
                    audio = recognizer.listen(source, timeout=7, phrase_time_limit=15)
                except sr.WaitTimeoutError:
                    print("I didn't hear anything.")
                    return ""
                print("Processing...")
                try:
                    print(
                        f"Transcribing with {RECOGNITION_LANGUAGE} "
                        f"(timeout {recognizer.operation_timeout:g}s)..."
                    )
                    text = recognizer.recognize_google(
                        audio,
                        language=RECOGNITION_LANGUAGE,
                    )
                    print(f"\033[94mYou:\033[0m {text}")
                    return text.strip()
                except sr.UnknownValueError:
                    if attempt == 0:
                        print("I couldn't make that out; please say it once more.")
                        continue
                    print("Sorry, I couldn't understand that.")
                    return ""
                except sr.RequestError as e:
                    raise VoiceInputError(
                        f"Speech recognition failed or timed out: {e}. "
                        "Check your internet connection and "
                        "CASPIAN_STT_TIMEOUT_SECONDS."
                    ) from e
            return ""
    except (OSError, AttributeError, ImportError) as e:
        raise VoiceInputError(
            f"Could not open the microphone ({e}). Check microphone permissions and "
            "input selection in macOS System Settings > Privacy & Security > Microphone."
        ) from e


def test_microphone() -> str:
    """Record and transcribe a test phrase, reporting input level and duration."""
    recognizer = _new_recognizer()
    try:
        devices = list_microphones()
        selected_index = _configured_microphone_index(devices)
        if selected_index is None:
            audio_backend = sr.Microphone.get_pyaudio().PyAudio()
            try:
                selected_index = audio_backend.get_default_input_device_info()["index"]
            finally:
                audio_backend.terminate()
        selected_name = next(
            (
                name
                for index, name in devices
                if index == selected_index
            ),
            "system default input",
        )
        print(f"Testing microphone: {selected_name} (device {selected_index})")
        with _microphone() as source:
            print(
                f"Calibrating for {MICROPHONE_CALIBRATION_SECONDS} seconds; "
                "please stay quiet."
            )
            _calibrate_microphone(recognizer, source)
            print(
                'Recording now (up to 8 seconds). Say: '
                '"Caspian, microphone test, one two three," then pause.'
            )
            audio = recognizer.listen(source, timeout=10, phrase_time_limit=8)
            duration = len(audio.frame_data) / (
                audio.sample_rate * audio.sample_width
            )
            signal_level = _audio_signal_rms(audio)
            print(
                f"Captured {duration:.1f}s (signal RMS {signal_level}); "
                f"transcribing with {RECOGNITION_LANGUAGE} "
                f"(timeout {recognizer.operation_timeout:g}s)..."
            )
            try:
                transcript = recognizer.recognize_google(
                    audio,
                    language=RECOGNITION_LANGUAGE,
                ).strip()
            except sr.UnknownValueError:
                return (
                    f"Captured {duration:.1f}s from {selected_name} "
                    f"(signal RMS {signal_level}), but speech recognition could not "
                    "understand it. Confirm this is the headset's microphone, speak "
                    "a full sentence after 'Recording now', and check the input level."
                )
            return (
                f"Recognized {transcript!r} from {selected_name}; captured "
                f"{duration:.1f}s (signal RMS {signal_level})."
            )
    except sr.WaitTimeoutError:
        return "No speech detected before the timeout."
    except sr.UnknownValueError:
        return "Audio was captured, but speech could not be recognized."
    except sr.RequestError as e:
        raise VoiceInputError(
            f"Speech recognition failed or timed out: {e}. "
            "Check your internet connection and CASPIAN_STT_TIMEOUT_SECONDS."
        ) from e
    except (OSError, AttributeError, ImportError) as e:
        raise VoiceInputError(
            f"Could not open the microphone ({e}). Check microphone permissions and "
            "input selection in macOS System Settings > Privacy & Security > Microphone."
        ) from e
