import { useState } from "react";
import { Info, Table2 } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { DeadlineStripData } from "../types";

interface DeadlineStripChartProps {
  strip: DeadlineStripData;
}

export function DeadlineStripChart({ strip }: DeadlineStripChartProps) {
  const [showTable, setShowTable] = useState(false);
  const [showInfo, setShowInfo] = useState(false);

  if (strip.items.length === 0) {
    return null;
  }

  return (
    <div className="rounded-lg border border-line bg-paper p-3.5 space-y-2" data-chart-card="true">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="text-xs font-semibold text-deep">{strip.title}</div>
          <div className="text-[11px] text-[#4A606D]">Usual weekly load: {strip.median_load_pct}%</div>
        </div>
        <div className="flex items-center gap-1.5">
          {strip.info && (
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

      {showInfo && strip.info && (
        <p className="rounded border border-[#BDD7F0] bg-[#F4F9FD] px-2.5 py-1.5 text-[11px] text-deep">
          {strip.info}
        </p>
      )}

      {showTable ? (
        <table className="w-full text-left border-collapse text-xs tabular-nums">
          <thead>
            <tr className="border-b border-line text-[#4A606D]">
              <th className="py-1 pr-3">Due</th>
              <th className="py-1 pr-3">Course &amp; Task</th>
              <th className="py-1 pr-3">Task weight (%)</th>
              <th className="py-1">Week load (%)</th>
            </tr>
          </thead>
          <tbody>
            {strip.items.map((item) => (
              <tr key={item.assessment_id} className="border-b border-line/60">
                <td className="py-1 pr-3">{item.due_label}</td>
                <td className="py-1 pr-3 text-deep">
                  {item.course_name}: {item.title}
                </td>
                <td className="py-1 pr-3 font-medium text-deep">{item.weight_pct}%</td>
                <td className="py-1 text-[#4A606D]">
                  {item.week_load_pct}% {item.elevated ? "(Heavy)" : "(Normal)"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div style={{ width: "100%", height: 145 }}>
          <ResponsiveContainer>
            <BarChart data={strip.items} margin={{ top: 10, right: 10, left: 2, bottom: 4 }}>
              <CartesianGrid stroke="#DCE4E1" strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="due_label" tick={{ fontSize: 10, fill: "#4A606D" }} tickLine={false} />
              <YAxis
                width={42}
                tick={{ fontSize: 10, fill: "#4A606D" }}
                axisLine={false}
                tickLine={false}
                label={{ value: "% weight", angle: -90, position: "insideLeft", fontSize: 10, fill: "#4A606D" }}
              />
              <Tooltip
                formatter={(value: unknown) => [`${value}%`, "Task weight"]}
              />
              <ReferenceLine
                y={strip.median_load_pct}
                stroke="#2B6CB0"
                strokeDasharray="4 4"
                label={{ value: "Usual week", position: "right", fill: "#2B6CB0", fontSize: 9 }}
              />
              <Bar dataKey="weight_pct" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                {strip.items.map((it) => (
                  <Cell key={it.assessment_id} fill={it.elevated ? "#B7791F" : "#2B6CB0"} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {strip.caption && (
        <p className="text-[11px] text-[#4A606D]">
          <span className="font-semibold text-deep">What this shows: </span>
          {strip.caption}
        </p>
      )}
    </div>
  );
}
