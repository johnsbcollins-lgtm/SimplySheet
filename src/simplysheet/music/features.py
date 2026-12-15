"""Measure what makes a segment hard to play. (Stub: not implemented yet.)

Goal
----
`extract_features(piece, segment)` returns a `Features` dataclass of plain
numbers. No judgment happens here: deciding what is "hard" is
`difficulty.py`'s job. Keeping the measuring separate from the judging means
the scoring formula can change without touching this code.

How each feature will be computed (music21 calls in brackets)
-------------------------------------------------------------
Get the notes with `piece.excerpt(start, end, hand).recurse().notes`. That
yields both `Note` and `Chord` objects. For a chord, use its top note for
melody features and all of `chord.pitches` for range.

* pitch_range: highest minus lowest `pitch.ps`. `ps` ("pitch space") is a
  number where middle C = 60 and each semitone is 1, so subtraction gives
  semitones directly.
* largest_leap: the biggest absolute `ps` difference between consecutive
  notes. `interval.Interval(a, b).niceName` turns it into words for the
  reasons list ("Major Sixth").
* notes_per_beat: note count divided by the segment's length in beats (sum
  of measure `quarterLength`, divided by the beat length from the time
  signature).
* accidental_count: notes whose `pitch.accidental` is set and
  `displayStatus` is True, i.e. printed sharps, flats and naturals that are
  not covered by the key signature.
* has_chords: any `chord.Chord` in the notes.
* has_dotted_or_tied: any `n.duration.dots > 0` or `n.tie is not None`.
"""

from __future__ import annotations

from .models import Features, Segment
from .piece import Piece


def extract_features(piece: Piece, seg: Segment) -> Features:
    """Measure the difficulty-related features of one segment. (TODO)"""
    raise NotImplementedError("Feature extraction is not built yet; see this module's docstring.")
