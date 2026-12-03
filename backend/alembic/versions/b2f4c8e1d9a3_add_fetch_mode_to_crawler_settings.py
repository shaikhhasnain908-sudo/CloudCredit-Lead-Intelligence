"""add_fetch_mode_to_crawler_settings

Revision ID: b2f4c8e1d9a3
Revises: 7a72e2720390
Create Date: 2026-12-03 07:30:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2f4c8e1d9a3"
down_revision: Union[str, Sequence[str], None] = "7a72e2720390"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("crawler_settings")}
    if "fetch_mode" not in columns:
        with op.batch_alter_table("crawler_settings", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "fetch_mode",
                    sa.String(length=16),
                    nullable=False,
                    server_default="auto",
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {col["name"] for col in inspector.get_columns("crawler_settings")}
    if "fetch_mode" in columns:
        with op.batch_alter_table("crawler_settings", schema=None) as batch_op:
            batch_op.drop_column("fetch_mode")
