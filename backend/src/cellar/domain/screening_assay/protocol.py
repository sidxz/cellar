"""Protocol aggregate root with owned ReadoutDefinition and ConditionDefinition entities."""

from __future__ import annotations

import copy
import math
import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from typing import Protocol as TypingProtocol

from cellar.domain.screening_assay.control_functions import control_refs
from cellar.domain.screening_assay.dose_response_config import DoseResponseConfig
from cellar.domain.screening_assay.enums import (
    AliasKind,
    CalculationScope,
    ConditionDataType,
    NameFlag,
    PlateFormat,
    PosControlSignal,
    ProtocolStatus,
    ProtocolType,
    ReadoutAggregation,
    ReadoutDataType,
    ReadoutNormalization,
    ReferenceKind,
)
from cellar.domain.screening_assay.events import (
    ProtocolCorrected,
    ProtocolCreated,
    ProtocolLocked,
    ProtocolPublished,
    ProtocolRenamed,
    ProtocolRetired,
    ProtocolUnlocked,
    ProtocolUpdated,
)
from cellar.domain.screening_assay.melt_window import MeltMeasure, MeltReadoutConfig
from cellar.domain.screening_assay.readout_best import BestDirection
from cellar.domain.shared.entity import AggregateRoot, Entity
from cellar.domain.shared.enums import ConcentrationUnit
from cellar.domain.shared.errors import ConflictError, NotFoundError, ValidationError
from cellar.domain.shared.hit_criterion import (
    HitCriterion,
    validate_hit_criteria,
)
from cellar.domain.shared.ontology import OntologyTerm
from cellar.domain.shared.protocol_naming import (
    MAX_NAME_LENGTH,
    clean_discriminator,
    normalize_name_text,
    validate_name_text,
)
from cellar.domain.shared.units import canonical_unit

# Sentinel used by partial-update mutators to distinguish "leave unchanged"
# (default) from "explicitly set to None".


def _term_labels(terms: list[OntologyTerm] | None) -> str | None:
    """Audit form of an annotation slot's terms."""
    return "; ".join(t.label for t in terms) if terms else None


class _UnsetT:
    pass


_UNSET: _UnsetT = _UnsetT()


# ---------------------------------------------------------------------------
# Protocol state machine
# ---------------------------------------------------------------------------

_PROTOCOL_TRANSITIONS: dict[ProtocolStatus, set[ProtocolStatus]] = {
    ProtocolStatus.DRAFT: {ProtocolStatus.ACTIVE},
    ProtocolStatus.ACTIVE: {ProtocolStatus.RETIRED},
    ProtocolStatus.RETIRED: set(),  # terminal
}

_TERMINAL_STATES = {ProtocolStatus.RETIRED}


# Names that collide with built-in well metadata. Using these as a readout
# definition name confuses the data model (e.g. a "concentration" readout
# row vs. the well's own concentration property) and is rejected at protocol
# design time — see Bug 4.
RESERVED_READOUT_NAMES: frozenset[str] = frozenset(
    {"concentration", "dose", "well", "plate", "batch", "compound"}
)


def is_reserved_readout_name(name: str) -> bool:
    """True if `name` collides with a cellar well-metadata field.

    These names are stored on the well (well.dose, well.batch_id, well.row+
    column → position) or the plate/protocol context, not as readout
    measurements. Used as a creation-time guard at the use-case boundary —
    NOT in the entity constructor, because legacy data with non-conforming
    names must still hydrate.
    """
    return name.strip().lower() in RESERVED_READOUT_NAMES


# Back-compat aliases — internal callers used these names.
_RESERVED_READOUT_NAMES = RESERVED_READOUT_NAMES
_is_reserved_readout_name = is_reserved_readout_name


# ---------------------------------------------------------------------------
# Pick-list value VO — readout-only (not used for ConditionDefinition)
# ---------------------------------------------------------------------------

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


_MAX_ALIAS_LENGTH = 400


@dataclass(frozen=True)
class ProtocolAlias:
    """Another name a protocol answers to. Searchable; never rendered as the name."""

    label: str
    kind: AliasKind
    recorded_at: datetime
    reason: str | None = None


# A value must match its kind's pattern after the prefix is stripped. Links are built only from
# these validated values, so a url is http(s) and nothing else (no javascript:, data:, ...).
_REFERENCE_PATTERNS: dict[ReferenceKind, re.Pattern[str]] = {
    ReferenceKind.CHEMBL_ASSAY: re.compile(r"^CHEMBL\d+$"),
    ReferenceKind.PUBCHEM_AID: re.compile(r"^\d+$"),
    ReferenceKind.DOI: re.compile(r"^10\.\d{4,9}/\S+$"),
    ReferenceKind.PMID: re.compile(r"^\d+$"),
    ReferenceKind.URL: re.compile(r"^https?://\S+$"),
}
_REFERENCE_PREFIXES: dict[ReferenceKind, re.Pattern[str]] = {
    ReferenceKind.PUBCHEM_AID: re.compile(r"^aid\s?", re.IGNORECASE),
    ReferenceKind.DOI: re.compile(r"^(https?://doi\.org/|doi:)", re.IGNORECASE),
}
_MAX_REFERENCE_LENGTH = 2000


@dataclass(frozen=True)
class ProtocolReference:
    """Where a protocol comes from: a ChEMBL assay, PubChem AID, DOI, PMID or web page.

    Built from raw input: the kind's prefix is stripped (``AID 1851``, ``https://doi.org/...``)
    and the value is validated, so two spellings of one reference are equal.
    """

    kind: ReferenceKind
    value: str

    def __post_init__(self) -> None:
        try:
            kind = ReferenceKind(self.kind)
        except ValueError:
            raise ValidationError(f"Unknown reference kind {self.kind!r}") from None
        value = self.value.strip()
        prefix = _REFERENCE_PREFIXES.get(kind)
        if prefix is not None:
            value = prefix.sub("", value, count=1)
        if len(value) > _MAX_REFERENCE_LENGTH or not _REFERENCE_PATTERNS[kind].match(value):
            raise ValidationError(f"{value or self.value!r} is not a valid {kind.value} reference")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "value", value)

    @property
    def key(self) -> str:
        """Stable identity: ``<kind>:<value>``. Indexes shift; this does not."""
        return f"{self.kind.value}:{self.value}"

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind.value, "value": self.value}

    @classmethod
    def from_stored(cls, raw: dict[str, str]) -> ProtocolReference:
        """Hydrate a stored reference as is: it was validated when it was written, and a later,
        stricter rule must not make an existing protocol unreadable."""
        ref = object.__new__(cls)
        object.__setattr__(ref, "kind", ReferenceKind(raw["kind"]))
        object.__setattr__(ref, "value", raw["value"])
        return ref


@dataclass(frozen=True)
class PickListValue:
    """A single allowed value for a pick-list-typed readout.

    `color` is optional — when None, the FE derives a stable color from
    the label hash. When set, must be a 7-char lowercase hex (#rrggbb)
    so the palette stays normalized end-to-end. The FE picks from a
    fixed palette; arbitrary hexes from the API are still validated to
    the format but otherwise accepted.
    """

    label: str
    color: str | None = None

    def __post_init__(self) -> None:
        if not self.label or not self.label.strip():
            raise ValidationError("PickListValue label must not be empty")
        if self.color is not None and not _HEX_COLOR_RE.match(self.color):
            raise ValidationError(
                f"PickListValue color must be 7-char hex (#rrggbb), got {self.color!r}"
            )

    def to_dict(self) -> dict[str, str | None]:
        return {"label": self.label, "color": self.color}

    @classmethod
    def from_dict(cls, raw: dict[str, object] | str) -> PickListValue:
        """Tolerant deserializer: accepts the rich {label, color} shape OR
        a bare string (legacy: list[str] rows pre-dating this VO)."""
        if isinstance(raw, str):
            return cls(label=raw)
        if isinstance(raw, dict):
            label = raw.get("label")
            color = raw.get("color")
            if not isinstance(label, str):
                raise ValidationError(f"PickListValue dict missing 'label' string: {raw!r}")
            return cls(
                label=label,
                color=color if isinstance(color, str) else None,
            )
        raise ValidationError(f"PickListValue must be str or dict, got {type(raw).__name__}")


def _normalize_pick_list_values(
    raw: list[PickListValue | str | dict[str, object]] | None,
) -> list[PickListValue] | None:
    """Lift mixed inputs (legacy strings, dicts from JSON, already-VO) to
    a homogeneous list[PickListValue]. None passes through unchanged so
    the entity can keep "no pick list" semantics for non-pick-list types."""
    if raw is None:
        return None
    out: list[PickListValue] = []
    for item in raw:
        if isinstance(item, PickListValue):
            out.append(item)
        else:
            out.append(PickListValue.from_dict(item))  # type: ignore[arg-type]
    return out


# ---------------------------------------------------------------------------
# Owned entities
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReadoutUsage:
    """What still uses a readout, as short reasons ("has values in 3 runs"); none = unused."""

    reasons: tuple[str, ...] = ()

    @property
    def in_use(self) -> bool:
        return bool(self.reasons)


# A quoted name in a formula: ``[Raw AU]`` (this protocol's readout) or the braces
# of ``@{PRT-00142}.{IC50 nM}`` (another protocol's).
_FORMULA_QUOTED_RE = re.compile(r"\[([^\[\]]*)\]|\{[^{}]*\}")


def _formula_names(formula: str | None, name: str) -> bool:
    """True when a formula refers to this protocol's readout ``name``: in brackets
    or, for an identifier, bare. ``@CODE.Name`` is another protocol's readout."""
    if not formula:
        return False
    if any((m.group(1) or "").strip() == name for m in _FORMULA_QUOTED_RE.finditer(formula)):
        return True
    bare = _FORMULA_QUOTED_RE.sub(" ", formula)
    return name.isidentifier() and bool(re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", bare))


def readouts_named(formula: str | None, names: Iterable[str]) -> list[str]:
    """The readouts among ``names`` that ``formula`` refers to, in the order given."""
    return [n for n in names if _formula_names(formula, n)]


def readout_name(text: str) -> str:
    """A readout name as stored: trimmed, and the increment sign a Mac's Option+J types
    (∆, U+2206) spelled as the Greek Delta (Δ) the forms use, so the two look-alikes are
    one name."""
    return text.strip().replace("\u2206", "\u0394")


class ReadoutDefinition(Entity):
    """Defines a measurement column for a protocol.

    Owned by Protocol — created and managed only through the aggregate root.

    Invariants:
        - name cannot be empty
        - calculated readout requires a formula
    """

    def __init__(
        self,
        *,
        id: uuid.UUID | None = None,
        protocol_id: uuid.UUID,
        name: str,
        description: str | None = None,
        data_type: ReadoutDataType,
        unit: str | None = None,
        aggregation: ReadoutAggregation = ReadoutAggregation.NONE,
        precision: int | None = None,
        normalizations: frozenset[ReadoutNormalization] | None = None,
        is_calculated: bool = False,
        calculation_formula: str | None = None,
        calculation_scope: CalculationScope = CalculationScope.COMPOUND,
        display_order: int = 0,
        pick_list_values: list[PickListValue | str | dict[str, object]] | None = None,
        dose_response_config: DoseResponseConfig | None = None,
        melt_config: MeltReadoutConfig | None = None,
        best_direction: BestDirection | str | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> None:
        super().__init__(id=id, created_at=created_at, updated_at=updated_at)

        if not name or not name.strip():
            raise ValidationError("ReadoutDefinition name must not be empty")
        # Reserved-name validation lives at the use-case boundary
        # (Protocol.add_readout_definition, update_readout_definition, the CDD
        # mapper). Constructor stays permissive so legacy data with
        # non-conforming names hydrates cleanly from the database.
        if is_calculated and not calculation_formula:
            raise ValidationError("Calculated readout requires a calculation_formula")
        calculation_scope = CalculationScope(calculation_scope)
        if calculation_scope is CalculationScope.WELL:
            if not is_calculated:
                raise ValidationError(
                    f"Only a calculated readout can be worked out for each well ('{name.strip()}')"
                )
            if "@" in (calculation_formula or ""):
                raise ValidationError(
                    f"A formula worked out for each well cannot use another protocol's "
                    f"readouts ('{name.strip()}')"
                )
            if ReadoutAggregation(aggregation) is ReadoutAggregation.NONE:
                raise ValidationError(
                    f"For '{name.strip()}', choose how to combine the values from each "
                    f"compound's wells (for example, take the mean)."
                )
        elif control_refs(calculation_formula or ""):
            raise ValidationError(
                f"Control averages such as neg_mean() need the formula worked out "
                f"for each well ('{name.strip()}')"
            )

        if melt_config is not None:
            label = f"Readout '{name.strip()}'"
            if data_type != ReadoutDataType.NUMERIC:
                raise ValidationError(
                    f"{label} computed from a temperature window must be numeric"
                )
            # A lowest shifting concentration is in the protocol's dose unit,
            # which only the protocol knows (checked in add_readout_definition).
            concentration_valued = melt_config.measure is MeltMeasure.LOWEST_SHIFT_CONCENTRATION
            if not concentration_valued and canonical_unit(unit) != "°C":
                raise ValidationError(f"{label} computed from a temperature window must be in °C")
            if is_calculated:
                raise ValidationError(
                    f"{label} cannot be both calculated and computed from a temperature window"
                )
            if normalizations:
                raise ValidationError(
                    f"{label} computed from a temperature window cannot have normalizations"
                )
            if aggregation == ReadoutAggregation.GEOMETRIC_MEAN and not concentration_valued:
                raise ValidationError(
                    f"{label} computed from a temperature window cannot use a geometric mean"
                )
            if dose_response_config is not None:
                raise ValidationError(
                    f"{label} computed from a temperature window cannot be fitted to a "
                    "dose-response curve"
                )

        # pick_list type requires values
        if data_type == ReadoutDataType.PICK_LIST and not pick_list_values:
            raise ValidationError(
                "ReadoutDefinition with pick_list data type requires pick_list_values"
            )
        if data_type != ReadoutDataType.PICK_LIST and pick_list_values is not None:
            raise ValidationError("pick_list_values can only be set for pick_list data type")

        # dose_response type requires config
        if data_type == ReadoutDataType.DOSE_RESPONSE and dose_response_config is None:
            raise ValidationError(
                "ReadoutDefinition with dose_response data type requires dose_response_config"
            )
        if data_type != ReadoutDataType.DOSE_RESPONSE and dose_response_config is not None:
            raise ValidationError(
                "dose_response_config can only be set for dose_response data type"
            )

        resolved_normalizations: frozenset[ReadoutNormalization] = (
            frozenset(normalizations) if normalizations is not None else frozenset()
        )

        self.protocol_id = protocol_id
        self.name = readout_name(name)
        # Which of a compound's values stands for it; None reads it as its kind implies
        # (``readout_best.best_direction``). Display only: editable while in use.
        if best_direction and best_direction not in tuple(BestDirection):
            raise ValidationError(
                f"For '{name.strip()}', choose Highest value, Lowest value, or Largest "
                f"absolute value."
            )
        self.best_direction = BestDirection(best_direction) if best_direction else None
        # Optional documentation — surfaced in the readout-data table
        # header tooltip, the import wizard, and the viewer dialog. Pure
        # cosmetic: editable on unlocked ACTIVE since no run-data
        # interpretation depends on it.
        self.description = description.strip() if description else None
        self.data_type = data_type
        self.unit = canonical_unit(unit)
        self.aggregation = aggregation
        self.precision = precision
        self.normalizations = resolved_normalizations
        self.is_calculated = is_calculated
        self.calculation_formula = calculation_formula
        self.calculation_scope = calculation_scope
        self.display_order = display_order
        # Normalize whatever shape came in (list[str] from legacy, list[dict]
        # from JSONB hydration, list[PickListValue] from fresh construction)
        # to a homogeneous list[PickListValue].
        self.pick_list_values: list[PickListValue] | None = _normalize_pick_list_values(
            pick_list_values
        )
        self.dose_response_config = dose_response_config
        self.melt_config = melt_config

    @property
    def is_derived(self) -> bool:
        """True when the value is computed, never entered: calculated or from a window."""
        return self.is_calculated or self.melt_config is not None


class ConditionDefinition(Entity):
    """Defines an experimental variable for categorizing runs.

    Owned by Protocol — created and managed only through the aggregate root.

    Invariants:
        - name cannot be empty
        - pick_list data type requires pick_list_values
        - fixed_value (the protocol-level value, e.g. Hypoxia: yes) fits the data type
    """

    def __init__(
        self,
        *,
        id: uuid.UUID | None = None,
        protocol_id: uuid.UUID,
        name: str,
        data_type: ConditionDataType,
        unit: str | None = None,
        pick_list_values: list[str] | None = None,
        fixed_value: str | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> None:
        super().__init__(id=id, created_at=created_at, updated_at=updated_at)

        if not name or not name.strip():
            raise ValidationError("ConditionDefinition name must not be empty")
        if data_type == ConditionDataType.PICK_LIST and not pick_list_values:
            raise ValidationError(
                "ConditionDefinition with pick_list data type requires pick_list_values"
            )

        self.protocol_id = protocol_id
        self.name = name.strip()
        self.data_type = data_type
        self.unit = canonical_unit(unit)
        self.pick_list_values = pick_list_values
        self.fixed_value = _clean_fixed_value(fixed_value, data_type, pick_list_values, self.name)

    @classmethod
    def from_stored(cls, *, fixed_value: str | None, **fields: Any) -> ConditionDefinition:
        """Hydrate a stored definition: its fixed value was validated when it was written, and a
        later, stricter rule must not make an existing protocol unreadable."""
        definition = cls(**fields)
        definition.fixed_value = fixed_value or None
        return definition

    @property
    def fixed_run_value(self) -> str | None:
        """The fixed value as a run stores it: the unit after a space (``72 h``)."""
        if self.fixed_value is None:
            return None
        return f"{self.fixed_value} {self.unit}" if self.unit else self.fixed_value


# A plain decimal, as frontend lib/conditions.ts accepts it (no 0x10, 1_000, inf or nan).
_DECIMAL_RE = re.compile(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?")


def _clean_fixed_value(
    value: str | None,
    data_type: ConditionDataType,
    pick_list_values: list[str] | None,
    name: str,
) -> str | None:
    """Blank is no value; a number must parse (kept as typed); a pick is one of the values."""
    value = (value or "").strip()
    if not value:
        return None
    if data_type == ConditionDataType.NUMERIC:
        if not (_DECIMAL_RE.fullmatch(value) and math.isfinite(float(value))):
            raise ValidationError(f"Fixed value of '{name}' must be a number, got '{value}'")
    elif data_type == ConditionDataType.PICK_LIST and value not in (pick_list_values or []):
        raise ValidationError(f"Fixed value of '{name}' must be one of its pick-list values")
    return value


# ---------------------------------------------------------------------------
# Protocol aggregate root
# ---------------------------------------------------------------------------


def _layers(rd: CurveReadout) -> list[str]:
    """The calculated layers a readout emits, sorted (``none`` is not a layer)."""
    return sorted(str(n) for n in rd.normalizations if n != ReadoutNormalization.NONE)


class CurveReadout(TypingProtocol):
    """What the curve rules read of a readout: a protocol's ReadoutDefinition, or a readout
    an import is about to create."""

    @property
    def name(self) -> str: ...
    @property
    def data_type(self) -> ReadoutDataType: ...
    @property
    def normalizations(self) -> frozenset[ReadoutNormalization]: ...
    @property
    def dose_response_config(self) -> DoseResponseConfig | None: ...


def curve_problems_by_curve(readouts: Sequence[CurveReadout]) -> dict[str, list[str]]:
    """Why each dose-response curve among ``readouts`` cannot fit as intended, by curve name
    (curves with no problem are left out). The messages are built from names only, so two
    snapshots of a protocol compare."""
    by_name = {rd.name: rd for rd in readouts}
    found: dict[str, list[str]] = {}
    for rd in readouts:
        if rd.data_type != ReadoutDataType.DOSE_RESPONSE:
            continue
        cfg = rd.dose_response_config
        if cfg is None:  # ReadoutDefinition refuses this; nothing to fit against
            continue
        problems: list[str] = []
        y = by_name.get(cfg.y_readout_name)
        if y is None or y.data_type != ReadoutDataType.NUMERIC:
            problems.append(
                f"'{rd.name}' fits '{cfg.y_readout_name}', which is not a numeric readout "
                "of this protocol"
            )
        # The fit reads concentration from the well; a reserved well-metadata name
        # ("concentration") says exactly that.
        x = cfg.x_readout_name
        if x is not None and x not in by_name and not is_reserved_readout_name(x):
            problems.append(
                f"'{rd.name}' uses '{cfg.x_readout_name}' for concentration, which is not a "
                "readout of this protocol"
            )
        if y is not None:
            layers = _layers(y)
            if cfg.y_normalization is not None and str(cfg.y_normalization) not in layers:
                problems.append(
                    f"'{rd.name}' fits the {cfg.y_normalization} layer, which '{y.name}' does "
                    "not calculate"
                )
            elif cfg.y_normalization is None and len(layers) > 1:
                problems.append(
                    f"'{rd.name}' must say which layer of '{y.name}' it fits ({', '.join(layers)})"
                )
        if problems:
            found[rd.name] = problems
    return found


def _curve_problems(readouts: Sequence[CurveReadout]) -> set[str]:
    return {p for problems in curve_problems_by_curve(readouts).values() for p in problems}


def _refuse_curve_problems(
    after: Sequence[ReadoutDefinition], before: Sequence[ReadoutDefinition] = ()
) -> None:
    """Refuse the problems ``after`` has that ``before`` did not: a change may not break a
    curve, and a curve broken before the change does not block unrelated edits."""
    new = _curve_problems(after) - _curve_problems(before)
    if new:
        raise ValidationError("; ".join(sorted(new)))


def _carry_curves(
    readouts: list[ReadoutDefinition], old: ReadoutDefinition, new: ReadoutDefinition
) -> list[ReadoutDefinition]:
    """Curves that plot ``old`` follow it to ``new``: a rename moves their X/Y, and a curve
    that fitted ``old``'s only layer keeps that layer once ``new`` calculates more."""
    old_layers, new_layers = _layers(old), _layers(new)
    carried: list[ReadoutDefinition] = []
    for rd in readouts:
        cfg = rd.dose_response_config
        if cfg is None or old.name not in (cfg.x_readout_name, cfg.y_readout_name):
            carried.append(rd)
            continue
        moved_cfg = replace(
            cfg,
            x_readout_name=new.name if cfg.x_readout_name == old.name else cfg.x_readout_name,
            y_readout_name=new.name if cfg.y_readout_name == old.name else cfg.y_readout_name,
        )
        if (
            cfg.y_readout_name == old.name
            and cfg.y_normalization is None
            and len(old_layers) == 1
            and len(new_layers) > 1
            and old_layers[0] in new_layers
        ):
            moved_cfg = replace(moved_cfg, y_normalization=ReadoutNormalization(old_layers[0]))
        if moved_cfg == cfg:
            carried.append(rd)
            continue
        moved = copy.copy(rd)
        moved.dose_response_config = moved_cfg
        carried.append(moved)
    return carried


def _check_formulas(definitions: list[ReadoutDefinition]) -> None:
    """Every per-well formula names readouts of the protocol, reads numbers measured per well,
    and the per-well formulas do not go round in a circle."""
    for d in definitions:
        _check_well_formula(d, definitions)
    _check_no_well_circle(definitions)


def _check_well_formula(definition: ReadoutDefinition, others: list[ReadoutDefinition]) -> None:
    """A formula worked out for each well reads numbers measured per well: numeric readouts
    entered or imported per well, and other per-well formulas. Not a temperature window's
    values or a per-compound formula's."""
    if definition.calculation_scope is not CalculationScope.WELL:
        return
    formula = definition.calculation_formula or ""
    known = {rd.name for rd in others} | {definition.name}
    for m in _FORMULA_QUOTED_RE.finditer(formula):
        name = (m.group(1) or "").strip()
        if m.group(1) is not None and name not in known:
            raise ValidationError(
                f"'{definition.name}' uses '{name}', which is not a readout of this protocol"
            )
    for rd in others:
        if rd.name == definition.name or not _formula_names(formula, rd.name):
            continue
        measured = not rd.is_calculated and rd.melt_config is None
        per_well = rd.data_type == ReadoutDataType.NUMERIC and (
            measured or rd.calculation_scope is CalculationScope.WELL
        )
        if not per_well:
            raise ValidationError(
                f"'{definition.name}' is worked out for each well, so it can only use numbers "
                f"measured per well; '{rd.name}' is not"
            )


def _check_no_well_circle(definitions: list[ReadoutDefinition]) -> None:
    """Per-well formulas that need each other (A reads B, B reads A) can never be worked out."""
    wells = {d.name: d for d in definitions if d.calculation_scope is CalculationScope.WELL}
    done: set[str] = set()

    def visit(name: str, path: list[str]) -> None:
        if name in done:
            return
        if name in path:
            loop = " → ".join([*path[path.index(name) :], name])
            raise ValidationError(
                f"Formulas worked out for each well go round in a circle: {loop}"
            )
        for dep in readouts_named(wells[name].calculation_formula, wells):
            visit(dep, [*path, name])
        done.add(name)

    for name in wells:
        visit(name, [])


def _check_dose_unit(definition: ReadoutDefinition, dose_unit: ConcentrationUnit) -> None:
    """A lowest shifting concentration is in the protocol's dose unit."""
    mc = definition.melt_config
    if (
        mc is not None
        and mc.measure is MeltMeasure.LOWEST_SHIFT_CONCENTRATION
        and canonical_unit(definition.unit) != canonical_unit(dose_unit.value)
    ):
        raise ValidationError(
            f"Use the protocol's dose unit ({dose_unit.value}) for readout '{definition.name}'."
        )


class Protocol(AggregateRoot):
    """A versioned template describing an experimental procedure and its measurements.

    Invariants:
        - At least one ReadoutDefinition required on create
        - Definitions change freely on a DRAFT; a published protocol can grow, and
          a readout nothing uses can still be renamed, restructured or removed
        - Name cannot be empty
        - Status transitions follow the state machine

    State machine:
        draft -[publish]-> active -[retire]-> retired (terminal)
    """

    def __init__(
        self,
        *,
        id: uuid.UUID | None = None,
        workspace_id: uuid.UUID,
        name: str,
        code: str | None = None,
        description: str | None = None,
        protocol_type: ProtocolType,
        category: str | None = None,
        protocol_version: int = 1,
        parent_protocol_id: uuid.UUID | None = None,
        status: ProtocolStatus = ProtocolStatus.DRAFT,
        created_by: uuid.UUID,
        created_by_org_id: uuid.UUID | None = None,
        owner_org_id: uuid.UUID | None = None,
        dose_unit: ConcentrationUnit = ConcentrationUnit.UM,
        pos_control_signal: PosControlSignal = PosControlSignal.HIGH,
        readout_definitions: list[ReadoutDefinition] | None = None,
        condition_definitions: list[ConditionDefinition] | None = None,
        control_layouts: dict[str, uuid.UUID] | None = None,
        ontology_annotations: dict[str, list[OntologyTerm]] | None = None,
        aliases: list[ProtocolAlias] | None = None,
        references: list[ProtocolReference] | None = None,
        discriminator: str | None = None,
        name_base: str | None = None,
        name_flag: NameFlag | None = None,
        recommended_hit_criteria: list[HitCriterion] | None = None,
        fingerprint: dict | None = None,
        is_locked: bool = False,
        locked_by: uuid.UUID | None = None,
        lock_reason: str | None = None,
        locked_at: datetime | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
        version: int = 1,
    ) -> None:
        super().__init__(id=id, created_at=created_at, updated_at=updated_at, version=version)

        if not name or not name.strip():
            raise ValidationError("Protocol name must not be empty")

        self.workspace_id = workspace_id
        self.name = name.strip()
        # Immutable citation handle shared by every version (PRT-00142)
        self.code = code
        self.description = description
        self.protocol_type = protocol_type
        self.category = category
        self.protocol_version = protocol_version
        self.parent_protocol_id = parent_protocol_id
        self.status = status
        self.created_by = created_by
        # Duar org ids. The creator's org is fixed at creation; the owner can change.
        self.created_by_org_id = created_by_org_id
        self.owner_org_id = owner_org_id
        # The canonical concentration unit for this assay's well doses (and IC50
        # fits). Single source of truth — every well of every run inherits this.
        self.dose_unit = dose_unit
        # Direction of the POS control's raw signal. Drives normalization +
        # Z' formula dispatch so labs can keep their wet-lab "POS = inhibitor"
        # naming without inverting the math.
        self.pos_control_signal = pos_control_signal
        self.readout_definitions: list[ReadoutDefinition] = readout_definitions or []
        self.condition_definitions: list[ConditionDefinition] = condition_definitions or []
        self.control_layouts: dict[str, uuid.UUID] = control_layouts or {}
        self.ontology_annotations: dict[str, list[OntologyTerm]] = ontology_annotations or {}
        self.aliases: list[ProtocolAlias] = list(aliases or [])
        self.references: list[ProtocolReference] = list(references or [])
        # Generated-name parts: the free discriminator, the name without it (collision key),
        # and why the name needs attention.
        self.discriminator = discriminator
        self.name_base = name_base or self.name
        self.name_flag = name_flag
        self.recommended_hit_criteria: list[HitCriterion] | None = recommended_hit_criteria
        # Authoritative-derived structural signature — recomputed by the
        # repository on every save (see compute_protocol_fingerprint). Held
        # here only so a hydrated aggregate carries it for reads.
        self.fingerprint: dict | None = fingerprint
        # Lock state — orthogonal to status. Mirrors Run.is_locked semantics:
        # an explicit freeze gate, independent of DRAFT/ACTIVE/RETIRED. Used
        # to hold a protocol still during regulatory review or cross-team
        # coordination. While locked, even safe-on-ACTIVE additions are
        # blocked; unlock to make changes.
        self.is_locked = is_locked
        self.locked_by = locked_by
        self.lock_reason = lock_reason
        self.locked_at = locked_at

        # Bind owned entities to this aggregate
        for rd in self.readout_definitions:
            rd.protocol_id = self.id
        for cd in self.condition_definitions:
            cd.protocol_id = self.id

    # ------------------------------------------------------------------
    # Guards
    # ------------------------------------------------------------------

    def _guard_transition(self, target: ProtocolStatus) -> None:
        allowed = _PROTOCOL_TRANSITIONS.get(self.status, set())
        if target not in allowed:
            raise ConflictError(f"Cannot transition protocol from '{self.status}' to '{target}'")

    def _guard_draft(self) -> None:
        """Strict guard for changes only a DRAFT may make: conditions, control
        layouts, and removing a readout whose usage is in doubt (see
        ``readout_usage``). The lock check is included because DRAFT-locked
        is also a thing (e.g. reviewing a draft before publish).
        """
        if self.is_locked:
            raise ConflictError(
                f"Protocol is locked. Reason: {self.lock_reason or '(none)'}. "
                "Unlock to make changes."
            )
        if self.status != ProtocolStatus.DRAFT:
            raise ConflictError(
                f"Cannot modify definitions of protocol in '{self.status}' status — "
                "only DRAFT protocols are editable"
            )

    def _guard_metadata_mutable(self) -> None:
        """Permissive guard for SAFE additions and cosmetic edits — DRAFT
        or unlocked ACTIVE. Used by add_readout_definition,
        add_condition_definition, set_control_layout (new format only),
        and the cosmetic-fields branch of update_readout_definition.

        Why ACTIVE qualifies: a published protocol can grow (new readouts,
        new conditions, new plate format) without invalidating prior runs
        — they simply don't have data for the new field. Renaming or
        removing what is in use still requires versioning (it breaks
        references).
        """
        if self.is_locked:
            raise ConflictError(
                f"Protocol is locked. Reason: {self.lock_reason or '(none)'}. "
                "Unlock to make changes."
            )
        if self.status == ProtocolStatus.RETIRED:
            raise ConflictError("Cannot modify a retired protocol — version a successor instead")

    def _guard_correction(self, reason: str | None) -> None:
        """Facts that feed the generated name. Drafts change freely; a published protocol
        only through a correction with a reason; locked and retired ones not at all."""
        if self.is_locked:
            raise ConflictError(
                f"Protocol is locked. Reason: {self.lock_reason or '(none)'}. "
                "Unlock to make changes."
            )
        if self.status == ProtocolStatus.RETIRED:
            raise ConflictError("Cannot change a retired protocol")
        if self.status == ProtocolStatus.ACTIVE and not (reason and reason.strip()):
            raise ValidationError("A published protocol can only be corrected with a reason")

    # ------------------------------------------------------------------
    # Factory method
    # ------------------------------------------------------------------

    @classmethod
    def create(
        cls,
        *,
        workspace_id: uuid.UUID,
        name: str,
        code: str | None = None,
        protocol_type: ProtocolType,
        created_by: uuid.UUID,
        created_by_org_id: uuid.UUID | None = None,
        description: str | None = None,
        category: str | None = None,
        dose_unit: ConcentrationUnit = ConcentrationUnit.UM,
        pos_control_signal: PosControlSignal = PosControlSignal.HIGH,
        readout_definitions: list[ReadoutDefinition] | None = None,
        condition_definitions: list[ConditionDefinition] | None = None,
        ontology_annotations: dict[str, list[OntologyTerm]] | None = None,
        discriminator: str | None = None,
        name_base: str | None = None,
        name_flag: NameFlag | None = None,
        references: list[ProtocolReference] | None = None,
    ) -> Protocol:
        if not readout_definitions:
            raise ValidationError("Protocol must have at least one ReadoutDefinition")
        references = list(references or [])
        if len({r.key for r in references}) != len(references):
            raise ConflictError("The same reference is listed twice")
        # Same rule as add_readout_definition / add_condition_definition (names are trimmed).
        for kind, defs in (
            ("ReadoutDefinition", readout_definitions),
            ("ConditionDefinition", condition_definitions or []),
        ):
            seen: set[str] = set()
            for d in defs:
                if d.name in seen:
                    raise ConflictError(f"{kind} with name '{d.name}' already exists")
                seen.add(d.name)
        if len(name.strip()) > MAX_NAME_LENGTH:
            raise ValidationError(f"Protocol name must be at most {MAX_NAME_LENGTH} characters")
        _refuse_curve_problems(readout_definitions)
        for rd in readout_definitions:
            cls._check_window_agreement(rd, readout_definitions)
            _check_dose_unit(rd, dose_unit)
        _check_formulas(readout_definitions)

        protocol = cls(
            workspace_id=workspace_id,
            name=name,
            code=code,
            description=description,
            protocol_type=protocol_type,
            category=category,
            created_by=created_by,
            created_by_org_id=created_by_org_id,
            owner_org_id=created_by_org_id,
            dose_unit=dose_unit,
            pos_control_signal=pos_control_signal,
            readout_definitions=readout_definitions,
            condition_definitions=condition_definitions,
            ontology_annotations=ontology_annotations,
            discriminator=discriminator,
            name_base=name_base,
            name_flag=name_flag,
            references=references,
        )
        protocol.register_event(
            ProtocolCreated(
                aggregate_id=protocol.id,
                aggregate_type="Protocol",
                workspace_id=workspace_id,
                name=protocol.name,
                version=protocol.protocol_version,
                protocol_type=protocol.protocol_type.value,
            )
        )
        return protocol

    # ------------------------------------------------------------------
    # Status transitions
    # ------------------------------------------------------------------

    def publish(self) -> None:
        """Promote a DRAFT protocol to ACTIVE."""
        if self.is_locked:
            raise ConflictError("Cannot publish a locked protocol — unlock first")
        if self.name_flag in (NameFlag.NEEDS_FACTS, NameFlag.NAME_CONFLICT):
            raise ConflictError(
                "This protocol's name is incomplete or clashes with another; "
                "fix it before publishing"
            )
        # A new version clones its parent's curves, broken ones included.
        _refuse_curve_problems(self.readout_definitions)
        self._guard_transition(ProtocolStatus.ACTIVE)
        self.status = ProtocolStatus.ACTIVE
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolPublished(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
            )
        )

    def retire(self, *, reason: str | None = None) -> None:
        """Retire an ACTIVE protocol."""
        if self.is_locked:
            raise ConflictError("Cannot retire a locked protocol — unlock first")
        self._guard_transition(ProtocolStatus.RETIRED)
        self.status = ProtocolStatus.RETIRED
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolRetired(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                reason=reason,
            )
        )

    # ------------------------------------------------------------------
    # Metadata updates
    # ------------------------------------------------------------------

    def update(
        self,
        *,
        description: str | None = ...,  # type: ignore[assignment]
        pos_control_signal: PosControlSignal | None = None,
    ) -> None:
        """Update mutable metadata fields. The name is generated, never set here.

        Only DRAFT protocols can be updated.
        Uses sentinel ``...`` for nullable fields.
        """
        self._guard_draft()

        if description is not ...:
            self.set_description(description)
        if pos_control_signal is not None:
            self.pos_control_signal = pos_control_signal
        self.updated_at = datetime.now(UTC)

    # ------------------------------------------------------------------
    # Generated name
    # ------------------------------------------------------------------

    def set_category(self, category: str | None, *, reason: str | None = None) -> None:
        self._guard_correction(reason)
        old = self.category
        self.category = " ".join(category.split()) if category and category.strip() else None
        self.updated_at = datetime.now(UTC)
        self._record_correction("category", old, self.category, reason)

    def relabel_category(self, label: str) -> None:
        """A category renamed by an admin: the same fact under a new word (any status)."""
        self.category = " ".join(label.split())
        self.updated_at = datetime.now(UTC)

    def set_discriminator(self, value: str | None, *, reason: str | None = None) -> None:
        self._guard_correction(reason)
        old = self.discriminator
        self.discriminator = clean_discriminator(value)
        self.updated_at = datetime.now(UTC)
        self._record_correction("discriminator", old, self.discriminator, reason)

    def set_description(self, description: str | None, *, reason: str | None = None) -> None:
        """The method: how the assay is run. Free on a draft; once published, a correction with
        a reason (a changed procedure is a new version, not a correction)."""
        self._guard_correction(reason)
        old = self.description
        self.description = description.strip() if description and description.strip() else None
        self.updated_at = datetime.now(UTC)
        self._record_correction("description", old, self.description, reason)

    def _record_correction(
        self, field: str, old: str | None, new: str | None, reason: str | None
    ) -> None:
        """A published protocol's facts change only through a correction: audit it with its
        reason even when the generated name stays the same."""
        if self.status != ProtocolStatus.ACTIVE or old == new:
            return
        self.register_event(
            ProtocolCorrected(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                field=field,
                old_value=old,
                new_value=new,
                reason=reason or "",
            )
        )

    def flag_name(self, flag: NameFlag | None) -> None:
        self.name_flag = flag

    def apply_derived_name(
        self,
        *,
        name: str,
        base: str,
        flag: NameFlag | None,
        reason: str,
        user_id: uuid.UUID | None = None,
    ) -> bool:
        """Set the generated name. Allowed in any status: a relabel changes words, not facts."""
        name, base = normalize_name_text(name), normalize_name_text(base)
        if not name:
            raise ValidationError("Protocol name must not be empty")
        if len(name) > MAX_NAME_LENGTH:
            raise ValidationError(
                f"The generated name is longer than {MAX_NAME_LENGTH} characters; "
                "shorten the discriminator or a short label"
            )
        self.name_base = base
        self.name_flag = flag
        if name == self.name:
            return False
        old = self.name
        now = datetime.now(UTC)
        self.aliases = [a for a in self.aliases if a.label.lower() != name.lower()]
        if not any(a.label.lower() == old.lower() for a in self.aliases):
            self.aliases.append(
                ProtocolAlias(label=old, kind=AliasKind.FORMER, recorded_at=now, reason=reason)
            )
        self.name = name
        self.updated_at = now
        self.register_event(
            ProtocolRenamed(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                old_name=old,
                new_name=name,
                reason=reason,
                user_id=user_id,
            )
        )
        return True

    # ------------------------------------------------------------------
    # Mutators allowed on ACTIVE (NOT draft-guarded)
    # ------------------------------------------------------------------
    # These two — set_pos_control_signal and set_recommended_hit_criteria —
    # intentionally bypass `_guard_draft`. They alter labeling/QC
    # convention without changing what was measured, so versioning is
    # overkill and historical raw data stays valid. They DO honor the
    # lock — when a protocol is locked for review, no convention flips
    # either.

    def set_pos_control_signal(self, signal: PosControlSignal) -> None:
        """Set the POS control signal direction.

        Allowed on ACTIVE protocols too — flipping the convention does not
        invalidate any historical raw data; it only changes how downstream
        normalization and QC are computed when Recompute is run. Locking
        this behind ``_guard_draft`` would force users to version a
        protocol just to fix a labeling slip, which the use case is
        specifically meant to avoid.
        """
        self._guard_metadata_mutable()
        self.pos_control_signal = signal
        self.updated_at = datetime.now(UTC)

    def set_recommended_hit_criteria(self, criteria: list[HitCriterion] | None) -> None:
        """Set or clear recommended hit criteria for this protocol.

        Intentionally NOT draft-guarded — protocol owners set criteria on
        active protocols after publishing.
        """
        self._guard_metadata_mutable()
        if criteria is not None:
            validate_hit_criteria(criteria)
        self.recommended_hit_criteria = criteria

    # ------------------------------------------------------------------
    # Locking
    # ------------------------------------------------------------------

    def lock(self, *, locked_by: uuid.UUID, reason: str) -> None:
        """Freeze the protocol metadata.

        Locking is orthogonal to the DRAFT/ACTIVE/RETIRED status — it's a
        workflow gate the screener opts into during regulatory submission,
        external review, or cross-team coordination ("don't add stuff
        mid-screen"). While locked, every mutation method raises
        ConflictError until ``unlock`` is called.

        Cannot lock a RETIRED protocol — retired is already terminal
        read-only; locking is meaningless there.
        """
        if not reason or not reason.strip():
            raise ValidationError("Lock reason is required")
        if self.status == ProtocolStatus.RETIRED:
            raise ConflictError("Cannot lock a retired protocol — already read-only")
        if self.is_locked:
            raise ConflictError("Protocol is already locked")

        self.is_locked = True
        self.locked_by = locked_by
        self.lock_reason = reason.strip()
        self.locked_at = datetime.now(UTC)
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolLocked(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                locked_by=locked_by,
                lock_reason=reason.strip(),
            )
        )

    def unlock(self, *, unlocked_by: uuid.UUID, reason: str) -> None:
        """Release the lock so the protocol can be mutated again.

        Idempotent on already-unlocked protocols — re-calling is a no-op
        with a fresh audit entry. The reason is required so the audit
        log explains why the freeze was lifted.
        """
        if not reason or not reason.strip():
            raise ValidationError("Unlock reason is required")
        if not self.is_locked:
            raise ConflictError("Protocol is not locked")

        self.is_locked = False
        self.locked_by = None
        self.lock_reason = None
        self.locked_at = None
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolUnlocked(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                unlocked_by=unlocked_by,
                reason=reason.strip(),
            )
        )

    # ------------------------------------------------------------------
    # Readout definition management
    # ------------------------------------------------------------------

    def add_readout_definition(self, definition: ReadoutDefinition) -> None:
        """Add a readout definition to this protocol.

        Allowed on DRAFT or unlocked ACTIVE — adding a new readout never
        invalidates existing runs (they simply lack data for it). Removing
        or renaming a readout in use, by contrast, requires versioning (see
        ``remove_readout_definition``, ``update_readout_definition``).
        """
        self._guard_metadata_mutable()
        if is_reserved_readout_name(definition.name):
            raise ValidationError(
                f"ReadoutDefinition name '{definition.name}' collides with a "
                f"reserved well-metadata name. Reserved: "
                f"{sorted(RESERVED_READOUT_NAMES)}."
            )
        if any(rd.name == definition.name for rd in self.readout_definitions):
            raise ConflictError(f"ReadoutDefinition with name '{definition.name}' already exists")

        _refuse_curve_problems([*self.readout_definitions, definition], self.readout_definitions)
        self._check_window_agreement(definition, self.readout_definitions)
        _check_dose_unit(definition, self.dose_unit)
        _check_formulas([*self.readout_definitions, definition])

        definition.protocol_id = self.id
        self.readout_definitions.append(definition)
        self.updated_at = datetime.now(UTC)

    @staticmethod
    def _check_window_agreement(
        definition: ReadoutDefinition, others: list[ReadoutDefinition]
    ) -> None:
        """Readouts sharing a temperature window agree on it and differ in measure."""
        mc = definition.melt_config
        if mc is None:
            return
        for rd in others:
            oc = rd.melt_config
            if rd.id == definition.id or oc is None or oc.window != mc.window:
                continue
            if not mc.same_window(oc) or mc.key == oc.key:
                raise ValidationError(
                    f"Temperature window '{mc.window}' is used by more than one readout; "
                    "they must share channel and limits and differ in what they measure"
                )

    def change_window_range(
        self, window: str, low: float, high: float, *, signed_off_runs: Sequence[str]
    ) -> None:
        """Move a transition's range on every readout of it at once.

        A draft changes freely. A published, unlocked protocol changes it until a run that is
        approved or locked holds values of the transition (``signed_off_runs`` names those runs,
        found by the caller): from then on the range is part of signed-off results and a change
        needs a new protocol version. Locked and retired protocols change nothing.
        """
        self._guard_metadata_mutable()
        readouts = [
            rd
            for rd in self.readout_definitions
            if rd.melt_config is not None and rd.melt_config.window == window
        ]
        if not readouts:
            raise NotFoundError("Transition", window)
        if self.status != ProtocolStatus.DRAFT and signed_off_runs:
            raise ConflictError(
                f"Transition '{window}' is used by approved or locked runs "
                f"({', '.join(signed_off_runs)}). Change its range in a new protocol version."
            )
        old = readouts[0].melt_config
        assert old is not None
        moved = [replace(rd.melt_config, low=low, high=high) for rd in readouts]  # validates
        for rd, cfg in zip(readouts, moved, strict=True):
            rd.melt_config = cfg
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolUpdated(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                field=f"Transition '{window}' range",
                old_value=f"{old.low:g} to {old.high:g} °C",
                new_value=f"{low:g} to {high:g} °C",
            )
        )

    def series_readout_names(self) -> frozenset[str]:
        """Readouts holding one descriptive value per batch (not per position)."""
        return frozenset(
            rd.name
            for rd in self.readout_definitions
            if rd.melt_config is not None and rd.melt_config.measure.is_series
        )

    def readout_usage(
        self, definition_id: uuid.UUID, stored: ReadoutUsage | None = None
    ) -> ReadoutUsage:
        """Everything that uses a readout: what the protocol sees in itself (another
        readout's formula or dose-response axis, its recommended hit rule), then
        ``stored`` — what the caller found outside it (values, curves, campaigns, ...).
        """
        rd = next((d for d in self.readout_definitions if d.id == definition_id), None)
        if rd is None:
            raise NotFoundError("ReadoutDefinition", str(definition_id))
        reasons: list[str] = []
        for other in self.readout_definitions:
            if other.id == rd.id:
                continue
            if _formula_names(other.calculation_formula, rd.name):
                reasons.append(f"named by the formula of '{other.name}'")
            cfg = other.dose_response_config
            if cfg is not None and rd.name in (cfg.x_readout_name, cfg.y_readout_name):
                reasons.append(f"an axis of the dose-response readout '{other.name}'")
        if any(c.readout_name == rd.name for c in self.recommended_hit_criteria or []):
            reasons.append("named by the protocol's recommended hit rule")
        return ReadoutUsage(reasons=(*reasons, *(stored.reasons if stored else ())))

    def _may_restructure(self, usage: ReadoutUsage | None) -> bool:
        """Published, unlocked, and the caller looked the readout's usage up.
        Without that answer the readout counts as in use."""
        return self.status == ProtocolStatus.ACTIVE and not self.is_locked and usage is not None

    def remove_readout_definition(
        self, definition_id: uuid.UUID, usage: ReadoutUsage | None = None
    ) -> None:
        """Remove a readout definition by ID.

        A DRAFT removes freely. An unlocked ACTIVE protocol removes a readout
        nothing uses; ``usage`` is what the caller found outside the protocol
        (see ``readout_usage``). Locked and RETIRED protocols remove nothing.

        Raises NotFoundError if the definition does not exist.
        Raises ConflictError if the readout is in use on a published protocol.
        Raises ValidationError if removal would leave zero readout definitions.
        """
        if not self._may_restructure(usage):
            self._guard_draft()

        idx = next(
            (i for i, d in enumerate(self.readout_definitions) if d.id == definition_id),
            None,
        )
        if idx is None:
            raise NotFoundError("ReadoutDefinition", str(definition_id))

        if self.status != ProtocolStatus.DRAFT:
            reasons = self.readout_usage(definition_id, usage).reasons
            if reasons:
                raise ConflictError(
                    f"Cannot remove readout '{self.readout_definitions[idx].name}' from a "
                    "published protocol while it is in use — create a new version. "
                    f"In use: {'; '.join(reasons)}."
                )
        else:
            name = self.readout_definitions[idx].name
            for curve in self.readout_definitions:
                cfg = curve.dose_response_config
                if cfg is not None and name in (cfg.x_readout_name, cfg.y_readout_name):
                    raise ConflictError(
                        f"Cannot remove '{name}': the dose-response readout '{curve.name}' "
                        f"plots it. Change or remove '{curve.name}' first."
                    )

        if len(self.readout_definitions) <= 1:
            raise ValidationError(
                "Cannot remove last ReadoutDefinition — protocol must have at least one"
            )

        self.readout_definitions.pop(idx)
        self.updated_at = datetime.now(UTC)

    def update_readout_definition(
        self,
        definition_id: uuid.UUID,
        *,
        name: str | None = None,
        description: str | _UnsetT | None = _UNSET,
        data_type: ReadoutDataType | None = None,
        unit: str | _UnsetT | None = _UNSET,
        aggregation: ReadoutAggregation | None = None,
        precision: int | _UnsetT | None = _UNSET,
        normalizations: frozenset[ReadoutNormalization] | _UnsetT | None = _UNSET,
        is_calculated: bool | None = None,
        calculation_formula: str | _UnsetT | None = _UNSET,
        calculation_scope: CalculationScope | None = None,
        display_order: int | None = None,
        pick_list_values: (
            list[PickListValue | str | dict[str, object]] | _UnsetT | None
        ) = _UNSET,
        dose_response_config: DoseResponseConfig | _UnsetT | None = _UNSET,
        melt_config: MeltReadoutConfig | _UnsetT | None = _UNSET,
        best_direction: BestDirection | _UnsetT | None = _UNSET,
        usage: ReadoutUsage | None = None,
    ) -> None:
        """Update fields on an existing readout definition.

        On DRAFT protocols: any field is editable.
        On unlocked ACTIVE protocols: cosmetic fields (display_order,
        precision, unit, best_direction) are always editable. Structural changes (rename,
        data_type, aggregation, normalizations, is_calculated/formula,
        dose_response_config, pick_list_values, melt_config) are allowed
        while nothing uses the readout — ``usage`` is what the caller found
        outside the protocol (see ``readout_usage``). Once it is in use they
        require versioning — see
        ``ProtocolVersioningService.create_new_version``.

        On locked or RETIRED protocols: nothing is editable.

        The structural-diff check is computed against the resulting
        replacement entity so partial-update sentinels (`_UNSET`) don't
        accidentally count as changes.
        """
        # Lock + RETIRED gates first — they apply regardless of which
        # fields are touched.
        self._guard_metadata_mutable()

        idx = next(
            (i for i, d in enumerate(self.readout_definitions) if d.id == definition_id),
            None,
        )
        if idx is None:
            raise NotFoundError("ReadoutDefinition", str(definition_id))

        existing = self.readout_definitions[idx]

        new_name = readout_name(name if name is not None else existing.name)
        if is_reserved_readout_name(new_name):
            raise ValidationError(
                f"ReadoutDefinition name '{new_name}' collides with a "
                f"reserved well-metadata name. Reserved: "
                f"{sorted(RESERVED_READOUT_NAMES)}."
            )
        if any(rd.name == new_name and rd.id != definition_id for rd in self.readout_definitions):
            raise ConflictError(f"ReadoutDefinition with name '{new_name}' already exists")

        # Resolve normalizations set: explicit normalizations= updates,
        # _UNSET (sentinel) carries forward existing.
        if normalizations is not _UNSET:
            new_normalizations = (
                frozenset(normalizations) if normalizations is not None else frozenset()
            )
        else:
            new_normalizations = existing.normalizations

        replacement = ReadoutDefinition(
            id=existing.id,
            protocol_id=existing.protocol_id,
            name=new_name,
            description=(
                existing.description if description is _UNSET else description  # type: ignore[arg-type]
            ),
            data_type=data_type if data_type is not None else existing.data_type,
            unit=existing.unit if unit is _UNSET else unit,  # type: ignore[arg-type]
            aggregation=aggregation if aggregation is not None else existing.aggregation,
            precision=existing.precision if precision is _UNSET else precision,  # type: ignore[arg-type]
            normalizations=new_normalizations,
            is_calculated=is_calculated if is_calculated is not None else existing.is_calculated,
            calculation_formula=(
                existing.calculation_formula
                if calculation_formula is _UNSET
                else calculation_formula  # type: ignore[arg-type]
            ),
            calculation_scope=(
                calculation_scope if calculation_scope is not None else existing.calculation_scope
            ),
            display_order=display_order if display_order is not None else existing.display_order,
            pick_list_values=(
                existing.pick_list_values if pick_list_values is _UNSET else pick_list_values  # type: ignore[arg-type]
            ),
            dose_response_config=(
                existing.dose_response_config
                if dose_response_config is _UNSET
                else dose_response_config  # type: ignore[arg-type]
            ),
            melt_config=(
                existing.melt_config if melt_config is _UNSET else melt_config  # type: ignore[arg-type]
            ),
            best_direction=(
                existing.best_direction if best_direction is _UNSET else best_direction  # type: ignore[arg-type]
            ),
            created_at=existing.created_at,
        )

        # Curves that plot this readout follow it (a published protocol only gets here
        # while the readout is unused, so this carries curves on drafts); then the
        # change may not leave a curve that cannot fit.
        after = list(self.readout_definitions)
        after[idx] = replacement
        after = _carry_curves(after, existing, replacement)
        _refuse_curve_problems(after, self.readout_definitions)

        self._check_window_agreement(replacement, self.readout_definitions)
        _check_dose_unit(replacement, self.dose_unit)
        _check_formulas(after)

        # Structural-diff guard for non-DRAFT protocols. Cosmetic fields
        # (display_order, precision, unit text) can be edited on unlocked
        # ACTIVE — they only affect display, not the run-data contract.
        # Structural changes break whatever refers to the readout, so once
        # it is in use the only safe path is versioning.
        if self.status != ProtocolStatus.DRAFT:
            structural: list[str] = []
            if replacement.name != existing.name:
                structural.append(f"name ('{existing.name}' → '{replacement.name}')")
            if replacement.data_type != existing.data_type:
                structural.append("data_type")
            if replacement.aggregation != existing.aggregation:
                structural.append("aggregation")
            if replacement.normalizations != existing.normalizations:
                structural.append("normalizations")
            if replacement.is_calculated != existing.is_calculated:
                structural.append("is_calculated")
            if replacement.calculation_formula != existing.calculation_formula:
                structural.append("calculation_formula")
            if replacement.calculation_scope != existing.calculation_scope:
                structural.append("calculation_scope")
            if replacement.pick_list_values != existing.pick_list_values:
                structural.append("pick_list_values")
            if replacement.dose_response_config != existing.dose_response_config:
                structural.append("dose_response_config")
            if replacement.melt_config != existing.melt_config:
                structural.append("melt_config")
            reasons = self.readout_usage(definition_id, usage).reasons
            if structural and (reasons or not self._may_restructure(usage)):
                in_use = f" In use: {'; '.join(reasons)}." if reasons else ""
                raise ConflictError(
                    f"Cannot change {', '.join(structural)} on a non-draft "
                    f"protocol — create a new version. Cosmetic fields "
                    f"(display_order, precision, unit) are allowed on "
                    f"unlocked ACTIVE.{in_use}"
                )

        self.readout_definitions[:] = after
        self.updated_at = datetime.now(UTC)

    # ------------------------------------------------------------------
    # Condition definition management
    # ------------------------------------------------------------------

    def add_condition_definition(self, definition: ConditionDefinition) -> None:
        """Add a condition definition to this protocol.

        Allowed on DRAFT or unlocked ACTIVE — adding a new condition never
        invalidates existing runs. They simply lack a value for the new
        key in their ``conditions`` JSONB. Removing or renaming requires
        versioning (run records reference conditions by name).
        """
        self._guard_metadata_mutable()
        # A defining value on a published protocol changes only through a correction.
        if self.status != ProtocolStatus.DRAFT and definition.fixed_value is not None:
            raise ConflictError("Add the condition, then set its fixed value with Correct details")
        if any(cd.name == definition.name for cd in self.condition_definitions):
            raise ConflictError(
                f"ConditionDefinition with name '{definition.name}' already exists"
            )
        definition.protocol_id = self.id
        self.condition_definitions.append(definition)
        self.updated_at = datetime.now(UTC)

    def remove_condition_definition(self, definition_id: uuid.UUID) -> None:
        """Remove a condition definition by ID.

        Raises NotFoundError if the definition does not exist.
        """
        self._guard_draft()

        idx = next(
            (i for i, d in enumerate(self.condition_definitions) if d.id == definition_id),
            None,
        )
        if idx is None:
            raise NotFoundError("ConditionDefinition", str(definition_id))

        self.condition_definitions.pop(idx)
        self.updated_at = datetime.now(UTC)

    def update_condition_definition(
        self,
        definition_id: uuid.UUID,
        *,
        name: str | None = None,
        data_type: ConditionDataType | None = None,
        unit: str | _UnsetT | None = _UNSET,
        pick_list_values: list[str] | _UnsetT | None = _UNSET,
        fixed_value: str | _UnsetT | None = _UNSET,
    ) -> None:
        """Update fields on an existing condition definition."""
        self._guard_draft()

        idx = next(
            (i for i, d in enumerate(self.condition_definitions) if d.id == definition_id),
            None,
        )
        if idx is None:
            raise NotFoundError("ConditionDefinition", str(definition_id))

        existing = self.condition_definitions[idx]
        new_name = readout_name(name if name is not None else existing.name)
        if any(
            cd.name == new_name and cd.id != definition_id for cd in self.condition_definitions
        ):
            raise ConflictError(f"ConditionDefinition with name '{new_name}' already exists")

        replacement = ConditionDefinition(
            id=existing.id,
            protocol_id=existing.protocol_id,
            name=new_name,
            data_type=data_type if data_type is not None else existing.data_type,
            unit=existing.unit if unit is _UNSET else unit,  # type: ignore[arg-type]
            pick_list_values=(
                existing.pick_list_values if pick_list_values is _UNSET else pick_list_values  # type: ignore[arg-type]
            ),
            fixed_value=existing.fixed_value if fixed_value is _UNSET else fixed_value,  # type: ignore[arg-type]
            created_at=existing.created_at,
        )
        self.condition_definitions[idx] = replacement
        self.updated_at = datetime.now(UTC)

    def set_condition_fixed_value(
        self, definition_id: uuid.UUID, value: str | None, *, reason: str | None = None
    ) -> None:
        """The value that defines the protocol (Hypoxia: yes, 72 h). Drafts change it freely;
        a published protocol only through a correction with a reason; locked ones not at all."""
        self._guard_correction(reason)
        cd = next((d for d in self.condition_definitions if d.id == definition_id), None)
        if cd is None:
            raise NotFoundError("ConditionDefinition", str(definition_id))
        old = cd.fixed_value
        cd.fixed_value = _clean_fixed_value(value, cd.data_type, cd.pick_list_values, cd.name)
        self.updated_at = datetime.now(UTC)
        self._record_correction(f"condition:{cd.name}", old, cd.fixed_value, reason)

    # ------------------------------------------------------------------
    # Control layout management
    # ------------------------------------------------------------------

    def set_control_layout(self, plate_format: PlateFormat, template_id: uuid.UUID) -> None:
        """Set a default control layout (plate template) for a plate format.

        Adding a layout for a *new* plate format is safe on unlocked ACTIVE —
        existing runs ran on different formats and are unaffected.

        REPLACING an existing format's layout requires DRAFT — every run
        that already used this format had its Z′ + normalization computed
        against the old layout, and silently swapping it would change how
        Recompute interprets historical data.
        """
        if plate_format.value in self.control_layouts:
            self._guard_draft()
        else:
            self._guard_metadata_mutable()
        self.control_layouts[plate_format.value] = template_id
        self.updated_at = datetime.now(UTC)

    def remove_control_layout(self, plate_format: PlateFormat) -> None:
        """Remove the default control layout for a plate format."""
        self._guard_draft()
        if plate_format.value in self.control_layouts:
            del self.control_layouts[plate_format.value]
            self.updated_at = datetime.now(UTC)

    # ------------------------------------------------------------------
    # Ontology annotation management
    # ------------------------------------------------------------------

    def add_nickname(self, label: str) -> None:
        """What people call this protocol. Cosmetic: allowed in any status, even locked."""
        validate_name_text(label, what="Nickname")
        cleaned = " ".join(label.split())
        if not cleaned:
            raise ValidationError("Nickname must not be empty")
        if len(cleaned) > _MAX_ALIAS_LENGTH:
            raise ValidationError(f"Nickname must be at most {_MAX_ALIAS_LENGTH} characters")
        key = cleaned.lower()
        if key == self.name.lower() or any(a.label.lower() == key for a in self.aliases):
            raise ConflictError(f"'{cleaned}' is already a name or alias of this protocol")
        self.aliases.append(
            ProtocolAlias(label=cleaned, kind=AliasKind.NICKNAME, recorded_at=datetime.now(UTC))
        )
        self.updated_at = datetime.now(UTC)

    def remove_nickname(self, label: str) -> None:
        key = " ".join(label.split()).lower()
        keep = [
            a
            for a in self.aliases
            if not (a.kind == AliasKind.NICKNAME and a.label.lower() == key)
        ]
        if len(keep) == len(self.aliases):
            raise NotFoundError("Nickname", label)
        self.aliases = keep
        self.updated_at = datetime.now(UTC)

    def change_owner(self, owner_org_id: uuid.UUID) -> None:
        """Hand the protocol to another org. Ownership isn't scientific content:
        allowed in any status, even locked."""
        if owner_org_id == self.owner_org_id:
            return
        old, self.owner_org_id = self.owner_org_id, owner_org_id
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolUpdated(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                field="owner_org_id",
                old_value=str(old) if old else None,
                new_value=str(owner_org_id),
            )
        )

    def add_reference(self, reference: ProtocolReference) -> None:
        """Provenance: describes the protocol without defining it, so draft and active take it;
        locked and retired do not."""
        self._guard_metadata_mutable()
        if any(r.key == reference.key for r in self.references):
            raise ConflictError(f"'{reference.value}' is already a reference of this protocol")
        self.references.append(reference)
        self._record_reference(None, reference.key)

    def remove_reference(self, key: str) -> None:
        """Remove by ``<kind>:<value>`` (see ``ProtocolReference.key``)."""
        self._guard_metadata_mutable()
        keep = [r for r in self.references if r.key != key]
        if len(keep) == len(self.references):
            raise NotFoundError("Reference", key)
        self.references = keep
        self._record_reference(key, None)

    def _record_reference(self, old: str | None, new: str | None) -> None:
        self.updated_at = datetime.now(UTC)
        self.register_event(
            ProtocolUpdated(
                aggregate_id=self.id,
                aggregate_type="Protocol",
                workspace_id=self.workspace_id,
                field="references",
                old_value=old,
                new_value=new,
            )
        )

    def set_ontology_annotation(
        self, slot: str, terms: list[OntologyTerm], *, reason: str | None = None
    ) -> None:
        """Set ontology terms for a named annotation slot."""
        self._guard_correction(reason)
        if not slot or not slot.strip():
            raise ValidationError("Ontology annotation slot name must not be empty")
        old = _term_labels(self.ontology_annotations.get(slot.strip()))
        self.ontology_annotations[slot.strip()] = terms
        self.updated_at = datetime.now(UTC)
        self._record_correction(slot.strip(), old, _term_labels(terms), reason)

    def remove_ontology_annotation(self, slot: str, *, reason: str | None = None) -> None:
        """Remove all ontology terms for a named annotation slot."""
        self._guard_correction(reason)
        if slot in self.ontology_annotations:
            old = _term_labels(self.ontology_annotations.pop(slot))
            self.updated_at = datetime.now(UTC)
            self._record_correction(slot, old, None, reason)
