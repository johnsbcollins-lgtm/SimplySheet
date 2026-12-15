// All communication with the FastAPI backend goes through this file.
//
// Keeping fetch calls in one place means components never build URLs or
// read error formats themselves, and if an endpoint changes there is one
// file to update. Every URL is relative ("/api/..."): in development Vite
// forwards them to the backend (see vite.config.js), and in production the
// backend serves this app itself, so the same URLs work in both.

/**
 * Turn a failed response into an Error with the most useful message.
 * FastAPI reports errors as JSON `{"detail": "..."}`, and the backend writes
 * those messages to be shown to users, so prefer that text.
 */
async function errorFrom(response) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return new Error(body.detail);
  } catch {
    // Response was not JSON (e.g. the proxy could not reach the backend).
  }
  if (response.status === 502 || response.status === 504) {
    return new Error("Can't reach the SimplySheet server. Is the backend running on port 8000?");
  }
  return new Error(`Request failed (${response.status} ${response.statusText})`);
}

/** Server status, including whether Audiveris (image recognition) is installed. */
export async function getHealth() {
  const response = await fetch("/api/health");
  if (!response.ok) throw await errorFrom(response);
  return response.json();
}

/**
 * Upload a file. Resolves to the job object right away. Processing
 * continues on the server, so poll it with `pollScore`.
 */
export async function uploadScore(file) {
  // FormData encodes the file as multipart/form-data, the format HTML forms
  // use for file uploads. The field name "file" must match the parameter
  // name of `upload_score` in api/main.py.
  const form = new FormData();
  form.append("file", file);
  const response = await fetch("/api/scores", { method: "POST", body: form });
  if (!response.ok) throw await errorFrom(response);
  return response.json();
}

/** Current state of one job: status, stage, error, and summary once ready. */
export async function getScore(id) {
  const response = await fetch(`/api/scores/${id}`);
  if (!response.ok) throw await errorFrom(response);
  return response.json();
}

/**
 * Ask the server for a job every `intervalMs` until it is "ready" or
 * "failed". `onUpdate` is called with every response, so the UI can show
 * the current stage ("recognizing", "loading").
 *
 * Returns a function that cancels polling. React effects call it on cleanup
 * so a component that goes away stops polling.
 */
export function pollScore(id, onUpdate, onError, intervalMs = 1500) {
  let cancelled = false;
  let timer = null;

  async function tick() {
    try {
      const job = await getScore(id);
      if (cancelled) return;
      onUpdate(job);
      if (job.status === "processing") timer = setTimeout(tick, intervalMs);
    } catch (err) {
      if (!cancelled) onError(err);
    }
  }

  tick();
  return () => {
    cancelled = true;
    clearTimeout(timer);
  };
}

/**
 * Download MIDI for playback as raw bytes (an ArrayBuffer), which is what
 * @tonejs/midi parses.
 *
 * @param {string} id      job id
 * @param {object} options { hand: "both"|"right"|"left"|"all", speed: number,
 *                           start?: number, end?: number }
 */
export async function getMidi(id, { hand = "both", speed = 1, start, end } = {}) {
  // URLSearchParams handles encoding of the query string for us.
  const params = new URLSearchParams({ hand, speed: String(speed) });
  if (start != null && end != null) {
    params.set("start", String(start));
    params.set("end", String(end));
  }
  const response = await fetch(`/api/scores/${id}/midi?${params}`);
  if (!response.ok) throw await errorFrom(response);
  return response.arrayBuffer();
}

/** Link target for downloading the recognized MusicXML. */
export function musicXmlUrl(id) {
  return `/api/scores/${id}/musicxml`;
}
