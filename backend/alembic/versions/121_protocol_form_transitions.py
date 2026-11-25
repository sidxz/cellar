"""Protocol forms carry transitions; the shipped thermal shift form sets one up.

Adds ``protocol_forms.transition_templates`` (JSONB list, default empty). Each workspace's
"Thermal shift (ΔTm)" form whose readouts are still exactly the plain ΔTm readout shipped on
2026-10-08 becomes an ``Unfolding`` transition on the Ratio 350/330 signal over the full ramp
(20 to 95 °C), which reports Tm and ΔTm computed from the traces. A form an admin changed in any
way is left as it is.

Downgrade drops the column; the rewritten forms are not turned back into the plain readout.
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "121_protocol_form_transitions"
down_revision = "120_drop_originating_org"
branch_labels = None
depends_on = None

_SHIPPED_NAME = "Thermal shift (ΔTm)"
_SHIPPED_READOUTS = [
    {
        "name": "ΔTm",
        "data_type": "numeric",
        "unit": "°C",
        "aggregation": "none",
        "normalization": "none",
        "is_calculated": False,
        "calculation_formula": None,
        "pick_list_values": None,
        "dose_response_config": None,
    }
]
_UNFOLDING = [
    {
        "window": "Unfolding",
        "channel_key": "ratio",
        "low": 20.0,
        "high": 95.0,
        "measures": ["tm", "delta_tm"],
    }
]


def rewrite_shipped_thermal_forms() -> None:
    op.execute(
        sa.text(
            "UPDATE protocol_forms SET readout_templates = '[]'::jsonb, "
            "transition_templates = CAST(:t AS jsonb), updated_at = now(), "
            "version = version + 1 "
            "WHERE name = :name AND readout_templates = CAST(:old AS jsonb)"
        ).bindparams(
            t=json.dumps(_UNFOLDING), name=_SHIPPED_NAME, old=json.dumps(_SHIPPED_READOUTS)
        )
    )


def upgrade() -> None:
    op.add_column(
        "protocol_forms",
        sa.Column(
            "transition_templates",
            JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    rewrite_shipped_thermal_forms()


def downgrade() -> None:
    op.drop_column("protocol_forms", "transition_templates")
