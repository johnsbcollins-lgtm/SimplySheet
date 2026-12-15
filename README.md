# SimplySheet

Upload a piece of sheet music and get back a step-by-step plan for learning it.

SimplySheet reads a sheet-music image or PDF, works out which parts are hard and why, and breaks the piece into small, ordered practice steps (for example: "Measures 5–8, right hand only: watch the leap of a sixth and the dotted rhythm"). A lightweight language model turns that analysis into friendly practice advice.

## How it works

```
 image / PDF ──► OMR (Audiveris) ──► MusicXML ─┐
                                               ├──► music21 analysis ──► practice steps (JSON) ──► Qwen ──► explanations
 MusicXML / MIDI upload ───────────────────────┘                                    │
                                                                                     ▼
                                                     React frontend: rendered score with each step's measures highlighted
```

1. **OMR (optical music recognition).** Audiveris converts the uploaded image or PDF to MusicXML. Users can also upload MusicXML or MIDI directly (for example from MuseScore or IMSLP), which skips OMR entirely.
2. **Analysis (music21).** Ordinary, rule-based code splits the piece into phrases or groups of 2–4 measures, gives each group a difficulty score, and orders the practice steps.
3. **Explanation (Qwen).** The model receives only a short JSON summary of each step, never the raw MusicXML, and writes the practice advice.
4. **Frontend (React).** The user uploads music, sees the score drawn in the browser with the current step's measures highlighted, and reads the advice.

## Tech stack

| Component | Choice | Role |
|---|---|---|
| OMR | [Audiveris](https://github.com/Audiveris/audiveris), command line only | Image/PDF → MusicXML (`.mxl`) |
| Backend | Python + FastAPI | Upload API, runs the pipeline |
| Music analysis | [music21](https://web.mit.edu/music21/) | Parse MusicXML, segment, score difficulty |
| Language model | Qwen (small instruct model from Hugging Face) | Turns step summaries into explanations |
| Frontend | React | Upload, score display, step-by-step view |

## Architecture decisions

**Python backend.** Most ML and music libraries (music21, Hugging Face `transformers`) are Python-first, so the whole backend stays in one language.

**Audiveris for OMR, behind a thin wrapper.** Audiveris is open source and the most accurate free option for clean, printed scores. It is used only through its command line, and every Audiveris-specific detail lives in [`src/python/audCLI.py`](src/python/audCLI.py). Swapping it for another OMR tool means changing that one file. Possible replacements:
- [oemer](https://github.com/BreezeWhite/oemer) or [homr](https://github.com/liebharc/homr): Python, deep-learning based, installed with `pip`, and better with phone photos. Usually less accurate than Audiveris on clean PDFs.

**music21 does the analysis, the model only writes text.** Small models are unreliable at reading MusicXML directly: the files are long (thousands of tokens per page) and the model tends to invent notes or miscount measures. Doing the analysis in code means the steps are always correct, even when the model's wording is not. It also means a first version can run with no model at all, using template text.

Difficulty signals the analysis is meant to use:
- note range and large leaps
- rhythmic density and unusual rhythms (dots, ties, syncopation)
- accidentals, and key or time-signature changes
- chords versus single notes, and hand-position shifts

Planned ordering rules: hands separately before hands together, rhythm before pitch, and the hardest passages flagged early.

**Qwen as the model.** A small, open-source model from Hugging Face that can run locally. On a Mac, Ollama or MLX are easier ways to run it than raw `transformers`. It can be replaced by any other instruct model, because it only receives short JSON prompts.

**Accept MusicXML/MIDI, not just images.** OMR is the least reliable step, and its mistakes carry into everything after it. Accepting MusicXML lets the analysis and frontend be built and tested on clean input first.

**OMR runs as a background job.** Audiveris can take a minute or more per page, too long for a single HTTP request. The API should start a job and the frontend should poll for the result.

**Score rendering in the browser.** The frontend is meant to draw the MusicXML with [OpenSheetMusicDisplay](https://opensheetmusicdisplay.org/) or [Verovio](https://www.verovio.org/) so each step can highlight its measures. [Tone.js](https://tonejs.github.io/) can add playback later.

## Current state

Early stage. Built so far:

- [x] `src/python/audCLI.py`: runs Audiveris on one image/PDF and returns the exported `.mxl` files

Not started:

- [ ] music21 analysis: segmenting, difficulty scoring, step ordering
- [ ] FastAPI backend: upload endpoint, background jobs
- [ ] Qwen prompt and model loading
- [ ] React frontend
- [ ] Tests and sample scores

## Setup

### Audiveris

Install a release from <https://github.com/Audiveris/audiveris/releases>. You do not need to build it from source. `audCLI.py` looks for Audiveris in this order:

1. the `AUDIVERIS_CMD` environment variable
2. an `audiveris` command on your `PATH`
3. `/Applications/Audiveris.app/Contents/MacOS/Audiveris` (the default macOS install)

A local clone of the Audiveris source in `audiveris/` is ignored by git.

### Try the OMR step

```bash
python3 src/python/audCLI.py path/to/sheet.png ./output
```

The command prints the path of each exported `.mxl` file. To load one in Python:

```python
from music21 import converter
score = converter.parse("output/sheet.mxl")
score.show("text")
```

## Project layout

```
SimplySheet/
├── README.md
└── src/
    └── python/
        └── audCLI.py   # Audiveris wrapper (image/PDF → MusicXML)
```
