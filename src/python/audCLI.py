"""Thin wrapper around the Audiveris command line.

Audiveris turns a sheet-music image or PDF into MusicXML. Everything
Audiveris-specific lives in this file, so it can be swapped for another
OMR tool (oemer, homr, ...) without touching the rest of the project.

Usage:
    python audCLI.py path/to/sheet.png [output_dir]
"""

import os
import shutil
import subprocess  # run Audiveris as a separate process
import sys
from pathlib import Path

# Where to look for Audiveris, in order:
#   1. the AUDIVERIS_CMD environment variable
#   2. an `audiveris` command on the PATH
#   3. the default macOS app install
MAC_APP_PATH = "/Applications/Audiveris.app/Contents/MacOS/Audiveris"

DEFAULT_OUTPUT_DIR = "./output"
TIMEOUT_SECONDS = 300  # OMR is slow; a dense page can take minutes


def find_audiveris():
    """Return the path to the Audiveris executable, or raise if missing."""
    candidates = [
        os.environ.get("AUDIVERIS_CMD"),
        shutil.which("audiveris"),
        MAC_APP_PATH,
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise FileNotFoundError(
        "Audiveris not found. Install it from "
        "https://github.com/Audiveris/audiveris/releases "
        "or set AUDIVERIS_CMD to its executable."
    )


def convert_sheet_music(image_path, output_dir=DEFAULT_OUTPUT_DIR):
    """Run Audiveris on one image/PDF and return the exported MusicXML files.

    Audiveris writes compressed MusicXML (.mxl). music21 reads these
    directly: music21.converter.parse(path).
    """
    image_path = Path(image_path)
    if not image_path.is_file():
        raise FileNotFoundError(f"Input file not found: {image_path}")

    output_dir = Path(output_dir)
    # exist_ok=True: reuse the folder if it is already there
    output_dir.mkdir(parents=True, exist_ok=True)

    # Equivalent shell command:
    #   audiveris -batch -export -output ./output ./input/sheet.png
    result = subprocess.run(
        [
            find_audiveris(),
            "-batch",
            "-export",
            "-output", str(output_dir),
            str(image_path),
        ],
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )

    if result.returncode != 0:
        raise RuntimeError(f"Audiveris failed:\n{result.stderr or result.stdout}")

    # Audiveris names output after the input file, e.g. sheet.mxl, or
    # sheet.mvt1.mxl, sheet.mvt2.mxl, ... for multi-movement scores.
    exported = sorted(output_dir.rglob(f"{image_path.stem}*.mxl"))
    if not exported:
        raise RuntimeError(
            "Audiveris finished but exported no MusicXML. "
            "The image may be too low quality to recognize.\n" + result.stdout
        )
    return exported


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(1)
    for path in convert_sheet_music(*sys.argv[1:]):
        print(path)
