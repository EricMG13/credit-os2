// The frozen contracts that later slices build on. The assertions are checked by the typecheck.
import { describe, expectTypeOf, it } from "vitest";
import type {
  AnalystState,
  CaseAssumptions,
  D666Review,
  DriverId,
  ForecastEngineSpec,
  ForecastYearBaseline,
  KpiModelRef,
  ModelAssumptionsState,
  ModelCell,
  ModelCheckpoint,
  ModelPeriod,
  ModelRow,
  ModelSection,
  PortfolioOverride,
  RecommendationPortfolio,
  SnapshotPayload,
  TraceEntry,
  ViewMode,
} from "./types";

describe("snapshot contracts", () => {
  it("keeps the payload's frozen shapes", () => {
    expectTypeOf<SnapshotPayload["schema"]>().toEqualTypeOf<"credit-snapshot-html/1">();
    expectTypeOf<SnapshotPayload["model"]["forecastEngine"]>().toEqualTypeOf<ForecastEngineSpec>();
    expectTypeOf<SnapshotPayload["model"]["periods"][number]>().toEqualTypeOf<ModelPeriod>();
    expectTypeOf<SnapshotPayload["model"]["sections"][number]>().toEqualTypeOf<ModelSection>();
    expectTypeOf<ModelSection["rows"][number]>().toEqualTypeOf<ModelRow>();
    expectTypeOf<ModelRow["cells"][string]>().toExtend<ModelCell | undefined>();
    expectTypeOf<ForecastEngineSpec["base_years"][number]>().toEqualTypeOf<ForecastYearBaseline>();
    expectTypeOf<SnapshotPayload["recommendations"]["d666Review"]>().toEqualTypeOf<D666Review>();
    expectTypeOf<
      SnapshotPayload["recommendations"]["portfolios"][number]
    >().toEqualTypeOf<RecommendationPortfolio>();
    expectTypeOf<SnapshotPayload["sources"]["traceById"][string]>().toExtend<
      TraceEntry | undefined
    >();
    expectTypeOf<
      NonNullable<SnapshotPayload["kpis"]["liquidity"]["modelRef"]>
    >().toEqualTypeOf<KpiModelRef>();
    expectTypeOf<SnapshotPayload["capitalStructure"]["maturityWallMixed"]>().toEqualTypeOf<
      boolean | undefined
    >();
    expectTypeOf<
      SnapshotPayload["capitalStructure"]["maturityWall"][number]["currency"]
    >().toEqualTypeOf<string | undefined>();
  });

  it("keeps the analyst state's frozen shapes", () => {
    expectTypeOf<AnalystState["initialMode"]>().toEqualTypeOf<ViewMode>();
    expectTypeOf<AnalystState["portfolios"][string]>().toExtend<PortfolioOverride | undefined>();
    expectTypeOf<AnalystState["assumptions"]>().toEqualTypeOf<ModelAssumptionsState>();
    expectTypeOf<ModelAssumptionsState["base"]>().toEqualTypeOf<CaseAssumptions>();
    expectTypeOf<CaseAssumptions["allDeltas"]>().toEqualTypeOf<
      Readonly<Partial<Record<DriverId, number>>> | undefined
    >();
    expectTypeOf<CaseAssumptions["yearOverrides"]>().toEqualTypeOf<
      Readonly<Partial<Record<DriverId, Readonly<Record<number, number>>>>> | undefined
    >();
    expectTypeOf<AnalystState["checkpoints"]>().toEqualTypeOf<
      readonly ModelCheckpoint[] | undefined
    >();
    expectTypeOf<ModelCheckpoint["assumptions"]>().toEqualTypeOf<ModelAssumptionsState>();
    expectTypeOf<ModelCheckpoint["manualOverrides"]>().toEqualTypeOf<
      Readonly<Record<string, number>>
    >();
  });
});
