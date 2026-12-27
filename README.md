# 🎬 REELIX Studio — AI-Native Video Captioning & Kinetic Subtitle Editor

> **Build Sprint Submission** for **AI Native Mentor (Intern) — Frontier School of Technology / FACE Prep**  
> **Developer**: Sajith ([@Sajith-28](https://github.com/Sajith-28))  

---

## ⚡ Rough cut + Tanglish captions

Drop a raw talking-head take. REELIX transcribes it word for word, removes silences, fillers, stammers and
abandoned retakes, and writes Tanglish (or Tamil / English) captions on the finished cut.

**Start (Windows):** double-click `START-LOCAL.bat`. The first run opens `.env` for your keys, then the editor opens at http://localhost:5173.

| Key | Used for | Free tier (checked December 2026) |
|---|---|---|
| `GEMINI_API_KEY` ([get](https://aistudio.google.com/apikey)) | Speech recognition, finding stammers and retakes, Tanglish spelling, translation | Free with daily limits; Google may use free-tier data to improve its products. More keys can go in `GEMINI_API_KEY_2` to `_9`: they are used in turn, and a refused or used-up key is skipped |
| `GROQ_API_KEY` ([get](https://console.groq.com/keys)) | Takes over when Gemini's daily limit is reached | Free with daily limits |
| `SARVAM_API_KEY` ([get](https://dashboard.sarvam.ai)) | Optional: speech recognition built for Indian languages, used first when present | One-time ₹100 credit (about 200 minutes), then paid |

Gemini and Groq alone are enough. When Sarvam credit runs out, REELIX falls back to Gemini by itself.

**Earlier projects** are listed on the upload page for as long as their video is in `backend/uploads`. Every edit is saved by itself (in `backend/projects`), so a project opens exactly as it was left. Deleting its files in `uploads` takes it off the list; when only the original recording is left, the cut is made again from it.

**How cuts are made**

* *Silence:* loudness is measured every 10 ms against the room tone of that recording. Pauses of 5 frames or more are cut, leaving 1 frame each side. Both numbers are adjustable. Doubled Tamil consonants (kk, tt, pp) are never mistaken for a pause.
* *Bloopers:* a sentence that is given up and said again (with or without "sorry"), "retake", "once more", cues to the crew such as "aduthadhu", a lone "so…" before a pause. The whole failed attempt goes and the last complete one stays, even when 20 seconds of phone reading lie in between. This works without AI.
* *Stammers:* half words ("unga- ungalukku"), repeats, slips corrected at once ("unga neenga"), "umm" and drawn-out "aa". Speech recognition hides half words, so every stretch between two pauses is heard a second time without the words that follow it.
* *No speech, but noise:* any stretch of 0.8 s or more without words is removed however loud it is (picking up a phone, moving on the sofa).
* Doubtful finds are listed under **Cuts** for you to decide.
* Nothing is destroyed: click any word in the transcript, or **Cut** / **Restore** on a whole line, then **Apply changes**. Caption edits survive.

**Client styles:** choose a client on the upload screen and the whole edit follows that client's look instead of subtitles: which words get a title, fonts, colours, animations, zooms, text and pictures behind the speaker, logo and contact card. Everything stays editable in the right-hand panel; the export is drawn by the same code as the preview. A client lives in `backend/clients/<id>/` (kept out of Git): `client.json`, `logo.png`, `endcard.jpg`, `grade.cube`, `fonts/` (drop in `Heavy`, `Italic`, `ThinSerif`, `ThinRoman`, `Wide` as .ttf to use the exact fonts) and `library/` (pictures and clips, found by topic). Pictures appear only for a role that is named (editor, music producer, developer...) or a feeling in the words, always behind the speaker with one red line crossing for their whole duration; they come from the client library, real clips (`PIXABAY_API_KEY` or `PEXELS_API_KEY`, both free), generated pictures (`CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN`, free) or public-domain photos, and an AI judge rejects anything that does not fit. The player draws everything live over a clean video: click a title, picture or the logo to move, resize or turn it (Shift: straight, Ctrl: no snapping, arrows: nudge, double-click: retype, Ctrl+Z: undo), and it plays that way at once. Every line of a title (and every word, after **Split into words**) has its own place, size, angle, text and font; a font can be saved for all coming videos of the client. Clips can be trimmed to any part, and the picture with its red line lasts exactly that long. Exports run at 60 fps, in Full HD or in 4K from the original recording. The live drawing (`frontend/src/lib/clientStage.js`) mirrors the exporter (`backend/services/compositor.py`); change them together. No music or sound effects are added.

**Finish in Premiere Pro:** *Premiere XML* gives you the same cuts on your original full-quality footage with handles (File > Import), and *Download SRT* gives matching captions.

**Roto text:** mark a caption **Behind** (or *Roto > Pick lines for me*), then *Cut out the person*. Uses [Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) (GPL-3.0), a 15 MB download on first use, running on the CPU.

The rendered edit is capped at 1080×1920. Tests: `cd backend && python -m pytest tests -q`.

---

## 🎯 1. The Problem Statement

Content creators, educators, and founders face a massive bottleneck: **they have great ideas and time to record 60-second raw videos, but zero time to spend 2 to 3 hours manually editing, timing subtitles, and translating content for multilingual audiences.**

Existing video editing tools force creators into complex timelines, manual keyframing, and tedious word-by-word adjustment. **REELIX Studio** solves this by leveraging an AI-native pipeline that automatically transcribes, translates code-switched speech (e.g., Tamil + English / Tanglish), applies kinetic neon subtitle presets, and exports broadcast-ready video in seconds.

---

## ✨ 2. Key Features

- 🎙️ **AI Speech-to-Text**: Powered by Groq Whisper Large-V3 for sub-second accurate transcription.
- 🌐 **Code-Switching & Translation**: Contextual LLM translation (Llama) converting mixed South Asian speech (Tamil/Tanglish/Hindi + English) into natural, idiomatic English subtitle cards.
- 🔤 **Custom Phonetic Dictionary**: Integrated 300+ word dictionary (`tamil_dict.json`) enforcing exact transliterations (e.g., `வணக்கம்` -> `vanakkam`, `நான்` -> `naan`, `வேற லெவல்` -> `vera level`).
- ⚡ **Group-Based Word Movement**: Move a selected word **AND all words before/after it** cleanly to adjacent caption timestamps while maintaining word timing metadata and undo/redo stacks.
- 🎨 **True Inverted Pixel Blend (Difference Mode)**: Dynamic frame-by-frame color inversion that flips subtitle text contrast against any video background.
- 🎬 **Kinetic Transitions**: **Fade In + Slide Up**, **Pop Up**, **Zoom Kinetic** and **Fade In** entry animations, played identically in the live preview and in both MP4 export engines (LibASS `\t` scale ramps, pixel compositor tile scaling).
- 📐 **Snap Grid & Safe Area**: Drag captions against centre / rule-of-thirds guides and the Shorts / Reels safe area (snap lines light up; hold Shift for free placement). The preview overlay is scaled exactly like the exporter, so text lands in the output where it sat in the editor.
- ☁️ **Supabase Cloud Sync & Auto-Save**: Debounced auto-save hook persisting project state to Supabase PostgreSQL and local storage.

---

## 🏗️ 3. Tech Stack

| Layer | Technologies Used |
| :--- | :--- |
| **Frontend UI** | React 19, Vite, Vanilla CSS, HTML5 Canvas / Video API |
| **Backend API** | Python, FastAPI, Uvicorn, Pydantic, HTTPX |
| **AI Models** | Groq Whisper Large-V3 (STT), Groq Llama (Translation & Keyword Extraction) |
| **Media Processing** | OpenCV (`cv2`), Pillow (`PIL`), FFmpeg (`rawvideo` pipe & `.ass` filters) |
| **Cloud & Database** | Supabase PostgreSQL, Row Level Security (RLS), Supabase Storage |

---

## 💡 4. Key Design Decision (Architectural Trade-Off)

### *Frame-by-Frame PIL + OpenCV Pipe vs. Standard FFmpeg Subtitle Burn-In*

During development, standard FFmpeg subtitle filters (`-vf ass=...`) worked fine for static text boxes. However, when rendering our signature **"Inverted Pixel Blend" (Difference Mode)** template, standard FFmpeg subtitle filters completely failed because FFmpeg's built-in ASS renderer cannot compute dynamic CSS `mix-blend-mode: difference` pixel color inversion against background video frames.

**The Solution**:
Instead of dropping the pixel-inversion feature, I re-architected the rendering engine in `backend/services/rendering.py`:
1. Decoded video frames sequentially in OpenCV (`cv2.VideoCapture`).
2. Generated single-channel alpha masks and vector stroke outlines using Python's Pillow (`PIL.ImageDraw`).
3. Computed pixel-by-pixel color inversion `frame = frame * (1.0 - mask) + (255 - frame) * mask`.
4. Piped raw BGR24 frames directly into an FFmpeg stdin sub-process (`-f rawvideo -pix_fmt bgr24`) to encode high-quality H.264 MP4 output.

**Trade-Off**: Exporting takes slightly longer than basic subtitle burn-in, but guarantees **100% pixel-perfect visual parity** between the real-time browser preview and the exported MP4 video.

### Ameens Style — two-line captions

**Ameens Style** (Templates → *Trending*) puts the Ameen Macs title look on ordinary videos, with every word captioned: bold white on top, large lime italic tucked under it. The lime line starts at the highlighted word, or holds the last word when none is highlighted. The rows are split by `captionRows()` in `captionStyle.js` and `caption_rows()` in `rendering.py`; `test_two_line_captions.py` keeps them equal. Its white font is Impact, used from Windows and not shipped with the app (Anton elsewhere).

### Negative Nano — per-pixel negative text template

**Negative Nano** (Templates → *Inverted & Experimental*) shows the true colour negative of the footage inside every glyph, every frame: `out = video·(1−a) + (1−video)·a`, where `a` is the anti-aliased glyph coverage. It is not a fixed text colour — over a bright face the letters go dark, over a dark shirt they go light, and they change as the shot moves.

It runs on its own pipeline (`renderer: 'negative'`), shared between the preview and the export:

| Side | File | Role |
|---|---|---|
| shared | `frontend/src/lib/negativeText.js` | presets, easing, frame-accurate animation state, layout, mask ops, the compositor (pure, no DOM) |
| preview | `frontend/src/lib/negativeMask.js` + `components/NegativeTextCanvas.jsx` | Canvas2D twin: measures the real font, rasterises the animated masks, composites over the `<video>` frame |
| export | `backend/services/negative_text.py` | PIL / numpy mirror of both files, piped to FFmpeg frame by frame |
| test | `backend/tests/test_negative_parity.py` | runs the JS core in Node and the Python core on identical inputs: animation state per frame for every preset, mask ops, compositor ≤ 2/255 on bright / dark / mid-gray / moving frames, layout |

Every standard control keeps working on it: **font family** (any bundled family — layout is measured from the font's own metrics), size, position/drag, letter spacing, uppercase, **stroke**, **cinematic / hard / glow shadow**, the **pill box**, and the **transition** picker (mapped onto the equivalent IN preset). Stroke and shadow render in normal blend *around* the inverted glyphs, the way a finishing editor would build it.

**Parameters** (the *Negative* tab; all also accepted per caption in `caption.negativeOverrides`):

| Param | Default | Meaning |
|---|---|---|
| `variant` | `negative-text` | `negative-text` (glyphs inverted) · `negative-box` (inverted rounded box, text knocked out) · `negative-highlight` (white captions, only the spoken word inverts — uses Whisper word timings) · `negative-sweep` (an inversion band sweeps across; letters flip as it passes) |
| `inPreset` / `outPreset` | `stagger-rise` / `mask-wipe` | `stagger-rise`, `mask-wipe`, `scale-pop`, `typewriter`, `blur-in`, `flip-invert`, `glitch`, `split-word`, `none`. OUT plays the preset time-reversed (`mask-wipe` exits L→R). Animations move the **mask** (geometry, clip, per-char/word visibility), never the inversion strength, so nothing passes through flat gray. |
| `inDuration` / `outDuration` | 0.36 s / 0.28 s | Converted to frames from the video fps; scaled down proportionally when a caption is too short for both. |
| `holdDuration` | 0 | 0 = hold until the caption ends; otherwise the layer ends after in + hold + out. |
| `stagger` | 30 ms | Delay between characters / words (auto-compressed so the last unit still lands on the phase's final frame). |
| `easing` | `auto` | `auto` uses each preset's own curve; or `easeOutCubic`, `easeInOutCubic`, `easeOutQuint`, `easeOutExpo`, `easeOutBack`, `linear`. |
| `startTime` | 0 | Offset (s) added to the caption start. |
| `lowContrastFallback` | `stroke` | Readability safeguard. Luminance under the text is sampled every `luminanceEveryN` (3) frames and EMA-smoothed; within ~0.38–0.62 the fallback ramps in continuously: `stroke` = thin dark outline + soft shadow, `contrast-boost` = contrast curve on the inverted pixels only, `none`. |
| `opacityFade` | `false` | Opt-in: additionally fade the mask (this does pass through 50% gray). |
| `typewriterCursor` | `true` | Cursor block for the Typewriter preset. |
| `maxWidthPct` | 84 | Auto-fit: the font shrinks until the widest line fits this % of the frame (Shorts / Reels safe area). |

Timing is frame-indexed on both sides (`frame = round(mediaTime × fps)` in the preview via `requestVideoFrameCallback`; the decoder's frame counter in the export), so the burned-in MP4 lands on exactly the frames the editor showed.

Sample renders over bright, dark, mid-gray and moving synthetic footage: `cd backend && python tests/render_negative_samples.py` → `backend/exports/samples/negative_*.mp4`. Parity test: `cd backend && python -m pytest tests -q` (needs Node on PATH).

---

## 🤖 5. What the AI Got Wrong & How I Fixed It

### 🔴 Bug 1: The Groq Whisper 896-Character Prompt Limit Error
- **The Issue**: When instructed to bias Whisper speech recognition with our custom 300-word Tamil dictionary, the AI generated code that dumped the entire JSON dictionary into Whisper's `prompt` parameter. This resulted in a 1,425-character prompt string. Groq's API immediately crashed with a `400 Invalid Request Error`: *"prompt length must be 896 characters or fewer"*. The AI tried to fix it by truncating randomly, which broke the prompt formatting.
- **The Fix**: I diagnosed the API constraint, restructured `backend/services/transcription.py` to create a concise 439-character base prompt with a strict 750-character hard cap, and delegated full vocabulary dictionary matching to the LLM translation layer where token limits are much larger.

### 🔴 Bug 2: Windows `Popen` Stderr Buffer Deadlock
- **The Issue**: When spawning the OpenCV rawvideo pipeline to FFmpeg, the AI set `stderr=subprocess.PIPE`. On Windows, when streaming high-resolution 1080p frames, FFmpeg filled the OS `stderr` pipe buffer, causing `proc.stdin.write()` to block indefinitely and freeze the render process.
- **The Fix**: I analyzed thread states during execution, identified the OS pipe overflow, and updated `rendering.py` to pass `stderr=subprocess.DEVNULL`, unblocking stdin writes and allowing exports to complete instantly.

---

## 🚀 6. Installation & Local Setup

### Prerequisites
- Node.js (v18+)
- Python (v3.10+)
- FFmpeg installed and added to system `PATH`

### 1. Clone Repository & Setup Environment
```bash
git clone https://github.com/Sajith-28/reelix-studio.git
cd reelix-studio

# Copy environment template
cp .env.example .env
```
*Add your API keys to `.env` (see the table at the top).*

### 2. Start Backend Server
```bash
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8001
```

### 3. Start Frontend Development Client
```bash
cd frontend
npm install
npm run dev
```
*Open [http://localhost:5173](http://localhost:5173) in your browser.*

---

## 📜 7. Database Setup (Supabase)

To enable Cloud Sync and Project Persistence:
1. Open your Supabase Dashboard and go to the **SQL Editor**.
2. Run the SQL script provided in `backend/data/supabase_schema.sql`.
3. Add your `SUPABASE_URL` and `SUPABASE_ANON_KEY` to your `.env` file.

---


## 📄 License

This project was developed as part of the **Frontier School of Technology AI Native Mentor Build Sprint**.
