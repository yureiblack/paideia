"""Tests for document summaries in app/services/summaries.py.

Purpose: with a stand-in model, everything around it. Writing: passages
numbered in reading order, answers that may only cite numbers they were
given, numbers turned back into citations, long documents read in sections
and combined. Keeping: one summary per document text, model and prompt, so
asking twice writes once; new text or a new model writes a new one and keeps
the old; failures retried in the same row; abandoned work retried; summaries
written one at a time; nothing written for a document that has changed.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import storage
from app.llm import ONE_AT_A_TIME, LLMError, TooLong, UnusableAnswer
from app.models import Document, DocumentChunk, Environment, GeneratedArtifact
from app.schemas import EnvironmentCreate
from app.services import documents as document_service
from app.services import environments as environment_service
from app.services import sources, summaries
from tests import pdfs
from tests.fakes import FailingProvider, FakeEmbedder, MockProvider, allowed_numbers
from tests.parsed import H, P, Returns, document, words

LECTURE = document(
    [H("Scheduling"), P("Round robin gives every task a time quantum.")],
    [H("Paging"), P("Paging maps pages to frames.")],
    [H("Deadlock"), P("Four conditions cause a deadlock.")],
)
SIX_LONG_TOPICS = document(
    *[[H(f"Topic {n}"), P(words(950, f"w{n}"))] for n in range(6)]
)


def environment(session: Session) -> Environment:
    return environment_service.create_environment(
        session, EnvironmentCreate(name="Operating Systems")
    )


def uploaded(session: Session) -> Document:
    async def chunks():
        yield pdfs.pdf("placeholder")

    staged = asyncio.run(storage.stage_upload(chunks(), max_bytes=10_000_000))
    return document_service.create_document(
        session, environment(session), staged, "Lecture 4.pdf"
    )


def process(session, session_factory, document_id, parsed) -> Document:
    document_service.process_document(
        session_factory, document_id, Returns(parsed), FakeEmbedder()
    )
    session.expire_all()
    return session.get(Document, document_id)


def processed(session, session_factory, parsed=LECTURE) -> Document:
    return process(session, session_factory, uploaded(session).id, parsed)


def reprocessed(session, session_factory, doc: Document, parsed) -> Document:
    document_service.request_reprocess(session, doc)
    return process(session, session_factory, doc.id, parsed)


def summarize(session, session_factory, doc: Document, llm) -> GeneratedArtifact:
    """Ask for the document's summary and write it if it needs writing, as the
    background task does."""
    artifact, write_now = summaries.request_summary(session, doc, llm)
    if write_now:
        summaries.write_summary(session_factory, artifact.id, llm)
    session.expire_all()
    return session.get(GeneratedArtifact, artifact.id)


def written_earlier(session: Session, artifact: GeneratedArtifact) -> None:
    """Date a summary a minute back. created_at defaults to Postgres's now(),
    which is frozen for a whole transaction, and each test is one transaction,
    so summaries written in one test would otherwise share a creation time.
    It is moved back from its own time, never from this machine's clock: the
    database's clock may differ from it (Docker's drifts after the Mac
    sleeps)."""
    session.execute(
        update(GeneratedArtifact)
        .where(GeneratedArtifact.id == artifact.id)
        .values(created_at=GeneratedArtifact.created_at - timedelta(minutes=1))
    )


def chunks_of(session: Session, doc: Document) -> list[DocumentChunk]:
    query = select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    return list(session.scalars(query.order_by(DocumentChunk.ordinal)))


def rows(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(GeneratedArtifact))


def citing(*points: list[int]):
    """An answer whose key points cite these passage numbers."""
    return lambda prompt, schema: {
        "overview": "Three topics.",
        "key_points": [
            {"point": f"Point {i}.", "sources": s} for i, s in enumerate(points)
        ],
    }


# --- writing --------------------------------------------------------------------


def test_passages_are_numbered_in_reading_order_and_cited_back(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    llm = MockProvider(answer=citing([3], [1, 2], [2]))

    artifact = summarize(session, session_factory, lecture, llm)

    [(prompt, schema)] = llm.calls
    assert prompt.id == "document_summary/v2"
    assert "Document: Lecture 4.pdf" in prompt.user
    first, second, third = (prompt.user.index(f"[{n}] ") for n in (1, 2, 3))
    assert first < second < third
    assert "[1] Scheduling\n\nRound robin" in prompt.user
    assert allowed_numbers(schema) == [1, 2, 3]

    chunks = chunks_of(session, lecture)
    summary = summaries.to_read(artifact, current=True)
    assert summary.status == "ready"
    assert [[c.chunk_id for c in p.citations] for p in summary.key_points] == [
        [chunks[2].id],
        [chunks[0].id, chunks[1].id],
        [chunks[1].id],
    ]
    assert summary.key_points[1].citations[0] == sources.cite(chunks[0], lecture)
    assert summary.overview == "Three topics."
    assert (summary.model, summary.prompt_versions, summary.sections) == (
        "mock-llm",
        ["document_summary/v2"],
        1,
    )
    assert summary.seconds == 1.5


def test_a_passage_cited_twice_by_one_point_is_listed_once(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    llm = MockProvider(answer=citing([2, 2, 1], [3], [1]))

    artifact = summarize(session, session_factory, lecture, llm)

    pages = [c["page_start"] for c in artifact.content["key_points"][0]["citations"]]
    assert pages == [2, 1]


def test_a_long_document_is_read_in_sections_then_combined(
    session: Session, session_factory, monkeypatch
):
    # Six passages of about 480 tokens ("w0 w0 ...": each digit a token),
    # sections of 1,200: two passages fit in each, so three sections.
    monkeypatch.setattr(summaries, "SECTION_TOKENS", 1200)
    lecture = processed(session, session_factory, SIX_LONG_TOPICS)
    llm = MockProvider()

    artifact = summarize(session, session_factory, lecture, llm)

    *section_calls, (combine, combine_schema) = llm.calls
    assert [p.id for p, _ in section_calls] == ["document_summary/v2"] * 3
    # Each section keeps the document-wide numbers and may cite only its own.
    assert [allowed_numbers(s) for _, s in section_calls] == [[1, 2], [3, 4], [5, 6]]
    assert "[3] Topic 2" in section_calls[1][0].user
    assert "[1] " not in section_calls[1][0].user
    # The combining call sees every section's notes.
    assert combine.id == "combine_summaries/v2"
    for n in (1, 2, 3):
        assert f"Section {n} (passages {2 * n - 1} to {2 * n})" in combine.user
    assert allowed_numbers(combine_schema) == [1, 2, 3, 4, 5, 6]
    summary = summaries.to_read(artifact, current=True)
    assert summary.sections == 3
    assert summary.prompt_versions == ["document_summary/v2", "combine_summaries/v2"]
    assert summary.seconds == 4 * 1.5


class Failing(MockProvider):
    """Answers as MockProvider, but for the section allowed these numbers,
    which raises the error given."""

    def __init__(self, numbers: list[int], error: Exception):
        super().__init__()
        self.numbers, self.error = numbers, error

    def generate_structured(self, prompt, schema):
        if (
            prompt.name == "document_summary"
            and allowed_numbers(schema) == self.numbers
        ):
            self.calls.append((prompt, schema))
            raise self.error
        return super().generate_structured(prompt, schema)


def test_a_summary_stopped_part_way_resumes_at_the_section_it_stopped_at(
    session: Session, session_factory, monkeypatch
):
    monkeypatch.setattr(summaries, "SECTION_TOKENS", 1200)
    lecture = processed(session, session_factory, SIX_LONG_TOPICS)
    unreachable = Failing([5, 6], LLMError("Could not reach Ollama. Is it running?"))

    failed = summarize(session, session_factory, lecture, unreachable)

    assert failed.status == "failed"
    assert sorted(failed.metadata_json[summaries.KEPT]) == ["1-2", "3-4"]
    llm = MockProvider()
    artifact = summarize(session, session_factory, lecture, llm)

    assert artifact.status == "ready"
    # Only the third section and the combining call were asked again.
    assert [allowed_numbers(s) for _, s in llm.calls] == [[5, 6], [1, 2, 3, 4, 5, 6]]
    assert summaries.KEPT not in artifact.metadata_json
    assert artifact.metadata_json["seconds"] == 4 * 1.5  # the kept ones' too


def test_a_section_the_model_cannot_answer_is_left_out_and_said(
    session: Session, session_factory, monkeypatch
):
    monkeypatch.setattr(summaries, "SECTION_TOKENS", 1200)
    lecture = processed(session, session_factory, SIX_LONG_TOPICS)
    llm = Failing([3, 4], UnusableAnswer("The model kept repeating itself."))

    artifact = summarize(session, session_factory, lecture, llm)

    assert artifact.status == "ready"
    combine, combine_schema = llm.calls[-1]
    assert "Section 1 (passages 1 to 2)" in combine.user
    assert "Section 2 (passages 5 to 6)" in combine.user
    assert "(passages 3 to 4)" not in combine.user
    assert allowed_numbers(combine_schema) == [1, 2, 5, 6]
    left_out = artifact.metadata_json[summaries.SET_ASIDE]
    assert left_out == [
        {"passages": [3, 4], "reason": "The model kept repeating itself."}
    ]
    assert summaries.set_aside_text(left_out) == (
        "Left out, as the model gave no usable answer: "
        "passages 3 to 4 (the model kept repeating itself)."
    )


def test_the_update_says_what_its_summary_left_out(
    session: Session, session_factory, monkeypatch
):
    from types import SimpleNamespace

    from app.services import updates

    monkeypatch.setattr(summaries, "SECTION_TOKENS", 1200)
    lecture = processed(session, session_factory, SIX_LONG_TOPICS)
    llm = Failing([3, 4], UnusableAnswer("The model kept repeating itself."))
    summarize(session, session_factory, lecture, llm)
    update = SimpleNamespace(document_id=lecture.id, before={})

    assert updates._describe_document_summary(session, update, None, llm) == (
        "done",
        (
            "Written for this text. Left out, as the model gave no usable answer: "
            "passages 3 to 4 (the model kept repeating itself)."
        ),
    )


def test_a_summary_fails_when_no_section_gives_a_usable_answer(
    session: Session, session_factory, monkeypatch
):
    monkeypatch.setattr(summaries, "SECTION_TOKENS", 1200)
    lecture = processed(session, session_factory, SIX_LONG_TOPICS)

    class Never(MockProvider):
        def generate_structured(self, prompt, schema):
            raise UnusableAnswer("The model kept repeating itself.")

    artifact = summarize(session, session_factory, lecture, Never())

    assert artifact.status == "failed"
    assert artifact.error == (
        "No part of the document gave a usable answer: The model kept repeating itself."
    )


def test_the_combining_call_may_cite_only_what_the_notes_cited(
    session: Session, session_factory, monkeypatch
):
    monkeypatch.setattr(summaries, "SECTION_TOKENS", 1200)
    lecture = processed(session, session_factory, SIX_LONG_TOPICS)

    def first_of_each_section(prompt, schema):
        n = allowed_numbers(schema)[0]
        least = schema.model_json_schema()["properties"]["key_points"]["minItems"]
        return {
            "overview": "Notes.",
            "key_points": [{"point": "A point.", "sources": [n]}] * least,
        }

    llm = MockProvider(answer=first_of_each_section)
    summarize(session, session_factory, lecture, llm)

    _, combine_schema = llm.calls[-1]
    assert allowed_numbers(combine_schema) == [1, 3, 5]


def test_the_answer_schema_allows_only_the_given_numbers_and_bounds_every_list():
    consecutive = summaries.answer_schema([4, 5, 6], "").model_json_schema()
    scattered = summaries.answer_schema([1, 3, 5], "").model_json_schema()

    sources_of = lambda schema: schema["$defs"]["KeyPoint"]["properties"]["sources"]
    assert sources_of(consecutive)["items"] == {
        "minimum": 4,
        "maximum": 6,
        "type": "integer",
    }
    assert sources_of(scattered)["items"]["enum"] == [1, 3, 5]
    # Without limits, a constrained model can keep writing until its context
    # is full (decision record 08).
    assert sources_of(consecutive)["maxItems"] == summaries.MAX_SOURCES
    assert consecutive["properties"]["key_points"]["maxItems"] == summaries.MAX_POINTS
    assert consecutive["properties"]["key_points"]["minItems"] == 3
    # A document of one passage is not asked for three points about it.
    one = summaries.answer_schema([1], "").model_json_schema()
    assert one["properties"]["key_points"]["minItems"] == 1


def test_an_answer_citing_a_number_it_was_not_given_is_rejected():
    schema = summaries.answer_schema([1, 2], "")

    with pytest.raises(ValueError):
        schema.model_validate(
            {"overview": "x", "key_points": [{"point": "y", "sources": [3]}]}
        )


def test_an_overview_whose_formula_would_not_render_is_asked_for_again():
    """Decision record 24: the overview cannot be dropped, so a broken
    formula in it makes the answer malformed, which the provider retries."""
    schema = summaries.answer_schema([1], r"It uses \(A^{-1}\).")
    point = {"point": "y", "sources": [1]}

    fine = schema.model_validate({"overview": r"Uses $A^{-1}$.", "key_points": [point]})
    assert fine.overview == r"Uses \(A^{-1}\)."  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="a { with no }"):
        schema.model_validate(
            {"overview": r"Uses $\frac{1}{2$.", "key_points": [point]}
        )


def test_an_overview_with_maths_its_sources_do_not_show_is_asked_for_again():
    """Decision record 26: the model may quote maths, never work it out."""
    schema = summaries.answer_schema(
        [1], r"Its polynomial is \(\lambda^2 - 6\lambda + 1\)."
    )
    point = {"point": "y", "sources": [1]}

    quoted = schema.model_validate(
        {"overview": r"It is $\lambda^2 - 6\lambda + 1$.", "key_points": [point]}
    )
    assert quoted.overview == r"It is \(\lambda^2 - 6\lambda + 1\)."  # type: ignore[attr-defined]
    with pytest.raises(ValueError, match="Maths not in its sources"):
        schema.model_validate(
            {"overview": r"Its roots are $3 \pm 2\sqrt{2}$.", "key_points": [point]}
        )


def test_a_point_with_maths_its_passages_do_not_show_is_dropped(
    session: Session, session_factory
):
    lecture = processed(
        session,
        session_factory,
        document(
            [H("Eigenvalues"), P(r"Here \(f(\lambda) = \lambda^2 - 6\lambda + 1\).")]
        ),
    )

    def answer(prompt, schema):
        return {
            "overview": r"About $f(\lambda)$.",
            "key_points": [
                {"point": r"It is $\lambda^2 - 6\lambda + 1$.", "sources": [1]},
                {"point": r"Its roots are $3 \pm 2\sqrt{2}$.", "sources": [1]},
            ],
        }

    artifact = summarize(session, session_factory, lecture, MockProvider(answer=answer))

    assert [kp["text"] for kp in artifact.content["key_points"]] == [
        r"It is \(\lambda^2 - 6\lambda + 1\)."
    ]


def test_the_model_reads_formulas_in_the_notation_it_is_asked_to_write(
    session: Session, session_factory
):
    # Decision record 24: stored as \( \), shown to the model as $ $.
    lecture = processed(
        session,
        session_factory,
        document([H("Eigenvalues"), P(r"Each \(\lambda\) solves \[\det(A) = 0\].")]),
    )
    llm = MockProvider(answer=citing([1]))

    summarize(session, session_factory, lecture, llm)

    [(prompt, _)] = llm.calls
    assert r"Each $\lambda$ solves $$\det(A) = 0$$." in prompt.user
    assert r"\(" not in prompt.user


def test_formulas_are_stored_as_latex_and_a_point_that_would_not_render_is_dropped(
    session: Session, session_factory
):
    lecture = processed(
        session,
        session_factory,
        document(
            [H("Angles"), P(r"The angle \(\beta\) costs $5 and $10.")],
            [H("Determinants"), P(r"Then \(\det A \neq 0\) holds.")],
            [H("Halves"), P(r"A half is \(\frac{1}{2}\).")],
        ),
    )

    def answer(prompt, schema):
        # As JSON gives it: "\b" of "\begin" read as a backspace.
        return {
            "overview": "About $\x08eta$ and money: $5 and $10.",
            "key_points": [
                {"point": r"Then $\det A \neq 0$.", "sources": [1]},
                {"point": r"Broken $\frac{1}{2$.", "sources": [2]},
                {"point": "Plain.", "sources": [3]},
            ],
        }

    artifact = summarize(session, session_factory, lecture, MockProvider(answer=answer))

    assert artifact.status == "ready"
    assert artifact.content["overview"] == r"About \(\beta\) and money: $5 and $10."
    assert [kp["text"] for kp in artifact.content["key_points"]] == [
        r"Then \(\det A \neq 0\).",
        "Plain.",
    ]


def test_summaries_are_written_one_at_a_time(session: Session, session_factory):
    lecture = processed(session, session_factory)
    held = []

    def answer(prompt, schema):
        held.append(ONE_AT_A_TIME.locked())
        return citing([1], [2], [3])(prompt, schema)

    summarize(session, session_factory, lecture, MockProvider(answer=answer))

    assert held == [True]


# --- keeping -----------------------------------------------------------------


def test_asking_twice_writes_once(session: Session, session_factory):
    lecture = processed(session, session_factory)
    llm = MockProvider()
    first = summarize(session, session_factory, lecture, llm)

    again, write_now = summaries.request_summary(session, lecture, llm)

    assert (again.id, write_now) == (first.id, False)
    assert len(llm.calls) == 1
    assert rows(session) == 1


def test_reprocessing_unchanged_text_keeps_the_summary(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    llm = MockProvider()
    first = summarize(session, session_factory, lecture, llm)

    lecture = reprocessed(session, session_factory, lecture, LECTURE)
    again, write_now = summaries.request_summary(session, lecture, llm)

    assert (again.id, write_now) == (first.id, False)


def test_new_text_means_a_new_summary_and_the_old_one_is_kept_readable(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    llm = MockProvider()
    old = summarize(session, session_factory, lecture, llm)
    old_excerpt = old.content["key_points"][0]["citations"][0]["excerpt"]
    written_earlier(session, old)

    changed = document([H("Threads"), P("Threads share an address space.")])
    lecture = reprocessed(session, session_factory, lecture, changed)
    new = summarize(session, session_factory, lecture, llm)

    assert new.id != old.id
    assert new.source_version != old.source_version
    assert [a.id for a in summaries.history(session, lecture)] == [new.id, old.id]
    assert summaries.current_summary(session, lecture, llm).id == new.id
    # The old summary's passages are gone from the document, but it still
    # reads as it did: its citations were stored in full.
    session.refresh(old)
    assert old.status == "ready"
    assert old.content["key_points"][0]["citations"][0]["excerpt"] == old_excerpt


def test_a_new_model_means_a_new_summary_and_the_old_one_is_kept(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    old = summarize(session, session_factory, lecture, MockProvider())

    new = summarize(session, session_factory, lecture, MockProvider(model_name="newer"))

    assert new.id != old.id
    assert (new.model_name, new.source_version) == ("newer", old.source_version)
    assert rows(session) == 2


def test_a_failed_summary_is_tried_again_in_the_same_row(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    failed = summarize(session, session_factory, lecture, FailingProvider())
    assert (failed.status, failed.error) == (
        "failed",
        "Could not reach Ollama. Is it running?",
    )

    retried = summarize(session, session_factory, lecture, MockProvider())

    assert retried.id == failed.id
    assert (retried.status, retried.error) == ("ready", None)
    assert rows(session) == 1


def test_a_summary_abandoned_while_generating_can_be_tried_again(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    llm = MockProvider()
    artifact, _ = summaries.request_summary(session, lecture, llm)

    def generating_since(ago: timedelta):
        session.execute(
            update(GeneratedArtifact)
            .where(GeneratedArtifact.id == artifact.id)
            .values(status="generating", updated_at=datetime.now(UTC) - ago)
        )
        session.expire_all()

    generating_since(timedelta(minutes=5))
    assert summaries.request_summary(session, lecture, llm)[1] is False

    generating_since(summaries.STALE_GENERATING + timedelta(minutes=1))
    again, write_now = summaries.request_summary(session, lecture, llm)
    assert (again.id, write_now, again.status) == (artifact.id, True, "pending")


def test_notes_too_long_for_one_request_are_combined_in_rounds(
    session: Session, session_factory, monkeypatch
):
    # Each of the lecture's three passages is a section of its own, and no
    # more than two sections' notes fit one combining request: the first two
    # are combined, then that with the third. No document is too long.
    monkeypatch.setattr(summaries, "SECTION_TOKENS", 20)
    lecture = processed(session, session_factory)
    llm = MockProvider()

    artifact = summarize(session, session_factory, lecture, llm)

    assert artifact.status == "ready"
    assert [p.id for p, _ in llm.calls] == ["document_summary/v2"] * 3 + [
        "combine_summaries/v2"
    ] * 2
    first, last = llm.calls[3][0].user, llm.calls[4][0].user
    assert "(passages 1 to 1)" in first and "(passages 2 to 2)" in first
    assert "(passages 3 to 3)" not in first
    assert "Section 1 (passages 1 to 2)" in last
    assert "Section 2 (passages 3 to 3)" in last


def test_a_part_that_fills_the_models_context_is_asked_in_halves(
    session: Session, session_factory, monkeypatch
):
    monkeypatch.setattr(summaries, "SECTION_TOKENS", 1200)
    lecture = processed(session, session_factory, SIX_LONG_TOPICS)

    class Full(MockProvider):
        """Its context holds one passage at a time."""

        def generate_structured(self, prompt, schema):
            if prompt.name == "document_summary" and len(allowed_numbers(schema)) > 1:
                self.calls.append((prompt, schema))
                raise TooLong("The text given filled the model's context.")
            return super().generate_structured(prompt, schema)

    llm = Full()
    artifact = summarize(session, session_factory, lecture, llm)

    assert artifact.status == "ready"
    asked = [allowed_numbers(s) for p, s in llm.calls if p.name == "document_summary"]
    # Each section of two, then its halves, in the document's order.
    assert asked == [[1, 2], [1], [2], [3, 4], [3], [4], [5, 6], [5], [6]]
    assert artifact.metadata_json[summaries.SET_ASIDE] == []


def test_a_document_without_text_gets_a_failed_summary(
    session: Session, session_factory
):
    blank = processed(session, session_factory, document([], []))

    artifact = summarize(session, session_factory, blank, MockProvider())

    assert (artifact.status, artifact.error) == (
        "failed",
        "This document has no text to summarize.",
    )


def test_a_document_not_read_yet_is_refused(session: Session):
    with pytest.raises(summaries.NotReadyToSummarize):
        summaries.request_summary(session, uploaded(session), MockProvider())


def test_a_summary_waiting_for_text_that_has_changed_is_not_written(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    llm = MockProvider()
    waiting, _ = summaries.request_summary(session, lecture, llm)
    changed = document([H("Threads"), P("Threads share an address space.")])
    reprocessed(session, session_factory, lecture, changed)

    summaries.write_summary(session_factory, waiting.id, llm)

    session.expire_all()
    stale = session.get(GeneratedArtifact, waiting.id)
    assert (stale.status, stale.error) == (
        "failed",
        "The document changed before this summary was written.",
    )
    assert llm.calls == []


def test_a_summary_already_being_written_is_left_alone(
    session: Session, session_factory
):
    lecture = processed(session, session_factory)
    llm = MockProvider()
    artifact, _ = summaries.request_summary(session, lecture, llm)
    session.execute(
        update(GeneratedArtifact)
        .where(GeneratedArtifact.id == artifact.id)
        .values(status="generating")
    )

    summaries.write_summary(session_factory, artifact.id, llm)

    assert llm.calls == []


def test_deleting_a_document_deletes_its_summaries(session: Session, session_factory):
    lecture = processed(session, session_factory)
    summarize(session, session_factory, lecture, MockProvider())

    document_service.delete_document(session, lecture)

    assert rows(session) == 0
