"""FastAPI routes: the only way the frontend talks to the backend.

Endpoints
---------
GET  /api/health                  Is the server up? Is Audiveris installed?
POST /api/scores                  Upload an image/PDF/MusicXML/MIDI. Returns a job (202).
GET  /api/scores/{id}             Job status. Includes a summary of the piece once ready.
GET  /api/scores/{id}/midi        MIDI to play: ?hand=right|left|both|all&speed=0.5&start=1&end=4
GET  /api/scores/{id}/musicxml    The recognized MusicXML, to check OMR output in e.g. MuseScore

Design notes
------------
* Every route is thin: parse the request, call into `omr/` or `music/`,
  translate errors to HTTP status codes. No music logic lives here, so the
  same functions can be reused from a CLI, a notebook, or tests.
* `ValueError` from the music code means "the request asked for something
  impossible" (left hand of a one-part piece, measure 99 of 8, speed 5x).
  It becomes 400 Bad Request with the message, which is written to be shown
  to users.
* In development the React app runs on Vite's dev server (port 5173), which
  forwards `/api/*` here (see frontend/vite.config.js). The browser only
  ever talks to one origin, so no CORS setup is needed. If the frontend has
  been built (`npm run build`), this app also serves it at `/`, so a
  single `uvicorn` process runs everything.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from ..music.models import HANDS
from ..music.playback import MAX_SPEED, MIN_SPEED, to_midi_bytes
from ..omr import IMAGE_SUFFIXES, SCORE_SUFFIXES
from ..omr.audiveris import REPO_ROOT, audiveris_status
from .jobs import JobStore, ScoreJob

# Uploads bigger than this are refused. A 300-DPI scan of a few pages
# is a few MB, and MusicXML is smaller still, so 30 MB leaves room without
# letting one request fill the disk.
MAX_UPLOAD_BYTES = 30 * 1024 * 1024

# Where uploads and OMR output are stored. Overridable so tests (and a
# future deployment) can point it elsewhere. Ignored by git.
DEFAULT_DATA_DIR = Path(os.environ.get("SIMPLYSHEET_DATA_DIR", REPO_ROOT / "data"))

FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


def create_app(data_dir: Path = DEFAULT_DATA_DIR, run_inline: bool = False) -> FastAPI:
    """Build the FastAPI app.

    A factory function (instead of only a module-level `app`) lets tests
    create an app with a temporary data folder and synchronous processing.
    """
    app = FastAPI(title="SimplySheet", version="0.1.0")
    store = JobStore(Path(data_dir), run_inline=run_inline)

    def get_job_or_404(job_id: str) -> ScoreJob:
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="No upload with that id. The server may have restarted.")
        return job

    def get_ready_job(job_id: str) -> ScoreJob:
        job = get_job_or_404(job_id)
        if job.status == "processing":
            # 409 Conflict: the request is fine, the resource is not ready yet.
            raise HTTPException(status_code=409, detail="Still processing. Try again in a moment.")
        if job.status == "failed":
            raise HTTPException(status_code=409, detail=f"Processing failed: {job.error}")
        return job

    @app.get("/api/health")
    def health() -> dict:
        """Lets the frontend warn up front when image uploads cannot work."""
        return {
            "ok": True,
            "omr": audiveris_status(),
            "accepted_suffixes": sorted(IMAGE_SUFFIXES | SCORE_SUFFIXES),
            "hands": list(HANDS),
            "speed_range": [MIN_SPEED, MAX_SPEED],
        }

    @app.post("/api/scores", status_code=202)
    async def upload_score(file: UploadFile) -> dict:
        """Save the upload, start processing it, and return the job right away.

        202 Accepted means "got it, still working on it". The client
        polls the job URL until status is "ready" or "failed".
        """
        filename = file.filename or "upload"
        suffix = Path(filename).suffix.lower()
        if suffix not in IMAGE_SUFFIXES | SCORE_SUFFIXES:
            allowed = ", ".join(sorted(IMAGE_SUFFIXES | SCORE_SUFFIXES))
            raise HTTPException(status_code=400, detail=f"Unsupported file type '{suffix}'. Use one of: {allowed}")

        job = store.new_job(filename, suffix)

        # Copy in 1 MB chunks rather than `await file.read()` all at once, so
        # an oversized upload is caught without holding it all in memory.
        size = 0
        with open(job.upload_path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    out.close()
                    job.upload_path.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail="File is larger than 30 MB.")
                out.write(chunk)

        store.submit(job)
        return job.to_json()

    @app.get("/api/scores/{job_id}")
    def get_score(job_id: str) -> dict:
        return get_job_or_404(job_id).to_json()

    @app.get("/api/scores/{job_id}/midi")
    def get_midi(
        job_id: str,
        hand: str = Query("both", description="right, left, both, or all"),
        speed: float = Query(1.0, description=f"tempo multiplier, {MIN_SPEED}–{MAX_SPEED}"),
        start: int | None = Query(None, description="first measure (printed number), inclusive"),
        end: int | None = Query(None, description="last measure (printed number), inclusive"),
    ) -> Response:
        """Render MIDI on demand.

        Generating MIDI takes well under a second for typical pieces, so
        nothing is cached yet. If long pieces make this slow, cache on
        (job_id, hand, speed, start, end) with `functools.lru_cache`.
        """
        job = get_ready_job(job_id)
        if hand not in HANDS:
            raise HTTPException(status_code=400, detail=f"hand must be one of {', '.join(HANDS)}.")
        if (start is None) != (end is None):
            raise HTTPException(status_code=400, detail="Give both start and end, or neither.")
        try:
            data = to_midi_bytes(job.piece, hand=hand, speed=speed, start=start, end=end)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return Response(
            content=data,
            media_type="audio/midi",
            # Tell the browser it may reuse this response. Same id and
            # parameters always give the same MIDI.
            headers={"Cache-Control": "private, max-age=3600"},
        )

    @app.get("/api/scores/{job_id}/musicxml")
    def get_musicxml(job_id: str) -> FileResponse:
        """Download what OMR produced. Open it in MuseScore to see exactly
        what Audiveris recognized, which is the first thing to check when
        playback sounds wrong."""
        job = get_ready_job(job_id)
        download_name = f"{Path(job.filename).stem}{job.musicxml_path.suffix}"
        return FileResponse(job.musicxml_path, filename=download_name)

    # Serve the built frontend, if there is one. Mounted last so the /api
    # routes above take priority. `html=True` serves index.html for "/".
    if FRONTEND_DIST.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")

    return app


# The app uvicorn runs: `uvicorn simplysheet.api.main:app`
app = create_app()
