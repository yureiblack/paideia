"""Document summaries: written by the language model, cited, and kept.

Purpose
-------
The model is given the document's passages, numbered [1], [2] and so on in
reading order, and asked for an overview and a few key points, each citing
the numbers of the passages it rests on. The numbers are short and easy for a
model to copy, unlike chunk ids, and the answer's shape only allows numbers
it was actually given. Each number is then turned back into its passage's
Citation, the same object search results carry (decision record 07).

A document that fits one request is summarized in one call. A longer one is
cut into sections that each fit, every section is summarized on its own,
keeping the document-wide passage numbers, and one more call combines the
sections' notes into the summary of the whole, citing only numbers the notes
cited (decision record 08).

Summaries are stored in generated_artifacts and written in the background as
soon as a document is read (decision record 09). Each is identified by what
it was written from: the document's text (source_version), the model and the
prompt versions. The same again finds the existing summary; anything new is
written as a new one, and the old ones are kept.
"""

import hashlib
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import maths, prompting
from app.db import SessionFactory
from app.llm import (
    ONE_AT_A_TIME,
    LLMError,
    LLMProvider,
    TooLong,
    UnusableAnswer,
    estimated_tokens,
)
from app.models import Document, DocumentChunk, Environment, GeneratedArtifact
from app.schemas import Citation, SummaryPoint, SummaryRead
from app.services import sources

logger = logging.getLogger(__name__)

ARTIFACT_TYPE = "document_summary"
SUMMARY_PROMPT = ("document_summary", "v2")
COMBINE_PROMPT = ("combine_summaries", "v2")

MIN_POINTS, MAX_POINTS = 3, 7
MAX_SOURCES = 4  # passages one key point may cite

# How much text one request carries, in tokens as llm.estimated_tokens
# counts them: 10,000 of passages, or of notes to combine, plus the
# instructions and the answer, stay within the default 16,384-token context.
# A part that fills it all the same is split in two (decision record 38).
SECTION_TOKENS = 10_000

# How long a summary may be generating before asking again treats it as
# abandoned, by a server restart for example. Longer than documents'
# processing timeout, since a long document takes many model calls.
STALE_GENERATING = timedelta(hours=1)


# Where an artifact written part by part keeps each part's answer as it
# comes, and says which parts were set aside (metadata_json).
KEPT = "sections_kept"
SET_ASIDE = "set_aside"


class NotReadyToSummarize(Exception):
    """The document has not been read successfully yet."""


class Kept:
    """The parts of a summary or of a concept extraction answered so far,
    kept on its artifact as each answer comes, by the passages the part
    holds ("115-142"; "combined 1-230" for notes combined). Work stopped part
    way, by an error or by the worker stopping, resumes at the first part
    without an answer, not at the first part: a long book is hours of the
    model's work. An artifact is one text, model and prompt, so its parts
    are always the same ones. Writing one also marks the artifact as alive,
    so a long summary is never taken for abandoned while it is written."""

    def __init__(
        self,
        session_factory: SessionFactory,
        artifact_id: uuid.UUID,
        kept: dict | None,
    ):
        self._session_factory = session_factory
        self._artifact_id = artifact_id
        self._kept: dict[str, dict] = dict(kept or {})

    def get(self, part: str) -> tuple[Any, float] | None:
        """The part's answer and the seconds it took, if kept."""
        found = self._kept.get(part)
        return (found["answer"], found["seconds"]) if found else None

    def keep(self, part: str, answer: Any, seconds: float) -> None:
        self._kept[part] = {"answer": answer, "seconds": round(seconds, 1)}
        with self._session_factory() as session:
            artifact = session.get(
                GeneratedArtifact, self._artifact_id, with_for_update=True
            )
            if artifact is None or artifact.status != "generating":
                return  # its document was deleted meanwhile
            artifact.metadata_json = {**artifact.metadata_json, KEPT: dict(self._kept)}
            session.commit()


def part_key(numbers: Sequence[int]) -> str:
    """A part of the document by the passages it holds, as Kept keeps it."""
    return f"{numbers[0]}-{numbers[-1]}"


def set_aside_entry(numbers: Sequence[int], why: str) -> dict:
    """A part the model gave no usable answer for, as metadata records it."""
    return {"passages": [numbers[0], numbers[-1]], "reason": why}


def split(part: list) -> tuple[list, list]:
    """A part too long for one request, in two halves."""
    half = len(part) // 2
    return part[:half], part[half:]


def set_aside_text(entries: Sequence[dict]) -> str:
    """The sections set aside, in a sentence: "Left out: passages 120 to 180
    (the model kept repeating itself)."; empty if none."""
    if not entries:
        return ""
    parts = [
        f"passages {e['passages'][0]} to {e['passages'][1]} "
        f"({e['reason'].rstrip('.')[0].lower()}{e['reason'].rstrip('.')[1:]})"
        for e in entries
    ]
    return "Left out, as the model gave no usable answer: " + "; ".join(parts) + "."


def answer_schema(numbers: Sequence[int], sources: str) -> type[BaseModel]:
    """The shape the model must answer in, allowing only the given passage
    numbers. Ollama constrains generation to this shape, so a number the model
    was not given cannot be written at all; validation checks it again.

    sources is what the model was given to write from. The overview's maths
    must be found there (decision record 26): one it worked out instead
    makes the answer malformed, and the model is asked again.

    A run of consecutive numbers becomes a range, any other set a list of
    allowed values. Every list has a limit, without which a constrained model
    can keep writing until its context is full.
    """
    if list(numbers) == list(range(numbers[0], numbers[-1] + 1)):
        Number = Annotated[int, Field(ge=numbers[0], le=numbers[-1])]
    else:
        # A Literal of values known only at run time: pydantic reads it, but
        # the checker cannot, and takes Number to be the int above.
        Number = Literal[tuple(numbers)]  # type: ignore[misc, assignment]

    class KeyPoint(BaseModel):
        # Formulas in the stored form (decision record 24). A point whose
        # formula would not render, or whose maths its sources do not show
        # (record 26), is dropped later, by renderable().
        point: Annotated[str, AfterValidator(maths.from_model)]
        sources: list[Number] = Field(min_length=1, max_length=MAX_SOURCES)

    def quoted(overview: str) -> str:
        if missing := maths.unquoted(overview, sources):
            raise ValueError(f"Maths not in its sources: {missing[0]}")
        return overview

    class Answer(BaseModel):
        # The overview cannot be dropped: a formula in it that would not
        # render, or that its sources do not show, makes the answer
        # malformed, and the model is asked again.
        overview: Annotated[
            str, AfterValidator(maths.from_model_checked), AfterValidator(quoted)
        ]
        key_points: list[KeyPoint] = Field(
            min_length=min(MIN_POINTS, len(numbers)), max_length=MAX_POINTS
        )

    return Answer


def renderable(key_points: Sequence, sources: str) -> list:
    """The key points whose formulas render and are found in the sources
    the model wrote from (decision record 26). The others are dropped and
    logged: one broken or worked-out formula is not worth writing a summary
    again."""
    kept = []
    for kp in key_points:
        missing = maths.unquoted(kp.point, sources)
        reason = maths.problem(kp.point) or (
            f"maths not in its sources ({missing[0]})" if missing else None
        )
        if reason:
            logger.warning("Dropped a key point: %s: %r", reason, kp.point)
        else:
            kept.append(kp)
    return kept


def _sections(chunks: Sequence[DocumentChunk]) -> list[list[tuple[int, DocumentChunk]]]:
    """The chunks, numbered from 1, cut into runs that each fit one request."""
    sections: list[list[tuple[int, DocumentChunk]]] = [[]]
    size = 0
    for number, chunk in enumerate(chunks, start=1):
        tokens = estimated_tokens(sources.with_heading(chunk))
        if sections[-1] and size + tokens > SECTION_TOKENS:
            sections.append([])
            size = 0
        sections[-1].append((number, chunk))
        size += tokens
    return sections


def _points_text(answer) -> str:
    return "\n".join(
        f"- {kp.point} [{', '.join(map(str, kp.sources))}]" for kp in answer.key_points
    )


@dataclass(frozen=True)
class _Point:
    point: str
    sources: list[int]


@dataclass(frozen=True)
class _Notes:
    """A section's answer, validated, as the summary is written from it: kept
    on the artifact as it is, and read back without being validated again."""

    overview: str
    key_points: list[_Point]

    @classmethod
    def of(cls, answer: Any) -> "_Notes":
        return cls(
            answer.overview,
            [_Point(kp.point, list(kp.sources)) for kp in answer.key_points],
        )

    @classmethod
    def load(cls, kept: dict) -> "_Notes":
        return cls(kept["overview"], [_Point(**p) for p in kept["key_points"]])

    def dump(self) -> dict:
        return {
            "overview": self.overview,
            "key_points": [
                {"point": p.point, "sources": p.sources} for p in self.key_points
            ],
        }


@dataclass(frozen=True)
class Plan:
    """What a summary of the document, as it is now, would read and use."""

    chunks: list[DocumentChunk]
    sections: list[list[tuple[int, DocumentChunk]]]
    source_version: str
    prompt_version: str  # every prompt version, in order, comma-separated
    problem: str | None  # why it cannot be written, if it cannot


def plan(session: Session, document: Document) -> Plan:
    """The passages, sections, prompts and fingerprint of a summary of the
    document as it is now. Nothing is written."""
    if document.status != "ready":
        raise NotReadyToSummarize("This document has not been read yet.")
    chunks = list(
        session.scalars(
            select(DocumentChunk)
            # A figure's passage is what is written in it, checked against
            # the figure; the model's description is in no passage (31).
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.ordinal)
        )
    )
    sections = _sections(chunks) if chunks else []
    prompts = [SUMMARY_PROMPT] + ([COMBINE_PROMPT] if len(sections) > 1 else [])
    fingerprint = f"{document.sha256}:" + ",".join(str(c.id) for c in chunks)
    # No document is too long: its notes are combined in rounds (record 38).
    problem = None if chunks else "This document has no text to summarize."
    return Plan(
        chunks=chunks,
        sections=sections,
        source_version=hashlib.sha256(fingerprint.encode()).hexdigest(),
        prompt_version=",".join(f"{name}/{version}" for name, version in prompts),
        problem=problem,
    )


def _find(session: Session, document: Document, plan_: Plan, model: str):
    return session.scalar(
        select(GeneratedArtifact).where(
            GeneratedArtifact.document_id == document.id,
            GeneratedArtifact.artifact_type == ARTIFACT_TYPE,
            GeneratedArtifact.source_version == plan_.source_version,
            GeneratedArtifact.model_name == model,
            GeneratedArtifact.prompt_version == plan_.prompt_version,
        )
    )


def current_summary(
    session: Session, document: Document, llm: LLMProvider
) -> GeneratedArtifact | None:
    """The summary of the document as it is now, by this model with these
    prompts, if one has been asked for."""
    if document.status != "ready":
        return None
    return _find(session, document, plan(session, document), llm.model_name)


def request_summary(
    session: Session, document: Document, llm: LLMProvider
) -> tuple[GeneratedArtifact, bool]:
    """Make sure a summary of the document as it is now exists or is coming.

    Returns the summary's row and whether it must be written now. The same
    document, text, model and prompts always find the same row, so asking
    twice never writes twice. A failed attempt is tried again in its own row;
    so is one abandoned while generating, by a server restart for example. A
    document that cannot be summarized at all gets a failed row with the
    reason, which asking again does not change.
    """
    plan_ = plan(session, document)
    artifact = _find(session, document, plan_, llm.model_name)
    if artifact is None:
        artifact = GeneratedArtifact(
            environment_id=document.environment_id,
            document_id=document.id,
            artifact_type=ARTIFACT_TYPE,
            source_version=plan_.source_version,
            model_name=llm.model_name,
            prompt_version=plan_.prompt_version,
            status="failed" if plan_.problem else "pending",
            error=plan_.problem,
            metadata_json={
                "passages": len(plan_.chunks),
                "sections": len(plan_.sections),
            },
        )
        session.add(artifact)
        try:
            session.commit()
        except IntegrityError:
            # Another request created the same row a moment ago: use that.
            session.rollback()
            return _find(session, document, plan_, llm.model_name), False
        return artifact, plan_.problem is None
    abandoned = (
        artifact.status == "generating"
        and datetime.now(UTC) - artifact.updated_at > STALE_GENERATING
    )
    if (artifact.status == "failed" and plan_.problem is None) or abandoned:
        artifact.status, artifact.error = "pending", None
        session.commit()
        return artifact, True
    return artifact, False


@dataclass(frozen=True)
class _Part:
    """A stretch of the document as the summary is written from it: its
    passage numbers, the text its notes were written from (its passages, or
    the notes it combines), and its notes."""

    numbers: list[int]
    sources: str
    notes: _Notes

    def text(self, label: str) -> str:
        return (
            f"{label} (passages {self.numbers[0]} to {self.numbers[-1]})\n"
            f"Overview: {self.notes.overview}\nKey points:\n{_points_text(self.notes)}"
        )


def _notes_text(parts: Sequence[_Part]) -> str:
    return "\n\n".join(p.text(f"Section {i}") for i, p in enumerate(parts, start=1))


def _groups(parts: list[_Part]) -> list[list[_Part]]:
    """The parts, in order, in runs whose notes fit one combining request,
    and never fewer than two to a run, so each round leaves fewer parts:
    two parts' notes, each one answer long, always fit."""
    groups: list[list[_Part]] = [[]]
    size = 0
    for part in parts:
        tokens = estimated_tokens(part.text("Section 99"))
        if len(groups[-1]) > 1 and size + tokens > SECTION_TOKENS:
            groups.append([])
            size = 0
        groups[-1].append(part)
        size += tokens
    return groups


def _compose(
    filename: str,
    sections: list[list[tuple[int, str]]],
    citations: list[Citation],
    llm: LLMProvider,
    kept: Kept | None = None,
) -> tuple[dict, float, list[dict]]:
    """Ask the model for the summary: one call per section, then the
    sections' notes combined, in one call if they fit it, else in rounds, a
    group that fits at a time, until one is left (decision record 38).

    Every answer is kept as it comes, and a part kept already is not asked
    again. A part that fills the model's context is split in two. A section
    the model answers nothing usable for, after its tries, is set aside and
    the summary written from the others: one stubborn stretch of a book must
    not cost the rest. Returns the content, the seconds the model took and
    the parts set aside. Works on plain values, so no database work waits
    on it."""

    def ask(prompt: tuple[str, str], numbers: Sequence[int], sources: str, **values):
        rendered = prompting.render(
            *prompt,
            filename=filename,
            min_points=min(MIN_POINTS, len(numbers)),
            max_points=MAX_POINTS,
            **values,
        )
        return llm.generate_structured(rendered, answer_schema(numbers, sources))

    seconds = 0.0

    def answered(
        key: str,
        prompt: tuple[str, str],
        numbers: Sequence[int],
        sources: str,
        **values,
    ) -> _Notes:
        """The part's notes, kept from before, or asked for now and kept."""
        nonlocal seconds
        before = kept.get(key) if kept is not None else None
        if before is not None:
            notes, took = _Notes.load(before[0]), before[1]
        else:
            generated = ask(prompt, numbers, sources, **values)
            notes, took = _Notes.of(generated.value), generated.seconds
            if kept is not None:
                kept.keep(key, notes.dump(), took)
        seconds += took
        return notes

    parts: list[_Part] = []
    set_aside: list[dict] = []
    todo = [list(section) for section in sections]
    while todo:
        section = todo.pop(0)
        numbers = [n for n, _ in section]
        text = "\n\n".join(t for _, t in section)
        passages = maths.for_model("\n\n".join(f"[{n}] {t}" for n, t in section))
        try:
            notes = answered(
                part_key(numbers), SUMMARY_PROMPT, numbers, text, passages=passages
            )
        except TooLong as exc:
            if len(section) > 1:
                todo[:0] = split(section)
            else:
                set_aside.append(set_aside_entry(numbers, str(exc)))
            continue
        except UnusableAnswer as exc:
            set_aside.append(set_aside_entry(numbers, str(exc)))
            continue
        parts.append(_Part(numbers, text, notes))
    if not parts:
        reason = set_aside[0]["reason"]
        raise UnusableAnswer(
            reason
            if len(set_aside) == 1
            else f"No part of the document gave a usable answer: {reason}"
        )

    while len(parts) > 1:
        combined: list[_Part] = []
        groups = _groups(parts)
        while groups:
            group = groups.pop(0)
            if len(group) == 1:
                combined.append(group[0])
                continue
            span = [group[0].numbers[0], group[-1].numbers[-1]]
            cited = sorted(
                {n for p in group for kp in p.notes.key_points for n in kp.sources}
            )
            notes_text = _notes_text(group)
            try:
                notes = answered(
                    "combined " + part_key(span),
                    COMBINE_PROMPT,
                    cited,
                    notes_text,
                    notes=maths.for_model(notes_text),
                )
            except TooLong:
                if len(group) == 2:
                    raise  # two answers' notes: nothing smaller to try
                groups[:0] = split(group)
                continue
            combined.append(_Part(span, notes_text, notes))
        if len(combined) >= len(parts):  # never, as _groups pairs at least
            raise RuntimeError("Combining the sections' notes made no progress.")
        parts = combined

    final = parts[0]
    content = {
        "overview": final.notes.overview,
        "key_points": [
            {
                "text": kp.point,
                "citations": [
                    citations[n - 1].model_dump(mode="json")
                    for n in dict.fromkeys(kp.sources)
                ],
            }
            for kp in renderable(final.notes.key_points, final.sources)
        ],
    }
    return content, round(seconds, 1), set_aside


def document_of(session: Session, artifact: GeneratedArtifact) -> Document:
    """The document of a document's artifact that the caller holds locked.
    Deleting a document deletes its artifacts, which waits for that lock,
    so the document is there for as long as the lock is held."""
    document = (
        session.get(Document, artifact.document_id)
        if artifact.document_id is not None
        else None
    )
    if document is None:
        raise RuntimeError("A locked document artifact has no document.")
    return document


def environment_of(session: Session, artifact: GeneratedArtifact) -> Environment:
    """The environment of an artifact that the caller holds locked, as
    document_of: deleting an environment deletes its artifacts, which waits
    for that lock."""
    environment = session.get(Environment, artifact.environment_id)
    if environment is None:
        raise RuntimeError("A locked artifact has no environment.")
    return environment


def write_summary(
    session_factory: SessionFactory, artifact_id: uuid.UUID, llm: LLMProvider
) -> None:
    """Write a pending summary. Runs as a background task.

    One summary is written at a time in this process: the model serves one
    request at a time well, and many documents arriving together then queue
    instead of competing for memory. The row is claimed under a lock, the
    model works outside any transaction, and the result is stored under the
    lock again, so a summary always ends ready or failed with a reason.
    """
    with ONE_AT_A_TIME:
        with session_factory() as session:
            artifact = session.get(GeneratedArtifact, artifact_id, with_for_update=True)
            if artifact is None or artifact.status != "pending":
                return  # written, or taken, by someone else
            document = document_of(session, artifact)
            plan_ = plan(session, document) if document.status == "ready" else None
            if (
                plan_ is None
                or plan_.source_version != artifact.source_version
                or plan_.prompt_version != artifact.prompt_version
                or llm.model_name != artifact.model_name
            ):
                artifact.status = "failed"
                artifact.error = "The document changed before this summary was written."
                session.commit()
                return
            filename = document.filename
            sections = [
                [(n, sources.with_heading(chunk)) for n, chunk in section]
                for section in plan_.sections
            ]
            citations = sources.cite_all(session, plan_.chunks)
            kept = Kept(session_factory, artifact.id, artifact.metadata_json.get(KEPT))
            artifact.status = "generating"
            session.commit()

        problem, content, seconds = None, None, None
        set_aside: list[dict] = []
        try:
            content, seconds, set_aside = _compose(
                filename, sections, citations, llm, kept
            )
        except LLMError as exc:
            problem = str(exc)
        except Exception:
            logger.exception("Writing summary %s failed", artifact_id)
            problem = "An unexpected error occurred while writing the summary."

        with session_factory() as session:
            artifact = session.get(GeneratedArtifact, artifact_id, with_for_update=True)
            if artifact is None or artifact.status != "generating":
                return  # its document was deleted meanwhile
            if problem is None:
                artifact.status, artifact.content = "ready", content
                metadata = {
                    k: v for k, v in artifact.metadata_json.items() if k != KEPT
                }
                artifact.metadata_json = {
                    **metadata,
                    "seconds": seconds,
                    SET_ASIDE: set_aside,
                }
            else:
                artifact.status, artifact.error = "failed", problem
            session.commit()


def summarize_when_ready(
    session_factory: SessionFactory, document_id: uuid.UUID, llm: LLMProvider
) -> None:
    """After processing: make sure the document has a summary, and write it if
    it needs writing. Runs as a background task; does nothing for a document
    that did not end up ready."""
    with session_factory() as session:
        document = session.get(Document, document_id)
        if document is None or document.status != "ready":
            return
        artifact, write_now = request_summary(session, document, llm)
        artifact_id = artifact.id
    if write_now:
        write_summary(session_factory, artifact_id, llm)


def history(session: Session, document: Document) -> list[GeneratedArtifact]:
    """Every summary of the document ever asked for, newest first."""
    return list(
        session.scalars(
            select(GeneratedArtifact)
            .where(
                GeneratedArtifact.document_id == document.id,
                GeneratedArtifact.artifact_type == ARTIFACT_TYPE,
            )
            .order_by(GeneratedArtifact.created_at.desc(), GeneratedArtifact.id)
        )
    )


def to_read(artifact: GeneratedArtifact, current: bool) -> SummaryRead:
    """A stored summary as the API shows it."""
    content = artifact.content or {}
    return SummaryRead(
        id=artifact.id,
        document_id=artifact.document_id,
        status=artifact.status,
        error=artifact.error,
        overview=content.get("overview"),
        key_points=[SummaryPoint(**kp) for kp in content.get("key_points", [])],
        model=artifact.model_name,
        prompt_versions=artifact.prompt_version.split(","),
        source_version=artifact.source_version,
        sections=artifact.metadata_json.get("sections"),
        seconds=artifact.metadata_json.get("seconds"),
        current=current,
        created_at=artifact.created_at,
        updated_at=artifact.updated_at,
    )
