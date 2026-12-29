# SubBridge

Tạo và dịch phụ đề cho video, âm thanh. Nghe bằng Whisper ngay trên máy bạn, dịch bằng AI có đọc ngữ cảnh cả video, xuất SRT, VTT hoặc gắn thẳng vào video.

```
video / audio ──> nhận diện lời nói ──> ngắt dòng ──> AI đọc cả video (xưng hô, thuật ngữ)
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
| `--fix` | AI soát lỗi nghe nhầm ở phụ đề tiếng gốc |
| `--burn`, `--look` | Gắn vào video, kiểu chữ `clean`, `bold`, `box`, `karaoke` |

Chạy lại cùng một file sẽ dùng lại phần đã nhận diện và đã dịch, kể cả dòng bạn sửa tay.

## Ngôn ngữ

Whisper nhận diện được gần 100 ngôn ngữ. Phần dịch phụ thuộc model AI bạn chọn. Chất lượng kém hơn ở ngôn ngữ ít dữ liệu, nên người biết ngôn ngữ đó cần xem lại.

## Mức độ đã kiểm thử

| Phần | Tình trạng |
| --- | --- |
| Tiếng Anh, tiếng Nhật → tiếng Việt; tiếng Nhật → tiếng Anh, bằng Claude Code | Đã chạy thật, với video giọng đọc tổng hợp, một người nói, không nhạc nền |
| Gắn phụ đề, song ngữ, sáng từng chữ | Đã chạy thật |
| Video nhiều người nói, ồn, có nhạc, hoặc dài hàng giờ | Chưa thử |
| Codex, API key, model local | Chưa thử |
| Linux, macOS, GPU | Chưa thử |

## Giới hạn

- Chưa phân biệt người nói.
- Một người dùng, chạy trên máy cá nhân; không mở cổng web ra mạng.
- Lời thoại được gửi tới nguồn AI bạn chọn khi dịch. Phần nhận diện chạy hoàn toàn trên máy.
- `codex` chạy ở chế độ chỉ đọc nhưng vẫn đọc được file trên máy; với video không rõ nguồn gốc hãy dùng nguồn khác.

## Phát triển

```bash
python -m pytest -q
```

Dự án tham khảo: [REFERENCES.md](REFERENCES.md).
