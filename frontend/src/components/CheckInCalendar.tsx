import { useState } from "react";
import { Table } from "lucide-react";
import type { CheckinCalendarItem } from "../types";

interface CheckInCalendarProps {
  weeks: CheckinCalendarItem[];
}

export function CheckInCalendar({ weeks }: CheckInCalendarProps) {
  const [showTable, setShowTable] = useState(false);

  if (weeks.length === 0) {
    return (
      <p className="text-sm text-[#4A606D]">
        No check-in weeks logged yet. Save your first check-in on Home to see weekly direction.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[#4A606D]">
          Shows answer direction per week without missed-week counts or streaks.
        </p>
        <button
          type="button"
          onClick={() => setShowTable((prev) => !prev)}
          aria-pressed={showTable}
          className="inline-flex items-center gap-1 px-2 py-1 rounded border border-line bg-paper text-[11px] font-medium text-deep hover:bg-white"
        >
          <Table className="w-3 h-3" aria-hidden="true" />
          <span>{showTable ? "Show chart" : "Show as table"}</span>
        </button>
      </div>

      {showTable ? (
        <div className="overflow-x-auto border border-line rounded-lg bg-surface">
          <table className="w-full text-xs text-left">
            <thead className="bg-paper border-b border-line text-deep">
              <tr>
                <th className="py-2 px-3 font-semibold">Week</th>
                <th className="py-2 px-3 font-semibold">Week start</th>
                <th className="py-2 px-3 font-semibold">Direction</th>
              </tr>
            </thead>
            <tbody>
              {weeks.map((wk) => (
                <tr key={wk.week_start} className="border-b border-line last:border-b-0">
                  <td className="py-1.5 px-3 font-medium text-deep">{wk.week_label}</td>
                  <td className="py-1.5 px-3 text-[#4A606D] tabular-nums">{wk.week_start}</td>
                  <td className="py-1.5 px-3 text-deep">{wk.direction}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-5 gap-2.5">
          {weeks.map((wk) => {
            const cls = !wk.submitted
              ? "border-dashed border-line bg-paper text-[#4A606D]"
              : wk.direction === "Shifted"
                ? "border-[#F0D39A] bg-[#FEF6E6] text-deep"
                : "border-[#B7E0B2] bg-[#F2FAF0] text-deep";
            return (
              <div key={wk.week_start} className={`rounded-lg border p-2.5 text-xs ${cls}`}>
                <div className="font-semibold">{wk.week_label}</div>
                <div className="text-[11px] text-[#4A606D] tabular-nums">{wk.week_start}</div>
                <div className="mt-1 font-medium">{wk.direction}</div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
