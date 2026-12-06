"""retire multiple-choice items keyed by number

Revision ID: 3c6f1e8d9b27
Revises: 8e1d4c7b2a90
Create Date: 2026-12-05 12:00:00.000000

Decision record 34. The prompts practice_items/v1 and v2 had the model name
a multiple-choice item's right option by its number, and the model counted
sometimes from 1 and sometimes from 0: of the 20 such items in the owner's
library, 4 were keyed one option early, and nothing in an item tells which.
Every multiple-choice item they wrote is retired, kept with its answers,
and marked so, as a set replaced by new passages is. Practice written by
v3, which keys an item by its answer's words, takes their place.

Data only; the tables keep their shape.

"""

from collections.abc import Sequence

from alembic import op

# Revision identifiers, used by Alembic to order migrations into a chain.
revision: str = "3c6f1e8d9b27"
down_revision: str | Sequence[str] | None = "8e1d4c7b2a90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply this migration."""
    op.execute(
        """
        UPDATE learning_items
        SET retired_at = now(),
            metadata = metadata || '{"retired_because": "keyed by number"}'::jsonb
        WHERE kind = 'multiple_choice'
          AND prompt_version IN ('practice_items/v1', 'practice_items/v2')
          AND retired_at IS NULL
        """
    )


def downgrade() -> None:
    """Undo this migration."""
    op.execute(
        """
        UPDATE learning_items
        SET retired_at = NULL,
            metadata = metadata - 'retired_because'
        WHERE metadata ->> 'retired_because' = 'keyed by number'
        """
    )
