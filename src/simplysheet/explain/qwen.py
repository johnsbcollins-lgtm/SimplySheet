"""Write practice advice for a Step using Qwen. (Stub: not implemented yet.)

What the model is (and is not) responsible for
----------------------------------------------
The model *only writes words*. It never sees MusicXML and never decides
which measures are hard. Small models (1–7B parameters) are unreliable at
reading raw MusicXML: a single page is thousands of tokens of nested XML,
and the model tends to invent notes or miscount measures. Instead, the
music21 analysis produces facts, and the model phrases them.

Example input built from a `Step`:

    {"measures": "5-8", "hand": "right", "difficulty": 6.5,
     "reasons": ["leap of a sixth", "dotted rhythm"], "key": "G major"}

Example output:

    "Measures 5–8, right hand: the jump up to the high E is a sixth. Find
     it slowly a few times on its own first. Then clap the dotted rhythm
     before adding the notes back."

Because the facts come from code, a wrong word from the model is a style
problem, not a wrong answer. And without a model at all, a template
("Measures {measures}, {hand} hand: watch for {reasons}") is a perfectly
good first version.

Running Qwen locally
--------------------
Options, easiest first on a Mac:

* Ollama (`ollama run qwen2.5:3b`) and call its local HTTP API.
* MLX (`mlx-lm`), Apple's framework, fast on Apple silicon.
* Hugging Face `transformers` with `Qwen/Qwen2.5-1.5B-Instruct`: the most
  portable option, but the slowest on CPU.

Whichever is used should sit behind the single `explain()` function below,
so it can be swapped (or replaced by a template) freely.
"""

from __future__ import annotations

from ..music.models import Step


def explain(step: Step, key: str | None = None) -> str:
    """Return a short, friendly practice tip for one step. (TODO)"""
    raise NotImplementedError("Model-written explanations are not built yet; see this module's docstring.")
