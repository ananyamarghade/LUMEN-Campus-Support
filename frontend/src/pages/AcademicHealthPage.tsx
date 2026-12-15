import { useCallback, useEffect, useState } from "react";
import { Compass, Layers, Scale, ShieldCheck, Sliders } from "lucide-react";
import { api } from "../api";
import { CourseStandingBar } from "../components/CourseStandingBar";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { SignalBandChart } from "../components/SignalBandChart";
import { PageSkeleton } from "../components/Skeletons";
import { StatusBadge } from "../components/StatusBadge";
import type { AcademicHealthPayload, RunwayData } from "../types";

interface AcademicHealthPageProps {
  refreshSignal: number;
}

export function AcademicHealthPage({ refreshSignal }: AcademicHealthPageProps) {
  const [data, setData] = useState<AcademicHealthPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState("");
  const [runway, setRunway] = useState<RunwayData | null>(null);
  const [sliderVal, setSliderVal] = useState<number>(0);
  const [answering, setAnswering] = useState(false);

  const loadData = useCallback(async () => {
    setErrorText("");
    try {
      const res = await api.getAcademicHealth();
      setData(res);
      if (res.runway) {
        setRunway(res.runway);
        setSliderVal(Math.round(res.runway.target_pct));
      }
    } catch (err) {
      setErrorText(err instanceof Error ? err.message : "Unable to load Academic Health trends right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    loadData();
  }, [loadData, refreshSignal]);

  const handleSliderChange = async (newTarget: number) => {
    setSliderVal(newTarget);
    if (!data?.finding) return;
    try {
      const updated = await api.getRunway(data.finding.id, newTarget);
      setRunway(updated);
    } catch {
      return;
    }
  };

  const handleAnswer = async (optKey: string) => {
    if (!data?.finding?.open_question) return;
    setAnswering(true);
    try {
      await api.answerQuestion(
        data.finding.open_question.finding_id,
        data.finding.open_question.question_id,
        optKey
      );
      await loadData();
    } finally {
      setAnswering(false);
    }
  };

  if (loading && !data) {
    return <PageSkeleton />;
  }

  if (!data) {
    return (
      <ErrorStateCard
        title="Unable to load Academic Health trends"
        message={errorText || "Check that LUMEN backend services are running and retry."}
        onRetry={loadData}
      />
    );
  }

  const finding = data.finding;

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
          Course Patterns and What-If Planning
        </p>
        <h1 className="text-2xl font-bold text-deep">Academic Health</h1>
      </header>

      {finding && (
        <section aria-labelledby="finding-heading" className="rounded-xl bg-surface border border-line p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 id="finding-heading" className="text-lg font-semibold text-deep">
                {finding.primary_label
                  ? `${finding.primary_label}${finding.course_id ? ` — ${finding.course_name}` : ""}`
                  : finding.state === "HEALTHY"
                    ? "All Courses Inside Your Usual Range"
                    : "Current Overview"}
              </h2>
              <p className="text-sm text-ink/85 mt-1">{finding.summary_text}</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                tone={finding.state === "HEALTHY" ? "green" : finding.state === "AMBIGUOUS" ? "blue" : "amber"}
                label={
                  finding.state === "HEALTHY"
                    ? "Inside usual range"
                    : `${finding.state === "AMBIGUOUS" ? "Needs context" : "Changed"} · ${finding.strength_label}`
                }
                iconKind={finding.state === "HEALTHY" ? "check" : "compound"}
              />
            </div>
          </div>

          {finding.ranked_patterns.length > 0 && (
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-[#4A606D] mb-2">
                Possible Explanations
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {finding.ranked_patterns.map((rp) => (
                  <div key={rp.pattern} className="rounded-lg border border-line bg-paper p-3">
                    <div className="text-sm font-semibold text-deep mt-0.5">{rp.label}</div>
                    <div className="text-xs text-[#4A606D] mt-1">Strength: {rp.strength_label}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {finding.open_question && (
            <div className="rounded-lg border border-[#BDD7F0] bg-[#F4F9FD] p-4 space-y-3">
              <div className="text-xs font-semibold uppercase tracking-wider text-infoTone">
                Clarifying Question
              </div>
              <p className="text-sm font-medium text-deep">{finding.open_question.prompt}</p>
              <div className="flex flex-wrap gap-2">
                {finding.open_question.options.map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    disabled={answering}
                    onClick={() => handleAnswer(opt.key)}
                    className="px-3.5 py-2 rounded-lg border border-line bg-surface text-xs font-medium text-deep hover:border-deep"
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {(finding.evidence_ledger.support.length > 0 || finding.evidence_ledger.counter_evidence.length > 0) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-line">
              <div>
                <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-deep mb-2">
                  <ShieldCheck className="w-3.5 h-3.5 text-lumenGreen" aria-hidden="true" />
                  <span>Why We Think This: Supports</span>
                </div>
                <ul className="space-y-2">
                  {finding.evidence_ledger.support.map((item) => (
                    <li key={item.key} className="rounded-lg border border-line bg-paper p-3 text-xs">
                      <div className="font-semibold text-deep">{item.label}</div>
                      <div className="text-[#4A606D] mt-0.5">{item.detail}</div>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-deep mb-2">
                  <Scale className="w-3.5 h-3.5 text-amberTone" aria-hidden="true" />
                  <span>Argues Against This</span>
                </div>
                <ul className="space-y-2">
                  {finding.evidence_ledger.counter_evidence.map((item) => (
                    <li key={item.key} className="rounded-lg border border-line bg-paper p-3 text-xs">
                      <div className="font-semibold text-deep">{item.label}</div>
                      <div className="text-[#4A606D] mt-0.5">{item.detail}</div>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {finding.rivals.length > 0 && (
            <div className="pt-2 border-t border-line">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#4A606D] mb-2">
                <Layers className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Why Not Alternative Explanations</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {finding.rivals.map((rv) => (
                  <div key={rv.pattern} className="rounded-lg border border-line bg-paper p-3 text-xs">
                    <div className="font-semibold text-deep">
                      Why not {rv.label} ({rv.strength_label})
                    </div>
                    <p className="text-[#4A606D] mt-1">{rv.why_lower}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {finding.what_would_change_this.length > 0 && (
            <div className="pt-2 border-t border-line">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#4A606D] mb-2">
                <Compass className="w-3.5 h-3.5" aria-hidden="true" />
                <span>What Would Change This</span>
              </div>
              <ul className="list-disc pl-5 space-y-1 text-xs text-ink">
                {finding.what_would_change_this.map((line, idx) => (
                  <li key={idx}>{line}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {runway && (
        <section aria-labelledby="runway-heading" className="rounded-xl bg-surface border border-line p-6 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
                <Sliders className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Recovery Runway</span>
              </div>
              <h2 id="runway-heading" className="text-lg font-semibold text-deep">
                {runway.course_name} — Arithmetic What-If Planner
              </h2>
              <p className="text-xs text-[#4A606D] mt-0.5">{runway.calculation_note}</p>
            </div>
            <StatusBadge
              tone={runway.lands_in_usual_range ? "green" : "amber"}
              label={runway.baseline_band.threshold_text}
              iconKind={runway.lands_in_usual_range ? "check" : "attention"}
            />
          </div>

          {runway.next_assessment && (
            <div className="rounded-lg border border-line bg-paper p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="font-semibold text-deep">
                  Target for {runway.next_assessment.title} ({runway.next_assessment.weight_pct}% weight, due{" "}
                  {runway.next_assessment.due_label})
                </span>
                <span className="font-heading text-lg font-bold text-deep tabular-nums">{sliderVal}%</span>
              </div>
              <input
                type="range"
                min={30}
                max={100}
                step={1}
                value={sliderVal}
                aria-label="Target percentage for next assessment"
                onChange={(e) => handleSliderChange(Number(e.target.value))}
                className="w-full accent-[#032D42] cursor-pointer"
              />
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                <div className="rounded-md bg-surface border border-line p-3">
                  <div className="text-[#4A606D]">Current weighted standing</div>
                  <div className="text-base font-bold text-deep tabular-nums mt-0.5">
                    {runway.current_standing_pct}%
                  </div>
                </div>
                <div className="rounded-md bg-surface border border-line p-3">
                  <div className="text-[#4A606D]">Standing at {sliderVal}% target</div>
                  <div className="text-base font-bold text-deep tabular-nums mt-0.5">
                    {runway.resulting_standing_pct}%
                  </div>
                </div>
                <div className="rounded-md bg-surface border border-line p-3">
                  <div className="text-[#4A606D]">Your usual range</div>
                  <div className="text-base font-bold text-deep tabular-nums mt-0.5">
                    {runway.baseline_band.low_pct}% – {runway.baseline_band.high_pct}%
                  </div>
                </div>
              </div>
            </div>
          )}

          {runway.two_week_plan.length > 0 && (
            <div className="rounded-lg border border-line bg-paper p-4">
              <div className="text-xs font-semibold uppercase tracking-wider text-deep mb-2">
                Two-Week Sequenced Plan (Earliest Deadline, Heaviest Weight Priority)
              </div>
              <div className="space-y-2">
                {runway.two_week_plan.map((step) => (
                  <div
                    key={step.assessment_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-surface border border-line px-3 py-2 text-xs"
                  >
                    <div className="font-medium text-deep">
                      {step.step}. {step.course_name} — {step.title}
                    </div>
                    <div className="text-[#4A606D] tabular-nums">
                      Weight {step.weight_pct}% · Due {step.due_label}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      <section aria-labelledby="load-heading" className="rounded-xl bg-surface border border-line p-6">
        <div className="flex items-center justify-between mb-3">
          <h2 id="load-heading" className="text-base font-semibold text-deep">
            Weekly Assessment Load Index
          </h2>
          <span className="text-xs text-[#4A606D] tabular-nums">
            Personal median: {data.load_index.median_load_pct}% per week
          </span>
        </div>
        <SignalBandChart
          title={data.load_index.chart_meta?.title || "Weekly assessment weight"}
          caption={data.load_index.chart_meta?.caption}
          infoText={data.load_index.chart_meta?.info}
          unitLabel={data.load_index.chart_meta?.unit_label}
          signalName="load_index"
          points={data.load_index.points}
          onsetAt={null}
          height={150}
        />
      </section>

      <section aria-labelledby="courses-heading" className="space-y-4">
        <h2 id="courses-heading" className="text-lg font-semibold text-deep">
          Course Trends Against Your Usual Range
        </h2>
        {data.courses.length === 0 ? (
          <div className="rounded-xl bg-surface border border-line p-6 text-sm text-[#4A606D]">
            No courses synced yet. Connect a data source in Integrations to populate your course trends.
          </div>
        ) : (
          data.courses.map((course) => (
            <div key={course.course_id} className="rounded-xl bg-surface border border-line p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                <div>
                  <div className="text-xs font-semibold text-infoTone">{course.code}</div>
                  <h3 className="text-base font-semibold text-deep">{course.name}</h3>
                </div>
                <span className="text-xs text-[#4A606D]">{course.instructor}</span>
              </div>
              {course.standing && <CourseStandingBar courseName={course.name} standing={course.standing} />}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <SignalBandChart
                  title={course.signals.score_ratio.chart_meta?.title || "Score ratio (%)"}
                  caption={course.signals.score_ratio.chart_meta?.caption}
                  infoText={course.signals.score_ratio.chart_meta?.info}
                  unitLabel={course.signals.score_ratio.chart_meta?.unit_label}
                  signalName="score_ratio"
                  points={course.signals.score_ratio.points}
                  onsetAt={course.signals.score_ratio.onset_at}
                />
                <SignalBandChart
                  title={course.signals.lateness_h.chart_meta?.title || "Submission timing (hours relative to due)"}
                  caption={course.signals.lateness_h.chart_meta?.caption}
                  infoText={course.signals.lateness_h.chart_meta?.info}
                  unitLabel={course.signals.lateness_h.chart_meta?.unit_label}
                  signalName="lateness_h"
                  chartKind="bar"
                  points={course.signals.lateness_h.points}
                  onsetAt={course.signals.lateness_h.onset_at}
                />
                <SignalBandChart
                  title={course.signals.activity_log.chart_meta?.title || "Weekly study activity"}
                  caption={course.signals.activity_log.chart_meta?.caption}
                  infoText={course.signals.activity_log.chart_meta?.info}
                  unitLabel={course.signals.activity_log.chart_meta?.unit_label}
                  signalName="activity_log"
                  points={course.signals.activity_log.points}
                  onsetAt={course.signals.activity_log.onset_at}
                />
                <SignalBandChart
                  title={course.signals.attendance_rate.chart_meta?.title || "Weekly attendance rate (%)"}
                  caption={course.signals.attendance_rate.chart_meta?.caption}
                  infoText={course.signals.attendance_rate.chart_meta?.info}
                  unitLabel={course.signals.attendance_rate.chart_meta?.unit_label}
                  signalName="attendance_rate"
                  points={course.signals.attendance_rate.points}
                  onsetAt={course.signals.attendance_rate.onset_at}
                />
              </div>
            </div>
          ))
        )}
      </section>
    </div>
  );
}
