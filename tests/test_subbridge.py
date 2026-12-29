import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from subbridge import llm, media, pipeline, segment, subtitles, transcribe, translate, web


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
