import ast
import json
import os
import re
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import numpy
import pytest

from subbridge import (config, desktop, doubt, dub, evaluate, extension, fetch, i18n, intel, live, llm, media, nemotron, parakeet, pipeline, segment, separate,
                       series, settings, shots, song, speakers, stop, subtitles, transcribe, translate, web)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("LLM_CHAIN", raising=False)
    monkeypatch.setenv("UI_LANG", "")
    for name in ("WHISPER_INTEL", "SONGS", "SHOTS"):  # các bước này tải model hoặc chạy trên chip thật
        monkeypatch.setenv(name, "0")


def words(text, start=0.0, step=0.3):
    return [[w, start + i * step, start + i * step + 0.25] for i, w in enumerate(text)]


def fake_ai(system, user):
    """AI giả: hồ sơ video khi phân tích, bản dịch 'T:...' khi dịch."""
    if "biên tập viên" in system:
        return '{"summary": "thử", "glossary": []}'
    batch = json.loads(user[user.index("{"):])
    return json.dumps({k: "T:" + v["text"] for k, v in batch.get("translate", {}).items()})


def edit(ident, edits):
    """Sửa chữ vài dòng như người dùng làm trên trình sửa."""
    doc = pipeline.document(ident)
    for i, text in edits.items():
        doc["rows"][i]["text" if doc["translated"] else "source"] = text
    pipeline.rewrite(ident, doc["rows"], doc["version"])


def test_segment_splits_on_sentences_pauses_and_length():
    spoken = words([" This", " is", " the", " first", " sentence.", " Mr.", " Smith", " met", " Dr.", " Lee", " yesterday."])
    cues = segment.segment(spoken + words([" Later."], start=10))
    assert [c["text"] for c in cues] == ["This is the first sentence.", "Mr. Smith met Dr. Lee yesterday.", "Later."]
    assert cues[-1]["end"] - cues[-1]["start"] >= segment.MIN_SECONDS
    long = segment.segment(words([" word,"] * 40))
    assert len(long) > 1 and all(segment.width(c["text"]) <= segment.LINE * 2 for c in long)
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(long, long[1:]))


def test_wrap_works_without_spaces():
    japanese = "このお店は百年以上も続いていて三代目の田中さんが一人で切り盛りしています。"
    rows = segment.wrap(japanese)
    assert len(rows) == 2 and "".join(rows) == japanese and not rows[1].startswith("。")
    thai = "ร้านนี้เปิดมานานกว่าหนึ่งร้อยปีแล้วและเจ้าของคนปัจจุบันเป็นรุ่นที่สามของครอบครัว"
    rows = segment.wrap(thai)
    assert "".join(rows) == thai and segment.unicodedata.category(rows[-1][0])[0] != "M"
    assert segment.wrap("ngắn thôi") == ["ngắn thôi"]
    assert all(segment.width(r) <= 42 for r in segment.wrap("một hai ba bốn năm sáu bảy tám chín mười mười một mười hai"))


def test_srt_round_trip_and_bilingual(tmp_path):
    cues = [{"start": 1.5, "end": 3661.25, "text": "a < b", "words": []}]
    path = tmp_path / "a.srt"
    path.write_text(subtitles.srt(cues), encoding="utf-8")
    assert "01:01:01,250" in path.read_text(encoding="utf-8")
    assert subtitles.read(path)[0] == {"start": 1.5, "end": 3661.25, "text": "a < b", "words": []}
    assert "a &lt; b" in subtitles.vtt(cues)
    assert subtitles.srt(cues, ["dịch"], bilingual=True).split("\n")[2:4] == ["dịch", "a < b"]
    path.write_bytes(subtitles.vtt(cues, ["Xin chào"]).encode("utf-16"))
    assert subtitles.read(path)[0]["text"] == "Xin chào"


def test_ass_escapes_commands_and_highlights_words():
    cues = [{"start": 0, "end": 2, "text": "one two", "words": [["one", 0, 0.5], [" two", 0.5, 1]]}]
    assert "{\\pos" not in subtitles.ass([{**cues[0], "text": "{\\pos(0,0)}x"}], 1280, 720)
    lit = subtitles.ass(cues, 1280, 720, look="karaoke")
    assert lit.count("Dialogue:") == 2 and "&H0000E5FF&}one" in lit


def test_translation_resumes_and_requires_every_line(monkeypatch):
    cues = [{"start": i, "end": i + 1, "text": f"line {i}", "words": []} for i in range(45)]
    saved = []
    monkeypatch.setattr(llm, "complete", fake_ai)
    assert translate.translate(cues, "vi", done=["cũ"] * 40, save=saved.append)[38:41] == ["cũ", "cũ", "T:line 40"]
    assert len(saved) == 1
    monkeypatch.setattr(llm, "complete", lambda s, u: "{}")
    with pytest.raises(RuntimeError, match="dịch thiếu"):
        translate.translate(cues, "vi", context={})
    monkeypatch.setattr(llm, "complete", lambda s, u: None)
    with pytest.raises(RuntimeError, match="Không gọi được AI"):
        translate.analyze(cues, "vi")


def test_video_to_burned_translation_and_edit(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"
    media._run(["-f", "lavfi", "-i", "color=c=black:s=320x180", "-f", "lavfi", "-i", "sine", "-t", "2",
                "-pix_fmt", "yuv420p", video])
    calls = []

    def heard(audio, language, duration, *_):
        calls.append(audio)
        assert len(transcribe.load_wav(audio)) > 16000
        return {"language": "en", "words": words([" Hello", " world."])}

    monkeypatch.setattr(transcribe, "transcribe", heard)
    monkeypatch.setattr(llm, "complete", fake_ai)
    result = pipeline.make(video, "vi", burn=True)
    assert [Path(f).name for f in result["files"]] == ["v.vi.srt", "v.vi.vtt", "v.vi.mp4"]
    assert media.probe(Path(result["files"][2]))["width"] == 320
    edit(result["id"], {0: "Chào\nbạn"})
    assert "Chào bạn" in Path(result["files"][0]).read_text(encoding="utf-8")
    # Đổi ngôn ngữ thì không nghe lại; chạy lại ngôn ngữ cũ thì giữ bản đã sửa tay.
    pipeline.make(video, "fr")
    pipeline.make(video, "vi")
    assert len(calls) == 1
    assert "Chào bạn" in Path(result["files"][0]).read_text(encoding="utf-8")


def test_web_upload_edit_and_guards(monkeypatch):
    monkeypatch.setattr(llm, "complete", fake_ai)
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    token = {"X-Token": web.TOKEN}
    srt = b"1\n00:00:01,000 --> 00:00:03,000\n<b>Hello</b> & bye\n"
    try:
        assert "SubBridge" in httpx.get(url).text
        assert httpx.get(url, headers={"Host": "evil.test"}).status_code == 403
        assert httpx.post(f"{url}/create?name=a.srt&to=vi", content=srt).status_code == 403
        assert httpx.post(f"{url}/create?name=..%2F..%2Fa.srt&to=vi", content=srt, headers=token).status_code == 202
        for _ in range(200):
            state = httpx.get(f"{url}/status").json()
            if not state["running"]:
                break
            time.sleep(0.05)
        assert state["error"] == "" and state["done"]
        ident = state["done"]
        page = httpx.get(f"{url}/job/{ident}").text
        doc = pipeline.document(ident)
        assert "T:Hello & bye" in page and "<b>Hello" not in page
        assert httpx.post(f"{url}/save/{ident}", json={**doc, "rows": [{**doc["rows"][0], "text": "Xin chao </script>"}]}, headers=token).status_code == 200
        assert "Xin chao </script>" not in httpx.get(f"{url}/job/{ident}").text
        assert httpx.post(f"{url}/save/{ident}", json=doc, headers=token).status_code == 409  # trang cũ không được lưu đè
        got = httpx.get(f"{url}/file/{ident}/a.vi.srt", headers={"Range": "bytes=0-0"})
        assert got.status_code == 206 and got.content == b"1"
        assert "Xin chao" in httpx.get(f"{url}/file/{ident}/a.vi.srt").text
        for bad in (f"/file/{ident}/project.json", f"/file/{ident}/..%2Fproject.json", "/job/..%2F..", "/media/zz"):
            assert httpx.get(url + bad).status_code == 404
    finally:
        server.shutdown()


def test_speakers_are_assigned_and_split_cues():
    said = words([" a", " bee.", " c", " d", " e."])
    labelled = speakers.assign(said, [(0.0, 0.55, 7), (0.6, 0.85, 3), (0.9, 9.0, 7)])
    assert [w[3] for w in labelled] == ["S1"] * 5  # một từ lẻ giữa câu không đổi người
    labelled = speakers.assign(said, [(0.0, 0.55, 7), (0.9, 9.0, 3)])  # mép đoạn lệch một từ
    assert [w[3] for w in labelled] == ["S1", "S1", "S2", "S2", "S2"]
    cues = segment.segment(labelled)
    assert [(c["speaker"], c["text"]) for c in cues] == [("S1", "a bee."), ("S2", "c d e.")]
    assert speakers.assign(said, [])[0][3] is None


def test_turning_on_speakers_reuses_transcript_and_sends_labels(tmp_path, monkeypatch):
    audio = tmp_path / "a.wav"
    media._run(["-f", "lavfi", "-i", "sine", "-t", "2", audio])
    heard, asked = [], []
    monkeypatch.setattr(transcribe, "transcribe",
                        lambda *a: heard.append(1) or {"language": "en", "words": words([" Hi.", " Bye."])})
    monkeypatch.setattr(speakers, "turns", lambda data, count: [(0, 0.28, 0), (0.28, 2, 1)])

    def ai(system, user):
        asked.append(user)
        if "duyệt phụ đề" in system:
            return '{"1": "đã soát"}'
        return fake_ai(system, user)

    monkeypatch.setattr(llm, "complete", ai)
    pipeline.make(audio, "vi")
    result = pipeline.make(audio, "vi", speakers=-1, review=True)
    assert len(heard) == 1  # không nghe lại
    assert any('"who": "S2"' in a for a in asked)
    assert "đã soát" in Path(result["files"][0]).read_text(encoding="utf-8")
    before = len(asked)
    pipeline.make(audio, "vi", speakers=-1, review=True)
    assert len(asked) == before


def test_long_turns_survive_missing_punctuation():
    said = words([" w"] * 12)
    labelled = speakers.assign(said, [(0.0, 1.75, 0), (1.8, 9.0, 1)])
    assert [w[3] for w in labelled] == ["S1"] * 6 + ["S2"] * 6


def test_punctuation_is_copied_without_changing_words(monkeypatch):
    said = words([" hello", " world", " how", " are", " you"])
    monkeypatch.setattr(llm, "complete", lambda s, u: "Hello, world! How were you?")
    marked = translate.punctuate(said)
    assert [w[0] for w in marked] == [" hello,", " world!", " how", " are", " you?"]
    assert [w[1:] for w in marked] == [w[1:] for w in said]
    chinese = words(list("今天很好我们走吧"))
    monkeypatch.setattr(llm, "complete", lambda s, u: "今天很好。我们走吧！")
    assert "".join(w[0] for w in translate.punctuate(chinese)) == "今天很好。我们走吧！"
    monkeypatch.setattr(llm, "complete", lambda s, u: None)
    assert translate.punctuate(said) == said
    assert segment.unpunctuated(words([" word"] * 40)) and not segment.unpunctuated(words([" word."] * 40))


def test_edited_profile_retranslates_and_keeps_hand_edits(tmp_path, monkeypatch):
    srt = tmp_path / "a.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nHello\n\n2\n00:00:04,000 --> 00:00:06,000\nBye\n", encoding="utf-8")
    seen = []

    def ai(system, user):
        if "biên tập viên" in system:
            seen.append("analyze")
            return '{"summary": "thử", "people": [{"name": "Ông", "label": "S1"}], "glossary": "sai khuôn"}'
        batch = json.loads(user)["translate"]
        mark = "cháu" if "xưng cháu" in system else "T"
        return json.dumps({k: f"{mark}:{v['text']}" for k, v in batch.items()})

    monkeypatch.setattr(llm, "complete", ai)
    result = pipeline.make(srt, "vi")
    ident, out = result["id"], Path(result["files"][0])
    edit(ident, {0: "Sửa tay"})
    profile = {"summary": "thử", "people": [{"name": '"><b>', "address": "xưng cháu"}, {"name": ""}]}
    pipeline.retranslate(ident, profile)
    text = out.read_text(encoding="utf-8")
    assert "Sửa tay" in text and "cháu:Bye" in text
    page = web.job_page(ident).decode()
    assert "&quot;&gt;&lt;b&gt;" in page and '"><b>' not in page
    # Chạy lại với ghi chú khác: hồ sơ đã sửa và dòng sửa tay vẫn còn.
    pipeline.make(srt, "vi", note="mới")
    text = out.read_text(encoding="utf-8")
    assert seen == ["analyze"] and "Sửa tay" in text and "cháu:Bye" in text

    # Dịch lại bị lỗi giữa chừng thì trang job vẫn mở được.
    monkeypatch.setattr(llm, "complete", lambda s, u: None)
    with pytest.raises(RuntimeError):
        pipeline.retranslate(ident, {"summary": "khác"})
    assert pipeline.project(ident)[2] == ["Sửa tay", "Bye"]
    assert "Sửa tay" in web.job_page(ident).decode()


def test_stranded_sentence_start_moves_to_its_sentence():
    said = [[" Done.", 0, 1], [" We", 1.0, 1.9], [" play", 6.0, 6.3], [" it.", 6.3, 6.6]]
    cues = segment.segment(segment.rejoin(said))
    assert [c["text"] for c in cues] == ["Done.", "We play it."] and cues[1]["start"] > 5
    for kept in ([[" Done.", 0, 1], [" Yes.", 1, 1.4], [" Next", 6, 6.3]],  # câu ngắn trọn vẹn
                 [[" Done.", 0, 1], [" We", 1, 1.9], [" play", 2.2, 2.5]],  # nghỉ ngắn
                 [[" and", 0, 1], [" we", 1, 1.9], [" play", 6, 6.3]]):     # không ở đầu câu
        assert segment.rejoin(kept) == kept


def test_web_retranslate(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "complete", fake_ai)
    srt = tmp_path / "a.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nHello\n", encoding="utf-8")
    ident = pipeline.make(srt, "vi")["id"]
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url, token = f"http://127.0.0.1:{server.server_port}", {"X-Token": web.TOKEN}
    try:
        assert 'id="again"' in httpx.get(f"{url}/job/{ident}").text
        assert httpx.post(f"{url}/retranslate/{ident}", json={"profile": {}}).status_code == 403
        assert httpx.post(f"{url}/retranslate/{ident}", json={"profile": "x"}, headers=token).status_code == 400
        body = {"profile": {"summary": "bối cảnh mới"}}
        assert httpx.post(f"{url}/retranslate/{ident}", json=body, headers=token).status_code == 202
        for _ in range(200):
            state = httpx.get(f"{url}/status").json()
            if not state["running"]:
                break
            time.sleep(0.05)
        assert state["done"] == ident and state["error"] == ""
        assert "bối cảnh mới" in httpx.get(f"{url}/job/{ident}").text
        assert pipeline.make(srt)["id"] == ident  # chỉ còn tiếng gốc
        assert httpx.post(f"{url}/retranslate/{ident}", json=body, headers=token).status_code == 400
    finally:
        server.shutdown()


def test_separation_keeps_length_and_only_reruns_when_toggled(tmp_path, monkeypatch):
    audio = tmp_path / "a.wav"
    media._run(["-f", "lavfi", "-i", "sine=frequency=440", "-t", "65", audio])
    monkeypatch.setattr(separate, "_engine", lambda: lambda samples: samples.mean(axis=0))
    out = separate.vocals(audio, tmp_path / "out.wav")
    before = transcribe.load_wav(media.extract_audio(audio, tmp_path / "plain.wav"))
    after = transcribe.load_wav(out)
    assert len(before) == len(after)
    # ffmpeg giảm âm lượng khi nhân đôi kênh, nên so dạng sóng sau khi cân bằng.
    assert abs(before / before.max() - after / after.max()).max() < 0.02  # mép đoạn liền mạch, không trôi thời gian
    assert not (tmp_path / "music.wav").exists()
    heard = []
    monkeypatch.setattr(transcribe, "transcribe", lambda *a: heard.append(1) or {"language": "en", "words": words([" Hi."])})
    for music, times in ((False, 1), (True, 2), (True, 2), (False, 3)):
        pipeline.make(audio, music=music)
        assert len(heard) == times


def test_short_gaps_are_closed():
    cues = segment.retime([{"start": 0, "end": 2, "text": "a"}, {"start": 2.4, "end": 4, "text": "b"}, {"start": 6, "end": 8, "text": "c"}])
    assert [c["end"] for c in cues] == [2.35, 4, 8]


def test_evaluation_scores_text_and_timing():
    right = [{"start": 0, "end": 2, "text": "Xin chào các bạn."}, {"start": 70, "end": 72, "text": "Tạm biệt!"}]
    assert evaluate.compare(right, right)["words"] == 0 and evaluate.compare(right, right)["starts"] == 1
    got = evaluate.compare([{"start": 1, "end": 2, "text": "xin chào cả bạn"}], right)
    assert got["words"] == pytest.approx(3 / 6) and got["starts"] == 0
    assert evaluate.error_rate("今天很好", "今天不好。") == pytest.approx(1 / 4)
    assert evaluate.tokens("Tiếng Việt, 2 lần") == ["tiếng", "việt", "2", "lần"]


def test_doubtful_lines_are_marked_not_removed():
    said = [[" Clear", 0, .3, None, .95], [" words.", .3, .6, None, .9], [" Mumbled", 2, 2.3, None, .3], [" things.", 2.3, 2.6, None, .4]]
    cues = segment.segment(speakers.assign(said, [(0, 9, 0)]))
    assert list(doubt.reasons(cues)) == [1] and cues[0]["speaker"] == "S1"
    cues = [{"text": t} for t in ("Hi.", "Yes.", "Yes!", "yes", "Thank you for watching!", "Bye.", "Bye.")]
    assert list(doubt.reasons(cues)) == [4, 1, 2, 3]
    assert doubt.reasons([{"text": "♪"}, {"text": "♪"}, {"text": "♪"}]) == {}


def test_long_video_is_read_in_parts_and_batches_end_at_pauses(monkeypatch):
    asked = []
    monkeypatch.setattr(llm, "complete", lambda s, u: asked.append(u) or '{"summary": "p%s"}' % len(asked))
    cues = [{"text": f"{i} " + "x" * 98} for i in range(1300)]
    assert translate.analyze(cues, "vi") == {"summary": "p3"}
    assert '"p1"' in asked[1] and '"p2"' in asked[2] and all(sum(f"\n{i} x" in a for a in asked) == 1 for i in (1, 499, 500, 1299))

    cues = [{"start": i + (5 if i >= 27 else 0), "end": i + .9 + (5 if i >= 27 else 0), "text": f"Bob {i}", "words": []} for i in range(60)]
    sizes, context = [], {"glossary": [{"source": "Al", "target": "An"}]}

    def ai(system, user):
        batch = json.loads(user)["translate"]
        sizes.append(len(batch))
        return json.dumps({"lines": {k: "Bốp " + k for k in batch}, "terms": {"Bob": "Bốp", "Zed": "Bốp", "al": "khác", "0": "không có"}})

    monkeypatch.setattr(llm, "complete", ai)
    translate.translate(cues, "vi", context=context)
    assert sizes == [27, 33]
    assert context["glossary"] == [{"source": "Al", "target": "An"}, {"source": "Bob", "target": "Bốp"}]


def test_unclear_lines_are_translated_with_a_frame(monkeypatch):
    cues = [{"start": i, "end": i + 1, "text": f"line {i}", "words": []} for i in range(3)]
    seen = []

    def ai(system, user, images=()):
        if images:
            seen.append(images)
            return '{"lines": {"1": "máy kéo", "2": "không được hỏi"}}'
        return '{"lines": {"0": "a", "1": "cái này", "2": "c"}, "look": [1, 99]}'

    monkeypatch.setattr(llm, "complete", ai)
    assert translate.translate(cues, "vi", context={}, see=lambda i: b"jpg%d" % i) == ["a", "máy kéo", "c"]
    assert seen == [[b"jpg1"]]
    assert translate.translate(cues, "vi", context={}) == ["a", "cái này", "c"] and len(seen) == 1


def test_long_sentences_break_where_the_ai_says(monkeypatch):
    said = words([f" word{i}" for i in range(20)], step=.26)
    text = "".join(w[0] for w in said).strip()
    monkeypatch.setattr(llm, "complete", lambda s, u: json.dumps({"0": text.replace("word8 ", "word8\n")}))
    marked = translate.split_long(said)
    assert [w[:3] for w in marked] == said and [i for i, w in enumerate(marked) if w[5]] == [8]
    assert segment.segment(marked)[0]["text"].endswith("word8")
    assert not segment.crowded(words([" word,"] * 40))


def test_claude_images_travel_inside_the_prompt(monkeypatch):
    sent = []

    def run(name, args, prompt, output="", images=()):
        sent.append((args, json.loads(prompt)))
        return '{"type":"system"}\n{"type":"result","is_error":false,"result":"ok"}\n'

    monkeypatch.setattr(llm, "_run_cli", run)
    monkeypatch.setenv("LLM_CHAIN", "command,claude_cli")
    monkeypatch.setenv("AI_COMMAND", "x")
    assert llm.complete("s", "u", [b"jpg"]) == "ok"
    args, message = sent[0]
    assert args[args.index("--tools") + 1] == "" and message["message"]["content"][0]["source"]["data"] == "anBn"


def test_dub_schedule_never_overlaps_or_runs_past_the_end():
    plan = dub.schedule([0, 2, 4, 9], [3, 3, 1, 3], 10)
    ends = [b + s / v for (b, v), s in zip(plan, [3, 3, 1, 3])]
    assert all(e <= b for e, (b, _) in zip(ends, plan[1:])) and ends[-1] <= 10.001
    assert all(1 <= v <= dub.FASTEST for _, v in plan)
    assert dub.schedule([1, 5], [1, 1], 10) == [(1, 1.0), (5, 1.0)]


def test_dub_groups_sentences_and_casts_voices():
    cues = [{"start": 0, "end": 1, "speaker": "S1"}, {"start": 1.1, "end": 2, "speaker": "S1"}, {"start": 2.1, "end": 3, "speaker": "S2"},
            {"start": 3, "end": 4, "speaker": "S2"}]
    spoken = dub.utterances(cues, ["Một câu", "dài.", "Khác", "♪"])
    assert [(u["text"], u["who"], u["end"]) for u in spoken] == [("Một câu dài.", "S1", 2), ("Khác", "S2", 3)]
    voices = [{"ShortName": n, "Gender": g, "Locale": l, "LocaleName": m} for n, g, l, m in (
        ("vi-F", "Female", "vi-VN", "Vietnamese (Vietnam)"), ("vi-M", "Male", "vi-VN", "Vietnamese (Vietnam)"),
        ("pt-P", "Male", "pt-PT", "Portuguese (Portugal)"), ("pt-B", "Male", "pt-BR", "Portuguese (Brazil)"))]
    assert [v["ShortName"] for v in dub.candidates("pt", voices)] == ["pt-B"]
    assert [v["ShortName"] for v in dub.candidates("Brazilian Portuguese", voices)] == ["pt-B"]
    assert dub.candidates("Klingon", voices) == []
    people = [{"label": "S1", "voice": "nam"}, {"label": "S2", "voice": "Nam"}, {"label": "S3", "voice": ""}]
    assert dub.cast(["S1", "S2", "S1", "S3"], people, voices[:2]) == {"S1": "vi-M@1", "S2": "vi-M@1.13", "S3": "vi-F@1"}


def test_dubbed_video_and_audio(tmp_path, monkeypatch):
    video, audio = tmp_path / "v.mkv", tmp_path / "a.mp3"
    media._run(["-f", "lavfi", "-i", "color=c=black:s=320x180", "-f", "lavfi", "-i", "sine", "-t", "4", "-pix_fmt", "yuv420p", video])
    media._run(["-f", "lavfi", "-i", "sine", "-t", "4", audio])
    monkeypatch.setattr(transcribe, "transcribe", lambda *a: {"language": "en", "words": words([" Hello", " world."], start=1)})
    monkeypatch.setattr(llm, "complete", fake_ai)
    monkeypatch.setattr(dub, "_edge_voices", lambda: [{"ShortName": "vi-F", "Gender": "Female", "Locale": "vi-VN", "LocaleName": "x"}])
    monkeypatch.setattr(separate, "_engine", lambda: lambda samples: samples.mean(axis=0))
    made = []

    def voice(text, name, path):
        made.append(text)
        media._run(["-f", "lavfi", "-i", "sine=frequency=2000", "-t", "1", path])

    monkeypatch.setitem(dub.ENGINES, "edge", voice)
    for source, end in ((video, ".mp4"), (audio, ".mp3")):
        for mode in ("over", "replace"):
            out = Path(pipeline.make(source, "vi", voice=mode, burn=source == video)["files"][-1])
            info = media.probe(out)
            assert out.name == f"{source.stem}.vi.dub{end}" and info["audio"] and abs(info["duration"] - 4) < .15
    assert made == ["T:Hello world."] * 2  # chạy lại dùng giọng đã tạo
    with pytest.raises(RuntimeError, match="ngôn ngữ đích"):
        pipeline.make(video, voice="over")
    page = web.job_page(pipeline.job_id(video)).decode()
    assert 'id="dub"' in page and "v.vi.dub.mp4" in page


def test_shared_voice_is_pitched(tmp_path, monkeypatch):
    monkeypatch.setattr(dub, "_edge_voices", lambda: [{"ShortName": "vi-F", "Gender": "Female", "Locale": "vi-VN", "LocaleName": "x"}])
    monkeypatch.setitem(dub.ENGINES, "edge", lambda text, name, path: media._run(["-f", "lavfi", "-i", "sine=frequency=400", "-t", "1", path]))
    a, b = dub.speech([{"text": "a", "who": "S1"}, {"text": "b", "who": "S2"}], "vi", [], tmp_path / "voice")
    tones = [abs(numpy.fft.rfft(dub._samples(p)[:22050])).argmax() * 2 for p in (a, b)]
    assert tones == [400, pytest.approx(452, abs=4)] and abs(len(dub._samples(a)) - len(dub._samples(b))) < 4000
    assert sorted(p.name for p in (tmp_path / "voice").iterdir()) == sorted((a.name, b.name))


def test_web_dub_request_and_doubt_marks(tmp_path, monkeypatch):
    audio = tmp_path / "a.mp3"
    media._run(["-f", "lavfi", "-i", "sine", "-t", "2", audio])
    monkeypatch.setattr(transcribe, "transcribe", lambda *a: {"language": "en", "words": [[" Hi.", 0, .5, None, .2]]})
    monkeypatch.setattr(llm, "complete", fake_ai)
    asked = []
    monkeypatch.setattr(pipeline, "dub_in", lambda ident, voice, burned: asked.append((ident, voice, burned)))
    ident = pipeline.make(audio, "vi")["id"]
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url, token = f"http://127.0.0.1:{server.server_port}", {"X-Token": web.TOKEN}
    try:
        page = httpx.get(f"{url}/job/{ident}").text
        assert "máy nghe không chắc" in page and 'id="only"' in page
        assert httpx.post(f"{url}/dub/{ident}").status_code == 403
        assert httpx.post(f"{url}/dub/{ident}", json={"voice": "x"}, headers=token).status_code == 400
        assert httpx.post(f"{url}/dub/{ident}", json={"voice": "replace", "burned": True}, headers=token).status_code == 202
        for _ in range(100):
            if not httpx.get(f"{url}/status").json()["running"]:
                break
            time.sleep(0.05)
        assert asked == [(ident, "replace", True)]
    finally:
        server.shutdown()


def test_segments_do_not_stick_together():
    from types import SimpleNamespace as N
    make = lambda *said: N(words=[N(word=w, start=0, end=1, probability=1) for w in said])
    assert [w[0] for w in transcribe._words(make("là", " vì", " nhận"), 2)] == [" là", " vì", " nhận"]
    assert [w[0] for w in transcribe._words(make("今", "天"))] == ["今", "天"] and transcribe._words(N(words=None)) == []


def test_quiet_speech_is_raised_next_to_loud():
    t = numpy.arange(16000 * 6, dtype=numpy.float32) / 16000
    tone = numpy.sin(2 * numpy.pi * 200 * t).astype(numpy.float32)
    out = transcribe.level(numpy.concatenate([tone * .6, tone * .012]))
    assert len(out) == 16000 * 12 and abs(out[:48000]).max() == pytest.approx(.6, abs=.01)
    assert abs(out[-48000:]).max() == pytest.approx(.36, abs=.02) and abs(out).max() <= 1
    assert transcribe.level(numpy.zeros(100, numpy.float32)).max() == 0


def test_silent_dropouts_are_found():
    said = [[" a", 0, 1], [" b", 1, 2], [" c", 9, 10]]
    assert transcribe.holes([(0, 10), (20, 23), (30, 31)], said) == [(2, 9), (20, 23)]
    assert transcribe.holes([(0, 9)], [[" kéo", 0, 9]]) == [(1.2, 9)]  # từ bị kéo dài để phủ câu bị bỏ sót
    assert transcribe.holes([(0, 3.5)], said) == [] and transcribe.holes([], said) == []


def test_long_audio_is_heard_in_parts_and_resumes(tmp_path, monkeypatch):
    import wave

    monkeypatch.setattr(transcribe, "PART", 10)
    rate = transcribe.RATE
    sound = (numpy.random.default_rng(1).normal(0, .2, 32 * rate).clip(-1, 1) * 32767).astype(numpy.int16)
    sound[int(10.2 * rate):int(11 * rate)] = 0  # chỗ yên gần mốc 10 giây
    path = tmp_path / "a.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setparams((1, 2, rate, 0, "NONE", ""))
        handle.writeframes(sound.tobytes())
    pieces = transcribe.parts(path)
    assert 10.2 < pieces[0][1] < 11 and pieces[-1][1] == 32 and all(a[1] == b[0] for a, b in zip(pieces, pieces[1:]))

    known, kept = [], []

    def hear(model, part, language, offset, total):
        known.append(language)
        if len(known) == 3:
            raise RuntimeError("mất điện")
        return ([], "la") if offset == 0 else ([[" hi", 1.0, 1.5, None, .9]], "en")  # đoạn đầu chỉ có nhạc, đoán sai tiếng

    monkeypatch.setattr(transcribe, "_hear", hear)
    monkeypatch.setattr(intel, "whisper", lambda *a, **k: None)
    with pytest.raises(RuntimeError):
        transcribe.transcribe(path, keep=kept.append)
    out = transcribe.transcribe(path, saved=kept[-1])
    assert known == ["", "", "en", "en"] and out["language"] == "en"
    assert [w[1] for w in out["words"]] == [round(p[0] + 1, 3) for p in pieces[1:]]


def test_embedded_and_soft_subtitles(tmp_path, monkeypatch):
    video, sub, movie = tmp_path / "v.mp4", tmp_path / "s.srt", tmp_path / "phim.mkv"
    media._run(["-f", "lavfi", "-i", "color=c=black:s=320x180", "-f", "lavfi", "-i", "sine", "-t", "3", "-pix_fmt", "yuv420p", video])
    sub.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello there\n", encoding="utf-8")
    media.attach(video, sub, "eng", movie)
    assert [(s["language"], s["text"]) for s in media.probe(movie)["subs"]] == [("eng", True)]
    monkeypatch.setattr(transcribe, "transcribe", lambda *a: pytest.fail("không được nghe lại"))
    monkeypatch.setattr(llm, "complete", fake_ai)
    result = pipeline.make(movie, "vi", track="en", soft=True)
    made = media.probe(Path(result["files"][-1]))
    assert [s["language"] for s in made["subs"]] == ["vi", "eng"] and result["language"] == "eng"
    assert "T:Hello there" in Path(result["files"][0]).read_text(encoding="utf-8")
    with pytest.raises(RuntimeError, match="đang có: eng"):
        pipeline.make(movie, "vi", track="ja")
    assert pipeline.pick_track({"subs": [{"stream": 2, "language": "eng", "text": False}]}, "auto") is None


def test_links_are_checked_and_reused(monkeypatch):
    from subbridge import fetch

    with pytest.raises(RuntimeError):
        fetch.download("file:///C:/secret.txt")
    opened = []

    class Loader:
        def __init__(self, options):
            self.folder = Path(options["outtmpl"]).parent

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url):
            opened.append(url)
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / "phim.mp4").write_bytes(b"x")
            return {"requested_downloads": [{"filepath": str(self.folder / "phim.mp4")}]}

    monkeypatch.setattr("yt_dlp.YoutubeDL", Loader)
    first = fetch.download("https://example.test/v")
    assert fetch.download("https://example.test/v") == first and len(opened) == 1 and first.name == "phim.mp4"


def test_buried_speech_is_put_back_where_it_was_said(monkeypatch):
    from types import SimpleNamespace as N

    rate = transcribe.RATE
    rng = numpy.random.default_rng(1)
    sound = numpy.zeros(40 * rate, numpy.float32)
    sound[:20 * rate] = rng.normal(0, .1, 20 * rate)  # ồn 20 giây đầu, sau đó im lặng
    words = [[" Hi.", 1.0, 1.5, None, .9]]
    assert transcribe.noisy(sound, words) == [(1.5, 40.0)] and transcribe.noisy(sound * 0, words) == []

    def hear(audio, **options):
        assert options["vad_filter"] is False and len(audio) == int((1 + 2 + 1 + 3 * transcribe.GLUE) * rate)
        said = [(" Hi", .2, .6, .9), (" Come", 1.7, 2.2, .9), (" on.", 2.2, 2.6, .8), (" hmm", 4.7, 5.0, .1)]
        return [N(words=[N(word=w, start=a, end=b, probability=p) for w, a, b, p in said])], N(language="en")

    out, language = transcribe._listen(N(transcribe=hear), sound, [(1, 2), (10, 12), (15, 16)], words, "", "la")
    # Trùng chữ đã có và chữ đoán bừa thì bỏ; "Come" bị kéo lùi vào quãng lặng được trả về đúng khoảng của nó.
    assert out == [words[0], [" Come", 10, 10.4, None, .9], [" on.", 10.4, 10.8, None, .8]] and language == "en"


def test_noise_is_searched_for_voices_in_the_original_file(tmp_path, monkeypatch):
    source = tmp_path / "a.wav"
    media._run(["-f", "lavfi", "-i", "sine", "-t", "50", source])
    seen = []
    monkeypatch.setattr(separate, "_engine", lambda: lambda s: seen.append(s.shape) or s.mean(axis=0))
    monkeypatch.setattr("faster_whisper.vad.get_speech_timestamps", lambda sound, options: [{"start": 32000, "end": 48000}])
    found = separate.spoken(source, [(5, 45)])
    assert [f[:2] for f in found] == [(6, 7), (36, 37)] and all(len(f[2]) == 16000 for f in found)  # mốc giờ tính trong file gốc, không phải trong đoạn cắt
    assert [round(s[1] / separate.RATE) for s in seen] == [32, 12]


def test_invented_lines_are_dropped_when_the_two_listenings_disagree(monkeypatch):
    from types import SimpleNamespace as N

    word = lambda t, a: [t, a, a + .3, None, .9]
    heard = [{0: [word(" Come", 1), word(" on", 1.3)], 1: [word(" Please", 5), word(" subscribe", 5.3)]}, {0: [word("come", 1)]}]
    monkeypatch.setattr(transcribe, "_packed", lambda *a: (heard.pop(0), N(language="en")))
    silence = numpy.zeros(16000 * 8, numpy.float32)
    out, _ = transcribe._listen(None, silence, [(1, 2), (5, 6)], [], "en", "en", [silence[:16000]] * 2)
    assert [w[0] for w in out] == [" Come", " on"]


def test_one_person_with_many_labels_keeps_one_voice():
    people = [{"name": "Tom", "label": "S2, S4; có thể lẫn ở S8", "voice": "nam"}, {"name": "Celia", "label": "S3, S8", "voice": "nữ"},
              {"name": "Barley", "label": "có thể là S7", "voice": "nam"}]
    voices = [{"ShortName": "m", "Gender": "Male"}, {"ShortName": "f", "Gender": "Female"}]
    got = dub.cast(["S2", "S3", "S4", "S7", "S8"], people, voices)
    assert got["S2"] == got["S4"] == "m@1" and got["S3"] == got["S8"] == "f@1" and got["S7"].startswith("m@") and got["S7"] != got["S2"]


def test_flaky_voice_service_is_retried_without_losing_the_rest(tmp_path, monkeypatch):
    asked = []

    def flaky(text, voice, path):
        asked.append(text)
        if text == "hai" and asked.count("hai") < 3 or text == "hỏng":
            raise ConnectionError
        path.write_bytes(b"x" * 200)

    monkeypatch.setitem(dub.ENGINES, "edge", flaky)
    monkeypatch.setattr(dub, "voices_for", lambda target, who, people, chosen: ("edge", {None: "v@1"}))
    say = lambda *texts: [{"text": t, "who": None} for t in texts]
    with pytest.raises(RuntimeError):
        dub.speech(say("một", "hai", "ba"), "vi", [], tmp_path)  # lượt hai chỉ còn một câu mà vẫn lỗi thì báo
    assert all(p.exists() for p in dub.speech(say("một", "hai", "ba"), "vi", [], tmp_path)) and asked.count("một") == 1
    with pytest.raises(RuntimeError, match="ConnectionError"):
        dub.speech(say("hỏng"), "vi", [], tmp_path)


def rows_of(ident):
    doc = pipeline.document(ident)
    return doc["version"], doc["rows"]


def three_lines(tmp_path, monkeypatch, ai=fake_ai):
    monkeypatch.setattr(llm, "complete", ai)
    srt = tmp_path / "a.srt"
    srt.write_text("".join(f"{n}\n00:00:0{n},000 --> 00:00:0{n},900\n{text}\n\n" for n, text in ((1, "one two"), (3, "three"), (5, "five"))), encoding="utf-8")
    return srt


def test_editor_splits_merges_and_keeps_other_languages_in_step(tmp_path, monkeypatch):
    asked = []

    def ai(system, user):
        if "biên tập viên" not in system:
            asked.append(sorted(json.loads(user)["translate"]))
        return fake_ai(system, user)

    srt = three_lines(tmp_path, monkeypatch, ai)
    pipeline.make(srt, "fr")
    ident = pipeline.make(srt, "vi")["id"]
    version, rows = rows_of(ident)
    first, second, third = rows
    pipeline.rewrite(ident, [
        {**third, "start": 7, "end": 8},                                         # dời giờ
        {**first, "end": 1.4, "source": "one", "text": "một"},                   # tách
        {**first, "start": 1.4, "source": "two", "text": "hai"},
        second,
        {"from": [], "start": 4, "end": 4.5, "source": "", "text": "[cười]", "who": "S1"},  # thêm
    ], version)
    _, cues, lines = pipeline.project(ident)
    assert lines == ["một", "hai", "T:three", "[cười]", "T:five"]
    assert [c["start"] for c in cues] == [1, 1.4, 3, 4, 7] and cues[3]["speaker"] == "S1"
    saved = pipeline.read_json(pipeline.job_dir(ident) / "lines-vi.json")
    assert sorted(saved["kept"]) == ["0", "1", "3"] and saved["complete"]  # chỉ dòng bị sửa mới tính là sửa tay

    asked.clear()
    pipeline.make(srt, "fr")  # tiếng Pháp chỉ dịch bù hai dòng bị tách, dòng thêm không có câu gốc thì để trống
    assert pipeline.project(ident)[2] == ["T:one", "T:two", "T:three", "", "T:five"] and asked == [["0", "1"]]

    pipeline.make(srt, "vi")
    version, rows = rows_of(ident)
    merged = {**rows[0], "from": [0, 1], "end": rows[1]["end"], "source": "one two", "text": "một hai"}
    pipeline.rewrite(ident, [merged, *rows[3:]], version)  # gộp và xóa
    assert pipeline.project(ident)[2] == ["một hai", "[cười]", "T:five"]
    pipeline.make(srt, "fr")
    assert pipeline.project(ident)[2] == ["T:one T:two", "", "T:five"]


def test_editor_refuses_bad_or_stale_documents(tmp_path, monkeypatch):
    ident = pipeline.make(three_lines(tmp_path, monkeypatch), "vi")["id"]
    version, rows = rows_of(ident)
    for bad in ([], "x", [{**rows[0], "end": rows[0]["start"]}], [{**rows[0], "start": float("nan")}], [{**rows[0], "source": "", "text": " "}]):
        with pytest.raises(ValueError):
            pipeline.rewrite(ident, bad, version)
    assert rows_of(ident) == (version, rows)
    pipeline.rewrite(ident, rows, version)
    assert rows_of(ident)[1] == rows
    pipeline.rewrite(ident, [{**rows[0], "text": "đổi", "from": [0, 99, "x"], "who": "<b>"}, *rows[1:]], rows_of(ident)[0])
    with pytest.raises(pipeline.Stale):
        pipeline.rewrite(ident, rows, version)


def test_word_times_and_doubts_follow_edits():
    old = {"start": 1, "end": 3, "text": "one two three", "words": [["one", 1, 1.4], [" two", 1.5, 1.9], [" three", 2, 2.8]]}
    times = lambda **row: [[w[0].strip(), *w[1:]] for w in pipeline._words({"start": 1, "end": 3, "source": old["text"], **row}, [old])]
    assert times(start=1.5, source="two three", end=2.5) == [["two", 1.5, 1.9], ["three", 2, 2.5]]
    assert times(start=11, end=13)[0] == ["one", 11, 11.4]   # dời cả dòng
    assert times(source="one too three") == [] and times(start=20, end=21) == []
    said = {"start": 0, "end": 1, "text": "Hi", "sure": [.2, .2]}
    assert doubt.reasons([said]) and not doubt.reasons([{**said, "checked": True}])


def test_ai_fix_does_not_overwrite_a_hand_corrected_source(tmp_path, monkeypatch):
    srt = three_lines(tmp_path, monkeypatch, lambda system, user: '{"0": "one too"}')
    ident = pipeline.make(srt, fix=True)["id"]
    edit(ident, {0: "one, two"})
    pipeline.make(srt, fix=True)
    assert pipeline.project(ident)[1][0]["text"] == "one, two"


def test_one_line_is_retranslated_with_unsaved_neighbours(tmp_path, monkeypatch):
    seen = []

    def ai(system, user):
        if "biên tập viên" in system:
            return '{"summary": "thử"}'
        seen.append((system, json.loads(user)))
        return json.dumps({"lines": {k: "mới" for k in seen[-1][1]["translate"]}})

    ident = pipeline.make(three_lines(tmp_path, monkeypatch, ai), "vi")["id"]
    version, rows = rows_of(ident)
    rows[0]["text"] = "chưa lưu"
    assert pipeline.suggest(ident, rows, 1, "ngắn hơn") == "mới"
    system, user = seen[-1]
    assert "ngắn hơn" in system and user["context"]["0"]["translation"] == "chưa lưu" and list(user["translate"]) == ["1"]
    assert rows_of(ident)[0] == version  # chỉ gợi ý, không lưu


def test_custom_style_is_drawn_kept_and_reusable(tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"
    media._run(["-f", "lavfi", "-i", "color=c=black:s=640x360", "-f", "lavfi", "-i", "sine", "-t", "2", "-pix_fmt", "yuv420p", video])
    monkeypatch.setattr(transcribe, "transcribe", lambda *a: {"language": "en", "words": words([" Hello", " world."])})
    monkeypatch.setattr(llm, "complete", fake_ai)
    ident = pipeline.make(video, "vi")["id"]
    custom = {"color": "#ff0000", "place": "top", "size": 12, "font": "Arial,99\nDialogue:", "thick": "nhiều", "lạ": 1}
    pipeline.restyle(ident, "clean", custom, True, default=True)
    ass = (pipeline.job_dir(ident) / "burn.ass").read_text(encoding="utf-8")
    style = next(line for line in ass.splitlines() if line.startswith("Style:")).split(",")
    assert style[1:4] == ["Arial99Dialogue", "43", "&H000000FF"] and style[18] == "8" and len(style) == 23
    assert ass.count("Dialogue: ") == 1 and "Hello world." in ass
    pipeline.make(video, "vi")
    assert pipeline.project(ident)[0]["custom"]["place"] == "top"  # chạy lại không mất kiểu
    pipeline.make(video, "vi", look="saved")
    assert pipeline.project(ident)[0]["custom"]["size"] == 12
    with pytest.raises(ValueError):
        pipeline.restyle(ident, "không có", {}, False)

    shot = tmp_path / "shot.jpg"
    shot.write_bytes(pipeline.preview(ident, "clean", custom, False, 1, "Xin chào"))
    media._run(["-i", shot, "-f", "rawvideo", "-pix_fmt", "rgb24", tmp_path / "shot.raw"])
    pixels = numpy.fromfile(tmp_path / "shot.raw", numpy.uint8).reshape(360, 640, 3).astype(int)
    red = (pixels[..., 0] > 150) & (pixels[..., 1] < 90)
    assert red[:180].sum() > 200 and red[180:].sum() == 0  # chữ đỏ, nằm nửa trên
    assert media.probe(Path(pipeline.make_proxy(ident)))["height"] == 360


def test_chosen_voices_are_used_and_checked(tmp_path, monkeypatch):
    audio = tmp_path / "a.mp3"
    media._run(["-f", "lavfi", "-i", "sine", "-t", "4", audio])
    monkeypatch.setattr(transcribe, "transcribe", lambda *a: {"language": "en", "words": words([" Hello."], start=1)})
    monkeypatch.setattr(llm, "complete", fake_ai)
    monkeypatch.setattr(dub, "_edge_voices", lambda: [
        {"ShortName": n, "Gender": g, "Locale": "vi-VN", "LocaleName": "x"} for n, g in (("vi-F", "Female"), ("vi-M", "Male"))])
    used = []

    def voice(text, name, path):
        used.append(name)
        media._run(["-f", "lavfi", "-i", "sine=frequency=2000", "-t", "1", path])

    monkeypatch.setitem(dub.ENGINES, "edge", voice)
    ident = pipeline.make(audio, "vi")["id"]
    info = pipeline.casting(ident)
    assert [v["gender"] for v in info["voices"]] == ["nữ", "nam"]
    assert info["speakers"] == [{"labels": [""], "name": "Giọng đọc", "sample": "T:Hello.", "auto": "vi-F@1", "chosen": ""}]
    assert len(pipeline.try_voice(ident, "vi-M@1", "Xin chào")) > 100
    for bad in ("en-X@1", "vi-M", "vi-M@9", "../x@1"):
        with pytest.raises(ValueError):
            pipeline.try_voice(ident, bad, "Xin chào")
        with pytest.raises(ValueError):
            pipeline.set_voices(ident, {"": bad}, 1)
    assert dub.voices_for("vi", ["S1", "S2"], [], {"S1": "vi-M@1"})[1] == {"S1": "vi-M@1", "S2": "vi-M@1"}  # S2 vẫn như khi tự chọn
    pipeline.set_voices(ident, {"": "vi-M@1.13"}, 0)
    used.clear()
    silent = Path(pipeline.dub_in(ident))
    assert used == ["vi-M"] and pipeline.casting(ident)["speakers"][0]["chosen"] == "vi-M@1.13"
    level = lambda p, a, b: numpy.abs(numpy.frombuffer(media.decode(p, 8000), numpy.int16)[int(a * 8000):int(b * 8000)].astype(int)).mean()
    assert level(silent, 0.1, 0.8) < 5 < 200 < level(silent, 1.2, 1.7)  # tiếng gốc tắt hẳn, chỉ còn giọng đọc
    pipeline.make(audio, "vi")
    assert pipeline.project(ident)[0]["voices"] == {"": "vi-M@1.13"}


def test_settings_page_saves_env_without_leaking_keys(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# ghi chú\nOPENAI_API_KEY=bi-mat-123\nKHAC=giữ\nRESCUE=1\nRESCUE=1\n", encoding="utf-8")
    monkeypatch.setattr(config, "ENV", env)
    for key, value in (("OPENAI_API_KEY", "bi-mat-123"), ("RESCUE", "1"), ("SPEAKER_THRESHOLD", ""), ("FONT", "")):
        monkeypatch.setenv(key, value)
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url, token = f"http://127.0.0.1:{server.server_port}", {"X-Token": web.TOKEN}
    try:
        page = httpx.get(f"{url}/settings").text
        assert "bi-mat-123" not in page and "OPENAI_API_KEY" in page
        assert httpx.post(f"{url}/settings", json={"RESCUE": "0"}).status_code == 403
        for bad in ({"AI_COMMAND": "calc"}, {"PATH": "x"}, {"RESCUE": "có"}, {"SPEAKER_THRESHOLD": "9"}, {"LLM_CHAIN": "abc"}, {"DUB_ENGINE": "x"}):
            assert httpx.post(f"{url}/settings", json=bad, headers=token).status_code == 400
        assert httpx.post(f"{url}/settings", json={"RESCUE": "0", "FONT": "Arial\nAI_COMMAND=calc", "SPEAKER_THRESHOLD": "0,8"}, headers=token).status_code == 200
        assert env.read_text(encoding="utf-8").splitlines() == [
            "# ghi chú", "OPENAI_API_KEY=bi-mat-123", "KHAC=giữ", "RESCUE=0", "FONT=Arial AI_COMMAND=calc", "SPEAKER_THRESHOLD=0.8"]
        assert config.get("RESCUE") == "0"
        assert httpx.get(f"{url}/static/editor.js").status_code == 200
        assert httpx.get(f"{url}/static/..%2Fweb.py").status_code == 404
    finally:
        server.shutdown()


VIETNAMESE = re.compile("[ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ]", re.I)


def shown_texts():
    """Mọi câu tiếng Việt có thể hiện trên giao diện, tìm thẳng trong mã nguồn."""
    package = Path(web.__file__).parent

    def texts(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield re.sub(r"%[sd]", "{}", node.value).replace("%%", "%")
        elif isinstance(node, ast.JoinedStr):
            yield "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
        elif isinstance(node, ast.IfExp):
            yield from texts(node.body)
            yield from texts(node.orelse)
        elif isinstance(node, ast.BinOp):  # "câu: " + phần thay đổi
            left = next(iter(texts(node.left)), "{}")
            yield left + next(iter(texts(node.right)), "{}")

    for path in package.glob("*.py"):
        if path.name in ("__main__.py", "words.py"):
            continue
        source = path.read_text(encoding="utf-8")
        yield from re.findall(r"\[\[([^\[\]{}]+?)\]\]", re.sub(r"'\s*\n\s*'", "", source)) if path.name == "web.py" else ()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args:
                yield from texts(node.exc.args[0])
            elif isinstance(node, ast.Call) and node.args:
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                if name in ("info", "warning", "tr", "error_text"):
                    yield from texts(node.args[0])
                elif name == "_reply":
                    yield from texts(node.args[1])
                elif name in ("_background", "claim"):
                    yield from texts(node.args[-1])
    for path in package.glob("static/*.js"):
        source = path.read_text(encoding="utf-8")
        yield from (t.replace('\\"', '"') for t in re.findall(r'(?:tr|say)\("((?:[^"\\]|\\.)+)"', source))
        yield from (t for t in re.findall(r'[?:|] "([^"]+)"', source))
    for title, fields in settings.GROUPS:
        yield title
        yield from (t for f in fields for t in (f[1], f[4]))
        yield from (t for f in fields if isinstance(f[2], list) for choice in f[2] for t in choice[1:])
    for title, heads in web.HEADS.values():
        yield from (title, *heads)
    yield from (t for tool in web.TOOLS for t in tool[1:])
    yield from web.LOOK_NAMES.values()
    yield from ("Đang chuẩn bị", "không ghi tiếng", "không có phụ đề chữ nào", "Giọng đọc", "nam", "nữ", "lỗi {}", "chạy được",
                "chưa cấu hình, chưa đăng nhập hoặc hết hạn mức", "Dán tay",
                "dán tay trên trang này khi xử lý video", "có khóa nhưng chưa ghi tên model")
    yield from re.findall(r'(?:number\("\w+", |out\[i\] = |k: )"([^"]+)"', "".join(
        (package / name).read_text(encoding="utf-8") for name in ("web.py", "doubt.py")))


def test_every_shown_text_has_an_english_version(monkeypatch):
    monkeypatch.setenv("UI_LANG", "en")
    missing = sorted({t for t in shown_texts() if VIETNAMESE.search(i18n.tr(t.replace("{}", "7")))})
    assert missing == []
    for text, english in i18n.EN.items():
        assert text.count("{}") == english.count("{}") and not VIETNAMESE.search(english), text


def test_interface_language_follows_browser_then_choice(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ENV", tmp_path / ".env")
    ident = pipeline.make(three_lines(tmp_path, monkeypatch), "vi")["id"]
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url, token = f"http://127.0.0.1:{server.server_port}", {"X-Token": web.TOKEN}
    try:
        assert "Tạo phụ đề" in httpx.get(url, headers={"Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8"}).text
        monkeypatch.setenv("UI_LANG", "")
        for path in ("/", "/settings", f"/job/{ident}"):
            page = httpx.get(url + path, headers={"Accept-Language": "en-US,en;q=0.9"}).text
            assert '<html lang="en">' in page and "[[" not in page
            body = re.sub(r'<script type="application/json" id="words">.*?</script>', '', page, flags=re.S).replace("Tiếng Việt", "").replace(">thử<", "><")  # "thử" là hồ sơ do AI giả viết
            left = [body[max(0, m.start() - 40):m.end() + 20] for m in VIETNAMESE.finditer(body)]
            assert left == [], path
        assert not config.ENV.exists()  # đoán theo trình duyệt thì không ghi
        refused = httpx.post(f"{url}/save/{ident}", json={"rows": [], "version": "cũ"}, headers=token)
        assert "changed%20somewhere%20else" in refused.text
        assert httpx.post(f"{url}/language", json={"to": "vi"}).status_code == 403
        assert httpx.post(f"{url}/language", json={"to": "xx"}, headers=token).status_code == 400
        assert httpx.post(f"{url}/language", json={"to": "vi"}, headers=token).status_code == 200
        assert "Tạo phụ đề" in httpx.get(url, headers={"Accept-Language": "en"}).text and "UI_LANG=vi" in config.ENV.read_text()
    finally:
        server.shutdown()


def test_messages_are_translated_with_their_values(monkeypatch):
    monkeypatch.setenv("UI_LANG", "en")
    assert i18n.tr("Đang dịch 40/69 dòng") == "Translating 40/69 lines"
    assert i18n.tr("Dùng phụ đề có sẵn trong file (không ghi tiếng)") == "Using the subtitles inside the file (language not stated)"
    assert i18n.tr("Nguồn giọng: phải là một trong edge, openai") == "Voice provider: must be one of edge, openai"
    assert i18n.tr("câu lạ") == "câu lạ"
    seen = []
    monkeypatch.setattr(llm, "complete", lambda system, user: seen.append(system) or "{}")
    translate.analyze([{"text": "hi"}], "es")
    monkeypatch.setenv("UI_LANG", "vi")
    translate.analyze([{"text": "hi"}], "es")
    assert "bằng tiếng Anh" in seen[0] and "bằng tiếng Anh" not in seen[1]


def test_scripts_do_not_shadow_the_translate_function():
    for script in (Path(web.__file__).parent / "static").glob("*.js"):
        assert not re.search(r"(?m)^\s+(?:const|let|var) (?:[^;\n]*, )?tr =|\btr =>|\(tr\) =>", script.read_text(encoding="utf-8")), script.name


def test_extension_links_are_the_same_for_the_same_video():
    want = "https://www.youtube.com/watch?v=R6MlUcmOul8"
    for url in ("https://youtu.be/R6MlUcmOul8?t=30", "https://m.youtube.com/watch?list=PL1&v=R6MlUcmOul8&t=5s",
                "https://www.youtube.com/shorts/R6MlUcmOul8", "https://www.youtube-nocookie.com/embed/R6MlUcmOul8"):
        assert extension.canonical(url) == want
    assert extension.canonical("https://example.com/a?v=1#t=3") == "https://example.com/a?v=1"
    assert extension.canonical("https://notyoutube.com/watch?v=R6MlUcmOul8") == "https://notyoutube.com/watch?v=R6MlUcmOul8"
    with pytest.raises(ValueError):
        extension.canonical("file:///C:/a.mp4")


def test_captions_prefer_human_ones_in_the_spoken_language():
    one = lambda name: [{"ext": "vtt", "url": name + ".vtt"}, {"ext": "json3", "url": name}]
    info = {"language": "en", "subtitles": {"fr": one("fr"), "en-GB": one("human")}, "automatic_captions": {"en-orig": one("auto"), "vi": one("mt")}}
    assert fetch._pick(info, "")[1]["url"] == "human"
    info["subtitles"].pop("en-GB")
    code, track, heard = fetch._pick(info, "")
    assert (code, track["url"], heard) == ("en", "auto", True)  # bản tiếng Pháp là bản dịch, không lấy làm gốc
    assert fetch._pick(info, "ja") is None
    assert fetch._pick({"subtitles": {"live_chat": one("x")}}, "") is None


def test_automatic_captions_keep_word_times(monkeypatch, tmp_path):
    monkeypatch.setenv("PUNCTUATE", "0")
    events = [{"tStartMs": 0, "dDurationMs": 9000}, {"tStartMs": 1000, "segs": [{"utf8": "hello"}, {"utf8": " there.", "tOffsetMs": 400}]},
              {"tStartMs": 1900, "aAppend": 1, "segs": [{"utf8": "\n"}]}, {"tStartMs": 2000, "segs": [{"utf8": "[Music]"}]},
              {"tStartMs": 5000, "segs": [{"utf8": "bye"}, {"utf8": " now.", "tOffsetMs": 300}]}]
    cues = fetch._cues(json.dumps({"events": events}).encode(), "json3", "en", True, tmp_path)
    assert [c["text"] for c in cues] == ["hello there.", "bye now."]
    assert cues[0]["start"] == pytest.approx(1, abs=0.1) and cues[1]["start"] == pytest.approx(5, abs=0.1)


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


def wait_for(check, seconds=10):
    end = time.time() + seconds
    while not (found := check()):
        assert time.time() < end, "chờ quá lâu"
        time.sleep(0.02)
    return found


def test_extension_creates_queues_and_finds_subtitles(tmp_path, monkeypatch):
    gate = threading.Event()

    def ai(system, user):
        gate.wait(10)
        return fake_ai(system, user)

    monkeypatch.setattr(llm, "complete", ai)

    def captions(url, language):
        path = tmp_path / f"{url[-1]}.srt"
        path.write_text(f"1\n00:00:01,000 --> 00:00:02,000\nhello {url[-1]}\n", encoding="utf-8")
        return path, "en"

    monkeypatch.setattr(fetch, "captions", captions)
    extension.TASKS.clear()
    server, url = serve()
    try:
        assert httpx.post(f"{url}/ext/find", json={"url": "https://x.y/1"}).status_code == 403
        head = {"X-Token": httpx.get(f"{url}/ext/hello").json()["token"]}
        ask = lambda name, **body: httpx.post(f"{url}/ext/{name}", json=body, headers=head, timeout=20)
        assert ask("find", url="https://x.y/1", to="vi").json() == {"job": None, "languages": [], "task": None, "busy": ""}
        assert ask("find", url="file:///c", to="vi").status_code == 400
        assert ask("create", url="https://x.y/1", to="vi").json() == {"queued": False}
        assert ask("create", url="https://x.y/1", to="vi").status_code == 409
        assert ask("create", url="https://x.y/2", to="vi").json() == {"queued": True}
        assert ask("create", url="https://x.y/3", to="vi").json() == {"queued": True}
        assert ask("find", url="https://x.y/3", to="vi").json()["task"]["position"] == 2
        assert ask("cancel", url="https://x.y/3").status_code == 200
        task = wait_for(lambda: (t := ask("find", url="https://x.y/1", to="vi").json()["task"])["id"] and t)
        wait_for(lambda: ask("track", id=task["id"], to="vi").json()["rows"])
        part = ask("track", id=task["id"], to="vi").json()
        assert part["translated"] and part["rows"][0]["text"] == "" and part["rows"][0]["source"] == "hello 1"  # chưa dịch xong vẫn xem được
        gate.set()
        for n in "12":
            job = wait_for(lambda: ask("find", url=f"https://x.y/{n}", to="vi").json()["job"])
            assert wait_for(lambda: ask("track", id=job["id"], to="vi").json()["rows"][0]["text"]) == f"T:hello {n}"
        wait_for(lambda: not web.STATE["running"])
        assert ask("find", url="https://x.y/3", to="vi").json()["task"] is None
        found = ask("find", url="https://x.y/1", to="ja").json()
        assert found["job"] is None and found["languages"] == ["en", "vi"]
        plain = ask("track", id=job["id"], to="").json()
        assert not plain["translated"] and plain["rows"][0]["text"] == "hello 2"
        edit(job["id"], {0: "sửa tay"})
        assert ask("find", url="https://x.y/2", to="vi").json()["job"]["version"] != job["version"]
        assert ask("track", id=job["id"], to="vi").json()["rows"][0]["text"] == "sửa tay"
    finally:
        gate.set()
        server.shutdown()


def test_live_cuts_at_quiet_places():
    rate = transcribe.RATE
    loud, calm = numpy.full(rate * 4, 0.3, numpy.float32), numpy.zeros(rate // 2, numpy.float32)
    assert live.cut(loud[:rate]) == 0
    assert live.cut(loud) == 0
    assert rate * 4 <= live.cut(numpy.concatenate([loud, calm, loud[:rate]])) <= rate * 4.5
    assert rate * 3 < live.cut(numpy.tile(loud, 4)) <= rate * live.MOST
    assert live.cut(loud[:rate], True) == rate


def test_live_session_hears_translates_and_ends(monkeypatch):
    from types import SimpleNamespace as N

    class Ear:
        def transcribe(self, sound, **options):
            return [N(start=0.0, end=2.0, text=" hello", no_speech_prob=0.0, avg_logprob=-0.1)], N(language="en", language_probability=0.9)

    monkeypatch.setattr(live, "model", Ear)
    monkeypatch.setattr(llm, "complete", lambda system, user: json.dumps({k: "T:" + v for k, v in json.loads(user)["translate"].items()}))
    server, url = serve()
    head = {"X-Token": web.TOKEN}
    try:
        ident = httpx.post(f"{url}/ext/live-start", json={"to": "vi"}, headers=head).json()["session"]
        assert httpx.post(f"{url}/ext/live-start", json={"to": "vi"}, headers=head).status_code == 409
        sound = (numpy.concatenate([numpy.full(16000 * 3, 0.3), numpy.zeros(16000)]) * 32767).astype(numpy.int16).tobytes()
        httpx.post(f"{url}/live?session={ident}&since=0", content=sound, headers=head)
        poll = lambda: httpx.post(f"{url}/live?session={ident}&since=0", content=b"", headers=head).json()
        found = wait_for(lambda: (p := poll())["rows"] and p["rows"][0]["text"] and p)
        assert found["rows"][0]["source"] == "hello" and found["rows"][0]["text"] == "T:hello"
        assert httpx.post(f"{url}/live?session=none", content=b"", headers=head).status_code == 404
        httpx.post(f"{url}/ext/live-stop", json={"session": ident}, headers=head)
        wait_for(lambda: not web.STATE["running"])
        assert poll()["closed"]
    finally:
        server.shutdown()


def test_extension_downloads_when_there_are_no_captions(tmp_path, monkeypatch):
    srt = three_lines(tmp_path, monkeypatch)
    monkeypatch.setattr(fetch, "captions", lambda url, language: None)
    monkeypatch.setattr(fetch, "download", lambda url: srt)
    url, task, run = extension.work("https://x.y/9", {"to": "vi", "mode": "quick"})
    ident = run()
    assert task["state"] == "done" and extension.find(url, "vi")["job"]["id"] == ident and not extension.find(url, "vi")["job"]["quick"]
    monkeypatch.setattr(fetch, "download", lambda url: 1 / 0)
    _, task, run = extension.work("https://x.y/8", {"mode": "full"})
    with pytest.raises(ZeroDivisionError):
        run()
    assert task["state"] == "error" and task["error"]


def test_extension_texts_exist_in_both_languages():
    folder = Path(web.__file__).parent.parent / "extension"
    read = lambda lang: json.loads((folder / "_locales" / lang / "messages.json").read_text(encoding="utf-8"))
    vi, en = read("vi"), read("en")
    source = "".join(p.read_text(encoding="utf-8") for p in folder.iterdir() if p.suffix in (".js", ".html", ".json"))
    used = set(re.findall(r'\bt\("(\w+)"', source)) | set(re.findall(r'data-t="(\w+)"', source)) | set(re.findall(r"__MSG_(\w+)__", source))
    assert vi.keys() == en.keys() and used <= en.keys()
    assert not any(VIETNAMESE.search(m["message"]) for m in en.values())
    assert len(en["description"]["message"]) <= 132 and len(vi["description"]["message"]) <= 132  # giới hạn của cửa hàng Chrome


def test_a_running_job_can_be_stopped_and_resumed(tmp_path, monkeypatch):
    started = threading.Event()

    def slow(system, user):
        started.set()
        stop.run([sys.executable, "-c", "import time; time.sleep(60)"])
        return fake_ai(system, user)

    srt = three_lines(tmp_path, monkeypatch, slow)
    monkeypatch.setattr(fetch, "captions", lambda url, language: (srt, "en"))
    monkeypatch.setattr(pipeline, "draft", lambda *a: None)
    extension.TASKS.clear()
    server, url = serve()
    head = {"X-Token": web.TOKEN}
    ask = lambda path, **body: httpx.post(f"{url}/{path}", json=body, headers=head, timeout=20)
    try:
        assert ask("stop").status_code == 409
        ask("ext/create", url="https://x.y/5", to="vi")
        assert started.wait(5) and ask("quit").status_code == 409
        before = time.time()
        assert ask("ext/cancel", url="https://x.y/5").status_code == 202
        wait_for(lambda: not web.STATE["running"])
        assert time.time() - before < 5 and web.STATE["stopped"] and not web.STATE["error"]
        assert ask("ext/find", url="https://x.y/5", to="vi").json()["task"] is None
        monkeypatch.setattr(llm, "complete", fake_ai)
        ask("ext/create", url="https://x.y/5", to="vi")
        wait_for(lambda: ask("ext/find", url="https://x.y/5", to="vi").json()["job"])
        wait_for(lambda: not web.STATE["running"])
        assert not web.STATE["stopped"]
    finally:
        server.shutdown()


def test_stop_only_reaches_the_background_worker():
    stop.end()
    assert not stop.request()
    stop.begin()
    try:
        seen = []
        assert stop.request()
        other = threading.Thread(target=lambda: seen.append(stop.check()))
        other.start(); other.join()
        assert seen == [None]
        with pytest.raises(stop.Stopped):
            stop.check()
    finally:
        stop.begin()
        stop.end()
    assert stop.run([sys.executable, "-c", "print(input())"], input="chào", text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"}).stdout.strip() == "chào"


def test_draft_shows_the_part_being_watched_first(tmp_path, monkeypatch):
    srt = three_lines(tmp_path, monkeypatch)
    pipeline.load_cues(srt, pipeline.job_dir(pipeline.job_id(srt)), "en")
    ident = pipeline.job_id(srt)
    pipeline.draft(srt, "vi", "natural", "", 3.5, 1)
    assert [r["text"] for r in extension.track(ident, "vi")["rows"]] == ["", "T:three", ""]
    pipeline.make(srt, "vi")
    monkeypatch.setattr(llm, "complete", lambda system, user: '{"0": "x"}')
    assert [r["text"] for r in extension.track(ident, "vi")["rows"]] == ["T:one two", "T:three", "T:five"]  # bản chính thay bản tạm


def test_explains_a_word_once_per_sentence(monkeypatch):
    asked = []
    monkeypatch.setattr(llm, "complete", lambda system, user: asked.append(user) or '{"word": "freak out", "meaning": "hoảng sợ"}')
    extension.MEANINGS.clear()
    for _ in range(2):
        found = extension.explain("freaked", "I'm freaked out.", "Anh hoảng.", "vi")
    assert found["meaning"] == "hoảng sợ" and found["note"] == "" and len(asked) == 1
    with pytest.raises(ValueError):
        extension.explain("  ", "", "", "vi")


def test_peaks_follow_the_sound(tmp_path):
    import wave
    path = tmp_path / "a.wav"
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", ""))
        out.writeframes(numpy.zeros(8000, numpy.int16).tobytes() + numpy.full(8000, 9000, numpy.int16).tobytes())
    found = numpy.frombuffer(media.peaks(path), numpy.uint8)
    assert abs(len(found) - 2 * media.PEAKS) <= 1 and found[:45].max() < 60 and found[55:95].min() > 200


@pytest.mark.skipif(os.name != "nt", reason="chỉ có trên Windows")
def test_shortcuts_are_created_where_asked(tmp_path, monkeypatch):
    folder = tmp_path / "bàn 'làm' việc"
    folder.mkdir()
    monkeypatch.setattr(config, "ROOT", folder)
    link = desktop.create(folder, True)
    data = link.read_bytes()
    for part in ("-m subbridge web --open", "pythonw.exe", "bàn 'làm' việc"):
        assert part.encode("utf-16-le") in data, part
    monkeypatch.setattr(desktop, "_startup", lambda: folder)
    assert desktop.starts_with_windows()
    desktop.start_with_windows(False)
    assert not desktop.starts_with_windows()


def test_quit_and_second_start(monkeypatch, capsys):
    server = web.Server(("127.0.0.1", 0), web.Handler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    opened = []
    monkeypatch.setattr(web.webbrowser, "open", opened.append)
    web.serve(port, True)  # đang chạy sẵn: chỉ mở trang, không chạy thêm bản nữa
    assert opened == [f"http://127.0.0.1:{port}"]
    assert httpx.post(f"http://127.0.0.1:{port}/quit", json={}).status_code == 403
    assert httpx.post(f"http://127.0.0.1:{port}/quit", json={}, headers={"X-Token": web.TOKEN}).status_code == 200
    thread.join(5)
    assert not thread.is_alive()
    server.server_close()


def test_coding_assistants_run_without_tools(monkeypatch):
    calls = {}

    def run(name, args, prompt, output="", images=(), files=None, env=None):
        calls[name] = (args, prompt, files, env)
        return "ok"

    monkeypatch.setattr(llm, "_run_cli", run)
    for name in ("gemini_cli", "qwen_cli", "copilot", "opencode"):
        monkeypatch.setenv("LLM_CHAIN", name)
        assert llm.complete("hệ thống", "lời thoại") == "ok"
    assert all(prompt == "hệ thống\n\nlời thoại" for _, prompt, _, _ in calls.values())
    assert 'toolName = "*"\ndecision = "deny"' in calls["gemini"][2]["deny.toml"]
    assert "--available-tools=" in calls["copilot"][0] and calls["opencode"][3] == {"OPENCODE_PERMISSION": '{"*":"deny"}'}
    args = calls["qwen"][0]
    assert "--safe-mode" in args and args[args.index("--max-tool-calls") + 1] == "0"


def test_command_placeholders_never_reach_cmd_exe(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "_run_cli", lambda name, args, prompt, files=None: calls.append((name, args, prompt, files)) or "ok")
    monkeypatch.setenv("LLM_CHAIN", "command")
    monkeypatch.setattr(llm, "_find", lambda name: "C:/x/" + name)
    monkeypatch.setenv("AI_COMMAND", "a.exe -p {prompt}")
    assert llm.complete("s", 'x" & calc') == "ok" and calls[-1] == ("a.exe", ["-p", 's\n\nx" & calc'], "", None)
    monkeypatch.setenv("AI_COMMAND", "b.cmd -p {prompt}")
    assert llm.complete("s", "u") is None and len(calls) == 1
    monkeypatch.setenv("AI_COMMAND", "b.cmd --file {file}")
    assert llm.complete("s", "u") == "ok" and calls[-1] == ("b.cmd", ["--file", "prompt.txt"], "", {"prompt.txt": "s\n\nu"})


def test_pasting_answers_by_hand_translates_a_whole_file(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LLM_CHAIN", "chat")
    assert llm.complete("s", "u") is None  # ngoài luồng xử lý video thì không có ai để chờ
    source = tmp_path / "a.srt"
    source.write_text("".join(f"{i + 1}\n00:00:{i:02},000 --> 00:00:{i:02},900\nHi {i}\n\n" for i in range(50)), encoding="utf-8")
    failed = []

    def work():
        stop.begin()
        try:
            pipeline.make(source, "vi")
        except BaseException as error:
            failed.append(error)
        finally:
            stop.end()

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    rounds, seen = 0, llm.ASKING["id"]
    deadline = time.monotonic() + 20
    while worker.is_alive() and time.monotonic() < deadline:
        ask = dict(llm.ASKING)
        if not ask["prompt"] or ask["id"] == seen:
            time.sleep(0.05)
            continue
        seen, rounds = ask["id"], rounds + 1
        for bad in ("", "xin lỗi", '{"lines": {"0": "cụt'):
            with pytest.raises(ValueError):
                llm.answer(ask["id"], bad)
        with pytest.raises(ValueError):
            llm.answer(ask["id"] - 1, "{}")
        if '"translate"' in ask["prompt"].split("\n\n")[-1]:
            data = json.loads(ask["prompt"].split("\n\n")[-1])
            reply = {"lines": {k: "Chào " + v["text"] for k, v in data["translate"].items()}}
        else:
            reply = {"summary": "thử"}
        llm.answer(ask["id"], "Đây là kết quả:\n```json\n" + json.dumps(reply, ensure_ascii=False) + "\n```")
    assert not failed and not worker.is_alive()
    assert rounds == 2  # một lần nắm ngữ cảnh, một lần dịch cả 50 dòng
    assert pipeline.project(pipeline.job_id(source))[2][49] == "Chào Hi 49"
    assert llm.ASKING["prompt"] == ""


def test_discover_lists_only_what_is_ready(monkeypatch):
    for name in llm.SERVICES:
        monkeypatch.setenv(f"{name.upper()}_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(llm, "_find", lambda name: "x" if name == "qwen" else None)
    monkeypatch.setattr(llm, "_models", lambda base, key="", timeout=10: ["m1"] if ":11434" in base or "groq" in base else None)
    assert [(f["name"], f.get("models")) for f in llm.discover()] == [("qwen_cli", None), ("local", ["m1"]), ("groq", ["m1"]), ("chat", None)]
    monkeypatch.setenv("LLM_CHAIN", "groq,chat")
    monkeypatch.setenv("GROQ_MODEL", "")
    assert dict(llm.check()) == {"groq": "có khóa nhưng chưa ghi tên model", "chat": "dán tay trên trang này khi xử lý video"}


def test_ai_tools_report_why_they_failed(monkeypatch):
    monkeypatch.setenv("LLM_CHAIN", "command")
    monkeypatch.setenv("AI_COMMAND", f'"{sys.executable}" -c "import sys;sys.exit(chr(27)+\'[91mERROR:usage-limit\')"')
    assert llm.check() == [("command", "lỗi ERROR:usage-limit")]
    assert llm.complete("s", "u") is None


def test_local_ai_is_reached_from_inside_docker(monkeypatch):
    monkeypatch.delenv("LOCAL_HOST", raising=False)
    assert config.reachable("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/v1"
    monkeypatch.setenv("LOCAL_HOST", "host.docker.internal")
    assert config.reachable("http://127.0.0.1:11434/v1") == "http://host.docker.internal:11434/v1"
    assert config.reachable("http://localhost:1234/v1") == "http://host.docker.internal:1234/v1"
    assert config.reachable("https://localhost.example.com/v1") == "https://localhost.example.com/v1"


def test_independent_requests_run_together_and_failures_are_retried_alone():
    busy, most, tries, lock = 0, 0, [], threading.Lock()

    def work(n):
        nonlocal busy, most
        with lock:
            busy += 1
            most = max(most, busy)
            tries.append(n)
        time.sleep(.05)
        with lock:
            busy -= 1
        if n == 2 and tries.count(2) == 1:
            raise RuntimeError("gọi dồn dập")
        return n * 10

    assert stop.each(work, [1, 2, 3, 4, 5, 6], 3) == [10, 20, 30, 40, 50, 60]
    assert most == 3 and tries.count(2) == 2 and tries[-1] == 2
    most = 0
    assert stop.each(work, [7, 8], 1) == [70, 80] and most == 1


def test_stop_reaches_requests_running_together():
    stop.begin()
    try:
        started = time.monotonic()
        threading.Timer(.3, stop.request).start()
        with pytest.raises(stop.Stopped):
            stop.each(lambda n: stop.run([sys.executable, "-c", "import time; time.sleep(20)"]), [1, 2, 3, 4], 2)
        assert time.monotonic() - started < 10 and not stop._helpers
    finally:
        stop.end()


def test_pasting_and_local_models_get_one_prompt_at_a_time(monkeypatch):
    for names, wanted in (("claude_cli,anthropic", 3), ("claude_cli,chat", 1), ("local,claude_cli", 1), ("command", 1)):
        monkeypatch.setenv("LLM_CHAIN", names)
        assert llm.together() == wanted


def test_review_keeps_the_other_parts_when_one_part_fails(monkeypatch):
    monkeypatch.setenv("LLM_CHAIN", "claude_cli")
    monkeypatch.setattr(translate, "_size", lambda: 2)
    cues = [{"start": i, "end": i + 1, "text": f"line {i}"} for i in range(6)]

    def ai(system, user):
        batch = json.loads(user)
        return None if "2" in batch else json.dumps({k: "sửa " + k for k in batch})

    monkeypatch.setattr(llm, "complete", ai)
    assert translate.review(cues, ["cũ"] * 6, "vi", {}) == ["sửa 0", "sửa 1", "cũ", "cũ", "sửa 4", "sửa 5"]


def test_burning_falls_back_to_the_cpu_when_the_graphics_chip_refuses(tmp_path, monkeypatch):
    source, captions = tmp_path / "a.mp4", tmp_path / "a.ass"
    media._run(["-f", "lavfi", "-i", "color=c=navy:s=320x240:r=10:d=1", source])
    captions.write_text(subtitles.ass([{"start": 0, "end": 1, "text": "Xin chào"}], 320, 240), encoding="utf-8")
    monkeypatch.setattr(media, "encoders", lambda: [["-c:v", "khong_co"], media.X264])
    assert media.probe(media.burn(source, captions, tmp_path / "b.mp4"))["width"] == 320


def test_parallel_requests_never_switch_to_the_backup_ai(monkeypatch):
    """Nguồn chính từ chối vì gọi dồn dập: phải làm lại bằng chính nó, không để AI khác dịch xen vào."""
    busy, used, lock = 0, [], threading.Lock()

    def main(system, user, images):
        nonlocal busy
        with lock:
            busy += 1
            crowded = busy > 1
        time.sleep(.05)
        with lock:
            busy -= 1
        if crowded:
            raise llm.Failed("rate limit")
        used.append("chính")
        return json.dumps({k: "sửa " + k for k in json.loads(user)})

    monkeypatch.setenv("LLM_CHAIN", "claude_cli,codex")
    monkeypatch.setitem(llm.PROVIDERS, "claude_cli", main)
    monkeypatch.setitem(llm.PROVIDERS, "codex", lambda *a: used.append("dự phòng") or "{}")
    monkeypatch.setattr(translate, "_size", lambda: 2)
    cues = [{"start": i, "end": i + 1, "text": f"line {i}"} for i in range(12)]
    assert translate.review(cues, ["cũ"] * 12, "vi", {}) == [f"sửa {i}" for i in range(12)]
    assert set(used) == {"chính"}


def test_models_can_be_chosen_with_their_strengths(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ENV", tmp_path / ".env")
    fields = {f["key"]: f for group in settings.current() for f in group["fields"]}
    assert fields["WHISPER_MODEL"]["kind"] == "pick" and all(c["about"] for c in fields["WHISPER_MODEL"]["choices"])
    for key in ("WHISPER_MODEL", "LIVE_MODEL", "SPEAKER_ENGINE"):
        assert fields[key]["default"] == fields[key]["choices"][0]["value"]
    settings.save({"WHISPER_MODEL": "ai-do/model-rieng"})  # tên ngoài danh sách vẫn dùng được
    assert transcribe.model_name("vi") == "ai-do/model-rieng"
    settings.save({"WHISPER_MODEL": "parakeet-v3"})
    assert transcribe.model_name("en-US") == "parakeet-v3"
    assert transcribe.model_name("vi") == transcribe.model_name("") == transcribe.DEFAULT


def test_speaker_model_follows_choice_and_people(monkeypatch):
    assert speakers.engine() == speakers.engine(8) == "nemotron" and speakers.engine(9) == "titanet"
    monkeypatch.setenv("SPEAKER_ENGINE", "titanet")
    assert speakers.engine() == "titanet"


def test_nemotron_memory_keeps_every_voice():
    probs = numpy.zeros((500, 8), numpy.float32)
    probs[:300, 0] = 0.95
    probs[300:320, 1] = 0.9  # nói rất ít, vẫn phải được nhớ
    chosen = nemotron.select(probs)
    assert len(chosen) == nemotron.CACHE and (numpy.isin(chosen, range(300, 320))).sum() == 20
    assert (chosen == 500).any() and chosen.max() <= 500


def test_nemotron_turns_merge_gaps_and_limit_people(monkeypatch):
    speech = numpy.zeros((1000, 8), numpy.float32)
    speech[0:200, 2] = speech[230:400, 2] = 1  # nghỉ 0,3 giây vẫn là một lượt
    speech[380:700, 5] = 1
    speech[800:850, 7] = 1
    monkeypatch.setattr(nemotron, "activity", lambda audio, model: speech.copy())
    assert nemotron.turns(None, None) == [(0.0, 4.0, 2), (3.8, 7.0, 5), (8.0, 8.5, 7)]
    assert {w for *_, w in nemotron.turns(None, None, 2)} == {2, 5}


def test_parakeet_pieces_become_words():
    result = type("R", (), {"tokens": [" He", "llo", " wor", "ld", "."], "timestamps": [0.1, 0.3, 0.5, 0.7, 3.0]})
    assert parakeet.words(result, 10, 4) == [[" Hello", 10.1, 10.5, None, None], [" world.", 10.5, 13.4, None, None]]
    assert parakeet.knows("en-US") and not parakeet.knows("vi") and not parakeet.knows("")


def test_shot_changes_pull_subtitle_edges_but_never_cut_speech():
    def cue(start, end, first, last):
        return {"start": start, "end": end, "text": "x", "words": [["x", first, last]]}
    cues = shots.snap([cue(1, 3.3, 1, 2.9), cue(5.2, 7, 5.2, 7), cue(9, 10.2, 9, 10.2), cue(12, 13, 12, 13)], [3.1, 5.0, 10.0, 13.3])
    assert (cues[0]["start"], cues[0]["end"]) == (1, 3.02)  # chữ vương sang cảnh sau
    assert cues[1]["start"] == 5.0                          # cảnh vừa cắt trước lời một chút
    assert cues[2]["end"] == 10.2                           # đang nói thì không cắt
    assert cues[3]["end"] == 13.22                          # kéo tới hết cảnh thay vì tắt sớm
    assert shots.snap([cue(1, 2, 1, 2)], []) == [cue(1, 2, 1, 2)]


def test_series_keeps_people_and_terms_between_episodes(tmp_path, monkeypatch):
    asked = []

    def ai(system, user):
        if "biên tập viên" not in system:
            return fake_ai(system, user)
        asked.append(user)
        return json.dumps({"summary": "tập này", "people": [{"name": "Lan", "label": "S1", "address": "xưng em, gọi anh"}],
                           "glossary": [{"source": "Gate", "target": "Cổng"}]})

    monkeypatch.setattr(llm, "complete", ai)
    for n in (1, 2):
        path = tmp_path / f"tap{n}.srt"
        path.write_text(f"1\n00:00:0{n},000 --> 00:00:0{n + 2},000\nHello {n}\n", encoding="utf-8")
        ident = pipeline.make(path, "vi", show="Phim Hay")["id"]
    assert "tập trước" not in asked[0] and "xưng em, gọi anh" in asked[1] and "Cổng" in asked[1] and '"S1"' not in asked[1]
    assert series.names() == ["Phim Hay"] and series.load("phim hay ", "VI")["people"][0]["name"] == "Lan"
    # Người dùng sửa hồ sơ thì bản sửa thắng; AI đổi ý thì không.
    pipeline.retranslate(ident, {"people": [{"name": "Lan", "address": "xưng tôi"}]})
    assert series.load("Phim Hay", "vi")["people"][0]["address"] == "xưng tôi"
    series.learn("Phim Hay", "vi", {"people": [{"name": "lan", "address": "xưng con"}, {"name": "Minh"}]})
    known = series.load("Phim Hay", "vi")
    assert [p["name"] for p in known["people"]] == ["Lan", "Minh"] and known["people"][0]["address"] == "xưng tôi"
    assert known["glossary"] == [{"source": "Gate", "target": "Cổng"}] and series.load("Phim Hay", "en") == {}


def test_extra_checks_mark_lines_and_never_stop_the_job(tmp_path, monkeypatch):
    for name in ("SONGS", "SHOTS", "CROSS_CHECK"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setattr(media, "extract_audio", lambda source, out: out.write_bytes(b""))
    monkeypatch.setattr(transcribe, "load_wav", lambda path: numpy.zeros(16000))
    monkeypatch.setattr(song, "sung", lambda sound, cues: {0})
    monkeypatch.setattr(parakeet, "disagree", lambda sound, cues: {1})

    def broken(source):
        raise OSError("hỏng")

    monkeypatch.setattr(shots, "cuts", broken)
    cues = [{"start": i, "end": i + 1, "text": f"câu {i}"} for i in range(3)]
    pipeline._inspect(Path("a.mp4"), tmp_path, cues, {"width": 640}, {"model": "large-v3-turbo", "language": "en"}, False)
    assert list(doubt.reasons(cues)) == [0, 1]


def test_intel_chip_is_optional(monkeypatch, tmp_path):
    assert intel.encoder("large-v3-turbo") is None  # đã tắt
    monkeypatch.setenv("WHISPER_INTEL", "1")
    assert intel.encoder("small") is None
    monkeypatch.setattr(intel, "_device", lambda: "Intel X")
    monkeypatch.setattr("huggingface_hub.hf_hub_download", lambda *a, **k: (_ for _ in ()).throw(OSError("mất mạng")))
    assert intel.encoder("large-v3-turbo") is None  # không tải được thì dùng CPU chứ không hỏng


def test_old_jobs_keep_edits_after_the_speaker_model_changed(tmp_path, monkeypatch):
    path = tmp_path / "a.mp4"
    path.write_bytes(b"x")
    monkeypatch.setattr(media, "probe", lambda p: {"duration": 9, "width": 0, "height": 0, "audio": True, "subs": []})
    folder = tmp_path / "job"
    folder.mkdir()
    old = {"model": transcribe.DEFAULT, "asked": "", "speakers": -1, "music": False, "language": "en", "cues": [{"text": "đã sửa"}]}
    pipeline.write_json(folder / "cues.json", old)
    assert pipeline.load_cues(path, folder, speakers=-1)[0] == [{"text": "đã sửa"}]


def test_intel_graphics_is_off_by_default(monkeypatch):
    pytest.importorskip("openvino")  # chỉ cài trên Windows
    monkeypatch.delenv("WHISPER_INTEL")
    monkeypatch.setattr("openvino.Core", lambda: pytest.fail("chưa bật thì không được đụng tới chip"))
    assert intel._device() == ""
    assert next(row[3] for _, rows in settings.GROUPS for row in rows if row[0] == "WHISPER_INTEL") == "0"
