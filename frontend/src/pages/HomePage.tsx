import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Calendar, Clock, Eye, HelpCircle, Info } from "lucide-react";
import { api } from "../api";
import { CheckInCard } from "../components/CheckInCard";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { NoticedList } from "../components/NoticedList";
import { ChartSkeleton, PageSkeleton } from "../components/Skeletons";
import { SourceTag } from "../components/SourceTag";
import { StatusBadge } from "../components/StatusBadge";
import { YourOptionsCard } from "../components/YourOptionsCard";
import type { HomePayload, UiConfigPayload, WellbeingHomePayload } from "../types";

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
  const [uiCfg, setUiCfg] = useState<UiConfigPayload | null>(null);
  const [checkinConsentActive, setCheckinConsentActive] = useState(true);
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState("");
  const [submittingAnswer, setSubmittingAnswer] = useState(false);

  const loadHome = useCallback(async () => {
    setErrorText("");
    try {
      const [acRes, wbRes, privRes, cfgRes] = await Promise.all([
        api.getHome(),
        api.getWellbeingHome().catch(() => null),
        api.getPrivacyOverview().catch(() => null),
        api.getUiConfig().catch(() => null),
      ]);
      setData(acRes);
      setWb(wbRes);
      if (cfgRes) {
        setUiCfg(cfgRes);
      }
      if (privRes) {
        const chk = privRes.consents.find((c) => c.scope === "checkins");
        setCheckinConsentActive(chk ? chk.active : true);
      }
      onDataLoaded?.(acRes.student);
    } catch (err) {
      setErrorText(err instanceof Error ? err.message : "Unable to load your home summary right now.");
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
    help_topic: string | null;
    wants_support: boolean;
    note: string;
  }) => {
    await api.submitCheckin(payload);
    await loadHome();
  };

  const handleBatchRequest = async (payload: {
    departments: string[];
    attach_capsule: boolean;
    capsule_sections: string[];
    detail: string;
  }) => {
    await api.createBatchSupportRequests(payload);
    await loadHome();
  };

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <PageSkeleton />
        <ChartSkeleton />
      </div>
    );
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
  const seriesEntries = Object.entries(wb?.series || {}).filter(([, pts]) => pts.length > 0);
  const glanceTrends = seriesEntries.slice(0, 2).map(([metric, pts]) => {
    const label = uiCfg?.checkin_scales[metric]?.label || metric;
    const latest = pts[pts.length - 1];
    const prev = pts.length >= 2 ? pts[pts.length - 2] : latest;
    const bandLow = Math.max(1, latest.baseline_mu - latest.baseline_sigma);
    const bandHigh = Math.min(5, latest.baseline_mu + latest.baseline_sigma);
    const diff = latest.value - prev.value;
    const direction = diff > 0 ? "up" : diff < 0 ? "down" : "steady";
    const sentence =
      latest.in_alarm
        ? `${label} shifted outside your usual range recently.`
        : `${label} is ${direction === "steady" ? "holding steady" : `moving ${direction}`} within your usual range.`;
    return {
      metric,
      label,
      band_low: bandLow,
      band_high: bandHigh,
      direction,
      sentence,
      points: pts,
    };
  });

  return (
    <div className="space-y-6">
      <header className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
            Personal Academic and Wellbeing Overview
          </p>
          <h1 className="text-2xl sm:text-3xl font-bold text-deep">{data.student.name}</h1>
        </div>
        <div className="inline-flex items-center gap-2 text-xs text-[#4A606D] bg-surface border border-line rounded-lg px-3 py-2 self-start sm:self-auto">
          <Clock className="w-3.5 h-3.5 text-infoTone" aria-hidden="true" />
          <span>Last sync: {formatSyncTime(data.last_synced_at)}</span>
        </div>
      </header>

      <section
        aria-labelledby="important-change-heading"
        className="rounded-xl bg-surface border border-line p-5 sm:p-6 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <h2 id="important-change-heading" className="text-sm font-semibold uppercase tracking-wider text-[#4A606D]">
              What We Noticed
            </h2>
            {wb?.recent_checkins[0]?.source && <SourceTag source={wb.recent_checkins[0].source} />}
          </div>
          {isHealthy ? (
            <StatusBadge
              tone={chg.state === "HEALTHY" ? "green" : "neutral"}
              label={chg.state === "HEALTHY" ? "Inside your usual range" : "Still gathering history"}
              iconKind="check"
            />
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              {chg.state === "COMPOUND" && (
                <StatusBadge tone="amber" label="Two patterns active" iconKind="compound" />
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
                  label={`Strength: ${chg.strength_label}`}
                  iconKind="attention"
                />
              )}
            </div>
          )}
        </div>

        <p className="font-heading text-xl sm:text-2xl font-semibold text-deep leading-snug">
          {chg.headline}
        </p>

        {glanceTrends.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
            {glanceTrends.map((tr) => {
              const vals = tr.points.map((p) => p.value).filter((v): v is number => v !== null);
              const minV = 1;
              const maxV = 5;
              const pts = tr.points
                .map((p, idx) => {
                  if (p.value === null) return null;
                  const x = (idx / Math.max(1, tr.points.length - 1)) * 180 + 10;
                  const y = 44 - ((p.value - minV) / (maxV - minV)) * 34;
                  return `${x.toFixed(1)},${y.toFixed(1)}`;
                })
                .filter((s): s is string => s !== null);
              return (
                <div key={tr.metric} className="rounded-lg border border-line bg-paper p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-semibold text-deep">{tr.label}</span>
                    <StatusBadge
                      tone={tr.direction === "up" && tr.metric === "stress" ? "amber" : "blue"}
                      label={tr.direction}
                      iconKind="info"
                    />
                  </div>
                  <svg
                    viewBox="0 0 200 50"
                    className="w-full h-12"
                    role="img"
                    aria-label={`${tr.label} trend: ${tr.sentence}`}
                  >
                    <rect
                      x={10}
                      y={44 - ((tr.band_high - minV) / (maxV - minV)) * 34}
                      width={180}
                      height={Math.max(
                        4,
                        ((tr.band_high - tr.band_low) / (maxV - minV)) * 34
                      )}
                      fill="#5ED34A"
                      fillOpacity={0.18}
                      rx={3}
                    />
                    {pts.length >= 2 && (
                      <polyline
                        fill="none"
                        stroke="#0B2A3A"
                        strokeWidth={2}
                        points={pts.join(" ")}
                      />
                    )}
                    {vals.length > 0 && pts.length === 1 && (
                      <circle cx={100} cy={25} r={3} fill="#0B2A3A" />
                    )}
                  </svg>
                  <p className="text-[11px] text-[#4A606D]">{tr.sentence}</p>
                </div>
              );
            })}
          </div>
        )}

        <p className="text-sm text-ink/85 leading-relaxed max-w-3xl">{chg.summary}</p>

        <div className="flex flex-wrap items-center gap-3">
          {chg.state === "NO_SOURCE" ? (
            <Link
              to="/integrations"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-line bg-paper text-deep text-sm font-semibold hover:bg-white"
            >
              <span>Connect Campus LMS</span>
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </Link>
          ) : (
            <>
              <Link
                to="/academic-health"
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-line bg-paper text-deep text-sm font-semibold hover:bg-white"
              >
                <span>Open Academic Health</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </Link>
              {!isHealthy && (
                <Link
                  to="/action-plan"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-line bg-paper text-ink text-sm font-medium hover:bg-white"
                >
                  <span>What you can do</span>
                </Link>
              )}
            </>
          )}
        </div>
      </section>

      {wb && wb.officer_reviews && wb.officer_reviews.length > 0 && (
        <section
          aria-label="Support officer review status"
          className="rounded-xl bg-[#EBF3FA] border border-[#BDD7F0] p-4 flex items-start gap-3"
        >
          <Eye className="w-4 h-4 text-infoTone shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1 text-xs text-deep">
            {wb.officer_reviews.map((rev) => (
              <p key={rev.id} className="font-semibold">
                {rev.notice}
              </p>
            ))}
          </div>
        </section>
      )}

      {wb && uiCfg && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <CheckInCard
            adaptiveForm={wb.adaptive_form}
            consentActive={checkinConsentActive}
            scales={uiCfg.checkin_scales}
            helpTopicOptions={uiCfg.help_topic_options}
            savedConfirmationText={uiCfg.student_messages?.checkin_saved}
            onSubmit={handleCheckinSubmit}
          />
          <NoticedList
            wellbeing={wb}
            submittingAnswer={submittingAnswer}
            onAnswer={handleWellbeingAnswer}
          />
        </div>
      )}

      {wb && wb.your_options && wb.your_options.length > 0 && uiCfg && (
        <YourOptionsCard
          options={wb.your_options}
          capsuleSectionDefs={uiCfg.capsule_sections}
          onSubmitBatch={handleBatchRequest}
        />
      )}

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
