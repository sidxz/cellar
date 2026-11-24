"use client";

import { Button } from "@/shared/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/components/ui/card";
import { CheckCircle2, Plus, Send } from "lucide-react";
import { useInstrumentSignals } from "../../hooks/use-instrument-import";
import type { Protocol } from "../../types";

interface ProtocolNextStepsProps {
  protocol: Protocol;
  runCount: number;
  onPublish: () => void;
  publishing?: boolean;
  onNewRun: () => void;
}

/** What a new protocol still needs before it has data: its thermal shift setup when it has a
 *  transition, Publish while a draft, then the first run. Gone once a run exists; the run page
 *  takes over from there. */
export function ProtocolNextSteps({
  protocol,
  runCount,
  onPublish,
  publishing = false,
  onNewRun,
}: ProtocolNextStepsProps) {
  const signals = useInstrumentSignals();
  if (runCount > 0) return null;
  const draft = protocol.status === "draft";
  const transitions = new Map<
    string,
    { channel: string; low: number; high: number; delta: boolean }
  >();
  for (const rd of protocol.readout_definitions) {
    const mc = rd.melt_config;
    if (!mc) continue;
    const t = transitions.get(mc.window) ?? {
      channel: mc.channel_key,
      low: mc.low,
      high: mc.high,
      delta: false,
    };
    // Any measure but Tm is read against the reference.
    transitions.set(mc.window, { ...t, delta: t.delta || mc.measure !== "tm" });
  }
  const signalLabel = (key: string) => signals.find((s) => s.key === key)?.label ?? key;
  let step = 0;

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">Next steps</CardTitle>
      </CardHeader>
      <CardContent>
        <ol className="space-y-3 text-sm">
          {[...transitions].map(([name, t]) => (
            <li key={name} className="flex items-center gap-3">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden />
              <span>
                {t.delta ? "ΔTm" : "Tm"} uses {name} over {t.low}–{t.high} °C on{" "}
                {signalLabel(t.channel)}
              </span>
            </li>
          ))}
          {draft && (
            <li className="flex flex-wrap items-center gap-3">
              <span className="w-4 text-center font-medium text-muted-foreground">{++step}</span>
              <span className="flex-1">Publish the protocol before starting a run.</span>
              <Button size="sm" onClick={onPublish} disabled={publishing || protocol.is_locked}>
                <Send className="mr-2 h-4 w-4" />
                Publish
              </Button>
            </li>
          )}
          <li className="flex flex-wrap items-center gap-3">
            <span className="w-4 text-center font-medium text-muted-foreground">{++step}</span>
            <span className="flex-1">
              {transitions.size > 0
                ? "Start the first run and import your instrument file."
                : "Start the first run and import its data."}
            </span>
            <Button
              size="sm"
              variant={draft ? "outline" : "default"}
              onClick={onNewRun}
              disabled={draft}
              title={draft ? "Publish the protocol first" : undefined}
            >
              <Plus className="mr-2 h-4 w-4" />
              New run
            </Button>
          </li>
        </ol>
      </CardContent>
    </Card>
  );
}
