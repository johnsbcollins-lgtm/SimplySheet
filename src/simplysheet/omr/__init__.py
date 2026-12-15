"""Optical music recognition: getting MusicXML out of an uploaded file.

- `audiveris.py` knows how to run Audiveris and nothing else.
- `ingest.py` decides, per upload, whether OMR is needed at all (a
  MusicXML or MIDI upload skips it) and always hands back a MusicXML path.

The rest of the app only calls `ingest.to_musicxml()`, so replacing
Audiveris with another OMR engine means writing one new module with the
same `convert_sheet_music()` signature and changing one import.
"""

from .ingest import IMAGE_SUFFIXES, SCORE_SUFFIXES, UnsupportedFileType, to_musicxml

__all__ = ["to_musicxml", "UnsupportedFileType", "IMAGE_SUFFIXES", "SCORE_SUFFIXES"]
