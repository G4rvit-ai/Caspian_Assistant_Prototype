# 🤖 Caspian Assistant

A macOS desktop voice assistant. Voice capture is push-to-talk; transcription uses Google's speech-recognition service after you release the shortcut. Gemini powers general conversation and flexible command interpretation.

## Features

- 🎙️ **Push-to-Talk** — Hold **Control+Option+Space** while speaking; release the keys to send your command
- 🧠 **Conversation Memory** — Multi-turn conversations; Caspian remembers context
- 🗣️ **Voice I/O** — Listens via your microphone, speaks via macOS text-to-speech
- ⌨️ **Text Mode** — Use `--text` flag to type commands instead of speaking
- 🔧 **System Control** — 12 built-in macOS actions (see below)
- 🧰 **Local Commands** — Common controls such as time, battery, app launch, volume, and brightness work without a Gemini key
- ⚡ **Powered by Gemini** — Google's Gemini 2.0 Flash for fast, smart responses

While waiting for the shortcut, Caspian does not open the microphone; it monitors only keyboard events. The microphone is opened while **Control+Option+Space** is held and closed when the keys are released. The captured command is then sent to Google's recognition service for transcription. With `GEMINI_API_KEY` configured, recognized requests are also sent to Gemini. macOS may require Input Monitoring permission for the Python interpreter so the global shortcut can be detected. Use `--text` mode if you prefer not to use the microphone.
Without `GEMINI_API_KEY`, Caspian can still perform common system commands, but general conversation and flexible command interpretation require Gemini.

## Supported Commands

| Command | What It Does |
|---------|-------------|
| Open apps | *"Open Safari"*, *"Launch Spotify"* |
| Time & Date | *"What time is it?"*, *"What's today's date?"* |
| Volume | *"Set volume to 50"*, *"Turn the volume up to 80"* |
| Battery | *"How's my battery?"*, *"Battery status"* |
| Screenshot | *"Take a screenshot"* |
| Web Search | *"Search for Python tutorials"* |
| Brightness | *"Set brightness to 70"* |
| Lock Screen | *"Lock my screen"* |
| Empty Trash | *"Empty the trash"* (asks for confirmation) |
| Dark Mode | *"Toggle dark mode"*, *"Switch to dark mode"* |
| System Stats | *"How's my system doing?"*, *"CPU usage"* |
| Chat | Ask anything — Caspian can hold a conversation |

## Setup

### 1. Clone the repo
```bash
git clone https://github.com/G4rvit-ai/Caspian_Assistant_Prototype.git
cd Caspian_Assistant_Prototype
```

On macOS, keep the project and its virtual environment outside iCloud Drive or other on-demand synced folders. Native Python dependencies and Piper voice models can stall while those folders hydrate files.

### 2. Create a virtual environment
```bash
python3 -m venv venv
```

### 3. Install dependencies
```bash
./venv/bin/python -m pip install -r requirements.txt
```

### 4. Set up your API key
```bash
cp .env.example .env
```
Edit `.env` and paste your [Gemini API key](https://aistudio.google.com/app/apikey):
```
GEMINI_API_KEY=your_actual_api_key_here
```

### 5. Run Caspian

**Voice mode** (microphone + speaker):
```bash
./venv/bin/python main.py
```

You can also launch voice mode by double-clicking `Start Caspian.command` in Finder. This opens Terminal and starts Caspian; close the Terminal window or say an exit phrase to stop it. To avoid launching Terminal yourself after every sign-in, see the optional login-agent setup below.

**Start Caspian automatically at login** (one-time setup; runs as a background voice assistant):
```bash
./venv/bin/python scripts/macos_launch_agent.py install
```

If the project or virtual environment is inside iCloud Drive, create/use a Python environment outside the synced folder and pass its interpreter with `--python /absolute/path/to/python`. This avoids slow native-package imports from on-demand synced files.

macOS may require microphone permission for the project interpreter. Logs are written to `~/Library/Logs/Caspian/assistant.log` and `assistant-error.log`. To check or remove the login agent:
```bash
./venv/bin/python scripts/macos_launch_agent.py status
./venv/bin/python scripts/macos_launch_agent.py uninstall
```

**Text mode** (type commands in terminal):
```bash
./venv/bin/python main.py --text
```

**List microphone inputs**:
```bash
./venv/bin/python main.py --list-mics
```

**Test the selected microphone** (records a short phrase in memory, sends it to Google for transcription, and does not save the audio):
```bash
./venv/bin/python main.py --test-mic
```

## Project Structure

```
Caspian_Assistant_Prototype/
├── main.py              # Entry point & main loop
├── core/
│   ├── __init__.py
│   ├── audio_io.py      # Mic input, TTS output, wake word detection
│   ├── brain.py         # Gemini AI with function calling & memory
│   ├── gemini_tools.py  # Gemini function declarations
│   └── actions.py       # macOS system actions (12 built-in)
├── requirements.txt
├── requirements-piper.txt # Optional offline Piper TTS runtime
├── requirements-kokoro.txt # Optional Kokoro TTS runtime
├── tests/
├── .env.example
└── .gitignore
```

## Configuration

| Environment Variable | Description | Default |
|---------------------|-------------|---------|
| `GEMINI_API_KEY` | Your Google Gemini API key | *required* |
| `CASPIAN_GEMINI_TIMEOUT_SECONDS` | Maximum wait for each Gemini request (1–120 seconds) | `30` |
| `CASPIAN_TTS_ENGINE` | Speech output engine: `macos`, `piper`, or `kokoro` | `macos` |
| `CASPIAN_ACCENT` | macOS voice accent: `american`, `british`, or `australian` (`aussie` is also accepted) | `american` (`Samantha`) |
| `CASPIAN_VOICE` | Optional custom macOS voice; used only when `CASPIAN_ACCENT` is blank. Run `say -v '?'` to list installed voices. | `Samantha` |
| `CASPIAN_PIPER_MODEL` | Path to a Piper `.onnx` model (and its `.onnx.json` config) | *unset* |
| `CASPIAN_KOKORO_VOICE` | Kokoro voice preset | `bm_george` |
| `CASPIAN_MIC_DEVICE` | Input-capable microphone name or index from `--list-mics`; blank uses macOS default | *system default* |
| `CASPIAN_MIC_CALIBRATION_SECONDS` | Ambient-noise calibration time before listening (0–5 seconds) | `1.0` |
| `CASPIAN_MIC_ENERGY_THRESHOLD` | Optional fixed sensitivity threshold; blank enables automatic adjustment | *automatic* |
| `CASPIAN_STT_LANGUAGE` | Google speech-recognition language/locale (for example `en-IN`, `en-US`, `en-GB`) | `en-IN` |
| `CASPIAN_STT_TIMEOUT_SECONDS` | Maximum wait for each Google speech-recognition request (1–120 seconds) | `15` |

The mic test prints the input device, recording stage, captured duration, signal level, transcription stage, and transcript so you can tell where it is waiting. Audio capture is limited to 10 seconds waiting for speech and 8 seconds of speech; Google transcription has a 15-second timeout by default. It asks you to say a full sentence, not only "Caspian." The default transcription locale is Indian English (`en-IN`); set `CASPIAN_STT_LANGUAGE` in `.env` to `en-US` or `en-GB` if that better matches your speech. If Caspian misses speech, choose a headset input listed by `--list-mics`, run `--test-mic`, and check the input level in **System Settings → Sound → Input**. Devices without input channels are omitted from the list.

Put `CASPIAN_MIC_DEVICE` in the project's `.env` file using an actual device name or index, for example `CASPIAN_MIC_DEVICE="3"`. Do not type the example placeholder as a standalone terminal command. Ambient noise is calibrated before each listening turn, and a failed transcription is retried once. To let Caspian pick up quieter speech, try `CASPIAN_MIC_ENERGY_THRESHOLD="150"`; lower values are more sensitive but may also pick up background noise. Usually leave this blank for automatic adjustment.

If voice mode cannot open the input, allow microphone access for the app launching Python (for example, VS Code or Terminal) in **System Settings → Privacy & Security → Microphone**. If the default input is not the mic you want, set `CASPIAN_MIC_DEVICE` to an exact device name or index from `--list-mics`.

Common system commands are matched locally before Gemini, so they still work if Gemini is unavailable. Gemini loads only when Caspian needs a general conversation or an unsupported command.

In VS Code, select the project interpreter at `venv/bin/python` (`Cmd+Shift+P` → **Python: Select Interpreter**). Avoid installing this project's requirements into Anaconda's `base` environment; use the explicit `./venv/bin/python -m pip ...` commands above.

### Optional Piper voices

The default macOS voice needs no model download. To use Piper offline, install its optional runtime:

```bash
./venv/bin/python -m pip install -r requirements-piper.txt
```

Choose and download a Piper voice from the [official voice catalog](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md). Use a voice that is not intended to imitate a named character or person, and check the license for that specific voice. Keep the `.onnx` model and matching `.onnx.json` file together, then set `.env`:

```env
CASPIAN_TTS_ENGINE="piper"
CASPIAN_PIPER_MODEL="models/your-voice.onnx"
```

Piper runs locally and plays generated audio with macOS `afplay`. The Piper runtime is GPL-3.0-or-later; review its terms before redistributing an application that bundles it. Voice-model licenses are separate.

The macOS accent setting selects Samantha (American), Daniel (British), or Karen (Australian). It overrides `CASPIAN_VOICE` when set. With Piper, the accent comes from the Piper model itself; choose a model with the accent you want.

### Optional Kokoro voices

Install the optional Kokoro runtime into the project's virtual environment:

```bash
brew install espeak-ng
./venv/bin/python -m pip install -r requirements-kokoro.txt
```

On macOS, Kokoro uses eSpeak NG for phonemization. Caspian uses Homebrew's eSpeak NG library and phoneme data when available. Kokoro downloads its model assets when first used and needs internet access for that initial setup. The optional requirements pin a compatible Transformers 4.x release; avoid upgrading Transformers to 5.x until Kokoro compatibility and startup performance are verified. Choose an available Kokoro voice preset with `CASPIAN_KOKORO_VOICE`; the Piper model path is not used by Kokoro. Kokoro uses PyTorch and may require a substantial download.

## Requirements

- macOS (uses native `say`, `osascript`, and `screencapture`)
- Python 3.10+
- A Gemini API key for general conversation (optional for common local commands)
- A working microphone (for voice mode)
- Microphone access enabled for your terminal/Python app in macOS Privacy & Security settings
- The optional `brightness` command-line utility for display-brightness control

