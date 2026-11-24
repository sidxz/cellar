"""A calculated readout is worked out per compound (as before) or per well.

Adds ``readout_definitions.calculation_scope`` (text, default ``compound``): every existing
readout keeps today's behaviour. ``well`` evaluates the formula for each well with its plate's
control averages (``neg_mean([Tm])``).

Downgrade drops the column; per-well readouts would then be read per compound.
"""

import sqlalchemy as sa
from alembic import op

revision = "122_readout_calculation_scope"
down_revision = "121_protocol_form_transitions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "readout_definitions",
        sa.Column("calculation_scope", sa.String(16), nullable=False, server_default="compound"),
    )


def downgrade() -> None:
    op.drop_column("readout_definitions", "calculation_scope")
