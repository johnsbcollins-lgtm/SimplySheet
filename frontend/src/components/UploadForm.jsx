// File picker with drag-and-drop. Hands the chosen File to `onFile` and
// does nothing else: uploading and error handling live in App.jsx, so this
// component stays purely about choosing a file.
import { useRef, useState } from "react";

// What the <input> shows in the system file dialog. Mirrors
// IMAGE_SUFFIXES + SCORE_SUFFIXES in src/simplysheet/omr/ingest.py. The
// server checks again, so this is only a convenience filter.
const ACCEPT = ".png,.jpg,.jpeg,.tif,.tiff,.pdf,.mxl,.musicxml,.xml,.mid,.midi";

export default function UploadForm({ onFile, disabled, omrAvailable }) {
  // `dragging` only changes the look of the drop zone while a file is held
  // over it.
  const [dragging, setDragging] = useState(false);
  // A ref to the hidden <input type="file">, so it can be reset after each
  // pick. Otherwise choosing the same file twice in a row would not fire
  // onChange.
  const inputRef = useRef(null);

  function handleFiles(fileList) {
    const file = fileList?.[0];
    if (file && !disabled) onFile(file);
    if (inputRef.current) inputRef.current.value = "";
  }

  return (
    <section className="card">
      <h2>1. Upload sheet music</h2>

      {/* A <label> wrapping the input makes the whole box clickable and
          keyboard-accessible, without any JavaScript click forwarding. */}
      <label
        className={`dropzone${dragging ? " dropzone--active" : ""}${disabled ? " dropzone--disabled" : ""}`}
        // preventDefault on dragover is what tells the browser "dropping
        // here is allowed". Without it, dropping a file opens it in the tab.
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          disabled={disabled}
          onChange={(e) => handleFiles(e.target.files)}
          className="visually-hidden"
        />
        <span className="dropzone__title">Drop a file here, or click to choose one</span>
        <span className="dropzone__hint">
          A photo, scan or PDF of printed sheet music (PNG, JPG, TIFF, PDF),
          or a MusicXML / MIDI file
        </span>
      </label>

      {/* Warn before the user waits on an image that cannot be read. */}
      {omrAvailable === false && (
        <p className="notice notice--warn">
          Audiveris isn't installed on the server, so images and PDFs can't be
          read yet. MusicXML and MIDI uploads still work. See the README for
          setup.
        </p>
      )}
      <p className="muted small">
        Tip: flat, well-lit scans read best. Image recognition takes about
        30–60 seconds per page.
      </p>
    </section>
  );
}
