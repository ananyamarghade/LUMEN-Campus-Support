import { useState } from "react";
import { Info, Table2 } from "lucide-react";
import type { CourseStandingData } from "../types";

interface CourseStandingBarProps {
  courseName: string;
  standing: CourseStandingData;
}

export function CourseStandingBar({ courseName, standing }: CourseStandingBarProps) {
  const [showTable, setShowTable] = useState(false);
  const [showInfo, setShowInfo] = useState(false);

  return (
    <div className="rounded-lg border border-line bg-paper p-3.5 space-y-2" data-chart-card="true">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-semibold text-deep">
          {courseName}: {standing.weighted_standing_pct}% average across {standing.completed_weight_pct}% graded weight
        </div>
        <div className="flex items-center gap-1.5">
          {standing.info && (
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
            <span>{showTable ? "Show bar" : "Show as table"}</span>
          </button>
        </div>
      </div>

      {showInfo && standing.info && (
        <p className="rounded border border-[#BDD7F0] bg-[#F4F9FD] px-2.5 py-1.5 text-[11px] text-deep">
          {standing.info}
        </p>
      )}

      {showTable ? (
        <table className="w-full text-left border-collapse text-xs tabular-nums">
          <thead>
            <tr className="border-b border-line text-[#4A606D]">
              <th className="py-1 pr-3">Assessment</th>
              <th className="py-1 pr-3">Weight (%)</th>
              <th className="py-1">Mark (%)</th>
            </tr>
          </thead>
          <tbody>
            {standing.items.map((item) => (
              <tr key={item.title} className="border-b border-line/60">
                <td className="py-1 pr-3 text-deep">{item.title}</td>
                <td className="py-1 pr-3">{item.weight_pct}%</td>
                <td className="py-1 font-medium text-deep">
                  {item.score_pct === null ? "Upcoming" : `${item.score_pct}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="space-y-1">
          <div className="w-full h-3 rounded-full bg-surface border border-line overflow-hidden flex">
            <div
              className="h-full bg-lumenGreen"
              style={{ width: `${Math.min(100, standing.completed_weight_pct)}%` }}
              title={`${standing.completed_weight_pct}% graded`}
            />
          </div>
          <div className="flex items-center justify-between text-[11px] text-[#4A606D] tabular-nums">
            <span>{standing.completed_weight_pct}% graded</span>
            <span>{standing.remaining_weight_pct}% remaining weight</span>
          </div>
        </div>
      )}

      {standing.caption && (
        <p className="text-[11px] text-[#4A606D]">
          <span className="font-semibold text-deep">What this shows: </span>
          {standing.caption}
        </p>
      )}
    </div>
  );
}
