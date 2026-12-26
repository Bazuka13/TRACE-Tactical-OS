"""accounts: password login and sessions

Revision ID: 0002_accounts
Revises: e873baf0ae44
Create Date: 2026-12-26
"""
from alembic import op
import sqlalchemy as sa


revision = '0002_accounts'
down_revision = 'e873baf0ae44'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users') as b:
        b.add_column(sa.Column('password_hash', sa.String(length=255), nullable=True))
        b.add_column(sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table(
        'auth_sessions',
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('user_agent', sa.String(length=255), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('token_hash'),
    )
    op.create_index('ix_auth_sessions_user_id', 'auth_sessions', ['user_id'])


def downgrade():
    op.drop_index('ix_auth_sessions_user_id', table_name='auth_sessions')
    op.drop_table('auth_sessions')
    with op.batch_alter_table('users') as b:
        b.drop_column('is_active')
        b.drop_column('password_hash')
