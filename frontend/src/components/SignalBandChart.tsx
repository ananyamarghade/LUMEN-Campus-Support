import { useState } from "react";
import { Info, Table2 } from "lucide-react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SignalPoint } from "../types";

interface SignalBandChartProps {
  title: string;
  signalName: "score_ratio" | "lateness_h" | "activity_log" | "attendance_rate" | "load_index";
  points: SignalPoint[];
  onsetAt: string | null;
  height?: number;
  chartKind?: "line" | "bar";
  caption?: string;
  infoText?: string;
  unitLabel?: string;
  actionMarkerLabel?: string | null;
}

function formatDisplayValue(signalName: SignalBandChartProps["signalName"], val: number): number {
  if (signalName === "score_ratio" || signalName === "attendance_rate") {
    return Math.round(val * 100);
  }
  return Math.round(val * 10) / 10;
}

function unitSuffix(signalName: SignalBandChartProps["signalName"]): string {
  if (signalName === "score_ratio" || signalName === "attendance_rate" || signalName === "load_index") {
    return "%";
  }
  if (signalName === "lateness_h") {
    return "h";
  }
  return "";
}

export function SignalBandChart({
  title,
  signalName,
  points,
  onsetAt,
  height = 180,
  chartKind = "line",
  caption,
  infoText,
  unitLabel,
  actionMarkerLabel,
}: SignalBandChartProps) {
  const [showTable, setShowTable] = useState(false);
  const [showInfo, setShowInfo] = useState(false);

  if (points.length === 0) {
    return (
      <div className="rounded-lg border border-line bg-paper p-4 text-xs text-[#4A606D]">
        No records synced yet for {title.toLowerCase()}.
      </div>
    );
  }

  const suffix = unitSuffix(signalName);
  const effectiveUnit = unitLabel || suffix || "value";
  const chartData = points.map((pt, idx) => {
    const low =
      signalName === "score_ratio" || signalName === "attendance_rate"
        ? Math.max(0, formatDisplayValue(signalName, pt.band_low))
        : formatDisplayValue(signalName, pt.band_low);
    const high =
      signalName === "score_ratio" || signalName === "attendance_rate"
        ? Math.min(100, formatDisplayValue(signalName, pt.band_high))
        : formatDisplayValue(signalName, pt.band_high);
    const val = formatDisplayValue(signalName, pt.value);
    const label = `W${pt.week_index}.${idx + 1}`;
    return {
      label,
      observed_at: pt.observed_at,
      value: val,
      bandRange: [low, high],
      bandLow: low,
      bandHigh: high,
      inAlarm: pt.in_alarm,
    };
  });

  const onsetPoint = onsetAt ? chartData.find((d) => d.observed_at === onsetAt) : undefined;
  const onsetLabel = onsetPoint ? onsetPoint.label : undefined;
  const latestBand = chartData[chartData.length - 1];

  return (
    <div className="rounded-lg border border-line bg-surface p-3.5 space-y-2" data-chart-card="true">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-0.5">
          <div className="text-xs font-semibold text-deep">{title}</div>
          <div className="text-[11px] text-[#4A606D] tabular-nums">
            Your usual range: {latestBand.bandLow}
            {suffix} to {latestBand.bandHigh}
            {suffix}
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {infoText && (
            <button
              type="button"
              aria-expanded={showInfo}
              aria-label={`Explain chart: ${title}`}
              onClick={() => setShowInfo((prev) => !prev)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded border border-line bg-paper text-[11px] font-medium text-deep hover:bg-white"
            >
              <Info className="w-3 h-3" aria-hidden="true" />
              <span>Info</span>
            </button>
          )}
          <button
            type="button"
            aria-pressed={showTable}
            onClick={() => setShowTable((prev) => !prev)}
            className="inline-flex items-center gap-1 px-2 py-1 rounded border border-line bg-paper text-[11px] font-medium text-deep hover:bg-white"
          >
            <Table2 className="w-3 h-3" aria-hidden="true" />
            <span>{showTable ? "Show chart" : "Show as table"}</span>
          </button>
        </div>
      </div>

      {showInfo && infoText && (
        <p className="rounded-md border border-[#BDD7F0] bg-[#F4F9FD] px-2.5 py-2 text-[11px] text-deep">
          {infoText}
        </p>
      )}

      {showTable ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs tabular-nums">
            <thead>
              <tr className="border-b border-line text-[#4A606D]">
                <th className="py-1 pr-3">Week</th>
                <th className="py-1 pr-3">Observed ({effectiveUnit})</th>
                <th className="py-1">Usual range</th>
              </tr>
            </thead>
            <tbody>
              {chartData.map((row) => (
                <tr key={row.label} className="border-b border-line/60">
                  <td className="py-1 pr-3">{row.label}</td>
                  <td className="py-1 pr-3 font-medium text-deep">
                    {row.value}
                    {suffix}
                  </td>
                  <td className="py-1 text-[#4A606D]">
                    {row.bandLow}
                    {suffix} – {row.bandHigh}
                    {suffix}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ width: "100%", height }}>
          <ResponsiveContainer>
            {chartKind === "bar" ? (
              <BarChart data={chartData} margin={{ top: 12, right: 12, left: 4, bottom: 12 }}>
                <CartesianGrid stroke="#DCE4E1" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fontSize: 10, fill: "#4A606D" }}
                  axisLine={{ stroke: "#DCE4E1" }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fontSize: 10, fill: "#4A606D" }}
                  axisLine={false}
                  tickLine={false}
                  width={46}
                  label={{ value: effectiveUnit, angle: -90, position: "insideLeft", fontSize: 10, fill: "#4A606D" }}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#FFFFFF",
                    border: "1px solid #DCE4E1",
                    borderRadius: "8px",
                    fontSize: "12px",
                    color: "#0B2A3A",
                  }}
                  formatter={(value: unknown) => [`${value}${suffix}`, "Timing"]}
                />
                <ReferenceLine y={0} stroke="#0B2A3A" strokeWidth={1.5} />
                {onsetLabel && (
                  <ReferenceLine
                    x={onsetLabel}
                    stroke="#B7791F"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                    label={{ value: "Start of change", position: "top", fill: "#B7791F", fontSize: 10, fontWeight: 600 }}
                  />
                )}
                <Bar dataKey="value" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                  {chartData.map((entry) => (
                    <Cell key={entry.label} fill={entry.value > 0 ? "#B7791F" : "#2B6CB0"} />
                  ))}
                </Bar>
              </BarChart>
            ) : (
              <ComposedChart data={chartData} margin={{ top: 14, right: 12, left: 4, bottom: 12 }}>
                <CartesianGrid stroke="#DCE4E1" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fontSize: 10, fill: "#4A606D" }}
                  axisLine={{ stroke: "#DCE4E1" }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fontSize: 10, fill: "#4A606D" }}
                  axisLine={false}
                  tickLine={false}
                  width={46}
                  label={{ value: effectiveUnit, angle: -90, position: "insideLeft", fontSize: 10, fill: "#4A606D" }}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#FFFFFF",
                    border: "1px solid #DCE4E1",
                    borderRadius: "8px",
                    fontSize: "12px",
                    color: "#0B2A3A",
                  }}
                  formatter={(value: unknown, name: string) => {
                    if (name === "bandRange" && Array.isArray(value)) {
                      return [`${value[0]}${suffix} to ${value[1]}${suffix}`, "Your usual range"];
                    }
                    return [`${value}${suffix}`, "Observed"];
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="bandRange"
                  stroke="none"
                  fill="#5ED34A"
                  fillOpacity={0.18}
                  isAnimationActive={false}
                />
                {onsetLabel && (
                  <ReferenceLine
                    x={onsetLabel}
                    stroke="#B7791F"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                    label={{
                      value: "Start of change",
                      position: "top",
                      fill: "#B7791F",
                      fontSize: 10,
                      fontWeight: 600,
                    }}
                  />
                )}
                {actionMarkerLabel && (
                  <ReferenceLine
                    x={actionMarkerLabel}
                    stroke="#2B6CB0"
                    strokeWidth={2}
                    strokeDasharray="3 3"
                    label={{
                      value: "Action done",
                      position: "top",
                      fill: "#2B6CB0",
                      fontSize: 10,
                      fontWeight: 600,
                    }}
                  />
                )}
                <Line
                  type="monotone"
                  dataKey="value"
                  stroke="#0B2A3A"
                  strokeWidth={2}
                  connectNulls={false}
                  dot={{ r: 3, fill: "#0B2A3A", strokeWidth: 0 }}
                  activeDot={{ r: 5, fill: "#032D42" }}
                  isAnimationActive={false}
                />
              </ComposedChart>
            )}
          </ResponsiveContainer>
        </div>
      )}

      {caption && (
        <p className="text-[11px] text-[#4A606D]">
          <span className="font-semibold text-deep">What this shows: </span>
          {caption}
        </p>
      )}
    </div>
  );
}
