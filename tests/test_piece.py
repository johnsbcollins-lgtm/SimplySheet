"""Tests for Piece: loading, hands, measures, tempo, excerpts."""

import pytest
from music21 import converter, tempo

from simplysheet.music import Piece
from simplysheet.music.piece import DEFAULT_BPM


def test_piano_hands_found_from_brace(piano_path):
    piece = Piece.load(piano_path)
    assert piece.available_hands() == ["right", "left", "both"]
    assert piece.hands_are_guess is False
    # Upper staff is the right hand: its first note is the C5 we wrote.
    assert piece.hand_part("right").recurse().notes[0].nameWithOctave == "C5"
    assert piece.hand_part("left").recurse().notes[0].nameWithOctave == "C3"


def test_voice_above_piano_is_not_a_hand(voice_piano_path):
    piece = Piece.load(voice_piano_path)
    # The voice part comes first in the score, but the hands are the piano.
    assert [p.partName for p in piece.parts] == ["Voice", "Piano", "Piano"]
    assert piece.hand_part("right").recurse().notes[0].nameWithOctave == "C5"
    # "all" exists because there is more than the two hands.
    assert piece.available_hands() == ["right", "left", "both", "all"]


def test_single_melody_is_right_hand_only(melody_path):
    piece = Piece.load(melody_path)
    assert piece.available_hands() == ["right"]
    assert piece.hands_are_guess is True
    with pytest.raises(ValueError, match="no left hand"):
        piece.excerpt(hand="left")


def test_summary_fields(piano_path):
    s = Piece.load(piano_path).summary()
    assert s.key == "G major"
    assert s.time_signature == "4/4"
    assert s.tempo_bpm == 100
    assert (s.first_measure, s.last_measure, s.measure_count) == (1, 4, 4)
    # 16 quarter notes at 100 per minute = 9.6 seconds.
    assert s.duration_seconds == pytest.approx(9.6)


def test_default_tempo_when_unmarked(melody_path):
    assert Piece.load(melody_path).tempo_bpm() == DEFAULT_BPM


def test_measure_span_in_quarter_notes(piano_path):
    piece = Piece.load(piano_path)
    assert piece.measure_span(2, 3) == (4.0, 12.0)
    with pytest.raises(ValueError, match="outside this piece"):
        piece.measure_span(3, 9)


def test_left_hand_excerpt_keeps_tempo_from_right_hand(piano_path):
    """The tempo mark lives only on the right-hand staff. Without the fix in
    Piece.excerpt, a left-hand excerpt would have no tempo and play at 120."""
    piece = Piece.load(piano_path)
    left = piece.excerpt(hand="left")
    marks = list(left.recurse().getElementsByClass(tempo.MetronomeMark))
    assert [m.getQuarterBPM() for m in marks] == [100]


def test_mid_piece_excerpt_starts_with_tempo_in_effect(tmp_path):
    from conftest import build_piano_score, write_musicxml

    path = write_musicxml(build_piano_score(tempo_change=(3, 60)), tmp_path / "t.musicxml")
    piece = Piece.load(path)

    # Measures 2–3: starts at 100, changes to 60 one measure (4 quarters) in.
    ex = piece.excerpt(2, 3, hand="left")
    marks = [(m.getOffsetInHierarchy(ex), m.getQuarterBPM())
             for m in ex.recurse().getElementsByClass(tempo.MetronomeMark)]
    assert marks == [(0.0, 100), (4.0, 60)]

    # Measure 4 alone is entirely in the slower tempo.
    ex = piece.excerpt(4, 4)
    assert [m.getQuarterBPM() for m in ex.recurse().getElementsByClass(tempo.MetronomeMark)] == [60]


def test_excerpt_is_a_copy(piano_path):
    piece = Piece.load(piano_path)
    ex = piece.excerpt(1, 2, hand="right")
    ex.recurse().notes[0].pitch.midi = 30
    assert piece.hand_part("right").recurse().notes[0].nameWithOctave == "C5"


def test_excerpt_rejects_unknown_hand(piano_path):
    with pytest.raises(ValueError, match="Unknown hand"):
        Piece.load(piano_path).excerpt(hand="feet")


def test_tinynotation_works_for_quick_tests():
    """The pattern future analysis tests should use: a score in one line."""
    piece = Piece(converter.parse("tinyNotation: 4/4 c4 d e f g1"))
    assert piece.measure_numbers() == [1, 2]
