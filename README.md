# SubBridge

**Tạo và dịch phụ đề có hiểu ngữ cảnh, cho video và âm thanh.**

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Tested on Windows](https://img.shields.io/badge/tested%20on-Windows-lightgrey)

SubBridge nghe lời thoại ngay trên máy bạn bằng Whisper, rồi để AI đọc qua nội dung video trước khi dịch. Nhờ vậy cách xưng hô, tên riêng và thuật ngữ được giữ thống nhất từ đầu đến cuối. Bạn xem lại, sửa trên trình duyệt, rồi xuất SRT, VTT hoặc video đã gắn phụ đề.

Ví dụ với đoạn thoại hai ông cháu đi câu cá, cùng dùng Claude để dịch:

| Câu gốc | Dịch riêng từng câu | SubBridge |
| --- | --- | --- |
| He's heading for the bank. | Anh ấy đang đi về phía ngân hàng. | Nó đang lao vào bờ kìa. |
| Then give him some. | Rồi cho anh ấy một ít. | Thì thả thêm dây cho nó. |
| I'm losing him! | Tôi sắp mất anh ấy rồi! | Cháu sắp để sổng nó mất! |

## Mục lục

- [Tính năng](#tính-năng)
- [Cách hoạt động](#cách-hoạt-động)
- [Cài đặt](#cài-đặt)
- [Sử dụng](#sử-dụng)
- [Cấu hình](#cấu-hình)
- [Xử lý video khó](#xử-lý-video-khó)
- [Quyền riêng tư và bảo mật](#quyền-riêng-tư-và-bảo-mật)
- [Mức độ kiểm thử](#mức-độ-kiểm-thử)
- [Giới hạn](#giới-hạn)
- [Phát triển](#phát-triển)
- [Ghi nhận](#ghi-nhận)

## Tính năng

- **Dịch theo ngữ cảnh:** AI lập hồ sơ video (nội dung, xưng hô, thuật ngữ) rồi mới dịch. Bạn sửa được hồ sơ này và dịch lại mà máy không phải nghe lại.
- **Phân biệt người nói:** tách phụ đề khi đổi người, dùng vai trò của từng người để chọn cách xưng hô.
- **Dễ đọc:** ngắt dòng theo câu, hỗ trợ cả tiếng Nhật, Trung, Thái; rút gọn những dòng người xem đọc không kịp.
- **Sửa trên trình duyệt:** xem thử cùng video và sửa từng dòng. Dòng đã sửa tay được giữ nguyên khi dịch lại.
- **Nhiều kiểu đầu ra:** SRT, VTT, song ngữ, hoặc gắn vào video với bốn kiểu chữ.
- **Dịch phụ đề có sẵn:** nhận cả file `.srt` và `.vtt`.
- **Không bắt buộc có API key:** dùng được Claude Code đã đăng nhập.

## Cách hoạt động

```mermaid
flowchart LR
    A[Video / âm thanh] --> B[Nhận diện lời nói]
    B --> C[Người nói<br/>tùy chọn]
    C --> D[Ngắt dòng]
    D --> E[Lập hồ sơ:<br/>xưng hô, thuật ngữ]
    S[File .srt / .vtt] --> E
    E --> F[Dịch, rút gọn]
    F --> G[Bạn xem và sửa]
    G -->|sửa hồ sơ, dịch lại| F
    G --> H[SRT / VTT / video]
```

## Cài đặt

**Yêu cầu**

- Python 3.11 trở lên. Không cần cài ffmpeg riêng.
- Khoảng 1,6 GB để tải model nhận diện ở lần chạy đầu.
- Một nguồn AI nếu muốn dịch, xem [Cấu hình](#cấu-hình).

**Windows (PowerShell)**

```powershell
git clone https://github.com/QuangTQV/sub-bridge.git
cd sub-bridge
./setup.ps1
.venv\Scripts\Activate.ps1
```

**Linux, macOS** (chưa kiểm thử)

```bash
git clone https://github.com/QuangTQV/sub-bridge.git
cd sub-bridge
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Các lệnh bên dưới giả định môi trường ảo `.venv` đã được kích hoạt.

## Sử dụng

### Trên trình duyệt

```bash
python -m subbridge web
```

1. Mở http://127.0.0.1:8766, chọn file và ngôn ngữ đích. Để trống ngôn ngữ đích nếu chỉ cần phụ đề tiếng gốc.
2. Khi xử lý xong, xem thử và sửa từng dòng.
3. Nếu xưng hô hoặc tên riêng chưa đúng, mở **Tên, xưng hô và thuật ngữ**, sửa rồi bấm **Dịch lại theo hồ sơ này**.
4. Tải phụ đề hoặc gắn vào video.

### Bằng dòng lệnh

```bash
# Phụ đề tiếng gốc
python -m subbridge make phim.mp4

# Dịch sang tiếng Việt, có thêm bối cảnh
python -m subbridge make phim.mp4 --to vi --note "Hai anh em, xưng anh em. Nhân vật: Lan, Tanaka"

# Nhiều file cùng lúc
python -m subbridge make tap1.mp4 tap2.mp4 --to en

# Song ngữ, gắn thẳng vào video
python -m subbridge make talk.mp4 --to ja --bilingual --burn

# Dịch phụ đề có sẵn
python -m subbridge make sub.srt --to fr
```

Kết quả nằm cạnh file gốc. Chạy lại cùng một file sẽ dùng lại phần đã làm.

| Tùy chọn | Ý nghĩa |
| --- | --- |
| `--to` | Ngôn ngữ đích: mã (`vi`, `en`) hoặc tên (`"Brazilian Portuguese"`) |
| `--from` | Mã ngôn ngữ gốc, dùng khi máy tự nhận sai |
| `--style` | `natural` (mặc định), `engaging`, `formal` hoặc mô tả bằng lời |
| `--note` | Bối cảnh, xưng hô, tên riêng, thuật ngữ |
| `--bilingual` | Kèm dòng tiếng gốc |
| `--speakers` | Phân biệt người nói |
| `--num-speakers` | Số người nói, nếu biết trước |
| `--review` | AI soát lại bản dịch thêm một lượt |
| `--fix` | AI soát lỗi nghe nhầm ở phụ đề tiếng gốc (khi không dịch) |
| `--music` | Tách giọng khỏi nhạc trước khi nghe |
| `--burn` | Xuất thêm video đã gắn phụ đề |
| `--look` | Kiểu chữ khi gắn: `clean` (mặc định), `bold`, `box`, `karaoke` (sáng từng chữ, cho tiếng gốc) |

## Cấu hình

Mọi thiết lập nằm trong `.env`, tạo từ [.env.example](.env.example).

### Nguồn AI

`LLM_CHAIN` là danh sách nguồn theo thứ tự ưu tiên. Nguồn đầu lỗi thì chuyển sang nguồn kế tiếp.

| Tên trong `LLM_CHAIN` | Cần gì |
| --- | --- |
| `claude_cli` | [Claude Code](https://claude.com/claude-code) đã đăng nhập, không cần API key |
| `codex` | Codex đã đăng nhập, không cần API key |
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai`, `gemini`, `groq`, `openrouter`, `mistral`, `deepseek` | `<TÊN>_API_KEY` và `<TÊN>_MODEL`, ví dụ `GEMINI_API_KEY` |
| `local` | `LOCAL_BASE_URL` và `LOCAL_MODEL` (Ollama, LM Studio) |
| `command` | `AI_COMMAND`, một CLI bất kỳ đọc lời nhắc từ stdin |

### Thiết lập khác

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `WHISPER_MODEL` | `large-v3-turbo` | `small` nhanh hơn nhưng kém hơn; `large-v3` chậm và kỹ hơn |
| `WHISPER_DEVICE` | `auto` | Thiết bị chạy nhận diện |
| `WHISPER_COMPUTE` | `int8` | Kiểu tính toán của model |
| `WHISPER_PROMPT` | trống | Gợi ý tên riêng cho máy nghe |
| `SPEAKER_THRESHOLD` | `0.7` | Ngưỡng gom giọng, cao hơn thì ra ít người hơn |
| `PUNCTUATE` | `1` | AI chèn lại dấu câu khi máy nghe bỏ sót; `0` để tắt |
| `FONT` | `Segoe UI` | Font khi gắn phụ đề vào video |

## Xử lý video khó

**Nhiều người nói.** Dùng `--speakers`, thêm `--num-speakers` nếu biết số người. Tính năng này chạy trên máy và tải thêm khoảng 47 MB ở lần đầu. Nhãn người nói là máy đoán: giọng giống nhau, nói chồng nhau hoặc câu rất ngắn dễ bị gán nhầm.

**Nhạc nền to.** Hãy chạy bình thường trước, chỉ bật `--music` khi thấy mất chữ, vì tách giọng có lúc làm kết quả kém đi. Tỉ lệ sai đo trên hai đoạn 25 giây, nhạc to ngang giọng, so với bản máy nghe từ tiếng sạch:

| | Không tách | Có tách |
| --- | --- | --- |
| Tiếng Trung | 25% | 1–2% |
| Tiếng Anh | 3% | 10% |

Bước này tải thêm 30 MB và tốn khoảng nửa thời lượng video trên CPU 8 luồng.

> [!WARNING]
> Đổi model nhận diện, ngôn ngữ gốc, `--speakers` hoặc `--music` khiến phụ đề gốc được tạo lại, nên bản dịch và các dòng đã sửa tay của video đó sẽ mất. Hãy chọn trước khi bắt đầu sửa.

**Tên riêng bị nghe nhầm.** Ghi tên vào `--note` và `WHISPER_PROMPT`.

## Quyền riêng tư và bảo mật

- Video và âm thanh được xử lý trên máy, không tải lên đâu cả.
- **Lời thoại dạng chữ** được gửi tới nguồn AI bạn chọn khi dịch, soát lỗi hoặc chèn lại dấu câu. Muốn giữ mọi thứ trên máy, đặt `LLM_CHAIN=local` với model chạy trên chính máy đó.
- Giao diện web chỉ mở trên `127.0.0.1` và không có đăng nhập. Đừng đưa nó ra mạng.
- `codex` chạy ở chế độ chỉ đọc nhưng vẫn đọc được file trên máy. Với video không rõ nguồn gốc, hãy dùng nguồn khác.

## Mức độ kiểm thử

| Phần | Tình trạng |
| --- | --- |
| Dịch Anh → Việt, Nhật → Việt, Nhật → Anh bằng Claude Code | Đã chạy thật trên giọng đọc tổng hợp, một người nói |
| Phân biệt người nói | Đã chạy thật trên giọng tổng hợp và vài đoạn giọng người ngắn (2 và 4 người) |
| Khôi phục dấu câu | Đã chạy thật với tiếng Anh và tiếng Trung |
| Gắn phụ đề, song ngữ, sáng từng chữ | Đã chạy thật |
| Sửa hồ sơ rồi dịch lại | Đã chạy thật trên một đoạn thoại 4 câu |
| Nhạc nền, tách giọng | Đã chạy thật trên các đoạn ngắn trộn nhạc không lời |
| Nhạc có lời, tiếng ồn thực tế, video dài hàng giờ | Chưa thử |
| Codex, API key, model local | Chưa thử |
| Linux, macOS, GPU | Chưa thử |

## Giới hạn

- Whisper nhận diện gần 100 ngôn ngữ, không phải tất cả, và kém hơn ở ngôn ngữ ít dữ liệu. Nên có người biết ngôn ngữ đó xem lại.
- AI chỉ đọc lời thoại, không nhìn hình, nên câu phụ thuộc vào hình ảnh có thể dịch sai.
- Với video rất dài, bước lập hồ sơ chỉ đọc phần đầu, giữa và cuối.
- Dành cho một người dùng trên máy cá nhân.

## Phát triển

```bash
python -m pytest -q
```

| Module | Nhiệm vụ |
| --- | --- |
| [pipeline.py](subbridge/pipeline.py) | Điều phối các bước, lưu và dùng lại kết quả |
| [transcribe.py](subbridge/transcribe.py) | Nhận diện lời nói |
| [separate.py](subbridge/separate.py) | Tách giọng khỏi nhạc |
| [speakers.py](subbridge/speakers.py) | Phân biệt người nói |
| [segment.py](subbridge/segment.py) | Ngắt dòng, chỉnh thời gian |
| [translate.py](subbridge/translate.py) | Lập hồ sơ, dịch, soát lại |
| [llm.py](subbridge/llm.py) | Kết nối các nguồn AI |
| [subtitles.py](subbridge/subtitles.py) | Đọc và ghi định dạng phụ đề |
| [media.py](subbridge/media.py) | Xử lý âm thanh, video bằng ffmpeg |
| [web.py](subbridge/web.py) | Giao diện trên trình duyệt |

## Ghi nhận

SubBridge dùng [faster-whisper](https://github.com/SYSTRAN/faster-whisper) để nhận diện lời nói và [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) để phân biệt người nói, tách giọng.

Một số ý tưởng được tham khảo từ [whisperX](https://github.com/m-bain/whisperX), [llm-subtrans](https://github.com/machinewrapped/llm-subtrans), [VideoLingo](https://github.com/Huanshere/VideoLingo) và [pyvideotrans](https://github.com/jianchang512/pyvideotrans); không chép code. Danh sách đầy đủ ở [REFERENCES.md](REFERENCES.md).
