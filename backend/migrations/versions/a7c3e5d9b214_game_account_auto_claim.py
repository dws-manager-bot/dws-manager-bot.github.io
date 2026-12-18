"""Opt-in daily store claims per game account

Revision ID: a7c3e5d9b214
Revises: b2e9c47d1f30
Create Date: 2026-12-18

`game_accounts.auto_claim`: whether PoU Bot claims the store's free daily
rewards (7-day check-in, special pass, point tasks) for the account. Off for
every existing account: members opt in with `/autoclaim on`.
"""
import sqlalchemy as sa
from alembic import op

revision = 'a7c3e5d9b214'
down_revision = 'b2e9c47d1f30'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'game_accounts',
        sa.Column('auto_claim', sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column('game_accounts', 'auto_claim')
