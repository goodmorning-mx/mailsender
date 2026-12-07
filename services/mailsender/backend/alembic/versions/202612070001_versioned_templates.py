"""Record the versioned template used to create a message."""

from alembic import op
import sqlalchemy as sa

revision = "202612070001"
down_revision = "202611300001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("template_name", sa.String(length=100), nullable=True))
    op.add_column("messages", sa.Column("template_version", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "template_version")
    op.drop_column("messages", "template_name")
