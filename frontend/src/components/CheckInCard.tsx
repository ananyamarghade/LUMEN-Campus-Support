import { useState } from "react";
import { Link } from "react-router-dom";
import type { AdaptiveFormSpec } from "../types";
import { SourceTag } from "./SourceTag";
import { StatusBadge } from "./StatusBadge";

interface CheckInCardProps {
  adaptiveForm: AdaptiveFormSpec;
  consentActive: boolean;
  scales: Record<string, { label: string; low_label: string; high_label: string; values: number[] }>;
  helpTopicOptions: { key: string; label: string }[];
  savedConfirmationText?: string;
  onSubmit: (payload: {
    stress: number | null;
    overwhelm: number | null;
    connection: number | null;
    routine: number | null;
    financial_strain: number | null;
    help_topic: string | null;
    wants_support: boolean;
    note: string;
  }) => Promise<void>;
}

export function CheckInCard({
  adaptiveForm,
  consentActive,
  scales,
  helpTopicOptions,
  savedConfirmationText,
  onSubmit,
}: CheckInCardProps) {
  const [ratings, setRatings] = useState<Record<string, number | null>>({});
  const [helpTopic, setHelpTopic] = useState<string | null>(null);
  const [wantsSupport, setWantsSupport] = useState(false);
  const [noteText, setNoteText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [savedNotice, setSavedNotice] = useState("");
  const [errorNotice, setErrorNotice] = useState("");

  const handleSave = async () => {
    setSubmitting(true);
    setSavedNotice("");
    setErrorNotice("");
    try {
      await onSubmit({
        stress: ratings.stress ?? null,
        connection: ratings.connection ?? null,
        overwhelm: ratings.overwhelm ?? null,
        routine: ratings.routine ?? null,
        financial_strain: ratings.financial_strain ?? null,
        help_topic: helpTopic,
        wants_support: wantsSupport,
        note: noteText,
      });
      setNoteText("");
      setSavedNotice(savedConfirmationText || "Saved to your personal check-in record.");
    } catch (err) {
      setErrorNotice(err instanceof Error ? err.message : "Unable to save check-in.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section aria-labelledby="checkin-heading" className="rounded-xl bg-surface border border-line p-6 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 id="checkin-heading" className="text-base font-semibold text-deep">
            Weekly Check-In
          </h2>
          <p className="text-xs text-[#4A606D] mt-0.5">
            {adaptiveForm.reason}. Under 60 seconds; every item can be skipped.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge
            tone={consentActive ? "green" : "amber"}
            label={consentActive ? "Check-in consent: Active" : "Check-in consent: Off"}
            iconKind={consentActive ? "check" : "attention"}
          />
          <SourceTag source="Your check-in" />
        </div>
      </div>

      {!consentActive ? (
        <div className="rounded-lg border border-line bg-paper p-4 text-xs text-ink space-y-2">
          <p>Check-in storage consent is turned off. No check-in data is stored while off.</p>
          <Link to="/privacy" className="inline-block font-semibold text-infoTone underline">
            Manage consent in Privacy Centre
          </Link>
        </div>
      ) : (
        <>
          <div className="space-y-3">
            {adaptiveForm.shown_items.map((sigKey) => {
              const meta = scales[sigKey] || {
                label: sigKey.replace("_", " "),
                low_label: "1 (Low)",
                high_label: "5 (High)",
                values: [1, 2, 3, 4, 5],
              };
              const val = ratings[sigKey] ?? null;
              return (
                <fieldset key={sigKey} className="rounded-lg border border-line bg-paper p-3 space-y-2">
                  <legend className="sr-only">{meta.label}</legend>
                  <div className="flex flex-wrap items-center justify-between gap-1 text-xs">
                    <span className="font-semibold text-deep">{meta.label}</span>
                    <span className="text-[#4A606D]">
                      {meta.low_label} to {meta.high_label}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {meta.values.map((n) => (
                      <button
                        key={n}
                        type="button"
                        aria-label={`${meta.label} rating ${n}`}
                        aria-pressed={val === n}
                        onClick={() => setRatings((prev) => ({ ...prev, [sigKey]: n }))}
                        className={`w-8 h-8 rounded-md text-xs font-semibold border transition ${
                          val === n
                            ? "bg-deep text-white border-deep"
                            : "bg-surface text-deep border-line hover:bg-white"
                        }`}
                      >
                        {n}
                      </button>
                    ))}
                    <button
                      type="button"
                      aria-label={`${meta.label} Prefer not to say`}
                      aria-pressed={val === null}
                      onClick={() => setRatings((prev) => ({ ...prev, [sigKey]: null }))}
                      className={`px-2.5 h-8 rounded-md text-[11px] font-medium border ml-auto ${
                        val === null
                          ? "bg-white text-deep border-deep"
                          : "bg-surface text-[#4A606D] border-line"
                      }`}
                    >
                      Prefer not to say
                    </button>
                  </div>
                </fieldset>
              );
            })}
          </div>

          {helpTopicOptions.length > 0 && (
            <fieldset className="rounded-lg border border-line bg-paper p-3 space-y-2">
              <legend className="text-xs font-semibold text-deep">What would help most this week?</legend>
              <div className="flex flex-wrap gap-1.5">
                {helpTopicOptions.map((opt) => {
                  const active = helpTopic === opt.key;
                  return (
                    <button
                      key={opt.key}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setHelpTopic(active ? null : opt.key)}
                      className={`px-2.5 py-1.5 rounded-md text-xs font-medium border transition ${
                        active
                          ? "bg-deep text-white border-deep"
                          : "bg-surface text-deep border-line hover:bg-white"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
                <button
                  type="button"
                  aria-pressed={helpTopic === null}
                  onClick={() => setHelpTopic(null)}
                  className="px-2.5 py-1.5 rounded-md text-[11px] font-medium border border-line bg-surface text-[#4A606D]"
                >
                  Prefer not to say
                </button>
              </div>
            </fieldset>
          )}

          <div>
            <label htmlFor="wb-note" className="block text-xs font-semibold text-deep mb-1">
              Optional private note (encrypted, never scanned)
            </label>
            <input
              id="wb-note"
              type="text"
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder="Write a personal note if you want one for yourself"
              className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-xs text-deep"
            />
          </div>

          <label className="flex items-center gap-2 text-xs text-deep cursor-pointer">
            <input
              type="checkbox"
              checked={wantsSupport}
              onChange={(e) => setWantsSupport(e.target.checked)}
              className="accent-[#032D42]"
            />
            <span>Ask a campus support officer to follow up with me</span>
          </label>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              data-primary-action="true"
              disabled={submitting}
              onClick={handleSave}
              className="px-4 py-2 rounded-lg bg-lumenGreen text-deep text-xs font-semibold"
            >
              Save check-in
            </button>
            <Link to="/privacy" className="text-[11px] text-[#4A606D] underline">
              Consent settings
            </Link>
            {savedNotice && (
              <span className="text-xs text-deep font-medium" role="status" aria-live="polite">
                {savedNotice}
              </span>
            )}
            {errorNotice && (
              <span className="text-xs text-amberTone font-medium" role="alert">
                {errorNotice}
              </span>
            )}
          </div>
        </>
      )}
    </section>
  );
}
