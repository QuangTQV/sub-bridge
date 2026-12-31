# SubBridge

**English** | [Tiếng Việt](README.vi.md)

**Context-aware subtitles, translation and dubbing for video and audio.**

[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Tested on Windows](https://img.shields.io/badge/tested%20on-Windows-lightgrey)

SubBridge transcribes speech on your own machine with Whisper, then has an AI read through the dialogue before translating any of it. That keeps forms of address, names and terminology consistent from start to finish. You review and edit in the browser, then export SRT, VTT, a video with burned-in subtitles, or a dubbed video.

![The SubBridge subtitle editor: video on the left, original and translated text for each line on the right](docs/images/en/editor.png)

An example from a scene where a grandfather and grandson are fishing, translated into Vietnamese by Claude both ways:

| Original | Line by line | SubBridge |
| --- | --- | --- |
| He's heading for the bank. | Anh ấy đang đi về phía ngân hàng.<br>*("he" is a man, "bank" is a financial bank)* | Nó đang lao vào bờ kìa.<br>*("he" is the fish, "bank" is the shore)* |
| Then give him some. | Rồi cho anh ấy một ít.<br>*(give the man a little of something)* | Thì thả thêm dây cho nó.<br>*(let out more line)* |
| I'm losing him! | Tôi sắp mất anh ấy rồi!<br>*(neutral "I")* | Cháu sắp để sổng nó mất!<br>*("I" as a grandchild says it to a grandparent)* |

> [!NOTE]
> The web interface is available in English and Vietnamese. It follows your browser's language until you pick one with the button in the top right corner. Command-line help and log messages are still in Vietnamese only. Subtitles can be in any language that Whisper and your AI provider support.

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Installation](#installation)
- [Usage](#usage)
- [Browser extension](#browser-extension)
- [Dubbing](#dubbing)
- [Configuration](#configuration)
- [Difficult videos](#difficult-videos)
- [Measuring quality](#measuring-quality)
- [Privacy and security](#privacy-and-security)
- [What has been tested](#what-has-been-tested)
- [Limitations](#limitations)
- [Development](#development)
- [Acknowledgements](#acknowledgements)
- [License](#license)

## Features

- **Translates in context:** the AI first builds a profile of the video (plot, forms of address, terminology). You can edit the profile and retranslate without transcribing again.
- **Tells speakers apart:** starts a new subtitle when the speaker changes, and uses each person's role to choose how they address others.
- **Handles long videos:** the AI reads the whole dialogue in parts, splits batches at pauses, and records new names as it translates.
- **Looks at the picture when needed** (optional): lines such as "this thing" are translated with a frame from the video.
- **Dubs:** voice-over on top of the original audio, or replacement of the original voices while keeping the music. Each speaker gets a voice that you can choose and preview.
- **Finds buried speech:** quiet lines, and lines under music or explosions, are detected and transcribed again separately.
- **Flags doubtful lines:** marks places where the transcription is uncertain or possibly invented, so you don't have to check the whole film.
- **Stays readable:** breaks lines by sentence and meaning, including Japanese, Chinese and Thai, and shortens lines that go by too fast to read.
- **Full subtitle editor in the browser:** change timing by typing or by dragging on a waveform, split, merge, add, delete, edit source and translation, undo, preview on the video, and have the AI retranslate a single line. Hand-edited lines survive retranslation.
- **Custom subtitle styles:** font, size, color, outline and position, with a preview rendered exactly as it will be burned in.
- **Many outputs:** SRT, VTT, bilingual, MKV with switchable subtitles, or burned in with four built-in styles.
- **Many inputs:** video, audio, video links, `.srt`, `.vtt`, or subtitles already embedded in an MKV or MP4 file.
- **Browser extension** for Chrome and Edge: subtitles on top of the video you are watching, plus live subtitles for any tab.
- **Language learning:** click a word in the subtitles to see what it means in that sentence, pause after every line, and save words for Anki or Excel.
- **Resumes after interruptions:** stop at any time and continue later. Long films are transcribed in 10-minute parts and saved after each one.
- **No API key required:** works with a signed-in Claude Code.

## Screenshots

**Create subtitles** from a file or link, and choose the language, tone and output:

![The page for creating new subtitles](docs/images/en/home.png)

| Subtitle style, previewed on a real frame | A dubbing voice for each character |
| :---: | :---: |
| ![Panel for font, size, color and position with a preview image](docs/images/en/style.png) | ![Panel for choosing each character's voice and pitch, with preview buttons](docs/images/en/voices.png) |

<sub>Film shown in the screenshots: <a href="https://mango.blender.org">Tears of Steel</a>, (CC) Blender Foundation, licensed under <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>. The subtitles and translation were made by SubBridge.</sub>

## How it works

```mermaid
flowchart LR
    A[Video / audio / link] --> B[Speech recognition]
    B --> R[Find buried speech<br/>listen again, cross-check]
    R --> C[Speakers<br/>optional]
    C --> D[Line breaking]
    D --> E[Build profile:<br/>address, terminology]
    S[Existing subtitles] --> E
    E --> F[Translate, shorten]
    F --> G[You review and edit]
    G -->|edit profile, retranslate| F
    G --> H[SRT / VTT / video]
    G --> I[Dubbing]
```

## Installation

| | Best for | You need |
| --- | --- | --- |
| [Windows](#windows) | Using the Claude Code, Codex or other AI tools already signed in on your computer | Nothing else: the first start fetches [uv](https://docs.astral.sh/uv/), Python and the packages |
| [Docker](#docker) | The same setup on any computer that runs Docker | Docker with Compose 2 |
| [uv](#linux-and-macos) | Linux and macOS without Docker | uv |

Every option downloads about 1.6 GB for the speech recognition model with your first video. Translation needs an AI provider, see [Configuration](#configuration). Outside Docker, downloading from YouTube links also needs Node.js or Deno.

### Windows

Download `SubBridge-<version>.zip` from [Releases](https://github.com/QuangTQV/sub-bridge/releases/latest), extract it and double-click `SubBridge.cmd`. The first start installs everything into that folder.

To install from Git instead:

```powershell
git clone https://github.com/QuangTQV/sub-bridge.git
cd sub-bridge
./setup.ps1
.venv\Scripts\Activate.ps1
```

### Docker

```bash
git clone https://github.com/QuangTQV/sub-bridge.git
cd sub-bridge
docker compose up -d
```

Open http://127.0.0.1:8766. The browser extension works with it too. If SubBridge is already running outside Docker, quit it first, because both use the same port.

- **Your data:** settings, models and subtitles are kept in a Docker volume. `docker compose down` keeps it; `docker compose down -v` **deletes it**.
- **Command line:** mount the folder that holds your videos.

  ```bash
  docker compose run --rm -v "$PWD:/work" -w /work subbridge make film.mp4 --to vi
  ```

  The container runs as user 1000. On Linux, that user needs write access to the folder.
- **AI tools:** the container can't use tools installed on your computer. API keys and copy and paste work as usual. To add a tool, set `AI_TOOLS`, rebuild, then sign in once:

  ```bash
  echo 'AI_TOOLS=@anthropic-ai/claude-code' >> .env
  docker compose up -d --build
  docker compose exec subbridge claude
  ```

- **Ollama or LM Studio on your computer:** use the usual `http://127.0.0.1:11434/v1`; SubBridge redirects it to your computer. On Linux, the AI server must also accept connections from Docker, for example `OLLAMA_HOST=0.0.0.0`. That can expose it to your network, so check your firewall.
- **To update:** `git pull`, then `docker compose up -d --build`.

The image runs on the CPU only. SubBridge has no login, so the port is open to your own computer only; keep it that way.

### Linux and macOS

Untested outside Docker. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```bash
git clone https://github.com/QuangTQV/sub-bridge.git
cd sub-bridge
uv sync
source .venv/bin/activate
```

The commands below assume the `.venv` virtual environment is active.

## Usage

### In the browser

On Windows, double-click `SubBridge.cmd`. **Settings** in the web interface can add a desktop icon, start SubBridge in the background with Windows, and quit it. Or run:

```bash
python -m subbridge web
```

1. Open http://127.0.0.1:8766, choose a file (or paste a link) and a target language in **Translate to**. Leave it empty if you only need subtitles in the original language. Then press **Create subtitles**.
2. To cancel, press **Stop**; running the same video again continues from the last saved step. When processing finishes, review and fix the result in the [editor](#subtitle-editor).
3. If forms of address or names are wrong, open **Names, address and terminology**, edit it and press **Retranslate with this profile**.
4. Adjust **Style for burned-in subtitles** if you plan to burn the subtitles in, or open **Dubbing** to choose voices. Then download the results.

Lines with a yellow background are doubtful. Lines with an orange border may be too fast to read. Tick **Show only lines to check** to show only those.

### Subtitle editor

Click a line to select it, then use the toolbar. Changes take effect only after you save.

| Button | What it does |
| --- | --- |
| **Play line** | Plays only the selected line (`Ctrl+Enter`) |
| **Start = now**, **End = now** | Uses the current video position as the time. You can also type a time such as `01:23.500` |
| **Split** | Splits at the text cursor. If the video is paused inside the line, that position becomes the split time |
| **Merge with next**, **Add line**, **Delete line** | Changes the number of lines. A line with an empty translation is not shown |
| **Reviewed** | Clears the doubtful mark |
| **AI retranslate line** | Retranslates that line, with an optional instruction such as "shorter" |
| **Shift** | Shifts all lines, or everything from the selected line onward |
| **Undo**, **Redo** | `Ctrl+Z`, `Ctrl+Y` when the cursor is not in a text box. History is cleared on save |
| **Save** | `Ctrl+S` |

- **Waveform under the video:** drag the edge of a block to change its timing, drag the middle to move it, click empty space to seek, and scroll to zoom.
- If a video has translations in several languages, the others are kept in step with your edits. Lines that no longer match (split, added, or with a changed source) are translated again the next time you run that language.
- If the browser can't play the video format (common with MKV), press **Create preview copy**. The original file is not changed.
- Styles apply only to burned-in subtitles. **Save as default** lets you reuse a style on other videos through **Saved style** or `--look saved`.

### On the command line

```bash
# Subtitles in the original language
python -m subbridge make film.mp4

# Translate into English with some background
python -m subbridge make film.mp4 --to en --note "Two brothers. Characters: Lan, Tanaka"

# Several files at once
python -m subbridge make ep1.mp4 ep2.mp4 --to en

# Bilingual, burned into the video
python -m subbridge make talk.mp4 --to ja --bilingual --burn

# Vietnamese voice-over, one voice per speaker
python -m subbridge make film.mp4 --to vi --speakers --dub over

# Translate an existing subtitle file
python -m subbridge make sub.srt --to fr

# Use the English subtitles inside an MKV, and export an MKV with Vietnamese added
python -m subbridge make film.mkv --embedded eng --to vi --soft

# From a link; results go to the current folder
python -m subbridge make "https://..." --to vi
```

Results are saved next to the source file. Running the same file again reuses finished work.

| Option | Meaning |
| --- | --- |
| `--to` | Target language: a code (`vi`, `en`) or a name (`"Brazilian Portuguese"`) |
| `--from` | Source language code, for when detection gets it wrong |
| `--style` | `natural` (default), `engaging`, `formal`, or a description in your own words |
| `--note` | Background, forms of address, names, terminology |
| `--bilingual` | Include the original line |
| `--speakers` | Tell speakers apart |
| `--series` | Series name, so later episodes keep names, forms of address and terms |
| `--num-speakers` | Number of speakers, if you know it |
| `--review` | Have the AI review the translation once more |
| `--fix` | Have the AI correct misheard words in the original subtitles (when not translating) |
| `--music` | Separate voices from music before transcribing |
| `--vision` | Let the AI see frames for lines that text alone can't explain (at most 6 lines per 40-line batch) |
| `--dub` | Dubbing: `over` (voice-over) or `replace` (replace the original voices) |
| `--embedded` | Use text subtitles inside the file instead of transcribing; add a language code if there are several, e.g. `--embedded eng` |
| `--soft` | Also export an MKV with switchable subtitles, without re-encoding the picture |
| `--burn` | Also export a video with burned-in subtitles |
| `--look` | Burned-in style: `clean` (default), `bold`, `box`, `karaoke` (highlights each word, original language only), `saved` (the style saved in the web interface) |

Only download videos from links if you are allowed to.

## Browser extension

Shows SubBridge subtitles directly on the video you are watching. SubBridge must be running on the same computer.

![SubBridge subtitles on a YouTube video, with the transcript on the right](docs/images/en/extension.png)

<sub>Film: <a href="https://mango.blender.org">Tears of Steel</a>, (CC) Blender Foundation, <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>.</sub>

**Install** (Chrome or Edge 116 and later)

1. Start SubBridge (double-click `SubBridge.cmd`, or run `python -m subbridge web`).
2. Open `chrome://extensions` (or `edge://extensions`) and turn on **Developer mode**.
3. Press **Load unpacked** and choose the [extension](extension) folder.

**Modes**

| Mode | What it does | When to use it |
| --- | --- | --- |
| **Quick** | Reads the video's own subtitles and translates them with full context. If there are none, it works like Thorough | Most YouTube videos. The 12-minute test film took 46 seconds; a draft of the part being watched appeared after 11 |
| **Thorough** | Downloads the video and transcribes it, optionally telling speakers apart | Poor or missing subtitles. The test film needed about 8 minutes to transcribe on an 8-thread CPU |
| **Live subtitles** | Listens to the tab and translates as it plays. In a test, translations arrived about 7 seconds after the speech | Livestreams, or pages whose video can't be downloaded. Less accurate, because the AI doesn't know what comes next |

<img src="docs/images/en/extension-popup.png" alt="The extension popup, with language, mode and display options" width="300">

**Conveniences**

- **On YouTube:** a button inside the player creates, shows or hides subtitles. On other sites, click the SubBridge icon first.
- **While you wait:** the part you are watching gets a quick draft first, then lines are replaced by the full-context translation as each batch is ready. **Stop** in the popup cancels the job.
- **Queue:** right-click a video link and choose **Add this video to the subtitle queue**.
- **Reopening a video:** finished subtitles appear by themselves. You can also have them created for every YouTube video you open; this uses AI quota and is off by default.
- **Display:** bilingual, size, background, timing shift. Drag the subtitles up or down to move them.
- **Transcript:** search the lines, click one to jump to it, or copy everything.
- **Read aloud:** a browser voice reads the translation while the original audio is lowered. It needs a voice for that language: in our test Edge had Vietnamese voices and Chrome did not.
- **Learning:** turn on **Learning: click a word to see its meaning**. The video pauses, the AI explains the word as used in that sentence, and you can save it and download all saved words as CSV. **Pause after every line** gives you time to read. Each new word uses a little AI quota.

![Clicking a word shows its meaning in the sentence, here explained in Vietnamese](docs/images/learning.png)
- **Files:** download the SRT, open the full editor, or show an `.srt` or `.vtt` file of your own.

| Shortcut | Action |
| --- | --- |
| `Alt+S` | Show or hide subtitles |
| `Alt+C` | Create subtitles |
| `Alt+Z` | Replay the last line |
| `Alt+B` | Bilingual on or off |

If a shortcut does nothing, another extension may already use it. Change it under **More options → Keyboard shortcuts**.

Only use it with videos you are allowed to download or transcribe. DRM-protected services such as Netflix are not supported.

## Dubbing

| Mode | Result | Speed |
| --- | --- | --- |
| `over` | The original audio gets quieter whenever the dubbed voice speaks | Fast |
| `replace` | Removes the original voices, keeps music and effects | Voice separation adds about half the video's length on an 8-thread CPU |

- **Choosing voices:** open **Dubbing** on the video's page to choose and preview a voice and pitch for each person. With **Auto**, SubBridge follows the **Voice (male, female)** column in the names panel. Use `--speakers` to give each person their own voice. Vietnamese currently has two voices, so people who share one get a different pitch.
- **Original volume:** adjustable from 0 to 200% in the same panel.
- **Timing:** long lines are read up to 1.4 times faster, then run into the following pause. There is no lip sync.
- **Editing and dubbing again:** only changed sentences need new audio.
- **Limits of `replace`:** the separation model sometimes leaves a line of the original voice in the background. It also treats singing as speech, so songs lose their vocals.

By default, voices come from Microsoft Edge's online service through [edge-tts](https://github.com/rany2/edge-tts). This is not an official API and can be unreliable. Check Microsoft's terms before any commercial use. You can switch providers with `DUB_ENGINE`.

Only dub content you have the rights to use, and it is good practice to say that the voices are synthetic.

## Configuration

Open **Settings** in the web interface, or edit the `.env` file (created from [.env.example](.env.example)). The settings page writes to that same file, takes effect immediately, and has a button to test your AI providers. Saved keys are never shown again on the page. `AI_COMMAND` can only be changed in the file, because it runs a program on your machine.

### AI providers

`LLM_CHAIN` lists providers in order of preference. If one fails, the next is tried.

| Name in `LLM_CHAIN` | What it needs |
| --- | --- |
| `claude_cli` | A signed-in [Claude Code](https://claude.com/claude-code), no API key |
| `codex` | A signed-in Codex, no API key |
| `gemini_cli`, `copilot`, `qwen_cli`, `opencode` | The tool installed and signed in: Gemini CLI, GitHub Copilot CLI, Qwen Code, OpenCode |
| `chat` | Nothing to install: copy a prompt into **any AI app** (ChatGPT, Claude, Gemini, Copilot, DeepSeek...) and paste the answer back. See [below](#any-ai-app-by-copy-and-paste) |
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai`, `gemini`, `groq`, `openrouter`, `mistral`, `deepseek`, `xai`, `qwen`, `moonshot`, `zai`, `minimax`, `cohere`, `perplexity`, `together`, `fireworks`, `cerebras`, `sambanova`, `nvidia`, `deepinfra`, `siliconflow`, `huggingface`, `vercel`, `ollama_cloud` | `<NAME>_API_KEY` and `<NAME>_MODEL`, e.g. `GEMINI_API_KEY` |
| `local` | `LOCAL_BASE_URL` and `LOCAL_MODEL` (Ollama, LM Studio, Jan, GPT4All, llama.cpp, KoboldCpp, vLLM) |
| `custom` | `CUSTOM_BASE_URL`, `CUSTOM_API_KEY` and `CUSTOM_MODEL`: any other service with an OpenAI-style API |
| `command` | `AI_COMMAND`, any other CLI. The prompt goes to stdin, or replaces `{file}` (path to a text file) or `{prompt}` (an argument) |

In **Settings**, press **Tìm AI dùng được** (*Find available AI*) to list the tools, local servers and services that are ready on your machine, then click one to add it.

For assistants such as Antigravity CLI or Grok, set for example `AI_COMMAND=agy -p {prompt}` or `AI_COMMAND=grok -p {prompt}`. These two are untested, and SubBridge can't turn off the tools of a program run through `AI_COMMAND`.

#### Any AI app, by copy and paste

Set `LLM_CHAIN=chat` and create subtitles in the web interface. When the AI is needed, a panel shows the prompt: press **ChatGPT**, **Claude**, **Gemini** or **DeepSeek** to copy it and open that site (or copy it for any other app), paste and send it there, copy the whole answer, then press **Dán và gửi** (*Paste and send*). SubBridge checks the format before accepting it. A short video takes about two rounds, plus one for every 100 further lines. To keep the number of rounds low, this mode skips AI punctuation and the shortening of long lines. It is not available for live subtitles, word lookup or the command line. You can also put `chat` last, as a fallback when every other provider fails.

### Choosing models

Each model is best at something. Pick them in **Cài đặt** (*Settings*), which shows the strengths of each one, or in `.env`:

| Task | Model | Strength | Weakness |
| --- | --- | --- | --- |
| Transcription (`WHISPER_MODEL`) | `large-v3-turbo` (default) | Best balance; nearly 100 languages, copes with noise | |
| | `parakeet-v3` | 4 to 5 times faster, equally accurate on clear speech | Worse with noise; 25 European languages, and you must give the source language (otherwise Whisper is used) |
| | `large-v3` | The full Whisper model | Much slower |
| | `small` | Light | Clearly more mistakes |
| Vietnamese (`WHISPER_MODEL_VI`) | `kiendt/PhoWhisper-large-ct2` | 7.9% word errors against 10.6% on a 114-second sample | Twice as slow, 3 GB |
| Speakers (`SPEAKER_ENGINE`) | `nemotron` (default) | Most accurate and fastest in our tests | Up to 8 people |
| | `titanet` | Any number of people; used automatically with `--num-speakers` above 8 | Often splits one person into several voices in noisy films |

**Intel graphics (off by default).** With `WHISPER_INTEL=1` on Windows computers with Intel graphics, `large-v3-turbo` runs its heaviest step on that chip. On 12 minutes of Vietnamese speech (1,596 words, 4-core i5-1135G7), transcription took 178 seconds instead of 436, with 11.3% word errors against 11.5% on the CPU. SubBridge tests the chip once in a separate process and goes back to the CPU if it isn't suitable. This downloads another 650 MB. Use it for clear speech: in repeated tests on a noisy film, errors were 23.7–28.9% with Intel graphics and 20.4–25.6% on the CPU. The ranges overlap, so the difference isn't certain.

### Other settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `WHISPER_MODEL` | `large-v3-turbo` | See [Choosing models](#choosing-models) |
| `WHISPER_INTEL` | `0` | `1` transcribes with Intel graphics when suitable: faster, best for clear speech |
| `WHISPER_DEVICE` | `auto` | Device used for speech recognition |
| `WHISPER_COMPUTE` | `int8` | Model compute type |
| `WHISPER_PROMPT` | empty | Names to help the recognizer |
| `WHISPER_MODEL_VI`, `WHISPER_MODEL_JA`... | empty | A model for one source language, used together with `--from` |
| `SPEAKER_ENGINE` | `nemotron` | See [Choosing models](#choosing-models) |
| `SPEAKER_THRESHOLD` | `0.7` | Voice grouping threshold for `titanet`; higher means fewer speakers |
| `PUNCTUATE` | `1` | AI adds missing punctuation and picks break points in long sentences; `0` turns it off |
| `DUB_ENGINE` | `edge` | Voice provider: `edge`, `openai`, or `piper` (runs locally) |
| `DUB_VOICE` | empty | Default voice; for `piper`, the path to an `.onnx` file |
| `RESCUE` | `1` | Look for speech buried under music and noise; `0` turns it off for speed |
| `SONGS` | `1` | Mark lines that sound like music or songs, for you to review |
| `CROSS_CHECK` | `0` | `1` lets Parakeet listen again and marks lines the two models hear differently. On our test film it found 4 of 8 wrong lines and wrongly marked 3. 25 European languages, downloads 460 MB |
| `SHOTS` | `1` | Move subtitle edges to nearby shot changes, never while someone is still speaking. Lines out of step with a shot change fell from 28 to 10 of 68 on our test film |
| `HARDWARE_VIDEO` | `1` | Burn subtitles in with the Intel graphics chip when there is one. In tests it was about twice as fast with equal picture quality, but files were about 25% larger; `0` always uses the CPU |
| `LIVE_MODEL` | `small` | Speech model for the extension's live subtitles; `base` is faster but less accurate |
| `FONT` | `Segoe UI` | Font for burned-in subtitles |
| `UI_LANG` | empty | Web interface language: `en` or `vi`; empty follows the browser |

## Difficult videos

**Several speakers.** Use `--speakers`, and add `--num-speakers` if you know how many there are. This runs locally and downloads about 68 MB the first time. Speaker labels are guesses: similar voices, overlapping speech and very short lines are easily misassigned. If one person is split across several labels, the AI groups them in the profile, for example `S2, S4; possibly S8`, and you can correct it.

**Series.** Give every episode the same series name (`--series "Name"`, or the **Bộ phim nhiều tập** (*Series*) box). Characters, forms of address and terminology are saved after each episode and reused in the next. What you correct in a profile always wins over what the AI writes. These files are in `data/series`.

**Films with music and sound effects.** SubBridge handles these by itself. In noisy stretches that produced no text, it separates the voices to find where someone is speaking, listens to that spot twice (original and separated audio), and keeps the text only when the two agree. Measured on the whole of [Tears of Steel](https://mango.blender.org) (12 minutes, many gunfight scenes) against the official English subtitles:

| | Before | With buried speech search |
| --- | --- | --- |
| Word errors | 41.0% | 27.3% |
| Subtitles starting on time (±0.5 s) | 40.8% | 57.9% |
| Number of subtitles (official file has 76) | 52 | 68 |

Results vary from run to run. A later full run with Intel graphics turned on gave 32.0%. The remaining errors include shouting, spelling differences (Tom and Thom, ten and 10) and radio chatter missing from the official file. Transcribing this film took 7 to 8 minutes, most of it spent separating voices. Videos with little noise are barely slower. Turn it off with `RESCUE=0`.

**Music as loud as the voices throughout.** If words are still missing, try `--music` to transcribe the separated voices directly. It sometimes makes results worse, so it is off by default. Error rates on two 25-second clips with music as loud as the voice, compared with a transcription of the clean audio:

| | Without separation | With separation |
| --- | --- | --- |
| Chinese | 25% | 1–2% |
| English | 3% | 10% |

This step downloads another 30 MB and takes about half the video's length on an 8-thread CPU.

> [!WARNING]
> Changing the recognition model, the source language, `--speakers` or `--music` recreates the original subtitles, so that video's translations and hand edits are lost. Decide on these before you start editing.

**Vietnamese speech.** The PhoWhisper model is more accurate for Vietnamese but takes about twice as long. Add this line to `.env` and set the source language to `vi` (`--from vi`). The first run downloads about 3 GB:

```
WHISPER_MODEL_VI=kiendt/PhoWhisper-large-ct2
```

| Model | Word errors | Processing time |
| --- | --- | --- |
| `large-v3-turbo` (default) | 10.6% | 81 seconds |
| PhoWhisper-large | 7.9% | 174 seconds |

Measured on 114 seconds of real Vietnamese speech (10 sentences from the FLEURS dataset), ignoring digits, on an 8-thread CPU. The sample is small, so treat this as a rough guide. PhoWhisper spells out numbers and uses few capital letters.

**Misheard names.** Put the names in `--note` and `WHISPER_PROMPT`.

## Measuring quality

Compare generated subtitles with a human-made reference in the same language:

```bash
python -m subbridge eval film.en.srt film.reference.srt
```

The command reports the word error rate, how many subtitles start on time, and how many are hard to read. Use it to compare two models or configurations. It can't tell you how good a translation is, because one sentence can have many correct translations.

## Privacy and security

- Video and audio files are processed on your machine and never uploaded.
- The **dialogue text** is sent to the AI provider you choose when translating, correcting, adding punctuation or breaking long sentences. To keep everything local, set `LLM_CHAIN=local` with a model running on the same machine.
- `--vision` also sends a few **video frames** to the AI provider. It is off by default.
- Dubbing sends the **translation** to Microsoft (`edge`) or OpenAI (`openai`). `DUB_ENGINE=piper` sends nothing.
- The browser extension talks only to SubBridge on your own computer. Live subtitles process the tab's sound locally and send only the text to the AI provider. The browser voice used by **Read aloud** may be an online service of the browser's maker.
- The web interface listens only on `127.0.0.1` and has no login. Don't expose it to a network.
- `codex` runs in read-only mode but can still read files on your machine. Use another provider for videos from unknown sources.
- `claude_cli`, `gemini_cli`, `copilot`, `qwen_cli` and `opencode` run with all of their tools turned off, so dialogue can't make them read files or run commands. Programs in `AI_COMMAND` get no such protection.

## What has been tested

| Part | Status |
| --- | --- |
| Translation English → Vietnamese, Japanese → Vietnamese, Japanese → English with Claude Code | Run on synthetic speech with one speaker |
| Vietnamese recognition, re-listening to missed lines | Run on 114 seconds of human speech |
| Telling speakers apart | Run on synthetic voices, two short human recordings (2 and 4 people, both counted correctly) and one film |
| Restoring punctuation | Run on English and Chinese |
| Burned-in, bilingual and word-by-word subtitles | Run for real |
| Editing the profile and retranslating | Run on a 4-line dialogue |
| Background music, voice separation | Run on short clips mixed with instrumental music |
| Dubbing | Run English → Vietnamese: voice-over on a 57-second video with three speakers, voice replacement on a 25-second clip. Transcribing the dubbed voice gave 7% word errors |
| AI looking at frames | Run with Claude Code on one test image; not yet on a film |
| Breaking long sentences by meaning | Run on one English sentence |
| Multi-part context for long videos, `openai` and `piper` voices | Automated tests only, or untested |
| A whole film: recognition, speakers, English → Vietnamese, MKV, voice-over | Run on Tears of Steel (12 minutes). With the current speaker model it found 6 voices for about 6 characters; translation and voice-over were run with the earlier model, which found 21 |
| Editor, styles, settings | Clicked through in headless Edge on Windows, with a 57-second video and a 2,000-line subtitle file |
| Downloading from links | Run with one direct file link and one YouTube video |
| Stop and resume, waveform, desktop shortcut | Run on Windows, waveform in headless Edge. Starting with Windows was not tested with a real sign-in |
| Browser extension: quick mode, transcript, popup | Run in headless Chrome and Edge on Windows with one YouTube film |
| Browser extension: fullscreen, live subtitles | Run in headless Edge only |
| Browser extension: thorough mode, queue, stopping | Run with a 52-second trailer |
| Browser extension: dragging, word meanings, pause after every line | Run in headless Chrome |
| Browser extension: read aloud | Speech started and the original audio was lowered; nobody has judged how it sounds |
| Browser extension: right-click menu, keyboard shortcuts | Commands run by simulated events, not by real clicks and key presses |
| Embedded subtitles | Automated test with MKV only |
| Intel graphics | Run on one computer (Iris Xe, i5-1135G7, Windows 10) |
| Parakeet as the main model | Run on one minute of an English film |
| Series memory | Run with Claude Code on two 4-line episodes: the second kept the forms of address and terms of the first |
| Marking music | Run on one song clip, two speech clips and one film |
| Songs with lyrics, videos several hours long | Untested |
| Gemini CLI, GitHub Copilot CLI, Qwen Code, OpenCode | Run against a fake AI server on Windows: the prompt arrives whole and no tools are offered. Not run with a real account |
| Copy and paste (`chat`) | Clicked through in headless Edge with a 4-line file and scripted answers |
| Codex | Starts and signs in; no translation yet, because the test account was out of quota |
| Translation with API keys, local models | Untested |
| Docker | Run with Docker Desktop on Windows: recognition, speakers and burned-in subtitles on a 57-second clip, plus a local AI address with a stand-in server. Translation with a signed-in AI tool was not run in the container |
| Linux and macOS outside Docker, ARM processors, GPU | Untested |

## Limitations

- Whisper covers nearly 100 languages, not all of them, and is weaker on languages with little training data. Have someone who knows the language check the result.
- By default the AI only reads the dialogue. Even with `--vision` it sees a few still frames, not the whole video.
- Lines that aren't flagged can still be wrong, and speech completely covered by noise can still be missed.
- Designed for one user on a personal computer.

## Development

```bash
uv sync --group dev
python -m pytest -q
```

| Module | Responsibility |
| --- | --- |
| [pipeline.py](subbridge/pipeline.py) | Runs the steps, saves and reuses results |
| [transcribe.py](subbridge/transcribe.py) | Speech recognition |
| [separate.py](subbridge/separate.py) | Separates voices from music |
| [speakers.py](subbridge/speakers.py) | Tells speakers apart |
| [nemotron.py](subbridge/nemotron.py), [parakeet.py](subbridge/parakeet.py), [intel.py](subbridge/intel.py) | Speaker model, second speech model, Intel graphics |
| [segment.py](subbridge/segment.py), [shots.py](subbridge/shots.py) | Line breaking, timing, shot changes |
| [series.py](subbridge/series.py), [song.py](subbridge/song.py) | Memory between episodes, music detection |
| [translate.py](subbridge/translate.py) | Profile, translation, review |
| [dub.py](subbridge/dub.py) | Voice selection, speech synthesis, timing |
| [doubt.py](subbridge/doubt.py) | Finds doubtful lines |
| [evaluate.py](subbridge/evaluate.py) | Scores subtitles against a reference |
| [fetch.py](subbridge/fetch.py) | Downloads video from links |
| [llm.py](subbridge/llm.py) | Connects to AI providers |
| [subtitles.py](subbridge/subtitles.py) | Reads and writes subtitle formats |
| [media.py](subbridge/media.py) | Audio and video processing with ffmpeg |
| [web.py](subbridge/web.py), [static/](subbridge/static) | Browser interface |
| [settings.py](subbridge/settings.py) | Settings page |
| [extension.py](subbridge/extension.py), [live.py](subbridge/live.py) | Commands for the extension, live subtitles |
| [stop.py](subbridge/stop.py), [desktop.py](subbridge/desktop.py) | Stops running work, Windows shortcuts |
| [extension/](extension) | Chrome and Edge extension |
| [i18n.py](subbridge/i18n.py), [words.py](subbridge/words.py) | Interface language and its English text |

## Acknowledgements

SubBridge uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for speech recognition, [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) for speaker and voice separation, [edge-tts](https://github.com/rany2/edge-tts) for dubbing and [yt-dlp](https://github.com/yt-dlp/yt-dlp) for downloading from links.

Some ideas came from [whisperX](https://github.com/m-bain/whisperX), [llm-subtrans](https://github.com/machinewrapped/llm-subtrans), [VideoLingo](https://github.com/Huanshere/VideoLingo) and [pyvideotrans](https://github.com/jianchang512/pyvideotrans), [VoxWeave](https://github.com/hali0515/VoxWeave) and [finesub](https://github.com/caca2331/finesub); no code was copied. The voice memory in `nemotron.py` is a Python port of the one in sherpa-onnx (Apache-2.0). The full list is in [REFERENCES.md](REFERENCES.md) (in Vietnamese).

## License

SubBridge's code is released under the [MIT License](LICENSE). The libraries, models and voice services it uses keep their own licenses and terms. The film frames in the screenshots are licensed under CC BY 3.0, as credited above.
