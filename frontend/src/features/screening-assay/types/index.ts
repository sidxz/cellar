import type { OntologyTerm } from "@/shared/components/ontology-search-input";
import type {
  AddConditionDefinitionRequest,
  AddReadoutDefinitionRequest,
  ClassifyDoseResponseCurveRequest,
  CollectionCoverageResponse,
  ConditionDefinitionResponse,
  ConditionGroupReadoutResponse,
  ConditionGroupResponse as ConditionGroupResponseModel,
  ConditionGroupsResponse as ConditionGroupsResponseModel,
  CreateProtocolRequest,
  CreateRunRequest,
  CurvePositionsResponse,
  DoseResponseCurveResponse,
  EffectiveCollectionCoverageResponse,
  HitCriterionDTO,
  InstrumentFileFormatsResponse,
  InstrumentImportResponse,
  InstrumentPreviewResponse,
  InterceptValueResponse,
  LatestRunResponse as LatestRunResponseModel,
  LayoutFileResponse,
  LayoutRowModel,
  MeasuredCurvesBatchResponse,
  MeltConfigModel,
  MeltWindowModel,
  MeltWindowPositionModel,
  MeltingAnalysisResponse,
  MeltingStepChangeResponse,
  MeltingStepModel,
  PlateData as PlateDataModel,
  PlateMapResponse as PlateMapResponseModel,
  PlateMapSummaryModel,
  PlateMapWellModel,
  PositionEditRequest,
  PositionValuesModel,
  ProtocolReferenceResponse,
  ProtocolResponse,
  ProtocolSummaryResponse,
  ProtocolTargetRefResponse,
  ReadoutDataResponse,
  ReadoutDefInfoResponse,
  ReadoutDefinitionResponse,
  ReadoutValueResponse,
  RefitDoseResponseCurveRequest,
  RelabelPositionsResponse,
  RunCountsResponse as RunCountsResponseModel,
  RunCurvesResponse,
  RunResponse,
  StepCheckModel,
  TargetRefResponse,
  TargetResponse,
  TargetSyncReportResponse,
} from "@/shared/lib/api/model";

/** A run's coverage of one attached collection (covered / total + fraction).
 *  Aliases the generated orval type so the shape can't drift from the backend
 *  DTO. `fraction` is `number | null` (null = empty collection). */
export type CollectionCoverage = CollectionCoverageResponse;

/** Protocol rollup of collection coverage — adds `run_count` (how many of the
 *  protocol's runs attach the collection). Aliases the generated type. */
export type EffectiveCollectionCoverage = EffectiveCollectionCoverageResponse;

// ─── Enums ───────────────────────────────────────────────────────────────────

export type ProtocolType =
  | "biochemical"
  | "whole_cell"
  | "cell_based"
  | "admet"
  | "in_vivo"
  | "analytical"
  | "physicochemical"
  | "in_silico";

export const PROTOCOL_TYPE_LABELS: Record<ProtocolType, string> = {
  biochemical: "Biochemical",
  whole_cell: "Whole-cell",
  cell_based: "Cell-Based",
  admet: "ADMET",
  in_vivo: "In Vivo",
  analytical: "Analytical",
  physicochemical: "Physicochemical",
  in_silico: "In silico",
};

export type ProtocolStatus = "draft" | "active" | "retired";

export const PROTOCOL_STATUS_LABELS: Record<ProtocolStatus, string> = {
  draft: "Draft",
  active: "Active",
  retired: "Retired",
};

export type ReadoutDataType =
  | "numeric"
  | "text"
  | "pick_list"
  | "file"
  | "date"
  | "dose_response"
  | "batch_link";

export const READOUT_DATA_TYPE_LABELS: Record<ReadoutDataType, string> = {
  numeric: "Numeric",
  text: "Text",
  pick_list: "Pick List",
  file: "File",
  date: "Date",
  dose_response: "Dose-Response (Plot)",
  batch_link: "Batch Link",
};

export type ReadoutAggregation = "none" | "mean" | "median" | "geometric_mean" | "min" | "max";

export const READOUT_AGGREGATION_LABELS: Record<ReadoutAggregation, string> = {
  none: "None",
  mean: "Mean",
  median: "Median",
  geometric_mean: "Geometric Mean",
  min: "Min",
  max: "Max",
};

export type ReadoutNormalization =
  | "none"
  | "percent_inhibition"
  | "percent_activation"
  | "percent_control"
  | "z_score";

export const READOUT_NORMALIZATION_LABELS: Record<ReadoutNormalization, string> = {
  none: "None",
  percent_inhibition: "% Inhibition",
  percent_activation: "% Activation",
  percent_control: "% Control",
  z_score: "Z-Score",
};

export type TargetType =
  | "single_protein"
  | "protein_complex"
  | "protein_family"
  | "nucleic_acid"
  | "organism"
  | "cell_line"
  | "tissue"
  | "domain"
  | "protein_protein_interaction"
  | "unknown";

export const TARGET_TYPE_LABELS: Record<TargetType, string> = {
  single_protein: "Single Protein",
  protein_complex: "Protein Complex",
  protein_family: "Protein Family",
  nucleic_acid: "Nucleic Acid",
  organism: "Organism",
  cell_line: "Cell Line",
  tissue: "Tissue",
  domain: "Domain",
  protein_protein_interaction: "Protein–Protein Interaction",
  unknown: "Unknown",
};

export type PlateFormat = "6" | "12" | "24" | "48" | "96" | "384" | "1536";

export const PLATE_FORMAT_LABELS: Record<PlateFormat, string> = {
  "6": "6-Well",
  "12": "12-Well",
  "24": "24-Well",
  "48": "48-Well",
  "96": "96-Well",
  "384": "384-Well",
  "1536": "1536-Well",
};

export type WellType = "sample" | "positive_control" | "negative_control" | "blank" | "reference";

export const WELL_TYPE_LABELS: Record<WellType, string> = {
  sample: "Sample",
  positive_control: "Positive Control",
  negative_control: "Negative Control",
  blank: "Blank",
  reference: "Reference",
};

export type RunStatus = "draft" | "in_progress" | "completed" | "approved" | "rejected";

export const RUN_STATUS_LABELS: Record<RunStatus, string> = {
  draft: "Draft",
  in_progress: "In Progress",
  completed: "Completed",
  approved: "Approved",
  rejected: "Rejected",
};

export type RunRelationshipType = "confirmation_of" | "repeat_of" | "follow_up_to";

export const RUN_RELATIONSHIP_TYPE_LABELS: Record<RunRelationshipType, string> = {
  confirmation_of: "Confirmation Of",
  repeat_of: "Repeat Of",
  follow_up_to: "Follow-Up To",
};

export type CurveType = "ic50" | "ec50" | "ki" | "kd" | "ld50" | "td50";

export const CURVE_TYPE_LABELS: Record<CurveType, string> = {
  ic50: "IC50",
  ec50: "EC50",
  ki: "Ki",
  kd: "Kd",
  ld50: "LD50",
  td50: "TD50",
};

export type CurveClass = "full" | "partial" | "bell_shaped" | "inactive" | "active_all_doses";

export const CURVE_CLASS_LABELS: Record<CurveClass, string> = {
  full: "Full",
  partial: "Partial",
  bell_shaped: "Bell-Shaped",
  inactive: "Inactive",
  active_all_doses: "Active at all doses",
};

export type HillSlopeConstraint =
  | "unconstrained"
  | "fixed_at_one"
  | "positive_only"
  | "negative_only";

export const HILL_SLOPE_CONSTRAINT_LABELS: Record<HillSlopeConstraint, string> = {
  unconstrained: "Unconstrained",
  fixed_at_one: "Fixed at 1",
  positive_only: "Positive Only",
  negative_only: "Negative Only",
};

export type NormalizationScope = "per_plate" | "per_run" | "none";

export const NORMALIZATION_SCOPE_LABELS: Record<NormalizationScope, string> = {
  per_plate: "Per Plate",
  per_run: "Per Run",
  none: "None",
};

export type InterceptKind = "ic" | "ec";
export type InterceptBasis = "relative_percent" | "absolute";

export interface InterceptSpec {
  kind: InterceptKind;
  level: number;
  basis: InterceptBasis;
  label?: string | null;
}

export interface InterceptValue {
  spec: InterceptSpec;
  /** Null when the qualifier is "nd" (not determinable). */
  value: number | null;
  confidence_interval_low: number | null;
  confidence_interval_high: number | null;
  at_bound: boolean;
  /** "=" exact, "<" / ">" outside the tested doses, "nd" not determinable; null on
   *  intercepts stored before qualifiers existed. */
  qualifier?: string | null;
}

/**
 * Narrow the generated `InterceptValueResponse[]` wire shape — whose
 * `spec.kind` / `spec.basis` are typed `string` — to the local `InterceptValue`
 * enum types. The backend emits exactly the `InterceptKind` / `InterceptBasis`
 * values, so this asserts that narrowing at the consumption edge (rather than
 * re-typing the generated `DoseResponseCurveResponse.intercept_values`). Used
 * wherever a DR-curve's intercepts feed the local activity-grid helpers.
 */
export function narrowInterceptValues(
  values: InterceptValueResponse[] | null | undefined,
): InterceptValue[] {
  if (!values) return [];
  return values.map((iv) => ({
    spec: {
      kind: iv.spec.kind as InterceptKind,
      level: iv.spec.level,
      basis: iv.spec.basis as InterceptBasis,
      label: iv.spec.label,
    },
    value: iv.value,
    confidence_interval_low: iv.confidence_interval_low ?? null,
    confidence_interval_high: iv.confidence_interval_high ?? null,
    at_bound: iv.at_bound ?? false,
    qualifier: iv.qualifier ?? null,
  }));
}

export interface DoseResponseConfig {
  curve_type: CurveType;
  /** null means "use the well's concentration as the X-axis" (default). */
  x_readout_name: string | null;
  y_readout_name: string;
  /** Picks which formula's output feeds the fit when the Y readout def emits
   *  multiple normalized columns (e.g. raw + %inh + z-score). null selects
   *  the raw layer. Must be in the Y readout's `normalizations` set. */
  y_normalization?: ReadoutNormalization | null;
  /** Per-spec intercepts derived from the same Hill fit. Empty / undefined
   *  defaults server-side to a single 50% intercept based on `curve_type`. */
  intercepts?: InterceptSpec[];
  hill_slope_constraint: HillSlopeConstraint;
  activity_threshold: number | null;
  normalization_scope: NormalizationScope;
  /** Hard lock on the upper plateau (vary=False on top). Mutually exclusive
   *  with `top_constraint_min`/`top_constraint_max`. */
  top_constraint: number | null;
  bottom_constraint: number | null;
  /** Range bounds on the upper plateau — the optimizer picks the best
   *  `top` inside `[top_constraint_min, top_constraint_max]`. Typical
   *  default is [85, 110] for percent-normalized readouts. */
  top_constraint_min: number | null;
  top_constraint_max: number | null;
  bottom_constraint_min: number | null;
  bottom_constraint_max: number | null;
  /** Explicit Hill range; overrides the implicit bounds set by
   *  `hill_slope_constraint`. Typical default is [0.9, 1.1]. */
  hill_slope_min: number | null;
  hill_slope_max: number | null;
  /** Auto-outlier removal threshold (residual > σ × SD). Default 3.0;
   *  null disables. */
  outlier_sigma: number | null;
  /** Curve-classification thresholds. Defaults are calibrated for normalized
   *  (% inhibition / % activation / % control) Y axes; override per-protocol
   *  for raw-signal assays (fluorescence, luminescence, HTRF, etc.). All
   *  optional with `?:` for back-compat with old protocol rows. */
  inactive_threshold?: number;
  full_r2_min?: number;
  full_top_min?: number;
  full_bottom_max?: number;
  partial_r2_min?: number;
}

// ─── Interfaces ───────────────────────────────────────────────────────────────

export interface ReadoutDefinition {
  id: string;
  name: string;
  /** Optional documentation surfaced in the readout-data table header
   *  tooltip, the import wizard column hint, and the viewer dialog.
   *  Pure cosmetic — editable on unlocked ACTIVE. */
  description: string | null;
  data_type: ReadoutDataType;
  unit: string | null;
  aggregation: ReadoutAggregation;
  precision: number | null;
  /** List of formulas this def emits. Empty = raw / no normalization. */
  normalizations: ReadoutNormalization[];
  is_calculated: boolean;
  calculation_formula: string | null;
  /** "well": worked out for each well with its plate's control averages. Optional for
   *  hand-built fixtures (absent reads as "compound"). */
  calculation_scope?: ReadoutDefinitionResponse["calculation_scope"];
  /** "high", "low" or "magnitude"; null or absent reads the readout as its kind implies. */
  best_direction?: "high" | "low" | "magnitude" | null;
  display_order: number;
  /** Pick-list values for PICK_LIST data_type. Each item is
   *  `{label, color?}` where color is a 7-char hex (#rrggbb) or null
   *  for "auto" (FE derives a stable color from the label hash). The
   *  shape diverges from ConditionDefinition (which stays string[]) —
   *  colors are only meaningful for measurement classifications, not
   *  condition variables. */
  pick_list_values: PickListValue[] | null;
  dose_response_config: DoseResponseConfig | null;
  /** Set on a temperature window's Tm / ΔTm readout; `measure === "delta_tm"` marks a ΔTm
   *  readout. Optional for hand-built fixtures. */
  melt_config?: MeltConfig | null;
}

/** A temperature window's Tm or ΔTm readout settings. Aliases the generated type. */
export type MeltConfig = MeltConfigModel;

export interface PickListValue {
  label: string;
  color?: string | null;
}

/** A protocol's condition; `fixed_value` is the value that defines the protocol (Hypoxia: yes,
 *  72 h) and a run without a value for it takes it. Aliases the generated type. */
export type ConditionDefinition = ConditionDefinitionResponse;

/** Where a protocol comes from (ChEMBL assay, PubChem AID, DOI, PMID, URL), as validated by the
 *  backend. Aliases the generated type; links are built in `lib/protocol-references`. */
export type ProtocolReference = ProtocolReferenceResponse;

export interface OntologyAnnotationTerm {
  term_id: string;
  label: string;
  ontology_source: string;
  uri: string | null;
}

export interface OntologyAnnotation {
  slot_name: string;
  terms: OntologyAnnotationTerm[];
}

export type DoseUnit = "uM" | "nM" | "mM" | "mg/mL";

export const DOSE_UNIT_LABELS: Record<DoseUnit, string> = {
  uM: "µM",
  nM: "nM",
  mM: "mM",
  "mg/mL": "mg/mL",
};

/** What raw signal POS control wells produce. Drives % Inhibition,
 *  % Activation, % Control, and Z-score formula dispatch. */
export type PosControlSignal = "high" | "low";

export const POS_CONTROL_SIGNAL_LABELS: Record<PosControlSignal, string> = {
  high: "High (POS = uninhibited / DMSO)",
  low: "Low (POS = known inhibitor / blank)",
};

/** Lightweight target reference — `{ id, name, target_type }`. Aliases the
 *  generated orval type so the shape can't silently drift from the backend. */
export type TargetRef = TargetRefResponse;

/** A protocol's effective target, with provenance for the design tab.
 *  `is_direct` = attached directly (survives auto-prune); `run_count` = how
 *  many of the protocol's runs reference it. Aliases the generated type. */
export type ProtocolTargetRef = ProtocolTargetRefResponse;

/** `has_measured_curves` (whether any run has measured curves) is filled only by
 *  GET /protocols and GET /protocols/{id}; null or absent elsewhere. Typed off the DTO. */
export interface Protocol
  extends Partial<
    Pick<ProtocolResponse, "has_measured_curves" | "created_by_org_id" | "owner_org_id">
  > {
  /** Enriched from the workspace run summary; undefined means not available yet. */
  last_run_date?: ProtocolSummaryResponse["last_run_date"];
  created_at?: ProtocolResponse["created_at"];
  id: string;
  workspace_id: string;
  name: string;
  description: string | null;
  protocol_type: ProtocolType;
  /** Effective targets = direct additions ∪ the union of this protocol's
   *  runs' targets. Computed read-time by the backend. Lightweight refs only —
   *  provenance (`is_direct`/`run_count`) is NOT on this payload; fetch it
   *  via `useProtocolTargets` (GET /protocols/{id}/targets). */
  targets: TargetRef[];
  category: string | null;
  protocol_version: number;
  parent_protocol_id: string | null;
  status: ProtocolStatus;
  created_by: string;
  /** Canonical dose unit for all wells + IC50 fits of this protocol's runs. */
  dose_unit: DoseUnit;
  pos_control_signal: PosControlSignal;
  readout_definitions: ReadoutDefinition[];
  condition_definitions: ConditionDefinition[];
  control_layouts: Record<string, string> | null;
  ontology_annotations: Record<string, OntologyAnnotationTerm[]> | null;
  project_ids: string[];
  recommended_hit_criteria: HitCriterion[] | null;
  /** Workflow-state freeze gate, orthogonal to status. While locked,
   *  every mutation API returns 409 until ``unlock`` is called. */
  is_locked: boolean;
  locked_by: string | null;
  lock_reason: string | null;
  locked_at: string | null;
  /** Whether the caller could delete it right now (a draft they created, or
   *  any draft for an admin, that nothing still uses). Only GET /protocols/{id}
   *  fills it; absent/null elsewhere means "not computed". Typed off the DTO. */
  can_delete?: ProtocolResponse["can_delete"];
  /** Immutable citation handle shared by every version (`PRT-00142`). Typed off the DTO. */
  code: ProtocolResponse["code"];
  /** Former names (recorded on rename) and nicknames. Searchable; never the name. */
  aliases: ProtocolResponse["aliases"];
  /** Where it comes from; searchable in the library. Typed off the DTO. */
  references?: ProtocolResponse["references"];
  /** The free part of the generated name (method or fixed condition), e.g. `FP`. */
  discriminator: ProtocolResponse["discriminator"];
  /** Why the generated name needs attention (`needs_facts` | `needs_discriminator` | `name_conflict`). */
  name_flag: ProtocolResponse["name_flag"];
}

/** Read-only mirror of a prot-cellar target. Aliases the orval DTO — never
 *  redefine its shape. `target_type` is widened by `TargetType` at use sites. */
export type Target = TargetResponse;

/** What a picker finds a target by — never its id. The name comes first: `keywordFilter` ranks by it. */
export const targetKeywords = (t: Target): string[] =>
  [t.name, t.organism, t.gene_name, t.uniprot_id].filter((k): k is string => Boolean(k));

/** Result of `POST /targets/sync` (admin → Targets → Sync from Prot-Cellar). */
export type TargetSyncReport = TargetSyncReportResponse;

/**
 * Aliases the generated `RunResponse` so the shape can't silently drift from
 * the backend DTO (see `ReadoutData` / `LatestRunResponse`). The generated type
 * widens the enum columns to `string` and marks always-present fields optional;
 * we re-narrow the handful that consumers depend on rather than scatter casts:
 *  - `status` / `run_relationship_type` / `plate_format` → local enums.
 *  - `hit_criteria` → local `HitCriterion` (narrowed operator), not the wire
 *    `HitCriterionDTO`. Per-run hit criteria are an attributable analytical
 *    decision, distinct from the protocol's `recommended_hit_criteria` (the SOP
 *    suggestion): `null` = unset (show the recommendation, claim no hit count);
 *    a list (possibly empty `[]` = "show all, recorded") = a recorded decision.
 *    `hit_criteria_set_by` / `hit_criteria_set_at` are non-null iff
 *    `hit_criteria` is non-null.
 *  - `targets` → required (the backend always returns the run's direct targets);
 *    consumers iterate it unconditionally.
 *  - `qc_metrics` / `conditions` → `Record | null` (the wire AnyOf is the same
 *    `{[k]: unknown} | null`; we only drop the spurious `| undefined`), since
 *    edit dialogs and the scope picker pass them as `Record | null`.
 * Other DTO-nullable fields (`locked_by`, `notes`, …) stay loose — narrow at the
 * render edge. `collections` carries per-collection coverage (how many of each
 * attached collection's molecules this run screened), computed read-time.
 */
export type Run = Omit<
  RunResponse,
  | "status"
  | "run_relationship_type"
  | "plate_format"
  | "hit_criteria"
  | "targets"
  | "qc_metrics"
  | "conditions"
> & {
  status: RunStatus;
  run_relationship_type: RunRelationshipType | null;
  plate_format: PlateFormat | null;
  hit_criteria: HitCriterion[] | null;
  targets: TargetRef[];
  qc_metrics: Record<string, unknown> | null;
  conditions: Record<string, unknown> | null;
};

/** A readout-data row for a run. Alias of the generated API type — do not
 * hand-roll the shape (it silently drifts from the backend DTO). Note the
 * generated type marks DTO-defaulted fields optional (`well_id?`, `smiles?`,
 * `is_computed?`, …), so consumers must treat them as `T | null | undefined`. */
export type ReadoutData = ReadoutDataResponse;

/**
 * Backend dose-response curve DTO (`DoseResponseCurveResponse`, the generated
 * orval type) plus two CLIENT-SIDE enrichments the backend does NOT return.
 * The backend payload is defined at
 * `backend/src/cellar/interface/routes/readout_data.py` — it has no
 * `additional_curves` / `aggregate` fields. Those are attached frontend-side
 * by the search compound sheet's `adaptCurve` when the chemist is looking at
 * an aggregate of several runs, so the chart can draw the contributing curves
 * muted underneath the representative one.
 *
 * The backend-owned shape MUST come from the generated type so it can't
 * silently drift; only the two client extensions are hand-written. Note the
 * generated type marks DTO-nullable fields as optional AnyOf wrappers
 * (`registration_number?`, `confidence_interval_low?`, …) and types
 * `curve_type` / `curve_class` as plain `string` — narrow to the local
 * `CurveType` / `CurveClass` enums at the consumption edge, not here.
 */
export type DoseResponseCurve = DoseResponseCurveResponse & {
  /** Non-representative contributing curves on aggregate-mode cells
   *  (MEAN_ACROSS_RUNS / GEOMETRIC_MEAN). The chart overlays them muted
   *  underneath the primary. Absent on LATEST / BEST_R_SQUARED.
   *  Loose record shape because the chart re-types via AdditionalCurve at
   *  the binding edge. Client-side enrichment — not on the backend DTO. */
  additional_curves?: Array<Record<string, unknown>> | null;
  /** Aggregate marker — present only on aggregate-mode cells. Carries
   *  marker_x / marker_label / unit so the chart can draw a single
   *  vertical line at the cell value and suppress the per-curve
   *  intercept dashed lines (rep's intercept ≠ aggregate value).
   *  Client-side enrichment — not on the backend DTO. */
  aggregate?: { marker_x: number; marker_label: string; unit: string } | null;
};

// ─── Plate Template ─────────────────────────────────────────────────────────

export type WellDesignation = "compound" | "positive_control" | "negative_control" | "empty";

export const WELL_DESIGNATION_LABELS: Record<WellDesignation, string> = {
  compound: "Compound",
  positive_control: "Positive Control",
  negative_control: "Negative Control",
  empty: "Empty",
};

export interface PlateTemplate {
  id: string;
  workspace_id: string;
  name: string;
  format: PlateFormat;
  template_map: Record<string, WellDesignation>;
  description: string | null;
  created_by: string;
}

export interface CreatePlateTemplateInput {
  name: string;
  format: PlateFormat;
  template_map: Record<string, WellDesignation>;
  description?: string | null;
}

export interface UpdatePlateTemplateInput {
  name?: string;
  format?: PlateFormat;
  template_map?: Record<string, WellDesignation>;
  description?: string | null;
}

// ─── Create Input Types ───────────────────────────────────────────────────────

export interface CreateReadoutDefinitionInput {
  name: string;
  data_type: ReadoutDataType;
  unit?: string | null;
  aggregation?: ReadoutAggregation;
  precision?: number | null;
  /** Preferred: list of formulas this def emits. Empty = no normalization. */
  normalizations?: ReadoutNormalization[];
  /** Legacy single-value field. Lifted server-side when normalizations is omitted. */
  normalization?: ReadoutNormalization;
  description?: string | null;
  is_calculated?: boolean;
  calculation_formula?: string | null;
  calculation_scope?: AddReadoutDefinitionRequest["calculation_scope"];
  best_direction?: AddReadoutDefinitionRequest["best_direction"];
  display_order?: number;
  /** Pick-list values: each item is `{label, color?}` or a bare string
   *  (legacy). The backend's _normalize_pick_list_values lifts strings
   *  to dicts. Color is optional — null means "auto" (hash-derived). */
  pick_list_values?: Array<PickListValue | string> | null;
  dose_response_config?: DoseResponseConfig | null;
}

export type CreateConditionDefinitionInput = AddConditionDefinitionRequest;

/** The form started from, same-named siblings' discriminators and nicknames: typed off the DTO. */
export interface CreateProtocolInput
  extends Pick<
    CreateProtocolRequest,
    "form_id" | "sibling_discriminators" | "nicknames" | "references" | "transitions"
  > {
  protocol_type: ProtocolType;
  /** The free part of the generated name (method or fixed condition), e.g. `FP`. */
  discriminator?: string | null;
  description?: string | null;
  /** Direct targets to attach on create (each rolled up to the protocol). */
  target_ids?: string[];
  category?: string | null;
  dose_unit?: DoseUnit;
  pos_control_signal?: PosControlSignal;
  readout_definitions?: CreateReadoutDefinitionInput[];
  condition_definitions?: CreateConditionDefinitionInput[];
  /** Facets keyed by slot name. Persisted atomically with the protocol so a
   *  multi-slot set can't race/drop the way separate post-create PUTs did. */
  ontology_annotations?: Record<string, OntologyTerm[]>;
}

export type CreateRunInput = CreateRunRequest;

export interface CreateReadoutDataInput {
  run_id: string;
  molecule_id?: string;
  batch_id?: string;
  readout_definition_id?: string;
  // Human-readable alternatives (resolved server-side)
  registration_number?: string;
  batch_number?: string;
  readout_definition_name?: string;
  well_id?: string | null;
  value_numeric?: number | null;
  value_qualifier?: string | null;
  value_text?: string | null;
  is_outlier?: boolean;
}

// ─── Condition Grouping ──────────────────────────────────────────────────────

/** One aggregated readout within a condition group. Aliases the generated
 *  type — the backend names it `ConditionGroupReadoutResponse`; we keep the
 *  `AggregatedReadoutResponse` local name used by call sites. */
export type AggregatedReadoutResponse = ConditionGroupReadoutResponse;

/** Aliases the generated orval types so these shapes can't silently drift
 *  from the backend DTOs (see `ReadoutData` / `TargetRef` above). */
export type ConditionGroupResponse = ConditionGroupResponseModel;

export type ConditionGroupsResponse = ConditionGroupsResponseModel;

// ─── Refit / Classify Input Types ────────────────────────────────────────────

/** Aliases of the orval-generated refit/classify request DTOs — the previous
 *  hand-written mirror had silently dropped the newer disable_auto_outliers /
 *  exclusions / save_reason / save_note fields. */
export type RefitDoseResponseInput = RefitDoseResponseCurveRequest;
export type ClassifyDoseResponseInput = ClassifyDoseResponseCurveRequest;

// ─── Plate Setup ─────────────────────────────────────────────────────────────

/** Aliases the generated orval types so the plate-map graph can't drift from
 *  the backend DTOs. The generated `PlateMapWellModel` marks DTO-nullable
 *  fields optional (`molecule_id?`, `synonyms?`, `dose?`, …) — narrow at the
 *  consumption edge. `dose` is in the protocol's dose_unit (carried at the
 *  response root as `PlateMapResponse.dose_unit`). */
export type PlateMapWell = PlateMapWellModel;

export type PlateMapSummary = PlateMapSummaryModel;

export type PlateData = PlateDataModel;

export type PlateMapResponse = PlateMapResponseModel;

// ─── Hit Criteria + Protocol Stats + Activity ───────────────────────────────

export interface InterceptKey {
  kind: "ec" | "ic";
  level: number;
}

/**
 * Aliases the generated `HitCriterionDTO` so `readout_name` / `value` track the
 * backend DTO (the wire `value` is `number | number[] | string[]`). We re-narrow
 * the two fields consumers index on rather than accept the loose wire types:
 *  - `operator` → the literal union (`OPERATOR_SYMBOLS[rule.operator]` etc.).
 *  - `intercept_key` → the local `InterceptKey` (`kind: "ec" | "ic"`); the
 *    generated `InterceptKeyDTO` widens `kind` to `string`.
 */
export type HitCriterion = Omit<HitCriterionDTO, "operator" | "intercept_key"> & {
  operator: "gt" | "lt" | "gte" | "lte" | "in" | "not_between";
  intercept_key?: InterceptKey | null;
};

/** Aliases the generated orval types. `ProtocolStats` below is a local
 *  composite (no backend DTO), so it references these aliases directly. */
export type RunCountsResponse = RunCountsResponseModel;

/** Aliases the generated type. Note `status`/`plate_format`/`z_prime` are
 *  typed loosely (`string` / optional AnyOf wrappers) on the wire — narrow to
 *  `RunStatus` / `PlateFormat` at the render edge where actually needed. */
export type LatestRunResponse = LatestRunResponseModel;

export interface ProtocolStats {
  run_counts: RunCountsResponse;
  compound_count: number;
  hit_count: number | null;
  hit_criteria_applied: boolean;
  latest_run: LatestRunResponse | null;
}

export interface CurveParams {
  hill_slope: number;
  top: number;
  bottom: number;
  fitted_value: number;
  r_squared: number;
  /** Per-spec intercepts (EC50, EC90, IC10, ...). Empty list on legacy
   *  curves; the FE activity grid renders one column per intercept and
   *  reads values via `findInterceptValue`. */
  intercept_values?: InterceptValue[];
}

/** ``reported``: a dose-response value read from reported endpoints, no curve behind it. */
export interface ReadoutValue extends Pick<ReadoutValueResponse, "reported"> {
  best: number | null;
  mean: number | null;
  curve_class?: CurveClass | null;
  curve_params?: CurveParams | null;
  data_points?: Array<{ x: number; y: number }> | null;
  n?: number | null;
  sd?: number | null;
}

export interface ReadoutDefInfo extends Pick<ReadoutDefInfoResponse, "fitted_layer"> {
  name: string;
  data_type: string;
  unit: string | null;
  best_direction: "high" | "low" | "magnitude";
  /** A thermal-shift readout's temperature window (generated type); null otherwise. */
  melt_config?: MeltConfig | null;
  /** For ``dose_response`` readouts: the protocol's declared intercept
   *  specs, drives the per-readout dynamic column set on the activity
   *  grid (EC50, EC90, IC10, ...). Empty for numeric readouts. */
  intercepts?: InterceptSpec[];
}

export interface CompoundActivity {
  molecule_id: string;
  molecule_name: string;
  registration_number: string;
  run_count: number;
  last_tested: string | null;
  smiles: string | null;
  batch_number: string | null;
  synonyms: string[];
  readouts: Record<string, ReadoutValue>;
}

export interface ActivitySummaryV2 {
  items: CompoundActivity[];
  readout_definitions: ReadoutDefInfo[];
  total_compounds: number;
}

// ─── Compound Flags ─────────────────────────────────────────────────────────

export type FlagType = "star" | "outlier" | "follow_up";

export const FLAG_TYPE_LABELS: Record<FlagType, string> = {
  star: "Star",
  outlier: "Outlier",
  follow_up: "Follow-Up",
};

export interface CompoundFlag {
  id: string;
  workspace_id: string;
  molecule_id: string;
  protocol_id: string;
  flagged_by: string;
  flag_type: FlagType;
  note: string | null;
  created_at: string;
}

export type InstrumentPreview = InstrumentPreviewResponse;
export type InstrumentImportResult = InstrumentImportResponse;
export type RunCurves = RunCurvesResponse;
export type PositionValues = PositionValuesModel;
export type PositionEdit = PositionEditRequest;
export type RelabelResult = RelabelPositionsResponse;
export type InstrumentFileFormats = InstrumentFileFormatsResponse;
export type CurvePositions = CurvePositionsResponse;
export type MeasuredCurvesBatch = MeasuredCurvesBatchResponse;
export type LayoutFile = LayoutFileResponse;
export type LayoutFileRow = LayoutRowModel;
export type MeltingAnalysis = MeltingAnalysisResponse;
export type MeltingStep = MeltingStepModel;
export type MeltWindow = MeltWindowModel;
export type MeltWindowPosition = MeltWindowPositionModel;
export type StepCheck = StepCheckModel;
export type MeltingStepChange = MeltingStepChangeResponse;
