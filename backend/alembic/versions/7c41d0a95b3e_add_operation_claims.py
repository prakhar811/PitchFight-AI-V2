"""add operation claims and start idempotency keys

Only adds nullable columns and a unique constraint, so existing rows are kept
as they are and older code keeps working.

Revision ID: 7c41d0a95b3e
Revises: e19bd6762efe
Create Date: 2027-01-01 12:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '7c41d0a95b3e'
down_revision: Union[str, Sequence[str], None] = 'e19bd6762efe'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = 'simulation_sessions'
UNIQUE_KEY = 'uq_simulation_sessions_user_id_idempotency_key'


def upgrade() -> None:
    op.add_column(TABLE, sa.Column('operation_token', sa.UUID(), nullable=True))
    op.add_column(TABLE, sa.Column('operation_fingerprint', sa.String(length=64), nullable=True))
    op.add_column(
        TABLE, sa.Column('operation_expires_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(TABLE, sa.Column('idempotency_key', sa.String(length=64), nullable=True))
    op.add_column(TABLE, sa.Column('request_fingerprint', sa.String(length=64), nullable=True))
    op.create_unique_constraint(UNIQUE_KEY, TABLE, ['user_id', 'idempotency_key'])


def downgrade() -> None:
    op.drop_constraint(UNIQUE_KEY, TABLE, type_='unique')
    for column in (
        'request_fingerprint',
        'idempotency_key',
        'operation_expires_at',
        'operation_fingerprint',
        'operation_token',
    ):
        op.drop_column(TABLE, column)
