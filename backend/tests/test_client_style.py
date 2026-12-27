"""Client styles: which words get a title, picture library, and the frame-by-frame renderer (with a made-up client)."""

import json
import subprocess

import numpy as np
import pytest

from services import clients, compositor, pictures, roughcut as rc, studio


def said(text, step=0.3):
    return [{"text": t, "start": round(i * step, 2), "end": round(i * step + 0.28, 2)} for i, t in enumerate(text.split())]


def titles(text):
    ws = said(text)
    return [(e["type"], e.get("text") or " / ".join(x for x in (e.get("top"), e.get("bottom")) if x) or [x["text"] for x in e.get("lines", [])],
             " ".join(w["text"] for w in ws[e["w0"]: e["w1"] + 1])) for e in studio.rule_elements(ws)]


def test_budget_video_gets_the_editors_titles():
    got = titles("ஹாய் பிரண்ட்ஸ், நம்ம ஸ்டோர்ல பாத்தீங்கன்னா நிறைய பேர் 25k டு 35k பட்ஜெட்ல கேட்டாங்க. ஒரு 10k இன்க்ரீஸ் பண்ணிட்டு எம் சீரிஸ்ல போங்க. "
                 "இது M1 ஏர் 8 GB ரேம் 256 GB ஸ்டோரேஜ். இருக்கறதுலயே பெட்டர் பேட்டரி பேக்கப் மறக்காம ஃபாலோ பண்ணுங்க. டாடா.")
    assert [(k, t) for k, t, _ in got] == [
        ("pair", "Hi / Friends"), ("pair", "Namma Store La / Pathingana"), ("pair", "25k - 35k / Budget"), ("price", "10K / Increase"),
        ("accent", "M Series"), ("model", "M1 Air"), ("specs", ["8GB RAM", "256GB SSD"]), ("pair", "Better / Battery Backup"),
        ("follow", []), ("bye", "Tata")]


@pytest.mark.parametrize("spoken, want", [
    ("ஹாய் பிரண்ட்ஸ் இப்போ நம்ம ஸ்டோருக்கு பார்த்தீங்கன்னா கௌஷிக்|Kaushik ப்ரோ வந்திருக்காரு. இவர்",
     ["Hi / Friends", "Ippo Namma / Store Ku", "Pathingana / Kaushik Bro", "Vandhu Irukaru"]),
    ("hi friends, namma store-ku nishanth bro vandhirukkaaru. nammaltta paathingannaa M1 Pro", ["Hi / Friends", "Namma Store Ku / Nishanth Bro", "Vandhu Irukaru", "M1 Pro"]),
    ("Hi friends, namma store-ukku paathingannaa saarathi bro vandhurukkaaru ivar paatheengaannaa", ["Hi / Friends", "Namma Store Ku / Pathingana", "Saarathi Bro / Vandhu Irukaru"]),
    ("hi friends namma sooru-ku paathtinganna saarathi pro vandhirukkaar", ["Hi / Friends", "Namma Store Ku / Pathingana", "Saarathi Bro / Vandhu Irukaru"]),
    ("hi friends namma store-ku priya madam vandhu irukkaanga avanga", ["Hi / Friends", "Namma Store Ku / Priya Madam", "Vandhu Irukanga"]),
    ("hi friends namma store-ku thava prakash bro vandhaaru", ["Hi / Friends", "Namma Store Ku / Thava Prakash Bro", "Vandharu"]),
    ("hi friends namma store-ku venkata subramaniyan bro vandhirukkaaru", ["Hi / Friends", "Namma Store Ku / Venkata", "Subramaniyan Bro / Vandhu Irukaru"]),
    ("hello friends namma store-la last few days neraya per kettaanga", ["Hello / Friends", "Namma Store La"]),
    ("hi friends namma laptop nalla irukku. namma paatheenganna romba", ["Hi / Friends"]),  # no shop was named
    ("hi friends indha laptop romba nalla irukku", ["Hi / Friends"]),
    ("battery backup nalla irukku", ["Battery / Backup"]),
])
def test_the_opener_shows_what_is_said_up_to_the_customer(spoken, want):
    ws = [{"text": t.split("|")[0], **({"say": t.split("|")[1]} if "|" in t else {}), "start": i * 0.4, "end": i * 0.4 + 0.35} for i, t in enumerate(spoken.split())]
    got = studio.rule_elements(ws)
    assert [e.get("text") or " / ".join(x for x in (e["top"], e["bottom"]) if x) for e in got] == want
    spans = [(e["w0"], e["w1"]) for e in got]
    assert all(a[1] < b[0] for a, b in zip(spans, spans[1:]))  # every title only while its own words are spoken


def test_premium_video_and_english_spelling():
    got = titles("naan recommend panradhu M2 Pro 32 GB RAM, 1 TB SSD. idhoda 10 core CPU, 32 core GPU. idhu best laptop-nu sollalaam")
    assert [(k, t) for k, t, _ in got] == [("model", "M2 Pro"), ("specs", ["32GB RAM", "1TB SSD"]), ("specs", ["10 Core CPU", "32 Core GPU"]), ("best", "Best / Laptop")]


def test_ordinary_talk_stays_clean():
    assert titles("உங்க பிரீஷியஸ் மணிய கரெக்டான கேட்ஜெட்ஸ்ல இன்வெஸ்ட் பண்ணுங்க. ரொம்ப நல்லா இருக்கும்") == []


def test_ai_titles_must_be_spoken():
    ws = said("லாஸ்ட் ஃபியூ டேஸாவே DJ ப்ரொடக்ஷன்க்காண்டி நிறைய பேர் கேட்டிருந்தாங்க")
    assert studio._is_spoken("DJ Production", ws, (3, 4)) and studio._is_spoken("Last Few Days", ws, (0, 2))
    assert not studio._is_spoken("Mega Deal", ws, (3, 4))


def test_words_after_the_goodbye_are_dropped():
    assert studio.after_goodbye(said("ஃபாலோ பண்ணுங்க. டாடா. கடைசி")) == [3]
    assert studio.after_goodbye(said("ஃபாலோ பண்ணுங்க")) == []


@pytest.fixture
def pack(tmp_path, monkeypatch):
    monkeypatch.setattr(clients, "ROOT", str(tmp_path))
    d = tmp_path / "demo"
    (d / "library").mkdir(parents=True)
    (d / "client.json").write_text(json.dumps({"name": "Demo", "settings": {}, "endcard_seconds": 0.5, "handles": {"follow": "FOLLOW", "followed": "FOLLOWED"},
                                               "options": {"grade": False, "dark_edges": False, "logo": False, "zoom": False, "endcard": True, "spec_style": "gold"}}))
    import cv2
    cv2.imwrite(str(d / "endcard.jpg"), np.full((1920, 1080, 3), (0, 200, 0), np.uint8))
    cv2.imwrite(str(d / "library" / "blue.jpg"), np.full((400, 900, 3), (255, 0, 0), np.uint8))
    return clients.load("demo")


def test_library_remembers_topics(pack):
    name = clients.add_media(pack, "My DJ!.PNG", b"x" * 10, ["DJ production"], "behind")
    assert name == "my-dj.png" and clients.find_media(pack, "dj production") == name
    assert clients.find_media(pack, "music production") is None  # one shared word is not the same topic
    assert clients.media_path(pack, "../client.json") is None
    with pytest.raises(ValueError):
        clients.add_media(pack, "run.exe", b"x", [])
    with pytest.raises(ValueError):
        clients.load("../demo")


def frame_at(path, t, w=540, h=960):
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(p.stdout, np.uint8).reshape(h, w, 3).astype(int)


def test_render_places_titles_only_where_planned(pack, tmp_path):
    src, out = str(tmp_path / "in.mp4"), str(tmp_path / "out.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x404040:s=1080x1920:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", src], check=True)
    ws = said("a b c d e f g h i j k l m", 0.3)
    p = {"client": "demo", "words": ws, "options": {}, "plan": [
        {"id": "1", "type": "pair", "top": "Hi", "bottom": "Friends", "w0": 0, "w1": 2, "enabled": True},
        {"id": "2", "type": "media", "layout": "card", "file": "blue.jpg", "query": "x", "w0": 5, "w1": 9, "enabled": True},
        {"id": "3", "type": "accent", "bottom": "Hidden", "w0": 10, "w1": 11, "enabled": False}]}
    tmap = rc.TimeMap([(0, 120)], 30)
    shown = compositor.render(p, src, out, tmap, "draft")
    assert [e["id"] for e in shown] == ["1", "2"]
    lime = lambda f: int(((f[..., 1] > 200) & (f[..., 0] > 130) & (f[..., 2] < 130)).sum())  # noqa: E731
    assert lime(frame_at(out, 0.7)) > 800 and lime(frame_at(out, 1.4)) == 0
    card = frame_at(out, 2.2)
    assert card[700, 270, 2] > 200 and card[700, 270, 0] < 60 and abs(card[200, 270] - 64).max() < 12
    assert lime(frame_at(out, 3.5)) == 0
    end = frame_at(out, 4.42)
    assert end[480, 270, 1] > 150 and end[480, 270, 0] < 120
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True).stdout)
    assert dur == pytest.approx(4.5, abs=0.1)


def test_impossible_specs_are_corrected_or_flagged():
    assert studio.check_spec("32", "GB", "RAM") == ("32GB RAM", True) and studio.check_spec("2", "GB", "RAM") == ("32GB RAM", False)
    assert studio.check_spec("56", "GB", "SSD") == ("256GB SSD", False) and studio.check_spec("5", "GB", "RAM") == ("5GB RAM", False)
    ws = said("2 GB RAM 1 TB SSD")
    assert studio.rule_elements(ws)[0].get("check") and not studio.rule_elements(said("16 GB RAM"))[0].get("check")


def test_pictures_need_a_reason_in_the_talk():
    topics = lambda s: [e["query"] for e in studio.meaning_clips([{**w, "start": w["start"] + 2, "end": w["end"] + 2} for w in said(s)])]  # noqa: E731
    assert topics("indha customer developer avarukku coding panna venum") == ["developer"]
    assert topics("saarathi vandhaaru paarthaaru udhane purchase pannitaaru") == ["instant purchase"]
    assert topics("customer romba santhosham aayittaaru") == ["joy"]
    assert topics("namma kitta nalla condition-la laptop irukku paarunga") == []
    ws = said("vandhaaru paarthaaru udhane purchase pannitaaru")
    assert not studio._role_is_spoken("video editing gpu multitasking", ws, (0, 4))  # the random clip that must never come back
    assert studio._role_is_spoken("video editing", said("avar video editing panraaru"), (0, 3))


def test_the_judge_can_refuse_everything(monkeypatch):
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (640, 360), "red").save(b, "JPEG")
    for reply, want in ((({"best": 1, "score": 9}, "gemini-lite"), 0), (({"best": 1, "score": 3}, "gemini-lite"), None), (({"best": 0}, "gemini-lite"), None), ((None, "busy"), -1)):
        monkeypatch.setattr(pictures, "ask_json", lambda *a, r=reply, **k: r)
        assert pictures.judge("a happy customer", [b.getvalue()]) == want


def test_stock_clips_only_come_from_the_stock_site():
    assert pictures._clip("https://evil.example/x.mp4") is None and pictures._clip("file:///c:/secret.mp4") is None


def test_generated_pictures_follow_the_api_and_ignore_black_ones(monkeypatch):
    import base64, io
    from PIL import Image
    monkeypatch.setattr(pictures, "get_key", lambda k: "a" * 32)
    sent = []

    class R:
        def __init__(self, colour):
            b = io.BytesIO()
            Image.new("RGB", (64, 36), colour).save(b, "JPEG")
            self.b = base64.b64encode(b.getvalue()).decode()

        def json(self):
            return {"result": {"image": self.b}, "success": True}
    answers = iter([R("black"), R("orange")])
    monkeypatch.setattr(pictures.httpx, "post", lambda url, **k: (sent.append((url, k)), next(answers))[1])
    assert pictures.generate("a developer typing at night") and "flux-2-klein-4b" in sent[0][0] and "flux-1-schnell" in sent[1][0]
    assert "developer typing" in sent[0][1]["files"]["prompt"][1]


def test_one_line_runs_across_pictures_that_follow_each_other(pack):
    ws = said("a b c d e f g h i j k l m n o p q r s t")
    plan = [{"id": k, "type": "media", "layout": "behind", "file": "blue.jpg", "query": k, "w0": a, "w1": b} for k, a, b in (("1", 0, 5), ("2", 6, 11), ("3", 16, 19))]
    got = studio.timed(plan, ws, rc.TimeMap([(0, 300)], 30))
    assert got[0]["line0"] == got[1]["line0"] == got[0]["start"] and got[0]["line1"] == got[1]["line1"] == got[1]["end"] and got[2]["line0"] == got[2]["start"]


def test_pictures_logo_and_titles_can_be_moved(pack, tmp_path):
    import cv2
    src = str(tmp_path / "in.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x404040:s=1080x1920:r=30:d=3", "-pix_fmt", "yuv420p", src], check=True)
    cv2.imwrite(str(tmp_path / "demo" / "logo.png"), np.dstack([np.full((100, 200), v, np.uint8) for v in (0, 0, 255, 255)]))
    ws = said("a b c d e f g h", 0.3)
    base = {"client": "demo", "words": ws, "options": {"logo": True, "logo_x": 0.2, "logo_y": 0.3, "logo_w": 0.2}}
    title = {"id": "t", "type": "accent", "bottom": "Hello", "w0": 0, "w1": 6, "enabled": True}
    card = {"id": "c", "type": "media", "layout": "card", "file": "blue.jpg", "query": "x", "w0": 0, "w1": 7, "enabled": True, "cx": 0.3, "cy": 0.5, "cw": 0.4}
    tmap = rc.TimeMap([(0, 90)], 30)
    jpg, boxes = compositor.still({**base, "plan": [title, card]}, src, tmap, 1.2)
    im = cv2.imdecode(np.frombuffer(jpg, np.uint8), 1).astype(int)
    assert im[288, 108, 2] > 200 and im[288, 108, 0] < 80  # the red logo, centred where it was dropped
    assert im[480, 162, 0] > 200 and im[480, 162, 2] < 80  # the blue card at its own place
    moved = compositor.still({**base, "plan": [{**title, "dx": 0.1, "dy": -0.2, "size": 0.5}, card]}, src, tmap, 1.2)[1]
    centre = lambda b: ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0])  # noqa: E731
    (x0, y0, w0), (x1, y1, w1) = centre(boxes["t"]), centre(moved["t"])
    assert x1 - x0 == pytest.approx(0.1, abs=0.02) and y1 - y0 == pytest.approx(-0.2, abs=0.03) and w1 == pytest.approx(w0 / 2, rel=0.1)
    assert set(boxes) == {"t", "c", "logo"}


def test_specs_written_together_are_understood():
    assert [x["text"] for x in studio.rule_elements(said("M1 Max, 32 GBRAM, 1 TB SSDங்க"))[1]["lines"]] == ["32GB RAM", "1TB SSD"]


def test_turning_a_title_keeps_its_place(pack):
    st = compositor.Studio(clients.load("demo"), {}, 540, 960, 30, 5.0)
    e = {"id": "t", "type": "accent", "bottom": "Hello", "start": 0.0, "end": 3.0, "dy": -0.2}
    shape = {}
    for rot in (0, 90, -90):
        frame = np.zeros((960, 540, 3), np.uint8)
        st.element(frame, {**e, "rot": rot}, 1.5)
        ys, xs = np.nonzero(frame.max(axis=2) > 90)
        shape[rot] = (xs.max() - xs.min(), ys.max() - ys.min(), frame)
    (w0, h0, _), (w1, h1, right), (_, _, left) = shape[0], shape[90], shape[-90]
    assert w1 == pytest.approx(h0, abs=5) and h1 == pytest.approx(w0, abs=5)
    # Clockwise: the first letter is on top. Turned the other way it is at the bottom.
    assert np.abs(right.astype(int) - np.rot90(left, 2).astype(int)).mean() < 60 and not np.array_equal(right, left)


PARTS = {"top": {"dx": -0.1, "dy": -0.06, "rot": -20, "size": 1.4}, "bottom": {"dx": 0.12, "font": "Poppins:900:i"}}


@pytest.mark.parametrize("extra", [{}, {"dx": 0.08, "dy": -0.35, "rot": 25, "size": 1.3}, {"parts": PARTS}, {"dx": 0.03, "dy": -0.3, "rot": 15, "size": 0.8, "parts": PARTS},
                                   {"bottom": "Best Friends", "split": ["bottom"], "parts": {"bottom.0": {"dy": -0.2, "size": 1.5}, "bottom.1": {"rot": 30, "font": "Anton:400:"}}}])
def test_live_layers_show_what_the_export_draws(pack, tmp_path, extra):
    """Puts a title together the way the editor does (sheet cells, each line moved and turned) and compares it with the exported drawing."""
    import cv2
    src = str(tmp_path / "in.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=720x1280:r=30:d=3", "-pix_fmt", "yuv420p", src], check=True)
    ws, W, H = said("a b c d e f g h", 0.3), 720, 1280
    plan = [{"id": "t", "type": "pair", "top": "Hi", "bottom": "Friends", "w0": 1, "w1": 6, "enabled": True, **extra}]
    p, tmap = {"client": "demo", "words": ws, "options": {}, "plan": plan}, rc.TimeMap([(0, 90)], 30)
    quick = compositor.layers(p, src, tmap, quick=True)
    full = compositor.layers(p, src, tmap)
    assert not quick["complete"] and full["complete"] and compositor.layers(p, src, tmap, quick=True)["complete"]
    st = compositor.Studio(clients.load("demo"), {}, W, H, 30, tmap.duration)
    e = studio.timed(plan, ws, tmap)[0]
    turn = lambda x, y, d: (x * np.cos(np.radians(d)) - y * np.sin(np.radians(d)), x * np.sin(np.radians(d)) + y * np.cos(np.radians(d)))  # noqa: E731
    for got, frames in ((full, (12, 16, 40, 58)), (quick, (40,))):
        layer = got["elements"][0]
        assert [q["key"] for q in layer["parts"]] == compositor.parts_of(e)
        ax, ay, size, rot = layer["anchor"][0] * W, layer["anchor"][1] * H, e.get("size", 1), e.get("rot", 0)
        for n in frames:
            truth, mine = np.zeros((H, W, 3), np.uint8), np.zeros((H, W, 3), np.float32)
            st.element(truth, e, n / 30 - e["start"])
            for part in layer["parts"]:
                at = part["frames"][n - layer["first"]]
                if at < 0:
                    continue
                sheet = cv2.imdecode(np.frombuffer(compositor.sheet(part["url"].split("/")[-1]), np.uint8), cv2.IMREAD_UNCHANGED).astype(np.float32)
                sx, sy, w, h, x, y = part["cells"][at]
                cell, q = sheet[sy:sy + h, sx:sx + w], (e.get("parts") or {}).get(part["key"], {})
                bx, by = (part["box"][0] + part["box"][2]) / 2 * W, (part["box"][1] + part["box"][3]) / 2 * H
                vx, vy = turn(size * ((bx - ax) / part["grow"] + q.get("dx", 0) * W), size * ((by - ay) / part["grow"] + q.get("dy", 0) * H), rot)
                cx, cy, k, d = ax + e.get("dx", 0) * W + vx, ay + e.get("dy", 0) * H + vy, size * q.get("size", 1) / part["size"], rot + q.get("rot", 0)
                (c, s), (px, py) = (np.cos(np.radians(d)) * k, np.sin(np.radians(d)) * k), (x - bx, y - by)
                M = np.float32([[c, -s, cx + c * px - s * py], [s, c, cy + s * px + c * py]])
                alpha = cv2.warpAffine(cell[..., 3] / 255, M, (W, H))[..., None]
                mine = mine * (1 - alpha) + cv2.warpAffine(cell[..., :3] * cell[..., 3:] / 255, M, (W, H))
            assert truth.max() > 60 and np.abs(mine - truth).mean() < 0.6, n


def test_a_line_moves_alone_and_the_others_stay(pack):
    e = {"id": "t", "type": "pair", "top": "Battery", "bottom": "Health", "start": 0.0, "end": 3.0}
    st = compositor.Studio(clients.load("demo"), {}, 540, 960, 30, 5.0)

    def boxes(**more):
        st.boxes = {}
        st.element(np.zeros((960, 540, 3), np.uint8), {**e, **more}, 1.5)
        return {k: [round(v, 3) for v in b] for k, b in st.boxes.items()}
    a, b = boxes(), boxes(parts={"bottom": {"dx": 0.1, "dy": -0.2, "size": 1.5}})
    assert a["t/top"] == b["t/top"] and b["t/bottom"][1] < a["t/bottom"][1] - 0.1
    assert b["t/bottom"][2] - b["t/bottom"][0] == pytest.approx(1.5 * (a["t/bottom"][2] - a["t/bottom"][0]), rel=0.04)
    split = boxes(top="Battery Life", split=["top"])  # splitting alone changes nothing on screen
    joined = boxes(top="Battery Life")
    assert split["t/top.0"][0] == pytest.approx(joined["t/top"][0], abs=0.003) and split["t/top.1"][2] == pytest.approx(joined["t/top"][2], abs=0.003)


def test_fonts_can_be_picked_and_saved_for_a_client(pack):
    demo = clients.load("demo")
    assert clients.font_file(demo, "Poppins:900:i").endswith("Poppins-BlackItalic.ttf") and clients.font_file(demo, "client:Wide").endswith("BaiJamjuree-Bold.ttf")
    assert clients.font_file(demo, "../../secret:900:") is None and clients.font_file(demo, "client:../x") is None and clients.font_file(demo, "") is None
    assert clients.save_font("demo", "model.text", "Anton:400:") == {"model.text": "Anton:400:"}
    e = {"id": "m", "type": "model", "text": "M1 Max", "start": 0.0, "end": 3.0}
    shown = lambda c: (lambda f: compositor.Studio(c, {}, 540, 960, 30, 5.0).element(f, e, 1.5) or f)(np.zeros((960, 540, 3), np.uint8))  # noqa: E731
    assert not np.array_equal(shown(demo), shown(clients.load("demo")))
    assert clients.save_font("demo", "model.text", "") == {}
    with pytest.raises(ValueError):
        clients.save_font("demo", "model.text", "Nope:1:")


def test_a_chosen_part_of_a_clip_sets_picture_and_line(pack, tmp_path):
    """Ten seconds whose brightness tells the time: seconds 6 to 9 are picked."""
    clip = clients.library(clients.load("demo"))  # makes sure the folder exists
    path = tmp_path / "demo" / "library" / "ramp.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=10", "-vf", "geq=lum='16+T*20':cb=128:cr=128", "-pix_fmt", "yuv420p", str(path)], check=True)
    assert clip is not None
    ws = said("a b c d e f g h i j k l m n o p q r s t u v w x y z")
    e = {"id": "c", "type": "media", "layout": "behind", "file": "ramp.mp4", "query": "x", "w0": 2, "w1": 4, "enabled": True}
    plain, picked = (studio.timed([{**e, **more}], ws, rc.TimeMap([(0, 234)], 30))[0] for more in ({}, {"c0": 6.0, "c1": 9.0}))
    assert picked["end"] - picked["start"] == pytest.approx(3.0) and picked["line1"] == picked["end"] and picked["spoken"] == pytest.approx(plain["end"] - plain["start"], abs=0.02)
    st = compositor.Studio(clients.load("demo"), {}, 320, 568, 30, 7.8)
    light = [float(st.framed(picked, 320, 180, t, 3.0).mean()) for t in (0.0, 1.5, 2.9, 1.5)]
    st.close()
    per = (light[2] - light[0]) / 2.9
    assert per > 15 and light[1] == pytest.approx(light[0] + 1.5 * per, abs=3) and light[3] == pytest.approx(light[1], abs=1)
    assert light[0] == pytest.approx(6.0 * per, abs=9)


def test_the_speakers_edge_is_clean():
    """A dark head in front of a bright wall, put before black: no pale outline may be left."""
    import cv2
    frame, small = np.full((960, 540, 3), 235, np.uint8), np.zeros((480, 270), np.uint8)
    cv2.circle(frame, (270, 480), 150, (40, 40, 40), -1, cv2.LINE_AA)
    cv2.circle(small, (135, 240), 75, 255, -1, cv2.LINE_AA)
    small = cv2.GaussianBlur(small, (0, 0), 2)
    alpha, colour = compositor.cut_out(small, frame)
    assert alpha[480, 270] > 0.98 and alpha[100, 100] < 0.02 and (colour * alpha[..., None]).max() < 95
    assert (frame.astype(float) * cv2.resize(small, (540, 960))[..., None] / 255.0).max() > 115  # what the plain matte would leave behind


def test_clean_video_and_people_for_live_editing(pack, tmp_path):
    import cv2
    import pickle
    src, out = str(tmp_path / "cut.mp4"), str(tmp_path / "plate.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=540x960:r=30:d=2", "-f", "lavfi", "-i", "sine=d=2", "-pix_fmt", "yuv420p", src], check=True)
    compositor.plate({"client": "demo"}, src, out, rc.TimeMap([(0, 60)], 30), {})
    info = compositor.get_video_info(out)
    assert (info["width"], info["height"]) == (720, 1280)
    length = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out]))
    assert length == pytest.approx(2 + 0.5, abs=0.1)  # the contact card plays over still seconds at the end
    with open(tmp_path / "cut.people", "wb") as f:
        pickle.dump({5: cv2.imencode(".png", np.full((96, 54), 200, np.uint8))[1].tobytes()}, f)
    assert list(compositor.people(src, [[4, 8]])) == [5] and compositor.people(str(tmp_path / "none.mp4"), [[0, 9]]) == {}


def test_pixabay_clips_shorten_the_search_and_are_remembered(monkeypatch, tmp_path):
    monkeypatch.setattr(pictures, "_PIXABAY_CACHE", str(tmp_path / "pixabay.json"))
    monkeypatch.setattr(pictures, "get_key", lambda k: "secret-key" if k == "PIXABAY_API_KEY" else "")
    asked = []

    def clip(i, w=1920, h=1080, seconds=12):
        f = {"url": f"https://cdn.pixabay.com/video/{i}_medium.mp4", "width": w, "height": h, "thumbnail": f"https://cdn.pixabay.com/video/{i}.jpg"}
        return {"duration": seconds, "user": "someone", "pageURL": f"https://pixabay.com/videos/id-{i}/", "videos": {"medium": f}}

    class R:
        def __init__(self, hits):
            self.hits = hits

        def raise_for_status(self):
            pass

        def json(self):
            return {"hits": self.hits}

    def get(url, params, **k):
        asked.append((url, params["q"]))
        return R([] if len(params["q"].split()) > 3 else [clip(i) for i in range(5)] + [clip(8, 1080, 1920), clip(9, seconds=1)])
    monkeypatch.setattr(pictures.httpx, "get", get)
    got = pictures.pixabay("happy customer buying laptop in shop")
    assert [q for _, q in asked] == ["happy customer buying laptop in shop", "happy customer buying"] and asked[0][0].endswith("/api/videos/")
    assert len(got) == 5 and got[0]["credit"].startswith("Pixabay / someone")  # no upright and no one-second clips
    assert pictures.pixabay("happy customer buying laptop in shop") == got and len(asked) == 2  # from memory for 24 hours
    assert "secret-key" not in (tmp_path / "pixabay.json").read_text(encoding="utf-8")
    assert pictures.sources()["video"]
    assert pictures._photo({"link": "https://example.com/a.jpg"}) is None


def test_a_preview_asked_for_twice_is_written_once_and_plays(pack, tmp_path, monkeypatch):
    """After a re-cut the player and the cut-out both ask for the new preview at the same moment; that used to scramble the file."""
    from concurrent.futures import ThreadPoolExecutor
    from services import pipeline
    monkeypatch.setattr(pipeline, "UPLOADS", str(tmp_path))
    monkeypatch.setattr(pipeline, "PROJECTS", str(tmp_path))
    job, made, real = "aaaaaaaaaaaa", [], compositor.plate
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=540x960:r=30:d=3", "-f", "lavfi", "-i", "sine=d=3", "-pix_fmt", "yuv420p", str(tmp_path / f"cut_{job}_2.mp4")], check=True)
    pipeline.save({"job_id": job, "client": "demo", "cut": f"cut_{job}_2.mp4", "segments": [[0, 90]], "fps": [30, 1], "words": said("a b c d"), "options": {}, "plan": [], "revision": 2})
    for old in (f"plate_{job}_1.mp4", f"preview_{job}_0.mp4"):
        (tmp_path / old).write_bytes(b"old")
    monkeypatch.setattr(compositor, "plate", lambda *a, **k: (made.append(1), real(*a, **k)))
    ask = lambda fresh=False: pipeline.client_prepare(lambda s, f: None, job, [], {}, fresh)  # noqa: E731
    with ThreadPoolExecutor(4) as pool:
        urls = {r.result()["url"].split("?")[0] for r in [pool.submit(ask) for _ in range(4)]}
    assert urls == {f"/uploads/preview_{job}_2_plain.mp4"} and len(made) == 1
    assert sorted(f.name for f in tmp_path.glob("p*_*.mp4")) == [f"preview_{job}_2_plain.mp4"]  # older ones and half-written files are gone
    check = lambda: subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / f"preview_{job}_2_plain.mp4"), "-f", "null", "-"], capture_output=True).stderr  # noqa: E731
    assert check() == b""
    (tmp_path / f"preview_{job}_2_plain.mp4").write_bytes(b"broken")
    ask(fresh=True)
    assert len(made) == 2 and check() == b""
