// Playback controls: choose hand(s) and speed, then Play / Stop, with a
// progress bar.
//
// The component fetches MIDI from the backend for the current hand and
// speed, and hands it to player.js to make sound. Changing a setting while
// music is playing restarts playback with the new setting, so a learner can
// switch between "right hand" and "both hands" without pressing Stop.
import { useEffect, useRef, useState } from "react";
import { getMidi } from "../api.js";
import { playMidi, playbackPosition, stopPlayback } from "../player.js";

// Button labels for each hand value the backend understands
// (models.Hand). Listed in the order they appear on screen.
const HAND_LABELS = {
  both: "Both hands",
  right: "Right hand",
  left: "Left hand",
  all: "Full score",
};

const SPEEDS = [
  { value: 1, label: "Normal speed" },
  { value: 0.5, label: "Half speed" },
];

export default function PlayerControls({ job }) {
  const available = job.summary.hands; // e.g. ["right", "left", "both", "all"]

  const [hand, setHand] = useState(available.includes("both") ? "both" : "right");
  const [speed, setSpeed] = useState(1);
  // "idle" -> "loading" (fetching MIDI / piano samples) -> "playing" -> "idle"
  const [status, setStatus] = useState("idle");
  const [error, setError] = useState(null);
  const [duration, setDuration] = useState(0);
  const [position, setPosition] = useState(0);

  // Each press of Play gets a number. If the user presses Play again (or
  // changes hand) while an earlier request is still downloading, the
  // earlier one sees a newer number when it finishes and does nothing, so
  // two pieces never play at once.
  const playRequest = useRef(0);

  async function start(nextHand = hand, nextSpeed = speed) {
    const request = ++playRequest.current;
    setError(null);
    setStatus("loading");
    try {
      const midi = await getMidi(job.id, { hand: nextHand, speed: nextSpeed });
      if (request !== playRequest.current) return; // superseded
      const seconds = await playMidi(midi, () => {
        // Called by player.js when the music reaches the end by itself.
        if (request === playRequest.current) setStatus("idle");
      });
      if (request !== playRequest.current) return;
      setDuration(seconds);
      setStatus("playing");
    } catch (err) {
      if (request !== playRequest.current) return;
      setError(err.message);
      setStatus("idle");
    }
  }

  function stop() {
    playRequest.current++; // cancel any start() still in flight
    stopPlayback();
    setStatus("idle");
    setPosition(0);
  }

  // Changing a setting while playing restarts with the new setting. When
  // idle it just remembers the choice for the next Play.
  function chooseHand(value) {
    setHand(value);
    if (status !== "idle") start(value, speed);
  }
  function chooseSpeed(value) {
    setSpeed(value);
    if (status !== "idle") start(hand, value);
  }

  // While playing, read the clock about 60 times a second for the progress
  // bar. requestAnimationFrame matches the screen refresh, which is
  // smoother and cheaper than setInterval. The cleanup cancels the loop
  // when playback stops or the component goes away.
  useEffect(() => {
    if (status !== "playing") return undefined;
    let frame;
    const tick = () => {
      setPosition(playbackPosition());
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [status]);

  // Stop the music if this component disappears (e.g. "Upload another").
  useEffect(() => () => stopPlayback(), []);

  const progress = duration > 0 ? Math.min(100, (position / duration) * 100) : 0;

  return (
    <section className="card">
      <h2>2. Listen</h2>

      <fieldset className="choice">
        <legend>Which part</legend>
        {Object.entries(HAND_LABELS)
          .filter(([value]) => available.includes(value))
          .map(([value, label]) => (
            <button
              key={value}
              type="button"
              className={`choice__option${hand === value ? " choice__option--on" : ""}`}
              aria-pressed={hand === value}
              onClick={() => chooseHand(value)}
            >
              {label}
            </button>
          ))}
      </fieldset>

      {/* The backend falls back to "top part = right hand, bottom part =
          left hand" when it finds no piano grand staff (e.g. MIDI input).
          Say so instead of presenting a guess as fact. */}
      {job.summary.hands_are_guess && (
        <p className="muted small">
          No piano part was found, so the top part is treated as the right hand
          {available.includes("left") ? " and the bottom part as the left hand" : ""}.
        </p>
      )}

      <fieldset className="choice">
        <legend>Speed</legend>
        {SPEEDS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            className={`choice__option${speed === value ? " choice__option--on" : ""}`}
            aria-pressed={speed === value}
            onClick={() => chooseSpeed(value)}
          >
            {label}
          </button>
        ))}
      </fieldset>

      <div className="transport">
        {status === "idle" ? (
          <button type="button" className="primary" onClick={() => start()}>
            ▶ Play
          </button>
        ) : (
          <button type="button" className="primary" onClick={stop}>
            ■ Stop
          </button>
        )}
        <div
          className="progress"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(progress)}
        >
          <div className="progress__fill" style={{ width: `${progress}%` }} />
        </div>
        <span className="muted small transport__time">
          {status === "loading"
            ? "Loading…"
            : `${Math.floor(position)}s / ${Math.round(duration)}s`}
        </span>
      </div>

      {error && <p className="notice notice--error">{error}</p>}
    </section>
  );
}
