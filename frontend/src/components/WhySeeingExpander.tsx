import { useState } from "react";
import { HelpCircle } from "lucide-react";

interface WhySeeingExpanderProps {
  explanation: string;
}

export function WhySeeingExpander({ explanation }: WhySeeingExpanderProps) {
  const [open, setOpen] = useState(false);
  if (!explanation) return null;

  return (
    <div className="pt-1">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex items-center gap-1 text-[11px] font-semibold text-infoTone hover:underline"
      >
        <HelpCircle className="w-3 h-3" aria-hidden="true" />
        <span>Why am I seeing this?</span>
      </button>
      {open && (
        <p className="mt-1.5 rounded-lg border border-line bg-paper px-3 py-2 text-xs text-ink leading-relaxed">
          {explanation}
        </p>
      )}
    </div>
  );
}
