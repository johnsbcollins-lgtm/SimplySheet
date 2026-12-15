"""Background processing of uploads.

Why uploads are processed in the background
-------------------------------------------
Recognizing one page with Audiveris takes 20–60 seconds, sometimes several
minutes. Holding an HTTP request open that long is fragile: browsers,
proxies and phones on flaky connections give up. So the upload endpoint
answers right away with a job id, the work happens on a background thread,
and the frontend polls `GET /api/scores/{id}` every couple of seconds until
the status is "ready" or "failed". This pattern is often called
"202 Accepted + polling".

Why a thread pool with ONE worker
---------------------------------
Audiveris is a Java program that uses a lot of memory (often 1–2 GB) and
already uses several CPU cores by itself. Running two at once on a laptop
mostly makes both slower and risks running out of memory. One worker means
uploads queue up and run one after another.

Why everything lives in memory
------------------------------
This is a single-user development setup. A dict guarded by a lock is the
simplest thing that works. Restarting the server forgets jobs, but the
uploaded files stay on disk under `data/`. When this needs to serve
several users, swap `JobStore` for a real queue (e.g. Redis + RQ, or
Celery) and a database. Only this file would change.
"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from ..music.piece import Piece
from ..omr import IMAGE_SUFFIXES, to_musicxml

Status = Literal["processing", "ready", "failed"]
# A finer-grained label for the UI while status is "processing".
Stage = Literal["queued", "recognizing", "loading", "done"]


@dataclass
class ScoreJob:
    """One upload and everything we learn about it."""

    id: str
    filename: str                 # original name, shown in the UI
    upload_path: Path             # where the uploaded bytes were saved
    work_dir: Path                # folder for everything about this upload
    status: Status = "processing"
    stage: Stage = "queued"
    error: str | None = None      # user-facing message when status == "failed"
    used_omr: bool = False        # True if the upload was an image or PDF
    musicxml_path: Path | None = None
    # The parsed piece. Kept in memory so every playback request reuses it
    # instead of re-parsing the file (which takes about a second).
    # Excluded from JSON.
    piece: Piece | None = field(default=None, repr=False)

    def to_json(self) -> dict:
        """The public view of the job, as sent to the frontend."""
        summary = asdict(self.piece.summary()) if self.piece else None
        if summary and not summary["title"]:
            # OMR rarely recovers the title (it needs OCR language data),
            # so fall back to the uploaded file's name.
            summary["title"] = Path(self.filename).stem
        return {
            "id": self.id,
            "filename": self.filename,
            "status": self.status,
            "stage": self.stage,
            "error": self.error,
            "used_omr": self.used_omr,
            "summary": summary,
        }


class JobStore:
    """Creates jobs, runs them in the background, and looks them up by id."""

    def __init__(self, data_dir: Path, run_inline: bool = False):
        """
        Args:
            data_dir: root folder for uploads. Each job gets `data_dir/<id>/`.
            run_inline: process uploads synchronously, inside `submit()`.
                Only for tests, which want a finished job immediately and
                no threads.
        """
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, ScoreJob] = {}
        # The background thread writes to jobs while request handlers read
        # them, so every access goes through this lock.
        self._lock = threading.Lock()
        self._run_inline = run_inline
        self._executor = None if run_inline else ThreadPoolExecutor(max_workers=1, thread_name_prefix="omr")

    def new_job(self, filename: str, suffix: str) -> ScoreJob:
        """Reserve an id and a folder for an upload that is about to be saved.

        The file is stored as `upload<suffix>` rather than under the user's
        file name: user-supplied names can contain path separators ("../")
        or odd characters, and we never want those touching the filesystem.
        """
        job_id = uuid.uuid4().hex[:12]  # short, unguessable enough for a dev server
        work_dir = self.data_dir / job_id
        work_dir.mkdir(parents=True)
        job = ScoreJob(
            id=job_id,
            filename=filename,
            upload_path=work_dir / f"upload{suffix}",
            work_dir=work_dir,
            used_omr=suffix in IMAGE_SUFFIXES,
        )
        with self._lock:
            self._jobs[job_id] = job
        return job

    def submit(self, job: ScoreJob) -> None:
        """Start processing a job whose upload has been saved to disk."""
        if self._run_inline:
            self._process(job)
        else:
            self._executor.submit(self._process, job)

    def get(self, job_id: str) -> ScoreJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def _update(self, job: ScoreJob, **changes) -> None:
        """Change job fields under the lock, so readers never see half an update."""
        with self._lock:
            for name, value in changes.items():
                setattr(job, name, value)

    def _process(self, job: ScoreJob) -> None:
        """Upload -> MusicXML -> Piece. Runs on the background thread.

        Any exception is caught and stored on the job as a readable message.
        An exception escaping here would vanish silently inside the thread
        pool, and the job would show "processing" forever.
        """
        try:
            self._update(job, stage="recognizing" if job.used_omr else "loading")
            musicxml = to_musicxml(job.upload_path, job.work_dir)

            self._update(job, stage="loading", musicxml_path=musicxml)
            piece = Piece.load(musicxml)

            # Build the summary once now. If the file parses but is missing
            # something the summary needs, it is better to fail here, with a
            # message, than on the first playback request.
            piece.summary()

            self._update(job, piece=piece, status="ready", stage="done")
        except Exception as exc:  # noqa: BLE001: report everything to the user
            self._update(job, status="failed", stage="done", error=str(exc) or type(exc).__name__)
