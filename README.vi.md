# SubBridge

[English](README.md) | **Tiếng Việt**

**Tạo, dịch phụ đề có hiểu ngữ cảnh và lồng tiếng, cho video và âm thanh.**

[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Tested on Windows](https://img.shields.io/badge/tested%20on-Windows-lightgrey)

SubBridge nghe lời thoại ngay trên máy bạn bằng Whisper, rồi để AI đọc qua nội dung video trước khi dịch. Nhờ vậy cách xưng hô, tên riêng và thuật ngữ được giữ thống nhất từ đầu đến cuối. Bạn xem lại, sửa trên trình duyệt, rồi xuất SRT, VTT, video đã gắn phụ đề hoặc video đã lồng tiếng.

![Trình sửa phụ đề của SubBridge: video bên trái, câu gốc và bản dịch từng dòng bên phải](docs/images/editor.png)

Ví dụ với đoạn thoại hai ông cháu đi câu cá, cùng dùng Claude để dịch:

| Câu gốc | Dịch riêng từng câu | SubBridge |
| --- | --- | --- |
| He's heading for the bank. | Anh ấy đang đi về phía ngân hàng. | Nó đang lao vào bờ kìa. |
| Then give him some. | Rồi cho anh ấy một ít. | Thì thả thêm dây cho nó. |
| I'm losing him! | Tôi sắp mất anh ấy rồi! | Cháu sắp để sổng nó mất! |

## Mục lục

- [Tính năng](#tính-năng)
- [Giao diện](#giao-diện)
- [Cách hoạt động](#cách-hoạt-động)
- [Cài đặt](#cài-đặt)
- [Sử dụng](#sử-dụng)
- [Tiện ích trình duyệt](#tiện-ích-trình-duyệt)
- [Lồng tiếng](#lồng-tiếng)
- [Cấu hình](#cấu-hình)
- [Xử lý video khó](#xử-lý-video-khó)
- [Chấm chất lượng](#chấm-chất-lượng)
- [Quyền riêng tư và bảo mật](#quyền-riêng-tư-và-bảo-mật)
- [Mức độ kiểm thử](#mức-độ-kiểm-thử)
- [Giới hạn](#giới-hạn)
- [Phát triển](#phát-triển)
- [Ghi nhận](#ghi-nhận)
- [Giấy phép](#giấy-phép)

## Tính năng

- **Dịch theo ngữ cảnh:** AI lập hồ sơ video (nội dung, xưng hô, thuật ngữ) rồi mới dịch. Bạn sửa được hồ sơ này và dịch lại mà máy không phải nghe lại.
- **Phân biệt người nói:** tách phụ đề khi đổi người, dùng vai trò của từng người để chọn cách xưng hô.
- **Theo được video dài:** AI đọc lần lượt cả video, chia lô ở khoảng lặng và ghi thêm tên riêng gặp trong lúc dịch.
- **Nhìn hình khi cần** (tùy chọn): những câu như "cái này" được dịch kèm ảnh chụp từ video.
- **Lồng tiếng:** thuyết minh trên nền tiếng gốc, hoặc thay giọng gốc và giữ nhạc. Mỗi người nói một giọng, chọn được và nghe thử trước.
- **Tìm lời bị che:** câu nói nhỏ, hoặc lời thoại nằm dưới nhạc và tiếng nổ, được dò ra và nghe lại riêng.
- **Chỉ ra dòng đáng ngờ:** đánh dấu chỗ máy nghe không chắc hoặc có thể tự bịa, để bạn không phải soát cả phim.
- **Dễ đọc:** ngắt dòng theo câu và theo nghĩa, hỗ trợ cả tiếng Nhật, Trung, Thái; rút gọn những dòng người xem đọc không kịp.
- **Trình sửa phụ đề trên trình duyệt:** chỉnh giờ bằng cách gõ hoặc kéo trên sóng âm, tách, gộp, thêm, xóa, sửa câu gốc và bản dịch, hoàn tác, xem ngay trên video, nhờ AI dịch lại riêng một dòng. Dòng đã sửa tay được giữ nguyên khi dịch lại.
- **Kiểu chữ tùy chỉnh:** font, cỡ, màu, viền, vị trí, xem trước đúng như khi gắn vào video.
- **Nhiều kiểu đầu ra:** SRT, VTT, song ngữ, MKV có phụ đề bật tắt được, hoặc gắn thẳng vào hình với bốn kiểu chữ.
- **Nhiều kiểu đầu vào:** file video, âm thanh, link video, `.srt`, `.vtt`, hoặc phụ đề có sẵn bên trong file MKV, MP4.
- **Tiện ích cho Chrome và Edge:** phụ đề hiện ngay trên video đang xem, và phụ đề trực tiếp cho tab bất kỳ.
- **Học ngoại ngữ:** bấm vào từ trong phụ đề để xem nghĩa đúng trong câu đó, tự dừng sau mỗi câu, lưu từ để đưa vào Anki hoặc Excel.
- **Làm tiếp khi đứt giữa chừng:** dừng lúc nào cũng được rồi chạy tiếp sau; phim dài được nghe từng đoạn 10 phút và lưu lại sau mỗi đoạn.
- **Không bắt buộc có API key:** dùng được Claude Code đã đăng nhập.

## Giao diện

**Tạo phụ đề** từ file hoặc link, chọn ngôn ngữ, văn phong và cách xuất:

![Trang tạo phụ đề mới](docs/images/home.png)

| Kiểu chữ, xem trước trên hình thật | Giọng lồng tiếng cho từng nhân vật |
| :---: | :---: |
| ![Bảng chỉnh font, cỡ, màu, vị trí kèm ảnh xem trước](docs/images/style.png) | ![Bảng chọn giọng và cao độ cho từng nhân vật, có nút nghe thử](docs/images/voices.png) |

<sub>Hình trong ảnh chụp: phim <a href="https://mango.blender.org">Tears of Steel</a>, (CC) Blender Foundation, giấy phép <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>. Phụ đề và bản dịch trong ảnh do SubBridge tạo.</sub>

## Cách hoạt động

```mermaid
flowchart LR
    A[Video / âm thanh / link] --> B[Nhận diện lời nói]
    B --> R[Tìm lời bị che<br/>nghe lại, đối chứng]
    R --> C[Người nói<br/>tùy chọn]
    C --> D[Ngắt dòng]
    D --> E[Lập hồ sơ:<br/>xưng hô, thuật ngữ]
    S[Phụ đề có sẵn] --> E
    E --> F[Dịch, rút gọn]
    F --> G[Bạn xem và sửa]
    G -->|sửa hồ sơ, dịch lại| F
    G --> H[SRT / VTT / video]
    G --> I[Lồng tiếng]
```

## Cài đặt

| | Hợp với | Cần có |
| --- | --- | --- |
| [Windows](#windows) | Dùng Claude Code, Codex hoặc công cụ AI khác đã đăng nhập trên máy | Không cần gì thêm: lần mở đầu tự tải [uv](https://docs.astral.sh/uv/), Python và các gói |
| [Docker](#docker) | Cài giống nhau trên mọi máy chạy được Docker | Docker có Compose 2 |
| [uv](#linux-và-macos) | Linux, macOS không dùng Docker | uv |

Cách nào cũng tải khoảng 1,6 GB model nhận diện lời nói ở video đầu tiên. Muốn dịch thì cần một nguồn AI, xem [Cấu hình](#cấu-hình). Khi không dùng Docker, tải từ link YouTube còn cần Node.js hoặc Deno.

### Windows

Tải `SubBridge-<phiên bản>.zip` ở [Releases](https://github.com/QuangTQV/sub-bridge/releases/latest), giải nén rồi bấm đúp `SubBridge.cmd`. Lần đầu sẽ tự cài mọi thứ vào thư mục đó.

Hoặc cài từ Git:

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

Mở http://127.0.0.1:8766. Tiện ích trình duyệt cũng dùng được với bản này. Nếu SubBridge đang chạy ngoài Docker thì tắt trước, vì hai bản dùng chung một cổng.

- **Dữ liệu:** cài đặt, model và phụ đề nằm trong một volume của Docker. `docker compose down` vẫn giữ lại; `docker compose down -v` thì **xóa hết**.
- **Dòng lệnh:** gắn thư mục chứa video vào.

  ```bash
  docker compose run --rm -v "$PWD:/work" -w /work subbridge make phim.mp4 --to vi
  ```

  Container chạy bằng người dùng số 1000. Trên Linux, người dùng này cần có quyền ghi vào thư mục đó.
- **Công cụ AI:** container không dùng được công cụ cài trên máy bạn. Khóa API và Dán tay vẫn dùng như thường. Muốn thêm công cụ thì đặt `AI_TOOLS`, dựng lại rồi đăng nhập một lần:

  ```bash
  echo 'AI_TOOLS=@anthropic-ai/claude-code' >> .env
  docker compose up -d --build
  docker compose exec subbridge claude
  ```

- **Ollama, LM Studio trên máy bạn:** cứ ghi `http://127.0.0.1:11434/v1`, SubBridge tự chuyển sang máy thật. Trên Linux, máy chủ AI còn phải nhận kết nối từ Docker, ví dụ `OLLAMA_HOST=0.0.0.0`. Cách này có thể mở nó ra mạng, nên hãy kiểm tra tường lửa.
- **Cập nhật:** `git pull`, rồi `docker compose up -d --build`.

Image chỉ chạy bằng CPU. SubBridge không có đăng nhập nên cổng chỉ mở cho chính máy bạn; hãy giữ nguyên như vậy.

### Linux và macOS

Chưa thử ngoài Docker. Cài [uv](https://docs.astral.sh/uv/getting-started/installation/), rồi:

```bash
git clone https://github.com/QuangTQV/sub-bridge.git
cd sub-bridge
uv sync
source .venv/bin/activate
```

Các lệnh bên dưới giả định môi trường ảo `.venv` đã được kích hoạt.

## Sử dụng

### Trên trình duyệt

Trên Windows, bấm đúp `SubBridge.cmd`. Trang **Cài đặt** có nút đặt biểu tượng lên màn hình nền, cho SubBridge chạy ngầm cùng Windows và tắt SubBridge. Hoặc chạy lệnh:

```bash
python -m subbridge web
```

Giao diện có tiếng Việt và tiếng Anh, đổi bằng nút ở góc trên bên phải. Khi chưa chọn, trang theo ngôn ngữ của trình duyệt.

1. Mở http://127.0.0.1:8766, chọn file (hoặc dán link) và ngôn ngữ đích. Để trống ngôn ngữ đích nếu chỉ cần phụ đề tiếng gốc.
2. Muốn hủy thì bấm **Dừng**; chạy lại đúng video đó sẽ làm tiếp từ bước đã lưu. Khi xử lý xong, xem thử và sửa trong [trình sửa](#trình-sửa-phụ-đề).
3. Nếu xưng hô hoặc tên riêng chưa đúng, mở **Tên, xưng hô và thuật ngữ**, sửa rồi bấm **Dịch lại theo hồ sơ này**.
4. Chỉnh **Kiểu chữ** nếu muốn gắn vào video, hoặc mở **Lồng tiếng** để chọn giọng, rồi tải kết quả.

Dòng nền vàng là dòng đáng ngờ, dòng viền cam là dòng có thể đọc không kịp. Tick **Chỉ hiện dòng cần xem** để xem riêng chúng.

### Trình sửa phụ đề

Bấm vào một dòng để chọn, rồi dùng thanh công cụ. Mọi thay đổi chỉ có hiệu lực sau khi bấm **Lưu**.

| Nút | Tác dụng |
| --- | --- |
| Phát dòng | Phát riêng dòng đang chọn (`Ctrl+Enter`) |
| Bắt đầu / Kết thúc = lúc này | Lấy vị trí video đang dừng làm giờ. Cũng gõ thẳng giờ được, ví dụ `01:23.500` |
| Tách | Tách ở con trỏ trong câu. Nếu video đang dừng giữa dòng thì lấy giờ ở đó |
| Gộp dòng sau, Thêm dòng, Xóa dòng | Đổi số dòng. Bản dịch trống nghĩa là dòng đó không hiện gì |
| Đã xem | Bỏ đánh dấu đáng ngờ |
| AI dịch lại dòng | Dịch riêng dòng đó, có thể kèm yêu cầu như "ngắn hơn" |
| Dời giờ | Dời mọi dòng, hoặc từ dòng đang chọn trở đi |
| Hoàn tác, Làm lại | `Ctrl+Z`, `Ctrl+Y` khi không ở trong ô chữ. Lịch sử xóa sau khi lưu |
| Lưu | `Ctrl+S` |

- **Sóng âm dưới video:** kéo mép khối để chỉnh giờ, kéo giữa khối để dời, bấm chỗ trống để tua, lăn chuột để thu phóng.
- Nếu video đã dịch sang nhiều ngôn ngữ, bản dịch của các ngôn ngữ khác được dời theo. Dòng nào không còn khớp (bị tách, thêm hoặc sửa câu gốc) sẽ được dịch bù khi bạn chạy lại ngôn ngữ đó.
- Trình duyệt không phát được định dạng của video (hay gặp với MKV) thì bấm **Tạo bản xem thử**. File gốc không đổi.
- **Kiểu chữ** chỉ áp dụng khi gắn vào video. **Lưu làm kiểu mặc định** để dùng lại cho video khác với lựa chọn **Kiểu đã lưu** (`--look saved`).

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

# Lồng tiếng Việt kiểu thuyết minh, mỗi người một giọng
python -m subbridge make phim.mp4 --to vi --speakers --dub over

# Dịch phụ đề có sẵn
python -m subbridge make sub.srt --to fr

# Dùng phụ đề tiếng Anh nằm trong file MKV, xuất MKV có thêm phụ đề tiếng Việt
python -m subbridge make phim.mkv --embedded eng --to vi --soft

# Từ link; kết quả nằm ở thư mục đang đứng
python -m subbridge make "https://..." --to vi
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
| `--series` | Tên bộ phim, để tập sau giữ tên, xưng hô và thuật ngữ |
| `--num-speakers` | Số người nói, nếu biết trước |
| `--review` | AI soát lại bản dịch thêm một lượt |
| `--fix` | AI soát lỗi nghe nhầm ở phụ đề tiếng gốc (khi không dịch) |
| `--music` | Tách giọng khỏi nhạc trước khi nghe |
| `--vision` | AI xem hình những câu khó hiểu nếu chỉ đọc chữ (tối đa 6 câu mỗi lô 40 dòng) |
| `--dub` | Lồng tiếng: `over` (thuyết minh) hoặc `replace` (thay giọng gốc) |
| `--embedded` | Dùng phụ đề dạng chữ có sẵn trong file thay vì nghe; ghi thêm mã tiếng nếu có nhiều, ví dụ `--embedded eng` |
| `--soft` | Xuất thêm MKV có phụ đề bật tắt được, không nén lại hình |
| `--burn` | Xuất thêm video đã gắn phụ đề |
| `--look` | Kiểu chữ khi gắn: `clean` (mặc định), `bold`, `box`, `karaoke` (sáng từng chữ, cho tiếng gốc), `saved` (kiểu đã lưu trên web) |

Chỉ tải từ link những video bạn được phép tải.

## Tiện ích trình duyệt

Hiện phụ đề của SubBridge ngay trên video bạn đang xem. SubBridge phải đang chạy trên cùng máy.

![Phụ đề SubBridge trên một video YouTube, bảng lời thoại ở bên phải](docs/images/extension.png)

<sub>Phim: <a href="https://mango.blender.org">Tears of Steel</a>, (CC) Blender Foundation, <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>.</sub>

**Cài đặt** (Chrome hoặc Edge từ bản 116)

1. Mở SubBridge (bấm đúp `SubBridge.cmd`, hoặc chạy `python -m subbridge web`).
2. Mở `chrome://extensions` (hoặc `edge://extensions`), bật **Chế độ dành cho nhà phát triển**.
3. Bấm **Tải tiện ích đã giải nén** rồi chọn thư mục [extension](extension).

**Các chế độ**

| Chế độ | Làm gì | Khi nào dùng |
| --- | --- | --- |
| **Nhanh** | Lấy phụ đề sẵn có của video rồi dịch theo ngữ cảnh. Video không có phụ đề thì làm như chế độ Kỹ | Phần lớn video YouTube. Phim thử 12 phút mất 46 giây; bản dịch tạm của đoạn đang xem có sau 11 giây |
| **Kỹ** | Tải video về máy và nghe lại, có thể phân biệt người nói | Phụ đề sẵn có quá kém hoặc không có. Riêng bước nghe phim thử mất khoảng 8 phút trên CPU 8 luồng |
| **Phụ đề trực tiếp** | Nghe tab đang phát và dịch ngay. Khi thử, bản dịch tới sau lời nói khoảng 7 giây | Livestream, hoặc trang không tải được video. Kém chính xác hơn vì AI chưa biết câu sau |

<img src="docs/images/extension-popup.png" alt="Cửa sổ tiện ích với ngôn ngữ, chế độ và cách hiển thị" width="300">

**Tiện lợi khi dùng**

- **Trên YouTube:** có nút ngay trong trình phát để tạo, hiện hoặc ẩn phụ đề. Trên trang khác, bấm biểu tượng SubBridge trước.
- **Trong lúc chờ:** đoạn đang xem được dịch tạm trước, rồi từng lô được thay bằng bản dịch đủ ngữ cảnh. Bấm **Dừng** trong cửa sổ tiện ích để hủy.
- **Hàng đợi:** bấm chuột phải vào link video, chọn **Thêm video này vào hàng đợi phụ đề**.
- **Mở lại video:** phụ đề đã làm tự hiện. Có thể bật tự tạo cho mọi video YouTube bạn mở; cách này tốn hạn mức AI nên mặc định tắt.
- **Cách hiện:** song ngữ, cỡ chữ, nền, dời giờ. Kéo phụ đề lên xuống để đổi vị trí.
- **Lời thoại:** tìm trong lời thoại, bấm một dòng để tua tới, hoặc chép tất cả.
- **Đọc thành tiếng:** giọng của trình duyệt đọc bản dịch, tiếng gốc nhỏ lại. Trình duyệt phải có giọng cho ngôn ngữ đó: khi thử, Edge có giọng tiếng Việt còn Chrome thì không.
- **Học ngoại ngữ:** bật **Học ngoại ngữ: bấm vào từ để xem nghĩa**. Video dừng lại, AI giải thích từ theo đúng nghĩa trong câu; bạn lưu được từ và tải tất cả về dạng CSV. **Tự dừng sau mỗi câu** để có thời gian đọc. Mỗi từ mới tốn một ít hạn mức AI.

![Bấm vào một từ để xem nghĩa trong câu](docs/images/learning.png)
- **File:** tải SRT, mở trình sửa đầy đủ, hoặc hiện file `.srt`, `.vtt` của bạn.

| Phím tắt | Việc |
| --- | --- |
| `Alt+S` | Hiện hoặc ẩn phụ đề |
| `Alt+C` | Tạo phụ đề |
| `Alt+Z` | Nghe lại câu vừa rồi |
| `Alt+B` | Bật hoặc tắt song ngữ |

Phím nào bấm không ăn thì có thể tiện ích khác đang dùng. Đổi ở **Tùy chọn khác → Phím tắt**.

Chỉ dùng với video bạn được phép tải hoặc chép lời. Dịch vụ có khóa bản quyền như Netflix không được hỗ trợ.

## Lồng tiếng

| Kiểu | Kết quả | Tốc độ |
| --- | --- | --- |
| `over` | Tiếng gốc nhỏ lại mỗi khi có giọng đọc | Nhanh |
| `replace` | Bỏ giọng gốc, giữ nhạc và tiếng động | Thêm khoảng nửa thời lượng video trên CPU 8 luồng để tách giọng |

- **Chọn giọng:** mở **Lồng tiếng** trên trang của video để chọn giọng, cao độ và nghe thử cho từng người. Để **Tự chọn** thì máy dựa vào cột **Giọng** (`nam`, `nữ`) trong **Tên, xưng hô và thuật ngữ**. Dùng cùng `--speakers` để mỗi người một giọng. Tiếng Việt hiện có hai giọng, người trùng giọng được đổi cao độ.
- **Âm lượng tiếng gốc:** chỉnh từ 0 đến 200% ở cùng chỗ đó.
- **Khớp thời gian:** câu dài được đọc nhanh hơn, tối đa 1,4 lần, rồi lấn sang khoảng nghỉ phía sau. Không khớp khẩu hình.
- **Sửa bản dịch rồi lồng lại:** chỉ những câu thay đổi mới phải tạo giọng mới.
- **Giới hạn của `replace`:** model tách giọng có lúc bỏ sót một câu của giọng gốc trong nền, và coi tiếng hát là giọng nói nên bài hát có lời sẽ mất lời.

Giọng đọc mặc định dùng dịch vụ trực tuyến của Microsoft Edge qua [edge-tts](https://github.com/rany2/edge-tts). Đây không phải API chính thức nên có thể chập chờn, và bạn nên xem điều khoản của Microsoft trước khi dùng cho mục đích thương mại. Đổi sang nguồn khác bằng `DUB_ENGINE`.

Chỉ lồng tiếng nội dung bạn có quyền sử dụng, và nên ghi rõ giọng đọc do máy tạo.

## Cấu hình

Mở **Cài đặt** trên giao diện web, hoặc sửa file `.env` (tạo từ [.env.example](.env.example)). Trang Cài đặt ghi vào chính file này, có hiệu lực ngay, và có nút thử các nguồn AI. Khóa đã lưu không hiện lại trên trang. `AI_COMMAND` chỉ sửa được trong file vì nó chạy chương trình trên máy.

### Nguồn AI

`LLM_CHAIN` là danh sách nguồn theo thứ tự ưu tiên. Nguồn đầu lỗi thì chuyển sang nguồn kế tiếp.

| Tên trong `LLM_CHAIN` | Cần gì |
| --- | --- |
| `claude_cli` | [Claude Code](https://claude.com/claude-code) đã đăng nhập, không cần API key |
| `codex` | Codex đã đăng nhập, không cần API key |
| `gemini_cli`, `copilot`, `qwen_cli`, `opencode` | Công cụ đã cài và đăng nhập: Gemini CLI, GitHub Copilot CLI, Qwen Code, OpenCode |
| `chat` | Không cần cài gì: chép lời nhắc sang **ứng dụng AI bất kỳ** (ChatGPT, Claude, Gemini, Copilot, DeepSeek...) rồi dán câu trả lời về. Xem [bên dưới](#ứng-dụng-ai-bất-kỳ-bằng-cách-dán-tay) |
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai`, `gemini`, `groq`, `openrouter`, `mistral`, `deepseek`, `xai`, `qwen`, `moonshot`, `zai`, `minimax`, `cohere`, `perplexity`, `together`, `fireworks`, `cerebras`, `sambanova`, `nvidia`, `deepinfra`, `siliconflow`, `huggingface`, `vercel`, `ollama_cloud` | `<TÊN>_API_KEY` và `<TÊN>_MODEL`, ví dụ `GEMINI_API_KEY` |
| `local` | `LOCAL_BASE_URL` và `LOCAL_MODEL` (Ollama, LM Studio, Jan, GPT4All, llama.cpp, KoboldCpp, vLLM) |
| `custom` | `CUSTOM_BASE_URL`, `CUSTOM_API_KEY` và `CUSTOM_MODEL`: dịch vụ khác có API kiểu OpenAI |
| `command` | `AI_COMMAND`, một CLI bất kỳ. Lời nhắc đi qua stdin, hoặc thay vào `{file}` (đường dẫn file chữ) hay `{prompt}` (tham số) |

Trong **Cài đặt**, bấm **Tìm AI dùng được** để xem công cụ, máy chủ trên máy và dịch vụ nào đã sẵn sàng, rồi bấm để thêm.

Với trợ lý như Antigravity CLI hay Grok, đặt ví dụ `AI_COMMAND=agy -p {prompt}` hoặc `AI_COMMAND=grok -p {prompt}`. Hai công cụ này chưa được thử, và SubBridge không tắt được công cụ của chương trình chạy qua `AI_COMMAND`.

#### Ứng dụng AI bất kỳ, bằng cách dán tay

Đặt `LLM_CHAIN=chat` rồi tạo phụ đề trên trang web. Khi cần AI, một khung hiện lời nhắc: bấm **ChatGPT**, **Claude**, **Gemini** hoặc **DeepSeek** để vừa chép vừa mở trang đó (hoặc chép sang ứng dụng khác), dán và gửi ở đó, chép trọn câu trả lời, rồi bấm **Dán và gửi**. SubBridge kiểm tra định dạng trước khi nhận. Video ngắn cần khoảng hai lượt, mỗi 100 dòng tiếp theo thêm một lượt. Để đỡ phải dán, chế độ này bỏ bước AI thêm dấu câu và rút gọn dòng dài. Không dùng được cho phụ đề trực tiếp, tra từ và dòng lệnh. Cũng có thể đặt `chat` ở cuối để dự phòng khi mọi nguồn khác lỗi.

### Chọn model

Mỗi model mạnh một việc. Chọn trong **Cài đặt**, nơi ghi rõ điểm mạnh của từng model, hoặc trong `.env`:

| Việc | Model | Mạnh | Yếu |
| --- | --- | --- | --- |
| Nghe (`WHISPER_MODEL`) | `large-v3-turbo` (mặc định) | Cân bằng nhất, gần 100 thứ tiếng, chịu được tiếng ồn | |
| | `parakeet-v3` | Nhanh gấp 4-5 lần, đúng ngang Whisper khi tiếng rõ | Kém khi ồn; chỉ 25 thứ tiếng châu Âu và phải ghi tiếng gốc (nếu không sẽ dùng Whisper) |
| | `large-v3` | Bản Whisper đầy đủ | Chậm hơn nhiều |
| | `small` | Nhẹ | Sai nhiều hơn rõ rệt |
| Tiếng Việt (`WHISPER_MODEL_VI`) | `kiendt/PhoWhisper-large-ct2` | Sai 7,9% chữ so với 10,6% trong mẫu 114 giây | Chậm gấp đôi, 3 GB |
| Người nói (`SPEAKER_ENGINE`) | `nemotron` (mặc định) | Đúng và nhanh nhất khi thử | Tối đa 8 người |
| | `titanet` | Không giới hạn số người; tự dùng khi `--num-speakers` lớn hơn 8 | Hay tách một người thành nhiều giọng khi phim ồn |

**Chip đồ họa Intel (mặc định tắt).** Khi đặt `WHISPER_INTEL=1` trên máy Windows có chip này, `large-v3-turbo` chạy bước nặng nhất bằng chip. Với 12 phút giọng Việt (1.596 từ, máy i5-1135G7 4 nhân), bước nghe mất 178 giây thay vì 436, sai 11,3% chữ so với 11,5% khi dùng CPU. SubBridge thử chip một lần trong tiến trình riêng và quay về CPU nếu không hợp. Cần tải thêm 650 MB. Nên dùng cho video tiếng rõ: đo lặp lại trên một phim ồn, chip Intel sai 23,7-28,9% còn CPU sai 20,4-25,6%. Hai khoảng chồng lên nhau nên chưa thể khẳng định.

### Thiết lập khác

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `WHISPER_MODEL` | `large-v3-turbo` | Xem [Chọn model](#chọn-model) |
| `WHISPER_INTEL` | `0` | `1` để nghe bằng chip đồ họa Intel nếu máy hợp: nhanh hơn, hợp với video tiếng rõ |
| `WHISPER_DEVICE` | `auto` | Thiết bị chạy nhận diện |
| `WHISPER_COMPUTE` | `int8` | Kiểu tính toán của model |
| `WHISPER_PROMPT` | trống | Gợi ý tên riêng cho máy nghe |
| `WHISPER_MODEL_VI`, `WHISPER_MODEL_JA`... | trống | Model riêng cho một tiếng gốc, dùng khi có `--from` |
| `SPEAKER_ENGINE` | `nemotron` | Xem [Chọn model](#chọn-model) |
| `SPEAKER_THRESHOLD` | `0.7` | Ngưỡng gom giọng của `titanet`, cao hơn thì ra ít người hơn |
| `PUNCTUATE` | `1` | AI chèn dấu câu máy nghe bỏ sót và chọn chỗ ngắt câu dài; `0` để tắt |
| `DUB_ENGINE` | `edge` | Nguồn giọng đọc: `edge`, `openai`, hoặc `piper` (chạy trên máy) |
| `DUB_VOICE` | trống | Giọng mặc định; với `piper` là đường dẫn file `.onnx` |
| `RESCUE` | `1` | Tìm lời bị nhạc và tiếng động che; `0` để tắt cho nhanh |
| `SONGS` | `1` | Đánh dấu dòng nghe như nhạc, bài hát để bạn xem lại |
| `CROSS_CHECK` | `0` | `1` để Parakeet nghe lại và đánh dấu dòng mà hai model nghe khác nhau. Trên phim thử, cách này bắt được 4 trong 8 dòng sai và báo oan 3 dòng. 25 thứ tiếng châu Âu, tải 460 MB |
| `SHOTS` | `1` | Dời mép phụ đề về chỗ chuyển cảnh gần đó, không cắt lúc còn đang nói. Trên phim thử, số dòng lệch cảnh giảm từ 28 xuống 10 trong 68 |
| `HARDWARE_VIDEO` | `1` | Gắn phụ đề bằng chip đồ họa Intel nếu máy có. Khi thử thì nhanh khoảng gấp đôi, hình không kém, nhưng file nặng hơn khoảng 25%; `0` để luôn dùng CPU |
| `LIVE_MODEL` | `small` | Model nghe cho phụ đề trực tiếp của tiện ích; `base` nhanh hơn nhưng kém hơn |
| `FONT` | `Segoe UI` | Font khi gắn phụ đề vào video |
| `UI_LANG` | trống | Ngôn ngữ giao diện web: `vi` hoặc `en`; trống thì theo trình duyệt |

## Xử lý video khó

**Nhiều người nói.** Dùng `--speakers`, thêm `--num-speakers` nếu biết số người. Tính năng này chạy trên máy và tải thêm khoảng 68 MB ở lần đầu. Nhãn người nói là máy đoán: giọng giống nhau, nói chồng nhau hoặc câu rất ngắn dễ bị gán nhầm. Nếu một người bị tách thành nhiều nhãn, AI gom lại trong hồ sơ, ví dụ `S2, S4; có thể S8`, và bạn sửa được.

**Phim nhiều tập.** Ghi cùng một tên phim cho mọi tập (`--series "Tên"`, hoặc ô **Bộ phim nhiều tập**). Nhân vật, xưng hô và thuật ngữ được lưu sau mỗi tập và dùng lại ở tập sau. Chỗ bạn đã sửa trong hồ sơ luôn được ưu tiên hơn điều AI viết. File nằm trong `data/series`.

**Phim có nhạc và tiếng động.** SubBridge tự xử lý: ở những khoảng ồn mà chưa ra chữ, nó tách giọng để tìm chỗ có người nói, nghe lại chỗ đó hai lần (bản gốc và bản đã tách) và chỉ nhận khi hai lần giống nhau. Đo trên cả phim [Tears of Steel](https://mango.blender.org) (12 phút, nhiều cảnh bắn nhau) so với phụ đề tiếng Anh chính thức:

| | Trước | Có tìm lời bị che |
| --- | --- | --- |
| Sai chữ | 41,0% | 27,3% |
| Phụ đề bắt đầu đúng lúc (±0,5 giây) | 40,8% | 57,9% |
| Số phụ đề (bản chính thức có 76) | 52 | 68 |

Kết quả dao động giữa các lần chạy. Một lần chạy trọn sau đó, có bật chip Intel, sai 32,0%. Phần còn sai gồm cả tiếng hét, cách viết khác nhau (Tom và Thom, ten và 10) và lời radio mà bản chính thức không ghi. Phim này mất 7-8 phút để nghe, phần lớn là để tách giọng. Video ít tiếng ồn hầu như không chậm thêm. Tắt bằng `RESCUE=0`.

**Nhạc to ngang giọng suốt video.** Khi vẫn thấy mất chữ, thử `--music` để nghe thẳng bản đã tách giọng. Cách này có lúc làm kết quả kém đi nên không bật sẵn. Tỉ lệ sai đo trên hai đoạn 25 giây, nhạc to ngang giọng, so với bản máy nghe từ tiếng sạch:

| | Không tách | Có tách |
| --- | --- | --- |
| Tiếng Trung | 25% | 1–2% |
| Tiếng Anh | 3% | 10% |

Bước này tải thêm 30 MB và tốn khoảng nửa thời lượng video trên CPU 8 luồng.

> [!WARNING]
> Đổi model nhận diện, ngôn ngữ gốc, `--speakers` hoặc `--music` khiến phụ đề gốc được tạo lại, nên bản dịch và các dòng đã sửa tay của video đó sẽ mất. Hãy chọn trước khi bắt đầu sửa.

**Video nói tiếng Việt.** Model PhoWhisper nghe tiếng Việt chính xác hơn nhưng chậm khoảng gấp đôi. Đặt dòng sau trong `.env` rồi chọn tiếng gốc là `vi` (`--from vi`); lần đầu tải thêm khoảng 3 GB:

```
WHISPER_MODEL_VI=kiendt/PhoWhisper-large-ct2
```

| Model | Sai chữ | Thời gian xử lý |
| --- | --- | --- |
| `large-v3-turbo` (mặc định) | 10,6% | 81 giây |
| PhoWhisper-large | 7,9% | 174 giây |

Đo trên 114 giây giọng đọc tiếng Việt thật (10 câu của bộ FLEURS), bỏ qua chữ số, CPU 8 luồng. Mẫu nhỏ nên chỉ để tham khảo. PhoWhisper viết số thành chữ và ít viết hoa.

**Tên riêng bị nghe nhầm.** Ghi tên vào `--note` và `WHISPER_PROMPT`.

## Chấm chất lượng

So phụ đề máy làm với phụ đề chuẩn do người làm, cùng ngôn ngữ:

```bash
python -m subbridge eval phim.en.srt phim.chuan.srt
```

Lệnh báo tỉ lệ sai chữ, tỉ lệ phụ đề bắt đầu đúng lúc và tỉ lệ dòng khó đọc. Dùng để so hai model hoặc hai cách cấu hình. Con số này không đánh giá được bản dịch hay hay dở, vì một câu có nhiều cách dịch đúng.

## Quyền riêng tư và bảo mật

- File video và âm thanh được xử lý trên máy, không tải lên đâu cả.
- **Lời thoại dạng chữ** được gửi tới nguồn AI bạn chọn khi dịch, soát lỗi, chèn dấu câu hoặc ngắt câu dài. Muốn giữ mọi thứ trên máy, đặt `LLM_CHAIN=local` với model chạy trên chính máy đó.
- `--vision` gửi thêm vài **ảnh chụp từ video** tới nguồn AI. Mặc định tắt.
- Lồng tiếng gửi **bản dịch** tới Microsoft (`edge`) hoặc OpenAI (`openai`). `DUB_ENGINE=piper` thì không gửi đi đâu.
- Tiện ích trình duyệt chỉ nói chuyện với SubBridge trên máy bạn. Phụ đề trực tiếp xử lý tiếng của tab ngay trên máy, chỉ gửi chữ tới nguồn AI. Giọng trình duyệt dùng để **đọc bản dịch** có thể là dịch vụ trực tuyến của hãng làm trình duyệt.
- Giao diện web chỉ mở trên `127.0.0.1` và không có đăng nhập. Đừng đưa nó ra mạng.
- `codex` chạy ở chế độ chỉ đọc nhưng vẫn đọc được file trên máy. Với video không rõ nguồn gốc, hãy dùng nguồn khác.
- `claude_cli`, `gemini_cli`, `copilot`, `qwen_cli` và `opencode` chạy với toàn bộ công cụ bị tắt, nên lời thoại không thể khiến chúng đọc file hay chạy lệnh. Chương trình trong `AI_COMMAND` không được bảo vệ như vậy.

## Mức độ kiểm thử

| Phần | Tình trạng |
| --- | --- |
| Dịch Anh → Việt, Nhật → Việt, Nhật → Anh bằng Claude Code | Đã chạy thật trên giọng đọc tổng hợp, một người nói |
| Nghe tiếng Việt, nghe lại câu bị sót | Đã chạy thật trên 114 giây giọng người |
| Phân biệt người nói | Đã chạy thật trên giọng tổng hợp và vài đoạn giọng người ngắn (2 và 4 người) |
| Khôi phục dấu câu | Đã chạy thật với tiếng Anh và tiếng Trung |
| Gắn phụ đề, song ngữ, sáng từng chữ | Đã chạy thật |
| Sửa hồ sơ rồi dịch lại | Đã chạy thật trên một đoạn thoại 4 câu |
| Nhạc nền, tách giọng | Đã chạy thật trên các đoạn ngắn trộn nhạc không lời |
| Lồng tiếng | Đã chạy thật Anh → Việt: thuyết minh trên video 57 giây ba người nói; thay giọng trên đoạn 25 giây. Máy nghe ngược lại giọng đọc sai 7% chữ |
| AI xem hình | Đã chạy thật với Claude Code trên một ảnh thử; chưa thử trên phim |
| Ngắt câu dài theo nghĩa | Đã chạy thật với một câu tiếng Anh |
| Đọc ngữ cảnh video dài nhiều phần, giọng `openai` và `piper` | Mới qua test tự động hoặc chưa thử |
| Cả phim: nghe, người nói, dịch Anh → Việt, đóng MKV, thuyết minh | Đã chạy thật trên Tears of Steel (12 phút). Máy tách ra 21 giọng cho khoảng 6 nhân vật, AI gom lại trong hồ sơ |
| Trình sửa, kiểu chữ, cài đặt | Đã bấm thử bằng Edge chạy ẩn trên Windows, với video 57 giây và phụ đề 2.000 dòng |
| Tải từ link | Đã chạy thật với một link file trực tiếp và một video YouTube |
| Dừng và làm tiếp, sóng âm, biểu tượng trên màn hình nền | Đã chạy trên Windows, sóng âm trong Edge ẩn. Tự chạy cùng Windows chưa thử với một lần đăng nhập thật |
| Tiện ích: chế độ nhanh, lời thoại, cửa sổ tiện ích | Đã chạy trong Chrome và Edge ẩn trên Windows với một phim YouTube |
| Tiện ích: toàn màn hình, phụ đề trực tiếp | Mới chạy trong Edge ẩn |
| Tiện ích: chế độ kỹ, hàng đợi, dừng | Đã chạy với một trailer 52 giây |
| Tiện ích: kéo phụ đề, tra từ, tự dừng sau mỗi câu | Đã chạy trong Chrome ẩn |
| Tiện ích: đọc thành tiếng | Đã phát giọng và hạ tiếng gốc; chưa ai nghe để đánh giá |
| Tiện ích: menu chuột phải, phím tắt | Đã chạy lệnh bằng sự kiện giả lập, chưa phải bấm chuột và gõ phím thật |
| Phụ đề có sẵn trong file | Mới qua test tự động với MKV |
| Nhạc có lời, video dài hàng giờ | Chưa thử |
| Gemini CLI, GitHub Copilot CLI, Qwen Code, OpenCode | Chạy với máy chủ AI giả trên Windows: lời nhắc tới đủ và không có công cụ nào được mở. Chưa chạy với tài khoản thật |
| Dán tay (`chat`) | Bấm thử trên Edge chạy ẩn với file 4 dòng và câu trả lời soạn sẵn |
| Codex | Khởi động và đăng nhập được; chưa dịch thử vì tài khoản thử hết hạn mức |
| Dịch bằng API key, model trên máy | Chưa thử |
| Docker | Đã chạy bằng Docker Desktop trên Windows: nghe, phân biệt người nói và gắn phụ đề cho đoạn 57 giây, gọi địa chỉ AI trên máy với máy chủ giả. Chưa dịch bằng công cụ AI đã đăng nhập trong container |
| Linux, macOS ngoài Docker, máy ARM, GPU | Chưa thử |

## Giới hạn

- Whisper nhận diện gần 100 ngôn ngữ, không phải tất cả, và kém hơn ở ngôn ngữ ít dữ liệu. Nên có người biết ngôn ngữ đó xem lại.
- Mặc định AI chỉ đọc lời thoại. Có `--vision` thì AI cũng chỉ xem vài ảnh tĩnh, không xem cả video.
- Dòng không bị đánh dấu đáng ngờ vẫn có thể sai, và lời bị tiếng động che hẳn vẫn có thể bị bỏ sót.
- Dành cho một người dùng trên máy cá nhân.

## Phát triển

```bash
uv sync --group dev
python -m pytest -q
```

| Module | Nhiệm vụ |
| --- | --- |
| [pipeline.py](subbridge/pipeline.py) | Điều phối các bước, lưu và dùng lại kết quả |
| [transcribe.py](subbridge/transcribe.py) | Nhận diện lời nói |
| [separate.py](subbridge/separate.py) | Tách giọng khỏi nhạc |
| [speakers.py](subbridge/speakers.py) | Phân biệt người nói |
| [nemotron.py](subbridge/nemotron.py), [parakeet.py](subbridge/parakeet.py), [intel.py](subbridge/intel.py) | Model người nói, model nghe thứ hai, chip Intel |
| [segment.py](subbridge/segment.py) | Ngắt dòng, chỉnh thời gian |
| [shots.py](subbridge/shots.py), [series.py](subbridge/series.py), [song.py](subbridge/song.py) | Chuyển cảnh, hồ sơ dùng chung giữa các tập, nhận nhạc |
| [translate.py](subbridge/translate.py) | Lập hồ sơ, dịch, soát lại |
| [dub.py](subbridge/dub.py) | Chọn giọng, tạo giọng đọc, xếp khớp thời gian |
| [doubt.py](subbridge/doubt.py) | Tìm dòng đáng ngờ |
| [evaluate.py](subbridge/evaluate.py) | Chấm phụ đề so với bản chuẩn |
| [fetch.py](subbridge/fetch.py) | Tải video từ link |
| [llm.py](subbridge/llm.py) | Kết nối các nguồn AI |
| [subtitles.py](subbridge/subtitles.py) | Đọc và ghi định dạng phụ đề |
| [media.py](subbridge/media.py) | Xử lý âm thanh, video bằng ffmpeg |
| [web.py](subbridge/web.py), [static/](subbridge/static) | Giao diện trên trình duyệt |
| [settings.py](subbridge/settings.py) | Trang Cài đặt |
| [extension.py](subbridge/extension.py), [live.py](subbridge/live.py) | Lệnh cho tiện ích, phụ đề trực tiếp |
| [stop.py](subbridge/stop.py), [desktop.py](subbridge/desktop.py) | Dừng việc đang chạy, lối tắt trên Windows |
| [extension/](extension) | Tiện ích Chrome và Edge |
| [i18n.py](subbridge/i18n.py), [words.py](subbridge/words.py) | Ngôn ngữ giao diện và phần tiếng Anh |

## Ghi nhận

SubBridge dùng [faster-whisper](https://github.com/SYSTRAN/faster-whisper) để nhận diện lời nói và [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) để phân biệt người nói, tách giọng, [edge-tts](https://github.com/rany2/edge-tts) để lồng tiếng, [yt-dlp](https://github.com/yt-dlp/yt-dlp) để tải từ link.

Một số ý tưởng được tham khảo từ [whisperX](https://github.com/m-bain/whisperX), [llm-subtrans](https://github.com/machinewrapped/llm-subtrans), [VideoLingo](https://github.com/Huanshere/VideoLingo) và [pyvideotrans](https://github.com/jianchang512/pyvideotrans); không chép code. Danh sách đầy đủ ở [REFERENCES.md](REFERENCES.md).

## Giấy phép

Code của SubBridge phát hành theo [giấy phép MIT](LICENSE). Các thư viện, model và dịch vụ giọng đọc mà nó dùng có giấy phép và điều khoản riêng. Hình phim trong ảnh chụp theo giấy phép CC BY 3.0, đã ghi nguồn ở trên.
