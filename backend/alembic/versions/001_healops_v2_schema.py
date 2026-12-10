"""HealOps 2.0 initial schema baseline

Revision ID: 001_healops_v2
Revises:
Create Date: 2026-12-10
"""
from alembic import op
from app.core.database import Base
import app.models  # noqa: F401

revision = "001_healops_v2"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
