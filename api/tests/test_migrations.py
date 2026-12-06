"""Tests for the migrations in migrations/versions/.

Purpose: prove the models and the migrations agree, and that the whole chain
of migrations can be undone and reapplied. Both run against the test database.
"""

from alembic import command
from sqlalchemy import URL, Engine, inspect
from sqlalchemy.orm import Session

from app.models import Concept, Environment, LearningItem
from tests.conftest import alembic_config


def test_models_match_migrations(test_engine: Engine, test_database_url: URL):
    # Raises if `alembic revision --autogenerate` would find anything to add:
    # a model column, type, nullability or default with no migration behind it.
    command.check(alembic_config(test_database_url))


def test_migrations_downgrade_and_upgrade_cleanly(
    test_engine: Engine, test_database_url: URL
):
    config = alembic_config(test_database_url)

    command.downgrade(config, "base")
    assert "environments" not in inspect(test_engine).get_table_names()

    command.upgrade(config, "head")
    assert "environments" in inspect(test_engine).get_table_names()


def test_multiple_choice_keyed_by_number_is_retired_and_only_it(
    test_engine: Engine, test_database_url: URL
):
    # Decision record 34: practice_items/v1 and v2 named the right option by
    # number, and the model sometimes counted from 0.
    config = alembic_config(test_database_url)
    command.downgrade(config, "8e1d4c7b2a90")
    with Session(test_engine) as session:
        environment = Environment(name="Data")
        session.add(environment)
        session.flush()
        concept = Concept(
            environment_id=environment.id,
            name="Attribute type",
            normalized_name="attribute type",
            definition="What an attribute's values allow.",
        )
        session.add(concept)
        session.flush()

        def item(kind: str, version: str) -> LearningItem:
            made = LearningItem(
                environment_id=environment.id,
                concept_id=concept.id,
                kind=kind,
                content={},
                difficulty=2,
                evidence_key="k" * 64,
                model_name="ministral-3:8b",
                prompt_version=version,
            )
            session.add(made)
            return made

        keyed_by_number = item("multiple_choice", "practice_items/v2")
        others = [
            item("true_false", "practice_items/v2"),
            item("multiple_choice", "practice_items/v3"),
        ]
        session.commit()
        ids = [keyed_by_number.id, *(o.id for o in others)]
        environment_id = environment.id
    try:
        command.upgrade(config, "head")
        with Session(test_engine) as session:
            rows = [session.get(LearningItem, i) for i in ids]
            assert rows[0].retired_at is not None
            assert rows[0].metadata_json == {"retired_because": "keyed by number"}
            assert [r.retired_at for r in rows[1:]] == [None, None]

        command.downgrade(config, "8e1d4c7b2a90")
        with Session(test_engine) as session:
            restored = session.get(LearningItem, ids[0])
            assert (restored.retired_at, restored.metadata_json) == (None, {})
    finally:
        command.upgrade(config, "head")
        with Session(test_engine) as session:
            session.delete(session.get(Environment, environment_id))
            session.commit()
