"""Durable Mail Sender queue, attempts, and provider events."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "202611300001"
down_revision = "202607150001"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", sa.String(100), nullable=False),
        sa.Column("message_type", sa.String(100), nullable=False),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("sender", sa.String(320), nullable=False),
        sa.Column("recipient", sa.String(320), nullable=False),
        sa.Column("subject", sa.String(998), nullable=False),
        sa.Column("text_body", sa.Text(), nullable=False),
        sa.Column("html_body", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reserved_until", sa.DateTime(timezone=True)),
        sa.Column("provider_message_id", sa.String(500)),
        sa.Column("last_error_code", sa.String(100)),
        sa.UniqueConstraint("product_id", "idempotency_key", name="uq_messages_product_idempotency"),
    )
    op.create_index("ix_messages_product_id", "messages", ["product_id"])
    op.create_index("ix_messages_status", "messages", ["status"])
    op.create_index("ix_messages_available_at", "messages", ["available_at"])
    op.create_index("ix_messages_queued_at", "messages", ["queued_at"])
    op.create_index("ix_messages_provider_message_id", "messages", ["provider_message_id"])
    op.create_table(
        "message_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("provider_message_id", sa.String(500)),
        sa.Column("error_code", sa.String(100)),
        sa.UniqueConstraint("message_id", "attempt_number", name="uq_message_attempt_number"),
    )
    op.create_index("ix_message_attempts_message_id", "message_attempts", ["message_id"])
    op.create_index("ix_message_attempts_status", "message_attempts", ["status"])
    op.create_table(
        "provider_events",
        sa.Column("event_id", sa.String(255), primary_key=True),
        sa.Column("provider_message_id", sa.String(500), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_provider_events_provider_message_id", "provider_events", ["provider_message_id"])
    op.create_table(
        "product_credentials",
        sa.Column("product_id", sa.String(100), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("senders", postgresql.JSONB(), nullable=False),
        sa.Column("daily_quota", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

def downgrade():
    op.drop_table("product_credentials")
    op.drop_index("ix_provider_events_provider_message_id", table_name="provider_events")
    op.drop_table("provider_events")
    op.drop_index("ix_message_attempts_status", table_name="message_attempts")
    op.drop_index("ix_message_attempts_message_id", table_name="message_attempts")
    op.drop_table("message_attempts")
    for index in ("ix_messages_provider_message_id", "ix_messages_queued_at", "ix_messages_available_at", "ix_messages_status", "ix_messages_product_id"):
        op.drop_index(index, table_name="messages")
    op.drop_table("messages")
