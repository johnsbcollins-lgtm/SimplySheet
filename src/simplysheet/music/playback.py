"""Render a piece, or part of one, to MIDI so the browser can play it.

Why MIDI?
---------
MIDI is a list of instructions ("press middle C at 1.5 s, velocity 80,
release at 2.0 s"), not recorded sound. That suits a practice app:

* It is tiny (a few KB), so it is quick to generate on every request.
* It keeps the separate notes, so the frontend can play them through any
  instrument sound and could later highlight each note as it plays.
* Changing speed is exact: rewrite the tempo, and no pitch shift or audio
  stretching artifacts.

The browser turns MIDI into sound with Tone.js and recorded piano samples
(see frontend/src/player.js).

Why generate MIDI on the backend instead of in the browser?
-----------------------------------------------------------
music21 already holds the score and knows what a "measure", a "hand" and
a "step" are. Generating the MIDI here means the sound for a practice step
always contains exactly the notes the analysis talked about, with one
implementation of hands, measure ranges and tempo instead of a second
copy in JavaScript.

How speed works
---------------
`Piece.excerpt()` returns a copy of the music with plain tempo markings at
every tempo change. Here we multiply each marking by `speed`: speed 0.5
turns "quarter = 100" into "quarter = 50", so every note lasts twice as
long and pitch is unchanged. Because the markings are scaled, not replaced,
a piece that speeds up or slows down partway through keeps that shape at
half speed.
"""

from __future__ import annotations

from music21 import midi, stream, tempo

from .models import Hand, Segment
from .piece import Piece

# Allowed speed multipliers. Below 0.25 notes drag so long that the music
# stops sounding like music. Above 2 is not useful for practice. The API
# rejects anything outside this range.
MIN_SPEED = 0.25
MAX_SPEED = 2.0


def to_midi_bytes(
    piece: Piece,
    hand: Hand = "both",
    speed: float = 1.0,
    start: int | None = None,
    end: int | None = None,
) -> bytes:
    """Return a standard MIDI file (as bytes) for some or all of a piece.

    Args:
        piece: the loaded piece.
        hand: "right", "left", "both" (both piano hands) or "all" (every
            part, including e.g. a vocal line).
        speed: tempo multiplier. 1.0 = as written, 0.5 = half speed.
        start, end: printed measure numbers, inclusive. Leave both None to
            play the whole piece. In that case repeats are taken as
            written, because that is how the piece "is supposed to sound".

    Raises:
        ValueError: bad hand, speed or measure range. The message is meant
            to be shown to the user, and the API returns it as a 400 error.
    """
    if not MIN_SPEED <= speed <= MAX_SPEED:
        raise ValueError(f"speed must be between {MIN_SPEED} and {MAX_SPEED}, got {speed}.")

    whole_piece = start is None and end is None
    excerpt = piece.excerpt(start=start, end=end, hand=hand, expand_repeats=whole_piece)

    scale_tempo(excerpt, speed)

    # `streamToMidiFile` converts every part into a MIDI track and gathers
    # tempo and time signatures into a separate "conductor" track. It edits
    # the stream it is given (it moves the tempo marks), which is fine
    # because `excerpt` is our private copy.
    midi_file = midi.translate.streamToMidiFile(excerpt)
    return midi_file.writestr()


def segment_to_midi(piece: Piece, segment: Segment, speed: float = 1.0) -> bytes:
    """Convenience for the future practice-step feature: MIDI for one Segment."""
    return to_midi_bytes(
        piece,
        hand=segment.hand,
        speed=speed,
        start=segment.start_measure,
        end=segment.end_measure,
    )


def scale_tempo(score: stream.Score, speed: float) -> None:
    """Multiply every tempo marking in `score` by `speed`, in place.

    We read `getQuarterBPM()` and write a fresh quarter-note marking rather
    than just changing `.number`. A marking might be "half note = 40", and
    halving its number while keeping the half-note referent would still be
    right, but normalizing to quarter notes means there is only one case to
    reason about. `Piece.excerpt()` already writes quarter-note markings, so
    this is belt and braces.
    """
    if speed == 1.0:
        return
    marks = list(score.recurse().getElementsByClass(tempo.MetronomeMark))
    for mark in marks:
        bpm = mark.getQuarterBPM()
        if bpm is None:
            continue
        site = mark.activeSite
        offset = mark.getOffsetBySite(site)
        site.remove(mark)
        site.insert(offset, tempo.MetronomeMark(number=bpm * speed))
