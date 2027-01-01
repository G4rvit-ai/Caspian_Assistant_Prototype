# 🤖 Caspian Assistant

A macOS desktop voice assistant. By default, hold **Control+Option+Space** while speaking via push-to-talk; the microphone opens only while the shortcut is held. An optional always-listening wake-word mode ("Hey Caspian") runs offline with Vosk. Command transcription uses Google's speech-recognition service. General conversation and flexible command interpretation can run either on a local model via [Ollama](https://ollama.com) (private and offline, no API key) or in the cloud with Gemini.

## Features

- 🎙️ **Push-to-Talk (default)** — Hold **Control+Option+Space** while speaking; the microphone only opens while the shortcut is held
- 🗣️ **Optional Wake Word ("Hey Caspian")** — Set `CASPIAN_VOICE_MODE="wake"` to listen in the background with an offline Vosk model, chime when called, then capture your command
- 🖥️ **Standalone App** — Build a double-clickable `Caspian.app` and optionally install a login agent
- 🧠 **Conversation Memory** — Multi-turn conversations; Caspian remembers context
- 🔊 **Voice I/O** — Listens via your microphone, speaks via macOS, Piper, or Kokoro text-to-speech
- ⌨️ **Text Mode** — Use `--text` flag to type commands instead of speaking
- 🔧 **System Control** — 12 built-in macOS actions (see below)
- 🧰 **Local Commands** — Common controls such as time, battery, app launch, volume, and brightness work without an API key
- 🧠 **Local Model Option** — Run conversation and tool calling on your Mac with Ollama, fully offline and without an API key
- ⚡ **Powered by Gemini** — Optionally use Google's Gemini 2.0 Flash for cloud responses

In the default push-to-talk mode, Caspian opens the microphone only while **Control+Option+Space** is held and needs Input Monitoring/Accessibility permission for the keyboard listener. With `CASPIAN_VOICE_MODE="wake"`, Caspian keeps the microphone open in the background while it waits for **"Caspian"** (so the macOS microphone indicator stays on). While waiting, audio is processed on-device by Vosk and is not uploaded. Once it hears the wake word, it plays a short chime and records your next sentence; the command is sent to Google's recognition service for transcription, then handled by local commands and the configured brain backend. If a turn fails (for example the network is down during transcription), wake-word mode logs the error, waits a few seconds, and keeps listening instead of exiting.

Common system commands work without a brain backend. General conversation requires either the local Ollama model or a `GEMINI_API_KEY`.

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

### 4. Choose a brain backend

Copy the environment template:
```bash
cp .env.example .env
```

**Option A — Local model with Ollama (offline, no API key):**
```bash
brew install ollama
brew services start ollama
ollama pull qwen2.5:3b
```
Then set these values in `.env`:
```env
CASPIAN_BRAIN_BACKEND="local"
CASPIAN_OLLAMA_MODEL="qwen2.5:3b"
CASPIAN_OLLAMA_HOST="http://127.0.0.1:11434"
```
`qwen2.5:3b` is a small tool-capable model that runs comfortably on an 8 GB Apple Silicon Mac. You can try a larger model (for example `qwen3:4b` or `llama3.2:3b`) if you have more memory, or a smaller one (`qwen2.5:1.5b`) on tighter machines. The first reply after starting Ollama loads the model into memory and takes a few seconds longer.

Use `CASPIAN_BRAIN_BACKEND="auto"` to prefer Ollama when it is running and fall back to Gemini when it is not.

**Option B — Gemini (cloud):**
Paste your [Gemini API key](https://aistudio.google.com/app/apikey) into `.env`:
```env
GEMINI_API_KEY=your_actual_api_key_here
CASPIAN_BRAIN_BACKEND="gemini"
```

### 5. (Optional) Download the offline wake-word model

```bash
mkdir -p models
curl -L -o /tmp/vosk-model-small-en-us-0.15.zip \
  https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
unzip -q /tmp/vosk-model-small-en-us-0.15.zip -d models
```

Only needed if you enable always-listening wake-word mode (`CASPIAN_VOICE_MODE="wake"` or `--wake`). The model is about 40 MB. Vosk itself is installed with `requirements.txt`.

### 6. Run Caspian

**Voice mode** (push-to-talk, microphone + speaker):
```bash
./venv/bin/python main.py
```

Hold **Control+Option+Space**, speak your command (for example "what time is it?"), then release to send it. The microphone is not open between commands. For the optional always-listening wake-word mode:
```bash
./venv/bin/python main.py --wake
```

**Standalone app (double-click, no Terminal window)**:
```bash
./venv/bin/python scripts/build_macos_app.py
```
This creates `Caspian.app` in the project folder. Double-click it in Finder, or drag it to `/Applications` or the Dock. It runs in the background without a Dock icon, logs to `~/Library/Logs/Caspian/assistant.log`, and uses the project's `venv`. You can also launch from Terminal with `Start Caspian.command`.

**Start Caspian automatically at login** (one-time setup; runs as a background voice assistant):
```bash
./venv/bin/python scripts/macos_launch_agent.py install
```
The agent starts at login, restarts after a crash, and waits 10 seconds between restarts. A clean exit (say "goodbye", or Ctrl-C in a manual terminal) stops it until the next login or app launch. Only one Caspian process runs at a time; opening `Caspian.app` while the background agent is already running just prints "Caspian is already running in the background" and exits.

If the project or virtual environment is inside iCloud Drive, create/use a Python environment outside the synced folder and pass its interpreter with `--python /absolute/path/to/python`. Better yet, move the project out of iCloud Drive; macOS adds extended attributes that can interfere with native packages and app bundles. This avoids slow native-package imports from on-demand synced files.

macOS may require microphone permission for the project interpreter (and for `Caspian.app`). Launch the app once from Finder or run `./venv/bin/python main.py --test-mic` in Terminal to trigger the permission prompt. Logs are written to `~/Library/Logs/Caspian/assistant.log` and `assistant-error.log`. To check or remove the login agent:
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
│   ├── audio_io.py      # Mic input, push-to-talk, TTS output
│   ├── wake_word.py     # Offline Vosk wake-word ("Hey Caspian") listener
│   ├── brain.py         # Local/Gemini AI with function calling & memory
│   ├── local_brain.py   # Ollama client and local tool declarations
│   ├── gemini_tools.py  # Gemini function declarations
│   └── actions.py       # macOS system actions (12 built-in)
├── scripts/
│   ├── macos_launch_agent.py # Login agent installer
│   └── build_macos_app.py    # Builds double-clickable Caspian.app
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
| `CASPIAN_BRAIN_BACKEND` | Brain backend: `local` (Ollama), `gemini`, or `auto` (Ollama first, Gemini fallback) | `gemini` |
| `CASPIAN_OLLAMA_MODEL` | Ollama model name used by the local backend | `qwen2.5:3b` |
| `CASPIAN_OLLAMA_HOST` | Ollama server URL | `http://127.0.0.1:11434` |
| `CASPIAN_OLLAMA_TIMEOUT_SECONDS` | Maximum wait for each local model request (1–300 seconds) | `90` |
| `GEMINI_API_KEY` | Your Google Gemini API key (required only for the Gemini backend) | *unset* |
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
| `CASPIAN_VOICE_MODE` | `ptt` (push-to-talk, mic opens only while the shortcut is held) or `wake` (always listening for the wake word) | `ptt` |
| `CASPIAN_WAKE_WORD` | Wake word used in voice mode; close homophones are also accepted | `caspian` |
| `CASPIAN_VOSK_MODEL` | Path to the Vosk wake-word model directory | `models/vosk-model-small-en-us-0.15` |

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
- Ollama with a tool-capable model for the local backend, **or** a Gemini API key for the cloud backend (general conversation; both are optional for common local commands)
- The Vosk wake-word model in `models/` only if you enable always-listening wake-word mode (`CASPIAN_VOICE_MODE="wake"`)
- A working microphone (for voice mode)
- Microphone access enabled for your terminal/Python app in macOS Privacy & Security settings
- The optional `brightness` command-line utility for display-brightness control

