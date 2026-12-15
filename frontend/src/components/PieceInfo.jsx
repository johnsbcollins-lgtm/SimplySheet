// Read-only facts about the loaded piece, from the backend's PieceSummary
// (src/simplysheet/music/models.py). Every field may be missing for
// OMR output, so each row hides itself when it has no value.
import { musicXmlUrl } from "../api.js";

/** 75.4 -> "1:15". Durations come from the server in seconds. */
function formatDuration(seconds) {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export default function PieceInfo({ job }) {
  const s = job.summary;

  // [label, value] pairs. Rows with an empty value are skipped below.
  const rows = [
    ["Composer", s.composer],
    ["Key", s.key],
    ["Time signature", s.time_signature],
    ["Tempo", s.tempo_bpm ? `${Math.round(s.tempo_bpm)} beats per minute` : null],
    [
      "Measures",
      s.measure_count
        ? `${s.measure_count} (bars ${s.first_measure}–${s.last_measure})`
        : null,
    ],
    ["Parts", s.part_names?.join(", ")],
    ["Length", s.duration_seconds ? formatDuration(s.duration_seconds) : null],
  ];

  return (
    <section className="card">
      <h2>{s.title}</h2>
      <dl className="facts">
        {rows
          .filter(([, value]) => value)
          .map(([label, value]) => (
            <div key={label} className="facts__row">
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>

      {/* Image recognition makes mistakes. Downloading the MusicXML and
          opening it in MuseScore shows exactly what was recognized. */}
      {job.used_omr && (
        <p className="muted small">
          Read from an image, so some notes may be wrong.{" "}
          <a href={musicXmlUrl(job.id)}>Download the recognized MusicXML</a> to
          check it in MuseScore.
        </p>
      )}
    </section>
  );
}
