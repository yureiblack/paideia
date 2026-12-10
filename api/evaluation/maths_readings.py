"""The model's readings of the maths lectures' pages, kept so the benchmark
can be scored again without the model.

Purpose
-------
Reading a page takes the page reader seconds, and at temperature 0 the same
image always gets the same answer. So every answer is kept in
docs/evaluation/maths/readings.json with what produced it: the lecture, the
page, which part of the page ("whole", or "piece 3" of the page read in
pieces), the SHA-256 of the image the model saw, the model and the prompt
version. A run asks the model only for an image it has no answer for;
changing the check, the comparison or the report never needs the model
again.

Each page is read both ways the app reads it (app/services/maths_reading.py),
by the app's own functions: whole, and in pieces, each seen larger (decision
record 37). The app reads a page in pieces only when the whole page fails
its check; the benchmark reads every page both ways, so that both attempts
can be measured on every page, and works out from them what the app would
have done.
"""

import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import pymupdf

from app import prompting
from app.llm import LLMProvider
from app.services import maths_reading
from evaluation import maths_corpus

READINGS = maths_corpus.ROOT / "docs" / "evaluation" / "maths" / "readings.json"
# As the app asks (app/services/maths_reading.py): the page reader's prompt.
PROMPT, PROMPT_ID = maths_reading.PROMPT, maths_reading.PROMPT_ID


@dataclass(frozen=True)
class Reading:
    lecture: str  # its filename, such as 04-limits-derivatives-integrals.pdf
    page: int
    part: str  # "whole", or "piece 3"
    image: str  # SHA-256 of the PNG the model saw
    model: str
    prompt: str
    seconds: float
    answer: str


class NotRead(Exception):
    """A part of a page the model has not read with this prompt."""


def _order(part: str) -> int:
    """The whole page first, then its pieces in order."""
    found = re.fullmatch(r"piece (\d+)", part)
    return int(found.group(1)) if found else 0


def load(path: Path = READINGS) -> list[Reading]:
    if not path.exists():
        return []
    return [Reading(**r) for r in json.loads(path.read_text(encoding="utf-8"))]


def kept_by(model: str, path: Path = READINGS) -> list[Reading]:
    """The kept readings this model made with the current prompt: what a
    run without --read scores. The file keeps earlier readers' readings too
    (decision record 36), and those are never mixed in."""
    return [r for r in load(path) if (r.model, r.prompt) == (model, PROMPT_ID)]


def save(readings: list[Reading], path: Path = READINGS) -> None:
    ordered = sorted(
        readings, key=lambda r: (r.lecture, r.page, _order(r.part), r.model, r.prompt)
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([asdict(r) for r in ordered], indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def answers(readings: list[Reading]) -> maths_reading.Ask:
    """The page reader as the kept readings answer for it: by the image it
    was shown. NotRead for an image none of them is of."""
    by_image = {r.image: r for r in readings}

    def ask(image: bytes, part: str) -> tuple[str, float]:
        found = by_image.get(hashlib.sha256(image).hexdigest())
        if found is None:
            raise NotRead(part)
        return found.answer, found.seconds

    return ask


@dataclass
class _Kept:
    """The kept readings, as a run adds to them and saves them."""

    path: Path
    readings: list[Reading]

    def __post_init__(self) -> None:
        self.known = {(r.image, r.model, r.prompt): r for r in self.readings}

    def put(self, reading: Reading) -> None:
        self.known[(reading.image, reading.model, reading.prompt)] = reading
        if reading not in self.readings:
            self.readings = [r for r in self.readings if _key(r) != _key(reading)]
            self.readings.append(reading)
            save(self.readings, self.path)

    def drop(self, stale: list[Reading]) -> None:
        if stale:
            self.readings = [r for r in self.readings if r not in stale]
            save(self.readings, self.path)


def _key(r: Reading) -> tuple:
    return (r.lecture, r.page, r.part, r.model, r.prompt)


def read_all(
    pdfs: dict[str, Path],
    llm: LLMProvider,
    path: Path = READINGS,
    progress: Callable[[str], None] = print,
    only: dict[str, list[int]] | None = None,
) -> list[Reading]:
    """Every part of every page of the given PDFs (or of the pages named in
    only) the app would show its page reader (LLMProvider.reader()), whole
    and in pieces, read by it: from the kept readings where the same image
    was read by the same model with the same prompt. New readings are saved
    as they come, so a run that is stopped loses at most one part; the kept
    readings of parts a page no longer has, as after a change to how pages
    are cut, are dropped."""
    reader = llm.reader()
    kept = _Kept(path, load(path))
    wanted: list[Reading] = []
    for lecture, pdf in sorted(pdfs.items()):
        with pymupdf.open(pdf) as document:
            pages = document.page_count
        for page in (only or {}).get(lecture) or range(1, pages + 1):
            these = _read_page(reader, kept, lecture, pdf, page, progress)
            parts = {r.part for r in these}
            kept.drop(
                [
                    r
                    for r in kept.readings
                    if (r.lecture, r.page, r.model, r.prompt)
                    == (lecture, page, reader.model_name, PROMPT_ID)
                    and r.part not in parts
                ]
            )
            wanted += these
    return wanted


def _read_page(
    reader: LLMProvider,
    kept: _Kept,
    lecture: str,
    pdf: Path,
    page: int,
    progress: Callable[[str], None],
) -> list[Reading]:
    """Each part of the page the app would show the reader, read."""
    prompt = prompting.render(*PROMPT)
    these: list[Reading] = []

    def ask(png: bytes, part: str) -> tuple[str, float]:
        digest = hashlib.sha256(png).hexdigest()
        found = kept.known.get((digest, reader.model_name, PROMPT_ID))
        if found is None:
            started = time.perf_counter()
            answer = reader.transcribe(prompt, png)
            progress(
                f"{lecture} page {page} {part}: {answer.seconds:.1f} s "
                f"({time.perf_counter() - started:.1f} s with waiting)"
            )
            seconds, value = round(answer.seconds, 1), answer.value
        else:
            seconds, value = found.seconds, found.answer
        reading = Reading(
            lecture, page, part, digest, reader.model_name, PROMPT_ID, seconds, value
        )
        kept.put(reading)
        these.append(reading)
        return reading.answer, reading.seconds

    maths_reading.read_whole(pdf, page, ask)
    maths_reading.read_in_pieces(pdf, page, ask)
    return these
