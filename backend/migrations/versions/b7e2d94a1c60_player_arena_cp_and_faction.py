"""Arena CP, main faction, and the day each field was read

Revision ID: b7e2d94a1c60
Revises: c3e8a1f5d904
Create Date: 2026-12-03

The game's `al.arena.power` response lists every member's `arenaPower`, the same
figure the Arena rankings show. It is not a part of total CP (it runs to several
times it), so it sits beside bgb_cp rather than among the parts.

`faction` is the member's main faction, Fighter, Shooter or Rider: the one at
least three of the five heroes in their Arena defense belong to. Only members
in the Arena rankings carry a lineup, so it stays null for the rest.

Both nullable: null means not read yet.

`read_on` keeps the day each of rank, industry level, BGB, total and arena CP and
faction was last written ({"bgb_cp": "2026-12-03", ...}), since they come off
different screens on different days. It starts empty: earlier writes kept no date.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = 'b7e2d94a1c60'
down_revision = 'c3e8a1f5d904'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('players', sa.Column('arena_cp', sa.BigInteger(), nullable=True))
    op.add_column('players', sa.Column('faction', sa.String(length=16), nullable=True))
    op.add_column('players', sa.Column(
        'read_on', postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))


def downgrade() -> None:
    op.drop_column('players', 'read_on')
    op.drop_column('players', 'faction')
    op.drop_column('players', 'arena_cp')
