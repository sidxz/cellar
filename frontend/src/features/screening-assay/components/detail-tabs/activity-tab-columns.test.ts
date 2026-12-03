import { cleanup, render, screen } from "@testing-library/react";
import type { ColDef, ValueGetterParams } from "ag-grid-community";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it } from "vitest";

import type { CatalogColumn } from "../../lib/activity-columns";
import type { CompoundActivity } from "../../types";
import { type Statistic, buildColumnDefs } from "./activity-tab-columns";

const value = (
  statistic: Statistic,
  row: CompoundActivity,
  column: Partial<CatalogColumn> = {},
) => {
  const cols = buildColumnDefs({
    catalog: [
      {
        colId: "ic50",
        readout: "IC50",
        kind: "intercept",
        label: "IC50",
        group: null,
        defaultVisible: true,
        empty: false,
        primary: true,
        ...column,
      },
    ],
    visible: new Set(["ic50"]),
    readoutDefs: [],
    statistic,
    showStructures: false,
    hits: null,
    sort: null,
    flagsByMolecule: new Map(),
    onToggleFlag: () => {},
  });
  const col = cols.find((c) => "colId" in c && c.colId === "ic50") as ColDef<CompoundActivity>;
  const getter = col.valueGetter as (p: Partial<ValueGetterParams<CompoundActivity>>) => unknown;
  return getter({ data: row });
};

describe("activity intercept column", () => {
  // The best curve tested up to 10; the mean of the compound's curves is 50.
  const row = {
    molecule_id: "m1",
    readouts: {
      IC50: {
        best: 50,
        mean: 50,
        curve_class: "full",
        data_points: [
          { x: 0.1, y: 5 },
          { x: 10, y: 40 },
        ],
      },
    },
  } as unknown as CompoundActivity;

  it("censors the best curve's value at its top dose, not a mean over several curves", () => {
    expect(value("best", row)).toBe(Number.POSITIVE_INFINITY);
    expect(value("mean", row)).toBe(50);
  });
});

describe("activity intercept column on an Active-at-all-doses curve", () => {
  const doses = [
    { x: 0.1, y: 80 },
    { x: 10, y: 95 },
  ];
  const row = {
    molecule_id: "m1",
    readouts: {
      IC50: {
        best: null,
        mean: 3,
        curve_class: "active_all_doses",
        data_points: doses,
        curve_params: {
          fitted_value: 0.01,
          intercept_values: [
            { spec: { kind: "ic", level: 50 }, value: 0.1, at_bound: false, qualifier: "<" },
            { spec: { kind: "ic", level: 90 }, value: 10, at_bound: true, qualifier: ">" },
          ],
        },
      },
    },
  } as unknown as CompoundActivity;

  it("shows a valid geometric mean beside an Active-at-all-doses best curve", () => {
    // One AAD curve and one exact curve at 3: the mean is 3; the best curve is the AAD one.
    expect(value("mean", row)).toBe(3);
  });

  it("reads a secondary intercept by its own qualifier, not the class", () => {
    const ic90 = { primary: false, intercept: { kind: "ic", level: 90 } } as Partial<CatalogColumn>;
    expect(value("best", row, ic90)).toBe(Number.POSITIVE_INFINITY);
    expect(value("best", row)).toBe(Number.NEGATIVE_INFINITY);
  });
});

describe("activity curve column", () => {
  it("hands every row's thumbnail its readout's one frame", () => {
    const cols = buildColumnDefs({
      catalog: [
        {
          colId: "ic50_curve",
          readout: "IC50",
          kind: "curve",
          label: "Curve",
          group: null,
          defaultVisible: true,
          empty: false,
          primary: false,
        },
      ],
      visible: new Set(["ic50_curve"]),
      readoutDefs: [],
      statistic: "best",
      showStructures: false,
      hits: null,
      sort: null,
      flagsByMolecule: new Map(),
      onToggleFlag: () => {},
      frames: new Map([["IC50", { xRange: [0.1, 1000], yRange: [-10, 110] }]]),
    });
    const col = cols.find(
      (c) => "colId" in c && c.colId === "ic50_curve",
    ) as ColDef<CompoundActivity>;
    const render = col.cellRenderer as (p: { data: CompoundActivity }) => ReactElement;
    const rowWith = (y: number) =>
      ({
        molecule_id: `m${y}`,
        readouts: {
          IC50: {
            curve_params: { fitted_value: 1, intercept_values: [{ value: null, qualifier: "nd" }] },
            data_points: [{ x: 1, y }],
          },
        },
      }) as unknown as CompoundActivity;

    for (const data of [rowWith(10), rowWith(95)]) {
      const props = render({ data }).props as Record<string, unknown>;
      expect(props).toMatchObject({ xRange: [0.1, 1000], yRange: [-10, 110] });
      expect(props.interceptValues).toBe(data.readouts.IC50.curve_params?.intercept_values);
    }
  });
});

describe("activity intercept column on a reported endpoint", () => {
  afterEach(cleanup);
  const row = {
    molecule_id: "m1",
    readouts: { CC50: { best: 9, mean: 13.7477, reported: true } },
  } as unknown as CompoundActivity;
  const cell = (column: Partial<CatalogColumn>) => {
    const cols = buildColumnDefs({
      catalog: [
        {
          colId: "cc50",
          readout: "CC50",
          kind: "intercept",
          label: "IC50",
          group: null,
          defaultVisible: true,
          empty: false,
          primary: true,
          ...column,
        },
      ],
      visible: new Set(["cc50"]),
      readoutDefs: [],
      statistic: "best",
      showStructures: false,
      hits: null,
      sort: null,
      flagsByMolecule: new Map(),
      onToggleFlag: () => {},
    });
    const col = cols.find((c) => "colId" in c && c.colId === "cc50") as ColDef<CompoundActivity>;
    const renderer = col.cellRenderer as (p: { data: CompoundActivity }) => ReactElement;
    render(renderer({ data: row }));
  };

  it("shows the value with the reported badge in the primary column", () => {
    cell({});
    expect(screen.getByText("reported")).toBeInTheDocument();
    expect(screen.getByText(/^9/)).toBeInTheDocument();
  });

  it("leaves a secondary intercept empty instead of asking for a recompute", () => {
    cell({ primary: false, intercept: { kind: "ic", level: 90 } } as Partial<CatalogColumn>);
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.queryByText("reported")).not.toBeInTheDocument();
  });
});
