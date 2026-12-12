"""Reading a document's maths with the page reader (decision records 26,
31 and 36).

Purpose
-------
A PDF's text layer keeps the prose but loses the maths: a matrix becomes a
row of numbers, λ² becomes "λ2". A small local model made for reading
documents (LLMProvider.reader(), record 36) reads a page's image and writes
it out with its maths in LaTeX, in about ten seconds a page. The page's
figures are painted out of what it sees: each is read on its own. Every
page that sets maths in maths fonts is read as part of reading the document
(record 31): its reading job, one step per page, comes after the first
reading of the text, so the text is there to read at once.

Each page is read whole, and if what comes back disagrees with the page's
text layer (app/transcription.py), again piece by piece (record 37): the
page is cut along rows with no ink, and each piece, seen larger, is read and
checked on its own. A piece that still disagrees keeps the PDF's own text
there, and the rest of the page its reading: one wrong formula costs its
piece, not the page. A page none of whose pieces agree keeps its text
layer, and the update says why.

The pages read are kept per version of the file. After the pages, the
document is read again; reading it uses every page read so far in place of
its text layer, and what follows redoes only what changed (record 17). A
reading stopped part way keeps the pages it read, and reading the document
again later reads the rest.
"""

import logging
import time
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import pymupdf
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import parsing, prompting, storage, transcription
from app.db import SessionFactory
from app.llm import LLMError, LLMProvider, UnusableAnswer
from app.models import Document, DocumentPage, MaterialUpdate, PageTranscription

logger = logging.getLogger(__name__)

PROMPT = ("page_transcription", "v2")  # the page reader's own (record 36)
PROMPT_ID = "/".join(PROMPT)  # as Prompt.id writes it

# --- what there is to read ---------------------------------------------------


def _latest(session: Session, document: Document) -> dict[int, PageTranscription]:
    """The reading in use of each page of the document's current file: the
    newest accepted one, or if none was accepted the newest."""
    rows = session.scalars(
        select(PageTranscription).where(
            PageTranscription.document_id == document.id,
            PageTranscription.sha256 == document.sha256,
        )
    )
    ordered = sorted(rows, key=lambda r: (r.status == "accepted", r.created_at))
    return {row.page_number: row for row in ordered}


def not_read(
    session: Session, document: Document, llm: LLMProvider, pages: list[int]
) -> list[int]:
    """Of the pages of the document's file that set maths, those its page
    reader has not read with this prompt, or not wholly: a page the check
    refused, or one with pieces that keep the PDF's text, is asked again
    whenever the document is read, since the check may have changed and the
    reader takes seconds a page (records 36 and 37)."""
    reader = llm.reader()
    done = {
        row.page_number
        for row in session.scalars(
            select(PageTranscription).where(
                PageTranscription.document_id == document.id,
                PageTranscription.sha256 == document.sha256,
                PageTranscription.model == reader.model_name,
                PageTranscription.prompt_version == PROMPT_ID,
                PageTranscription.status == "accepted",
                PageTranscription.reason.is_(None),
            )
        )
    }
    return [p for p in pages if p not in done]


def _current_pages(session: Session, document: Document) -> dict[int, str]:
    """Each page's text as the document holds it now."""
    return {
        page.page_number: page.content
        for page in session.scalars(
            select(DocumentPage).where(DocumentPage.document_id == document.id)
        )
    }


def _waiting(session: Session, document: Document) -> list[int]:
    """Pages read and accepted whose text is not the page's text yet."""
    current = _current_pages(session, document)
    return [
        p
        for p, row in _latest(session, document).items()
        if row.status == "accepted" and current.get(p) != row.content
    ]


# --- reading one page ------------------------------------------------------------


# The page reader asked about an image of the page, and which part of the
# page it is ("whole", "piece 3"): its answer, and the seconds it took. The
# app asks the model; the maths benchmark answers from the readings it keeps.
# UnusableAnswer when the reader answered nothing usable, as when it kept
# repeating itself: that part is refused, as an answer the check refuses.
Ask = Callable[[bytes, str], tuple[str, float]]


@dataclass(frozen=True)
class Attempt:
    """A page read whole, or in pieces (decision record 37)."""

    # The page as the reader read it, every part as it came back, agreed
    # with or not; None when an answer could not be made page text. The
    # maths benchmark measures how well the reader reads by it.
    reading: transcription.PageText | None
    # What the page becomes: the reading where the check agrees with it, the
    # PDF's own text in the pieces where it does not; None when nothing read
    # is kept.
    page: transcription.PageText | None
    # Why the page read whole was refused, or which pieces keep the PDF's
    # own text and why; None when everything read agrees with it.
    reason: str | None
    seconds: float
    pieces: int = 0  # read in pieces: how many were read
    kept: int = 0  # and how many of those keep the PDF's own text

    @property
    def accepted(self) -> bool:
        """Everything read agrees with the PDF's text."""
        return self.page is not None and self.reason is None


def _judged(
    answer: str, layer: parsing.PageLayer
) -> tuple[transcription.PageText | None, str | None]:
    """The answer as page text, and why the check refuses it, if it does."""
    try:
        page = transcription.page_text(transcription.without_chatter(answer), layer)
    except transcription.Unusable as exc:
        return None, str(exc)
    return page, transcription.check(page, layer).reason


def _asked(
    ask: Ask, image: bytes, part: str, layer: parsing.PageLayer
) -> tuple[transcription.PageText | None, str | None, float]:
    """The part asked of the reader and judged: its page text, why it is
    refused if it is, and the seconds it took. A reader that answered
    nothing usable has that part refused, never the whole document's
    reading failed: one page the model loops on must not stop the rest."""
    started = time.perf_counter()
    try:
        answer, seconds = ask(image, part)
    except UnusableAnswer as exc:
        return None, str(exc), time.perf_counter() - started
    page, reason = _judged(answer, layer)
    return page, reason, seconds


def read_whole(path: Path, page_number: int, ask: Ask) -> Attempt:
    """The page read whole, its figures painted out of what the reader sees
    and not asked of it (record 36), and checked."""
    hidden = parsing.hidden_figures(path, page_number)
    layer = parsing.page_layer(path, page_number, hidden)
    image = parsing.page_image(path, page_number, None, hidden)
    page, reason, seconds = _asked(ask, image, "whole", layer)
    return Attempt(page, page if reason is None else None, reason, seconds)


def read_in_pieces(
    path: Path,
    page_number: int,
    ask: Ask,
    texts: Callable[[], Iterable[str]] = tuple,
) -> Attempt:
    """The page read again piece by piece (decision record 37): cut along
    rows with no ink (parsing.page_pieces), each piece seen larger, read on
    its own and checked against the PDF's text inside it. A piece the check
    refuses keeps the PDF's own text, as the parser reads it there: one
    wrong formula costs its piece, not the page. A piece with nothing a
    reading must have, as a running header, is not read. texts, the
    document's other pages, rejoin words broken at a line's end in the text
    kept. None is kept when no piece agrees."""
    hidden = parsing.hidden_figures(path, page_number)
    own: parsing.ParsedPage | None = None
    parts, readings, refused, seconds, read = [], [], [], 0.0, 0
    for number, piece in enumerate(parsing.page_pieces(path, page_number, hidden), 1):
        layer = parsing.page_layer(path, page_number, hidden, piece.area)
        if not layer.required.strip():
            continue
        read += 1
        image = parsing.page_image(path, page_number, piece.view, hidden)
        page, reason, took = _asked(ask, image, f"piece {number}", layer)
        seconds += took
        readings.append(page)
        if page is not None and reason is None:
            parts.append(page)
            continue
        refused.append(f"Piece {number}: {reason}")
        if own is None:
            own = parsing.text_layer_page(path, page_number, texts())
        parts.append(_own_text(own, piece.area, hidden))
    reading = (
        transcription.joined([r for r in readings if r is not None])
        if read and None not in readings
        else None
    )
    if not read or len(refused) == read:
        first = refused[0] if refused else None
        return Attempt(reading, None, first, seconds, read, read)
    reason = (
        f"{len(refused)} of {read} pieces keep the PDF's own text. " + " ".join(refused)
        if refused
        else None
    )
    page = transcription.joined(parts)
    return Attempt(reading, page, reason, seconds, read, len(refused))


def _own_text(
    page: parsing.ParsedPage, area: parsing.Box, hidden: Sequence[parsing.Box]
) -> transcription.PageText:
    """The paragraphs of the page as the parser reads it whose centre lies
    in the area, but for those in a hidden figure, which the reader was not
    shown either: what the page shows there when it is not read."""
    kept = [
        b
        for b in page.blocks
        if b.box is not None
        and parsing.centre(b.box) in pymupdf.Rect(area)
        and not parsing.in_hidden(b.box, hidden)
    ]
    return transcription.joined(
        [
            transcription.PageText(
                page.text[b.start : b.end],
                (replace(b, start=0, end=b.end - b.start, box=None),),
            )
            for b in kept
        ]
    )


@dataclass(frozen=True)
class _Reading:
    status: str
    page: transcription.PageText | None
    reason: str | None
    attempts: int
    seconds: float


def _read(
    llm: LLMProvider,
    path: Path,
    page_number: int,
    texts: Callable[[], Iterable[str]] = tuple,
) -> _Reading:
    """Read a page whole, and if the check refuses that, again in pieces
    (record 37): accepted when anything read is kept, even if some pieces
    keep the PDF's text, and reason then says which. A part the reader
    answered nothing usable for is refused like any other. Any other
    LLMError, the model unreachable or too slow, is left to the job, which
    tries again later: every page would fail alike."""
    prompt = prompting.render(*PROMPT)

    def ask(image: bytes, part: str) -> tuple[str, float]:
        answer = llm.transcribe(prompt, image)
        return answer.value, answer.seconds

    whole = read_whole(path, page_number, ask)
    if whole.accepted:
        return _Reading("accepted", whole.page, None, 1, whole.seconds)
    pieces = read_in_pieces(path, page_number, ask, texts)
    seconds = whole.seconds + pieces.seconds
    if pieces.page is None:
        return _Reading("rejected", None, pieces.reason or whole.reason, 2, seconds)
    return _Reading("accepted", pieces.page, pieces.reason, 2, seconds)


def _tally(
    session: Session,
    update_id: uuid.UUID | None,
    page_number: int,
    status: str,
    total: int,
) -> None:
    """Record the page on the update's maths step: which pages were read
    and which kept their text, so far."""
    if update_id is None:
        return
    update = session.get(MaterialUpdate, update_id, with_for_update=True)
    if update is None or update.status != "running":
        return
    steps = []
    for step in update.steps:
        if step["name"] == "maths":
            tally = step.get("result") or {"read": [], "kept": []}
            read, kept = set(tally["read"]), set(tally["kept"])
            (read if status == "accepted" else kept).add(page_number)
            kept -= read
            step = {
                **step,
                "state": "running",
                "detail": (
                    f"Page {page_number}, {len(read) + len(kept)} of {total}: "
                    f"{len(read)} read, {len(kept)} keep the PDF's own text."
                ),
                "result": {"read": sorted(read), "kept": sorted(kept)},
            }
        steps.append(step)
    update.steps = steps


def transcribe_page(
    session_factory: SessionFactory,
    document_id: uuid.UUID,
    page_number: int,
    llm: LLMProvider,
    update_id: uuid.UUID | None = None,
    total: int = 1,
) -> str | None:
    """A job step: read one page's maths with the page reader (record 36),
    unless this version of the file was read wholly already. A page refused,
    or read with pieces that keep the PDF's text, is asked again, and its
    new reading replaces the old; but a page refused now keeps the pieces
    it read before (record 37). Returns accepted or rejected, or None if
    the document is gone or being read meanwhile."""
    reader = llm.reader()
    with session_factory() as session:
        document = session.get(Document, document_id)
        if document is None or document.status != "ready":
            return None
        sha256 = document.sha256
        path = storage.document_path(document.environment_id, document.id)
        known = session.scalar(
            select(PageTranscription).where(
                PageTranscription.document_id == document_id,
                PageTranscription.sha256 == sha256,
                PageTranscription.page_number == page_number,
                PageTranscription.model == reader.model_name,
                PageTranscription.prompt_version == PROMPT_ID,
            )
        )
        status = known.status if known is not None else None
        wholly = status == "accepted" and known is not None and known.reason is None
        earlier = known.id if known is not None else None

    def texts() -> list[str]:
        """The document's pages as it holds them now."""
        with session_factory() as session:
            return list(
                session.scalars(
                    select(DocumentPage.content).where(
                        DocumentPage.document_id == document_id
                    )
                )
            )

    reading: _Reading | None = None
    if not wholly:
        try:
            reading = _read(reader, path, page_number, texts)
        except LLMError as exc:
            with session_factory() as session:
                update = (
                    session.get(MaterialUpdate, update_id, with_for_update=True)
                    if update_id
                    else None
                )
                if update is not None and update.status == "running":
                    update.steps = [
                        {**s, "state": "failed", "detail": str(exc)}
                        if s["name"] == "maths"
                        else s
                        for s in update.steps
                    ]
                    session.commit()
            raise
        except parsing.ParseError:
            return None  # the file went away meanwhile
        if reading.status == "rejected" and status == "accepted":
            # Refused now, where pieces of it were read before: those stay.
            reading = None
    if reading is not None:
        status = reading.status
        with session_factory() as session:
            replaced = (
                session.get(PageTranscription, earlier) if earlier is not None else None
            )
            if replaced is not None:
                session.delete(replaced)
                session.flush()
            session.add(
                PageTranscription(
                    document_id=document_id,
                    sha256=sha256,
                    page_number=page_number,
                    status=reading.status,
                    content=reading.page.text if reading.page else None,
                    # Each paragraph as [start, end, heading, marks]: where
                    # the model set it bold or italic (record 33). Rows kept
                    # before that have no marks.
                    blocks=(
                        [
                            [b.start, b.end, b.is_heading, [list(m) for m in b.marks]]
                            for b in reading.page.blocks
                        ]
                        if reading.page
                        else None
                    ),
                    reason=reading.reason,
                    attempts=reading.attempts,
                    model=reader.model_name,
                    prompt_version=PROMPT_ID,
                    seconds=reading.seconds,
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()  # read at the same moment by another job
        logger.info(
            "Page %s %s",
            page_number,
            reading.status,
            extra={"page": page_number, "reason": reading.reason},
        )

    assert status is not None  # read now, or kept from before
    with session_factory() as session:
        _tally(session, update_id, page_number, status, total)
        session.commit()
    return status


# --- putting the pages in place -------------------------------------------------


def apply(
    session_factory: SessionFactory, document_id: uuid.UUID, found: int = 0
) -> dict | None:
    """A step of reading the document again after its maths was read: put
    it back in the queue to be read if any page read differs from the
    page's text now. Returns the pages read, those of them read in part
    (record 37), and those kept, for the update, and how many of the found
    were not read at all, as when the reading was stopped; None if the
    document is gone."""
    with session_factory() as session:
        document = session.get(
            Document, document_id, with_for_update=True, populate_existing=True
        )
        if document is None:
            return None
        latest = _latest(session, document)
        changed = _waiting(session, document)
        if changed and document.status == "ready":
            document.status = "uploaded"
            document.error = None
        session.commit()
        return {
            "read": sorted(p for p, r in latest.items() if r.status == "accepted"),
            # Read with pieces that keep the PDF's own text, and which.
            "in_part": {
                str(p): r.reason
                for p, r in sorted(latest.items())
                if r.status == "accepted" and r.reason
            },
            "kept": {
                str(p): r.reason
                for p, r in sorted(latest.items())
                if r.status == "rejected"
            },
            "not_read": max(0, found - len(latest)),
            "changed": len(changed),
        }


def _block(stored: list) -> parsing.ParsedBlock:
    """A paragraph of a stored transcription, with its marks if it has any."""
    start, end, heading, *rest = stored
    marks = tuple((s, e, kind) for s, e, kind in rest[0]) if rest else ()
    return parsing.ParsedBlock(start, end, bool(heading), marks=marks)


def with_transcriptions(
    session: Session, document: Document, parsed: parsing.ParsedDocument
) -> parsing.ParsedDocument:
    """The parsed document with each page whose maths was read, and
    accepted, in its read form."""
    accepted = {
        p: row
        for p, row in _latest(session, document).items()
        if row.status == "accepted" and row.content is not None
    }
    if not accepted:
        return parsed
    pages = [
        parsing.ParsedPage(
            number=page.number,
            text=accepted[page.number].content or "",
            blocks=tuple(
                _block(stored) for stored in accepted[page.number].blocks or []
            ),
        )
        if page.number in accepted
        else page
        for page in parsed.pages
    ]
    return parsing.ParsedDocument(pages=pages, repaired=parsed.repaired)
