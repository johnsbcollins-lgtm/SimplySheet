"""Turn measured features into a difficulty score with reasons. (Stub.)

Goal
----
`rate(features)` returns `Difficulty(score, reasons)`:

* `score`: a number from 0 (trivial) to 10 (very hard), used to order and
  flag practice steps.
* `reasons`: short phrases explaining the score ("leap of a sixth",
  "dotted rhythm", "three accidentals"). These are what the language model
  receives, so they must be accurate and readable on their own.

Planned approach
----------------
Start with a hand-tuned weighted sum: each feature contributes points
above a threshold. For example, a leap over 7 semitones (a fifth) adds
points, scaled by how far over it is. Each contribution that fires also adds
its reason. Tune the weights by hand on a few pieces of known difficulty.

Because this is one pure function from `Features` to `Difficulty`, it can
later be replaced by a trained model (e.g. fit on graded exam pieces)
without changing anything that calls it.
"""

from __future__ import annotations

from .models import Difficulty, Features


def rate(features: Features) -> Difficulty:
    """Score a segment's features from 0–10 and explain why. (TODO)"""
    raise NotImplementedError("Difficulty scoring is not built yet; see this module's docstring.")
