# SubBridge

Tạo và dịch phụ đề cho video, âm thanh. Nghe bằng Whisper ngay trên máy bạn, dịch bằng AI có đọc ngữ cảnh cả video, xuất SRT, VTT hoặc gắn thẳng vào video.

```
video / audio ──> nhận diện lời nói ──> ai đang nói (tùy chọn) ──> ngắt dòng ──> AI đọc cả video (xưng hô, thuật ngữ)
                                                              │
     SRT · VTT · video gắn phụ đề <── người duyệt, sửa <── dịch theo lô ──> rút gọn dòng đọc không kịp
```

## Cài đặt

Cần Python 3.11 trở lên. Không cần cài ffmpeg riêng.

```powershell
git clone https://github.com/QuangTQV/sub-bridge.git
cd sub-bridge
./setup.ps1
```

Linux / macOS:

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt && cp .env.example .env
```

Lần chạy đầu sẽ tải model nhận diện (khoảng 1,6 GB).

Để dịch cần một nguồn AI: [Claude Code](https://claude.com/claude-code) hoặc Codex đã đăng nhập (không cần API key), API key, hoặc model chạy trên máy. Cấu hình trong `.env`.

## Dùng trên trình duyệt

```bash
python -m subbridge web
```

Mở http://127.0.0.1:8766, chọn file, chọn ngôn ngữ. Xong thì xem thử ngay trên trang, sửa từng dòng, tải phụ đề hoặc gắn vào video.

Mục **Tên, xưng hô và thuật ngữ** cho xem hồ sơ mà AI đã lập. Sửa hồ sơ rồi bấm *Dịch lại theo hồ sơ này*: máy không phải nghe lại, và các dòng bạn đã sửa tay được giữ nguyên.

## Dùng bằng dòng lệnh

```bash
python -m subbridge make phim.mp4                          # phụ đề tiếng gốc
python -m subbridge make phim.mp4 --to vi                  # dịch sang tiếng Việt
python -m subbridge make tap1.mp4 tap2.mp4 --to en         # nhiều file
python -m subbridge make talk.mp4 --to ja --bilingual --burn
python -m subbridge make sub.srt --to fr                   # dịch phụ đề có sẵn
python -m subbridge make vlog.mp4 --look karaoke --burn    # chữ sáng theo từng từ
```

Kết quả nằm cạnh file gốc.

| Tùy chọn | Ý nghĩa |
| --- | --- |
| `--to` | Ngôn ngữ đích: mã (`vi`, `en`) hoặc tên (`"Brazilian Portuguese"`) |
| `--from` | Mã ngôn ngữ gốc, khi tự nhận sai |
| `--style` | `natural`, `engaging`, `formal` hoặc mô tả bằng lời |
| `--note` | Bối cảnh, xưng hô, tên riêng, thuật ngữ. Nên dùng khi có tên người |
| `--bilingual` | Kèm dòng tiếng gốc |
| `--speakers` | Phân biệt người nói, để xưng hô đúng hơn (phim, phỏng vấn) |
| `--num-speakers` | Số người nói, nếu bạn biết |
| `--review` | AI soát lại bản dịch thêm một lượt |
| `--music` | Tách giọng khỏi nhạc trước khi nghe. Chỉ dùng khi nhạc to làm mất chữ |
| `--fix` | AI soát lỗi nghe nhầm ở phụ đề tiếng gốc |
| `--burn`, `--look` | Gắn vào video, kiểu chữ `clean`, `bold`, `box`, `karaoke` |

Chạy lại cùng một file sẽ dùng lại phần đã nhận diện và đã dịch, kể cả dòng bạn sửa tay.

## Người nói

```bash
python -m subbridge make phim.mp4 --to vi --speakers --review
```

[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) chạy trên máy (tải thêm khoảng 47 MB, không cần tài khoản). Phụ đề được tách khi đổi người, AI lập hồ sơ từng người (vai trò, cách xưng hô) rồi mới dịch. Đổi ngưỡng gom giọng bằng `SPEAKER_THRESHOLD` nếu ra thừa hoặc thiếu người. Nhãn là máy đoán: giọng giống nhau, nói chồng nhau hoặc câu rất ngắn dễ bị gán nhầm.

## Nhạc nền to

`--music` tách giọng bằng model UVR (tải thêm 30 MB) rồi mới nghe, tốn thêm khoảng nửa thời lượng video trên CPU 8 luồng. Không bật mặc định vì không phải lúc nào cũng tốt hơn. Tỉ lệ sai so với bản nghe từ tiếng sạch, đo trên hai đoạn 25 giây, nhạc to ngang giọng:

| | Không tách | Có tách |
| --- | --- | --- |
| Tiếng Trung | 25% | 1–2% |
| Tiếng Anh | 3% | 10% |

Hãy chạy bình thường trước, thấy mất chữ mới bật.

## Ngôn ngữ

Whisper nhận diện được gần 100 ngôn ngữ. Phần dịch phụ thuộc model AI bạn chọn. Chất lượng kém hơn ở ngôn ngữ ít dữ liệu, nên người biết ngôn ngữ đó cần xem lại.

## Mức độ đã kiểm thử

| Phần | Tình trạng |
| --- | --- |
| Tiếng Anh, tiếng Nhật → tiếng Việt; tiếng Nhật → tiếng Anh, bằng Claude Code | Đã chạy thật, với video giọng đọc tổng hợp, một người nói, không nhạc nền |
| Phân biệt người nói | Đã chạy thật trên giọng tổng hợp và vài đoạn giọng người ngắn (tiếng Anh 2 người, tiếng Trung 4 người) |
| Khôi phục dấu câu | Đã chạy thật với tiếng Anh và tiếng Trung |
| Gắn phụ đề, song ngữ, sáng từng chữ | Đã chạy thật |
| Sửa hồ sơ rồi dịch lại | Đã chạy thật với một đoạn thoại 4 câu |
| Nhạc nền | Mới thử với nhạc tổng hợp không lời trộn vào hai đoạn giọng người 30 giây: không bịa câu ở đoạn chỉ có nhạc; nhạc to ngang giọng thì tiếng Trung bị mất chữ |
| Tách giọng khỏi nhạc | Đã chạy thật trên hai đoạn 25 giây trộn với phần đệm của một bài hát |
| Nhạc có lời, tiếng ồn thực tế, video dài hàng giờ | Chưa thử |
| Codex, API key, model local | Chưa thử |
| Linux, macOS, GPU | Chưa thử |

## Giới hạn

- Một người dùng, chạy trên máy cá nhân; không mở cổng web ra mạng.
- Nhận diện chạy trên máy. Lời thoại được gửi tới nguồn AI bạn chọn khi dịch, soát lỗi, và khi máy nghe bỏ dấu câu cần chèn lại (tắt bằng `PUNCTUATE=0`).
- `codex` chạy ở chế độ chỉ đọc nhưng vẫn đọc được file trên máy; với video không rõ nguồn gốc hãy dùng nguồn khác.

## Phát triển

```bash
python -m pytest -q
```

Dự án tham khảo: [REFERENCES.md](REFERENCES.md).

Ý tưởng tách giọng trước khi nghe tham khảo từ [pyvideotrans](https://github.com/jianchang512/pyvideotrans) (không chép code). Ý tưởng phần người nói và soát lại tham khảo từ [whisperX](https://github.com/m-bain/whisperX), [llm-subtrans](https://github.com/machinewrapped/llm-subtrans) và [VideoLingo](https://github.com/Huanshere/VideoLingo).
