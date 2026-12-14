import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Calendar, Clock, HelpCircle, Info } from "lucide-react";
import { api } from "../api";
import { CheckInCard } from "../components/CheckInCard";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { NoticedList } from "../components/NoticedList";
import { PageSkeleton } from "../components/Skeletons";
import { StatusBadge } from "../components/StatusBadge";
import type { HomePayload, WellbeingHomePayload } from "../types";

interface HomePageProps {
  refreshSignal: number;
  onDataLoaded?: (student: HomePayload["student"]) => void;
}

function formatSyncTime(iso: string | null): string {
  if (!iso) return "Not synced yet";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function HomePage({ refreshSignal, onDataLoaded }: HomePageProps) {
  const [data, setData] = useState<HomePayload | null>(null);
  const [wb, setWb] = useState<WellbeingHomePayload | null>(null);
  const [checkinConsentActive, setCheckinConsentActive] = useState(true);
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState("");
  const [submittingAnswer, setSubmittingAnswer] = useState(false);

  const loadHome = useCallback(async () => {
    setErrorText("");
    try {
      const [acRes, wbRes, privRes] = await Promise.all([
        api.getHome(),
        api.getWellbeingHome().catch(() => null),
        api.getPrivacyOverview().catch(() => null),
      ]);
      setData(acRes);
      setWb(wbRes);
      if (privRes) {
        const chk = privRes.consents.find((c) => c.scope === "checkins");
        setCheckinConsentActive(chk ? chk.active : true);
      }
      onDataLoaded?.(acRes.student);
    } catch (err) {
      setErrorText(err instanceof Error ? err.message : "Unable to load your home baseline right now.");
    } finally {
      setLoading(false);
    }
  }, [onDataLoaded]);

  useEffect(() => {
    setLoading(true);
    loadHome();
  }, [loadHome, refreshSignal]);

  const handleAnswer = async (optionKey: string) => {
    if (!data?.open_question) return;
    setSubmittingAnswer(true);
    try {
      await api.answerQuestion(
        data.open_question.finding_id,
        data.open_question.question_id,
        optionKey
      );
      await loadHome();
    } finally {
      setSubmittingAnswer(false);
    }
  };

  const handleWellbeingAnswer = async (optionKey: string) => {
    if (!wb?.clarifying_question) return;
    setSubmittingAnswer(true);
    try {
      const updated = await api.answerWellbeingQuestion(
        wb.clarifying_question.finding_id,
        optionKey
      );
      setWb(updated);
    } finally {
      setSubmittingAnswer(false);
    }
  };

  const handleCheckinSubmit = async (payload: {
    stress: number | null;
    overwhelm: number | null;
    connection: number | null;
    routine: number | null;
    financial_strain: number | null;
    wants_support: boolean;
    note: string;
  }) => {
    await api.submitCheckin(payload);
    await loadHome();
  };

  if (loading && !data) {
    return <PageSkeleton />;
  }

  if (!data) {
    return (
      <ErrorStateCard
        title="Unable to load your personal summary"
        message={errorText || "Check your source connection in Integrations or retry."}
        onRetry={loadHome}
      />
    );
  }

  const chg = data.important_change;
  const isHealthy = chg.state === "HEALTHY" || chg.state === "INSUFFICIENT_EVIDENCE" || chg.state === "NO_SOURCE";

  return (
    <div className="space-y-6">
      <header className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
            Personal Academic and Wellbeing Baseline
          </p>
          <h1 className="text-2xl sm:text-3xl font-bold text-deep">{data.student.name}</h1>
        </div>
        <div className="inline-flex items-center gap-2 text-xs text-[#4A606D] bg-surface border border-line rounded-lg px-3 py-2 self-start sm:self-auto">
          <Clock className="w-3.5 h-3.5 text-infoTone" aria-hidden="true" />
          <span>Last sync: {formatSyncTime(data.last_synced_at)}</span>
        </div>
      </header>

      {wb && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <CheckInCard
            adaptiveForm={wb.adaptive_form}
            consentActive={checkinConsentActive}
            onSubmit={handleCheckinSubmit}
          />
          <NoticedList
            wellbeing={wb}
            submittingAnswer={submittingAnswer}
            onAnswer={handleWellbeingAnswer}
          />
        </div>
      )}

      <section
        aria-labelledby="important-change-heading"
        className="rounded-xl bg-surface border border-line p-6 sm:p-7"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <h2 id="important-change-heading" className="text-sm font-semibold uppercase tracking-wider text-[#4A606D]">
            Academic Signal Change
          </h2>
          {isHealthy ? (
            <StatusBadge
              tone={chg.state === "HEALTHY" ? "green" : "neutral"}
              label={chg.state === "HEALTHY" ? "Inside baseline" : "Collecting baseline"}
              iconKind="check"
            />
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              {chg.state === "COMPOUND" && (
                <StatusBadge tone="amber" label="Compound pattern" iconKind="compound" />
              )}
              {chg.state === "AMBIGUOUS" && (
                <StatusBadge tone="blue" label="Needs one clarification" iconKind="question" />
              )}
              {chg.state === "INCIDENT" && (
                <StatusBadge tone="neutral" label="Single isolated shift" iconKind="info" />
              )}
              {chg.state !== "INCIDENT" && (
                <StatusBadge
                  tone={chg.strength_label === "strong" ? "amber" : "blue"}
                  label={`Evidence: ${chg.strength_label}`}
                  iconKind="attention"
                />
              )}
            </div>
          )}
        </div>

        <p className="font-heading text-xl sm:text-2xl font-semibold text-deep leading-snug mb-2">
          {chg.headline}
        </p>
        <p className="text-sm text-ink/85 leading-relaxed max-w-3xl mb-5">{chg.summary}</p>

        <div className="flex flex-wrap items-center gap-3">
          {chg.state === "NO_SOURCE" ? (
            <Link
              to="/integrations"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-deep text-white text-sm font-medium"
            >
              <span>Connect Campus LMS</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </Link>
          ) : (
            <>
              <Link
                to="/academic-health"
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-deep text-white text-sm font-medium"
              >
                <span>Inspect signals & Runway</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
              {!isHealthy && (
                <Link
                  to="/action-plan"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-line bg-paper text-ink text-sm font-medium hover:bg-white"
                >
                  <span>Open Action Plan</span>
                </Link>
              )}
            </>
          )}
        </div>
      </section>

      {data.pass_mark_notes.length > 0 && (
        <section
          aria-label="Pass mark safety notes"
          className="rounded-xl bg-[#FEF6E6] border border-[#F0D39A] p-4 flex items-start gap-3"
        >
          <Info className="w-4 h-4 text-amberTone shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1 text-sm text-ink">
            <div className="font-semibold text-deep">Low-priority pass-mark note</div>
            {data.pass_mark_notes.map((n) => (
              <p key={n.course_id}>{n.message}</p>
            ))}
          </div>
        </section>
      )}

      {data.open_question && (
        <section
          aria-labelledby="open-question-heading"
          className="rounded-xl bg-surface border border-[#BDD7F0] p-6"
        >
          <div className="flex items-center gap-2 text-infoTone text-xs font-semibold uppercase tracking-wider mb-2">
            <HelpCircle className="w-4 h-4" aria-hidden="true" />
            <span id="open-question-heading">One Clarifying Question</span>
          </div>
          <p className="text-base font-medium text-deep mb-4">{data.open_question.prompt}</p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            {data.open_question.options.map((opt) => (
              <button
                key={opt.key}
                type="button"
                disabled={submittingAnswer}
                onClick={() => handleAnswer(opt.key)}
                className={`text-left px-4 py-3 rounded-lg border text-sm font-medium transition ${
                  opt.key === "prefer_not_to_say"
                    ? "border-line bg-paper text-[#4A606D] hover:bg-white"
                    : "border-line bg-surface text-deep hover:border-deep hover:bg-paper"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </section>
      )}

      <section aria-labelledby="deadlines-heading" className="rounded-xl bg-surface border border-line p-6">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Calendar className="w-4 h-4 text-infoTone" aria-hidden="true" />
            <h2 id="deadlines-heading" className="text-base font-semibold text-deep">
              Next Three Deadlines
            </h2>
          </div>
          <span className="text-xs text-[#4A606D]">Shaded by weekly assessment weight</span>
        </div>

        {data.next_deadlines.length === 0 ? (
          <p className="text-sm text-[#4A606D]">No upcoming assessments found in your synced courses.</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {data.next_deadlines.map((d) => (
              <div
                key={d.assessment_id}
                className={`rounded-lg border p-4 ${
                  d.load_level === "elevated"
                    ? "bg-[#FEF6E6] border-[#F0D39A]"
                    : "bg-paper border-line"
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1.5">
                  <span className="text-xs font-semibold text-infoTone">{d.course_name}</span>
                  <span className="text-xs font-medium text-deep tabular-nums">{d.due_label}</span>
                </div>
                <div className="text-sm font-semibold text-deep mb-2">{d.title}</div>
                <div className="flex items-center justify-between text-xs text-[#4A606D] tabular-nums">
                  <span>Weight: {d.weight_pct}%</span>
                  <span>
                    Week load: {d.week_load_pct}% ({d.load_level})
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
