import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import numpy
import pytest

from subbridge import doubt, dub, evaluate, llm, media, pipeline, segment, separate, speakers, subtitles, transcribe, translate, web


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("LLM_CHAIN", raising=False)


def words(text, start=0.0, step=0.3):
    return [[w, start + i * step, start + i * step + 0.25] for i, w in enumerate(text)]


def fake_ai(system, user):
    """AI giả: hồ sơ video khi phân tích, bản dịch 'T:...' khi dịch."""
    if "biên tập viên" in system:
        return '{"summary": "thử", "glossary": []}'
    batch = json.loads(user[user.index("{"):])
    return json.dumps({k: "T:" + v["text"] for k, v in batch.get("translate", {}).items()})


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
    pipeline.edit(result["id"], {0: "Chào\nbạn", 9: "bỏ qua"})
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
        assert "T:Hello &amp; bye" in page and "<b>Hello" not in page
        assert httpx.post(f"{url}/save/{ident}", content=b'{"0": "Xin chao"}', headers=token).status_code == 200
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
    pipeline.edit(ident, {0: "Sửa tay"})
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
    monkeypatch.setattr(pipeline, "dub_in", lambda ident, voice: asked.append((ident, voice)))
    ident = pipeline.make(audio, "vi")["id"]
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url, token = f"http://127.0.0.1:{server.server_port}", {"X-Token": web.TOKEN}
    try:
        page = httpx.get(f"{url}/job/{ident}").text
        assert "máy nghe không chắc" in page and 'id="only"' in page
        assert httpx.post(f"{url}/dub/{ident}").status_code == 403
        assert httpx.post(f"{url}/dub/{ident}?voice=x", headers=token).status_code == 400
        assert httpx.post(f"{url}/dub/{ident}?voice=replace", headers=token).status_code == 202
        for _ in range(100):
            if not httpx.get(f"{url}/status").json()["running"]:
                break
            time.sleep(0.05)
        assert asked == [(ident, "replace")]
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
    monkeypatch.setattr("faster_whisper.WhisperModel", lambda *a, **k: None)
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
    monkeypatch.setattr(dub, "_voices_for", lambda target, who, people: ("edge", {None: "v@1"}))
    say = lambda *texts: [{"text": t, "who": None} for t in texts]
    with pytest.raises(RuntimeError):
        dub.speech(say("một", "hai", "ba"), "vi", [], tmp_path)  # lượt hai chỉ còn một câu mà vẫn lỗi thì báo
    assert all(p.exists() for p in dub.speech(say("một", "hai", "ba"), "vi", [], tmp_path)) and asked.count("một") == 1
    with pytest.raises(RuntimeError, match="ConnectionError"):
        dub.speech(say("hỏng"), "vi", [], tmp_path)
