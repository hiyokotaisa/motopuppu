"""ツーリングログに途中保存状態を追加する。

Revision ID: 1d8b6f02a4c9
Revises: c9d0e1f2a3b4
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa


revision = '1d8b6f02a4c9'
down_revision = 'c9d0e1f2a3b4'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('touring_logs') as batch_op:
        batch_op.add_column(sa.Column(
            'is_draft', sa.Boolean(), nullable=False, server_default=sa.false(),
            comment='記録途中のツーリングログ',
        ))
        batch_op.create_index(
            'ix_touring_logs_user_draft_updated', ['user_id', 'is_draft', 'updated_at'],
        )


def downgrade():
    with op.batch_alter_table('touring_logs') as batch_op:
        batch_op.drop_index('ix_touring_logs_user_draft_updated')
        batch_op.drop_column('is_draft')
