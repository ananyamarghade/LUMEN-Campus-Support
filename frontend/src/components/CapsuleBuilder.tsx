import { Link } from "react-router-dom";
import { ExternalLink, Printer, Share2, Shield, Trash2 } from "lucide-react";
import type { CapsuleRecord } from "../types";
import { StatusBadge } from "./StatusBadge";

interface CapsuleBuilderProps {
  sectionLabels: { key: string; label: string }[];
  selectedSections: string[];
  capsuleTitle: string;
  expiresHours: number;
  viewLimit: number;
  maxExpiresHours?: number;
  preview: Record<string, unknown> | null;
  creating: boolean;
  capsules: CapsuleRecord[];
  onTitleChange: (val: string) => void;
  onExpiresChange: (val: number) => void;
  onViewLimitChange: (val: number) => void;
  onToggleSection: (key: string) => void;
  onCreate: () => void;
  onRevoke: (capsuleId: string) => void;
}

export function CapsuleBuilder({
  sectionLabels,
  selectedSections,
  capsuleTitle,
  expiresHours,
  viewLimit,
  maxExpiresHours,
  preview,
  creating,
  capsules,
  onTitleChange,
  onExpiresChange,
  onViewLimitChange,
  onToggleSection,
  onCreate,
  onRevoke,
}: CapsuleBuilderProps) {
  return (
    <section aria-labelledby="capsule-heading" className="rounded-xl bg-surface border border-line p-6 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-4 no-print">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
            <Share2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Context Capsule</span>
          </div>
          <h2 id="capsule-heading" className="text-lg font-semibold text-deep">
            Tell Your Story Once
          </h2>
          <p className="text-xs text-[#4A606D] mt-0.5">
            Choose only the sections you want an adviser or instructor to see. Raw records outside your selection are excluded.
          </p>
        </div>
        <StatusBadge tone="blue" label="Revocable anytime" iconKind="info" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="space-y-4 no-print">
          <div>
            <label htmlFor="cap-title" className="block text-xs font-semibold text-deep mb-1">
              Summary title
            </label>
            <input
              id="cap-title"
              type="text"
              value={capsuleTitle}
              onChange={(e) => onTitleChange(e.target.value)}
              className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-deep"
            />
          </div>

          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-deep mb-1">Sections included</legend>
            {sectionLabels.map((sec) => {
              const checked = selectedSections.includes(sec.key);
              return (
                <label
                  key={sec.key}
                  className="flex items-center gap-2.5 rounded-lg border border-line bg-paper px-3 py-2 text-xs font-medium text-deep cursor-pointer"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleSection(sec.key)}
                    className="accent-[#032D42]"
                  />
                  <span>{sec.label}</span>
                </label>
              );
            })}
          </fieldset>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="cap-exp" className="block text-xs font-semibold text-deep mb-1">
                Expires after (hours)
              </label>
              <input
                id="cap-exp"
                type="number"
                min={1}
                max={maxExpiresHours}
                value={expiresHours}
                onChange={(e) => onExpiresChange(Number(e.target.value))}
                className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-deep tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="cap-views" className="block text-xs font-semibold text-deep mb-1">
                View limit
              </label>
              <input
                id="cap-views"
                type="number"
                min={1}
                max={maxExpiresHours}
                value={viewLimit}
                onChange={(e) => onViewLimitChange(Number(e.target.value))}
                className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-deep tabular-nums"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={creating || selectedSections.length === 0}
              onClick={onCreate}
              className="px-4 py-2.5 rounded-lg border border-line bg-surface text-deep text-xs font-semibold hover:bg-paper disabled:opacity-50"
            >
              Create Expiring Context Capsule Link
            </button>
            <button
              type="button"
              disabled={!preview}
              onClick={() => window.print()}
              className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-lg border border-line bg-paper text-xs font-semibold text-deep hover:bg-white disabled:opacity-50"
            >
              <Printer className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Print or Save as PDF</span>
            </button>
          </div>
        </div>

        <div className="rounded-lg border border-line bg-white p-5 space-y-3">
          <div className="flex items-center justify-between border-b border-line pb-2">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[#4A606D]">
                Printable Context Summary
              </div>
              <div className="text-sm font-bold text-deep">{capsuleTitle}</div>
            </div>
            <Shield className="w-3.5 h-3.5 text-infoTone" aria-hidden="true" />
          </div>
          {!preview ? (
            <p className="text-xs text-[#4A606D]">Select at least one section to preview your capsule.</p>
          ) : (
            <div
              tabIndex={0}
              aria-label="Context capsule preview"
              className="space-y-3 text-xs text-ink max-h-80 overflow-y-auto pr-1 focus:outline-none focus:ring-2 focus:ring-deep rounded"
            >
              {Boolean(preview.what_changed_and_when) && (
                <div className="rounded-md bg-surface border border-line p-2.5">
                  <div className="font-semibold text-deep mb-1">What changed and when</div>
                  <p>{String((preview.what_changed_and_when as Record<string, unknown>).summary || "")}</p>
                </div>
              )}
              {Boolean(preview.evidence_timeline) && (
                <div className="rounded-md bg-surface border border-line p-2.5">
                  <div className="font-semibold text-deep mb-1">Evidence timeline</div>
                  <p>
                    {((preview.evidence_timeline as Record<string, unknown[]>).support || []).length} supporting items,{" "}
                    {((preview.evidence_timeline as Record<string, unknown[]>).alarm_markers || []).length} onset markers.
                  </p>
                </div>
              )}
              {Boolean(preview.actions_and_trend) && (
                <div className="rounded-md bg-surface border border-line p-2.5">
                  <div className="font-semibold text-deep mb-1">What has been tried and trend since</div>
                  <p>{(preview.actions_and_trend as unknown[]).length} action record(s) included.</p>
                </div>
              )}
              {Boolean(preview.upcoming_deadlines) && (
                <div className="rounded-md bg-surface border border-line p-2.5">
                  <div className="font-semibold text-deep mb-1">Upcoming deadlines</div>
                  <p>{(preview.upcoming_deadlines as unknown[]).length} upcoming deadline(s) included.</p>
                </div>
              )}
              {Boolean(preview.wellbeing_trend) && (
                <div className="rounded-md bg-surface border border-line p-2.5">
                  <div className="font-semibold text-deep mb-1">Wellbeing trend statements</div>
                  <p>{String((preview.wellbeing_trend as Record<string, unknown>).summary || "")}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {capsules.length > 0 && (
        <div className="pt-4 border-t border-line space-y-3">
          <h3 className="text-sm font-semibold text-deep">Active and Past Capsule Links</h3>
          <div className="space-y-2.5">
            {capsules.map((cap) => (
              <div key={cap.id} className="rounded-lg border border-line bg-paper p-3.5 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold text-deep">{cap.title}</span>
                    <span className="ml-2 text-[#4A606D] tabular-nums">
                      Views: {cap.view_count}
                      {cap.view_limit ? `/${cap.view_limit}` : ""}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    {!cap.revoked ? (
                      <>
                        <Link
                          to={`/capsule/${cap.token}`}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-line bg-surface text-infoTone font-medium"
                        >
                          <span>Open /capsule/{cap.token.slice(0, 8)}</span>
                          <ExternalLink className="w-3 h-3" aria-hidden="true" />
                        </Link>
                        <button
                          type="button"
                          onClick={() => onRevoke(cap.id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-line bg-surface text-ink hover:bg-white"
                        >
                          <Trash2 className="w-3 h-3" aria-hidden="true" />
                          <span>Revoke</span>
                        </button>
                      </>
                    ) : (
                      <StatusBadge tone="neutral" label="Revoked" iconKind="info" />
                    )}
                  </div>
                </div>
                <div className="text-[#4A606D]">
                  Shared sections: {cap.sections.join(", ")}
                </div>
                {cap.access_log.length > 0 && (
                  <div className="rounded bg-surface border border-line p-2 space-y-1">
                    <div className="font-semibold text-deep">Audit Access Log</div>
                    {cap.access_log.map((lg) => (
                      <div key={lg.id} className="text-[11px] text-[#4A606D]">
                        {new Date(lg.accessed_at).toLocaleString()} — {lg.viewer_context}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
