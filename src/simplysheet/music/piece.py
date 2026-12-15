"""`Piece`: the one class in SimplySheet that wraps a music21 score.

Why a wrapper class at all?
---------------------------
music21 is powerful but full of details the rest of the app should not have
to think about:

* **Which staff is which hand.** A piano score from MusicXML loads as two
  separate `PartStaff` objects (upper staff and lower staff), possibly
  next to other instruments (e.g. a singer). A MIDI file might load the
  same music as two plain `Part`s. `Piece` works out "right hand" and "left
  hand" once, and everything else just asks for a hand by name.
* **Measure numbers vs. positions.** Musicians talk in printed measure
  numbers ("bars 5–8"). music21 positions things by *offset*, measured
  in quarter notes from the start. A pickup bar is numbered 0, and repeats
  mean the printed order is not the played order. `Piece` translates
  between the two.
* **Tempo is easy to lose.** In MusicXML a tempo marking is usually
  attached to the *top* staff only. Cut out the left hand, or start
  playback at bar 9, and the tempo marking is no longer in the excerpt, so
  MIDI export silently falls back to 120 BPM. `Piece.excerpt()` always
  copies in the tempo that is actually in effect.

Design rule
-----------
`Piece` is the *only* stateful class in the `music` package. The analysis
steps (segment, features, difficulty, planner) will be plain functions that
take a `Piece` and return the dataclasses in `models.py`. That keeps each
step independent and easy to unit-test with tiny hand-written scores.

Glossary of music21 terms used below
------------------------------------
Score        the whole piece: a container of Parts (plus metadata, layout)
Part         one instrument's line through the whole piece
PartStaff    a Part that is one staff of a multi-staff instrument (piano)
Measure      one bar. `.number` is the printed bar number
offset       position in quarter notes from the start of the containing stream
quarterLength duration in quarter notes (a half note is 2.0)
MetronomeMark a tempo, e.g. "quarter = 90"
StaffGroup   a bracket or brace joining staves. A brace usually means piano
"""

from __future__ import annotations

import copy
from fractions import Fraction
from pathlib import Path

from music21 import bar, converter, key, layout, meter, repeat, spanner, stream, tempo

from .models import HANDS, Hand, PieceSummary

# music21 (like MIDI) assumes 120 quarter notes per minute when a score has
# no tempo marking. We use the same default so our durations match what the
# MIDI export will actually do.
DEFAULT_BPM = 120.0

# A tempo segment: (start offset, end offset, quarter notes per minute).
TempoSpan = tuple[float, float, float]


class Piece:
    """A loaded piece of music, plus the questions the app asks about it."""

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def __init__(self, score: stream.Stream, source_path: str | Path | None = None):
        """Wrap already-parsed music (normally a `Score`).

        Most callers should use `Piece.load(path)` instead. The constructor
        is public so tests can build tiny scores in code and wrap them, e.g.
        `Piece(converter.parse("tinyNotation: 4/4 c4 d e f"))`, which gives a
        `Part`, not a `Score`. That's why we normalize here rather than only
        in `load()`.
        """
        score = _as_score(score)
        if not score.parts:
            raise ValueError("This score has no parts (no music was found in it).")

        self.score: stream.Score = score
        self.source_path: Path | None = Path(source_path) if source_path else None

        # Work out the hands once, up front. We store *indexes* into
        # `score.parts` rather than the Part objects themselves, because
        # `expandRepeats()` builds a brand-new Score with new Part objects.
        # Indexes still line up in the copy, object references would not.
        self._right_index, self._left_index, self.hands_are_guess = self._find_hands()

        # Lazily-built copy of the score with repeats written out (see
        # `_played_score`). None means "not built yet".
        self._expanded: stream.Score | None = None

    @classmethod
    def load(cls, path: str | Path) -> "Piece":
        """Parse a MusicXML (.mxl/.musicxml/.xml) or MIDI file into a Piece.

        `converter.parse` picks a reader from the file extension. Parsing is
        slow (often a second or more for a few pages), so the API parses each
        upload once and keeps the Piece in memory.
        """
        parsed = converter.parse(str(path))
        if isinstance(parsed, stream.Opus) and not list(parsed.scores):
            raise ValueError(f"{path} contains no scores.")
        return cls(parsed, source_path=path)

    # ------------------------------------------------------------------
    # Basic information
    # ------------------------------------------------------------------

    @property
    def parts(self) -> list[stream.Part]:
        """Every part in score order (top of the page to bottom)."""
        return list(self.score.parts)

    @property
    def title(self) -> str | None:
        # `metadata` is None when the file carries no title or composer at
        # all. Audiveris often leaves the title empty because reading text
        # needs its optional OCR language data.
        md = self.score.metadata
        return (md.title or None) if md else None

    @property
    def composer(self) -> str | None:
        md = self.score.metadata
        return (md.composer or None) if md else None

    def key_name(self) -> str | None:
        """Human-friendly key, e.g. "Bb major" or "g minor", or None.

        A key *signature* only tells us how many sharps or flats there are.
        Two flats could be B-flat major or G minor. To tell them apart we ask
        music21 to analyze the notes (the Krumhansl–Schmuckler algorithm
        compares how often each pitch appears to typical major/minor
        profiles). We trust that analysis only when it agrees with the
        printed signature. Otherwise we fall back to the major reading,
        which is the most common case.
        """
        found = next(iter(self.score.recurse().getElementsByClass(key.KeySignature)), None)
        if found is None:
            return None

        if isinstance(found, key.Key):
            # The file already states the mode (MusicXML's <mode> element).
            chosen = found
        else:
            chosen = found.asKey("major")
            try:
                analyzed = self.score.analyze("key")
                if analyzed.sharps == found.sharps:
                    chosen = analyzed
            except Exception:  # analysis can fail on empty or odd scores
                pass

        # music21 spells flats with "-" ("B-"), which looks odd to users.
        tonic = chosen.tonic.name.replace("-", "b")
        return f"{tonic} {chosen.mode}"

    def time_signature(self) -> str | None:
        """The first time signature, e.g. "3/4", or None if there is none."""
        found = next(iter(self.score.recurse().getElementsByClass(meter.TimeSignature)), None)
        return found.ratioString if found else None

    # ------------------------------------------------------------------
    # Hands
    # ------------------------------------------------------------------

    def _find_hands(self) -> tuple[int, int | None, bool]:
        """Decide which parts are the right and left hand.

        Returns (right_index, left_index or None, is_guess), where the indexes
        point into `self.parts`. Strategies, most reliable first:

        1. A *brace* `StaffGroup` joining two or more `PartStaff`s. That is
           exactly how MusicXML marks a piano (or harp, organ...) grand
           staff. Upper staff = right hand, lowest staff = left hand.
           Audiveris output for voice + piano looks like
           [Part "Voice", PartStaff "Piano", PartStaff "Piano"].
        2. Any two neighboring `PartStaff`s, for files that leave out the
           brace.
        3. Only one part: a melody (flute, voice, one-staff piano piece).
           Treat it as the right hand. Marked as a guess.
        4. Anything else (e.g. MIDI files, which have no staff information,
           or a string quartet): top part = right, bottom part = left.
           Marked as a guess so the UI can say so.
        """
        parts = self.parts

        def index_of(p: stream.Part) -> int | None:
            # `parts.index()` compares with ==, which music21 does not define
            # for streams, so compare object identity explicitly.
            return next((i for i, q in enumerate(parts) if q is p), None)

        # 1. Brace groups
        for group in self.score.getElementsByClass(layout.StaffGroup):
            if group.symbol != "brace":
                continue
            members = [
                i for el in group.getSpannedElements()
                if isinstance(el, stream.PartStaff) and (i := index_of(el)) is not None
            ]
            if len(members) >= 2:
                members.sort()
                return members[0], members[-1], False

        # 2. Neighboring PartStaffs
        for i in range(len(parts) - 1):
            if isinstance(parts[i], stream.PartStaff) and isinstance(parts[i + 1], stream.PartStaff):
                return i, i + 1, False

        # 3. Single melody
        if len(parts) == 1:
            return 0, None, True

        # 4. Fallback
        return 0, len(parts) - 1, True

    def available_hands(self) -> list[Hand]:
        """Which `Hand` values make sense for this piece, for the UI's buttons.

        * "left" and "both" only when a left hand was found.
        * "all" only when the score has parts beyond the hands (e.g. a voice
          line), because otherwise it would sound exactly like "both".
        """
        hands: list[Hand] = ["right"]
        if self._left_index is not None:
            hands += ["left", "both"]
        hand_count = 1 if self._left_index is None else 2
        if len(self.parts) > hand_count:
            hands.append("all")
        return hands

    def _part_indexes(self, hand: Hand) -> list[int]:
        """Indexes of the parts that make up `hand`, in score order."""
        if hand not in HANDS:
            raise ValueError(f"Unknown hand {hand!r}. Use one of {HANDS}.")
        if hand == "all":
            return list(range(len(self.parts)))
        if hand == "left":
            if self._left_index is None:
                raise ValueError("This piece has only one part, so there is no left hand.")
            return [self._left_index]
        if hand == "right":
            return [self._right_index]
        # "both": every hand that exists. For a single-melody piece that is
        # just the right hand, which is the sensible meaning of "both" there.
        return [i for i in (self._right_index, self._left_index) if i is not None]

    def hand_part(self, hand: Hand) -> stream.Part:
        """The music21 Part for one hand. For the future analysis modules.

        Only "right" and "left" make sense here. "both"/"all" are several
        parts; use `excerpt()` for those.
        """
        if hand not in ("right", "left"):
            raise ValueError("hand_part() takes 'right' or 'left'.")
        return self.parts[self._part_indexes(hand)[0]]

    # ------------------------------------------------------------------
    # Measures and time
    # ------------------------------------------------------------------

    @property
    def _reference_part(self) -> stream.Part:
        """The part whose measures define measure numbers and positions.

        All parts in a well-formed score have the same measures, so any part
        would do. We use the right hand because it exists in every piece.
        """
        return self.parts[self._right_index]

    def measure_numbers(self) -> list[int]:
        """Printed measure numbers in page order, e.g. [0, 1, 2, ...] with a pickup."""
        return [m.number for m in self._reference_part.getElementsByClass(stream.Measure)]

    @property
    def first_measure(self) -> int:
        numbers = self.measure_numbers()
        return numbers[0] if numbers else 0

    @property
    def last_measure(self) -> int:
        numbers = self.measure_numbers()
        return numbers[-1] if numbers else 0

    def measure_span(self, start: int, end: int) -> tuple[float, float]:
        """Offsets (in quarter notes) where measure `start` begins and `end` ends."""
        part = self._reference_part
        first = part.measure(start)
        last = part.measure(end)
        if first is None or last is None:
            raise ValueError(
                f"Measures {start}–{end} are outside this piece "
                f"({self.first_measure}–{self.last_measure})."
            )
        begin = float(first.getOffsetBySite(part))
        finish = float(last.getOffsetBySite(part) + last.quarterLength)
        return begin, finish

    def tempo_map(self) -> list[TempoSpan]:
        """Tempo of the piece as written (no repeats). See `tempo_spans()`."""
        return tempo_spans(self.score)

    def tempo_bpm(self) -> float:
        """Tempo at the very start, in quarter notes per minute."""
        return self.tempo_map()[0][2]

    def duration_seconds(self) -> float:
        """Length in seconds when played straight through (repeats not taken)."""
        return sum((end - start) * 60.0 / bpm for start, end, bpm in self.tempo_map())

    # ------------------------------------------------------------------
    # Excerpts: the bridge to playback (and later, analysis)
    # ------------------------------------------------------------------

    def _played_score(self) -> stream.Score:
        """The score with repeats written out, i.e. in the order it is played.

        A repeat sign tells the player to go back. `expandRepeats()` copies
        the repeated measures so the music can be played front to back. OMR
        sometimes misreads a repeat sign (e.g. finds an end-repeat with no
        start), which makes music21 raise. In that case we just play the
        music as printed rather than failing.

        Built on first use and cached: expanding copies the whole score.
        """
        if self._expanded is None:
            try:
                self._expanded = self.score.expandRepeats()
            except Exception:
                self._expanded = self.score
        return self._expanded

    def excerpt(
        self,
        start: int | None = None,
        end: int | None = None,
        hand: Hand = "both",
        expand_repeats: bool = False,
    ) -> stream.Score:
        """A *copy* of some measures for some hand(s), with the right tempo.

        Args:
            start, end: printed measure numbers, inclusive. None means from
                the beginning / to the end.
            hand: which part(s) to include. See `models.Hand`.
            expand_repeats: play repeats as written. Only possible for the
                whole piece. With a measure range, "measure 5" would be
                ambiguous once repeats are expanded (it may appear twice).

        Returns:
            A new Score that is safe to modify or export. It never shares
            objects with `self.score`. It has no repeat signs left: it plays
            front to back exactly once (repeats were either expanded or,
            for a measure range, ignored). It contains a fresh tempo marking at
            offset 0 (and at every later tempo change), so it plays at the
            correct speed even when the original marking was on a staff or in
            a measure that is not part of the excerpt.
        """
        whole_piece = start is None and end is None
        if expand_repeats and not whole_piece:
            raise ValueError("expand_repeats only works when playing the whole piece.")

        base = self._played_score() if expand_repeats else self.score
        indexes = self._part_indexes(hand)

        # Measure the tempo from the *whole* base score, every part
        # included, before cutting anything away. This is the fix for
        # "tempo marking only lives on the top staff".
        spans = tempo_spans(base)

        if whole_piece:
            window_start, window_end = 0.0, float(base.highestTime)
            pieces = [copy.deepcopy(base.parts[i]) for i in indexes]
        else:
            first = self.first_measure if start is None else start
            last = self.last_measure if end is None else end
            window_start, window_end = self.measure_span(first, last)
            # `Part.measures(a, b)` returns a new Part holding copies of
            # those measures, shifted so measure `a` starts at offset 0.
            # It also carries over the clef, key and time signature in
            # effect at `a`, so the excerpt stands on its own. deepcopy makes
            # sure nothing is still linked to the original score.
            pieces = [copy.deepcopy(base.parts[i].measures(first, last)) for i in indexes]

        result = stream.Score()
        for part in pieces:
            _remove_tempo_marks(part)
            # music21's MIDI writer *always* tries to expand repeats itself
            # (see `prepareStreamForMidi` in music21/midi/translate.py). By
            # this point repeats are either already expanded (whole piece)
            # or deliberately ignored (a measure range: practicing bars 5–8
            # should play bars 5–8 once). Removing the signs stops music21
            # from expanding them a second time, and from crashing on the
            # malformed repeats OMR sometimes produces.
            _remove_repeat_signs(part)
            result.insert(0, part)

        # Put back one MetronomeMark for every tempo span that overlaps the
        # window, at its position relative to the excerpt's start. They go
        # straight into the first part (not inside a measure): music21's MIDI
        # writer collects tempo marks from anywhere in the score into a
        # single "conductor" track, so their exact container does not matter.
        for span_start, span_end, bpm in spans:
            if span_end <= window_start or span_start >= window_end:
                continue  # this tempo is not in effect anywhere in the window
            local_offset = max(span_start, window_start) - window_start
            result.parts[0].insert(local_offset, tempo.MetronomeMark(number=bpm))

        return result

    # ------------------------------------------------------------------
    # Summary for the frontend
    # ------------------------------------------------------------------

    def summary(self) -> PieceSummary:
        """Everything the UI needs to show after upload, as plain data."""
        numbers = self.measure_numbers()
        return PieceSummary(
            title=self.title,
            composer=self.composer,
            key=self.key_name(),
            time_signature=self.time_signature(),
            tempo_bpm=round(self.tempo_bpm(), 2),
            first_measure=self.first_measure,
            last_measure=self.last_measure,
            measure_count=len(numbers),
            part_names=[p.partName or f"Part {i + 1}" for i, p in enumerate(self.parts)],
            hands=self.available_hands(),
            hands_are_guess=self.hands_are_guess,
            duration_seconds=round(self.duration_seconds(), 2),
        )


# ----------------------------------------------------------------------
# Module-level helpers (no state, so they are plain functions)
# ----------------------------------------------------------------------

def tempo_spans(score: stream.Score) -> list[TempoSpan]:
    """Split a score's timeline into stretches of constant tempo.

    Returns [(start_offset, end_offset, quarter_bpm), ...] covering the whole
    score, in order. With no tempo marking at all, it is one span at 120.

    We use music21's `metronomeMarkBoundaries()` on the *flattened* score.
    Flattening merges every part into one timeline, so a marking on any staff
    counts. Two things to watch:

    * BPM is always converted to *quarter notes* per minute. A marking like
      "dotted quarter = 60" in 6/8 means 90 quarter notes per minute, and
      quarter notes are the unit offsets are measured in.
    * A text-only marking ("Allegro") may have no number. music21 then
      returns None, and we use the default.
    """
    spans: list[TempoSpan] = []
    for start, end, mark in score.flatten().metronomeMarkBoundaries():
        bpm = mark.getQuarterBPM() if mark is not None else None
        spans.append((_to_float(start), _to_float(end), float(bpm) if bpm else DEFAULT_BPM))
    if not spans:
        spans.append((0.0, float(score.highestTime), DEFAULT_BPM))
    return spans


def _as_score(parsed: stream.Stream) -> stream.Score:
    """Return `parsed` as a single Score, whatever music21 handed us.

    `converter.parse` usually returns a Score, but not always:
      * An `Opus` is a collection of several scores (some MusicXML files hold
        more than one piece). We take the first.
      * A bare `Part` (or plain Stream) comes back from tinyNotation and some
        simple files. We wrap it in a Score so `Piece` has one shape to deal
        with.
    """
    if isinstance(parsed, stream.Opus):
        scores = list(parsed.scores)
        return scores[0] if scores else stream.Score()
    if isinstance(parsed, stream.Score):
        return parsed
    wrapper = stream.Score()
    wrapper.insert(0, parsed)
    return wrapper


def _remove_tempo_marks(s: stream.Stream) -> None:
    """Delete every MetronomeMark anywhere inside `s` (in place)."""
    # Collect first, then remove: changing a stream while iterating over it
    # skips elements.
    marks = list(s.recurse().getElementsByClass(tempo.MetronomeMark))
    for mark in marks:
        site = mark.activeSite
        if site is not None:
            site.remove(mark)


def _remove_repeat_signs(s: stream.Stream) -> None:
    """Delete every repeat instruction inside `s` (in place).

    Repeats are written three ways in a score, and music21's repeat expander
    looks at all three:

    * Repeat *barlines*: the thick double bar with two dots. Stored as the
      measure's `leftBarline`/`rightBarline`. Replaced with a plain barline.
    * Repeat *expressions*: text instructions like "D.C. al Fine",
      "Segno", "Coda". Stored as elements inside measures.
    * Volta *brackets* ("1." / "2." endings): `RepeatBracket` spanners,
      stored alongside the measures they span.
    """
    for measure in s.recurse().getElementsByClass(stream.Measure):
        if isinstance(measure.leftBarline, bar.Repeat):
            measure.leftBarline = None
        if isinstance(measure.rightBarline, bar.Repeat):
            measure.rightBarline = bar.Barline("regular")

    unwanted = list(s.recurse().getElementsByClass((repeat.RepeatExpression, spanner.RepeatBracket)))
    for element in unwanted:
        site = element.activeSite
        if site is not None:
            site.remove(element)


def _to_float(value: float | Fraction) -> float:
    """music21 uses Fractions for durations like triplets (1/3). JSON and
    arithmetic with floats are simpler, and the rounding error is far below
    anything audible."""
    return float(value)
