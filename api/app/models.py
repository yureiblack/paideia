"""Database models: how the Python code sees each table.

Purpose
-------
A model is a Python class that mirrors one table. The class is the table, each
attribute is a column, and each object is one row. Code builds and reads these
objects; SQLAlchemy turns that into SQL.

The models describe the tables but never change them. Tables are created and
altered only by the Alembic migrations in migrations/versions/. `alembic check`
compares the two and fails if they disagree, so a model change that ships
without its migration is caught.

Tables so far: environments, documents, document_pages, document_chunks.
"""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import settings

# Predictable names for constraints and indexes, so a later migration can find
# and drop them by name. The primary-key pattern matches Postgres's own default,
# "<table>_pkey", so the existing environments_pkey already conforms.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    # Every column, so a two-column constraint names both: uq_documents_environment_id_sha256.
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "%(table_name)s_pkey",
}


class Base(DeclarativeBase):
    """Parent of every model. Its metadata is the catalogue Alembic compares."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Environment(Base):
    """One learning environment: a subject such as Operating Systems.

    Mirrors revision 0a84e5243328 column for column.
    """

    __tablename__ = "environments"

    # Values the database generates (id, timestamps) come back in the same
    # INSERT or UPDATE statement through RETURNING, instead of a second query.
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # statement_timestamp(), not now(): Postgres's now() is frozen at the start
    # of the transaction, so an edit made later in the same transaction, which
    # is how every test runs, would not move it.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.statement_timestamp(),
    )


# The four stages of a document, in order. Stored lowercase as text with a
# CHECK constraint rather than a native Postgres ENUM, so adding a stage later
# is an ordinary migration.
DOCUMENT_STATUSES = ("uploaded", "processing", "ready", "failed")


class Document(Base):
    """One uploaded PDF belonging to an environment.

    The original file lives on disk at
    <data_dir>/uploads/<environment_id>/<id>.pdf, never in the database.
    status moves uploaded -> processing -> ready or failed; error says why a
    document failed. page_count, pages_with_text and repaired are filled in
    by a successful parse.
    """

    __tablename__ = "documents"
    __table_args__ = (
        # The same PDF twice in one environment is a mistake; the same PDF in
        # two environments is fine. Enforced here, not only in code, so two
        # simultaneous uploads cannot both slip through.
        UniqueConstraint("environment_id", "sha256"),
        CheckConstraint(
            "status IN ('uploaded', 'processing', 'ready', 'failed')", name="status"
        ),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Deleting an environment deletes its documents in the database itself.
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE")
    )
    # The name the file had when it was uploaded. Display only: the file on
    # disk is named by id, so a hostile name can never become a path.
    filename: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # SHA-256 of the file as 64 lowercase hex characters: its fingerprint.
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(Text, server_default=text("'uploaded'"))
    error: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None]
    # Pages with any extractable text. 0 of 12 usually means a scanned PDF.
    pages_with_text: Mapped[int | None]
    # Of those, the pages whose text Tesseract read from a picture of the
    # page, a scan or a photograph (decision record 29).
    pages_ocr: Mapped[int | None]
    # True when the file was damaged and PyMuPDF had to repair it to read it.
    repaired: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.statement_timestamp(),
    )


class DocumentPage(Base):
    """The text of one page of a document, as extracted.

    Pages are derived data: a reprocess deletes and rewrites all of a
    document's pages in one transaction, so they carry no timestamps of their
    own. page_number counts from 1, as a reader would.
    """

    __tablename__ = "document_pages"
    __table_args__ = (
        UniqueConstraint("document_id", "page_number"),
        CheckConstraint("page_number >= 1", name="page_number_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    page_number: Mapped[int]
    # Named content rather than text, which would shadow SQLAlchemy's text()
    # in this module and is also the name of a Postgres type.
    content: Mapped[str] = mapped_column(Text)
    # The page's figures (record 31), each as {"key", "rect", "caption",
    # "caption_rect", "reading": the accepted reading in place or null,
    # "start", "end"}: content[start:end] is all its text, which the reader
    # shows as its picture. Pages read before record 31 list only figures
    # read, as {"id": reading id, "start", "end"}.
    figures: Mapped[list | None] = mapped_column(JSONB)
    # How the reader sets the page (record 33): [start, end, kind] in
    # content, kind "heading", "bold" or "italic". The content stays plain,
    # so search and everything written from it are as they were. Null for a
    # page read before record 33, until its document is read again.
    styles: Mapped[list | None] = mapped_column(JSONB)


class PageTranscription(Base):
    """A page of a document as the vision model read it, maths in LaTeX
    (decision record 26), for one version of the document's file.

    accepted: it agreed with the PDF's own text, and content (with blocks,
    its paragraphs as [start, end, is_heading]) replaces the page's text
    layer whenever the document is read. A page read again in pieces
    (decision record 37) is accepted when any piece agreed: the pieces that
    did not keep the PDF's own text in content, and reason says which and
    why. rejected: no reading agreed, and reason says why; the page keeps
    its text layer.

    Rows are kept per file version (sha256), so a new version is never read
    with another version's pages, and a reading that was cancelled or
    failed carries on from the pages already done. attempts is 1, or 2 when
    the page was read again in pieces.
    """

    __tablename__ = "page_transcriptions"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "sha256", "page_number", "model", "prompt_version"
        ),
        CheckConstraint("status IN ('accepted', 'rejected')", name="status"),
        CheckConstraint("page_number >= 1", name="page_number_positive"),
        CheckConstraint("attempts IN (1, 2)", name="attempts"),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    sha256: Mapped[str] = mapped_column(String(64))
    page_number: Mapped[int]
    status: Mapped[str] = mapped_column(Text)
    content: Mapped[str | None] = mapped_column(Text)
    blocks: Mapped[list | None] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    # The model's time for this page, both attempts: the time estimate for
    # reading other pages is drawn from it.
    seconds: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FigureReading(Base):
    """A figure of a document as the vision model read it (decision record
    29), for one version of the document's file.

    The figure is where app/parsing.figures found it: figure_key is its page
    and place, rect its place in PDF points, caption its caption, if any,
    and caption_rect where that is. accepted: what the model says is written
    in it (text, tables) agreed with the figure's own text and every number
    it gave is the figure's; kind, text, tables and description are kept,
    and the figure's caption, text and tables become a passage of its page,
    never its description (record 31). rejected: reason says why, and
    the page keeps its text layer. attempts is 1, or 2 when it was read again.
    """

    __tablename__ = "figure_readings"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "sha256", "figure_key", "model", "prompt_version"
        ),
        CheckConstraint("status IN ('accepted', 'rejected')", name="status"),
        CheckConstraint("page_number >= 1", name="page_number_positive"),
        CheckConstraint("attempts IN (1, 2)", name="attempts"),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    sha256: Mapped[str] = mapped_column(String(64))
    page_number: Mapped[int]
    figure_key: Mapped[str] = mapped_column(Text)
    rect: Mapped[list] = mapped_column(JSONB)
    caption: Mapped[str | None] = mapped_column(Text)
    caption_rect: Mapped[list | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    kind: Mapped[str | None] = mapped_column(Text)
    text: Mapped[list | None] = mapped_column(JSONB)  # labels as written
    tables: Mapped[list | None] = mapped_column(JSONB)  # [{title, rows}]
    description: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    # The model's time for this figure, both attempts, for the estimate.
    seconds: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# What full-text search matches against. The English dictionary reduces words
# to their stems, so "processes" matches "process". The heading is weighted A
# and the body B, so a match in a chunk's heading ranks above one in its text.
SEARCH_VECTOR = (
    "setweight(to_tsvector('english', coalesce(heading, '')), 'A') || "
    "setweight(to_tsvector('english', content), 'B')"
)


class DocumentChunk(Base):
    """A passage of a document, the unit of search and later of citation.

    Made by app/chunking.py. Its id is computed there from the document, the
    content and its occurrence, never by the database, so the same text always
    gets the same id and a reprocess never duplicates chunks. The position
    columns locate its exact text in the stored pages.
    """

    __tablename__ = "document_chunks"
    __table_args__ = (
        CheckConstraint("ordinal >= 0", name="ordinal_not_negative"),
        CheckConstraint(
            "page_start >= 1 AND page_end >= page_start", name="page_range"
        ),
        CheckConstraint(
            "char_start >= 0 AND char_end >= 0", name="offsets_not_negative"
        ),
        # GIN is the index type built for full-text search.
        Index(
            "ix_document_chunks_search_vector", "search_vector", postgresql_using="gin"
        ),
        # HNSW is pgvector's graph index for nearest-neighbour search, here by
        # cosine distance, the measure the BGE models are trained for.
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int]
    page_start: Mapped[int]
    char_start: Mapped[int]
    page_end: Mapped[int]
    char_end: Mapped[int]
    heading: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text)
    # Indexed: identical text elsewhere gives its embedding (record 17).
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    # Computed and stored by Postgres itself from heading and content, so it
    # can never drift from the text. Deferred: loaded only when asked for.
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed(SEARCH_VECTOR, persisted=True), deferred=True
    )
    # The content's meaning as a vector, from app/embedding.py, and the model
    # that made it. Empty until computed. An embedding made by a model other
    # than the configured one counts as missing. Deferred, like search_vector:
    # 384 numbers per row are loaded only when asked for.
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(settings.embedding_dimensions), deferred=True
    )
    embedding_model: Mapped[str | None] = mapped_column(Text)
    # Set when the passage is a figure the model read (decision record 29):
    # what is written in it, checked against it, which search, summaries and
    # concepts read like any passage; never the model's description (31).
    figure_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("figure_readings.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class GeneratedArtifact(Base):
    """Something the language model wrote, kept with what it was written from.

    Four kinds so far (artifact_type): a document's summary (Phase 09), an
    environment's master summary (Phase 10), the concepts extracted from a
    document (Phase 11), and the build of an environment's knowledge graph
    (Phase 12). The environment-wide kinds have no document_id. source_version fingerprints exactly what an artifact
    read: for a document summary, the document's file version and its chunk
    ids in reading order, so it changes exactly when the text changes.
    model_name and prompt_version record what wrote it.

    One row per (document, type, source version, model, prompt version):
    asking again for the same thing finds the existing row instead of writing
    it twice. When any of them changes, a new row is written and the old one
    stays as history, never overwritten (decision record 09).

    status moves pending -> generating -> ready or failed; error says why.
    content holds the finished artifact, citations included in full so an
    old summary stays readable after its passages change; metadata_json
    records how it was made.
    """

    __tablename__ = "generated_artifacts"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "artifact_type",
            "source_version",
            "model_name",
            "prompt_version",
            name="uq_generated_artifacts_key",
        ),
        CheckConstraint(
            "status IN ('pending', 'generating', 'ready', 'failed')", name="status"
        ),
        CheckConstraint(
            "artifact_type IN ('document_summary', 'environment_summary', "
            "'concept_extraction', 'knowledge_graph', 'learning_roadmap', "
            "'practice_set')",
            name="artifact_type",
        ),
        # The key above never matches a row without a document, since NULLs
        # are distinct in a unique constraint, so artifacts about a whole
        # environment get their own key.
        Index(
            "uq_generated_artifacts_environment_key",
            "environment_id",
            "artifact_type",
            "source_version",
            "model_name",
            "prompt_version",
            unique=True,
            postgresql_where=text("document_id IS NULL"),
        ),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE"), index=True
    )
    # Empty for artifacts about a whole environment (Phase 10). No index of
    # its own: the unique key starts with it and serves lookups by document.
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    artifact_type: Mapped[str] = mapped_column(Text)
    source_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(Text, server_default=text("'pending'"))
    error: Mapped[str | None] = mapped_column(Text)
    content: Mapped[dict | None] = mapped_column(JSONB)
    metadata_json: Mapped[dict] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    model_name: Mapped[str] = mapped_column(Text)
    # Every prompt version that wrote it, in order, separated by commas.
    prompt_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.statement_timestamp(),
    )


class Concept(Base):
    """One concept an environment's material teaches, such as "Deadlock".

    Concepts are proposed by the language model and validated by the backend
    (decision record 11). Identity is normalized_name within an environment,
    a deterministic cleaning of the name, so "Threads" in one lecture and
    "Thread" in another are one concept. name, definition and aliases are
    what is shown, taken from the document with the most evidence for it.
    Concept ids stay stable while any document mentions the concept, so the
    knowledge graph (Phase 12) can point at them.
    """

    __tablename__ = "concepts"
    __table_args__ = (UniqueConstraint("environment_id", "normalized_name"),)
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    normalized_name: Mapped[str] = mapped_column(Text)
    definition: Mapped[str] = mapped_column(Text)
    aliases: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.statement_timestamp(),
    )


class DocumentConcept(Base):
    """A concept as one document presents it: the name, definition and
    aliases that document's extraction gave it."""

    __tablename__ = "document_concepts"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    concept_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    name: Mapped[str] = mapped_column(Text)
    definition: Mapped[str] = mapped_column(Text)
    aliases: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))


class ConceptEvidence(Base):
    """A passage that explains a concept: the evidence for it. Deleted with the
    chunk, so evidence always points at text that exists."""

    __tablename__ = "concept_evidence"

    concept_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), primary_key=True
    )
    # Indexed on its own as well: every reprocess deletes chunks, and each
    # deletion cascades here.
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )


class RelationshipDecision(Base):
    """What the model decided about one candidate pair of concepts, kept so
    the same pair is never asked about twice (decision record 12).

    A pair is two concepts that one of the environment's passages connects,
    found by the backend, never by the model. pair_key fingerprints the pair
    as the model saw it: both normalized names and the content of its
    passages. concept_a and concept_b are in normalized-name order, and
    decision is read in that order.

    A decision outlives its concepts (decision record 17): it belongs to its
    key, not to the concept rows, so deleting a document and adding it again
    finds every decision about its pairs. The concept links are then empty.
    """

    __tablename__ = "relationship_decisions"
    __table_args__ = (
        UniqueConstraint("environment_id", "pair_key", "model_name", "prompt_version"),
        CheckConstraint(
            "decision IN ('a_before_b', 'b_before_a', 'a_part_of_b', 'b_part_of_a', "
            "'related', 'none')",
            name="decision",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence"),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE")
    )
    pair_key: Mapped[str] = mapped_column(String(64))
    concept_a_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("concepts.id", ondelete="SET NULL"), index=True
    )
    concept_b_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("concepts.id", ondelete="SET NULL"), index=True
    )
    decision: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    model_name: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ConceptRelationship(Base):
    """An edge of the knowledge graph: source PREREQUISITE_OF target (target
    builds on source), source PART_OF target (a part, step or kind of it), or
    RELATED_TO. Derived from the decisions about the environment's current
    candidate pairs, with at most one relationship per pair of concepts in
    either direction, so contradictions and duplicates cannot be stored."""

    __tablename__ = "concept_relationships"
    __table_args__ = (
        CheckConstraint(
            "relationship_type IN ('PREREQUISITE_OF', 'RELATED_TO', 'PART_OF')",
            name="relationship_type",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence"),
        CheckConstraint("source_concept_id <> target_concept_id", name="no_self_edge"),
        Index(
            "uq_concept_relationships_pair",
            func.least(text("source_concept_id"), text("target_concept_id")),
            func.greatest(text("source_concept_id"), text("target_concept_id")),
            unique=True,
        ),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE"), index=True
    )
    source_concept_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), index=True
    )
    target_concept_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), index=True
    )
    relationship_type: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RelationshipEvidence(Base):
    """A passage that shows a relationship. Deleted with its chunk."""

    __tablename__ = "relationship_evidence"

    relationship_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("concept_relationships.id", ondelete="CASCADE"), primary_key=True
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )


class LearningItem(Base):
    """A practice item about one concept, written by the model from the
    concept's passages and checked by the backend (decision record 14).

    kind is short_answer, multiple_choice, true_false, flashcard or exercise;
    content holds what the learner sees and the key: question and answer;
    question, options and correct (index from 0) with an explanation;
    statement, truth and explanation; front and back. An exercise holds only
    its type: the backend writes its numbers afresh for every review and
    marks it (decision record 27). difficulty is effort
    by kind, 1 to 3. evidence_key fingerprints the concept and its passages
    as the model saw them: an item is practised only while it matches the
    concept's current one, and is retired when a new set replaces it, kept
    with its attempts. metadata_json records how it was made: the support
    score of its passages, the generation it came from.
    """

    __tablename__ = "learning_items"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('short_answer', 'multiple_choice', 'true_false', 'flashcard', "
            "'exercise')",
            name="kind",
        ),
        CheckConstraint("difficulty BETWEEN 1 AND 3", name="difficulty"),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE"), index=True
    )
    concept_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("concepts.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(Text)
    content: Mapped[dict] = mapped_column(JSONB)
    difficulty: Mapped[int] = mapped_column(Integer)
    evidence_key: Mapped[str] = mapped_column(String(64))
    model_name: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LearningItemSource(Base):
    """A passage a practice item's answer comes from. Deleted with its
    chunk."""

    __tablename__ = "learning_item_sources"

    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learning_items.id", ondelete="CASCADE"), primary_key=True
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )


class Attempt(Base):
    """One answer to a practice item. graded_by is key when the backend
    checked it against the item's stored answer (multiple choice,
    true/false), learner when the learner marked it after seeing the answer
    (short answer, flashcard). response holds what was answered."""

    __tablename__ = "attempts"
    __table_args__ = (
        CheckConstraint("graded_by IN ('key', 'learner')", name="graded_by"),
        CheckConstraint("seconds IS NULL OR seconds >= 0", name="seconds"),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learning_items.id", ondelete="CASCADE"), index=True
    )
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    response: Mapped[dict] = mapped_column(JSONB)
    correct: Mapped[bool] = mapped_column(Boolean)
    graded_by: Mapped[str] = mapped_column(Text)
    seconds: Mapped[float | None] = mapped_column(Float)


class ReviewSchedule(Base):
    """When a practice item comes back: its Leitner box (0 for a new item,
    then 1 to 5) and the time it is due."""

    __tablename__ = "review_schedule"
    __table_args__ = (CheckConstraint("box BETWEEN 0 AND 5", name="box"),)

    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("learning_items.id", ondelete="CASCADE"), primary_key=True
    )
    box: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MaterialUpdate(Base):
    """One change to an environment's material, followed step by step so the
    page can show its progress, and what it changed (decision record 17).

    kind is added, new_version, reprocessed, maths (its maths read by the
    vision model, record 26), figures (its figures read, record 29) or
    deleted; filename is kept so
    an update about a deleted document still reads well. steps lists each
    step's name, label, state (waiting, running, done, failed or skipped)
    and a detail; report is what changed, written when the update finishes;
    before is the snapshot of the environment the report compares with.
    """

    __tablename__ = "material_updates"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('added', 'new_version', 'reprocessed', 'maths', 'figures', "
            "'deleted')",
            name="kind",
        ),
        CheckConstraint(
            "status IN ('running', 'done', 'failed', 'cancelled')", name="status"
        ),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )
    filename: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    steps: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    before: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    report: Mapped[dict | None] = mapped_column(JSONB)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Job(Base):
    """A piece of background work, done by the worker process outside any
    request (decision record 18). Postgres is the queue's truth; Redis only
    wakes the worker.

    lane is read (reading documents, which comes first) or model (work for
    the language model, one task at a time). steps is the list the job runs,
    each a named step with its arguments and label; step and progress (0 to
    100) say where it is. after names a job this one waits for. attempts
    counts runs; a job that crashed, or whose worker stopped, is tried again
    after not_before, up to max_attempts. update_id links a job to the
    material update it carries out, if any.

    key fingerprints what the job does, its kind and its steps; while a job
    is queued or running no other job in the environment may have its key,
    so the same work is never queued twice (record 21). request_id is the
    request that queued it, for following one action through the logs.
    """

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')",
            name="status",
        ),
        CheckConstraint("lane IN ('read', 'model')", name="lane"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress"),
        CheckConstraint("attempts >= 0", name="attempts"),
        Index("ix_jobs_claim", "lane", "status", "created_at"),
        Index(
            "uq_jobs_active_key",
            "environment_id",
            "key",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="CASCADE"), index=True
    )
    update_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("material_updates.id", ondelete="SET NULL")
    )
    after_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(Text)
    key: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    lane: Mapped[str] = mapped_column(Text)
    steps: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    progress: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    step: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("3"))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, server_default=false())
    worker: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Account(Base):
    """Someone who may sign in (decision record 32). Every account sees the
    same environments: Paideia keeps one learner per installation, and the
    account decides who gets in, not whose material it is.

    email is kept trimmed and in lower case, so it is matched without regard
    to case. password_hash is scrypt's (app/passwords.py), never the
    password. failed_attempts counts wrong passwords since the last right
    one; from the fifth, signing in is refused until locked_until.
    """

    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("email = lower(btrim(email))", name="email_normalized"),
        CheckConstraint("failed_attempts >= 0", name="failed_attempts"),
    )
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    failed_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.statement_timestamp(),
    )


class AccountSession(Base):
    """One signed-in browser (decision record 32). The browser holds the
    token in a cookie; this row holds only its SHA-256, so the database alone
    signs nobody in. Signing out deletes the row, so the cookie stops working
    even if it was copied. A session ends at expires_at, and with its account.
    """

    __tablename__ = "account_sessions"
    __mapper_args__: Mapping[str, Any] = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
