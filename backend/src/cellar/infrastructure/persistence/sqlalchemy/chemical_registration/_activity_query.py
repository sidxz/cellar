"""Activity-based search SQL builders.

Composes molecule filters from screening data — both dose-response curves
and individual readout points — with optional run-scoping (any, latest,
specific, date_range, past_n_days, all).
"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy import column
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import ColumnElement

from cellar.domain.screening_assay.enums import allowed_curve_classes
from cellar.domain.screening_assay.readout_name import normalize_readout_name
from cellar.domain.shared.enums import ConcentrationUnit
from cellar.domain.shared.units import canonical_unit
from cellar.infrastructure.persistence.sqlalchemy.chemical_registration.models import (
    MoleculeModel,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay._compound_rows_sql import (
    COMPOUND_RESULT,
    CurveIntercept,
    primary_intercept,
    reported_curve_value,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay._run_scope_sql import (
    NOT_REJECTED,
    not_in_rejected_run,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.models import (
    DoseResponseCurveModel,
    ProtocolModel,
    ReadoutDataModel,
    ReadoutDefinitionModel,
    RunModel,
)

# "Latest run" = the experiment run most recently (run date), the same order
# the results grid uses to pick a compound's latest value. created_at only
# breaks ties — an old run imported today is not the latest experiment.
# Same order as RunScope.protocol_latest (_run_scope_sql): a tie never picks differently.
_LATEST_RUN_ORDER = (RunModel.run_date.desc(), RunModel.created_at.desc(), RunModel.id.desc())

_ACTIVITY_OP_MAP: dict[str, str] = {
    "eq": "__eq__",
    "lt": "__lt__",
    "lte": "__le__",
    "gt": "__gt__",
    "gte": "__ge__",
    # "between" is handled separately (uses min+max instead of value).
}


def _sql_normalized_name(col: Any) -> ColumnElement:
    return sa.func.lower(sa.func.btrim(sa.func.regexp_replace(col, r"\s+", " ", "g")))


def _activity_clause(criterion: dict[str, Any], workspace_id: uuid.UUID) -> ColumnElement:
    """Filter molecules by biological activity values.

    Each condition names a readout-def and a ``source`` discriminator
    (``"dr_curve"`` → dose_response_curves table, ``"readout_data"`` → the
    raw readout_data table). The readout-def is identity-bearing — on a
    multi-DR protocol where two DR readouts share a curve_type (target
    IC50 + counter-screen IC50), the readout-def is the only thing that
    tells them apart.

    Shapes accepted:
        - **Multi-where:** ``where: [{source, readout_definition_id,
          operator, value or min/max}, ...]`` — each condition becomes a
          subquery, all ANDed together. Empty list ⇒ presence-only filter.
        - **Single-where:** inline ``source`` + ``readout_definition_id``
          plus ``operator`` and ``value`` (or ``min``/``max`` for
          ``between``). Treated as a single-element where list.
        - **Presence-only:** neither shape provides a where condition.

    ``protocol_id`` may be absent/None ⇒ **any protocol**. Only these shapes
    are allowed there: presence-only; ``curve_class``; readout-def-less
    ``dr_curve`` (potency in µM, normalized via each protocol's dose_unit,
    optionally scoped to one intercept via ``intercept_key``); and
    readout-def-less ``readout_data`` with a ``readout_name`` (matches
    readout-defs across protocols by normalized name + unit, no unit
    conversion). Every other shape — a ``readout_definition_id`` without a
    ``protocol_id``, or any ``run_scope`` other than ``any`` — is per-protocol
    by nature and rejected.

    ``run_scope`` (optional) restricts every condition to a subset of runs:
        - ``{"mode": "any"}`` (default): no constraint.
        - ``{"mode": "latest"}``: most recent run for this protocol.
        - ``{"mode": "specific", "run_id": ...}``: a single run.
        - ``{"mode": "date_range", "date_from": ..., "date_to": ...}``.
        - ``{"mode": "past_n_days", "days": N}``: rolling window.
        - ``{"mode": "all"}``: molecule satisfies in every run that has data
          for it (positive match AND no counterexample row).
    """
    protocol_id = criterion.get("protocol_id") or None
    run_scope = criterion.get("run_scope")
    where_list = _normalize_where(criterion)

    scoped = isinstance(run_scope, dict) and run_scope.get("mode", "any") != "any"
    if protocol_id is None and scoped:
        msg = "run_scope needs a protocol_id; any-protocol activity only supports mode='any'"
        raise ValueError(msg)

    if not where_list:
        return _activity_presence_clause(workspace_id, protocol_id, run_scope)

    clauses = [
        _activity_where_clause(cond, protocol_id, workspace_id, run_scope) for cond in where_list
    ]
    if len(clauses) == 1:
        return clauses[0]
    return sa.and_(*clauses)


def _normalize_where(criterion: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a list of where-conditions, normalizing the inline single-where shape."""
    where = criterion.get("where")
    if isinstance(where, list):
        return [c for c in where if isinstance(c, dict)]
    if not criterion.get("readout_definition_id"):
        return []
    inline: dict[str, Any] = {
        "source": criterion.get("source", "dr_curve"),
        "readout_definition_id": criterion["readout_definition_id"],
        "operator": criterion.get("operator", "lt"),
    }
    if "value" in criterion:
        inline["value"] = criterion["value"]
    if "min" in criterion:
        inline["min"] = criterion["min"]
    if "max" in criterion:
        inline["max"] = criterion["max"]
    if criterion.get("intercept_key") is not None:
        inline["intercept_key"] = criterion["intercept_key"]
    return [inline]


def _activity_where_clause(
    cond: dict[str, Any],
    protocol_id: Any,
    workspace_id: uuid.UUID,
    run_scope: Any,
) -> ColumnElement:
    """Compose a single where-condition into a molecule-id subquery."""
    source = cond.get("source", "dr_curve")

    # Curve-class is a categorical filter against dose_response_curves.curve_class.
    # It spans *every* DR curve in scope (no readout-def constraint) — matches
    # any molecule that has at least one curve of the picked class in the
    # protocol/scope. Coarser than the dr_curve / readout_data filters.
    if source == "curve_class":
        classes = cond.get("curve_classes") or []
        if not isinstance(classes, list) or not classes:
            msg = "curve_class source requires non-empty curve_classes list"
            raise ValueError(msg)
        base_filters: list[ColumnElement] = [
            DoseResponseCurveModel.workspace_id == workspace_id,
            DoseResponseCurveModel.curve_class.in_(sorted(allowed_curve_classes(classes))),
            not_in_rejected_run(DoseResponseCurveModel.run_id, workspace_id),
        ]
        if protocol_id is not None:
            base_filters.append(DoseResponseCurveModel.protocol_id == protocol_id)
        scope_filter = _run_scope_filter(
            run_scope, workspace_id, protocol_id, DoseResponseCurveModel.run_id
        )
        if scope_filter is not None:
            base_filters.append(scope_filter)
        return MoleculeModel.id.in_(
            sa.select(DoseResponseCurveModel.molecule_id).where(*base_filters)
        )

    rd_id = cond.get("readout_definition_id")
    if protocol_id is None:
        if source == "readout_data" and not rd_id:
            return _readout_name_any_protocol_clause(cond, workspace_id)
        if source == "dr_curve" and not rd_id:
            return _potency_any_protocol_clause(cond, workspace_id)
    if not rd_id:
        msg = "where condition needs readout_definition_id"
        raise ValueError(msg)
    if protocol_id is None:
        msg = "where condition with readout_definition_id needs protocol_id"
        raise ValueError(msg)

    if source == "dr_curve":
        # Pick the column to filter on. The primary intercept is the headline
        # `fitted_value` (indexed, fast). Secondary intercepts (EC90 on an EC50-
        # primary fit, etc.) live in the `intercept_values` JSONB array — keyed
        # by (kind, level) per the spec at
        # docs/superpowers/specs/2026-05-13-dynamic-intercept-columns-design.md.
        data_col, qualifier_col = reported_curve_value(
            DoseResponseCurveModel, _curve_intercept(cond.get("intercept_key"))
        )
        molecule_col = DoseResponseCurveModel.molecule_id
        run_id_col = DoseResponseCurveModel.run_id
        base_filters = [
            DoseResponseCurveModel.workspace_id == workspace_id,
            DoseResponseCurveModel.readout_definition_id == rd_id,
        ]
    elif source == "readout_data":
        data_col = ReadoutDataModel.value_numeric
        qualifier_col = ReadoutDataModel.value_qualifier
        molecule_col = ReadoutDataModel.molecule_id
        run_id_col = ReadoutDataModel.run_id
        # A readout-def stores its raw rows and each normalized layer
        # (``normalization_applied``, e.g. percent_inhibition) side by side.
        # Mixing them compares "% inhibition > 50" against raw signal counts,
        # so a condition targets exactly one layer — raw unless it names one.
        normalization = cond.get("normalization")
        base_filters = [
            ReadoutDataModel.workspace_id == workspace_id,
            ReadoutDataModel.readout_definition_id == rd_id,
            # One NULL in a NOT IN subquery ("every run" counterexamples,
            # negated filters) makes it match nothing.
            ReadoutDataModel.molecule_id.is_not(None),
            # A compound's results only: its control/reference wells are plate QC.
            COMPOUND_RESULT,
            ReadoutDataModel.is_outlier == False,  # noqa: E712
            ReadoutDataModel.normalization_applied == normalization
            if normalization
            else ReadoutDataModel.normalization_applied.is_(None),
        ]
    else:
        msg = f"Unknown activity where source: {source!r}"
        raise ValueError(msg)

    clause = _matching(
        molecule_col,
        run_id_col,
        base_filters,
        data_col,
        qualifier_col,
        cond,
        protocol_id,
        workspace_id,
        run_scope,
    )
    if source == "dr_curve" and cond.get("intercept_key") is None:
        return sa.or_(
            clause, _reported_endpoint_clause(cond, protocol_id, workspace_id, run_scope)
        )
    return clause


def _matching(
    molecule_col: Any,
    run_id_col: Any,
    base_filters: list[ColumnElement[bool]],
    data_col: Any,
    qualifier_col: Any,
    cond: dict[str, Any],
    protocol_id: Any,
    workspace_id: uuid.UUID,
    run_scope: Any,
) -> ColumnElement[bool]:
    """Molecules with a row in scope that meets ``cond`` (and, for an "all" run scope,
    none that misses it)."""
    filters = [*base_filters, not_in_rejected_run(run_id_col, workspace_id)]
    scope_filter = _run_scope_filter(run_scope, workspace_id, protocol_id, run_id_col)
    if scope_filter is not None:
        filters.append(scope_filter)

    # coalesce: an ND value (missing intercept, no dose to quote) satisfies no
    # cutoff — and in "all" mode it is a counterexample, not a skipped row.
    value_filter = sa.func.coalesce(
        _qualified_value_filter(data_col, qualifier_col, cond), sa.false()
    )

    # "all" semantics: molecule has at least one satisfying row AND no
    # non-satisfying row in scope. Implemented as IN(positive) AND NOT IN(negative).
    if isinstance(run_scope, dict) and run_scope.get("mode") == "all":
        positive = MoleculeModel.id.in_(sa.select(molecule_col).where(*filters, value_filter))
        no_violation = ~MoleculeModel.id.in_(
            sa.select(molecule_col).where(*filters, ~value_filter)
        )
        return sa.and_(positive, no_violation)

    return MoleculeModel.id.in_(sa.select(molecule_col).where(*filters, value_filter))


def _reported_endpoint_clause(
    cond: dict[str, Any], protocol_id: Any, workspace_id: uuid.UUID, run_scope: Any
) -> ColumnElement[bool]:
    """A dose-response condition on the primary intercept, met by reported endpoints.

    A molecule with no curve on the readout in scope is read from its reported
    endpoints (well-less raw values on the readout, a summary import), as the search
    cell shows it: rule D1, curves win. Their bounds stay bounds (">50" is no hit for
    "< 60").
    """
    # ponytail: an endpoint is compared in its readout's unit, a curve in the protocol's
    # dose unit; they agree for every summary import seen (µM). Convert if they ever don't.
    rd_id = cond["readout_definition_id"]
    drc = DoseResponseCurveModel
    curve_filters = [
        drc.workspace_id == workspace_id,
        drc.readout_definition_id == rd_id,
        drc.molecule_id.is_not(None),
        not_in_rejected_run(drc.run_id, workspace_id),
    ]
    curve_scope = _run_scope_filter(run_scope, workspace_id, protocol_id, drc.run_id)
    if curve_scope is not None:
        curve_filters.append(curve_scope)
    fitted = MoleculeModel.id.in_(sa.select(drc.molecule_id).where(*curve_filters))

    rd = ReadoutDataModel
    endpoint_filters: list[ColumnElement[bool]] = [
        rd.workspace_id == workspace_id,
        rd.readout_definition_id == rd_id,
        rd.molecule_id.is_not(None),
        rd.well_id.is_(None),
        rd.is_computed == False,  # noqa: E712
        rd.is_outlier == False,  # noqa: E712
        rd.normalization_applied.is_(None),
        rd.value_numeric.is_not(None),
    ]
    reported = _matching(
        rd.molecule_id,
        rd.run_id,
        endpoint_filters,
        rd.value_numeric,
        rd.value_qualifier,
        cond,
        protocol_id,
        workspace_id,
        run_scope,
    )
    return sa.and_(~fitted, reported)


def _curve_intercept(ik: Any) -> CurveIntercept:
    """The intercept a condition names: the primary ``fitted_value`` (indexed, fast) with
    intercept_values[0]'s flag and qualifier, or the (kind, level) entry of the
    ``intercept_values`` JSONB — secondary intercepts (EC90 on an EC50-primary fit, etc.)
    live only there. The entry is the primary when it is intercept_values[0]."""
    c = DoseResponseCurveModel
    if ik is None:
        return primary_intercept(c)
    kind = ik.get("kind") if isinstance(ik, dict) else None
    level = ik.get("level") if isinstance(ik, dict) else None
    if kind not in ("ic", "ec") or not isinstance(level, (int, float)):
        msg = f"Invalid intercept_key on activity where: {ik!r}"
        raise ValueError(msg)
    first = c.intercept_values[0]["spec"]
    return CurveIntercept(
        value=_jsonb_intercept(kind, float(level), lambda v: sa.cast(v["value"].astext, sa.Float)),
        at_bound=sa.func.coalesce(
            _jsonb_intercept(kind, float(level), lambda v: v["at_bound"] == _JSON_TRUE),
            sa.false(),
        ),
        qualifier=_jsonb_intercept(kind, float(level), lambda v: v["qualifier"].astext),
        primary=sa.func.coalesce(
            sa.and_(
                first["kind"].astext == kind,
                sa.cast(first["level"].astext, sa.Float) == float(level),
            ),
            sa.false(),
        ),
        stored=_jsonb_intercept(kind, float(level), lambda v: sa.true()).is_not(None),
    )


_JSON_TRUE = sa.literal_column("'true'::jsonb")


def _jsonb_intercept(kind: str, level: float, field: Any) -> ColumnElement:
    """``field(element)`` of the curve's ``intercept_values`` JSONB entry identified by
    (kind, level); NULL when the curve has no such intercept, which drops the row
    from an IN-subquery without an explicit IS NOT NULL guard.

    The expression is parameter-safe (kind/level are bind-params, not literals
    spliced into the path) so PostgreSQL plans the array scan against the
    column index.
    """
    # `column("value", JSONB())` types the table-valued result so the `[]`
    # navigator works on the unpacked element. Without an explicit type the
    # ColumnClause is unspec'd and `iv.c.value["spec"]` raises.
    iv_col = column("value", JSONB())
    iv = sa.func.jsonb_array_elements(DoseResponseCurveModel.intercept_values).table_valued(iv_col)
    return (
        sa.select(field(iv.c.value))
        .where(
            iv.c.value["spec"]["kind"].astext == kind,
            sa.cast(iv.c.value["spec"]["level"].astext, sa.Float) == level,
        )
        .limit(1)
        .scalar_subquery()
        .correlate(DoseResponseCurveModel)
    )


def _value_filter(data_col: Any, cond: dict[str, Any]) -> ColumnElement:
    """Apply the where-condition's operator (eq/lt/lte/gt/gte/between) to ``data_col``."""
    operator = cond.get("operator", "lt")
    if operator == "between":
        if "min" not in cond or "max" not in cond:
            msg = "between operator requires both min and max"
            raise ValueError(msg)
        return data_col.between(cond["min"], cond["max"])
    op_name = _ACTIVITY_OP_MAP.get(operator)
    if not op_name:
        msg = f"Unknown activity operator: {operator}"
        raise ValueError(msg)
    if "value" not in cond:
        msg = f"activity operator {operator!r} requires value"
        raise ValueError(msg)
    return getattr(data_col, op_name)(cond["value"])


_LOWER_BOUND = (">", ">=")  # true value lies above the reported number
_UPPER_BOUND = ("<", "<=")  # true value lies below it


def _qualified_value_filter(value_col: Any, qualifier_col: Any, cond: dict[str, Any]) -> Any:
    """``_value_filter`` for reported readouts, which may be censored.

    ">50" means the true value is above 50, so it satisfies a cutoff only
    when that is certain: it matches "> 40" but not "< 60" (a CRO's ">50 µM"
    is no hit for "IC50 < 60"). "<0.1" mirrors it. A bound never equals or
    falls between exact values. Unqualified, "=" and "~" compare as-is.
    """
    plain = _value_filter(value_col, cond)  # also validates operator/value
    op = cond.get("operator", "lt")
    if op in ("gt", "gte"):
        x = cond["value"]
        sure = (
            sa.or_(value_col > x, sa.and_(qualifier_col == ">", value_col == x))
            if op == "gt"
            else value_col >= x
        )
        censored = sa.and_(qualifier_col.in_(_LOWER_BOUND), sure)
    elif op in ("lt", "lte"):
        x = cond["value"]
        sure = (
            sa.or_(value_col < x, sa.and_(qualifier_col == "<", value_col == x))
            if op == "lt"
            else value_col <= x
        )
        censored = sa.and_(qualifier_col.in_(_UPPER_BOUND), sure)
    else:
        censored = sa.false()
    exact = sa.or_(qualifier_col.is_(None), qualifier_col.not_in(_LOWER_BOUND + _UPPER_BOUND))
    return sa.or_(sa.and_(exact, plain), censored)


def exact_curve_potency(curve: Any) -> ColumnElement:
    """The curve's primary potency when the grid reports it exactly (inside the
    tested doses), else NULL: a ratio of bounds is no ratio."""
    value, qualifier = reported_curve_value(curve, primary_intercept(curve))
    return sa.case((qualifier.is_(None), value))


def to_micromolar(
    expr: Any,
    *,
    dose_unit: Any = ProtocolModel.dose_unit,
    molecular_weight: Any = MoleculeModel.molecular_weight,
) -> ColumnElement:
    """Express ``expr`` (a value in the owning protocol's ``dose_unit``) in µM.

    Molar units scale by a constant; mg/mL needs the molecule's molecular
    weight (µM = mg/mL × 1e6 / MW) and yields NULL when MW is unknown, so
    that curve simply cannot match a cutoff. The CASE is generated from
    ``ConcentrationUnit`` so a new unit cannot be silently mis-scaled.
    Callers must join the protocol + molecule the two columns come from
    (defaults: the un-aliased ``ProtocolModel`` / ``MoleculeModel``).
    """
    whens = []
    for unit in ConcentrationUnit:
        factor = unit.micromolar_factor
        f = (
            sa.literal(factor)
            if factor is not None
            else 1_000_000.0 / sa.func.nullif(molecular_weight, 0)
        )
        whens.append((dose_unit == unit.value, f))
    return expr * sa.case(*whens, else_=None)


def _potency_any_protocol_clause(cond: dict[str, Any], workspace_id: uuid.UUID) -> ColumnElement:
    """Molecules with at least one DR curve in ANY protocol whose intercept,
    normalized to µM, satisfies the condition.

    ``intercept_key`` (kind, level) picks the intercept from the curve's
    ``intercept_values`` JSONB (curves store the primary there too, so one
    path serves IC50 and EC90). Without it the primary ``fitted_value`` is
    used — the legacy shape from the first any-protocol release.
    """
    value, qualifier = reported_curve_value(
        DoseResponseCurveModel, _curve_intercept(cond.get("intercept_key"))
    )
    sub = (
        sa.select(DoseResponseCurveModel.molecule_id)
        .join(ProtocolModel, DoseResponseCurveModel.protocol_id == ProtocolModel.id)
        .join(MoleculeModel, DoseResponseCurveModel.molecule_id == MoleculeModel.id)
        .where(
            DoseResponseCurveModel.workspace_id == workspace_id,
            ProtocolModel.workspace_id == workspace_id,
            not_in_rejected_run(DoseResponseCurveModel.run_id, workspace_id),
            _qualified_value_filter(to_micromolar(value), qualifier, cond),
        )
    )
    return MoleculeModel.id.in_(sub)


def _readout_name_any_protocol_clause(
    cond: dict[str, Any], workspace_id: uuid.UUID
) -> ColumnElement:
    """Molecules with a non-outlier readout value, in ANY protocol whose
    readout-def matches by normalized name + unit, satisfying the condition.
    No unit conversion: the unit is part of the group identity, compared by its canonical
    spelling (stored units are canonical; a criterion may still say "uM")."""
    name = cond.get("readout_name")
    if not isinstance(name, str) or not name.strip():
        msg = "any-protocol readout_data where needs a non-empty readout_name"
        raise ValueError(msg)
    unit = canonical_unit(cond.get("unit")) or ""
    sub = (
        sa.select(ReadoutDataModel.molecule_id)
        .join(
            ReadoutDefinitionModel,
            ReadoutDataModel.readout_definition_id == ReadoutDefinitionModel.id,
        )
        .where(
            ReadoutDataModel.workspace_id == workspace_id,
            ReadoutDataModel.molecule_id.is_not(None),  # see the per-protocol path
            COMPOUND_RESULT,
            not_in_rejected_run(ReadoutDataModel.run_id, workspace_id),
            ReadoutDataModel.is_outlier == False,  # noqa: E712
            ReadoutDataModel.normalization_applied.is_(None),
            _sql_normalized_name(ReadoutDefinitionModel.name) == normalize_readout_name(name),
            sa.func.coalesce(ReadoutDefinitionModel.unit, "") == unit,
            _qualified_value_filter(
                ReadoutDataModel.value_numeric, ReadoutDataModel.value_qualifier, cond
            ),
        )
    )
    return MoleculeModel.id.in_(sub)


def _activity_presence_clause(
    workspace_id: uuid.UUID,
    protocol_id: Any,
    run_scope: Any,
) -> ColumnElement:
    """Match molecules with any screening data for this protocol (and scope)."""
    # Use ReadoutData -> Run as the canonical screening-data join: every
    # data point ultimately attaches to a run, and run carries protocol.
    conds: list[ColumnElement] = [
        ReadoutDataModel.workspace_id == workspace_id,
        # A NULL molecule would poison a negated NOT IN.
        ReadoutDataModel.molecule_id.is_not(None),
        COMPOUND_RESULT,  # a compound used only as a control has no results here
        RunModel.workspace_id == workspace_id,
        NOT_REJECTED,
    ]
    if protocol_id is not None:
        conds.append(RunModel.protocol_id == protocol_id)

    if isinstance(run_scope, dict):
        mode = run_scope.get("mode", "any")
        if mode == "specific":
            run_ids = _specific_run_ids(run_scope)
            conds.append(ReadoutDataModel.run_id.in_(run_ids))
        elif mode == "date_range":
            from datetime import date as _date

            df = run_scope.get("date_from")
            dt = run_scope.get("date_to")
            if df:
                conds.append(RunModel.run_date >= _date.fromisoformat(df))
            if dt:
                conds.append(RunModel.run_date <= _date.fromisoformat(dt))
        elif mode == "past_n_days":
            from datetime import date as _date
            from datetime import timedelta

            try:
                days = int(run_scope.get("days", 30))
            except (TypeError, ValueError) as e:
                msg = "run_scope mode='past_n_days' requires integer days"
                raise ValueError(msg) from e
            conds.append(RunModel.run_date >= _date.today() - timedelta(days=max(days, 0)))
        elif mode == "latest":
            conds.append(
                ReadoutDataModel.run_id.in_(
                    sa.select(RunModel.id)
                    .where(
                        RunModel.workspace_id == workspace_id,
                        RunModel.protocol_id == protocol_id,
                        NOT_REJECTED,
                    )
                    .order_by(*_LATEST_RUN_ORDER)
                    .limit(1)
                )
            )
        elif mode in ("any", "all"):
            pass  # presence + "all" both reduce to "any data point"
        else:
            msg = f"Unknown run_scope mode: {mode!r}"
            raise ValueError(msg)

    return MoleculeModel.id.in_(
        sa.select(ReadoutDataModel.molecule_id)
        .join(RunModel, ReadoutDataModel.run_id == RunModel.id)
        .where(*conds)
    )


def _run_scope_filter(
    run_scope: Any,
    workspace_id: uuid.UUID,
    protocol_id: Any,
    run_id_col: Any,
) -> ColumnElement | None:
    """Build a SQL filter constraining the activity subquery's run_id column.

    Returns ``None`` for ``any`` (or absent run_scope) — no constraint.
    Raises ``ValueError`` on unknown modes.
    """
    from datetime import date, timedelta

    if not isinstance(run_scope, dict):
        return None
    mode = run_scope.get("mode", "any")

    if mode == "any":
        return None

    if mode == "specific":
        run_ids = _specific_run_ids(run_scope)
        # Single id stays an `==` for plan stability; multi-id falls back to IN.
        if len(run_ids) == 1:
            return run_id_col == run_ids[0]
        return run_id_col.in_(run_ids)

    if mode == "date_range":
        conds: list[ColumnElement] = [
            RunModel.workspace_id == workspace_id,
            RunModel.protocol_id == protocol_id,
        ]
        df = run_scope.get("date_from")
        dt = run_scope.get("date_to")
        if df:
            conds.append(RunModel.run_date >= date.fromisoformat(df))
        if dt:
            conds.append(RunModel.run_date <= date.fromisoformat(dt))
        return run_id_col.in_(sa.select(RunModel.id).where(*conds))

    if mode == "past_n_days":
        try:
            days = int(run_scope.get("days", 30))
        except (TypeError, ValueError) as e:
            msg = (
                "run_scope mode='past_n_days' requires integer days, "
                f"got {run_scope.get('days')!r}"
            )
            raise ValueError(msg) from e
        cutoff = date.today() - timedelta(days=max(days, 0))
        return run_id_col.in_(
            sa.select(RunModel.id).where(
                RunModel.workspace_id == workspace_id,
                RunModel.protocol_id == protocol_id,
                RunModel.run_date >= cutoff,
            )
        )

    if mode == "latest":
        latest_run_sq = (
            sa.select(RunModel.id)
            .where(
                RunModel.workspace_id == workspace_id,
                RunModel.protocol_id == protocol_id,
                NOT_REJECTED,
            )
            .order_by(*_LATEST_RUN_ORDER)
            .limit(1)
        )
        return run_id_col.in_(latest_run_sq)

    if mode == "all":
        # Caller handles "all" via positive + counterexample subqueries —
        # no per-row run filter applied here.
        return None

    msg = f"Unknown run_scope mode: {mode!r}"
    raise ValueError(msg)


def _specific_run_ids(run_scope: dict[str, Any]) -> list[Any]:
    """Read the ``specific`` run-scope's run id list.

    Accepts both the multi-select wire shape (``run_ids: [..]``) emitted by
    the new search UI and the legacy single-id shape (``run_id: ...``) so
    saved searches and direct API callers keep working without migration.

    Raises ``ValueError`` when neither shape is provided.
    """
    raw = run_scope.get("run_ids")
    if isinstance(raw, list) and raw:
        return list(raw)
    single = run_scope.get("run_id")
    if single:
        return [single]
    msg = "run_scope mode='specific' requires run_id or run_ids"
    raise ValueError(msg)
