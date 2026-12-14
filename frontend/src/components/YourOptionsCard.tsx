import { useState } from "react";
import { Clock, Send } from "lucide-react";
import type { YourOptionDesk } from "../types";
import { StatusBadge } from "./StatusBadge";
import { WhySeeingExpander } from "./WhySeeingExpander";

interface YourOptionsCardProps {
  options: YourOptionDesk[];
  capsuleSectionDefs: { key: string; label: string; default_checked: boolean }[];
  onSubmitBatch: (payload: {
    departments: string[];
    attach_capsule: boolean;
    capsule_sections: string[];
    detail: string;
  }) => Promise<void>;
}

export function YourOptionsCard({ options, capsuleSectionDefs, onSubmitBatch }: YourOptionsCardProps) {
  const [selectedDesks, setSelectedDesks] = useState<string[]>(() => options.map((o) => o.department));
  const [attachCapsule, setAttachCapsule] = useState(true);
  const [sections, setSections] = useState<string[]>(() =>
    capsuleSectionDefs.filter((s) => s.default_checked).map((s) => s.key)
  );
  const [detail, setDetail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState("");

  if (options.length === 0) return null;

  const toggleDesk = (dept: string) => {
    setSelectedDesks((prev) => (prev.includes(dept) ? prev.filter((d) => d !== dept) : [...prev, dept]));
  };

  const toggleSection = (key: string) => {
    setSections((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));
  };

  const handleRequest = async () => {
    if (selectedDesks.length === 0) return;
    setSubmitting(true);
    setNotice("");
    try {
      await onSubmitBatch({
        departments: selectedDesks,
        attach_capsule: attachCapsule,
        capsule_sections: attachCapsule ? sections : [],
        detail,
      });
      setDetail("");
      setNotice(
        `Sent ${selectedDesks.length} desk request(s) (${selectedDesks.join(", ")})${
          attachCapsule ? " with one shared Context Capsule." : "."
        }`
      );
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Unable to send request right now.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section aria-labelledby="your-options-heading" className="rounded-xl bg-surface border border-line p-6 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line pb-3">
        <div>
          <h2 id="your-options-heading" className="text-base font-semibold text-deep">
            Your options
          </h2>
          <p className="text-xs text-[#4A606D] mt-0.5">
            Suggestions only. Choose the desks you want to reach and confirm what context goes with your request.
          </p>
        </div>
        <StatusBadge tone="neutral" label="Your choice" iconKind="info" />
      </div>

      {notice && (
        <div role="status" className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-3.5 py-2 text-xs text-deep">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {options.map((opt) => {
          const checked = selectedDesks.includes(opt.department);
          return (
            <div key={opt.id} className="rounded-lg border border-line bg-paper p-4 space-y-2 flex flex-col justify-between">
              <div className="space-y-1.5">
                <label className="flex items-start gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleDesk(opt.department)}
                    className="mt-0.5 accent-[#032D42]"
                  />
                  <div>
                    <div className="text-sm font-semibold text-deep">{opt.department}</div>
                    <div className="text-[11px] text-[#4A606D]">{opt.name}</div>
                  </div>
                </label>
                <p className="text-xs text-ink">{opt.purpose}</p>
                <div className="flex items-center gap-1.5 text-[11px] text-[#4A606D]">
                  <Clock className="w-3 h-3" aria-hidden="true" />
                  <span>{opt.hours}</span>
                </div>
                <StatusBadge
                  tone={opt.open_now ? "green" : "neutral"}
                  label={opt.open_now ? "Open now" : "Outside hours"}
                  iconKind={opt.open_now ? "check" : "info"}
                />
              </div>
              <WhySeeingExpander explanation={opt.why_seeing_this} />
            </div>
          );
        })}
      </div>

      <div className="rounded-lg border border-line bg-paper p-3.5 space-y-2.5 text-xs">
        <label className="flex items-center gap-2 font-medium text-deep cursor-pointer">
          <input
            type="checkbox"
            checked={attachCapsule}
            onChange={(e) => setAttachCapsule(e.target.checked)}
            className="accent-[#032D42]"
          />
          <span>Attach one Context Capsule to all selected requests</span>
        </label>
        {attachCapsule && (
          <div className="flex flex-wrap gap-2">
            {capsuleSectionDefs.map((sec) => (
              <label key={sec.key} className="inline-flex items-center gap-1.5 text-[11px] text-deep">
                <input
                  type="checkbox"
                  checked={sections.includes(sec.key)}
                  onChange={() => toggleSection(sec.key)}
                  className="accent-[#032D42]"
                />
                <span>{sec.label}</span>
              </label>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={detail}
            onChange={(e) => setDetail(e.target.value)}
            placeholder="Optional short note on what you would like help with"
            className="flex-1 min-w-[200px] rounded-lg border border-line bg-surface px-3 py-1.5 text-xs text-deep"
          />
          <button
            type="button"
            disabled={submitting || selectedDesks.length === 0 || (attachCapsule && sections.length === 0)}
            onClick={handleRequest}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-line bg-surface text-deep text-xs font-semibold hover:bg-white disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Request selected desk(s)</span>
          </button>
        </div>
      </div>
    </section>
  );
}
