# Changelog

## 1.2.0

Tells speakers apart far better, keeps names consistent across a series, and runs in Docker.

- **Docker:** `docker compose up -d` runs SubBridge on any computer that has Docker. Settings, models and subtitles are kept in a volume.
- **Faster, simpler install:** setup now uses uv with locked package versions. On Windows, Python no longer has to be installed first.
- **Faster processing:** subtitles are burned in with the Intel graphics chip when available, independent AI requests such as review run three at a time, and speakers are told apart while the AI restores punctuation. Translation itself still runs in order, so each batch sees the lines before it.
- **Better speaker detection:** the new default model, Nemotron-3, found 6 to 7 voices instead of 22 in our test film (about 6 characters) and is almost twice as fast.
- **Optional transcription on Intel graphics (`WHISPER_INTEL=1`):** 2.4 times faster on 12 minutes of clear Vietnamese speech, with about the same accuracy. It is off by default because a noisy film may get more errors.
- **Choose your models** in Settings, with the strengths of each one: Whisper, the very fast Parakeet, PhoWhisper for Vietnamese, and two speaker models.
- **Series:** episodes with the same series name share characters, forms of address and terminology.
- **Cleaner subtitles:** edges move to nearby shot changes, and lines that sound like music are marked for review. Optionally, a second model checks the transcription.

### Install or update

Download `SubBridge-1.2.0.zip` below, extract it to a permanent folder and double-click `SubBridge.cmd`; it sets up everything it needs, including Python. With Docker, run `docker compose up -d` in that folder instead and open http://127.0.0.1:8766.

To update, stop SubBridge first, then copy `.env` and the `data` folder from your old folder into the new one. Reload the browser extension from the new `extension` folder. New models are downloaded the first time they are used.

### Known limitations

- Noisy films still contain many errors: 27% to 32% of words were wrong in full runs on a 12-minute action film. Check the result before publishing it.
- Series memory was tested on two very short episodes only, and no full film has been translated with this version yet.
- Speaker detection was measured on one film and a few short clips. Nemotron-3 handles up to 8 people.
- Tested on Windows and in Docker on Windows. Linux, macOS and ARM computers are untested.

## 1.1.0

Translate with almost any AI, including free chat websites.

- **Any AI app by copy and paste:** choose `chat`, copy the prompt into any AI app and paste the answer back. One button copies the prompt and opens ChatGPT, Claude, Gemini or DeepSeek; another pastes and sends the answer.
- **More signed-in tools without an API key:** Gemini CLI, GitHub Copilot CLI, Qwen Code and OpenCode, all with their tools turned off.
- **More API services:** 17 new ones, plus `custom` for any other OpenAI-style API.
- **Find available AI** in Settings lists what is ready on your machine. The provider test now shows why a tool failed, for example when its quota is used up.

### Install or update

Install [Python 3.11 or later](https://www.python.org/downloads/), download `SubBridge-1.1.0.zip` below, extract it to a permanent folder and double-click `SubBridge.cmd`. To update, stop SubBridge first, then copy `.env` and the `data` folder from your old folder into the new one. Reload the browser extension from the new `extension` folder.

### Known limitations

- Gemini CLI, Copilot CLI, Qwen Code and OpenCode were tested against a fake AI server, not with real accounts. The API services were not used for real translations.
- Copy and paste was tested with scripted answers, not on the real chat websites. It is not available for live subtitles, word lookup or the command line.
- Tested on Windows only.

## 1.0.0

First release. SubBridge creates, translates and dubs subtitles for video and audio. Speech recognition runs on your own computer; an AI provider of your choice translates.

### Highlights

- **Context-aware translation:** the AI reads the dialogue first, then keeps names, forms of address and terminology consistent.
- **Editor in the browser:** edit text and timing, drag lines on a waveform, undo, and retranslate a single line. Doubtful lines are marked.
- **Chrome and Edge extension:** subtitles on top of the video you are watching, live subtitles for any tab, and a learning mode that explains a word in its sentence.
- **Dubbing:** voice-over or replacement of the original voices, with a voice for each speaker.
- **Inputs and outputs:** video, audio, links and existing subtitles in; SRT, VTT, MKV or burned-in video out.
- **Interface in English and Vietnamese.**

### Install on Windows

1. Install [Python 3.11 or later](https://www.python.org/downloads/) and tick **Add python.exe to PATH**.
2. Download `SubBridge-1.0.0.zip` below and extract it to a permanent folder.
3. Double-click `SubBridge.cmd`. The first start installs the required packages, which takes several minutes. Windows may warn about a downloaded file, because the script is not signed.
4. For translation, sign in to Claude Code or add an API key under **Settings**. Subtitles in the original language need no AI provider.

The speech model (about 1.6 GB) is downloaded with your first video.

**Browser extension:** it is already in the `extension` folder. Open `chrome://extensions` or `edge://extensions`, turn on **Developer mode**, press **Load unpacked** and choose that folder. `SubBridge-extension-1.0.0.zip` contains only the extension; extract it before loading.

### Known limitations

- Tested on Windows only. Linux, macOS and GPU use are untested.
- Noisy films still contain errors: 27% of words were wrong on a 12-minute action film. Check the result before publishing it.
- Live subtitles run several seconds behind the speech.
- DRM-protected services such as Netflix are not supported.

See [What has been tested](https://github.com/QuangTQV/sub-bridge#what-has-been-tested) for details.
