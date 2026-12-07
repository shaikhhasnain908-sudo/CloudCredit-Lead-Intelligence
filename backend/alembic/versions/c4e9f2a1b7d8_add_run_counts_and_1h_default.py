"""add_run_counts_and_1h_default

Revision ID: c4e9f2a1b7d8
Revises: b2f4c8e1d9a3
Create Date: 2026-12-07 02:55:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4e9f2a1b7d8"
down_revision: Union[str, Sequence[str], None] = "b2f4c8e1d9a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("crawler_runs")}
    with op.batch_alter_table("crawler_runs", schema=None) as batch_op:
        if "filtered_out" not in columns:
            batch_op.add_column(
                sa.Column("filtered_out", sa.Integer(), nullable=False, server_default="0")
            )
        if "dropped_old" not in columns:
            batch_op.add_column(
                sa.Column("dropped_old", sa.Integer(), nullable=False, server_default="0")
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("crawler_runs")}
    with op.batch_alter_table("crawler_runs", schema=None) as batch_op:
        if "dropped_old" in columns:
            batch_op.drop_column("dropped_old")
        if "filtered_out" in columns:
            batch_op.drop_column("filtered_out")
