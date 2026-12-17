"""A collection can be managed by another app in the realm (e.g. DAIKON's evolution collections).

Adds ``collections.managed_by`` / ``managed_url`` / ``managed_label``, all NULL for every
existing collection (unmanaged, unchanged). A CHECK keeps the three set together or not at all.

Downgrade drops the columns; managed collections become ordinary ones.
"""

import sqlalchemy as sa
from alembic import op

revision = "124_collection_managed_by"
down_revision = "123_readout_best_direction"
branch_labels = None
depends_on = None

_CHECK = "ck_collections_managed_all_or_none"


def upgrade() -> None:
    op.add_column("collections", sa.Column("managed_by", sa.String(100), nullable=True))
    op.add_column("collections", sa.Column("managed_url", sa.Text(), nullable=True))
    op.add_column("collections", sa.Column("managed_label", sa.String(100), nullable=True))
    op.create_check_constraint(
        _CHECK,
        "collections",
        "(managed_by IS NULL) = (managed_url IS NULL) "
        "AND (managed_url IS NULL) = (managed_label IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(_CHECK, "collections", type_="check")
    op.drop_column("collections", "managed_label")
    op.drop_column("collections", "managed_url")
    op.drop_column("collections", "managed_by")
