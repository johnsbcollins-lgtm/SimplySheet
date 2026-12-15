"""Thin wrapper around the Audiveris command line.

What Audiveris does
-------------------
Audiveris is an open-source optical music recognition (OMR) program written
in Java. Given a picture or PDF of printed sheet music, it finds the staff
lines, recognizes every symbol (note heads, stems, beams, rests, clefs, key
and time signatures, ...), rebuilds the musical meaning, and can export the
result as MusicXML, the standard interchange format for notated music.

Why we only use the command line
--------------------------------
Audiveris has a full GUI, but SimplySheet only needs "file in, MusicXML out".
Calling the CLI as a subprocess keeps the boundary tiny:

    Audiveris -batch -export -output <dir> -- <input file>

    -batch      run without opening any window
    -export     write MusicXML once recognition finishes
    -output     folder to write results into
    --          "end of options"; everything after it is an input file.
                Without it, a file name that starts with "-" would be
                mistaken for an option.

Everything Audiveris-specific lives in this file. Swapping to another OMR
engine (oemer, homr, a cloud service) means writing a sibling module with the
same `convert_sheet_music(input_path, output_dir) -> list[Path]` function.

Finding the program
-------------------
Audiveris can be installed several ways, so `find_audiveris()` checks, in
order:

  1. `AUDIVERIS_CMD` environment variable: an explicit path always wins.
  2. The local build of the Audiveris source in `<repo>/audiveris/`, made with
     `./gradlew :app:installDist`. This is how the project is set up today.
  3. An `audiveris` command on the PATH (Linux packages, Homebrew, etc.).
  4. The standard macOS app install in /Applications.

Java version
------------
Current Audiveris needs Java 25 or newer. The local build's launcher script
uses whatever Java `JAVA_HOME` points to (or `java` on the PATH), and many
machines default to an older Java. So before running Audiveris we pick a
Java home in this order:

  1. `AUDIVERIS_JAVA_HOME` environment variable, if set.
  2. On macOS, `/usr/libexec/java_home -v 25+`, Apple's built-in tool that
     lists installed JDKs and returns the newest one matching the version.
  3. Otherwise leave the environment alone and hope `java` is new enough.

The packaged macOS app bundles its own Java, so this only matters for the
local build and for PATH installs.

Usage from a terminal
---------------------
    python -m simplysheet.omr.audiveris path/to/sheet.png [output_dir]
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess  # starts Audiveris as a separate process and waits for it
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

# Root of this git repository. This file is
# <repo>/src/simplysheet/omr/audiveris.py, so the repo is four levels up.
REPO_ROOT = Path(__file__).resolve().parents[3]

# Where `./gradlew :app:installDist` puts the runnable Audiveris. Gradle
# names the install folder after the sub-project ("app"), and the launcher
# script after the program ("Audiveris"). On Windows the launcher is a .bat.
LOCAL_BUILD_PATH = (
    REPO_ROOT / "audiveris" / "app" / "build" / "install" / "app" / "bin"
    / ("Audiveris.bat" if os.name == "nt" else "Audiveris")
)

# Where the official macOS installer puts the program.
MAC_APP_PATH = Path("/Applications/Audiveris.app/Contents/MacOS/Audiveris")

# Oldest Java the current Audiveris accepts. Mirrors `theMinJavaVersion` in
# audiveris/gradle.properties; bump both together if Audiveris raises it.
MIN_JAVA_VERSION = 25

# Recognition is slow: Audiveris starts a Java VM, loads a neural network for
# symbol classification, and processes every page. A one-page piece usually
# takes 20–60 seconds; dense multi-page scores can take several minutes.
TIMEOUT_SECONDS = 600

# Audiveris writes compressed MusicXML (.mxl, a zip holding the XML) by
# default. Some versions or settings write plain .xml/.musicxml instead, so
# we accept all three when collecting results.
MUSICXML_SUFFIXES = (".mxl", ".musicxml", ".xml")


class AudiverisError(RuntimeError):
    """Audiveris ran but did not produce usable MusicXML.

    The message includes the tail of Audiveris' own log, which usually says
    why (for example "too few staff lines found" for a blurry photo).
    """


# ---------------------------------------------------------------------------
# Locating Audiveris and Java
# ---------------------------------------------------------------------------

def find_audiveris() -> Path:
    """Return the path to the Audiveris executable, or raise if missing.

    See the module docstring for the search order and why it is that order.
    """
    candidates: list[Path | None] = [
        Path(os.environ["AUDIVERIS_CMD"]) if os.environ.get("AUDIVERIS_CMD") else None,
        LOCAL_BUILD_PATH,
        Path(found) if (found := shutil.which("audiveris")) else None,
        MAC_APP_PATH,
    ]
    for candidate in candidates:
        # `is_file()` rather than `exists()` so a folder with the right name
        # is not mistaken for the program.
        if candidate is not None and candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Audiveris not found. Either build the local copy:\n"
        "    cd audiveris && ./gradlew :app:installDist\n"
        "or install a release from https://github.com/Audiveris/audiveris/releases,\n"
        "or set AUDIVERIS_CMD to the path of the Audiveris executable."
    )


def find_java_home() -> str | None:
    """Return a JAVA_HOME new enough for Audiveris, or None to leave it alone.

    Returning None means "don't touch the environment": the packaged app
    brings its own Java, and on Linux/Windows we expect the user to have set
    things up themselves (or to set AUDIVERIS_JAVA_HOME).
    """
    explicit = os.environ.get("AUDIVERIS_JAVA_HOME")
    if explicit:
        return explicit

    if platform.system() == "Darwin":
        # `java_home -v 25+` prints the path of the newest installed JDK that
        # is version 25 or later, and exits non-zero if there is none.
        try:
            result = subprocess.run(
                ["/usr/libexec/java_home", "-v", f"{MIN_JAVA_VERSION}+"],
                capture_output=True, text=True, timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()

    return None


def audiveris_status() -> dict:
    """Report whether OMR is usable, for the API's /health endpoint.

    Never raises: a missing Audiveris is a normal state (users can still
    upload MusicXML), so it is reported rather than treated as an error.
    """
    try:
        path = find_audiveris()
    except FileNotFoundError as exc:
        return {"available": False, "path": None, "java_home": None, "detail": str(exc)}
    return {"available": True, "path": str(path), "java_home": find_java_home(), "detail": None}


# ---------------------------------------------------------------------------
# Running Audiveris
# ---------------------------------------------------------------------------

def convert_sheet_music(image_path: str | Path, output_dir: str | Path = "./output") -> list[Path]:
    """Run Audiveris on one image or PDF and return the MusicXML files it wrote.

    Args:
        image_path: a PNG, JPEG, TIFF or PDF of printed sheet music. Audiveris
            works best on clean scans at roughly 300 DPI. Phone photos with
            perspective, shadows or curled pages often fail.
        output_dir: folder to write into. Created if missing. Audiveris also
            writes a `.omr` project file there (its own format, which can be
            opened in the Audiveris GUI to fix recognition mistakes by hand).

    Returns:
        Paths of the exported MusicXML files, sorted. Usually one file.
        Audiveris writes one file per *movement*: if it detects that the
        music restarts (new title, indented first system), it splits the
        output into `name.mvt1.mxl`, `name.mvt2.mxl`, ...

    Raises:
        FileNotFoundError: the input file or Audiveris itself is missing.
        AudiverisError: Audiveris failed, timed out, or exported nothing.
    """
    image_path = Path(image_path).resolve()
    if not image_path.is_file():
        raise FileNotFoundError(f"Input file not found: {image_path}")

    output_dir = Path(output_dir).resolve()
    # parents=True creates any missing parent folders; exist_ok=True means an
    # existing folder is reused instead of raising FileExistsError.
    output_dir.mkdir(parents=True, exist_ok=True)

    # Start from the current environment and only override JAVA_HOME, so
    # PATH, HOME, locale etc. still reach Audiveris.
    env = os.environ.copy()
    java_home = find_java_home()
    if java_home:
        env["JAVA_HOME"] = java_home

    command = [
        str(find_audiveris()),
        "-batch",
        "-export",
        "-output", str(output_dir),
        "--",
        str(image_path),
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,  # keep Audiveris' log instead of printing it
            text=True,            # decode the log as text, not bytes
            timeout=TIMEOUT_SECONDS,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudiverisError(
            f"Audiveris took longer than {TIMEOUT_SECONDS} seconds and was stopped."
        ) from exc

    log = (result.stdout or "") + (result.stderr or "")

    if result.returncode != 0:
        raise AudiverisError(f"Audiveris exited with code {result.returncode}.\n{_tail(log)}")

    # Audiveris names its output after the input file's "stem" (the name
    # without extension): sheet.png -> sheet.mxl, or sheet.mvt1.mxl etc. for
    # several movements. Depending on version it writes either straight into
    # output_dir or into output_dir/<stem>/, so search recursively.
    exported = sorted(
        path for path in output_dir.rglob(f"{image_path.stem}*")
        if path.suffix.lower() in MUSICXML_SUFFIXES and path.is_file()
    )

    if not exported:
        # Audiveris can exit successfully yet export nothing: this happens
        # when it cannot find any staves, typically because the image is
        # too small, too blurry, or not sheet music at all.
        raise AudiverisError(
            "Audiveris finished but exported no MusicXML. The image may be too "
            "low-resolution or blurry to recognize (aim for a flat scan at ~300 DPI).\n"
            + _tail(log)
        )
    return exported


def _tail(log: str, lines: int = 20) -> str:
    """Last few lines of a log: enough to see the error, not the whole run."""
    return "\n".join(log.strip().splitlines()[-lines:])


if __name__ == "__main__":
    # Small command-line entry point for trying OMR by hand.
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(1)
    for path in convert_sheet_music(*sys.argv[1:]):
        print(path)
