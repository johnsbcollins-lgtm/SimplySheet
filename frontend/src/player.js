// Plays MIDI in the browser with a sampled piano, using Tone.js.
//
// How sound is made
// -----------------
// The backend sends MIDI: a list of notes with start times, lengths and
// loudness, but no audio. To hear it we need an instrument:
//
//   MIDI bytes --@tonejs/midi--> list of {note, time, duration, velocity}
//              --Tone.Part-----> schedules each note on Tone's clock
//              --Tone.Sampler--> plays a recording of a real piano at that pitch
//
// Tone.Sampler takes recordings of a few notes (here the free "Salamander
// Grand Piano", one sample every minor third) and repitches the nearest one
// for every other note. That sounds far more like a piano than a synthesizer
// and downloads only ~30 small files, once.
//
// Timing
// ------
// Everything is scheduled on Tone's Transport, a clock that runs on the
// Web Audio thread with sample-accurate timing. That is much steadier than
// JavaScript timers. The Transport also gives us a single way to stop all
// sound, and its `.seconds` gives the playback position for the progress bar.
//
// Tempo and half speed are already baked into the MIDI by the backend
// (music/playback.py). @tonejs/midi converts MIDI ticks to seconds using
// the file's own tempo events, so this file never deals with BPM.

import * as Tone from "tone";
import { Midi } from "@tonejs/midi";

// Recorded piano samples hosted by the Tone.js project. The keys are the
// notes each file contains. "Ds1" means D-sharp 1, because "#" is not
// allowed in the file names.
const SALAMANDER_BASE_URL = "https://tonejs.github.io/audio/salamander/";
const SALAMANDER_SAMPLES = {
  A0: "A0.mp3", C1: "C1.mp3", "D#1": "Ds1.mp3", "F#1": "Fs1.mp3",
  A1: "A1.mp3", C2: "C2.mp3", "D#2": "Ds2.mp3", "F#2": "Fs2.mp3",
  A2: "A2.mp3", C3: "C3.mp3", "D#3": "Ds3.mp3", "F#3": "Fs3.mp3",
  A3: "A3.mp3", C4: "C4.mp3", "D#4": "Ds4.mp3", "F#4": "Fs4.mp3",
  A4: "A4.mp3", C5: "C5.mp3", "D#5": "Ds5.mp3", "F#5": "Fs5.mp3",
  A5: "A5.mp3", C6: "C6.mp3", "D#6": "Ds6.mp3", "F#6": "Fs6.mp3",
  A6: "A6.mp3", C7: "C7.mp3", "D#7": "Ds7.mp3", "F#7": "Fs7.mp3",
  A7: "A7.mp3", C8: "C8.mp3",
};

// A short gap before the first note, so the first note is not cut off while
// the audio system wakes up.
const START_DELAY_SECONDS = 0.1;

// Module-level state: there is one speaker, so there is one player.
let pianoPromise = null; // resolves to the loaded Sampler, shared by all plays
let currentPart = null;  // the Tone.Part currently scheduled, if any
let endEventId = null;   // Transport event that fires when the piece ends

/**
 * Load the piano samples (once). Later calls reuse the same promise, so
 * pressing Play twice quickly does not download everything twice.
 */
export function loadPiano() {
  if (!pianoPromise) {
    pianoPromise = new Promise((resolve, reject) => {
      const sampler = new Tone.Sampler({
        urls: SALAMANDER_SAMPLES,
        baseUrl: SALAMANDER_BASE_URL,
        release: 1, // seconds of natural decay after a key is released
        onload: () => resolve(sampler),
        onerror: (err) => {
          pianoPromise = null; // allow a retry on the next Play
          reject(new Error(`Could not load piano sounds: ${err?.message ?? err}`));
        },
      }).toDestination(); // connect straight to the speakers
    });
  }
  return pianoPromise;
}

/**
 * Play a MIDI file from the start, replacing anything already playing.
 *
 * @param {ArrayBuffer} midiBytes  what api.getMidi() returned
 * @param {() => void}  onEnded    called once when the music finishes by itself
 *                                 (not when stop() is called)
 * @returns {Promise<number>} the length of the music in seconds
 */
export async function playMidi(midiBytes, onEnded) {
  // Browsers keep audio suspended until the user interacts with the page,
  // to stop sites from making noise on load. Tone.start() resumes it, and
  // must be called from inside a click handler (or code it awaits).
  await Tone.start();
  const piano = await loadPiano();

  stopPlayback();

  const midi = new Midi(midiBytes);

  // Flatten every track (one per hand or instrument) into one list of
  // events. Each event's `time` is in seconds from the start, already
  // adjusted for tempo by @tonejs/midi.
  const events = midi.tracks.flatMap((track) =>
    track.notes.map((n) => ({
      time: n.time,
      note: n.name,         // e.g. "C#4"
      duration: n.duration, // seconds
      velocity: n.velocity, // 0–1 loudness
    })),
  );

  const transport = Tone.getTransport();
  transport.cancel();     // clear anything still scheduled
  transport.seconds = 0;  // rewind the clock

  // Tone.Part calls our function for every event at the right moment.
  // `time` is the exact audio-clock time to start the note. Always pass it
  // through rather than "now", or timing would drift.
  currentPart = new Tone.Part((time, ev) => {
    piano.triggerAttackRelease(ev.note, ev.duration, time, ev.velocity);
  }, events).start(0);

  // Schedule the "finished" callback slightly after the last note ends, so
  // the final note can ring.
  //
  // We deliberately do NOT use Tone.Draw here (the usual Tone.js way to
  // sync UI with audio). Draw runs callbacks on requestAnimationFrame and
  // silently drops any that are more than 0.25 s late. Browsers pause
  // animation frames in background tabs, so a user who switched tabs while
  // listening would never get the "ended" signal and the button would stay
  // stuck on "Stop". Transport callbacks keep firing in background tabs.
  // setTimeout(0) moves our work just outside the Transport's own callback,
  // because stopping the Transport from inside its callback is not safe.
  const endTime = midi.duration + 0.5;
  endEventId = transport.scheduleOnce(() => {
    setTimeout(() => {
      stopPlayback();
      onEnded?.();
    }, 0);
  }, endTime);

  transport.start(`+${START_DELAY_SECONDS}`);
  return midi.duration;
}

/** Stop all sound immediately and clear the schedule. Safe to call anytime. */
export function stopPlayback() {
  const transport = Tone.getTransport();
  transport.stop();
  transport.cancel();
  if (endEventId !== null) {
    transport.clear(endEventId);
    endEventId = null;
  }
  if (currentPart) {
    currentPart.dispose(); // free the Part's scheduled events
    currentPart = null;
  }
  // Silence notes that are still ringing. Without this, a long chord would
  // keep sounding after pressing Stop.
  pianoPromise?.then((piano) => piano.releaseAll()).catch(() => {});
}

/** Seconds since playback started. For the progress bar. */
export function playbackPosition() {
  return Math.max(0, Tone.getTransport().seconds);
}
