"""Event names in the members' languages

Revision ID: b2e9c47d1f30
Revises: d4b7a19e5c62
Create Date: 2026-12-14

One nullable JSONB column on event_definitions, {"ko": "...", "ar": "..."}.
English stays in `name`, which is also what a language with no entry shows.
Null keeps today's behavior: every reader sees `name`.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'b2e9c47d1f30'
down_revision = 'd4b7a19e5c62'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('event_definitions', sa.Column('name_i18n', postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column('event_definitions', 'name_i18n')
