"""Turn any supported upload into a MusicXML file.

This is the single entry point the rest of the app uses to get MusicXML.
It decides, from the file's extension, which of two routes an upload takes:

    picture or PDF  ->  Audiveris (OMR)  ->  .mxl
    MusicXML / MIDI ->  used as-is        (no OMR needed)

Why accept MusicXML and MIDI at all?
------------------------------------
OMR is the least reliable step in the whole pipeline. Every misread note
carries through to the analysis and to playback. Many pieces are already
available as clean MusicXML (MuseScore exports it, and IMSLP and
musescore.com host it), and music21 reads MIDI too. Accepting those formats
gives users a way around bad recognition and gives us clean input for
testing the rest of the system.

Why go by file extension?
-------------------------
It is simple and predictable. A wrong extension just produces a clear
error from Audiveris or music21 later on, so sniffing file contents would
add complexity without much benefit.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from . import audiveris

# Formats Audiveris can read. It loads images through Java's ImageIO plus a
# PDF renderer. JPEG works, but lossy compression blurs thin staff lines, so
# PNG, TIFF or PDF usually recognize better.
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff", ".pdf"})

# Formats music21 can open directly, so OMR is skipped.
#   .mxl            compressed MusicXML (a zip holding the XML)
#   .musicxml/.xml  plain MusicXML
#   .mid/.midi      MIDI. music21 guesses the notation (note values, hands)
#                   from timing, so notation from MIDI is less exact, but
#                   playback is still correct.
SCORE_SUFFIXES = frozenset({".mxl", ".musicxml", ".xml", ".mid", ".midi"})


class UnsupportedFileType(ValueError):
    """The upload's extension is neither an image/PDF nor a score format."""


def to_musicxml(upload_path: str | Path, work_dir: str | Path) -> Path:
    """Return a path to MusicXML (or MIDI) for `upload_path`, running OMR if needed.

    Args:
        upload_path: the file the user uploaded.
        work_dir: a folder this upload may write into. OMR output (the .mxl
            plus Audiveris' .omr project file and log) goes in
            `work_dir/omr/`, so everything about one upload stays together.

    Returns:
        Path to a file music21 can parse. For image uploads this is the
        Audiveris export. For score uploads it is the upload itself.

    Raises:
        UnsupportedFileType: unknown extension.
        FileNotFoundError / audiveris.AudiverisError: OMR could not run or
            recognized nothing. The message is safe to show the user.
    """
    upload_path = Path(upload_path)
    suffix = upload_path.suffix.lower()

    if suffix in SCORE_SUFFIXES:
        # Already machine-readable music. Nothing to recognize.
        return upload_path

    if suffix not in IMAGE_SUFFIXES:
        allowed = ", ".join(sorted(IMAGE_SUFFIXES | SCORE_SUFFIXES))
        raise UnsupportedFileType(f"Unsupported file type '{suffix}'. Use one of: {allowed}")

    omr_dir = Path(work_dir) / "omr"
    # Start clean so a file left over from an earlier run is never mistaken
    # for this run's output.
    if omr_dir.exists():
        shutil.rmtree(omr_dir)

    exported = audiveris.convert_sheet_music(upload_path, omr_dir)

    # Audiveris splits a page into several files when it thinks it sees more
    # than one movement (see audiveris.convert_sheet_music). For a learning
    # app, a single piece per upload is the expected case, so take the first
    # movement. Supporting several movements would mean letting the user pick
    # one in the UI. That is a future feature, not a bug here.
    return exported[0]
