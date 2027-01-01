import os
import plistlib
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import main as main_module

from core.actions import run_system_action, search_web, set_brightness, set_volume
import core.audio_io as audio_io
from core.audio_io import (
    _audio_signal_rms,
    _microphone,
    _new_recognizer,
    listen,
    listen_push_to_talk,
)
from core.brain import CaspianBrain, SYSTEM_PROMPT, _local_intention
from core.local_brain import OLLAMA_TOOLS, OllamaError
from core import wake_word as wake_word_module
from core.wake_word import wait_for_wake_word, wake_word_matches
from main import AssistantSession, handle_input, run_voice_mode, run_wake_word_mode
from scripts.build_macos_app import build_app, launcher_source
from scripts.macos_launch_agent import build_agent_plist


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
        brain.genai = None
        brain._pending_action = None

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
        brain.report_action_result = MagicMock(return_value="Trash has been emptied.")
        session = AssistantSession()

        handle_input(brain, "empty the trash", session)
        handle_input(brain, "yes", session)

        run_action.assert_called_once_with("empty_trash", {})
        speak.assert_called_with("Trash has been emptied.")
        brain.report_action_result.assert_called_once_with(
            "empty_trash", "Trash has been emptied."
        )

    @patch("main.run_system_action")
    @patch("main.speak")
    def test_cancelled_empty_trash_is_not_run(self, speak, run_action):
        brain = RecordingBrain({
            "type": "action",
            "action_name": "empty_trash",
            "action_args": {},
        })
        brain.report_action_result = MagicMock(return_value="Cancelled.")
        session = AssistantSession()

        handle_input(brain, "empty the trash", session)
        handle_input(brain, "no", session)

        run_action.assert_not_called()
        brain.report_action_result.assert_called_once_with(
            "empty_trash", "Action cancelled by the user; no changes were made."
        )
        speak.assert_called_with("Okay, I won't empty the Trash.")

    @patch(
        "main.listen_push_to_talk",
        side_effect=["empty the trash", "yes", KeyboardInterrupt],
    )
    @patch("main.run_system_action", return_value="Trash has been emptied.")
    @patch("main.speak")
    def test_voice_mode_listens_for_plain_confirmation(
        self, speak, run_action, listen_push_to_talk
    ):
        brain = RecordingBrain({
            "type": "action",
            "action_name": "empty_trash",
            "action_args": {},
        })

        run_voice_mode(brain)

        self.assertEqual(listen_push_to_talk.call_count, 3)
        run_action.assert_called_once_with("empty_trash", {})
        self.assertIn("Trash has been emptied.", [call.args[0] for call in speak.call_args_list])

    @patch("main.run_system_action", return_value="Trash has been emptied.")
    @patch("main.speak")
    def test_offline_empty_trash_action_still_requires_confirmation(
        self, speak, run_action
    ):
        brain = CaspianBrain.__new__(CaspianBrain)
        brain.model = None
        brain.chat = None
        brain.genai = None
        brain._pending_action = None
        session = AssistantSession()

        handle_input(brain, "Empty the trash.", session)
        run_action.assert_not_called()
        speak.assert_called_with(
            "Emptying the Trash permanently deletes its contents. "
            "Say yes to confirm or no to cancel."
        )

        handle_input(brain, "yes", session)

        run_action.assert_called_once_with("empty_trash", {})
        speak.assert_called_with("Trash has been emptied.")


class ActionTests(unittest.TestCase):
    def test_unknown_action_is_reported(self):
        result = run_system_action("unknown_action")
        self.assertIn("don't know", result)

    @patch("core.actions.subprocess.run")
    def test_failed_volume_command_is_not_reported_as_success(self, run):
        run.return_value.returncode = 1

        self.assertEqual(set_volume(50), "Couldn't set the volume.")

    def test_invalid_action_levels_return_errors_instead_of_raising(self):
        self.assertIn("whole number", set_volume("loud"))
        self.assertIn("whole number", set_brightness(None))

    @patch("core.actions.webbrowser.open", return_value=False)
    def test_failed_web_search_does_not_claim_success(self, open_browser):
        result = search_web("Python tutorials")

        self.assertIn("Couldn't open a browser", result)
        open_browser.assert_called_once()

    @patch("core.actions.webbrowser.open")
    def test_empty_web_search_is_rejected(self, open_browser):
        self.assertEqual(search_web("  "), "Please provide a search query.")
        open_browser.assert_not_called()


class SpeechOutputTests(unittest.TestCase):
    @patch("core.audio_io.subprocess.run")
    def test_macos_speech_uses_selected_accent_voice(self, run):
        for accent, voice in (
            ("american", "Samantha"),
            ("british", "Daniel"),
            ("australian", "Karen"),
            ("aussie", "Karen"),
        ):
            with self.subTest(accent=accent):
                with (
                    patch.object(audio_io, "TTS_ENGINE", "macos"),
                    patch.object(audio_io, "ACCENT", accent),
                ):
                    audio_io.speak("Hello, Caspian.")

                run.assert_called_with(
                    ["say", "-v", voice, "Hello, Caspian."],
                    check=True,
                )

    def test_custom_macos_voice_is_used_when_no_accent_is_selected(self):
        with (
            patch.object(audio_io, "ACCENT", ""),
            patch.object(audio_io, "VOICE", "Alex"),
        ):
            self.assertEqual(audio_io._macos_voice(), "Alex")

    def test_unknown_accent_is_reported(self):
        with patch.object(audio_io, "ACCENT", "unknown"):
            with self.assertRaisesRegex(ValueError, "Unknown CASPIAN_ACCENT"):
                audio_io._macos_voice()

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
    @patch(
        "core.audio_io.list_microphones",
        return_value=[(0, "Virtual Input"), (1, "Built-in Mic")],
    )
    def test_selects_configured_device_by_name(self, list_devices, microphone):
        with patch.object(audio_io, "MICROPHONE_DEVICE", "built-in mic"):
            _microphone()

        list_devices.assert_called_once()
        microphone.assert_called_once_with(device_index=1)

    @patch("core.audio_io.sr.Microphone")
    @patch("core.audio_io.list_microphones", return_value=[(0, "Built-in Mic")])
    def test_rejects_unknown_microphone_name(self, list_devices, microphone):
        with patch.object(audio_io, "MICROPHONE_DEVICE", "Missing Mic"):
            with self.assertRaisesRegex(audio_io.VoiceInputError, "was not found"):
                _microphone()

        microphone.assert_not_called()

    @patch("core.audio_io.sr.Microphone")
    @patch("core.audio_io.list_microphones", return_value=[(0, "Built-in Mic")])
    def test_rejects_output_only_device_index(self, list_devices, microphone):
        with patch.object(audio_io, "MICROPHONE_DEVICE", "1"):
            with self.assertRaisesRegex(audio_io.VoiceInputError, "not an input device"):
                _microphone()

        microphone.assert_not_called()

    @patch("core.audio_io.keyboard.Listener")
    @patch("core.audio_io._microphone", side_effect=OSError("input access denied"))
    def test_microphone_startup_error_preserves_cause(
        self, microphone, listener_class
    ):
        listener = listener_class.return_value

        def start_listener():
            callbacks = listener_class.call_args.kwargs
            def canonical(key):
                if key == audio_io.keyboard.Key.ctrl_l:
                    return audio_io.keyboard.Key.ctrl
                if key == audio_io.keyboard.Key.alt_l:
                    return audio_io.keyboard.Key.alt
                if key == audio_io.keyboard.Key.space:
                    return audio_io.keyboard.KeyCode.from_vk(
                        audio_io.keyboard.Key.space.value.vk
                    )
                return key

            listener.canonical.side_effect = canonical
            callbacks["on_press"](audio_io.keyboard.Key.ctrl_l)
            callbacks["on_press"](audio_io.keyboard.Key.alt_l)
            callbacks["on_press"](audio_io.keyboard.Key.space)

        listener.start.side_effect = start_listener
        listener.wait.return_value = None
        with self.assertRaisesRegex(
            audio_io.VoiceInputError,
            "input access denied",
        ):
            listen_push_to_talk()
        microphone.assert_called_once()


class MicrophoneSensitivityTests(unittest.TestCase):
    @patch("core.audio_io.sr.Recognizer")
    def test_default_recognizer_uses_dynamic_sensitivity(self, recognizer_class):
        recognizer = _new_recognizer()

        self.assertEqual(recognizer.operation_timeout, 15)
        self.assertTrue(recognizer.dynamic_energy_threshold)
        self.assertEqual(recognizer.pause_threshold, 1.0)
        self.assertEqual(recognizer.phrase_threshold, 0.25)

    @patch("core.audio_io.sr.Recognizer")
    def test_recognition_timeout_can_be_configured(self, recognizer_class):
        with patch.object(audio_io, "SPEECH_RECOGNITION_TIMEOUT_SECONDS", "30"):
            recognizer = _new_recognizer()

        self.assertEqual(recognizer.operation_timeout, 30)

    @patch("core.audio_io.sr.Recognizer")
    def test_invalid_recognition_timeout_is_rejected(self, recognizer_class):
        with patch.object(audio_io, "SPEECH_RECOGNITION_TIMEOUT_SECONDS", "0"):
            with self.assertRaisesRegex(audio_io.VoiceInputError, "between 1 and 120"):
                _new_recognizer()

    @patch("core.audio_io.sr.Recognizer")
    def test_fixed_energy_threshold_disables_dynamic_adjustment(self, recognizer_class):
        with patch.object(audio_io, "MICROPHONE_ENERGY_THRESHOLD", "150"):
            recognizer = _new_recognizer()

        self.assertEqual(recognizer.energy_threshold, 150)
        self.assertFalse(recognizer.dynamic_energy_threshold)

    @patch("core.audio_io.sr.Recognizer")
    def test_invalid_energy_threshold_is_reported(self, recognizer_class):
        with patch.object(audio_io, "MICROPHONE_ENERGY_THRESHOLD", "quiet"):
            with self.assertRaisesRegex(audio_io.VoiceInputError, "positive number"):
                _new_recognizer()

    @patch("core.audio_io._calibrate_microphone")
    @patch("core.audio_io._microphone")
    @patch("core.audio_io._new_recognizer")
    def test_retries_once_when_first_transcription_is_unclear(
        self, new_recognizer, microphone, calibrate
    ):
        recognizer = new_recognizer.return_value
        recognizer.listen.side_effect = [object(), object()]
        recognizer.recognize_google.side_effect = [
            audio_io.sr.UnknownValueError(),
            "turn on the lights",
        ]
        recognizer.operation_timeout = 15
        microphone.return_value.__enter__.return_value = object()

        self.assertEqual(listen(), "turn on the lights")
        self.assertEqual(recognizer.listen.call_count, 2)


class MicrophoneTestDiagnostics(unittest.TestCase):
    @patch("core.audio_io._configured_microphone_index", return_value=3)
    @patch("core.audio_io.list_microphones", return_value=[(3, "Headset Microphone")])
    @patch("core.audio_io._calibrate_microphone")
    @patch("core.audio_io._microphone")
    @patch("core.audio_io._new_recognizer")
    def test_reports_captured_audio_level_and_selected_device_on_no_match(
        self, new_recognizer, microphone, calibrate, devices, selected_index
    ):
        recognizer = new_recognizer.return_value
        captured_audio = audio_io.sr.AudioData(
            frame_data=bytes(32000),
            sample_rate=16000,
            sample_width=2,
        )
        recognizer.listen.return_value = captured_audio
        recognizer.recognize_google.side_effect = audio_io.sr.UnknownValueError()
        recognizer.operation_timeout = 15
        microphone.return_value.__enter__.return_value = object()

        result = audio_io.test_microphone()

        self.assertIn("Captured 1.0s from Headset Microphone", result)
        self.assertIn("signal RMS 0", result)
        self.assertIn("could not understand it", result)
        recognizer.recognize_google.assert_called_once_with(
            captured_audio,
            language=audio_io.RECOGNITION_LANGUAGE,
        )

    def test_audio_rms_uses_raw_pcm_samples(self):
        captured_audio = audio_io.sr.AudioData(
            frame_data=b"\x03\x00\x04\x00\x00\x00",
            sample_rate=3,
            sample_width=2,
        )

        self.assertEqual(_audio_signal_rms(captured_audio), 3)

    def test_empty_audio_has_zero_rms(self):
        captured_audio = audio_io.sr.AudioData(
            frame_data=b"",
            sample_rate=16000,
            sample_width=2,
        )

        self.assertEqual(_audio_signal_rms(captured_audio), 0)


class LocalCommandTests(unittest.TestCase):
    def test_api_key_template_placeholder_is_treated_as_missing(self):
        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "your_api_key_here",
                    "CASPIAN_BRAIN_BACKEND": "gemini",
                },
            ),
            patch("core.brain.importlib.import_module") as import_module,
        ):
            brain = CaspianBrain()

        self.assertIsNone(brain.api_key)
        self.assertFalse(brain._initialize_gemini())
        import_module.assert_not_called()

    def test_brain_startup_does_not_import_gemini(self):
        with (
            patch.dict(
                os.environ,
                {"GEMINI_API_KEY": "test-key", "CASPIAN_BRAIN_BACKEND": "gemini"},
            ),
            patch("core.brain.importlib.import_module") as import_module,
        ):
            brain = CaspianBrain()

        self.assertFalse(brain.is_online)
        import_module.assert_not_called()

    def test_gemini_initializes_on_first_general_request(self):
        genai = MagicMock()
        tools_module = MagicMock(CASPIAN_TOOLS=[])
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key", "CASPIAN_BRAIN_BACKEND": "gemini"},
        ):
            brain = CaspianBrain()

        with patch(
            "core.brain.importlib.import_module",
            side_effect=[genai, tools_module],
        ) as import_module:
            self.assertTrue(brain._initialize_gemini())

        self.assertTrue(brain.is_online)
        genai.configure.assert_called_once_with(api_key="test-key")
        genai.GenerativeModel.assert_called_once_with(
            "gemini-2.0-flash",
            system_instruction=SYSTEM_PROMPT,
            tools=[],
        )
        self.assertEqual(import_module.call_count, 2)

    def test_gemini_tool_call_after_text_is_recognized_and_result_is_returned(self):
        brain = CaspianBrain.__new__(CaspianBrain)
        brain.model = object()
        brain.genai = MagicMock()
        brain.chat = MagicMock()
        brain.gemini_timeout_seconds = "12"
        brain._pending_action = None
        brain._initialize_gemini = MagicMock(return_value=True)
        function_call = type(
            "FunctionCall",
            (),
            {"name": "open_app", "args": {"app_name": "Safari"}},
        )()
        response = type(
            "Response",
            (),
            {
                "candidates": [
                    type(
                        "Candidate",
                        (),
                        {
                            "content": type(
                                "Content",
                                (),
                                {
                                    "parts": [
                                        type("TextPart", (), {"text": "Opening app"})(),
                                        type(
                                            "FunctionPart",
                                            (),
                                            {
                                                "text": "",
                                                "function_call": function_call,
                                            },
                                        )(),
                                    ]
                                },
                            )()
                        },
                    )()
                ]
            },
        )()
        brain.chat.send_message.return_value = response

        intention = brain.think("Could you launch the browser called Safari for me?")

        self.assertEqual(intention["action_name"], "open_app")
        self.assertEqual(intention["action_args"], {"app_name": "Safari"})
        self.assertEqual(brain._pending_action, "open_app")
        brain.chat.send_message.assert_called_once_with(
            "Could you launch the browser called Safari for me?",
            request_options={"timeout": 12.0},
        )

        brain.chat.send_message.return_value = type(
            "Response", (), {"text": "Safari is open."}
        )()
        self.assertEqual(
            brain.report_action_result("open_app", "Opening Safari."),
            "Safari is open.",
        )
        self.assertIsNone(brain._pending_action)
        self.assertEqual(brain.chat.send_message.call_args.kwargs["request_options"],
                         {"timeout": 12.0})

    def test_gemini_import_failure_keeps_offline_fallback_available(self):
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key", "CASPIAN_BRAIN_BACKEND": "gemini"},
        ):
            brain = CaspianBrain()

        with patch(
            "core.brain.importlib.import_module",
            side_effect=TimeoutError("dependency read timed out"),
        ) as import_module:
            response = brain.think("Tell me a story.")
            brain.think("Tell me another story.")

        self.assertIn("Gemini is unavailable", response["response"])
        import_module.assert_called_once_with("google.generativeai")

    def test_invalid_gemini_timeout_disables_online_mode_with_clear_message(self):
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "test-key",
                "CASPIAN_BRAIN_BACKEND": "gemini",
                "CASPIAN_GEMINI_TIMEOUT_SECONDS": "0",
            },
        ):
            brain = CaspianBrain()

        with patch("core.brain.importlib.import_module") as import_module:
            response = brain.think("Tell me a story.")

        self.assertIn("Gemini is unavailable", response["response"])
        import_module.assert_not_called()

    def test_common_action_bypasses_gemini_when_online(self):
        brain = CaspianBrain.__new__(CaspianBrain)
        brain.model = object()
        brain.chat = MagicMock()

        intention = brain.think("What time is it?")

        self.assertEqual(intention["action_name"], "get_time")
        brain.chat.send_message.assert_not_called()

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

    def test_empty_trash_command_is_available_offline_for_confirmation(self):
        intention = _local_intention("Empty the trash.")

        self.assertEqual(intention["action_name"], "empty_trash")
        self.assertEqual(intention["action_args"], {})

    def test_arguments_are_extracted_from_local_commands(self):
        intention = _local_intention("Turn the volume up to 80")

        self.assertEqual(intention["action_name"], "set_volume")
        self.assertEqual(intention["action_args"], {"level": 80})

    def test_unrecognized_request_is_not_guessed(self):
        self.assertIsNone(_local_intention("Tell me a story about space"))


class WakeWordTests(unittest.TestCase):
    def test_matches_wake_word_variants(self):
        for text in (
            "caspian",
            "hey caspian",
            "the caspian",
            "hey caspian what time is it",
            "cassian are you there",
        ):
            with self.subTest(text=text):
                self.assertTrue(wake_word_matches(text, "caspian"))

    def test_ignores_unrelated_speech(self):
        for text in ("what time is it", "casino night", "open safari", "hello there"):
            with self.subTest(text=text):
                self.assertFalse(wake_word_matches(text, "caspian"))

    def test_custom_wake_word_uses_last_word(self):
        self.assertTrue(wake_word_matches("hey jarvis", "hey jarvis"))
        self.assertFalse(wake_word_matches("hey caspian", "hey jarvis"))

    def test_wait_for_wake_word_returns_when_partial_result_matches(self):
        class FakeStream:
            reads = 0

            def read(self, size, exception_on_overflow=False):
                self.reads += 1
                return b"\x00" * size

        class FakeRecognizer:
            def __init__(self):
                self.partials = iter(["hello there", "the caspian"])

            def AcceptWaveform(self, data):
                return False

            def PartialResult(self):
                return '{"partial": "%s"}' % next(self.partials)

        class FakeMic:
            def __init__(self, source):
                self.source = source

            def __enter__(self):
                return self.source

            def __exit__(self, *args):
                return False

        source = type("Source", (), {"stream": FakeStream()})()
        with (
            patch.object(
                wake_word_module, "_create_recognizer", return_value=FakeRecognizer()
            ),
            patch.object(
                wake_word_module, "_microphone", return_value=FakeMic(source)
            ) as microphone,
        ):
            self.assertTrue(wait_for_wake_word("caspian"))

        microphone.assert_called_once_with(sample_rate=16000)
        self.assertEqual(source.stream.reads, 2)

    def test_microphone_failure_becomes_voice_input_error(self):
        with (
            patch.object(
                wake_word_module,
                "_create_recognizer",
                return_value=MagicMock(),
            ),
            patch.object(
                wake_word_module, "_microphone", side_effect=OSError("no mic")
            ),
        ):
            with self.assertRaises(audio_io.VoiceInputError):
                wait_for_wake_word("caspian")


class WakeWordLoopTests(unittest.TestCase):
    @patch("main.wait_for_wake_word", side_effect=[None, KeyboardInterrupt])
    @patch("main.listen", return_value="tell me a joke")
    @patch("main._play_chime")
    @patch("main.speak")
    def test_wake_word_mode_chimes_then_handles_command(
        self, speak, chime, listen, wait
    ):
        brain = RecordingBrain({"type": "chat", "response": "Hi there."})

        run_wake_word_mode(brain)

        chime.assert_called_once()
        listen.assert_called_once_with(calibration_seconds=0.3)
        self.assertIn("Hi there.", [call.args[0] for call in speak.call_args_list])

    @patch("main.wait_for_wake_word", side_effect=[None, KeyboardInterrupt])
    @patch("main.listen", return_value="")
    @patch("main._play_chime")
    @patch("main.speak")
    def test_wake_word_mode_prompts_when_no_command_was_heard(
        self, speak, chime, listen, wait
    ):
        brain = RecordingBrain({"type": "chat", "response": "unused"})

        run_wake_word_mode(brain)

        self.assertIn(
            "I didn't catch that. Say Hey Caspian and try again.",
            [call.args[0] for call in speak.call_args_list],
        )

    @patch(
        "main.wait_for_wake_word",
        side_effect=[audio_io.VoiceInputError("mic busy"), KeyboardInterrupt],
    )
    @patch("main.time.sleep")
    @patch("main.speak")
    def test_wake_word_mode_keeps_running_after_voice_error(
        self, speak, sleep, wait
    ):
        run_wake_word_mode(RecordingBrain({"type": "chat", "response": "unused"}))

        sleep.assert_called_once_with(5.0)
        self.assertEqual(wait.call_count, 2)


class SingleInstanceTests(unittest.TestCase):
    def test_second_instance_cannot_take_the_lock_until_first_releases(self):
        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / "caspian.lock"
            first = main_module._acquire_instance_lock(lock_path)
            self.assertIsNotNone(first)
            try:
                self.assertIsNone(main_module._acquire_instance_lock(lock_path))
            finally:
                first.close()

            second = main_module._acquire_instance_lock(lock_path)
            self.assertIsNotNone(second)
            second.close()


class MacOSPackagingTests(unittest.TestCase):
    def test_launch_agent_runs_app_bundle_and_restarts_after_errors(self):
        plist = build_agent_plist(project_root=Path("/tmp/My Project"))

        self.assertIs(plist["RunAtLoad"], True)
        self.assertEqual(plist["KeepAlive"], {"SuccessfulExit": False})
        self.assertEqual(
            plist["ProgramArguments"][0],
            "/tmp/My Project/Caspian.app/Contents/MacOS/Caspian",
        )
        self.assertEqual(plist["ThrottleInterval"], 10)

    def test_build_macos_app_creates_native_launcher_and_plist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "My Project"
            python = project / "venv" / "bin" / "python"
            framework_python = root / "framework-python"
            framework_python.touch()
            python.parent.mkdir(parents=True)
            python.symlink_to(framework_python)
            output = root / "Caspian.app"

            source = launcher_source(project, python, root / "logs")
            self.assertIn(f'"{project}"', source)
            self.assertIn(f'"{python}"', source)
            self.assertNotIn(str(framework_python), source)

            build_app(
                output=output,
                project_root=project,
                python_path=python,
                log_dir=root / "logs",
            )

            launcher = output / "Contents" / "MacOS" / "Caspian"
            self.assertTrue(os.access(launcher, os.X_OK))
            binary = launcher.read_bytes()
            self.assertIn(str(python).encode(), binary)
            self.assertNotIn(str(framework_python).encode(), binary)
            with open(output / "Contents" / "Info.plist", "rb") as plist_file:
                info = plistlib.load(plist_file)
            self.assertIs(info["LSUIElement"], True)
            self.assertEqual(info["CFBundleExecutable"], "Caspian")
            self.assertIn("NSMicrophoneUsageDescription", info)


class LocalBrainTests(unittest.TestCase):
    def _local_brain(self, **env):
        values = {
            "CASPIAN_BRAIN_BACKEND": "local",
            "CASPIAN_OLLAMA_MODEL": "qwen2.5:3b",
        }
        values.update(env)
        with patch.dict(os.environ, values):
            return CaspianBrain()

    def test_local_backend_initializes_and_chats_with_ollama(self):
        brain = self._local_brain()
        client = MagicMock()
        client.list_models.return_value = ["qwen2.5:3b"]
        client.chat.return_value = {"role": "assistant", "content": "Hello locally."}

        with patch("core.brain.OllamaClient", return_value=client) as client_class:
            intention = brain.think("Tell me a story.")

        self.assertEqual(intention, {"type": "chat", "response": "Hello locally."})
        client_class.assert_called_once_with(
            "http://127.0.0.1:11434", "qwen2.5:3b", 90.0
        )
        messages = client.chat.call_args.args[0]
        self.assertEqual(messages[0], {"role": "system", "content": SYSTEM_PROMPT})
        self.assertEqual(messages[-1], {"role": "user", "content": "Tell me a story."})
        self.assertEqual(client.chat.call_args.kwargs["tools"], OLLAMA_TOOLS)

    def test_local_backend_tool_call_and_action_result_round_trip(self):
        brain = self._local_brain()
        client = MagicMock()
        client.list_models.return_value = ["qwen2.5:3b"]
        client.chat.side_effect = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "open_app",
                            "arguments": {"app_name": "Safari"},
                        }
                    }
                ],
            },
            {"role": "assistant", "content": "Safari is open."},
        ]

        with patch("core.brain.OllamaClient", return_value=client):
            intention = brain.think("Could you launch the browser called Safari?")
            confirmation = brain.report_action_result("open_app", "Opening Safari.")

        self.assertEqual(intention["type"], "action")
        self.assertEqual(intention["action_name"], "open_app")
        self.assertEqual(intention["action_args"], {"app_name": "Safari"})
        self.assertEqual(confirmation, "Safari is open.")
        sent_messages = client.chat.call_args.args[0]
        self.assertEqual(
            sent_messages[-1],
            {"role": "tool", "tool_name": "open_app", "content": "Opening Safari."},
        )

    def test_local_backend_parses_json_string_arguments(self):
        brain = self._local_brain()
        client = MagicMock()
        client.list_models.return_value = ["qwen2.5:3b"]
        client.chat.return_value = {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": "set_volume",
                        "arguments": '{"level": 40}',
                    }
                }
            ],
        }

        with patch("core.brain.OllamaClient", return_value=client):
            intention = brain.think("Could you make the sound quieter?")

        self.assertEqual(intention["action_name"], "set_volume")
        self.assertEqual(intention["action_args"], {"level": 40})

    def test_local_backend_strips_thinking_blocks_from_spoken_text(self):
        brain = self._local_brain()
        client = MagicMock()
        client.list_models.return_value = ["qwen2.5:3b"]
        client.chat.return_value = {
            "role": "assistant",
            "content": "<thi" + "nk>hidden reasoning</thi" + "nk>Hello there.",
        }

        with patch("core.brain.OllamaClient", return_value=client):
            intention = brain.think("Say hello.")

        self.assertEqual(intention["response"], "Hello there.")

    def test_local_backend_reports_missing_model(self):
        brain = self._local_brain()
        client = MagicMock()
        client.list_models.return_value = ["llama3.2:3b"]

        with patch("core.brain.OllamaClient", return_value=client):
            intention = brain.think("Tell me a story.")

        self.assertIn("ollama pull qwen2.5:3b", intention["response"])
        client.chat.assert_not_called()

    def test_local_backend_reports_unavailable_server_without_crashing(self):
        brain = self._local_brain()
        client = MagicMock()
        client.list_models.side_effect = OllamaError("Could not reach Ollama")

        with patch("core.brain.OllamaClient", return_value=client):
            first = brain.think("Tell me a story.")
            second = brain.think("Tell me another.")

        self.assertIn("local Ollama model is unavailable", first["response"])
        self.assertEqual(first, second)
        client.list_models.assert_called_once()

    def test_auto_backend_falls_back_to_gemini_when_local_unavailable(self):
        with patch.dict(
            os.environ,
            {
                "CASPIAN_BRAIN_BACKEND": "auto",
                "GEMINI_API_KEY": "test-key",
            },
        ):
            brain = CaspianBrain()
        client = MagicMock()
        client.list_models.side_effect = OllamaError("offline")
        genai = MagicMock()
        tools_module = MagicMock(CASPIAN_TOOLS=[])

        with (
            patch("core.brain.OllamaClient", return_value=client),
            patch(
                "core.brain.importlib.import_module",
                side_effect=[genai, tools_module],
            ),
        ):
            brain.think("Tell me a story.")

        genai.GenerativeModel.assert_called_once()
        self.assertEqual(brain._active_backend, "gemini")


class PushToTalkTests(unittest.TestCase):
    @patch("core.audio_io._microphone")
    @patch("core.audio_io.keyboard.Listener")
    def test_untrusted_global_keyboard_listener_fails_without_opening_mic(
        self, listener_class, microphone
    ):
        listener = listener_class.return_value
        listener.IS_TRUSTED = False

        with self.assertRaisesRegex(
            audio_io.VoiceInputError,
            "has not trusted this Python process",
        ):
            listen_push_to_talk()

        microphone.assert_not_called()
        listener.stop.assert_called_once()

    @patch("core.audio_io._microphone")
    @patch("core.audio_io.keyboard.Listener")
    @patch("core.audio_io.sr.Recognizer")
    def test_microphone_opens_only_after_shortcut_and_closes_on_release(
        self, recognizer_class, listener_class, microphone
    ):
        listener = listener_class.return_value
        source = MagicMock()
        source.CHUNK = 1024
        source.SAMPLE_RATE = 16000
        source.SAMPLE_WIDTH = 2
        callbacks = {}
        events = []

        def start_listener():
            callbacks.update(listener_class.call_args.kwargs)
            def canonical(key):
                if key == audio_io.keyboard.Key.ctrl_l:
                    return audio_io.keyboard.Key.ctrl
                if key == audio_io.keyboard.Key.alt_l:
                    return audio_io.keyboard.Key.alt
                if key == audio_io.keyboard.Key.space:
                    return audio_io.keyboard.KeyCode.from_vk(
                        audio_io.keyboard.Key.space.value.vk
                    )
                return key

            listener.canonical.side_effect = canonical
            callbacks["on_press"](audio_io.keyboard.Key.space)
            callbacks["on_release"](audio_io.keyboard.Key.space)
            microphone.assert_not_called()
            callbacks["on_press"](audio_io.keyboard.Key.ctrl_l)
            callbacks["on_press"](audio_io.keyboard.Key.alt_l)
            callbacks["on_press"](audio_io.keyboard.Key.space)
            events.append("shortcut")

        def open_microphone():
            events.append("microphone")
            return source

        def read_frame(_chunk_size):
            events.append("frame")
            callbacks["on_release"](audio_io.keyboard.Key.space)
            return b"\x00" * 2048

        listener.start.side_effect = start_listener
        listener.wait.return_value = None
        source.stream.read.side_effect = read_frame
        microphone.return_value.__enter__.side_effect = open_microphone
        recognizer_class.return_value.recognize_google.return_value = "set a timer"

        self.assertEqual(listen_push_to_talk(), "set a timer")
        self.assertEqual(events, ["shortcut", "microphone", "frame"])
        recognizer_class.return_value.recognize_google.assert_called_once()
        listener.stop.assert_called_once()
        listener.join.assert_called_once()


if __name__ == "__main__":
    unittest.main()
