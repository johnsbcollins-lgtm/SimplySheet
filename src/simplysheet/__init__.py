"""SimplySheet: turn sheet music into easy-to-learn practice steps.

Package map (data flows top to bottom):

    omr/      Image or PDF  ->  MusicXML file      (Audiveris, run as a subprocess)
    music/    MusicXML      ->  analysis, MIDI     (music21; the only code that imports it)
    explain/  analysis      ->  friendly text      (Qwen; not built yet)
    api/      HTTP layer that strings the above together for the React frontend

Rule of thumb for this codebase: music21 objects never leave `music/`.
Everything that crosses into `api/` or `explain/` is one of the plain
dataclasses in `music/models.py`, which convert straight to JSON.
"""
