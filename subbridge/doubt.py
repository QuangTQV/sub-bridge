"""Tìm phụ đề đáng ngờ để người duyệt xem trước. Chỉ đánh dấu, không tự xóa: có thể đó là lời thật."""

from .evaluate import tokens

LOW = 0.6    # độ tin trung bình của các từ thấp hơn mức này thì cần nghe lại
WORST = 0.25  # một từ có nghĩa thấp hơn mức này thì có thể nghe nhầm từ đó

# Câu Whisper hay tự bịa ở đoạn im lặng hoặc chỉ có nhạc, vì nó học từ phụ đề trên mạng.
PHANTOMS = {" ".join(tokens(p)) for p in (
    "Thank you for watching", "Thanks for watching", "Please subscribe", "Subtitles by the Amara.org community",
    "Like and subscribe", "Please subscribe to my channel", "Thank you so much for watching",
    "Cảm ơn các bạn đã theo dõi", "Cảm ơn các bạn đã xem video", "Hãy đăng ký kênh để ủng hộ kênh của mình nhé",
    "Hãy subscribe cho kênh Ghiền Mì Gõ Để không bỏ lỡ những video hấp dẫn", "Các bạn hãy đăng ký kênh",
    "ご視聴ありがとうございました", "チャンネル登録お願いします", "字幕由Amara.org社区提供", "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目",
    "谢谢观看", "感谢观看", "시청해주셔서 감사합니다", "구독과 좋아요 부탁드립니다",
    "Sous-titres réalisés par la communauté d'Amara.org", "Untertitel der Amara.org-Community",
    "Subtítulos realizados por la comunidad de Amara.org", "Продолжение следует", "Субтитры сделал DimaTorzok")}


def reasons(cues: list[dict]) -> dict[int, str]:
    """{số thứ tự: lý do}"""
    out: dict[int, str] = {}
    said = [" ".join(tokens(c["text"])) for c in cues]
    for i, cue in enumerate(cues):
        if said[i] in PHANTOMS:
            out[i] = "câu máy hay tự bịa khi im lặng hoặc có nhạc"
        elif cue.get("sure") is not None and (cue["sure"][0] < LOW or cue["sure"][1] < WORST):
            out[i] = "máy nghe không chắc"
        elif cue.get("song"):
            out[i] = "chỗ này nghe như nhạc hoặc bài hát"
        elif cue.get("differs"):
            out[i] = "hai model nghe ra khác nhau"
    first = 0
    for i in range(1, len(cues) + 1):
        if i < len(cues) and said[i] and said[i] == said[first]:
            continue
        if i - first >= 3:  # máy nghe bị kẹt thường lặp y nguyên một câu nhiều lần
            out.update({k: "lặp lại nhiều lần liền" for k in range(first, i)})
        first = i
    return {i: why for i, why in out.items() if not cues[i].get("checked")}  # bỏ dòng người dùng đã xem
