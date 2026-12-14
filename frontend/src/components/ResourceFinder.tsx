import { Building2 } from "lucide-react";
import type { CampusDeskData } from "../types";
import { StatusBadge } from "./StatusBadge";

interface ResourceFinderProps {
  desks: CampusDeskData[];
}

export function ResourceFinder({ desks }: ResourceFinderProps) {
  if (desks.length === 0) return null;

  return (
    <section aria-labelledby="directory-heading" className="rounded-xl bg-surface border border-line p-6 space-y-4">
      <div className="flex items-center gap-2">
        <Building2 className="w-4 h-4 text-infoTone" aria-hidden="true" />
        <h2 id="directory-heading" className="text-base font-semibold text-deep">
          Campus Resource Finder
        </h2>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {desks.map((d) => (
          <div
            key={d.id}
            className={`rounded-lg border p-4 text-xs space-y-1.5 ${
              d.recommended ? "border-deep bg-[#F4F9FD]" : "border-line bg-paper"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-sm text-deep">{d.name}</span>
              <div className="flex items-center gap-1.5">
                {d.recommended && <StatusBadge tone="blue" label="Matches your answer" iconKind="info" />}
                <StatusBadge
                  tone={d.open_now ? "green" : "neutral"}
                  label={d.open_now ? "Open now" : "Outside hours"}
                  iconKind={d.open_now ? "check" : "info"}
                />
              </div>
            </div>
            <p className="text-[#4A606D]">{d.description}</p>
            <div className="text-ink">
              {d.location} · {d.hours}
              {d.typical_first_response_days !== null
                ? ` · Typical reply: ${d.typical_first_response_days}d`
                : ""}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
