# 🤖 Caspian Assistant

A macOS desktop voice assistant. The app runs locally, while voice transcription uses Google's speech-recognition service. Gemini powers general conversation and flexible command interpretation.

## Features

- 🎙️ **Wake Word Activation** — Say **"Hey Caspian"** followed by a command, or say the wake word first and speak after the chime
- 🧠 **Conversation Memory** — Multi-turn conversations; Caspian remembers context
- 🗣️ **Voice I/O** — Listens via your microphone, speaks via macOS text-to-speech
- ⌨️ **Text Mode** — Use `--text` flag to type commands instead of speaking
- 🔧 **System Control** — 12 built-in macOS actions (see below)
- 🧰 **Local Commands** — Common controls such as time, battery, app launch, volume, and brightness work without a Gemini key
- ⚡ **Powered by Gemini** — Google's Gemini 2.0 Flash for fast, smart responses

Voice mode requires an internet connection for speech transcription. Speech audio is sent to Google's recognition service; with `GEMINI_API_KEY` configured, recognized requests are also sent to Gemini. Use `--text` mode if you prefer not to use the microphone.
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

**Text mode** (type commands in terminal):
```bash
./venv/bin/python main.py --text
```

**List microphone inputs**:
```bash
./venv/bin/python main.py --list-mics
```

## Project Structure

```
Caspian_Assistant_Prototype/
├── main.py              # Entry point & main loop
├── core/
│   ├── __init__.py
│   ├── audio_io.py      # Mic input, TTS output, wake word detection
│   ├── brain.py         # Gemini AI with function calling & memory
│   └── actions.py       # macOS system actions (12 built-in)
├── requirements.txt
├── requirements-piper.txt # Optional offline Piper TTS runtime
├── .env.example
└── .gitignore
```

## Configuration

| Environment Variable | Description | Default |
|---------------------|-------------|---------|
| `GEMINI_API_KEY` | Your Google Gemini API key | *required* |
| `CASPIAN_TTS_ENGINE` | Speech output engine: `macos` or `piper` | `macos` |
| `CASPIAN_VOICE` | macOS voice for TTS (run `say -v '?'` to list) | `Samantha` |
| `CASPIAN_PIPER_MODEL` | Path to a Piper `.onnx` model (and its `.onnx.json` config) | *unset* |
| `CASPIAN_MIC_DEVICE` | Microphone name or index from `--list-mics`; blank uses macOS default | *system default* |

If voice mode cannot open the input, allow microphone access for the app launching Python (for example, VS Code or Terminal) in **System Settings → Privacy & Security → Microphone**. If the default input is not the mic you want, set `CASPIAN_MIC_DEVICE` to an exact device name or index from `--list-mics`.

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

## Requirements

- macOS (uses native `say`, `osascript`, and `screencapture`)
- Python 3.10+
- A Gemini API key for general conversation (optional for common local commands)
- A working microphone (for voice mode)
- Microphone access enabled for your terminal/Python app in macOS Privacy & Security settings
- The optional `brightness` command-line utility for display-brightness control

## License

MIT
