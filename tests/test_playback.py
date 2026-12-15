"""Tests for MIDI rendering: hands, speed, measure ranges, tempo, repeats.

MIDI output is checked by reading it back with `mido` (an independent MIDI
library), so these tests confirm what a player would actually hear rather
than trusting music21 to check itself.
"""

import pytest
from conftest import build_piano_score, midi_length, midi_note_count, write_musicxml

from simplysheet.music import Piece, to_midi_bytes

# The piano fixture: 4 measures x 4 quarter notes at quarter = 100.
SECONDS_PER_QUARTER = 60 / 100
PIECE_SECONDS = 16 * SECONDS_PER_QUARTER  # 9.6


def test_both_hands_full_piece(piano_path):
    data = to_midi_bytes(Piece.load(piano_path))
    assert midi_length(data) == pytest.approx(PIECE_SECONDS, abs=0.05)
    assert midi_note_count(data) == 32  # 16 per hand


@pytest.mark.parametrize("hand", ["right", "left"])
def test_one_hand(piano_path, hand):
    data = to_midi_bytes(Piece.load(piano_path), hand=hand)
    assert midi_note_count(data) == 16
    # Same length as the whole piece: the left hand must not fall back to
    # the default tempo of 120 just because the mark is on the right hand.
    assert midi_length(data) == pytest.approx(PIECE_SECONDS, abs=0.05)


def test_half_speed_doubles_length(piano_path):
    piece = Piece.load(piano_path)
    normal = midi_length(to_midi_bytes(piece, speed=1.0))
    half = midi_length(to_midi_bytes(piece, speed=0.5))
    assert half == pytest.approx(2 * normal, abs=0.05)


def test_half_speed_keeps_notes(piano_path):
    piece = Piece.load(piano_path)
    assert midi_note_count(to_midi_bytes(piece, speed=0.5)) == midi_note_count(to_midi_bytes(piece))


def test_half_speed_one_hand_measure_range(piano_path):
    data = to_midi_bytes(Piece.load(piano_path), hand="left", speed=0.5, start=2, end=3)
    assert midi_note_count(data) == 8
    assert midi_length(data) == pytest.approx(8 * SECONDS_PER_QUARTER * 2, abs=0.05)


def test_all_parts_includes_voice(voice_piano_path):
    piece = Piece.load(voice_piano_path)
    assert midi_note_count(to_midi_bytes(piece, hand="all")) == 48
    assert midi_note_count(to_midi_bytes(piece, hand="both")) == 32


def test_tempo_change_is_kept_and_scaled(tmp_path):
    path = write_musicxml(build_piano_score(tempo_change=(3, 50)), tmp_path / "t.musicxml")
    piece = Piece.load(path)
    # Measures 1–2 at 100 (4.8 s) + measures 3–4 at 50 (9.6 s).
    expected = 8 * 60 / 100 + 8 * 60 / 50
    assert midi_length(to_midi_bytes(piece, hand="left")) == pytest.approx(expected, abs=0.05)
    assert midi_length(to_midi_bytes(piece, hand="left", speed=0.5)) == pytest.approx(2 * expected, abs=0.05)


def test_whole_piece_plays_repeats(tmp_path):
    # End-repeat after measure 2: plays 1, 2, 1, 2, 3, 4 = 6 measures.
    path = write_musicxml(build_piano_score(repeat_end_at=2), tmp_path / "r.musicxml")
    data = to_midi_bytes(Piece.load(path), hand="right")
    assert midi_note_count(data) == 24
    assert midi_length(data) == pytest.approx(24 * SECONDS_PER_QUARTER, abs=0.05)


def test_measure_range_ignores_repeats(tmp_path):
    # Practicing measures 1–2 should play them once, even with a repeat sign.
    path = write_musicxml(build_piano_score(repeat_end_at=2), tmp_path / "r.musicxml")
    data = to_midi_bytes(Piece.load(path), hand="right", start=1, end=2)
    assert midi_note_count(data) == 8


def test_malformed_repeat_does_not_crash(piano_path):
    """OMR sometimes finds an end-repeat it cannot pair. music21 then refuses
    to expand repeats. We should play the music as printed instead."""
    from music21 import bar

    piece = Piece.load(piano_path)
    # Two end-repeats in a row with nothing between is something music21's
    # expander rejects.
    for part in piece.parts:
        part.measure(2).rightBarline = bar.Repeat(direction="end", times=2)
        part.measure(3).leftBarline = bar.Repeat(direction="end")
    data = to_midi_bytes(piece, hand="right")
    assert midi_note_count(data) >= 16


@pytest.mark.parametrize("speed", [0.1, 0, 3])
def test_speed_out_of_range(piano_path, speed):
    with pytest.raises(ValueError, match="speed"):
        to_midi_bytes(Piece.load(piano_path), speed=speed)
