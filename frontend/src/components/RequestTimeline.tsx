import { Send, Share2, Trash2 } from "lucide-react";
import type { SupportRequestData } from "../types";
import { SourceTag } from "./SourceTag";
import { StatusBadge } from "./StatusBadge";

interface RequestTimelineProps {
  requests: SupportRequestData[];
  busyId: string | null;
  canAttachCapsule: boolean;
  onFollowup: (requestId: string) => void;
  onAttachCapsule: (requestId: string) => void;
  onDetachCapsule: (requestId: string) => void;
}

export function RequestTimeline({
  requests,
  busyId,
  canAttachCapsule,
  onFollowup,
  onAttachCapsule,
  onDetachCapsule,
}: RequestTimelineProps) {
  if (requests.length === 0) {
    return (
      <p className="text-sm text-[#4A606D]">
        No support requests are open yet. Use the form below to reach a campus desk.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {requests.map((req) => (
        <article key={req.id} className="rounded-lg border border-line bg-paper p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-sm text-deep">{req.department}</span>
              <StatusBadge
                tone={req.status === "resolved" ? "green" : req.first_response_at ? "blue" : "amber"}
                label={`${req.status} · ${req.reply_status}`}
                iconKind={req.status === "resolved" ? "check" : "info"}
              />
              <SourceTag source={req.source} />
            </div>
            <div className="text-[#4A606D] tabular-nums">
              Days open: {req.days_open} · Redirects: {req.redirected_count}
              {req.typical_first_response_days !== null
                ? ` · Desk typical first reply: ${req.typical_first_response_days}d`
                : ""}
            </div>
          </div>

          {req.events.length > 0 && (
            <ol className="space-y-1.5 border-l-2 border-line pl-3">
              {req.events.map((ev) => (
                <li key={ev.id} className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-ink">
                    <strong className="text-deep">{ev.department}:</strong> {ev.detail}
                  </span>
                  <span className="text-[11px] text-[#4A606D] tabular-nums">
                    {new Date(ev.occurred_at).toLocaleDateString()}
                  </span>
                </li>
              ))}
            </ol>
          )}

          <div className="flex flex-wrap items-center gap-2">
            {req.status !== "resolved" && (
              <button
                type="button"
                disabled={busyId === req.id || !req.can_followup}
                onClick={() => onFollowup(req.id)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-deep text-white text-xs font-medium disabled:opacity-50"
              >
                <Send className="w-3 h-3" aria-hidden="true" />
                <span>
                  {req.can_followup
                    ? "Send follow-up (1 per 48h)"
                    : `Follow-up available after ${req.next_followup_at ? new Date(req.next_followup_at).toLocaleString() : "48h"}`}
                </span>
              </button>
            )}

            {req.capsule_id ? (
              <button
                type="button"
                disabled={busyId === req.id}
                onClick={() => onDetachCapsule(req.id)}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-line bg-surface text-ink text-xs font-medium"
              >
                <Trash2 className="w-3 h-3" aria-hidden="true" />
                <span>Detach Context Capsule</span>
              </button>
            ) : (
              <button
                type="button"
                disabled={busyId === req.id || !canAttachCapsule}
                onClick={() => onAttachCapsule(req.id)}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-line bg-surface text-deep text-xs font-medium"
              >
                <Share2 className="w-3 h-3" aria-hidden="true" />
                <span>Attach confirmed Context Capsule</span>
              </button>
            )}
          </div>

          {req.capsule_id && (
            <div className="rounded bg-surface border border-line p-2.5 space-y-1">
              <div className="font-semibold text-deep">
                One Story, Every Desk — Shared sections: {req.capsule_sections.join(", ")}
              </div>
              {req.capsule_access_log.length === 0 ? (
                <div className="text-[#4A606D]">No desk has opened this capsule yet.</div>
              ) : (
                req.capsule_access_log.map((lg) => (
                  <div key={lg.id} className="text-[#4A606D]">
                    {lg.viewer_context} opened on {new Date(lg.accessed_at).toLocaleString()}
                  </div>
                ))
              )}
            </div>
          )}
        </article>
      ))}
    </div>
  );
}
