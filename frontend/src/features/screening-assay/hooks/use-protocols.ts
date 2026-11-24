"use client";

import { createCrudHooks } from "@/shared/hooks/create-crud-hooks";
import { API_V1, customInstance } from "@/shared/lib/api/custom-instance";
import type {
  AddConditionDefinitionRequest,
  AddTemperatureWindowRequest,
  CorrectProtocolRequest,
  ProtocolSummaryResponse,
  ReadoutUsageResponse,
  SetDiscriminatorRequest,
  TransitionRangeChangedResponse,
  TransitionRangePreviewResponse,
  UpdateConditionDefinitionRequest,
} from "@/shared/lib/api/model";
import { showError, showSuccess, showWarning } from "@/shared/lib/toast";
import type { PaginatedResponse } from "@/shared/types/pagination";
import { unwrapList } from "@/shared/types/pagination";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { referenceKey } from "../lib/protocol-references";
import type { CreateProtocolInput, Protocol, ProtocolReference } from "../types";
import {
  MELTING_ANALYSIS_KEY,
  PROTOCOLS_KEY,
  READOUT_DATA_KEY,
  RUNS_KEY,
  RUN_KEY,
} from "./query-keys";

const protocolHooks = createCrudHooks<
  Protocol,
  CreateProtocolInput,
  {
    description?: string | null;
    category?: string | null;
    discriminator?: string | null;
    pos_control_signal?: "high" | "low";
  }
>({
  entityName: "Protocol",
  baseUrl: `${API_V1}/protocols`,
  queryKey: PROTOCOLS_KEY,
});

/** Every protocol matching `params`. The library view filters, groups and counts
 *  its facets in the browser, so it has to hold the whole list: taking the
 *  server's default page silently showed the first 50 and under-counted every
 *  facet. Same shape as `fetchAllTargets`. */
async function fetchAllProtocols(params: Record<string, unknown>): Promise<Protocol[]> {
  const items: Protocol[] = [];
  let cursor: string | null = null;
  for (let page = 0; page < 50; page++) {
    const result: PaginatedResponse<Protocol> = await customInstance({
      url: `${API_V1}/protocols`,
      method: "GET",
      params: { limit: 200, ...params, ...(cursor ? { cursor } : {}) },
    });
    items.push(...unwrapList(result));
    cursor = result.next_cursor;
    if (!cursor) return items;
  }
  throw new Error("protocols: cursor pagination did not terminate after 50 pages");
}

/**
 * Custom list — supports optional projectId filter and tag filtering.
 *
 * - `projectId` scopes results to a single project.
 * - `tags` + `tagLogic` filter protocols by assigned tags (passed to the
 *   backend `tags` / `tag_logic` query params).
 */
export function useProtocols(
  projectId?: string,
  options?: { tags?: string[]; tagLogic?: "any" | "all" },
) {
  const tags = options?.tags?.length ? options.tags : null;
  return useQuery({
    queryKey: [
      ...PROTOCOLS_KEY,
      ...(projectId ? [{ projectId }] : []),
      ...(tags ? [{ tags, tagLogic: options?.tagLogic ?? "any" }] : []),
    ],
    queryFn: async () => {
      const params: Record<string, unknown> = {};
      if (projectId) params.project_id = projectId;
      if (tags) {
        params.tags = tags;
        params.tag_logic = options?.tagLogic ?? "any";
      }
      return fetchAllProtocols(params);
    },
  });
}

/**
 * Lightweight protocol rows for the picker — name + status + run stats
 * (sorted server-side: most-recently-run first; never-run sink to bottom).
 *
 * Aliased from the orval-generated DTO (source of truth). Note the backend
 * Pydantic schema gives `targets` / `run_count` / `last_run_date` / `description`
 * field defaults, so OpenAPI marks them non-required and the generated type
 * makes them optional — consumers must null-handle them even though the route
 * always populates them.
 */
export type ProtocolSummary = ProtocolSummaryResponse;

/**
 * Protocol picker rows (name + status + run stats).
 *
 * - `projectIds` empty / undefined ⇒ workspace-wide picker (every protocol).
 * - `projectIds` non-empty ⇒ scoped to the union of protocols linked to those
 *   projects, so a chemist on "Anti-inflammatory" doesn't have to scroll past
 *   200 unrelated assays in the dropdown.
 * - `includeAll = true` overrides scoping (backs the per-picker "Show all
 *   (across projects)" toggle for cross-program scaffold/selectivity lookups).
 */
export function useProtocolSummaries(projectIds?: string[], options?: { includeAll?: boolean }) {
  const includeAll = options?.includeAll ?? false;
  const scope = !includeAll && projectIds && projectIds.length > 0 ? [...projectIds].sort() : null;
  return useQuery({
    queryKey: scope
      ? [...PROTOCOLS_KEY, "summary", { projectIds: scope }]
      : [...PROTOCOLS_KEY, "summary"],
    queryFn: () =>
      customInstance<ProtocolSummary[]>({
        url: `${API_V1}/protocols/summary`,
        method: "GET",
        ...(scope ? { params: { project_ids: scope } } : {}),
      }),
  });
}

export const useProtocol = protocolHooks.useGet;
export const useProtocolsByIds = protocolHooks.useGetMany;
export const useCreateProtocol = protocolHooks.useCreate;
export const useUpdateProtocol = protocolHooks.useUpdate;
export const useDeleteProtocol = protocolHooks.useDelete;

// --- State transitions ---

export const usePublishProtocol = () => protocolHooks.useAction("publish", "Protocol published");
export const useRetireProtocol = () => protocolHooks.useAction("retire", "Protocol retired");
export const useLockProtocol = () => protocolHooks.useAction("lock", "Protocol locked");
export const useUnlockProtocol = () => protocolHooks.useAction("unlock", "Protocol unlocked");
export const useVersionProtocol = () => protocolHooks.useAction("version", "New version created");

// --- Readout definitions (nested under protocol) ---

/** What uses each readout of a protocol. Keyed under PROTOCOLS_KEY, so every readout
 *  mutation refetches it. The server decides again on save; this only shapes controls. */
export function useReadoutUsage(protocolId: string, enabled: boolean) {
  return useQuery({
    queryKey: [...PROTOCOLS_KEY, protocolId, "readout-usage"],
    queryFn: () =>
      customInstance<ReadoutUsageResponse[]>({
        url: `${API_V1}/protocols/${protocolId}/readout-usage`,
        method: "GET",
      }),
    enabled,
  });
}

export function useAddReadoutDefinition(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: {
      name: string;
      data_type: string;
      unit?: string | null;
      aggregation?: string;
      normalizations?: string[];
      normalization?: string;
      is_calculated?: boolean;
      calculation_formula?: string | null;
      display_order?: number;
      description?: string | null;
      pick_list_values?: Array<{ label: string; color?: string | null } | string> | null;
      dose_response_config?: Record<string, unknown> | null;
    }) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/readout-definitions`,
        method: "POST",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Readout definition added");
    },
  });
}

/** POST /protocols/{id}/temperature-windows: adds Tm and/or ΔTm readouts computed from melting steps. */
export function useAddTemperatureWindow(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: AddTemperatureWindowRequest) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/temperature-windows`,
        method: "POST",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      // Every run of the protocol reads its windows' results from the protocol's windows.
      qc.invalidateQueries({ queryKey: MELTING_ANALYSIS_KEY });
      showSuccess("Transition readouts added");
    },
  });
}

export interface TransitionRange {
  window: string;
  low: number;
  high: number;
}

/** GET …/temperature-windows/{window}/range-change: what moving a transition's range would do
 *  to the protocol's other runs (``runId`` is the run asking, left out). Changes nothing. */
export function fetchTransitionRangePreview(
  protocolId: string,
  { window, low, high }: TransitionRange,
  runId?: string,
) {
  return customInstance<TransitionRangePreviewResponse>({
    url: `${API_V1}/protocols/${protocolId}/temperature-windows/${encodeURIComponent(window)}/range-change`,
    method: "GET",
    params: { low, high, ...(runId ? { run_id: runId } : {}) },
  });
}

/** PATCH …/temperature-windows/{window}: move a transition's range; the protocol's open runs
 *  with traces are recalculated. */
export function useChangeTransitionRange(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ window, low, high }: TransitionRange) =>
      customInstance<TransitionRangeChangedResponse>({
        url: `${API_V1}/protocols/${protocolId}/temperature-windows/${encodeURIComponent(window)}`,
        method: "PATCH",
        data: { low, high },
      }),
    onSuccess: (changed, { window, low, high }) => {
      for (const queryKey of [
        PROTOCOLS_KEY,
        MELTING_ANALYSIS_KEY,
        READOUT_DATA_KEY,
        RUNS_KEY,
        RUN_KEY,
      ]) {
        qc.invalidateQueries({ queryKey });
      }
      const stale = changed.runs_not_recalculated ?? 0;
      if (stale > 0) {
        showWarning(
          `The range for ${window} is now ${low}–${high} °C. ${stale} ${stale === 1 ? "run" : "runs"} kept the old values because recalculation failed. Select Recompute for each affected run.`,
        );
      } else {
        showSuccess(`The range for ${window} is now ${low}–${high} °C.`);
      }
    },
  });
}

export function useUpdateReadoutDefinition(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      definitionId,
      data,
    }: {
      definitionId: string;
      data: {
        name?: string;
        description?: string | null;
        data_type?: string;
        unit?: string | null;
        aggregation?: string;
        precision?: number | null;
        normalizations?: string[];
        normalization?: string;
        is_calculated?: boolean;
        calculation_formula?: string | null;
        display_order?: number;
        pick_list_values?: Array<{ label: string; color?: string | null } | string> | null;
        dose_response_config?: Record<string, unknown> | null;
      };
    }) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/readout-definitions/${definitionId}`,
        method: "PUT",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Readout definition updated");
    },
  });
}

export function useRemoveReadoutDefinition(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (definitionId: string) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/readout-definitions/${definitionId}`,
        method: "DELETE",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Readout definition removed");
    },
  });
}

// --- Condition definitions (nested under protocol) ---

export function useAddConditionDefinition(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: AddConditionDefinitionRequest) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/condition-definitions`,
        method: "POST",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Condition definition added");
    },
  });
}

export function useUpdateConditionDefinition(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      definitionId,
      data,
    }: {
      definitionId: string;
      data: UpdateConditionDefinitionRequest;
    }) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/condition-definitions/${definitionId}`,
        method: "PUT",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Condition definition updated");
    },
  });
}

export function useRemoveConditionDefinition(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (definitionId: string) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/condition-definitions/${definitionId}`,
        method: "DELETE",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Condition definition removed");
    },
  });
}

// --- Control layouts (nested under protocol) ---

export function useSetControlLayout(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { plate_format: string; template_id: string }) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/control-layouts`,
        method: "PUT",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Control layout set");
    },
  });
}

export function useRemoveControlLayout(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (plateFormat: string) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/control-layouts/${plateFormat}`,
        method: "DELETE",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Control layout removed");
    },
  });
}

// --- Ontology annotations (nested under protocol) ---

export interface OntologyAnnotationInput {
  slot: string;
  terms: Array<{
    term_id: string;
    label: string;
    ontology_source: string;
    uri?: string | null;
  }>;
}

export function useSetOntologyAnnotation(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: OntologyAnnotationInput) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/ontology-annotations`,
        method: "PUT",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Annotation updated");
    },
  });
}

/** Only the fields that changed; ontology_annotations: slot -> replacement ([] clears it);
 *  target_ids: the full set of direct targets. Typed off the DTO. */
export type CorrectProtocolInput = CorrectProtocolRequest;

/** Fix a published protocol's recorded facts with a reason (same code). */
export function useCorrectProtocol(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CorrectProtocolInput) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/correct`,
        method: "POST",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Protocol corrected");
    },
    onError: (err: Error) => showError(err.message),
  });
}

/** The free part of the generated name; the server re-derives the name. */
export function useSetProtocolDiscriminator(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: SetDiscriminatorRequest) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/discriminator`,
        method: "PUT",
        data,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Discriminator saved");
    },
    onError: (err: Error) => showError(err.message),
  });
}

export function useAddProtocolNickname(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (label: string) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/nicknames`,
        method: "POST",
        data: { label },
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Nickname added");
    },
    onError: (err: Error) => showError(err.message),
  });
}

export function useRemoveProtocolNickname(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (label: string) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/nicknames`,
        method: "DELETE",
        params: { label },
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Nickname removed");
    },
    onError: (err: Error) => showError(err.message),
  });
}

export function useAddProtocolReference(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (reference: ProtocolReference) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/references`,
        method: "POST",
        data: reference,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Reference added");
    },
    onError: (err: Error) => showError(err.message),
  });
}

export function useRemoveProtocolReference(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (reference: ProtocolReference) =>
      customInstance<Protocol>({
        // The stable key, encoded whole: a DOI's slash travels as %2F.
        url: `${API_V1}/protocols/${protocolId}/references/${encodeURIComponent(referenceKey(reference))}`,
        method: "DELETE",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Reference removed");
    },
    onError: (err: Error) => showError(err.message),
  });
}

export function useRemoveOntologyAnnotation(protocolId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (slotName: string) =>
      customInstance<Protocol>({
        url: `${API_V1}/protocols/${protocolId}/ontology-annotations`,
        method: "DELETE",
        params: { slot_name: slotName },
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: PROTOCOLS_KEY });
      showSuccess("Annotation removed");
    },
  });
}
