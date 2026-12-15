"""Order rated segments into a practice plan. (Stub: not implemented yet.)

Goal
----
`build_plan(...)` returns the ordered list of `Step`s a learner works
through. This is where teaching rules live, separate from both measuring
(`features.py`) and scoring (`difficulty.py`).

Planned rules, roughly in priority order
----------------------------------------
1. **Hands separately, then together.** Each segment first appears as a
   right-hand step and a left-hand step, then as a "both" step.
2. **Hardest passages early.** Segments rated well above the piece's
   average are moved near the start, so they get the most repetitions
   overall, instead of being met for the first time at the end.
3. **Rhythm before pitch for rhythmic trouble.** If a segment's reasons
   are mainly rhythmic (dotted, tied, syncopated), add a note to clap or
   tap the rhythm first. The playback endpoint can play that segment at
   half speed for this.
4. **Stitch at the end.** After learning neighboring segments, add a step
   that joins them (e.g. measures 1–8) so the seams get practiced too.
"""

from __future__ import annotations

from .models import Difficulty, Segment, Step


def build_plan(rated: list[tuple[Segment, Difficulty]]) -> list[Step]:
    """Turn (segment, difficulty) pairs into ordered practice Steps. (TODO)"""
    raise NotImplementedError("Practice planning is not built yet; see this module's docstring.")
