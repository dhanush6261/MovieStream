"""add security audit and rate limit tables

Revision ID: c3a68b19e4f2
Revises: f19526e5a5b1
Create Date: 2026-12-13
"""

from alembic import op
import sqlalchemy as sa


revision = "c3a68b19e4f2"
down_revision = "f19526e5a5b1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "security_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("request_path", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("security_events", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_security_events_actor_user_id"), ["actor_user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_security_events_created_at"), ["created_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_security_events_event_type"), ["event_type"], unique=False)
        batch_op.create_index(batch_op.f("ix_security_events_outcome"), ["outcome"], unique=False)
        batch_op.create_index(batch_op.f("ix_security_events_source_fingerprint"), ["source_fingerprint"], unique=False)

    op.create_table(
        "rate_limit_windows",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=80), nullable=False),
        sa.Column("subject_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("window_started_at", sa.DateTime(), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "subject_fingerprint", "window_started_at", name="uq_rate_limit_window"),
    )
    with op.batch_alter_table("rate_limit_windows", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_rate_limit_windows_scope"), ["scope"], unique=False)
        batch_op.create_index(batch_op.f("ix_rate_limit_windows_subject_fingerprint"), ["subject_fingerprint"], unique=False)
        batch_op.create_index(batch_op.f("ix_rate_limit_windows_window_started_at"), ["window_started_at"], unique=False)


def downgrade():
    with op.batch_alter_table("rate_limit_windows", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_rate_limit_windows_window_started_at"))
        batch_op.drop_index(batch_op.f("ix_rate_limit_windows_subject_fingerprint"))
        batch_op.drop_index(batch_op.f("ix_rate_limit_windows_scope"))
    op.drop_table("rate_limit_windows")

    with op.batch_alter_table("security_events", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_security_events_source_fingerprint"))
        batch_op.drop_index(batch_op.f("ix_security_events_outcome"))
        batch_op.drop_index(batch_op.f("ix_security_events_event_type"))
        batch_op.drop_index(batch_op.f("ix_security_events_created_at"))
        batch_op.drop_index(batch_op.f("ix_security_events_actor_user_id"))
    op.drop_table("security_events")
