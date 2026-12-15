# SimplySheet

Upload a piece of sheet music and get back a step-by-step plan for learning it.

SimplySheet reads a sheet-music image or PDF, works out which parts are hard and why, and breaks the piece into small, ordered practice steps (for example: *"Measures 5–8, right hand only: watch the leap of a sixth and the dotted rhythm"*). You can listen to any part of the piece, one hand at a time or slowed down, to hear how it is supposed to sound. A lightweight language model turns the analysis into friendly practice advice.

---

## What works today

- **Upload** a photo, scan or PDF of printed sheet music (PNG, JPG, TIFF, PDF), or a MusicXML / MIDI file.
- **Optical music recognition (OMR):** images and PDFs are converted to MusicXML by Audiveris, running in the background while the page shows progress.
- **Piece summary:** key, time signature, tempo, number of measures, parts and length.
- **Playback** in the browser with a sampled grand piano:
  - **both hands** together
  - **right hand** or **left hand** alone
  - **full score**, including other parts such as a vocal line, when the piece has them
  - **normal speed** or **half speed**, switchable while playing
- **Download the recognized MusicXML** to check OMR results in MuseScore.

Not built yet: the practice-step analysis (segmenting, difficulty scoring, ordering) and the Qwen explanations. Their modules exist as documented stubs. See [Roadmap](#roadmap).

---

## How it works

```
                    ┌──────────────────────────── backend (Python, FastAPI) ─────────────────────────────┐
 image / PDF ──────►│ omr/  Audiveris CLI ──► MusicXML ─┐                                                │
                    │                                   ├──► music/piece.py  Piece (wraps music21 Score) │
 MusicXML / MIDI ──►│ (used as-is, no OMR) ─────────────┘          │                                     │
                    │                                              ├──► music/playback.py ──► MIDI ──────┼──► browser: Tone.js + piano samples
                    │                                              │                                     │
                    │                                              └──► segment → features → difficulty  │
                    │                                                   → planner → explain/qwen  (TODO) │
                    └────────────────────────────────────────────────────────────────────────────────────┘
                                         ▲
                     React frontend ─────┘  upload, poll for status, choose hand/speed, play
```

1. **Upload.** The React app sends the file to `POST /api/scores`. The server saves it, starts a background job and answers immediately with a job id.
2. **OMR.** For an image or PDF, the job runs Audiveris, which writes compressed MusicXML (`.mxl`). MusicXML and MIDI uploads skip this step.
3. **Load.** music21 parses the MusicXML into a `Piece`, which works out which staff is the right hand and which is the left, measure numbers, key, time signature and tempo.
4. **Poll.** The browser asks `GET /api/scores/{id}` every 1.5 seconds until the job is `ready` (or `failed`), then shows the summary and player.
5. **Play.** Pressing Play fetches `GET /api/scores/{id}/midi?hand=left&speed=0.5`. The backend cuts out the requested hand, applies the tempo, writes MIDI, and the browser plays it through recorded piano samples.

---

## Tech stack

| Component | Choice | Role |
|---|---|---|
| OMR | [Audiveris](https://github.com/Audiveris/audiveris), command line only | Image/PDF → MusicXML (`.mxl`) |
| Backend | Python 3.10+, [FastAPI](https://fastapi.tiangolo.com/), uvicorn | Upload API, background jobs, MIDI endpoint |
| Music analysis | [music21](https://web.mit.edu/music21/) | Parse MusicXML/MIDI, find hands, cut excerpts, write MIDI |
| Language model | Qwen, a small instruct model from Hugging Face (planned) | Turns step summaries into explanations |
| Frontend | React 19 + [Vite](https://vite.dev/) | Upload, status, playback controls |
| Browser audio | [Tone.js](https://tonejs.github.io/) + [@tonejs/midi](https://github.com/Tonejs/Midi), Salamander Grand Piano samples | Play MIDI with a realistic piano sound |
| Tests | pytest, FastAPI TestClient, [mido](https://mido.readthedocs.io/) | Unit and API tests. MIDI output is checked by reading it back |

---

## Architecture decisions

Each decision below lists what was chosen, why, and what it costs, so it can be revisited if the cost stops being worth it.

### 1. Python for the backend

**Decision:** The whole backend is Python.

**Why:** The libraries this project depends on are Python-first: music21 for music analysis, Hugging Face `transformers` / MLX / Ollama clients for Qwen. Keeping everything in one language means one set of tools, one test runner and no cross-language glue.

**Cost:** Python is slower than compiled languages, but the slow parts here (Audiveris, model inference) run in other processes anyway.

### 2. Audiveris for OMR, called only through its command line

**Decision:** Use Audiveris, run as a subprocess (`Audiveris -batch -export -output <dir> -- <file>`), with every Audiveris-specific detail in one file, [`src/simplysheet/omr/audiveris.py`](src/simplysheet/omr/audiveris.py).

**Why:**
- It is open source and the most accurate free OMR engine for clean, printed scores.
- Treating it as a black box (file in, MusicXML out) means no Java code in this project and no dependency on Audiveris internals.
- Swapping engines means writing a sibling module with the same `convert_sheet_music(input, output_dir) -> list[Path]` function. Possible replacements: [oemer](https://github.com/BreezeWhite/oemer) or [homr](https://github.com/liebharc/homr) (Python, deep learning, `pip install`, better with phone photos but usually less accurate on clean PDFs).

**How Audiveris is found:** `AUDIVERIS_CMD` environment variable → the local build in `audiveris/` → an `audiveris` command on `PATH` → `/Applications/Audiveris.app`. The current Audiveris needs **Java 25+**. On macOS the wrapper finds a suitable JDK itself with `/usr/libexec/java_home -v 25+`, so it works even when the default `java` is older. Elsewhere, set `AUDIVERIS_JAVA_HOME`.

**Cost:** Audiveris is slow (about 30 s per page here), uses a lot of memory, and needs Java. Without its optional OCR language data it cannot read text, so titles and lyrics are not recognized. The UI falls back to the file name for the title.

### 3. Accept MusicXML and MIDI uploads too, not just images

**Decision:** [`omr/ingest.py`](src/simplysheet/omr/ingest.py) routes by file extension: images and PDFs go through Audiveris, while `.mxl`, `.musicxml`, `.xml`, `.mid` and `.midi` are used directly.

**Why:** OMR is the least reliable step, and every misread note carries through to analysis and playback. Clean MusicXML is easy to find (MuseScore exports it, and IMSLP and musescore.com host it), so users get a way around bad recognition. Developers get clean input for building and testing everything after OMR.

### 4. OMR runs as a background job, and the browser polls

**Decision:** `POST /api/scores` returns `202 Accepted` with a job id at once. A single background worker thread does the work, and the frontend polls `GET /api/scores/{id}`.

**Why:**
- An HTTP request held open for 30–60+ seconds is fragile: browsers, proxies and mobile networks time out.
- Polling lets the UI show *what* is happening ("Reading the sheet music…", "Loading the music…").
- **One** worker, not several: Audiveris already uses multiple cores and 1–2 GB of memory per run. Running two at once on a laptop makes both slower and risks running out of memory, so uploads queue up instead.

**Cost:** Jobs are kept in memory ([`api/jobs.py`](src/simplysheet/api/jobs.py)), so restarting the server forgets them. Uploaded files stay in `data/`. For multiple users, swap `JobStore` for a real queue (Redis + RQ, or Celery) and a database. Only that file would change.

> Gotcha found while testing: `uvicorn --reload` with no `--reload-dir` watches the whole repo, including `data/`, where uploads are written. Every upload then restarted the server and wiped the job list. The run command below uses `--reload-dir src`.

### 5. music21 stays inside `music/`, behind one `Piece` class

**Decision:** Only [`src/simplysheet/music/`](src/simplysheet/music/) imports music21. Inside it, [`Piece`](src/simplysheet/music/piece.py) is the one class that wraps a music21 `Score`. Everything that leaves the package is a plain dataclass from [`models.py`](src/simplysheet/music/models.py) (`Segment`, `PieceSummary`, `Features`, `Difficulty`, `Step`).

**Why:**
- music21 objects cannot be converted to JSON. Dataclasses go straight to the frontend via `dataclasses.asdict`.
- The model code (`explain/`) and the API can be written and tested without parsing music.
- music21 has awkward details that should be handled once, in one place:
  - **Which staff is which hand.** A MusicXML piano loads as two `PartStaff` objects joined by a brace, possibly next to other parts (Audiveris' output for Schubert's *Ave Maria* is `[Voice, Piano upper, Piano lower]`). `Piece` finds the brace. Failing that it looks for neighboring staves, then falls back to top part = right hand and bottom part = left hand, and flags the result as a guess so the UI can say so.
  - **Measure numbers vs. offsets.** Users think in printed bar numbers, while music21 positions things in quarter notes from the start. `Piece.measure_span()` translates between them.
- Future analysis steps are **plain functions** (`segment(piece)`, `extract_features(piece, seg)`, `rate(features)`, `build_plan(...)`). That makes each one testable with a one-line score: `Piece(converter.parse("tinyNotation: 4/4 c4 d e f"))`.

### 6. Playback: the backend writes MIDI, the browser makes the sound

**Decision:** [`music/playback.py`](src/simplysheet/music/playback.py) renders MIDI for any hand, speed and measure range. [`frontend/src/player.js`](frontend/src/player.js) plays it with Tone.js and recorded piano samples.

**Why MIDI rather than audio files:** MIDI is a few KB of note instructions, quick to generate on every request, and changing speed is exact (no pitch shift or stretching artifacts). It also keeps individual notes, so highlighting each note as it plays can be added later.

**Why the backend makes the MIDI, not the browser:** music21 already knows what a hand, a measure and (soon) a practice step are. Generating MIDI there means the sound for a step always contains exactly the notes the analysis describes, with one implementation of hands, ranges and tempo instead of a second one in JavaScript.

**Three things that were easy to get wrong:**
1. **Tempo lives on one staff.** MusicXML usually attaches the tempo marking to the top staff only. Cut out the left hand, or start at bar 9, and the marking is gone, so MIDI silently plays at 120 BPM. `Piece.excerpt()` reads the tempo map from the *whole* score first and puts the markings that apply back into every excerpt.
2. **Speed scales every tempo marking**, rather than setting one tempo, so a piece that slows down partway through keeps that shape at half speed.
3. **Repeats.** music21's MIDI writer *always* expands repeat signs, and it crashes on malformed ones, which OMR produces. (Audiveris' *Ave Maria* output has one.) So `Piece` decides first: the whole piece plays its repeats when they are well-formed and falls back to "as printed" when they are not. A measure range plays once. Then the repeat signs are removed before MIDI export.

**Why Tone.js with samples:** `Tone.Sampler` repitches ~30 recordings of a real grand piano (the free Salamander set, hosted by the Tone.js project), which sounds far better than a synthesizer. Notes are scheduled on Tone's Transport, a sample-accurate clock on the audio thread.

> Gotcha found while testing: the usual Tone.js way to update the UI (`Tone.Draw`) runs on animation frames and silently drops late callbacks. Browsers pause animation frames in background tabs, so the "playback finished" signal was lost if the user switched tabs. `player.js` uses a Transport callback instead.

### 7. The language model only writes words

**Decision (planned):** Qwen receives a short JSON summary of each step (measures, hand, difficulty reasons, key) and writes practice advice. It never sees MusicXML and never decides what is hard.

**Why:** Small models (1–7B) are unreliable at reading MusicXML. A single page is thousands of tokens of nested XML, and they invent notes and miscount measures. Doing the analysis in code means the steps are always correct, and a wrong word from the model is only a style problem. It also means a first version can use template text and no model at all.

**Running it:** Ollama (`qwen2.5:3b`) or MLX are the easiest options on a Mac. Hugging Face `transformers` is the most portable. All sit behind one `explain()` function in [`explain/qwen.py`](src/simplysheet/explain/qwen.py).

### 8. Development setup: Vite proxy, no CORS

**Decision:** In development, Vite serves the React app on port 5173 and forwards `/api/*` to FastAPI on port 8000. When the frontend is built (`npm run build`), FastAPI serves `frontend/dist/` at `/` itself.

**Why:** The browser only ever talks to one origin, so no CORS configuration is needed, and the frontend uses the same relative URLs (`/api/...`) in development and production.

---

## Setup

Requirements: Python 3.10+, Node 20+, and for image uploads a JDK 25+.

### 1. Backend

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -e ".[dev]"
```

### 2. Audiveris (only needed for image/PDF uploads)

Either build the local source in `audiveris/` (git-ignored, about 4 minutes the first time):

```bash
cd audiveris && JAVA_HOME=$(/usr/libexec/java_home -v 25+) ./gradlew :app:installDist
```

or install a release from <https://github.com/Audiveris/audiveris/releases>. Either way, `GET /api/health` reports whether it was found.

### 3. Frontend

```bash
npm --prefix frontend install
```

### 4. Run

In one terminal:

```bash
.venv/bin/uvicorn simplysheet.api.main:app --reload --reload-dir src --port 8000 --app-dir src
```

In another:

```bash
npm --prefix frontend run dev
```

Open <http://localhost:5173>.

### Tests

```bash
.venv/bin/python -m pytest
```

The suite has 44 tests. One of them runs the real Audiveris on a sample PDF (about 30 s) and is skipped automatically when Audiveris is not installed. To skip it on purpose:

```bash
.venv/bin/python -m pytest -m "not slow"
```

The OMR tests that don't run Audiveris swap it for a small shell script (see `fake_audiveris` in [`tests/conftest.py`](tests/conftest.py)), so the OMR code is still tested on machines without Java. pytest is pinned below 9.2 because 9.2.0 crashes at startup.

### Try OMR from the command line

```bash
.venv/bin/python -m simplysheet.omr.audiveris path/to/sheet.png ./output
```

---

## API

| Method & path | What it does |
|---|---|
| `GET /api/health` | Server status, and whether Audiveris is available |
| `POST /api/scores` | Upload a file (multipart field `file`). Returns `202` and a job |
| `GET /api/scores/{id}` | Job status (`processing` / `ready` / `failed`), stage, error, and summary when ready |
| `GET /api/scores/{id}/midi` | MIDI. Query: `hand` = `right`\|`left`\|`both`\|`all`, `speed` = 0.25–2, optional `start` and `end` measure numbers |
| `GET /api/scores/{id}/musicxml` | Download the MusicXML that was recognized or uploaded |

Errors come back as `{"detail": "..."}` with a message meant to be shown to users. `400` means a bad request (unknown hand, measure out of range), `404` an unknown id, and `409` a job that is not ready or that failed.

---

## Project layout

```
SimplySheet/
├── README.md
├── pyproject.toml              # Python package + dependencies + pytest config
├── src/simplysheet/
│   ├── omr/
│   │   ├── audiveris.py        # run Audiveris: image/PDF → .mxl
│   │   └── ingest.py           # any upload → MusicXML (runs OMR only when needed)
│   ├── music/
│   │   ├── models.py           # plain dataclasses that leave the package
│   │   ├── piece.py            # Piece: hands, measures, tempo, excerpts
│   │   ├── playback.py         # excerpt → MIDI (hand, speed, range)
│   │   ├── segment.py          # TODO: split into phrases
│   │   ├── features.py         # TODO: measure what is hard
│   │   ├── difficulty.py       # TODO: score + reasons
│   │   └── planner.py          # TODO: order into practice steps
│   ├── explain/
│   │   └── qwen.py             # TODO: step → friendly advice
│   └── api/
│       ├── main.py             # FastAPI routes
│       └── jobs.py             # background processing + in-memory job store
├── frontend/
│   ├── vite.config.js          # dev server + /api proxy
│   └── src/
│       ├── App.jsx             # upload → processing → ready flow
│       ├── api.js              # every fetch to the backend
│       ├── player.js           # Tone.js MIDI playback with piano samples
│       └── components/         # UploadForm, PieceInfo, PlayerControls
├── tests/                      # pytest: piece, playback, omr, api
├── audiveris/                  # (git-ignored) local Audiveris source + build
└── data/                       # (git-ignored) uploads and OMR output
```

---

## Roadmap

1. **Segmentation** ([`segment.py`](src/simplysheet/music/segment.py)): phrase boundaries from rests, long notes and cadences, falling back to groups of 4 measures.
2. **Features + difficulty** ([`features.py`](src/simplysheet/music/features.py), [`difficulty.py`](src/simplysheet/music/difficulty.py)): range, leaps, rhythmic density, accidentals and chords, turned into a 0–10 score with readable reasons.
3. **Planner** ([`planner.py`](src/simplysheet/music/planner.py)): hands separately before together, hardest passages early, rhythm before pitch, then joining neighboring segments.
4. **Explanations** ([`explain/qwen.py`](src/simplysheet/explain/qwen.py)): template text first, then Qwen.
5. **Score display**: render the MusicXML in the browser with [OpenSheetMusicDisplay](https://opensheetmusicdisplay.org/) or [Verovio](https://www.verovio.org/), highlighting the current step's measures and the notes as they play.
6. **Practice-step playback**: the API already accepts `start`/`end`. The UI needs per-step Play buttons.
7. **OMR quality**: install Tesseract language data so Audiveris can read titles and lyrics, and let users pick a movement when Audiveris splits a page into several.
