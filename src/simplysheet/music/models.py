"""Plain data types shared across the app.

These dataclasses are the *only* things that leave the `music` package.
Nothing in this file imports music21, on purpose:

* FastAPI can turn them into JSON directly (`dataclasses.asdict`), so the
  React frontend receives exactly these fields.
* The Qwen prompt code (`explain/`) can be written and tested without
  parsing any music.
* If music21 is ever swapped for something else, these types and everything
  that depends on them stay the same.

Some of these types (`Features`, `Difficulty`, `Step`) are only defined for
now. The modules that produce them (`features.py`, `difficulty.py`,
`planner.py`) are stubs. They are written out here so the shape of the
data is settled early and the stubs have something concrete to return.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# Which notes to play or analyze.
#   "right" / "left": one hand of a piano part (upper / lower staff).
#   "both":           both hands of the piano part together.
#   "all":            every part in the score. Differs from "both" only when
#                     the score has other instruments too (e.g. a singer
#                     plus piano accompaniment).
Hand = Literal["right", "left", "both", "all"]
HANDS: tuple[Hand, ...] = ("right", "left", "both", "all")


@dataclass(frozen=True)
class Segment:
    """A range of measures, optionally for one hand: the unit of practice.

    `frozen=True` makes segments immutable and hashable, so they can be used
    as dict keys (for example to cache the MIDI rendered for each segment).

    Measure numbers are the numbers printed in the score, not list indexes.
    A pickup (anacrusis) measure is usually numbered 0.
    """

    start_measure: int
    end_measure: int
    hand: Hand = "both"

    def __post_init__(self) -> None:
        # Catch reversed ranges early. A segment from 8 to 5 is almost
        # always a bug in the caller, not something to quietly swap.
        if self.end_measure < self.start_measure:
            raise ValueError(
                f"end_measure ({self.end_measure}) is before start_measure ({self.start_measure})"
            )


@dataclass
class PieceSummary:
    """What the frontend shows about a piece right after it is loaded."""

    title: str | None
    composer: str | None
    key: str | None              # e.g. "B- major" (music21 writes flats as "-")
    time_signature: str | None   # e.g. "4/4"
    tempo_bpm: float             # quarter notes per minute at the start
    first_measure: int
    last_measure: int
    measure_count: int
    part_names: list[str]        # every part, e.g. ["Voice", "Piano", "Piano"]
    hands: list[Hand]            # which Hand values make sense for this piece
    hands_are_guess: bool        # True when no piano grand staff was found
    duration_seconds: float      # length when played straight through at speed 1


# ---------------------------------------------------------------------------
# Analysis types: defined now, produced later (see the stub modules)
# ---------------------------------------------------------------------------

@dataclass
class Features:
    """Measurable things that make a segment hard. Filled by features.py."""

    pitch_range: int = 0            # semitones from lowest to highest note
    largest_leap: int = 0           # biggest jump between consecutive notes, in semitones
    notes_per_beat: float = 0.0     # rhythmic density
    accidental_count: int = 0       # sharps/flats/naturals not in the key signature
    has_chords: bool = False        # several notes struck at once
    has_dotted_or_tied: bool = False


@dataclass
class Difficulty:
    """A score for one segment plus the reasons behind it.

    The `reasons` list is what gets sent to the language model, so each
    reason should be a short, human-readable phrase ("leap of a sixth").
    """

    score: float = 0.0                          # 0 = trivial, 10 = very hard
    reasons: list[str] = field(default_factory=list)


@dataclass
class Step:
    """One entry in the practice plan the user works through, in order."""

    order: int
    segment: Segment
    difficulty: Difficulty
    explanation: str | None = None  # written later by explain/qwen.py
