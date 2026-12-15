// Top-level component: owns the upload/processing flow and decides which
// screen to show.
//
//   no job yet           -> UploadForm
//   job "processing"     -> progress message (polls the server)
//   job "failed"         -> error + UploadForm to try again
//   job "ready"          -> PieceInfo + PlayerControls
//
// The job object comes straight from the backend (ScoreJob.to_json() in
// src/simplysheet/api/jobs.py), so the screens always reflect what the
// server knows, not a separate copy kept in the browser.
import { useEffect, useState } from "react";
import { getHealth, pollScore, uploadScore } from "./api.js";
import UploadForm from "./components/UploadForm.jsx";
import PieceInfo from "./components/PieceInfo.jsx";
import PlayerControls from "./components/PlayerControls.jsx";

// What to tell the user during each backend processing stage.
const STAGE_TEXT = {
  queued: "Waiting for the previous upload to finish…",
  recognizing: "Reading the sheet music (this takes 30–60 seconds per page)…",
  loading: "Loading the music…",
};

export default function App() {
  const [health, setHealth] = useState(null); // /api/health response
  const [job, setJob] = useState(null);       // current upload's job
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState(null);

  // Ask the server once, on first load, whether image recognition works,
  // so the upload form can warn before the user waits for nothing.
  useEffect(() => {
    getHealth().then(setHealth).catch((err) => setError(err.message));
  }, []);

  // Poll whenever there is a job still processing. The effect depends on
  // the job *id* and status, so it restarts for a new upload and stops once
  // the job is finished. The returned cancel function runs on cleanup.
  const jobId = job?.id;
  const processing = job?.status === "processing";
  useEffect(() => {
    if (!jobId || !processing) return undefined;
    // If polling itself fails (server restarted and forgot the job, or is
    // down), mark the job failed. Just showing an error would leave the
    // spinner and the disabled upload form stuck forever.
    const markFailed = (err) =>
      setJob((current) => current && { ...current, status: "failed", error: err.message });
    return pollScore(jobId, setJob, markFailed);
  }, [jobId, processing]);

  async function handleFile(file) {
    setError(null);
    setJob(null);
    setUploading(true);
    try {
      setJob(await uploadScore(file));
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  }

  const ready = job?.status === "ready";

  return (
    <div className="page">
      <header className="masthead">
        <h1>SimplySheet</h1>
        <p className="muted">
          Upload sheet music, then hear it one hand at a time, or slowed down.
        </p>
      </header>

      {!ready && (
        <UploadForm
          onFile={handleFile}
          disabled={uploading || processing}
          omrAvailable={health ? health.omr.available : undefined}
        />
      )}

      {(uploading || processing) && (
        <p className="notice" role="status">
          <span className="spinner" aria-hidden="true" />{" "}
          {uploading ? "Uploading…" : STAGE_TEXT[job.stage] ?? "Working…"}
        </p>
      )}

      {job?.status === "failed" && (
        <p className="notice notice--error">
          Couldn't read <strong>{job.filename}</strong>: {job.error}
        </p>
      )}
      {error && <p className="notice notice--error">{error}</p>}

      {ready && (
        <>
          <PieceInfo job={job} />
          {/* key={job.id} gives each upload a fresh player, resetting hand,
              speed and progress instead of carrying them over. */}
          <PlayerControls key={job.id} job={job} />
          <button type="button" className="link-button" onClick={() => setJob(null)}>
            ← Upload a different piece
          </button>
        </>
      )}
    </div>
  );
}
