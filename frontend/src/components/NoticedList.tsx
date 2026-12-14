import { Link } from "react-router-dom";
import type { WellbeingHomePayload } from "../types";
import { SourceTag } from "./SourceTag";
import { StatusBadge } from "./StatusBadge";
import { WhySeeingExpander } from "./WhySeeingExpander";

interface NoticedListProps {
  wellbeing: WellbeingHomePayload;
  submittingAnswer: boolean;
  onAnswer: (optionKey: string) => void;
}

export function NoticedList({ wellbeing, submittingAnswer, onAnswer }: NoticedListProps) {
  const noticed = wellbeing.what_we_noticed;
  const reviews = wellbeing.officer_reviews || [];

  if (!noticed) {
    return (
      <section aria-labelledby="noticed-heading" className="rounded-xl bg-surface border border-line p-6 space-y-2">
        <h2 id="noticed-heading" className="text-base font-semibold text-deep">
          What we noticed
        </h2>
        <p className="text-sm text-[#4A606D]">
          Save weekly check-ins to view personal trend summaries against your usual range.
        </p>
      </section>
    );
  }

  const isQuiet = noticed.state === "NO_CHANGE" || noticed.state === "INSUFFICIENT_EVIDENCE";
  const badgeTone =
    noticed.state === "NO_CHANGE"
      ? noticed.trend_status === "RECOVERING"
        ? "green"
        : "neutral"
      : noticed.state === "INSUFFICIENT_EVIDENCE"
        ? "neutral"
        : "amber";

  const statusLabel =
    noticed.state === "MULTIPLE_PERSISTENT"
      ? `Multiple changes · ${noticed.strength_label}`
      : noticed.state === "EMERGING"
        ? `Emerging change · ${noticed.strength_label}`
        : noticed.state === "INSUFFICIENT_EVIDENCE"
          ? "Collecting early records"
          : noticed.trend_status === "RECOVERING"
            ? "Moving back toward usual range"
            : "Steady usual range";

  const whyNoticed =
    noticed.statements.length > 0
      ? `${noticed.statements[0]} Compared only against your own previous weeks, never against other students.`
      : "Compared only against your own earlier entries. Missing check-ins are left blank and never treated as a drop.";

  return (
    <section aria-labelledby="noticed-heading" className="rounded-xl bg-surface border border-line p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="noticed-heading" className="text-base font-semibold text-deep">
          What we noticed
        </h2>
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge tone={badgeTone} label={statusLabel} iconKind={isQuiet ? "check" : "attention"} />
          <SourceTag source={noticed.source} />
        </div>
      </div>

      {reviews.map((rv) => (
        <div key={rv.id} className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-3.5 py-2 text-xs font-medium text-deep">
          {rv.notice}
          {rv.target_desk ? ` Routed to ${rv.target_desk}${rv.case_number ? ` (${rv.case_number})` : ""}.` : ""}
        </div>
      ))}

      <p className="text-sm font-medium text-deep leading-relaxed">{noticed.summary}</p>
      <WhySeeingExpander explanation={whyNoticed} />

      {noticed.statements.length > 0 && (
        <ul className="space-y-1.5 text-xs text-ink">
          {noticed.statements.map((stmt, idx) => (
            <li key={idx} className="rounded-lg border border-line bg-paper px-3 py-2">
              {stmt}
            </li>
          ))}
        </ul>
      )}

      {noticed.academic_context && (
        <div className="rounded-lg border border-line bg-paper px-3 py-2 text-xs text-ink">
          <span className="font-semibold text-deep">Coursework context: </span>
          {noticed.academic_context}
        </div>
      )}

      {noticed.context_link && (
        <div className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-3 py-2 text-xs text-deep">
          {noticed.context_link}
        </div>
      )}

      {noticed.watching_notes.map((w, idx) => (
        <div key={idx} className="rounded-lg border border-line bg-paper px-3 py-2 text-xs text-[#4A606D]">
          {w}
        </div>
      ))}

      {wellbeing.clarifying_question && (
        <div className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] p-3.5 space-y-2">
          <div className="text-xs font-semibold text-deep">{wellbeing.clarifying_question.prompt}</div>
          <div className="flex flex-wrap gap-1.5">
            {wellbeing.clarifying_question.options.map((opt) => (
              <button
                key={opt.key}
                type="button"
                disabled={submittingAnswer}
                onClick={() => onAnswer(opt.key)}
                className={`px-2.5 py-1.5 rounded-lg text-xs font-medium border ${
                  wellbeing.clarifying_question?.selected_option === opt.key
                    ? "bg-deep text-white border-deep"
                    : "bg-surface text-deep border-line hover:bg-white"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {wellbeing.routed_suggestion && (
        <div className="rounded-lg border border-line bg-paper px-3 py-2 text-xs text-deep space-y-1">
          <div>{wellbeing.routed_suggestion.label}</div>
          <WhySeeingExpander
            explanation={`Based on your answer about what changed recently. You can choose whether to contact ${wellbeing.routed_suggestion.department} in What you can do.`}
          />
        </div>
      )}

      <div className="pt-1 flex items-center justify-between text-xs">
        <Link to="/action-plan" className="font-semibold text-infoTone hover:underline">
          What you can do
        </Link>
        {noticed.trend_status === "RECOVERING" && (
          <StatusBadge tone="green" label="Recovering trend" iconKind="check" />
        )}
      </div>
    </section>
  );
}
