"""Everything that understands music. This is the only package that imports music21.

    piece.py       Piece: loads a score and answers questions about it
    playback.py    renders a piece (or part of one) to MIDI for the browser
    models.py      plain dataclasses that leave this package (JSON-friendly)

    segment.py     \\
    features.py     |  analysis pipeline: stubs for now, see each file
    difficulty.py   |
    planner.py     /
"""

from .models import HANDS, Hand, PieceSummary, Segment
from .piece import Piece
from .playback import to_midi_bytes

__all__ = ["Piece", "to_midi_bytes", "Segment", "PieceSummary", "Hand", "HANDS"]
