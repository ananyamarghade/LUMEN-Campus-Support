import { useState } from "react";
import { X } from "lucide-react";

interface TourStep {
  step: number;
  title: string;
  body: string;
}

interface FirstRunTourProps {
  open: boolean;
  steps: TourStep[];
  onClose: () => void;
}

export function FirstRunTour({ open, steps, onClose }: FirstRunTourProps) {
  const [idx, setIdx] = useState(0);
  if (!open || steps.length === 0) return null;

  const current = steps[Math.min(idx, steps.length - 1)];
  const isLast = idx >= steps.length - 1;

  return (
    <div
      className="fixed inset-0 z-50 bg-deep/30 flex items-center justify-center p-4 no-print"
      role="dialog"
      aria-modal="true"
      aria-label="Welcome Tour"
    >
      <div className="w-full max-w-md rounded-xl bg-surface border border-line p-6 space-y-4">
        <div className="flex items-center justify-between border-b border-line pb-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-infoTone">
            Step {idx + 1} of {steps.length}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Skip tour"
            className="inline-flex items-center gap-1 text-xs font-medium text-[#4A606D] hover:text-deep"
          >
            <span>Skip tour</span>
            <X className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>

        <div className="space-y-2">
          <h2 className="text-lg font-semibold text-deep">{current.title}</h2>
          <p className="text-sm text-ink leading-relaxed">{current.body}</p>
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-line">
          <button
            type="button"
            disabled={idx === 0}
            onClick={() => setIdx((n) => Math.max(0, n - 1))}
            className="px-3 py-1.5 rounded-lg border border-line bg-paper text-xs font-medium text-ink disabled:opacity-40"
          >
            Back
          </button>
          {isLast ? (
            <button
              type="button"
              onClick={() => {
                setIdx(0);
                onClose();
              }}
              className="px-4 py-2 rounded-lg bg-deep text-white text-xs font-semibold"
            >
              Finish tour
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setIdx((n) => Math.min(steps.length - 1, n + 1))}
              className="px-4 py-2 rounded-lg bg-deep text-white text-xs font-semibold"
            >
              Next
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
