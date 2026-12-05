"""page styles

Revision ID: 8e1d4c7b2a90
Revises: 5f2c9a7e41d3
Create Date: 2026-12-04 21:30:00.000000

How the reader sets a page (decision record 33): its headings, and where it
is bold or italic, as [start, end, kind] in its content. Null for pages read
before, until their document is read again; the content is unchanged.

Written by hand to match app/models.py; tests/test_migrations.py checks
that the two agree.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Revision identifiers, used by Alembic to order migrations into a chain.
revision: str = "8e1d4c7b2a90"
down_revision: str | Sequence[str] | None = "5f2c9a7e41d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply this migration."""
    op.add_column(
        "document_pages",
        sa.Column("styles", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    """Undo this migration."""
    op.drop_column("document_pages", "styles")
