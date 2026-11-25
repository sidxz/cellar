"""Screening & Assay context enums."""

from collections.abc import Iterable
from enum import StrEnum


class ProtocolType(StrEnum):
    """Classification of experimental protocol."""

    BIOCHEMICAL = "biochemical"
    WHOLE_CELL = "whole_cell"  # organism-based: bacteria / parasites grown as the assay system
    CELL_BASED = "cell_based"  # cell lines (cytotoxicity, reporter, receptor assays)
    ADMET = "admet"
    IN_VIVO = "in_vivo"
    ANALYTICAL = "analytical"
    PHYSICOCHEMICAL = "physicochemical"
    IN_SILICO = "in_silico"  # predictions (QSAR, docking): never pooled with measurements


class AliasKind(StrEnum):
    """Why a protocol answers to another name."""

    FORMER = "former"  # a name it had before a rename (recorded automatically)
    NICKNAME = "nickname"  # what people call it (MABA, LORA, HLM CLint)


class ReferenceKind(StrEnum):
    """Where a protocol comes from: an assay record or the paper/page that describes it."""

    CHEMBL_ASSAY = "chembl_assay"
    PUBCHEM_AID = "pubchem_aid"
    DOI = "doi"
    PMID = "pmid"
    URL = "url"


class NameFlag(StrEnum):
    """Why a protocol's generated name needs attention."""

    NEEDS_FACTS = "needs_facts"  # a field the category's pattern needs is empty; cannot publish
    NEEDS_DISCRIMINATOR = "needs_discriminator"  # another protocol shares the base name
    NAME_CONFLICT = "name_conflict"  # a registry rename made two names identical; cannot publish


class ProtocolStatus(StrEnum):
    """Lifecycle status of a protocol."""

    DRAFT = "draft"
    ACTIVE = "active"
    RETIRED = "retired"


class ReadoutDataType(StrEnum):
    """Data type of a readout measurement."""

    NUMERIC = "numeric"
    TEXT = "text"
    PICK_LIST = "pick_list"
    FILE = "file"
    DATE = "date"
    DOSE_RESPONSE = "dose_response"
    BATCH_LINK = "batch_link"


class ReadoutAggregation(StrEnum):
    """How replicate readout values are aggregated."""

    NONE = "none"
    MEAN = "mean"
    MEDIAN = "median"
    GEOMETRIC_MEAN = "geometric_mean"
    MIN = "min"
    MAX = "max"


class ReadoutNormalization(StrEnum):
    """Normalization method applied to readout values."""

    NONE = "none"
    PERCENT_INHIBITION = "percent_inhibition"
    PERCENT_ACTIVATION = "percent_activation"
    PERCENT_CONTROL = "percent_control"
    Z_SCORE = "z_score"


def primary_normalization(
    normalizations: Iterable[str | ReadoutNormalization] | None,
) -> str | None:
    """A readout's primary normalization layer: the first formula other than ``none`` in
    sorted order, so every process (and the API, which lists them sorted) agrees. ``None``
    when it declares none (the raw layer is all there is)."""
    return next(
        (
            n
            for n in sorted(str(n) for n in normalizations or ())
            if n != ReadoutNormalization.NONE
        ),
        None,
    )


def unit_for_normalization(normalization_applied: str | None, raw_unit: str | None) -> str | None:
    """Display unit for a value that came through a given normalization layer.

    Normalization formulas have well-defined output units that override the
    raw readout's unit (a "Raw Data" readout in nM still produces "%" after
    PERCENT_INHIBITION). Unknown / future formulas fall back to the raw unit
    so display stays reasonable without code changes. Returns ``None`` for
    the unitless Z-score formula.
    """
    if normalization_applied is None:
        return raw_unit
    try:
        formula = ReadoutNormalization(normalization_applied)
    except ValueError:
        return raw_unit
    if formula in (
        ReadoutNormalization.PERCENT_INHIBITION,
        ReadoutNormalization.PERCENT_ACTIVATION,
        ReadoutNormalization.PERCENT_CONTROL,
    ):
        return "%"
    if formula == ReadoutNormalization.Z_SCORE:
        return None
    return raw_unit


class ConditionDataType(StrEnum):
    """Data type of a condition variable."""

    NUMERIC = "numeric"
    TEXT = "text"
    PICK_LIST = "pick_list"


class TargetType(StrEnum):
    """Classification of a biological target.

    Superset of prot-cellar's ``TargetType`` — the mirror must accept every
    value the source can emit (unknown source values map to ``UNKNOWN``).
    """

    SINGLE_PROTEIN = "single_protein"
    DOMAIN = "domain"
    PROTEIN_COMPLEX = "protein_complex"
    PROTEIN_FAMILY = "protein_family"
    PROTEIN_PROTEIN_INTERACTION = "protein_protein_interaction"
    NUCLEIC_ACID = "nucleic_acid"
    ORGANISM = "organism"
    CELL_LINE = "cell_line"
    TISSUE = "tissue"
    UNKNOWN = "unknown"


# PlateFormat is shared across screening and inventory — canonical definition
# lives in domain.shared.enums. Re-exported here for backwards compatibility.
from cellar.domain.shared.enums import PlateFormat as PlateFormat  # noqa: E402

# WellType is shared across screening and inventory — canonical definition
# lives in domain.shared.enums. Re-exported here for backwards compatibility.
from cellar.domain.shared.enums import WellType as WellType  # noqa: E402


class RunStatus(StrEnum):
    """Lifecycle status of an assay run."""

    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    APPROVED = "approved"
    REJECTED = "rejected"


class RunRelationshipType(StrEnum):
    """How a child run relates to its parent."""

    CONFIRMATION_OF = "confirmation_of"
    REPEAT_OF = "repeat_of"
    FOLLOW_UP_TO = "follow_up_to"


class HillSlopeConstraint(StrEnum):
    """How the Hill slope parameter is constrained during curve fitting."""

    UNCONSTRAINED = "unconstrained"
    FIXED_AT_ONE = "fixed_at_one"
    POSITIVE_ONLY = "positive_only"
    NEGATIVE_ONLY = "negative_only"


class CalculationScope(StrEnum):
    """What a calculated readout's formula is worked out for."""

    COMPOUND = "compound"  # each compound's averaged values
    WELL = "well"  # each well's values and its plate's control averages


class NormalizationScope(StrEnum):
    """Scope for control-based normalization of readout values."""

    PER_PLATE = "per_plate"
    PER_RUN = "per_run"
    NONE = "none"


class CurveType(StrEnum):
    """Type of dose-response curve measurement."""

    IC50 = "ic50"
    EC50 = "ec50"
    KI = "ki"
    KD = "kd"
    LD50 = "ld50"
    TD50 = "td50"


class InterceptKind(StrEnum):
    """Direction language for an intercept on a dose-response curve.

    - ``IC`` (Inhibition concentration): for decreasing curves; ``ICN`` is the
      concentration at which the response has dropped N% below the upper
      plateau toward the lower plateau (e.g. IC50 = halfway down).
    - ``EC`` (Effective concentration): for increasing curves; ``ECN`` is the
      concentration at which the response has risen N% above the lower
      plateau toward the upper plateau.

    Industry standard: CDD, GraphPad Prism, Genedata. Both kinds resolve to
    the same Hill inverse — only the direction of measurement differs.
    """

    IC = "ic"
    EC = "ec"


class InterceptBasis(StrEnum):
    """How an intercept's ``level`` is interpreted on the curve.

    - ``RELATIVE_PERCENT``: ``level`` is a percent (0..100) of the response
      window between bottom and top — CDD's "relative (%)" mode. IC50 = 50,
      IC90 = 90.
    - ``ABSOLUTE``: ``level`` is an absolute Y value the curve must cross.
    """

    RELATIVE_PERCENT = "relative_percent"
    ABSOLUTE = "absolute"


class CurveClass(StrEnum):
    """Shape classification of a dose-response curve."""

    FULL = "full"
    PARTIAL = "partial"
    BELL_SHAPED = "bell_shaped"
    INACTIVE = "inactive"
    # At or past the primary intercept's level at every tested dose (its value reads
    # "< lowest dose"); mirrors INACTIVE, which reads "> highest dose".
    ACTIVE_ALL_DOSES = "active_all_doses"


def allowed_curve_classes(classes: Iterable[str]) -> set[str]:
    """The curve classes a saved class list (a campaign's row filter, a "Curve Class" hit
    rule, a search's class filter) lets through. Allowing ``full`` allows
    ``active_all_doses``: a curve active at every tested dose is a stronger result than a
    full one (its potency lies below the doses), and a list saved before the class existed
    named such curves full."""
    allowed = {str(c) for c in classes}
    if CurveClass.FULL in allowed:
        allowed.add(CurveClass.ACTIVE_ALL_DOSES.value)
    return allowed


class PosControlSignal(StrEnum):
    """What raw signal the POSITIVE_CONTROL wells produce.

    Resolves the convention slip between two wet-lab labelings of "POS":

    - ``HIGH``: POS = uninhibited / DMSO / max-activity reference (signal is
      high when there is no inhibitor). Standard convention for the
      built-in % Inhibition / % Activation formulas.
    - ``LOW``: POS = known-inhibitor / no-enzyme / blank reference (signal
      is low because the readout is suppressed). When set, the normalizer
      and Z' calculator swap POS/NEG roles in the formula inputs so the
      math reads correctly with the lab's convention.
    """

    HIGH = "high"
    LOW = "low"


class HolderKind(StrEnum):
    """What physically holds the measured positions of a run plate."""

    PLATE = "plate"
    CASSETTE = "cassette"
