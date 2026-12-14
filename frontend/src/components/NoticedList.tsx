import { Link } from "react-router-dom";
import { ArrowRight, HeartHandshake } from "lucide-react";
import type { WellbeingHomePayload } from "../types";
import { SourceTag } from "./SourceTag";
import { StatusBadge } from "./StatusBadge";

interface NoticedListProps {
  wellbeing: WellbeingHomePayload;
  submittingAnswer: boolean;
  onAnswer: (optionKey: string) => void;
}

export function NoticedList({ wellbeing, submittingAnswer, onAnswer }: NoticedListProps) {
  const noticed = wellbeing.what_we_noticed;

  return (
    <section aria-labelledby="noticed-heading" className="rounded-xl bg-surface border border-line p-6 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <HeartHandshake className="w-4 h-4 text-infoTone" aria-hidden="true" />
          <h2 id="noticed-heading" className="text-base font-semibold text-deep">
            What We Noticed
          </h2>
        </div>
        {noticed && <SourceTag source={noticed.source} />}
      </div>

      {!noticed ? (
        <p className="text-sm text-[#4A606D]">
          Save weekly check-ins to view personal baseline trends here.
        </p>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              tone={
                noticed.state === "NO_CHANGE"
                  ? "green"
                  : noticed.state === "MULTIPLE_PERSISTENT"
                    ? "amber"
                    : "blue"
              }
              label={
                noticed.trend_status === "RECOVERING"
                  ? "Recovering trend"
                  : noticed.state === "NO_CHANGE"
                    ? "Steady baseline"
                    : `${noticed.state} · ${noticed.strength_label}`
              }
              iconKind={noticed.state === "NO_CHANGE" ? "check" : "attention"}
            />
          </div>

          <p className="text-sm font-medium text-deep">{noticed.summary}</p>

          {noticed.statements.length > 0 && (
            <ul className="space-y-1.5 text-xs text-ink list-disc pl-4">
              {noticed.statements.map((st, idx) => (
                <li key={idx}>{st}</li>
              ))}
            </ul>
          )}

          {noticed.context_link && (
            <div className="rounded-lg border border-line bg-paper px-3 py-2 text-xs font-medium text-deep">
              {noticed.context_link}
            </div>
          )}

          {noticed.watching_notes.map((wn, idx) => (
            <div key={idx} className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-3 py-2 text-xs text-deep">
              {wn}
            </div>
          ))}

          {wellbeing.clarifying_question && (
            <div className="rounded-lg border border-line bg-paper p-3.5 space-y-2.5">
              <div className="text-xs font-semibold text-deep">{wellbeing.clarifying_question.prompt}</div>
              <div className="flex flex-wrap gap-1.5">
                {wellbeing.clarifying_question.options.map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    disabled={submittingAnswer}
                    onClick={() => onAnswer(opt.key)}
                    className={`px-2.5 py-1.5 rounded-md border text-[11px] font-medium ${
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
            <div className="rounded-lg border border-line bg-paper px-3 py-2 text-xs text-deep">
              {wellbeing.routed_suggestion.label}
            </div>
          )}

          <div className="pt-2 border-t border-line flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[#4A606D]">What you can do</span>
            <Link
              to="/action-plan"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-deep text-white text-xs font-medium"
            >
              <span>Requests & Campus Support</span>
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          </div>
        </div>
      )}
    </section>
  );
}
