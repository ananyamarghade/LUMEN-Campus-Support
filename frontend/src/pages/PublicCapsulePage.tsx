import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Shield } from "lucide-react";
import { api } from "../api";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { SafetyLink } from "../components/SafetyLink";
import { PageSkeleton } from "../components/Skeletons";

export function PublicCapsulePage() {
  const { token } = useParams<{ token: string }>();
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState<string>("");
  const [capsule, setCapsule] = useState<{
    title: string;
    expires_at: string;
    view_count: number;
    view_limit: number | null;
    content: Record<string, unknown>;
  } | null>(null);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    api
      .readPublicCapsule(token)
      .then((res) => setCapsule(res))
      .catch(() => setErrorText("This Context Capsule link has expired, reached its view limit, or was revoked by the student."))
      .finally(() => setLoading(false));
  }, [token]);

  if (loading) {
    return (
      <div className="max-w-3xl mx-auto p-6">
        <PageSkeleton />
      </div>
    );
  }

  if (errorText || !capsule) {
    return (
      <main className="max-w-2xl mx-auto p-8 space-y-4">
        <ErrorStateCard
          title="Context Capsule Unavailable"
          message={errorText || "This Context Capsule link has expired, reached its view limit, or was revoked by the student."}
          actionTo="/"
          actionLabel="Return to LUMEN"
        />
        <SafetyLink compact />
      </main>
    );
  }

  const content = capsule.content;
  const changed = content.what_changed_and_when as Record<string, unknown> | undefined;
  const evidence = content.evidence_timeline as Record<string, unknown[]> | undefined;
  const actions = content.actions_and_trend as Record<string, unknown>[] | undefined;
  const deadlines = content.upcoming_deadlines as Record<string, unknown>[] | undefined;
  const wellbeingTrend = content.wellbeing_trend as Record<string, unknown> | undefined;

  return (
    <main className="min-h-screen bg-paper py-8 px-4">
      <article className="max-w-3xl mx-auto rounded-xl bg-surface border border-line p-6 sm:p-8 space-y-6">
        <header className="border-b border-line pb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <img
              src="/lumen-logo.jpg"
              alt="LUMEN"
              className="w-9 h-9 rounded-lg object-cover border border-line shrink-0 mt-0.5"
            />
            <div>
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
                <Shield className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Shared LUMEN Context Capsule</span>
              </div>
              <h1 className="text-2xl font-bold text-deep">{capsule.title}</h1>
              <p className="text-xs text-[#4A606D] mt-1">
                Prepared by {String(content.student_name || "Student")} · Includes only student-selected sections.
              </p>
            </div>
          </div>
            <div className="text-xs text-[#4A606D] text-right tabular-nums space-y-1">
              <div>Views: {capsule.view_count}{capsule.view_limit ? ` / ${capsule.view_limit}` : ""}</div>
              <div>Expires: {new Date(capsule.expires_at).toLocaleString()}</div>
              <SafetyLink compact />
            </div>
        </header>

        {changed && (
          <section className="space-y-1.5">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#4A606D]">
              What Changed and When
            </h2>
            <div className="rounded-lg border border-line bg-paper p-4 text-sm text-deep">
              <p className="font-medium">{String(changed.summary || "")}</p>
              {Boolean(changed.onset_at) && (
                <p className="text-xs text-[#4A606D] mt-1">
                  Onset: {String(changed.onset_at)} · Strength: {String(changed.strength_label || "")}
                </p>
              )}
            </div>
          </section>
        )}

        {evidence && (
          <section className="space-y-2">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#4A606D]">
              Evidence Timeline
            </h2>
            <div className="space-y-2">
              {(evidence.support || []).map((item, idx) => {
                const row = item as Record<string, unknown>;
                return (
                  <div key={idx} className="rounded-lg border border-line bg-paper p-3 text-xs">
                    <div className="font-semibold text-deep">{String(row.label || "")}</div>
                    <div className="text-[#4A606D] mt-0.5">{String(row.detail || "")}</div>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {actions && (
          <section className="space-y-2">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#4A606D]">
              What Has Been Tried and Trend Since
            </h2>
            {actions.length === 0 ? (
              <p className="text-xs text-[#4A606D]">No actions recorded yet.</p>
            ) : (
              <div className="space-y-2">
                {actions.map((act, idx) => (
                  <div key={idx} className="rounded-lg border border-line bg-paper p-3 text-xs">
                    <div className="font-semibold text-deep">
                      {String(act.title || "")} ({String(act.status || "")})
                    </div>
                    {Boolean(act.recovery_label) && (
                      <div className="text-[#4A606D] mt-0.5">{String(act.recovery_label)}</div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {deadlines && (
          <section className="space-y-2">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#4A606D]">
              Upcoming Deadlines
            </h2>
            <div className="space-y-1.5">
              {deadlines.map((d, idx) => (
                <div
                  key={idx}
                  className="flex items-center justify-between rounded-lg border border-line bg-paper px-3 py-2 text-xs"
                >
                  <span className="font-medium text-deep">
                    {String(d.course_name || "")}: {String(d.title || "")}
                  </span>
                  <span className="text-[#4A606D] tabular-nums">
                    {String(d.weight_pct || "")}% · {new Date(String(d.due_at || "")).toLocaleDateString()}
                  </span>
                </div>
              ))}
            </div>
          </section>
        )}

        {wellbeingTrend && (
          <section className="space-y-2">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#4A606D]">
              Wellbeing Trend Statements
            </h2>
            <div className="rounded-lg border border-line bg-paper p-4 text-xs space-y-1.5">
              <p className="font-medium text-deep">{String(wellbeingTrend.summary || "")}</p>
              {Array.isArray(wellbeingTrend.trend_statements) &&
                wellbeingTrend.trend_statements.map((st, idx) => (
                  <p key={idx} className="text-[#4A606D]">
                    {String(st)}
                  </p>
                ))}
            </div>
          </section>
        )}
      </article>
    </main>
  );
}
