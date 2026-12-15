"""Tests for getting MusicXML out of uploads.

Most tests use the `fake_audiveris` fixture (a shell script standing in for
Audiveris), so they run in milliseconds. The last test runs the real
Audiveris on a sample PDF that ships with its source. It takes ~30 seconds
and is skipped when Audiveris is not installed.
"""

from pathlib import Path

import pytest

from simplysheet.music import Piece
from simplysheet.omr import UnsupportedFileType, to_musicxml
from simplysheet.omr.audiveris import (
    REPO_ROOT,
    AudiverisError,
    audiveris_status,
    convert_sheet_music,
    find_audiveris,
)


def test_score_uploads_skip_omr(piano_path, tmp_path):
    assert to_musicxml(piano_path, tmp_path / "work") == piano_path


def test_unsupported_type(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello")
    with pytest.raises(UnsupportedFileType, match=r"\.txt"):
        to_musicxml(path, tmp_path / "work")


def test_image_goes_through_audiveris(fake_audiveris, piano_path, blank_png, tmp_path):
    fake_audiveris(piano_path)
    result = to_musicxml(blank_png, tmp_path / "work")
    # Output is named after the input and placed in work/omr/.
    assert result == tmp_path / "work" / "omr" / "sheet.musicxml"
    assert Piece.load(result).available_hands() == ["right", "left", "both"]


def test_audiveris_crash_is_reported(fake_audiveris, blank_png, tmp_path):
    fake_audiveris(None, fail=True)
    with pytest.raises(AudiverisError, match="simulated crash"):
        convert_sheet_music(blank_png, tmp_path / "out")


def test_audiveris_exporting_nothing_is_reported(fake_audiveris, blank_png, tmp_path):
    fake_audiveris(None)
    with pytest.raises(AudiverisError, match="exported no MusicXML"):
        convert_sheet_music(blank_png, tmp_path / "out")


def test_missing_input(fake_audiveris, tmp_path):
    with pytest.raises(FileNotFoundError):
        convert_sheet_music(tmp_path / "nope.png", tmp_path / "out")


def test_status_reports_fake(fake_audiveris):
    status = audiveris_status()
    assert status["available"] is True
    assert status["path"].endswith("fake-audiveris")


# ---------------------------------------------------------------------------
# Real Audiveris
# ---------------------------------------------------------------------------

SAMPLE_PDF = REPO_ROOT / "audiveris" / "data" / "examples" / "SchbAvMaSample.pdf"


def _real_audiveris_available() -> bool:
    try:
        find_audiveris()
    except FileNotFoundError:
        return False
    return SAMPLE_PDF.is_file()


@pytest.mark.slow
@pytest.mark.skipif(not _real_audiveris_available(), reason="Audiveris or its sample PDF is not installed")
def test_real_audiveris_on_sample_pdf(tmp_path):
    """End to end: a real PDF of Schubert's Ave Maria (voice + piano) ->
    MusicXML -> Piece. Checks structure, not exact notes, because the exact
    recognition can change between Audiveris versions."""
    result = to_musicxml(SAMPLE_PDF, tmp_path)
    assert result.suffix == ".mxl"
    piece = Piece.load(result)
    assert piece.available_hands() == ["right", "left", "both", "all"]
    assert piece.hands_are_guess is False
    assert piece.summary().measure_count >= 4
