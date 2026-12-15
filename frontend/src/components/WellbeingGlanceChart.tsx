import { useState } from "react";
import { Info, Table2 } from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { GlanceChartData } from "../types";
import { StatusBadge } from "./StatusBadge";

interface WellbeingGlanceChartProps {
  chart: GlanceChartData;
}

export function WellbeingGlanceChart({ chart }: WellbeingGlanceChartProps) {
  const [showTable, setShowTable] = useState(false);
  const [showInfo, setShowInfo] = useState(false);

  const data = chart.points.map((p) => ({
    week_label: p.week_label,
    week_start: p.week_start,
    value: p.value,
    bandRange: [p.band_low, p.band_high],
    isOnset: p.is_onset,
  }));
  const onsetPt = data.find((d) => d.isOnset);

  return (
    <div className="rounded-lg border border-line bg-paper p-3.5 space-y-2" data-chart-card="true">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold text-deep">{chart.label}</span>
            <StatusBadge
              tone={chart.direction === "up" && chart.metric === "stress" ? "amber" : "blue"}
              label={chart.direction}
              iconKind="info"
            />
          </div>
          <p className="text-xs font-medium text-deep">{chart.title}</p>
        </div>
        <div className="flex items-center gap-1.5">
          {chart.info && (
            <button
              type="button"
              aria-expanded={showInfo}
              onClick={() => setShowInfo((prev) => !prev)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded border border-line bg-surface text-[11px] font-medium text-deep"
            >
              <Info className="w-3 h-3" aria-hidden="true" />
              <span>Info</span>
            </button>
          )}
          <button
            type="button"
            aria-pressed={showTable}
            onClick={() => setShowTable((prev) => !prev)}
            className="inline-flex items-center gap-1 px-2 py-1 rounded border border-line bg-surface text-[11px] font-medium text-deep"
          >
            <Table2 className="w-3 h-3" aria-hidden="true" />
            <span>{showTable ? "Show chart" : "Show as table"}</span>
          </button>
        </div>
      </div>

      {showInfo && chart.info && (
        <p className="rounded border border-[#BDD7F0] bg-[#F4F9FD] px-2.5 py-1.5 text-[11px] text-deep">
          {chart.info}
        </p>
      )}

      {showTable ? (
        <table className="w-full text-left border-collapse text-xs tabular-nums">
          <thead>
            <tr className="border-b border-line text-[#4A606D]">
              <th className="py-1 pr-3">Week</th>
              <th className="py-1 pr-3">Rating ({chart.unit_label})</th>
              <th className="py-1">Usual range</th>
            </tr>
          </thead>
          <tbody>
            {data.map((row) => (
              <tr key={row.week_start} className="border-b border-line/60">
                <td className="py-1 pr-3">{row.week_label}</td>
                <td className="py-1 pr-3 font-medium text-deep">
                  {row.value === null ? "Gap (not submitted)" : row.value}
                </td>
                <td className="py-1 text-[#4A606D]">
                  {chart.band_low} – {chart.band_high}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div style={{ width: "100%", height: 140 }}>
          <ResponsiveContainer>
            <ComposedChart data={data} margin={{ top: 10, right: 10, left: 0, bottom: 4 }}>
              <CartesianGrid stroke="#DCE4E1" strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="week_label" tick={{ fontSize: 10, fill: "#4A606D" }} tickLine={false} />
              <YAxis
                domain={[1, 5]}
                ticks={[1, 2, 3, 4, 5]}
                width={38}
                tick={{ fontSize: 10, fill: "#4A606D" }}
                axisLine={false}
                tickLine={false}
                label={{ value: "1-5", angle: -90, position: "insideLeft", fontSize: 10, fill: "#4A606D" }}
              />
              <Tooltip
                formatter={(value: unknown, name: string) => {
                  if (name === "bandRange" && Array.isArray(value)) {
                    return [`${value[0]} to ${value[1]}`, "Your usual range"];
                  }
                  return [value === null ? "Gap" : String(value), chart.label];
                }}
              />
              <Area
                type="monotone"
                dataKey="bandRange"
                stroke="none"
                fill="#5ED34A"
                fillOpacity={0.2}
                isAnimationActive={false}
              />
              {onsetPt && (
                <ReferenceLine
                  x={onsetPt.week_label}
                  stroke="#B7791F"
                  strokeDasharray="4 4"
                  label={{ value: "Start of change", position: "top", fill: "#B7791F", fontSize: 9 }}
                />
              )}
              <Line
                type="monotone"
                dataKey="value"
                stroke="#0B2A3A"
                strokeWidth={2}
                connectNulls={false}
                dot={{ r: 3, fill: "#0B2A3A", strokeWidth: 0 }}
                isAnimationActive={false}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}

      {chart.caption && (
        <p className="text-[11px] text-[#4A606D]">
          <span className="font-semibold text-deep">What this shows: </span>
          {chart.caption}
        </p>
      )}
    </div>
  );
}
