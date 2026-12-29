import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from subbridge import llm, media, pipeline, segment, separate, speakers, subtitles, transcribe, translate, web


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

    def heard(audio, language, duration):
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
