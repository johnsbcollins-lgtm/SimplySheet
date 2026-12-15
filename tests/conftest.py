"""Shared test fixtures: small scores built in code, written to real files.

Why build scores in code instead of checking in sample files?
-------------------------------------------------------------
Each fixture spells out exactly the musical situation a test cares about
(a tempo mark only on the top staff, a repeat sign, a voice part above the
piano). A reader can see the input next to the assertion. The scores are
written to MusicXML and parsed back, so tests exercise the same file-reading
path as real uploads (including how music21 turns a piano into two
PartStaff objects).
"""

from __future__ import annotations

import io
import os
import stat
from pathlib import Path

import mido
import pytest
from music21 import bar, clef, key, layout, meter, note, stream, tempo

# Notes per measure for the fixtures: 4 quarter notes in 4/4.
BEATS = 4


def _measures(pitches: list[str], count: int, first_extras=()) -> list[stream.Measure]:
    """`count` measures of 4/4, each holding the same 4 quarter notes."""
    out = []
    for number in range(1, count + 1):
        m = stream.Measure(number=number)
        if number == 1:
            for extra in first_extras:
                m.insert(0, extra)
        for p in pitches:
            m.append(note.Note(p, quarterLength=1))
        out.append(m)
    return out


def build_piano_score(
    measures: int = 4,
    bpm: float = 100,
    tempo_change: tuple[int, float] | None = None,
    with_voice: bool = False,
    repeat_end_at: int | None = None,
) -> stream.Score:
    """A piano grand staff (optionally under a voice part).

    * The tempo mark is put ONLY in the right hand's first measure, like
      real MusicXML, so tests can check the left hand still gets it.
    * `tempo_change=(measure, bpm)` adds a second tempo mark, again only in
      the right hand.
    * `repeat_end_at=n` puts an end-repeat barline after measure n, meaning
      "play from the start to n twice".
    """
    score = stream.Score()

    rh = stream.PartStaff(id="RH")
    lh = stream.PartStaff(id="LH")
    rh.partName = lh.partName = "Piano"

    for m in _measures(["C5", "D5", "E5", "F5"], measures,
                       first_extras=(clef.TrebleClef(), key.Key("G"), meter.TimeSignature("4/4"),
                                     tempo.MetronomeMark(number=bpm))):
        rh.append(m)
    for m in _measures(["C3", "G3", "C3", "G3"], measures,
                       first_extras=(clef.BassClef(), key.Key("G"), meter.TimeSignature("4/4"))):
        lh.append(m)

    if tempo_change:
        number, new_bpm = tempo_change
        rh.measure(number).insert(0, tempo.MetronomeMark(number=new_bpm))

    if repeat_end_at:
        for part in (rh, lh):
            part.measure(repeat_end_at).rightBarline = bar.Repeat(direction="end")

    if with_voice:
        voice = stream.Part(id="Voice")
        voice.partName = "Voice"
        for m in _measures(["G4", "A4", "B4", "C5"], measures,
                           first_extras=(clef.TrebleClef(), key.Key("G"), meter.TimeSignature("4/4"))):
            voice.append(m)
        score.insert(0, voice)

    score.insert(0, rh)
    score.insert(0, lh)
    # The brace is how MusicXML says "these two staves are one piano".
    score.insert(0, layout.StaffGroup([rh, lh], name="Piano", symbol="brace"))
    return score


def write_musicxml(score: stream.Score, path: Path) -> Path:
    score.write("musicxml", fp=str(path))
    return path


@pytest.fixture
def piano_path(tmp_path) -> Path:
    """4 measures of piano at quarter = 100."""
    return write_musicxml(build_piano_score(), tmp_path / "piano.musicxml")


@pytest.fixture
def voice_piano_path(tmp_path) -> Path:
    """Voice + piano, like Audiveris' output for an art song."""
    return write_musicxml(build_piano_score(with_voice=True), tmp_path / "song.musicxml")


@pytest.fixture
def melody_path(tmp_path) -> Path:
    """A single-staff melody, no piano: 2 measures at the default tempo."""
    part = stream.Part()
    for m in _measures(["C4", "E4", "G4", "C5"], 2, first_extras=(meter.TimeSignature("4/4"),)):
        part.append(m)
    return write_musicxml(stream.Score([part]), tmp_path / "melody.musicxml")


def midi_length(data: bytes) -> float:
    """Seconds from the start until the last note ends.

    We don't use `mido.MidiFile.length`: music21 pads every track with one
    beat of silence before its end-of-track marker, and `.length` counts
    that. The time of the last note-off is what a listener hears.

    Iterating over a MidiFile merges all tracks into one timeline and gives
    each message's `.time` as seconds since the previous message, with tempo
    changes already applied, so a running sum is the clock.
    """
    clock = 0.0
    last_note_end = 0.0
    for msg in mido.MidiFile(file=io.BytesIO(data)):
        clock += msg.time
        if msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            last_note_end = clock
    return last_note_end


def midi_note_count(data: bytes) -> int:
    """Number of notes started (note_on with velocity > 0) in a MIDI file."""
    midi = mido.MidiFile(file=io.BytesIO(data))
    return sum(1 for track in midi.tracks for msg in track if msg.type == "note_on" and msg.velocity > 0)


@pytest.fixture
def fake_audiveris(tmp_path, monkeypatch):
    """Replace Audiveris with a tiny shell script, so OMR code can be tested
    in milliseconds without Java.

    The script mimics Audiveris' contract: read `-output <dir>` and the last
    argument (the input file), then write `<dir>/<input stem>.musicxml`. What
    it writes is whatever file the test puts in FAKE_AUDIVERIS_RESULT. If
    that is unset, it exports nothing (like Audiveris on a blank page). If
    FAKE_AUDIVERIS_FAIL is set, it exits with an error.

    Returns a function `use(result_path_or_None, fail=False)` to configure it.
    """
    script = tmp_path / "fake-audiveris"
    script.write_text(
        "#!/bin/sh\n"
        'if [ -n "$FAKE_AUDIVERIS_FAIL" ]; then echo "simulated crash" >&2; exit 3; fi\n'
        'out=""; prev=""; last=""\n'
        'for a in "$@"; do\n'
        '  if [ "$prev" = "-output" ]; then out="$a"; fi\n'
        '  prev="$a"; last="$a"\n'
        "done\n"
        'stem=$(basename "$last"); stem="${stem%.*}"\n'
        'if [ -n "$FAKE_AUDIVERIS_RESULT" ]; then cp "$FAKE_AUDIVERIS_RESULT" "$out/$stem.musicxml"; fi\n'
        'echo "fake audiveris done"\n'
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("AUDIVERIS_CMD", str(script))

    def use(result: Path | None, fail: bool = False):
        if result is None:
            monkeypatch.delenv("FAKE_AUDIVERIS_RESULT", raising=False)
        else:
            monkeypatch.setenv("FAKE_AUDIVERIS_RESULT", str(result))
        if fail:
            monkeypatch.setenv("FAKE_AUDIVERIS_FAIL", "1")
        else:
            monkeypatch.delenv("FAKE_AUDIVERIS_FAIL", raising=False)

    return use


@pytest.fixture
def blank_png(tmp_path) -> Path:
    """A file with a .png name. The fake Audiveris never opens it."""
    path = tmp_path / "sheet.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    return path


# Make sure a developer's own AUDIVERIS_CMD never leaks into tests that do
# not ask for the fake.
@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    for name in ("FAKE_AUDIVERIS_RESULT", "FAKE_AUDIVERIS_FAIL"):
        monkeypatch.delenv(name, raising=False)
    if "AUDIVERIS_CMD" in os.environ:
        monkeypatch.delenv("AUDIVERIS_CMD")
