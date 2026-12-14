import { Link } from "react-router-dom";
import { LifeBuoy } from "lucide-react";

interface SafetyLinkProps {
  compact?: boolean;
}

export function SafetyLink({ compact = false }: SafetyLinkProps) {
  return (
    <Link
      to="/support-now"
      className={`inline-flex items-center gap-1.5 rounded-lg border border-[#F0D39A] bg-[#FEF6E6] font-semibold text-deep hover:bg-[#FDF0D5] transition ${
        compact ? "px-2.5 py-1.5 text-[11px]" : "w-full px-3 py-2 text-xs"
      }`}
    >
      <LifeBuoy className="w-3.5 h-3.5 text-amberTone shrink-0" aria-hidden="true" />
      <span>Need to talk to someone now?</span>
    </Link>
  );
}
