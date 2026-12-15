"""Split a piece into practice-sized chunks. (Stub: not implemented yet.)

Goal
----
Return a list of `Segment`s that together cover the whole piece, each small
enough to learn in one sitting: usually a musical phrase, typically 2–4
measures.

Planned approach
----------------
1. **Phrase boundaries first.** Good places to cut a phrase:
   * a rest, or a long note, in the melody (the "breath" at the end of a phrase)
   * a cadence: the harmony settles on the home chord (music21's
     `roman.romanNumeralFromChord` on `score.chordify()` can find V–I)
   * a double barline, repeat sign, or a change of key or time signature
2. **Fallback to fixed-size groups.** If no boundaries are found, or a phrase
   is longer than ~8 measures, cut into groups of 4 measures (2 in fast or
   dense passages).
3. **A pickup measure joins the first segment.** A measure numbered 0 is
   never a segment on its own.

Every function here should take a `Piece` and return plain data from
`models.py`, so it can be tested with tiny `tinyNotation` scores, e.g.:

    Piece(converter.parse("tinyNotation: 4/4 c4 d e f g2 r2 a4 b c' d'"))
"""

from __future__ import annotations

from .models import Segment
from .piece import Piece


def segment(piece: Piece, max_measures: int = 4) -> list[Segment]:
    """Split `piece` into consecutive Segments of at most `max_measures`. (TODO)"""
    raise NotImplementedError("Segmentation is the next piece of work; see this module's docstring.")
