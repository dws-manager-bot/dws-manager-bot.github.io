"""Game accounts apart from Discord accounts, so one person can have several

Revision ID: c9f4e2a7b318
Revises: b7e2d94a1c60
Create Date: 2026-12-04

Until now the game login sat on app_users, one per Discord account, and
scanning a second game account replaced the first. game_accounts holds them
instead, owned by an app_users row; redemptions point at the game account.

Every app_users row with a game id becomes a game account with the same login,
failure mark and auto-redeem setting, named from the roster where the id is
known, and its redemptions move with it, so nothing is redeemed twice.
"""
from alembic import op
import sqlalchemy as sa


revision = 'c9f4e2a7b318'
down_revision = 'b7e2d94a1c60'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'game_accounts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('game_uid', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=True),
        sa.Column('game_uuid', sa.String(length=64), nullable=True),
        sa.Column('login_failed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('auto_redeem', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True),
                  server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['app_users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_game_accounts_owner_id'), 'game_accounts', ['owner_id'])
    op.create_index(op.f('ix_game_accounts_game_uid'), 'game_accounts', ['game_uid'],
                    unique=True)

    op.execute("""
        INSERT INTO game_accounts (owner_id, game_uid, name, game_uuid, login_failed_at,
                                   auto_redeem)
        SELECT u.id, u.game_uid,
               (SELECT p.name FROM players p WHERE CAST(p.game_uid AS TEXT) = u.game_uid
                LIMIT 1),
               u.game_uuid, u.game_login_failed_at, u.auto_redeem
        FROM app_users u
        WHERE u.game_uid IS NOT NULL
    """)

    op.add_column('gift_code_redemptions', sa.Column('account_id', sa.Integer(), nullable=True))
    op.execute("""
        UPDATE gift_code_redemptions r SET account_id = a.id
        FROM game_accounts a WHERE a.owner_id = r.user_id
    """)
    # A row whose Discord account never had a game id redeemed nothing real.
    op.execute("DELETE FROM gift_code_redemptions WHERE account_id IS NULL")
    op.alter_column('gift_code_redemptions', 'account_id', nullable=False)

    op.drop_constraint('uq_redemption_pair', 'gift_code_redemptions', type_='unique')
    op.drop_index(op.f('ix_gift_code_redemptions_user_id'), table_name='gift_code_redemptions')
    op.drop_constraint('gift_code_redemptions_user_id_fkey', 'gift_code_redemptions',
                       type_='foreignkey')
    op.drop_column('gift_code_redemptions', 'user_id')
    op.create_foreign_key('gift_code_redemptions_account_id_fkey', 'gift_code_redemptions',
                          'game_accounts', ['account_id'], ['id'], ondelete='CASCADE')
    op.create_index(op.f('ix_gift_code_redemptions_account_id'), 'gift_code_redemptions',
                    ['account_id'])
    op.create_unique_constraint('uq_redemption_pair', 'gift_code_redemptions',
                                ['code_id', 'account_id'])

    op.drop_index(op.f('ix_app_users_game_uid'), table_name='app_users')
    op.drop_column('app_users', 'auto_redeem')
    op.drop_column('app_users', 'game_login_failed_at')
    op.drop_column('app_users', 'game_uuid')
    op.drop_column('app_users', 'game_uid')


def downgrade() -> None:
    """Back to one login per Discord account: each keeps its first game account."""
    op.add_column('app_users', sa.Column('game_uid', sa.String(length=20), nullable=True))
    op.add_column('app_users', sa.Column('game_uuid', sa.String(length=64), nullable=True))
    op.add_column('app_users',
                  sa.Column('game_login_failed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('app_users', sa.Column('auto_redeem', sa.Boolean(),
                                         server_default=sa.false(), nullable=False))
    op.create_index(op.f('ix_app_users_game_uid'), 'app_users', ['game_uid'], unique=True)
    op.execute("""
        UPDATE app_users u SET game_uid = a.game_uid, game_uuid = a.game_uuid,
               game_login_failed_at = a.login_failed_at, auto_redeem = a.auto_redeem
        FROM game_accounts a
        WHERE a.id = (SELECT min(id) FROM game_accounts WHERE owner_id = u.id)
    """)

    op.add_column('gift_code_redemptions', sa.Column('user_id', sa.Integer(), nullable=True))
    op.execute("""
        UPDATE gift_code_redemptions r SET user_id = a.owner_id
        FROM game_accounts a
        WHERE a.id = r.account_id AND a.id = (SELECT min(id) FROM game_accounts
                                               WHERE owner_id = a.owner_id)
    """)
    op.execute("DELETE FROM gift_code_redemptions WHERE user_id IS NULL")
    op.alter_column('gift_code_redemptions', 'user_id', nullable=False)
    op.drop_constraint('uq_redemption_pair', 'gift_code_redemptions', type_='unique')
    op.drop_index(op.f('ix_gift_code_redemptions_account_id'),
                  table_name='gift_code_redemptions')
    op.drop_constraint('gift_code_redemptions_account_id_fkey', 'gift_code_redemptions',
                       type_='foreignkey')
    op.drop_column('gift_code_redemptions', 'account_id')
    op.create_foreign_key('gift_code_redemptions_user_id_fkey', 'gift_code_redemptions',
                          'app_users', ['user_id'], ['id'], ondelete='CASCADE')
    op.create_index(op.f('ix_gift_code_redemptions_user_id'), 'gift_code_redemptions',
                    ['user_id'])
    op.create_unique_constraint('uq_redemption_pair', 'gift_code_redemptions',
                                ['code_id', 'user_id'])

    op.drop_index(op.f('ix_game_accounts_game_uid'), table_name='game_accounts')
    op.drop_index(op.f('ix_game_accounts_owner_id'), table_name='game_accounts')
    op.drop_table('game_accounts')
