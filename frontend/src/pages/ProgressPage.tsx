import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Clock } from "lucide-react";
import { api } from "../api";
import { CheckInCalendar } from "../components/CheckInCalendar";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { SignalBandChart } from "../components/SignalBandChart";
import { PageSkeleton } from "../components/Skeletons";
import { StatusBadge } from "../components/StatusBadge";
import type { ProgressPayload } from "../types";

interface ProgressPageProps {
  refreshSignal: number;
}

export function ProgressPage({ refreshSignal }: ProgressPageProps) {
  const [data, setData] = useState<ProgressPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState("");

  const loadData = useCallback(async () => {
    setErrorText("");
    try {
      const res = await api.getProgress();
      setData(res);
    } catch (err) {
      setErrorText(err instanceof Error ? err.message : "Unable to load progress history.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    loadData();
  }, [loadData, refreshSignal]);

  if (loading && !data) {
    return <PageSkeleton />;
  }

  if (!data) {
    return (
      <ErrorStateCard
        title="Unable to load progress history"
        message={errorText || "Check your connection to LUMEN backend services and retry."}
        onRetry={loadData}
      />
    );
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
          Trends After Action and Episode History
        </p>
        <h1 className="text-2xl font-bold text-deep">My Progress</h1>
      </header>

      <section aria-labelledby="completed-heading" className="space-y-4">
        <h2 id="completed-heading" className="text-base font-semibold text-deep">
          Trend Since Completed Actions
        </h2>
        {data.completed_actions.length === 0 ? (
          <div className="rounded-xl bg-surface border border-line p-6 text-sm text-[#4A606D]">
            No actions have been marked done yet. Once you complete a step in Action Plan, LUMEN tracks your trend after two post-action observations.
          </div>
        ) : (
          <div className="space-y-4">
            {data.completed_actions.map((act) => {
              const tone =
                act.recovery_status === "RECOVERING"
                  ? "green"
                  : act.recovery_status === "WORSENING"
                    ? "amber"
                    : "blue";
              const sigName =
                (act.trend_signal as "score_ratio" | "lateness_h" | "activity_log" | "attendance_rate") ||
                "score_ratio";
              return (
                <article key={act.id} className="rounded-xl bg-surface border border-line p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-base font-semibold text-deep">{act.title}</h3>
                      <p className="text-xs text-[#4A606D] mt-0.5">
                        {act.recovery_label || "Tracking post-action trend against your personal band."}
                      </p>
                    </div>
                    <StatusBadge
                      tone={tone}
                      label={act.recovery_status || "PENDING"}
                      iconKind={act.recovery_status === "RECOVERING" ? "check" : "info"}
                    />
                  </div>
                  {act.trend_points && act.trend_points.length > 0 && (
                    <SignalBandChart
                      title={act.chart_meta?.title || "Your trend since you did this"}
                      caption={act.chart_meta?.caption}
                      infoText={act.chart_meta?.info}
                      unitLabel={act.chart_meta?.unit_label}
                      actionMarkerLabel={act.action_marker_label}
                      signalName={sigName}
                      points={act.trend_points}
                      onsetAt={null}
                      height={150}
                    />
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section aria-labelledby="resolved-heading" className="rounded-xl bg-surface border border-line p-6 space-y-3">
        <h2 id="resolved-heading" className="text-base font-semibold text-deep">
          Resolved Episodes
        </h2>
        {data.resolved_findings.length === 0 ? (
          <p className="text-sm text-[#4A606D]">
            No previously flagged episodes have closed into resolved history yet.
          </p>
        ) : (
          <div className="space-y-2">
            {data.resolved_findings.map((f) => (
              <div key={f.id} className="rounded-lg border border-line bg-paper p-3.5 flex items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-sm text-deep">
                  <CheckCircle2 className="w-4 h-4 text-lumenGreen shrink-0" aria-hidden="true" />
                  <span>{f.summary_text}</span>
                </div>
                <StatusBadge tone="green" label="Resolved" iconKind="check" />
              </div>
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="timeline-heading" className="rounded-xl bg-surface border border-line p-6 space-y-3">
        <h2 id="timeline-heading" className="text-base font-semibold text-deep">
          Episode Timeline
        </h2>
        {data.episode_timeline.length === 0 ? (
          <p className="text-sm text-[#4A606D]">
            All recorded observations sit inside your usual range with no change markers on record.
          </p>
        ) : (
          <ol className="space-y-2.5">
            {data.episode_timeline.map((ev, idx) => (
              <li
                key={`${ev.timestamp}-${idx}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-paper px-3.5 py-2.5 text-xs"
              >
                <div className="flex items-center gap-2 text-deep font-medium">
                  <Clock className="w-3.5 h-3.5 text-infoTone" aria-hidden="true" />
                  <span>{ev.title}</span>
                </div>
                <span className="text-[#4A606D] tabular-nums">
                  {new Date(ev.timestamp).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                </span>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section aria-labelledby="checkin-cal-heading" className="rounded-xl bg-surface border border-line p-6 space-y-3">
        <h2 id="checkin-cal-heading" className="text-base font-semibold text-deep">
          Weekly Check-In Direction History
        </h2>
        <CheckInCalendar weeks={data.checkin_calendar || []} />
      </section>
    </div>
  );
}
