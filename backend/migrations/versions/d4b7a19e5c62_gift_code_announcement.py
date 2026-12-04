"""When a gift code was posted in the alliance channel, and which message

Revision ID: d4b7a19e5c62
Revises: c9f4e2a7b318
Create Date: 2026-12-04

A code is posted in PoU's #gift-codes the first time it redeems for anyone,
once; the message id is kept so the post can be marked when the code closes.
Both columns are empty for every existing code, which is right: none has been
posted.
"""
from alembic import op
import sqlalchemy as sa


revision = 'd4b7a19e5c62'
down_revision = 'c9f4e2a7b318'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('gift_codes', sa.Column('announced_at', sa.DateTime(timezone=True),
                                          nullable=True))
    op.add_column('gift_codes', sa.Column('announce_message_id', sa.BigInteger(),
                                          nullable=True))


def downgrade() -> None:
    op.drop_column('gift_codes', 'announce_message_id')
    op.drop_column('gift_codes', 'announced_at')
