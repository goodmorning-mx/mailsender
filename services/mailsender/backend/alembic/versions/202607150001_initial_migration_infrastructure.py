"""Compatibility marker for databases initialized by the first Coolify deploy.

Revision ID: 202607150001
Revises:
"""

revision = "202607150001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # The initial deployment only created Alembic's version table.
    pass


def downgrade():
    pass
