"""REELIX — upload → verbatim transcript → rough cut → captions, and re-cuts after the editor's changes."""

import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid

from services import asr, captions as cap, cutter, inserts, lanes, reel, roughcut, stop, usage
from services.audio import extract_audio, get_ffmpeg_bin, get_video_info
from services.llm import ask_json
from services.tanglish import alike, dictionary, has_tamil, in_step

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
UPLOADS, PROJECTS, TEMP = (os.path.join(BASE, d) for d in ("uploads", "projects", "temp"))
BATCH = 450  # words per AI request


def _path(job_id):
    if not re.fullmatch(r"[0-9a-f]{8,32}", job_id or ""):
        raise ValueError("Unknown project.")
    return os.path.join(PROJECTS, f"{job_id}.json")


def load(job_id):
    try:
        with open(_path(job_id), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ValueError("This project is no longer on the server. Upload the video again.") from None


_saving = threading.RLock()  # held while a project is read, changed and written, so no change is lost between two writers


def save(p):
    os.makedirs(PROJECTS, exist_ok=True)
    path = _path(p["job_id"])
    with _saving:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False)
        os.replace(path + ".tmp", path)


# ───────────────────────────── saved projects ─────────────────────────────
EDITS = ("plan", "options", "style", "name", "clips", "splits", "sound", "lines", "rows")  # what the editor changes without a new cut


def _here(name):
    return bool(name) and os.path.isfile(os.path.join(UPLOADS, os.path.basename(name)))


def _keep_edits(p, own=()):
    """Takes over what the editor saved while a long job was running, except the fields in `own`, then writes the project."""
    with _saving:
        try:
            now = load(p["job_id"])
            p.update({k: now[k] for k in (*EDITS, "saved") if k in now and k not in own})
        except ValueError:
            pass
        save(p)


def save_edits(job_id, edits, video=""):
    """Remembers the editor's work. Captions belong to one cut, so they are only taken when they were made for the current one."""
    with _saving:
        p = load(job_id)
        for k in EDITS:
            if edits.get(k) is not None:
                p[k] = {**(p.get("options") or {}), **edits[k]} if k == "options" else edits[k]
        if edits.get("captions") is not None and os.path.basename(video.split("?")[0]) == p.get("cut"):
            p["captions"] = edits["captions"]
            for k in ("pictures", "audio"):  # like the captions they stand on the times of one cut
                if edits.get(k) is not None:
                    p[k] = edits[k]
        p["saved"] = time.time()
        save(p)
    return {"saved": p["saved"]}


def projects():
    """Every project whose video is still in the uploads folder, newest first."""
    names = os.listdir(UPLOADS) if os.path.isdir(UPLOADS) else []
    out = []
    for path in glob.glob(os.path.join(PROJECTS, "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                p = json.load(f)
            cut, source = _here(p.get("cut")), _here(p.get("source"))
            if not (cut or source):
                continue
            fps = p["fps"][0] / p["fps"][1]
            out.append({"id": p["job_id"], "name": p.get("name") or os.path.splitext(p["filename"])[0], "filename": p["filename"], "client": p.get("client"),
                        "duration": round(sum(b - a for a, b in p["segments"]) / fps, 1), "saved": max(p.get("saved") or 0, os.path.getmtime(path)),
                        "revision": p.get("revision", 0), "cut": cut, "source": source,
                        "size": sum(os.path.getsize(os.path.join(UPLOADS, n)) for n in names if p["job_id"] in n)})
        except (OSError, ValueError, KeyError, TypeError, IndexError, ZeroDivisionError):
            continue  # a half-written or foreign file is not a project
    return sorted(out, key=lambda x: -x["saved"])


def thumbnail(job_id):
    """Small picture of a project (path), or None when its video is gone."""
    p = load(job_id)
    out = os.path.join(TEMP, f"thumb_{job_id}_{p.get('revision', 0)}.jpg")
    if os.path.isfile(out):
        return out
    video = next((os.path.join(UPLOADS, n) for n in (p.get("cut"), p.get("source")) if _here(n)), None)
    if not video:
        return None
    from services.audio import get_ffmpeg_bin
    os.makedirs(TEMP, exist_ok=True)
    look = "" if video.endswith(str(p.get("cut"))) else cutter.tone_map(p.get("transfer", ""))
    subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-ss", "1", "-i", video, "-frames:v", "1", "-vf", f"scale=-2:320{look}", "-q:v", "4", out], capture_output=True, timeout=60)
    return out if os.path.isfile(out) else None


def put_in_step(p):
    """
    Projects made before December 28, 2026 can hold spellings that slipped by a word: the captions then showed the neighbour's
    word, and the shop and the customer's name were not recognised. True when something was put right. Edits are kept.
    """
    words = p["words"]
    now = {i: w["say"] for i, w in enumerate(words) if w.get("say")}
    right, _ = in_step({i: w["text"] for i, w in enumerate(words) if not w.get("sound")}, now)
    if sum(1 for i, v in right.items() if now.get(i) != v) < 3:
        return False
    before = [cap._tidy(cap.display_word(w, p["target"])) for w in words]
    house = dictionary()
    for i, w in enumerate(words):
        w.pop("say", None)
        if i in right and has_tamil(w["text"]):
            w["say"] = house.get(w["text"].strip(".,?!"), right[i])
    after = [cap._tidy(cap.display_word(w, p["target"])) for w in words]
    for c in p.get("captions") or []:
        toks, own = (c.get("translated_text") or "").split(), c.get("words") or []
        if len(toks) != len(own):
            continue
        for k, w in enumerate(own):
            i = w.get("wid")
            if isinstance(i, int) and i < len(words) and toks[k].lower() == before[i].lower() and " " not in after[i]:
                toks[k] = w["word"] = after[i]
        c["translated_text"] = " ".join(toks)
        c["keywords"] = [k for k in c.get("keywords") or [] if any(k.lower() == re.sub(r"[^\w\u0B80-\u0BFF]", "", t).lower() for t in toks)]
    if p.get("client") and p.get("plan") is not None:
        from services import studio
        p["plan"] = studio.missing_titles(p, roughcut.TimeMap(p["segments"], float(_fps(p))))
    return True


def reopen(report, job_id):
    """A saved project as the editor left it. When only the original recording is left, the cut is made again from it."""
    with _saving:
        p = load(job_id)
        if put_in_step(p):
            save(p)
    if not _here(p.get("cut")):
        if not _here(p.get("source")) and not p.get("pieces"):
            raise ValueError("The video files of this project were deleted from the uploads folder.")
        _render(p, lambda s, f: report("Making the cut again", f), 0.0, 1.0)
        _keep_edits(p)
    return {**view(p), "style": p.get("style"), "name": p.get("name") or os.path.splitext(p["filename"])[0]}


# ───────────────────────────── AI pass ─────────────────────────────

def _script(words, first):
    lines = []
    for c, (a, b) in enumerate(roughcut.speech_chunks(words)):
        pause = f"   (after {words[a]['start'] - words[a - 1]['end']:.1f}s without speech)" if a and words[a]["start"] - words[a - 1]["end"] >= 0.6 else ""
        lines.append(f"[C{c} {words[a]['start']:.2f}-{words[b]['end']:.2f}]{pause}")
        lines += [f"{first + i}\t{words[i]['start']:.2f}\t{'<sound>' if words[i].get('sound') else words[i]['text']}"
                  + (f"\t(lasts {words[i]['end'] - words[i]['start']:.1f}s)" if roughcut.lingers(words[i]) else "") for i in range(a, b + 1)]
    return "\n".join(lines)


def _review_prompt(words, first, target, audio):
    """The blooper hunt: one job only, so even the free models do it well."""
    script = "the script of the language spoken" if target.strip().lower() == "tamil" else "Tanglish (English letters)"
    listen = (
        "Listen to the attached audio from start to end while following the transcript.\n\n"
        'STEP 1, "fix": the recogniser tidies speech and HIDES mistakes: half words, words said twice and slips are missing from the '
        "transcript. For each [C] stretch where you hear something different, give ALL words really spoken in that time span, in order, in "
        + script + ', keyed by its number. Write a half word with a hyphen at the end. Example: you hear "indha video unga- ungalukku" but C5 '
        'only says "indha video": {"5": ["indha", "video", "unga-"]}. Leave out stretches that are already right. Listen twice where a word is marked "(lasts …s)": '
        "a half word or a second attempt often hides there, usually just before a pause.\n"
        'STEP 2, "sounds": every line marked <sound> has a voice but no word. Answer for EVERY one, keyed by index: {"kind": "filler", '
        '"text": "umm"}, or {"kind": "stammer", "text": "ro-"} for a broken word, or {"kind": "speech", "text": "exact words"} if real '
        'words are missing there.\nSTEP 3, "respell": single words the recogniser misheard, corrected from the sound and the topic, keyed by index, '
        "in " + script + ' (transcript "நீ joint" in a health video: {"37": "knee"}). Only real recognition errors.\nSTEP 4, ') if audio else ""
    return (
        "You are the editor of a talking-head Instagram Reel. The speaker recorded the script in ONE raw take, with mistakes, and expects you to "
        "deliver a clean video in which nobody can tell anything went wrong. "
        "The transcript has one word per line: index, start time, word. [C…] headers mark stretches of speech between pauses.\n\n"
        + listen +
        '"cuts": every range of indices to REMOVE:\n'
        '- blooper: a sentence that is given up (often followed by "sorry", a pause, or the speaker checking the phone) and then said again. '
        'Remove the WHOLE failed attempt from its first word, including "sorry", even when it is long and almost complete. If a line is said '
        "three times, remove the first two.\n"
        '- blooper: anything not meant for the audience: "sorry", "retake", "once more", "aduthadhu" / "next" as a cue, talk with the crew, '
        'reading to oneself, a lone "so…" before a pause.\n'
        "- stammer: a half word, a repeated word, or a wrong word corrected at once (unga- neenga). Remove the wrong part, keep the right one.\n"
        "- filler: umm, uh, or vandhu / adhavadhu / like when they carry no meaning.\n"
        "Never remove meaningful content, deliberate emphasis or Tamil word-doubling (chinna chinna). Two different sentences with a similar "
        "structure are NOT a retake. FINAL CHECK: read only the words that remain, from start to end. They must form complete, natural sentences "
        "with no idea said twice and no unfinished sentence; correct your cuts until that is true. If unsure about a cut, use confidence below 0.7.\n\n"
        'Return only JSON: {"fix": {}, "sounds": {}, "respell": {}, "cuts": [{"from": 12, "to": 19, "type": "blooper", "confidence": 0.95, "reason": "short, '
        'in English"}]}\n\nTranscript:\n' + _script(words, first))


def _spelling_prompt(words, first, target):
    # Numbered without gaps, since a jump in the numbers invites the AI to close it. ai_pass() counts back.
    lines = "\n".join(f"{n}\t{w['text']}" for n, w in enumerate(w for w in words if not w.get("sound")))
    say = ""
    if target.strip().lower() == "tanglish":
        d = dictionary()
        known = {k: v for k, v in d.items() if k in {w["text"].strip(".,?!") for w in words}}
        say = ('"say": the Tanglish spelling of EVERY word written in Tamil script, keyed by index. Tanglish is spoken Tamil typed in English '
               "letters the way Tamil creators caption Reels: enna, romba, panreenga, sollunga, irukku, paathu, vandhu, seri. Spell what is "
               "SPOKEN, never translate. English words written in Tamil letters get their normal English spelling, judged from the whole sentence "
               "(வீடியோ → video, நீ ஜாயின்ட் → knee joint), with Tamil endings joined by a hyphen (video-la, client-ku). One entry per index; "
               "do not repeat a neighbour's word or ending."
               + (f" House spellings: {json.dumps(known, ensure_ascii=False)}" if known else "") + "\n\n")
    return (say + '"keywords": indices of the punch words worth highlighting on screen, about one in every six words.\n\nReturn only JSON: {'
            + ('"say": {"0": "vanakkam"}, ' if say else "") + '"keywords": [4, 9]}\n\nThe spoken words, one per line with their index:\n' + lines)


def _second_listen(words, wav_path, spoken, db=None):
    """([(word index, half word)], note) found by hearing every stretch on its own, first with the better engines, then with Groq."""
    if not (asr.gemini_keys() or asr.get_key("SARVAM_API_KEY") or asr.get_key("GROQ_API_KEY")):
        return [], None
    samples, rate = asr.read_wav(wav_path)
    if asr.get_key("SARVAM_API_KEY") or asr.gemini_keys():
        try:
            spans = roughcut.speech_chunks(words, gap=0.12)
            heard = asr.listen_in_pieces(samples, rate, [(words[a]["start"], words[b]["end"]) for a, b in spans], spoken)
            return roughcut.hidden_half_words(words, spans, heard), None
        except Exception as e:  # an extra check must never cost the user the edit
            print(f"[second listen] {str(e)[:160]}")
    if asr.get_key("GROQ_API_KEY"):
        try:
            spans = roughcut.sound_spans(db if db is not None else roughcut.loudness(samples, rate))
            return roughcut.half_words_by_sound(words, spans, asr.listen_in_pieces(samples, rate, spans, spoken, asr._groq)), None
        except Exception as e:
            print(f"[second listen] groq: {str(e)[:160]}")
    return [], "The extra check for half words did not get through, so listen for those yourself."


def _spell(words, said, chunk, spelled):
    """Writes the AI's spellings and highlights (`spelled`, numbered like `said`) onto the words of one chunk."""
    say = {int(k): v.strip() for k, v in (spelled.get("say") if isinstance(spelled.get("say"), dict) else {}).items()
           if str(k).isdigit() and int(k) < len(said) and isinstance(v, str) and v.strip() and not has_tamil(v)}
    say, place = in_step({n: words[i]["text"] for n, i in enumerate(said)}, say)
    house = dictionary()
    for n, v in say.items():
        w = words[said[n]]
        if has_tamil(w["text"]):
            w["say"] = house.get(w["text"].strip(".,?!"), v)
    for a, b in zip(chunk, chunk[1:]):  # "guidance-oda" + "oda": the ending was written twice
        if a.get("say") and b.get("say") and a["say"].lower().endswith("-" + b["say"].lower()):
            a["say"] = a["say"][: -len(b["say"]) - 1]
    for k in spelled.get("keywords") or []:
        if str(k).isdigit() and int(k) < len(said):
            words[said[place.get(int(k), int(k))]]["key"] = True


def _listen(report, p, path, start, length):
    """The words that are said in a file from `start` on, for `length` seconds, spelled the way the project spells. Their times begin at 0."""
    wav = os.path.join(TEMP, f"added_{p['job_id']}_{uuid.uuid4().hex[:8]}.wav")
    try:
        report("Listening to the added clip", 0.15)
        subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.3, length):.3f}", "-i", path, "-vn", "-ac", "1", "-ar", "16000",
                        "-acodec", "pcm_s16le", wav], check=True, capture_output=True)
        try:
            heard = asr.transcribe(wav, next((n for n, code in asr.LANG_CODES.items() if code == p.get("language")), "Auto Detect"))
        except asr.SpeechError as e:
            raise ValueError("No clear speech was heard in this clip, so there is nothing to caption." if "speech" in str(e).lower() and "HTTP" not in str(e) else str(e)) from e
        samples, rate = asr.read_wav(wav)
        words = roughcut.fit_words_to_sound(heard["words"], roughcut.loudness(samples, rate))
        report("Checking the spelling", 0.6)
        for at in range(0, len(words), BATCH):
            chunk = words[at:at + BATCH]
            _spell(words, [at + i for i, w in enumerate(chunk) if not w.get("sound")], chunk, ask_json(_spelling_prompt(chunk, at, p["target"]), None, 20.0, True)[0] or {})
        return words
    finally:
        if os.path.exists(wav):
            os.remove(wav)


def captions_for(report, job_id, sound, start, length):
    """
    Captions for something that lies over the video: what is said in `sound` from `start` on, for `length` seconds.
    Their times begin at 0. Nothing is saved: the editor puts them where the clip stands.
    """
    p = load(job_id)
    path = inserts.sound_path(job_id, sound)
    if not path:
        raise ValueError("This clip has no sound to write captions for.")
    words = _listen(report, p, path, start, length)
    report("Writing the captions", 0.8)
    tmap = roughcut.TimeMap([(0, max(1, int(length * 100)))], 100.0)
    cards, _ = cap.build(words, tmap, p["target"], p["language"])
    return {"captions": cap.finish(cards, tmap.duration)}


def ai_pass(words, wav_path, target, report, db=None, spoken="Tamil"):
    """Annotates words in place (say, key). Returns (mistakes, engine or None, warning or None)."""
    audio = None
    try:
        audio = asr.compressed(wav_path)
    except asr.SpeechError:
        pass
    mistakes, fixes, engine, warning = [], [], None, None
    extra = stop.Pool(1)
    listening = extra.submit(_second_listen, [dict(w) for w in words], wav_path, spoken, db)
    for at in range(0, len(words), BATCH):
        report("AI is listening for bloopers, this can take a minute or two", 0.45 + 0.2 * at / max(1, len(words)))
        chunk = words[at:at + BATCH]
        with stop.Pool(2) as pool:
            spelling = pool.submit(ask_json, _spelling_prompt(chunk, at, target), None, 20.0, True)
            reply, who = ask_json(_review_prompt(chunk, at, target, bool(audio)), audio, patience=20 + len(chunk) * 0.08)
            spelled = spelling.result()[0] or {}
        said = [at + i for i, w in enumerate(chunk) if not w.get("sound")]
        _spell(words, said, chunk, spelled)
        if reply is None:
            warning = f"AI review was skipped, so mistakes were found with the built-in rules only ({who[:240]})."
            continue
        engine = who
        if who == "gemini-lite":
            warning = ("Google's stronger free models are busy or used up for today, so a quick one reviewed this take. Bloopers and retakes are "
                       "still found by the built-in rules. Have a quick look at the Cuts list.")
        for c in reply.get("cuts") or []:
            try:
                i, j, conf = int(c["from"]), int(c["to"]), float(c.get("confidence", 0.8))
            except (KeyError, TypeError, ValueError):
                continue
            kind = c.get("type") if c.get("type") in ("blooper", "stammer", "retake", "filler") else "retake"
            if at <= i <= j < at + len(chunk):
                mistakes.append({"type": kind, "i": i, "j": j, "confidence": round(max(0.0, min(1.0, conf)), 2),
                                 "reason": str(c.get("reason") or kind.title())[:120]})
        chunks = roughcut.speech_chunks(chunk)
        for k, v in (reply.get("fix") if isinstance(reply.get("fix"), dict) and audio and who == "gemini" else {}).items():
            k = str(k).lstrip("C")
            texts = [t.strip() for t in v if isinstance(t, str) and t.strip()] if isinstance(v, list) else []
            if not k.isdigit() or int(k) >= len(chunks) or not texts:
                continue
            a, b = chunks[int(k)]
            now = [roughcut.norm(cap.display_word(w, target)) for w in chunk[a:b + 1] if not w.get("sound")]
            speed = len(texts) / max(0.1, chunk[b]["end"] - chunk[a]["start"])
            if len(texts) != len(now) and speed <= 8:  # same count = only a spelling opinion, keep the exact word times
                fixes.append((at + a, at + b, texts))
        for k, v in (reply.get("respell") if isinstance(reply.get("respell"), dict) and who == "gemini" else {}).items():
            if str(k).isdigit() and at <= int(k) < at + len(chunk) and isinstance(v, str) and 0 < len(v.strip()) <= 30 and len(v.split()) <= 2:
                w = words[int(k)]
                if target.strip().lower() == "tamil":
                    w["text"] = v.strip()
                elif not w.get("sound") and not has_tamil(v) and alike(w["text"], v) >= 0.3:  # else the AI counted wrong
                    w["say"] = v.strip()
        for k, v in (reply.get("sounds") if isinstance(reply.get("sounds"), dict) else {}).items():
            w = words[int(k)] if str(k).isdigit() and at <= int(k) < at + len(chunk) else {}
            if not w.get("sound") or not isinstance(v, dict) or not audio or who == "groq":
                continue
            text = str(v.get("text") or "").strip()
            if v.get("kind") == "speech" and text:
                w["text"] = text
                del w["sound"]
            elif v.get("kind") in ("filler", "stammer"):
                w["kind"], w["text"] = v["kind"], text[:20] or "…"
    report("Listening again for half words", 0.65)
    half_words, note = listening.result()
    extra.shutdown()
    warning = " ".join(x for x in (warning, note) if x) or None
    return _apply_fixes(words, mistakes, fixes, db, half_words), engine, warning


def _apply_fixes(words, mistakes, fixes, db=None, half_words=()):
    """Rewrites misheard stretches in place, keeping the AI's cuts attached to the words they were about."""
    for i, w in enumerate(words):
        w["_was"] = i
    for a, b, texts in sorted(fixes, reverse=True):
        words[a:b + 1] = roughcut.restore_chunk(words[a:b + 1], texts, db)
    for host, new in half_words:
        at = next((i for i, w in enumerate(words) if w.get("_was") == host), None)
        # The reviewer may have put it back already ("unga-"); one is enough.
        if at is None or any(w is not words[at] and w["start"] < new["end"] and w["end"] > new["start"] and not ("next" in new and w is words[min(at + 1, len(words) - 1)])
                             for w in words):
            continue
        words[at]["end"] = new["start"]
        new = dict(new)
        resume = new.pop("next", None)
        if resume is not None and at + 1 < len(words) and words[at + 1]["start"] < resume < words[at + 1]["end"]:
            words[at + 1]["start"] = resume  # the full word really begins after the pause
        words.insert(at + 1, new)
    now = {w.pop("_was"): i for i, w in enumerate(words) if "_was" in w}
    out = []
    for m in mistakes:
        left = [now[k] for k in range(m["i"], m["j"] + 1) if k in now]
        if left:
            out.append({**m, "i": min(left), "j": max(left)})
    return out


# ───────────────────────────── render + respond ─────────────────────────────

def _fps(p):
    from fractions import Fraction
    return Fraction(*p["fps"])


def _segments(p, by_hand=True):
    """The frames of the reel that stay, as they are played. `by_hand`: with the clips cut or brought back on the timeline."""
    import numpy as np
    fps, words, first = float(_fps(p)), reel.own_words(p), p["total_frames"]
    whole, own = reel.length(p), {k: v for k, v in p["overrides"].items() if int(k) < len(words)}
    keep = np.ones(whole, dtype=bool)
    keep[:first] = False
    gone = reel.absent(p, p.get("order"))
    for a, b in gone:
        keep[a:b] = False
    for a, b in roughcut.keep_segments(p["cuts"], words, fps, first, own):
        keep[a:b] = True
    for k, choice in p["overrides"].items():  # words struck out in something that was added
        if int(k) >= len(words) and int(k) < len(p["words"]) and choice == "cut":
            w = p["words"][int(k)]
            keep[max(first, int((w["start"] - 0.04) * fps)):int((w["end"] + 0.04) * fps) + 1] = False
    for a, b, stays in (p.get("clips") or []) if by_hand else []:
        keep[max(0, int(a)):min(whole, int(b))] = bool(stays)
    if by_hand and keep.sum() < 0.3 * fps:
        raise ValueError("Nothing would be left of the video. Bring back at least one clip.")
    return reel.in_order(keep, p.get("order"), gone) if by_hand else reel.in_order(keep, None)


def _render(p, report, lo, hi):
    """Writes the cut master for p['segments'] and drops this project's superseded renders."""
    p["revision"] = p.get("revision", 0) + 1
    name = f"cut_{p['job_id']}_{p['revision']}.mp4"
    p["peaks"] = reel.render(p, UPLOADS, os.path.join(UPLOADS, name), lambda f: report("Cutting the video", lo + (hi - lo) * f))
    p["cut"] = name
    for old in glob.glob(os.path.join(UPLOADS, f"cut_{p['job_id']}_*")):
        rev = re.match(rf"cut_{p['job_id']}_(\d+)", os.path.basename(old))
        if rev and int(rev.group(1)) < p["revision"] - 1:  # the previous one may still be open in the browser
            try:
                os.remove(old)
            except OSError:
                pass


def _new_line(words, i):
    """Transcript lines break where the speaker paused or finished a sentence."""
    if i == 0:
        return True
    return words[i]["start"] - words[i - 1]["end"] >= 0.6 or bool(re.search(r"[.?!।]$", words[i - 1]["text"].strip()))


def view(p, cards=None, warnings=()):
    """What the editor UI needs; the server copy on disk stays the source of truth for cuts."""
    fps = float(_fps(p))
    tmap = roughcut.TimeMap(p["segments"], fps)
    return {
        "job_id": p["job_id"], "video_url": f"/uploads/{p['cut']}", "filename": p["filename"], "fps": fps,
        "duration": round(tmap.duration, 3), "source_duration": round(reel.length(p) / fps, 3),
        "resolution": f"{p['width']}x{p['height']}", "source_language": p["language"], "target_language": p["target"],
        "captions": cards if cards is not None else p["captions"], "settings": p["settings"], "engine": p["engine"],
        "ai_engine": p["ai_engine"], "warnings": [w for w in warnings if w], "peaks": p.get("peaks") or [],
        "quick": bool(p.get("pieces")), "joints": tmap.joints(), "segments": p["segments"], "auto": _segments(p, False), "total_frames": reel.length(p), "order": reel.order_of(p), "joins": reel.tidy_joins(p.get("joins"), reel.length(p)), "moves": reel.tidy_moves(p.get("moves"), reel.length(p)),
        "recordings": [{k: m.get(k) for k in ("id", "name", "first", "frames", "heard", "photo", "silent", "made")} for m in reel.recordings(p)],
        "clips": p.get("clips") or [], "splits": p.get("splits") or [], "sound": p.get("sound") or [], "lines": p.get("lines") or 1, "rows": p.get("rows") or {}, "pictures": p.get("pictures") or [], "audio": p.get("audio") or [], "client": p.get("client"), "plan": p.get("plan"), "options": p.get("options"), "overrides": p["overrides"],
        "cuts": [{**c, "at": round(tmap.to_edit(c["start"]), 3)} for c in p["cuts"]],
        "transcript": [{"i": i, "text": cap.display_word(w, p["target"]), "at": round(tmap.to_edit(w["start"]), 3),
                        "src": round(w["start"], 2), "line": _new_line(p["words"], i),
                        "cut": tmap.kept(w["start"], w["end"]) < 0.5, "added": w["start"] >= p["total_frames"] / fps - 1e-6} for i, w in enumerate(p["words"])],
    }


def discard(job_id):
    """Removes a project nobody wants: one that was cancelled while it was being made. One that was worked on is never touched."""
    try:
        if load(job_id).get("saved"):
            return False
    except ValueError:
        pass  # cancelled before the project was written
    for folder in (UPLOADS, TEMP, PROJECTS):
        for path in glob.glob(os.path.join(folder, f"*{os.path.basename(_path(job_id))[:-5]}*")):
            if os.path.isdir(path):  # the pictures that were put into it
                shutil.rmtree(path, ignore_errors=True)
                continue
            for _ in range(20):
                try:
                    os.remove(path)
                    break
                except FileNotFoundError:
                    break
                except OSError:  # Windows: a tool that was just ended still holds the file for a moment
                    time.sleep(0.1)
    return True


def process(report, job_id, *args):
    """Upload → finished cut with captions. Cancelled on the way, it leaves nothing behind."""
    was = usage.before()
    try:
        out = _process(report, job_id, *args)
        usage.video(was)
        return out
    except stop.Stopped:
        discard(job_id)
        raise


def _process(report, job_id, source, filename, spoken, target, settings, keyterms, client=None):
    path = os.path.join(UPLOADS, source)
    report("Reading the video", 0.02)
    info = get_video_info(path)
    if not info["duration"] or not info.get("has_video", True):
        raise ValueError("This file could not be read as a video.")
    if not info.get("has_audio", True):
        raise ValueError("This video has no audio track, so there is nothing to transcribe.")
    fps = cutter.edit_fps(info["fps"])
    wav = os.path.join(TEMP, f"audio_{job_id}.wav")
    try:
        extract_audio(path, wav)
        report("Transcribing every word", 0.1)
        heard = asr.transcribe(wav, spoken, keyterms)
        samples, rate = asr.read_wav(wav)
        db = roughcut.loudness(samples, rate)
        words = roughcut.fit_words_to_sound(heard["words"], db)
        more = asr.fill_gaps(samples, rate, words, spoken)
        if more:
            words = roughcut.fit_words_to_sound(more, db)
        cfg = roughcut.settings_with_defaults(settings)
        mistakes, ai_engine, warning = ai_pass(words, wav, target, report, db, spoken)
        merged = roughcut.merge_mistakes(roughcut.find_mistakes(words) + roughcut.find_bloopers(words), mistakes, ai_engine == "gemini", len(words), words)

        report("Finding silences frame by frame", 0.66)
    finally:
        if os.path.exists(wav):
            os.remove(wav)
    total = max(1, int(info["duration"] * float(fps)))
    p = {"job_id": job_id, "source": source, "filename": filename, "language": heard["language"], "target": target,
         "engine": heard["engine"], "ai_engine": ai_engine, "width": info["width"], "height": info["height"], "transfer": info.get("transfer", ""), "client": client,
         "has_audio": True, "fps": [fps.numerator, fps.denominator], "total_frames": total, "words": words, "mistakes": merged,
         "db": [round(float(v), 1) for v in db], "settings": cfg, "overrides": {}, "cuts": [], "captions": []}
    _detect(p)
    if client:
        from services import studio
        tail = studio.after_goodbye(words)
        p["overrides"] = {str(i): "cut" for i in tail}
        last = tail[0] - 1 if tail else len(words) - 1
        p["cuts"] = [c for c in p["cuts"] if not (c["type"] == "silence" and c["start"] > words[last]["end"])]
        p["cuts"].append({"type": "silence", "start": round(words[last]["end"] + 0.3, 3), "end": total / float(fps), "confidence": 1.0,
                          "reason": "After the goodbye", "id": "after-goodbye", "enabled": words[last]["end"] + 0.5 < total / float(fps)})
    p["segments"] = _segments(p)
    tmap = roughcut.TimeMap(p["segments"], float(fps))
    report("Writing captions", 0.7)
    cards, warn2 = cap.build(words, tmap, target, p["language"], asked=not client)  # a client edit shows titles instead
    p["captions"] = cap.finish(cards, tmap.duration)
    if client:
        from services import title_looks
        report("Planning the titles", 0.72)
        p["plan"], p["options"], plan_note = studio.make_plan(p, tmap)
        look = (settings or {}).get("title_look")
        if look in title_looks.LOOKS:
            p["options"]["look"] = look
        warn2 = " ".join(x for x in (warn2, plan_note) if x) or None
    _render(p, report, 0.75, 1.0)
    save(p)
    return view(p, warnings=(warning, warn2, *(f"{n} (used the next engine)" for n in heard["notes"])))


def _detect(p):
    import numpy as np
    fps, db = float(_fps(p)), np.array(p["db"])
    duration, words = p["total_frames"] / fps, reel.own_words(p)
    p["cuts"] = roughcut.finalize_cuts(
        roughcut.silence_cuts(db, words, fps, duration, p["settings"])
        + roughcut.mistake_cuts(p["mistakes"], words, db, duration, p["settings"]), p["cuts"])


def regroup(report, job_id, cards):
    """The editor's captions grouped by meaning. Nothing is saved here: the editor shows them and can take them back."""
    report("Reading the talk", 0.3)
    p = load(job_id)
    return {"captions": cap.regroup(cards, p["words"])}


def _take(p, edits):
    """Puts what the editor holds right now into the project: every change that has not been made into a cut yet."""
    fps = float(_fps(p))
    if edits.get("clips") is not None:
        p["clips"] = lanes.tidy(edits["clips"], reel.length(p))
    if edits.get("order") is not None:
        p["order"] = reel.blocks(edits["order"], reel.length(p), reel.absent(p, edits["order"]))
    if edits.get("joins") is not None:
        p["joins"] = reel.tidy_joins(edits["joins"], reel.length(p))
    if edits.get("moves") is not None:
        p["moves"] = reel.tidy_moves(edits["moves"], reel.length(p))
    if edits.get("splits") is not None:
        p["splits"] = sorted({int(f) for f in edits["splits"] if isinstance(f, (int, float)) and 0 < f < reel.length(p)})
    enabled, overrides = edits.get("enabled") or {}, edits.get("overrides") or {}

    def newest_wins(start, end):  # a click in the rough cut comes after what was done on the timeline
        if not edits.get("exact"):
            p["clips"] = lanes.paint(p.get("clips") or [], int(start * fps), int(end * fps) + 1)
    for c in p["cuts"]:
        if c["id"] in enabled:
            if c["enabled"] != bool(enabled[c["id"]]):
                newest_wins(c["start"], c["end"])
            c["enabled"] = bool(enabled[c["id"]])
    for k in {**p["overrides"], **overrides}:
        if str(k).isdigit() and int(k) < len(p["words"]) and p["overrides"].get(str(k)) != overrides.get(k):
            newest_wins(p["words"][int(k)]["start"] - 0.08, p["words"][int(k)]["end"] + 0.08)
    if edits.get("settings"):
        p["settings"] = roughcut.settings_with_defaults({**p["settings"], **edits["settings"]})
        _detect(p)
    p["overrides"] = {str(int(k)): v for k, v in overrides.items() if v in ("keep", "cut")}
    own = {"clips"}
    for k in ("pictures", "audio"):
        if edits.get(k) is not None:
            p[k] = edits[k]
    if edits.get("plan") is not None and p.get("client"):
        p["plan"], p["options"] = edits["plan"], {**(p.get("options") or {}), **(edits.get("options") or {})}
        own |= {"plan", "options"}
    return own


def recut(report, job_id, cards, edits, change=None):
    """
    Makes the cut anew for the editor's changes, keeping every caption edit already made. `edits`: enabled, overrides, settings, clips,
    order, plan, options, pictures, audio. With "exact" the captions and times belong to the wanted cut already (undo). `change(p)` adds
    something to the main line first.
    """
    p = load(job_id)
    fps = float(_fps(p))
    old_segments = p["segments"]
    old, was = roughcut.TimeMap(old_segments, fps), reel.stretches(p, old_segments)
    own = _take(p, edits)
    moved_to = change(p) if change else None
    if moved_to:  # a clip was made anew: everything that stands on it goes along
        old = reel.Moved(old, *moved_to["frames"])
        for c in cards:
            for w in c.get("words") or []:
                w["wid"] = moved_to["words"].get(w.get("wid"), w.get("wid")) if "wid" in w else None
                if w["wid"] is None:
                    del w["wid"]
        for e in p.get("plan") or []:
            for x in (e, *(e.get("lines") or [])):
                for k in ("w0", "w1", "w"):
                    if k in x:
                        x[k] = moved_to["words"].get(x[k], x[k])
        own |= {"sound"}
    p["segments"] = _segments(p)
    if reel.stretches(p, p["segments"]) == was:
        p["captions"] = cards
        _keep_edits(p, own)
        return view(p, cards)
    new = roughcut.TimeMap(p["segments"], fps)
    warn = None
    if edits.get("exact"):
        p["captions"] = cards
    else:
        report("Moving your titles to the new cut" if p.get("client") else "Moving your captions to the new cut", 0.05)
        if "plan" in own:
            p["plan"], p["options"] = lanes.carry_times(p["plan"], p["options"], old, new)
        p["pictures"], p["audio"] = inserts.carry(p.get("pictures"), old, new), inserts.carry_sound(p.get("audio"), old, new)
        moved = cap.carry_over(cards, old, new)
        back = {i for i, w in enumerate(p["words"])
                if old.kept(w["start"], w["end"]) < 0.5 <= new.kept(w["start"], w["end"])}
        if back:
            extra, warn = cap.build(p["words"], new, p["target"], p["language"], only=back)
            moved += extra
        p["captions"] = cap.finish(moved, new.duration)
    _render(p, report, 0.1, 1.0)
    _keep_edits(p, own)
    return view(p, warnings=(warn,))


def add_to_line(report, job_id, files, at, cards, edits):
    """
    Puts videos and photos on the main line, so the video gets longer. `files`: [{"path", "name"}], already in the uploads folder or a
    library; `at`: seconds of the edit, None for the end. Returns the project like recut().
    """
    def change(p):
        fps, base = float(_fps(p)), reel.length(p)
        now, frame, where = _segments(p), 0, {}
        for a, b in now:  # the frame of the reel that is played at that moment
            if at is not None and round(at * fps) < frame + b - a:
                where = {"before": a + max(0, round(at * fps) - frame)}
                break
            frame += b - a
        if not where and now:  # right behind the last clip, not behind what was cut away after it
            where = {"after": now[-1][1] - 1}
        gone = reel.absent(p, p.get("order"))
        p["order"], first = reel.blocks(p.get("order"), base, gone), base
        for f in files:
            report("Reading your new video", 0.02)
            ext = os.path.splitext(f["path"])[1].lower()
            name = f"added_{p['job_id']}_{uuid.uuid4().hex[:8]}{ext}"
            (shutil.copyfile if f.get("copy") else os.replace)(f["path"], os.path.join(UPLOADS, name))
            try:
                m = {"id": uuid.uuid4().hex[:8], **reel.recording(p, UPLOADS, name, f.get("name") or ""), "first": first}
            except ValueError:
                if os.path.exists(os.path.join(UPLOADS, name)):
                    os.remove(os.path.join(UPLOADS, name))
                raise
            p.setdefault("added", []).append(m)
            total = reel.length(p)
            p["order"] = reel.place([*p["order"], [first, total]], total, first, total, **where, without=gone)
            where = {"after": total - 1}  # the next file follows this one
            # A photo begins with three seconds and can be pulled out to ten. A clip that was trimmed where it stood before stays trimmed.
            begin, end = float(f.get("from") or 0), f.get("to") if f.get("to") is not None else 3.0 if m["photo"] else None
            a = min(total - 3, first + max(0, round(begin * fps)))
            b = total if end is None else max(a + 3, min(total, first + round(float(end) * fps)))
            for x, y in ((first, a), (b, total)):
                if y > x:
                    p["clips"] = lanes.paint(p.get("clips") or [], x, y, 0)
            first = total
    return recut(report, job_id, cards, edits, change)


def treat(report, job_id, first, last, how, cards, edits):
    """
    Another speed, zoom, colour or fade for the clip with frames [first, last) of the reel. The clip is made anew as a recording of its
    own that takes its place; captions, titles, overlays and sounds go along. Without any wish left the original comes back.
    """
    def change(p):
        fps, base = float(_fps(p)), reel.length(p)
        m = next((x for x in reel.recordings(p) if x["first"] <= first < x["first"] + x["frames"]), None)
        if not m or not first < last <= m["first"] + m["frames"]:
            raise ValueError("This clip is not on the main line any more.")
        report("Changing the clip", 0.03)
        gone, level = reel.absent(p, p.get("order")), next((r[2] for r in p.get("sound") or [] if r[0] <= first < r[1]), None)
        if reel.wishes(how) == reel.PLAIN:
            if not m.get("made"):
                return None
            a = m["made"]["of"][0] + round((first - m["first"]) * m["made"]["speed"])
            b = min(m["made"]["of"][1], m["made"]["of"][0] + round((last - m["first"]) * m["made"]["speed"]))
            words = {i: w["copy"] for i, w in enumerate(p["words"]) if isinstance(w.get("copy"), int) and first <= w["start"] * fps < last}
            p["clips"] = lanes.paint(p.get("clips") or [], a, b, 1)
        else:
            made, (sa, sb) = reel.treated(p, UPLOADS, first, last, how)
            made = {"id": uuid.uuid4().hex[:8], **made, "first": base}
            p.setdefault("added", []).append(made)
            a, b, words = base, base + made["frames"], {}
            for i, w in enumerate(list(p["words"])):  # what is said in it, at its new pace
                if first <= (w["start"] + w["end"]) / 2 * fps < last:
                    words[i] = len(p["words"])
                    there = [round((base + (w[k] * fps - first) * made["frames"] / (last - first)) / fps, 3) for k in ("start", "end")]
                    p["words"].append({**w, "start": max(base / fps, there[0]), "end": min(b / fps, there[1]), "copy": w.get("copy", i)})
        total = reel.length(p)
        p["order"] = reel.place([*reel.blocks(p.get("order"), base, gone), [a, b]], total, a, b, after=last - 1, without=gone)
        p["clips"] = lanes.paint(p.get("clips") or [], first, last, 0)
        if level is not None:
            p["sound"] = lanes.paint(p.get("sound") or [], a, b, level)
        p["joins"] = [[(a + b) // 2, *j[1:]] if first <= j[0] < last else j for j in p.get("joins") or []]  # its transition stays
        p["moves"] = [[(a + b) // 2, *m[1:]] if first <= m[0] < last else m for m in p.get("moves") or []]
        return {"frames": (first, last, a, b), "words": words}
    return recut(report, job_id, cards, edits, change)


def delete(job_id):
    """Removes a project for good, with its recordings, pictures and sounds. Only on the editor's own word."""
    p = load(job_id)
    try:
        os.remove(_path(job_id))
    except FileNotFoundError:
        pass

    def sweep():
        left = False
        for folder in (UPLOADS, TEMP):
            for path in glob.glob(os.path.join(folder, f"*{p['job_id']}*")):
                try:
                    shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
                except OSError:
                    left = True
        return left

    def later():  # a player or an encoder can still hold a file for a while
        for _ in range(60):
            time.sleep(5)
            if not sweep():
                return
    if sweep():
        threading.Thread(target=later, daemon=True).start()
    return True


def cover(report, job_id, t, out_dir, cards, style, plan=None, options=None, pictures=None):
    """One finished picture of the video at second `t`, in full size: the cover for Instagram."""
    p = load(job_id)
    report("Drawing the cover", 0.2)
    out = os.path.join(out_dir, f"cover_{job_id}_{uuid.uuid4().hex[:6]}.jpg")
    if p.get("client"):
        from services import compositor
        p["plan"], p["options"] = plan or [], {**(p.get("options") or {}), **(options or {})}
        data, _ = compositor.still(p, os.path.join(UPLOADS, p["cut"]), roughcut.TimeMap(p["segments"], float(_fps(p))), t, 1080)
        with open(out, "wb") as f:
            f.write(data)
        return {"url": f"/exports/{os.path.basename(out)}"}
    from services.rendering import render_captioned_video
    video = os.path.join(UPLOADS, p["cut"])
    t = min(max(0.0, t), max(0.0, get_video_info(video)["duration"] - 0.05))
    now = [c for c in [*cards, *(pictures or [])] if c["start"] <= t < c["end"]]
    begin = max(0.0, min([t, *(max(t - 12, c["start"]) for c in now)]) - 0.1)  # from where everything on screen has come in
    short, scraps = os.path.join(TEMP, f"cover_{job_id}_{uuid.uuid4().hex[:6]}.mp4"), []

    def earlier(c):
        return {**c, "start": c["start"] - begin, "end": c["end"] - begin, **({"words": [{**w, "start": w["start"] - begin, "end": w["end"] - begin} for w in c["words"]]} if c.get("words") else {})}
    try:
        subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{begin:.4f}", "-t", f"{t - begin + 0.15:.4f}", "-i", video, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", short], check=True, capture_output=True)
        scraps.append(short)
        placed = inserts.usable([earlier(e) for e in now if e.get("file")], inserts.pack_of(job_id), t - begin + 0.15)
        full = render_captioned_video(short, [earlier(c) for c in now if not c.get("file")], style, TEMP, matte_dir=TEMP, placed=placed)
        scraps.append(full)
        subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{t - begin:.4f}", "-i", full, "-frames:v", "1", "-q:v", "2", out], check=True, capture_output=True)
    finally:
        for path in scraps:
            if os.path.exists(path):
                os.remove(path)
    return {"url": f"/exports/{os.path.basename(out)}"}


def lift(report, job_id, client, first, last, name):
    """
    A copy of frames [first, last) of the main line as a file of its own, with its sound, so the clip can stand on another video line.
    The main line stays as it is; the editor takes the clip out afterwards.
    """
    p = load(job_id)
    fps = float(_fps(p))
    tmap = roughcut.TimeMap(p["segments"], fps)
    start, length = tmap.to_edit(first / fps), (last - first) / fps
    if tmap.kept(first / fps, last / fps) < 0.99:
        raise ValueError("Apply the cuts first, then move this clip.")
    report("Taking the clip out", 0.1)
    path = os.path.join(TEMP, f"lift_{job_id}_{uuid.uuid4().hex[:8]}.mp4")
    try:
        done = stop.watch(subprocess.Popen([get_ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{start:.6f}", "-i", os.path.join(UPLOADS, p["cut"]), "-frames:v", str(last - first), "-t", f"{length:.6f}",
                                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", path], stderr=subprocess.PIPE))
        detail = done.communicate()[1].decode("utf-8", "ignore")
        stop.check()
        if done.returncode:
            raise RuntimeError(f"The clip could not be taken out: {detail[-400:]}")
        pack = inserts.pack_of(job_id, client)
        return inserts.with_sound(job_id, pack, inserts.store_file(pack, (name or "clip") + ".mp4", path))
    finally:
        if os.path.exists(path):
            os.remove(path)


def clip_captions(report, job_id, first, last, cards):
    """
    Captions for one clip of the main line, frames [first, last) of the reel. A recording that was added is listened to the first time.
    Returns {"captions": all captions with the clip's own renewed, "new": only those, "transcript", "recordings"}.
    """
    p = load(job_id)
    fps = float(_fps(p))
    m = next((x for x in reel.recordings(p) if x["first"] <= first < x["first"] + x["frames"]), None)
    if not m:
        raise ValueError("This clip is not on the main line any more.")
    if m.get("silent"):
        raise ValueError("This clip has no sound, so there is nothing to write down.")
    if not m.get("heard"):
        words = _listen(report, p, os.path.join(UPLOADS, m["file"]), 0.0, m["frames"] / fps)
        with _saving:
            p = load(job_id)
            mine = next(x for x in p["added"] if x["id"] == m["id"])
            if not mine.get("heard"):
                p["words"] += [{**w, "start": round(w["start"] + m["first"] / fps, 3), "end": round(min(w["end"], m["frames"] / fps) + m["first"] / fps, 3)} for w in words if w["start"] < m["frames"] / fps]
                mine["heard"] = True
                save(p)
    report("Writing the captions", 0.8)
    tmap = roughcut.TimeMap(p["segments"], fps)
    ids = {i for i, w in enumerate(p["words"]) if first / fps - 0.05 <= w["start"] and (w["start"] + w["end"]) / 2 < last / fps}
    made, warn = cap.build(p["words"], tmap, p["target"], p["language"], only=ids, thoughts=True) if ids else ([], None)
    if not made:
        raise ValueError("No clear speech was heard in this clip, so there is nothing to caption.")
    here = [(tmap.to_edit(a / fps), tmap.until(a / fps, b / fps)) for a, b in ((max(a, first), min(b, last)) for a, b in p["segments"]) if b > a]
    rest = [c for c in cards if c.get("behind") or c.get("line") or not any(a - 0.05 <= (c["start"] + c["end"]) / 2 <= b + 0.05 for a, b in here)]
    made = cap.finish(made, tmap.duration)
    shown = view(p, cards, (warn,))
    return {"captions": cap.finish([*rest, *made], tmap.duration), "new": made, **{k: shown[k] for k in ("transcript", "recordings", "warnings")}}


def client_still(job_id, plan, options, t):
    """(JPEG bytes, boxes) of one moment with an unsaved plan, for editing directly on the picture."""
    from services import compositor
    p = load(job_id)
    if not p.get("client"):
        raise ValueError("This project was made without a client style.")
    p["plan"], p["options"] = plan, {**(p.get("options") or {}), **options}
    return compositor.still(p, os.path.join(UPLOADS, p["cut"]), roughcut.TimeMap(p["segments"], float(_fps(p))), t)


def _client_project(job_id, plan, options):
    p = load(job_id)
    if not p.get("client"):
        raise ValueError("This project was made without a client style.")
    p["plan"], p["options"] = plan, {**(p.get("options") or {}), **options}
    if not os.path.isfile(os.path.join(UPLOADS, p["cut"])):
        raise ValueError("The video files of this edit were deleted. Click the back arrow and upload the video again.")
    return p, os.path.join(UPLOADS, p["cut"]), roughcut.TimeMap(p["segments"], float(_fps(p)))


def client_layers(job_id, plan, options, quick=False):
    """Titles as animated sheets, camera moves and timing: what the editor lays over the clean video while playing."""
    from services import compositor
    return compositor.layers(*_client_project(job_id, plan, options), quick)


_preparing = threading.Lock()  # two requests for the same preview must never write it at the same time


def client_prepare(report, job_id, plan, options, fresh=False):
    """Makes what live editing needs once per cut: the clean video, and the person cut out wherever something passes behind."""
    from services import compositor, studio
    p, video, tmap = _client_project(job_id, plan, options)
    stem = f"preview_{os.path.splitext(p['cut'])[0][4:]}"
    name = f"{stem}{'' if p['options'].get('grade') else '_plain'}.mp4"
    out = os.path.join(UPLOADS, name)
    behind = [(e["start"], e["end"]) for e in studio.timed(plan, p["words"], tmap) if compositor.is_back(e)]
    asked = time.time()
    with _preparing:
        # `fresh`: the player could not show the file, so it is made again, unless somebody just did
        if not os.path.isfile(out) or (fresh and os.path.getmtime(out) < asked):
            compositor.plate(p, video, out, tmap, p["options"], lambda s, f: report(s, f * (0.6 if behind else 1.0)))
        for old in glob.glob(os.path.join(UPLOADS, f"preview_{job_id}_*.mp4")) + glob.glob(os.path.join(UPLOADS, f"plate_{job_id}_*.mp4")):
            rev = re.match(rf"preview_{job_id}_(\d+)", os.path.basename(old))
            if ".part" not in old and (not rev or int(rev.group(1)) < p.get("revision", 1) - 1):  # the previous one may still be on screen
                try:
                    os.remove(old)
                except OSError:
                    pass
    compositor.seen_people(video, lambda f: report("Finding the people for the zooms", 0.6 if behind else 0.95))
    if behind:
        cache = os.path.splitext(video)[0] + ".people"
        reel.recall_people(p, UPLOADS, cache)
        compositor.person_mattes(video, behind, float(_fps(p)), cache, lambda f: report("Cutting out the person", 0.6 + 0.4 * f))
        reel.remember_people(p, UPLOADS, cache)
    return {"url": f"/uploads/{name}?v={int(os.path.getmtime(out))}"}


def client_people(job_id, ranges, grade=True):
    from services import clients, compositor
    p = load(job_id)
    return compositor.people(os.path.join(UPLOADS, p["cut"]), ranges, clients.load(p["client"]) if p.get("client") else None, {**(p.get("options") or {}), "grade": grade})


def client_render(report, job_id, plan, options, full, out_dir, quality="full", sound=None, audio=None):
    """Renders the client edit of the current cut and remembers the plan."""
    from services import compositor
    with _saving:
        p = load(job_id)
        if not p.get("client"):
            raise ValueError("This project was made without a client style.")
        if full and quality == "4k" and not _here(p.get("source")):
            raise ValueError("The original 4K video was deleted from the uploads folder. Export in Full HD instead, or upload the video again.")
        p["plan"], p["options"] = plan, {**(p.get("options") or {}), **options}
        p["draft"] = p.get("draft", 0) + (0 if full else 1)
        save(p)
    tmap, people = roughcut.TimeMap(p["segments"], float(_fps(p))), os.path.join(UPLOADS, os.path.splitext(p["cut"])[0] + ".people")
    reel.recall_people(p, UPLOADS, people)
    name = f"client_{job_id}_{'final' if full else p['draft']}.mp4"
    part = f"part_{uuid.uuid4().hex[:8]}_{name}"  # an export that is cancelled must not take the place of the last one
    try:
        elements = compositor.render(p, os.path.join(UPLOADS, p["cut"]), os.path.join(out_dir, part), tmap, quality if full else "draft", report,
                                     os.path.join(UPLOADS, p["source"]), sound)
        os.replace(os.path.join(out_dir, part), os.path.join(out_dir, name))
    finally:
        for path in glob.glob(os.path.join(out_dir, part + "*")):
            os.remove(path)
    reel.remember_people(p, UPLOADS, people)
    added = inserts.tracks(job_id, audio, get_video_info(os.path.join(out_dir, name))["duration"]) if audio else []
    if added:
        report("Mixing the sound", 0.98)
        inserts.mix(os.path.join(out_dir, name), [], added)
    if not full:
        for old in glob.glob(os.path.join(out_dir, f"client_{job_id}_*.mp4")):
            n = re.search(r"_(\d+)\.mp4$", old)
            if n and int(n.group(1)) < p["draft"] - 1:
                try:
                    os.remove(old)
                except OSError:
                    pass
    return {"url": f"/{'exports' if full else 'uploads'}/{name}", "elements": [{"id": e["id"], "start": round(e["start"], 2), "end": round(e["end"], 2)} for e in elements]}


def premiere(job_id, name):
    p = load(job_id)
    return cutter.premiere_xml(name or p["filename"], [{"path": os.path.join(UPLOADS, m["file"]), "name": m["name"] or m["file"], "first": m["first"], "frames": m["frames"], "sound": not m.get("silent")}
                                                       for m in reel.recordings(p)], [(a, b) for m, spans in reel.runs(p, p["segments"]) for a, b in spans], _fps(p), p["width"], p["height"], p["has_audio"])

