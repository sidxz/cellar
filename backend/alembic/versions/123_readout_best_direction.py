"""Which of a compound's values stands for it on a readout, when the scientist chooses.

Adds ``readout_definitions.best_direction`` (text, nullable): ``high``, ``low`` or
``magnitude`` (the largest change either way). NULL keeps today's rule for every existing
readout: a potency low, a plain number high, an instrument thermal shift by its size.

Downgrade drops the column; chosen directions fall back to that rule.
"""

import sqlalchemy as sa
from alembic import op

revision = "123_readout_best_direction"
down_revision = "122_readout_calculation_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("readout_definitions", sa.Column("best_direction", sa.String(16)))


def downgrade() -> None:
    op.drop_column("readout_definitions", "best_direction")
