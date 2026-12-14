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
import type { SignalPoint } from "../types";

interface SignalBandChartProps {
  title: string;
  signalName: "score_ratio" | "lateness_h" | "activity_log" | "attendance_rate" | "load_index";
  points: SignalPoint[];
  onsetAt: string | null;
  height?: number;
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
  height = 170,
}: SignalBandChartProps) {
  if (points.length === 0) {
    return (
      <div className="rounded-lg border border-line bg-paper p-4 text-xs text-[#4A606D]">
        No {title.toLowerCase()} observations synced yet.
      </div>
    );
  }

  const suffix = unitSuffix(signalName);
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

  return (
    <div className="rounded-lg border border-line bg-surface p-3">
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs font-semibold text-deep">{title}</span>
        <span className="text-[11px] text-[#4A606D] tabular-nums">
          Band {chartData[chartData.length - 1].bandLow}
          {suffix} to {chartData[chartData.length - 1].bandHigh}
          {suffix}
        </span>
      </div>
      <div style={{ width: "100%", height }}>
        <ResponsiveContainer>
          <ComposedChart data={chartData} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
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
              width={42}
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
                  return [`${value[0]}${suffix} to ${value[1]}${suffix}`, "Personal band"];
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
                  value: `Onset ${onsetLabel}`,
                  position: "top",
                  fill: "#B7791F",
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
              dot={{ r: 3, fill: "#0B2A3A", strokeWidth: 0 }}
              activeDot={{ r: 5, fill: "#032D42" }}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
