# SubBridge: dự án tham khảo

Số liệu lấy từ GitHub ngày 29/12/2026. Nhận xét dựa trên mô tả và trích đoạn README, chưa cài chạy thử dự án nào. Sau đó đã đọc một phần code của whisperX, llm-subtrans, VideoLingo, VideoCaptioner và pyvideotrans.

## Đọc trước (5 dự án)

| Dự án | Sao | Giấy phép | Nên học gì |
| --- | --- | --- | --- |
| [VideoLingo](https://github.com/Huanshere/VideoLingo) | 19.859 | Apache-2.0 | Ngắt câu bằng NLP và AI, bảng thuật ngữ tự sinh, dịch rồi tự soát lại, chạy tiếp khi đứt giữa chừng |
| [VideoCaptioner](https://github.com/WEIFENG2333/VideoCaptioner) | 16.901 | GPL-3.0 | Ngắt câu theo nghĩa bằng LLM, mốc từng từ kết hợp dò giọng nói, dịch theo ngữ cảnh |
| [subtitle-translator](https://github.com/rockbenben/subtitle-translator) | 1.236 | MIT | Dịch hàng loạt cả mùa, bảng thuật ngữ nhập/xuất, sửa từng dòng cạnh bản gốc, lưu đệm để chạy tiếp |
| [whisperX](https://github.com/m-bain/whisperX) | 27.255 | BSD-2-Clause | Mốc thời gian từng từ, phân biệt người nói, lọc đoạn không có tiếng |
| [subgen](https://github.com/McCloudS/subgen) | 1.568 | MIT | Quy tắc trình bày: tối đa 2 dòng, 42 ký tự mỗi dòng, không nháy một chữ |

## Ứng dụng hoàn chỉnh (để so tính năng)

| Dự án | Sao | Giấy phép | Điểm đáng xem |
| --- | --- | --- | --- |
| [pyvideotrans](https://github.com/jianchang512/pyvideotrans) | 20.246 | GPL-3.0 | Dịch kèm lồng tiếng, dừng cho người duyệt ở từng bước |
| [buzz](https://github.com/chidiwilliams/buzz) | 23.712 | MIT | Chạy hoàn toàn trên máy, giao diện desktop |
| [Subtitle Edit](https://github.com/SubtitleEdit/subtitleedit) | 15.490 | MIT | Trình sửa phụ đề: chuẩn để thiết kế màn hình duyệt |
| [SmartSub](https://github.com/buxuku/SmartSub) | 6.450 | MIT | Màn hình hiệu đính, soát lỗi đồng âm bằng AI, dòng lệnh |
| [subsai](https://github.com/absadiki/subsai) | 1.679 | GPL-3.0 | Một giao diện cho nhiều biến thể Whisper (cập nhật lần cuối 04/2026) |
| [Cueaxis](https://github.com/Blue-B/Cueaxis) | 899 | GPL-3.0 | Dịch offline, quy tắc dấu câu riêng cho tiếng Trung, Nhật, Hàn |
| [llm-subtrans](https://github.com/machinewrapped/llm-subtrans) | 680 | MIT | Dịch theo lô, gửi kèm nhãn người nói, nhiều nhà cung cấp AI |

## Thư viện nền (dùng trực tiếp)

| Thư viện | Sao | Giấy phép | Dùng để |
| --- | --- | --- | --- |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | 27.920 | MIT | Nhận diện lời nói bằng Python |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | 56.553 | MIT | Nhận diện trên máy yếu, không cần Python |
| [Whisper](https://github.com/openai/whisper) | 116.700 | MIT | Model gốc |
| [FunASR](https://github.com/modelscope/FunASR) | 21.500 | MIT | Bộ nhận diện thay thế, có phân biệt người nói |
| [silero-vad](https://github.com/snakers4/silero-vad) | 11.023 | MIT | Dò đoạn có giọng nói |
| [ffsubsync](https://github.com/smacke/ffsubsync) | 8.014 | MIT | Tự khớp phụ đề lệch thời gian |

## Lưu ý giấy phép

- **GPL-3.0:** học ý tưởng thì được. Chép code vào dự án thì khi phát hành phải theo GPL-3.0.
- **MIT, BSD, Apache-2.0:** dùng lại được, cả cho sản phẩm bán, miễn giữ thông báo bản quyền.
- Giấy phép ở trên là của mã nguồn. **Model đi kèm có giấy phép riêng**, chưa kiểm tra.

## Đề xuất cho bản đầu

1. `ffmpeg` tách âm thanh, `faster-whisper` nhận diện kèm mốc từng từ.
2. Ngắt dòng theo quy tắc của subgen, để AI chỉnh chỗ ngắt theo nghĩa.
3. Dịch theo lô bằng AI, kèm vài câu trước sau và bảng thuật ngữ.
4. Màn hình duyệt: bản gốc cạnh bản dịch, sửa từng dòng.
5. Xuất SRT, VTT; gắn vào video là tùy chọn.
