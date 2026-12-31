import argparse
import logging
import sys
from pathlib import Path

from . import config, fetch, pipeline


def main() -> None:
    config.load_env()
    if sys.stdout is None:  # mở bằng biểu tượng (pythonw) thì không có cửa sổ, ghi ra file
        sys.stdout = sys.stderr = (config.data_dir() / "subbridge.log").open("w", encoding="utf-8", buffering=1)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("subbridge").setLevel(logging.INFO)
    parser = argparse.ArgumentParser(prog="subbridge", description="Tạo và dịch phụ đề")
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("make", help="tạo phụ đề cho video, âm thanh, link, hoặc dịch file .srt/.vtt")
    make.add_argument("files", nargs="+", help="file hoặc link video; nhiều cái thì làm lần lượt")
    make.add_argument("--to", default="", help="ngôn ngữ cần dịch sang: vi, en, ja, 'Brazilian Portuguese'...")
    make.add_argument("--from", dest="source_language", default="", help="mã ngôn ngữ gốc; bỏ trống để tự nhận")
    make.add_argument("--style", default="natural", help="natural, engaging, formal hoặc mô tả văn phong")
    make.add_argument("--note", default="", help="bối cảnh, xưng hô, thuật ngữ bạn muốn")
    make.add_argument("--bilingual", action="store_true", help="kèm cả dòng tiếng gốc")
    make.add_argument("--fix", action="store_true", help="AI soát lỗi phụ đề tiếng gốc (khi không dịch)")
    make.add_argument("--burn", action="store_true", help="xuất thêm video đã gắn phụ đề")
    make.add_argument("--look", choices=["clean", "bold", "box", "karaoke", "saved"], default="clean", help="kiểu chữ khi gắn vào video; saved = kiểu đã lưu trên giao diện web")
    make.add_argument("--speakers", action="store_true", help="phân biệt người nói (phim, phỏng vấn)")
    make.add_argument("--num-speakers", type=int, default=0, help="số người nói, nếu bạn biết")
    make.add_argument("--review", action="store_true", help="AI soát lại bản dịch thêm một lượt")
    make.add_argument("--music", action="store_true", help="tách giọng khỏi nhạc trước khi nghe; dùng khi nhạc to làm mất chữ")
    make.add_argument("--vision", action="store_true", help="cho AI xem hình những câu khó hiểu nếu chỉ đọc chữ (gửi ảnh chụp từ video tới nguồn AI)")
    make.add_argument("--dub", choices=["over", "replace"], default="", help="lồng tiếng bản dịch: over = thuyết minh, tiếng gốc nhỏ lại; replace = bỏ giọng gốc, giữ nhạc")
    make.add_argument("--embedded", nargs="?", const="auto", default="", metavar="TIẾNG",
                      help="dùng phụ đề có sẵn trong file thay vì nghe, ví dụ --embedded eng")
    make.add_argument("--soft", action="store_true", help="xuất thêm MKV có phụ đề bật tắt được (nhanh, không nén lại)")
    make.add_argument("--series", default="", metavar="TÊN", help="tên bộ phim nhiều tập, để tập sau giữ nhân vật, xưng hô, thuật ngữ của tập trước")
    score = sub.add_parser("eval", help="chấm phụ đề máy làm so với phụ đề chuẩn")
    score.add_argument("made", help="phụ đề cần chấm (.srt, .vtt)")
    score.add_argument("reference", help="phụ đề chuẩn do người làm, cùng ngôn ngữ")
    web = sub.add_parser("web", help="giao diện trên trình duyệt")
    web.add_argument("--port", type=int, default=8766)
    web.add_argument("--host", default="127.0.0.1", help="địa chỉ lắng nghe; chỉ đổi khi chạy trong Docker")
    web.add_argument("--open", action="store_true", help="mở luôn trình duyệt")
    args = parser.parse_args()

    if args.command == "web":
        from . import web as server

        server.serve(args.port, args.open, args.host)
        return
    if args.command == "eval":
        from . import evaluate, subtitles

        try:
            print(evaluate.report(evaluate.compare(*(subtitles.read(Path(p)) for p in (args.made, args.reference)))))
        except (RuntimeError, OSError) as error:
            sys.exit(str(error))
        return
    failed = 0
    for name in args.files:
        source = Path(name)
        try:
            if fetch.is_link(name):
                source = fetch.download(name)
            result = pipeline.make(source, args.to, args.source_language, args.style, args.note, args.bilingual,
                                   args.fix, args.look, args.burn,
                                   args.num_speakers or (-1 if args.speakers else 0), args.review, args.music, args.vision, args.dub,
                                   args.embedded, args.soft, args.series.strip())
        except (RuntimeError, OSError, ValueError) as error:
            print(f"{source.name}: {error}", file=sys.stderr)
            failed += 1
            continue
        print(f"{source.name} (ngôn ngữ gốc: {result['language']})")
        # Video tải từ link nằm trong thư mục dữ liệu, kết quả để ở chỗ đang đứng cho dễ tìm.
        beside = Path.cwd() / source.name if fetch.is_link(name) else source
        for path in pipeline.copy_next_to(beside, result["files"]):
            print("  ", path)
        if result["doubts"]:
            print(f"   {result['doubts']} dòng đáng ngờ, nên nghe lại trên giao diện web")
        if result["warnings"]:
            print(f"   {result['warnings']} dòng vẫn khó đọc kịp, nên xem lại trên giao diện web")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
