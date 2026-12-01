"""Persist the latest relay connection metadata for each device."""

from alembic import op
import sqlalchemy as sa

revision = "0002_relay_connections"
down_revision = "0001_metadata"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "relay_connections",
        sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id"), primary_key=True),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("connected_at", sa.BigInteger(), nullable=False),
        sa.Column("disconnected_at", sa.BigInteger()),
        sa.Column("disconnect_reason", sa.String(24)),
        sa.CheckConstraint(
            "(disconnected_at IS NULL AND disconnect_reason IS NULL) OR "
            "(disconnected_at IS NOT NULL AND disconnect_reason IS NOT NULL)",
            name="relay_disconnect_metadata",
        ),
    )


def downgrade():
    op.drop_table("relay_connections")
