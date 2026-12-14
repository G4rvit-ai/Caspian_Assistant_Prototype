import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.actions import run_system_action, set_volume
import core.audio_io as audio_io
from core.audio_io import _command_after_wake_word, _microphone, wait_for_wake_word
from core.brain import CaspianBrain, _local_intention
from main import AssistantSession, handle_input


class RecordingBrain:
    def __init__(self, intention):
        self.intention = intention

    def think(self, user_input):
        return self.intention

    def report_action_result(self, action_name, result):
        return result


class MainTests(unittest.TestCase):
    @patch("main.speak")
    def test_exit_words_end_the_session_exactly(self, speak):
        brain = RecordingBrain({"type": "chat", "response": "unused"})

        self.assertFalse(handle_input(brain, " quit "))
        speak.assert_called_with("Powering down. Goodbye.")

    @patch("main.speak")
    def test_exit_word_inside_text_does_not_end_session(self, speak):
        brain = RecordingBrain({"type": "chat", "response": "That is not an exit."})

        self.assertTrue(handle_input(brain, "please don't quit yet"))
        speak.assert_called_with("That is not an exit.")

    @patch("main.run_system_action", return_value="The current time is 9:00 AM.")
    @patch("main.speak")
    def test_local_command_executes_without_gemini(self, speak, run_action):
        brain = CaspianBrain.__new__(CaspianBrain)
        brain.model = None
        brain.chat = None

        self.assertTrue(handle_input(brain, "What time is it?"))
        run_action.assert_called_once_with("get_time", {})
        speak.assert_called_with("The current time is 9:00 AM.")

    @patch("main.run_system_action")
    @patch("main.speak")
    def test_empty_trash_requires_confirmation(self, speak, run_action):
        brain = RecordingBrain({
            "type": "action",
            "action_name": "empty_trash",
            "action_args": {},
        })
        session = AssistantSession()

        self.assertTrue(handle_input(brain, "empty the trash", session))
        run_action.assert_not_called()
        speak.assert_called_with(
            "Emptying the Trash permanently deletes its contents. "
            "Say yes to confirm or no to cancel."
        )

    @patch("main.run_system_action", return_value="Trash has been emptied.")
    @patch("main.speak")
    def test_confirmed_empty_trash_runs_once(self, speak, run_action):
        brain = RecordingBrain({
            "type": "action",
            "action_name": "empty_trash",
            "action_args": {},
        })
        session = AssistantSession()

        handle_input(brain, "empty the trash", session)
        handle_input(brain, "yes", session)

        run_action.assert_called_once_with("empty_trash", {})
        speak.assert_called_with("Trash has been emptied.")

    @patch("main.run_system_action")
    @patch("main.speak")
    def test_cancelled_empty_trash_is_not_run(self, speak, run_action):
        brain = RecordingBrain({
            "type": "action",
            "action_name": "empty_trash",
            "action_args": {},
        })
        session = AssistantSession()

        handle_input(brain, "empty the trash", session)
        handle_input(brain, "no", session)

        run_action.assert_not_called()
        speak.assert_called_with("Okay, I won't empty the Trash.")


class ActionTests(unittest.TestCase):
    def test_unknown_action_is_reported(self):
        result = run_system_action("unknown_action")
        self.assertIn("don't know", result)

    @patch("core.actions.subprocess.run")
    def test_failed_volume_command_is_not_reported_as_success(self, run):
        run.return_value.returncode = 1

        self.assertEqual(set_volume(50), "Couldn't set the volume.")


class SpeechOutputTests(unittest.TestCase):
    @patch("core.audio_io.subprocess.run")
    @patch("core.audio_io.wave.open")
    @patch("core.audio_io._load_piper_voice")
    def test_piper_backend_synthesizes_and_plays_temporary_audio(
        self, load_voice, open_wave, run
    ):
        voice = MagicMock()
        load_voice.return_value = voice
        wave_file = open_wave.return_value.__enter__.return_value

        with patch.object(audio_io, "TTS_ENGINE", "piper"):
            audio_io.speak("Hello, Caspian.")

        voice.synthesize_wav.assert_called_once_with("Hello, Caspian.", wave_file)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][0], "afplay")
        self.assertFalse(os.path.exists(run.call_args.args[0][1]))

    @patch("core.audio_io.importlib.import_module")
    def test_piper_model_loader_requires_model_and_config_files(self, import_module):
        with tempfile.TemporaryDirectory() as directory:
            model_path = Path(directory) / "voice.onnx"
            model_path.touch()
            Path(f"{model_path}.json").touch()
            voice = MagicMock()
            piper_module = MagicMock()
            piper_module.PiperVoice.load.return_value = voice
            import_module.return_value = piper_module

            with (
                patch.object(audio_io, "PIPER_MODEL", str(model_path)),
                patch.object(audio_io, "_piper_voice", None),
            ):
                self.assertIs(audio_io._load_piper_voice(), voice)

            piper_module.PiperVoice.load.assert_called_once_with(str(model_path))


class MicrophoneSelectionTests(unittest.TestCase):
    @patch("core.audio_io.sr.Microphone")
    @patch("core.audio_io.list_microphones", return_value=["Virtual Input", "Built-in Mic"])
    def test_selects_configured_device_by_name(self, list_devices, microphone):
        with patch.object(audio_io, "MICROPHONE_DEVICE", "built-in mic"):
            _microphone()

        list_devices.assert_called_once()
        microphone.assert_called_once_with(device_index=1)

    @patch("core.audio_io.sr.Microphone")
    @patch("core.audio_io.list_microphones", return_value=["Built-in Mic"])
    def test_rejects_unknown_microphone_name(self, list_devices, microphone):
        with patch.object(audio_io, "MICROPHONE_DEVICE", "Missing Mic"):
            with self.assertRaisesRegex(audio_io.VoiceInputError, "was not found"):
                _microphone()

        microphone.assert_not_called()

    @patch("core.audio_io._microphone", side_effect=OSError("input access denied"))
    def test_microphone_startup_error_preserves_cause(self, microphone):
        with self.assertRaisesRegex(
            audio_io.VoiceInputError,
            "input access denied",
        ):
            wait_for_wake_word()
        microphone.assert_called_once()


class LocalCommandTests(unittest.TestCase):
    def test_common_action_is_routed_without_gemini(self):
        brain = CaspianBrain.__new__(CaspianBrain)
        brain.model = None
        brain.chat = None

        self.assertEqual(
            brain.think("What time is it?"),
            {
                "type": "action",
                "action_name": "get_time",
                "action_args": {},
                "response": "",
            },
        )

    def test_arguments_are_extracted_from_local_commands(self):
        intention = _local_intention("Turn the volume up to 80")

        self.assertEqual(intention["action_name"], "set_volume")
        self.assertEqual(intention["action_args"], {"level": 80})

    def test_unrecognized_request_is_not_guessed(self):
        self.assertIsNone(_local_intention("Tell me a story about space"))


class WakeWordTests(unittest.TestCase):
    def test_command_after_wake_word_is_kept(self):
        self.assertEqual(
            _command_after_wake_word("Hey Caspian, what time is it?"),
            "what time is it?",
        )

    def test_wake_word_without_command_returns_empty_string(self):
        self.assertEqual(_command_after_wake_word("Hi Caspian"), "")

    def test_wake_word_must_start_the_utterance(self):
        self.assertIsNone(_command_after_wake_word("I spoke to Caspian yesterday"))

    @patch("core.audio_io._play_chime")
    @patch("core.audio_io.sr.Microphone")
    @patch("core.audio_io.sr.Recognizer")
    def test_wake_listener_returns_command_from_same_utterance(
        self, recognizer_class, microphone_class, play_chime
    ):
        recognizer = recognizer_class.return_value
        recognizer.listen.return_value = object()
        recognizer.recognize_google.return_value = "Hey Caspian, open Safari"
        microphone_class.return_value.__enter__.return_value = object()

        self.assertEqual(wait_for_wake_word(), "open Safari")
        play_chime.assert_called_once()


if __name__ == "__main__":
    unittest.main()
