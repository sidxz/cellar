"""ProtocolForm aggregate — workspace-scoped template for protocol creation."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from cellar.domain.shared.entity import AggregateRoot
from cellar.domain.shared.errors import ValidationError
from cellar.domain.shared.units import canonical_unit
from cellar.domain.workspace_config.events import (
    ProtocolFormCreated,
    ProtocolFormUpdated,
)

__all__ = [
    "ProtocolForm",
    "ProtocolFormCondition",
    "ProtocolFormCreated",
    "ProtocolFormOntologyDefault",
    "ProtocolFormReadout",
    "ProtocolFormTransition",
    "ProtocolFormUpdated",
]

# Sentinel for "not provided" in update()
UNSET = object()


# ---------------------------------------------------------------------------
# Value Objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProtocolFormReadout:
    """Pre-configured readout definition for a protocol form template."""

    name: str
    data_type: str  # "numeric", "text", "pick_list", "dose_response", "batch_link", "file", "date"
    unit: str | None = None
    aggregation: str = "none"
    normalization: str = "none"
    is_calculated: bool = False
    calculation_formula: str | None = None
    pick_list_values: list[str] | None = None
    dose_response_config: dict | None = (
        None  # stored as dict, converted to DoseResponseConfig at protocol creation
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "unit", canonical_unit(self.unit))


@dataclass(frozen=True)
class ProtocolFormCondition:
    """Pre-configured condition definition for a protocol form template."""

    name: str
    data_type: str  # "text", "numeric", "pick_list"
    unit: str | None = None
    pick_list_values: list[str] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "unit", canonical_unit(self.unit))


@dataclass(frozen=True)
class ProtocolFormOntologyDefault:
    """Default ontology annotation for a slot."""

    slot_name: str
    terms: list = field(
        default_factory=list
    )  # list of dicts {term_id, label, ontology_source, uri}


@dataclass(frozen=True)
class ProtocolFormTransition:
    """A transition a protocol made from the form starts with: a named temperature range on a
    signal and the per-position values it reports (Tm, ΔTm). Becomes the protocol's transition
    readouts at creation."""

    window: str
    channel_key: str
    low: float
    high: float
    measures: tuple[str, ...]  # "tm", "delta_tm"

    def __post_init__(self) -> None:
        object.__setattr__(self, "window", self.window.strip())
        object.__setattr__(self, "measures", tuple(self.measures))
        if not self.window or len(self.window) > 60:
            raise ValidationError("Enter a transition name of 60 characters or fewer.")
        if not self.channel_key.strip():
            raise ValidationError(f"Choose a signal for transition '{self.window}'.")
        if not (math.isfinite(self.low) and math.isfinite(self.high)) or self.low >= self.high:
            raise ValidationError(
                f"For transition '{self.window}', enter a minimum temperature below the maximum."
            )
        if (
            not self.measures
            or len(set(self.measures)) != len(self.measures)
            or not set(self.measures) <= _TEMPLATE_MEASURES
        ):
            raise ValidationError(
                f"For transition '{self.window}', choose Tm, ΔTm or both. Choose each only once."
            )

    @classmethod
    def from_dict(cls, d: dict) -> ProtocolFormTransition:
        return cls(
            window=d["window"],
            channel_key=d["channel_key"],
            low=float(d["low"]),
            high=float(d["high"]),
            measures=tuple(d["measures"]),
        )

    def to_dict(self) -> dict:
        return {
            "window": self.window,
            "channel_key": self.channel_key,
            "low": self.low,
            "high": self.high,
            "measures": list(self.measures),
        }


_TEMPLATE_MEASURES = frozenset({"tm", "delta_tm"})


def _check_curve_templates(templates: list[ProtocolFormReadout]) -> None:
    """A form's curve names readouts of the same form, so every protocol made from it can
    fit. A curve with no setup is allowed: the scientist completes it at create time."""
    by_name = {t.name: t for t in templates}
    for t in templates:
        cfg = t.dose_response_config
        if t.data_type != "dose_response" or not cfg:
            continue
        y_name = cfg.get("y_readout_name")
        y = by_name.get(y_name) if isinstance(y_name, str) else None
        if y is None or y.data_type != "numeric":
            raise ValidationError(
                f"'{t.name}' fits '{y_name}', which is not a numeric readout of this form"
            )
        x_name = cfg.get("x_readout_name")
        if x_name and x_name not in by_name:
            raise ValidationError(
                f"'{t.name}' uses '{x_name}' for concentration, which is not a readout of "
                "this form"
            )
        layer = cfg.get("y_normalization")
        if layer and layer != y.normalization:
            raise ValidationError(
                f"'{t.name}' fits the {layer} layer, which '{y.name}' does not calculate"
            )


def _require_something(
    readouts: list[ProtocolFormReadout], transitions: list[ProtocolFormTransition]
) -> None:
    if not readouts and not transitions:
        raise ValidationError("Add at least one readout or transition to the protocol form.")


# ---------------------------------------------------------------------------
# Aggregate Root
# ---------------------------------------------------------------------------


class ProtocolForm(AggregateRoot):
    """A template for creating protocols with pre-configured definitions.

    Pre-fills readout definitions, condition definitions, and ontology
    annotations when a user selects this form during protocol creation.
    At most one form per category (and one generic form) may be ``is_default``.
    """

    def __init__(
        self,
        *,
        id: uuid.UUID,
        workspace_id: uuid.UUID,
        name: str,
        description: str | None = None,
        protocol_type: str | None = None,
        is_default: bool = False,
        category_id: uuid.UUID | None = None,
        assay_format_from_target: bool = False,
        readout_templates: list[ProtocolFormReadout] | None = None,
        condition_templates: list[ProtocolFormCondition] | None = None,
        ontology_defaults: list[ProtocolFormOntologyDefault] | None = None,
        transition_templates: list[ProtocolFormTransition] | None = None,
        version: int = 1,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> None:
        super().__init__(
            id=id,
            version=version,
            created_at=created_at,
            updated_at=updated_at,
        )
        self.workspace_id = workspace_id
        self.name = name
        self.description = description
        self.protocol_type = protocol_type
        self.is_default = is_default
        self.category_id = category_id
        self.assay_format_from_target = assay_format_from_target
        self.readout_templates: list[ProtocolFormReadout] = (
            list(readout_templates) if readout_templates else []
        )
        self.condition_templates: list[ProtocolFormCondition] = (
            list(condition_templates) if condition_templates else []
        )
        self.ontology_defaults: list[ProtocolFormOntologyDefault] = (
            list(ontology_defaults) if ontology_defaults else []
        )
        self.transition_templates: list[ProtocolFormTransition] = (
            list(transition_templates) if transition_templates else []
        )

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def create(
        cls,
        *,
        workspace_id: uuid.UUID,
        name: str,
        description: str | None = None,
        protocol_type: str | None = None,
        is_default: bool = False,
        category_id: uuid.UUID | None = None,
        assay_format_from_target: bool = False,
        readout_templates: list[ProtocolFormReadout] | None = None,
        condition_templates: list[ProtocolFormCondition] | None = None,
        ontology_defaults: list[ProtocolFormOntologyDefault] | None = None,
        transition_templates: list[ProtocolFormTransition] | None = None,
    ) -> ProtocolForm:
        """Create and validate a new ProtocolForm."""
        if not name or not name.strip():
            raise ValidationError("name must not be empty")

        templates = list(readout_templates) if readout_templates else []
        transitions = list(transition_templates) if transition_templates else []
        _require_something(templates, transitions)
        for rt in templates:
            if not rt.name or not rt.name.strip():
                raise ValidationError("readout template name must not be empty")
        _check_curve_templates(templates)

        form = cls(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            name=name.strip(),
            description=description,
            protocol_type=protocol_type,
            is_default=is_default,
            category_id=category_id,
            assay_format_from_target=assay_format_from_target,
            readout_templates=templates,
            condition_templates=condition_templates,
            ontology_defaults=ontology_defaults,
            transition_templates=transitions,
        )
        form.register_event(
            ProtocolFormCreated(
                aggregate_id=form.id,
                aggregate_type="ProtocolForm",
                workspace_id=workspace_id,
                name=name.strip(),
            )
        )
        return form

    # ------------------------------------------------------------------
    # Mutation commands
    # ------------------------------------------------------------------

    def update(
        self,
        *,
        name: str | object = UNSET,
        description: str | object | None = UNSET,
        protocol_type: str | object | None = UNSET,
        is_default: bool | object = UNSET,
        category_id: uuid.UUID | object | None = UNSET,
        assay_format_from_target: bool | object = UNSET,
        readout_templates: list[ProtocolFormReadout] | object | None = UNSET,
        condition_templates: list[ProtocolFormCondition] | object | None = UNSET,
        ontology_defaults: list[ProtocolFormOntologyDefault] | object | None = UNSET,
        transition_templates: list[ProtocolFormTransition] | object | None = UNSET,
    ) -> None:
        """Partial update — only provided fields are changed."""
        if name is not UNSET:
            if not name or not str(name).strip():
                raise ValidationError("name must not be empty")
            self.name = str(name).strip()

        if description is not UNSET:
            self.description = description  # type: ignore[assignment]

        if protocol_type is not UNSET:
            self.protocol_type = protocol_type  # type: ignore[assignment]

        if is_default is not UNSET:
            self.is_default = bool(is_default)

        if category_id is not UNSET:
            self.category_id = category_id  # type: ignore[assignment]

        if assay_format_from_target is not UNSET:
            self.assay_format_from_target = bool(assay_format_from_target)

        templates = self.readout_templates
        if readout_templates is not UNSET:
            templates = list(readout_templates) if readout_templates else []  # type: ignore[arg-type]
            for rt in templates:
                if not rt.name or not rt.name.strip():
                    raise ValidationError("readout template name must not be empty")
            _check_curve_templates(templates)
        transitions = self.transition_templates
        if transition_templates is not UNSET:
            transitions = list(transition_templates) if transition_templates else []  # type: ignore[arg-type]
        _require_something(templates, transitions)
        self.readout_templates = templates
        self.transition_templates = transitions

        if condition_templates is not UNSET:
            self.condition_templates = list(condition_templates) if condition_templates else []  # type: ignore[arg-type]

        if ontology_defaults is not UNSET:
            self.ontology_defaults = list(ontology_defaults) if ontology_defaults else []  # type: ignore[arg-type]

        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolFormUpdated(
                aggregate_id=self.id,
                aggregate_type="ProtocolForm",
                workspace_id=self.workspace_id,
            )
        )

    def set_default(self, is_default: bool) -> None:
        """Set or unset this form as the workspace default."""
        self.is_default = is_default
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolFormUpdated(
                aggregate_id=self.id,
                aggregate_type="ProtocolForm",
                workspace_id=self.workspace_id,
            )
        )
