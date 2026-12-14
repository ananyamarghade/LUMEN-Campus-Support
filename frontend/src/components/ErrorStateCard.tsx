import { Link } from "react-router-dom";
import { AlertCircle, RefreshCw } from "lucide-react";

interface ErrorStateCardProps {
  title: string;
  message: string;
  onRetry?: () => void;
  actionTo?: string;
  actionLabel?: string;
}

export function ErrorStateCard({
  title,
  message,
  onRetry,
  actionTo = "/integrations",
  actionLabel = "Check Integrations",
}: ErrorStateCardProps) {
  return (
    <section
      role="alert"
      className="rounded-xl bg-surface border border-line p-6 space-y-3"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="w-4 h-4 text-amberTone shrink-0 mt-0.5" aria-hidden="true" />
        <div className="space-y-1">
          <h1 className="text-base font-semibold text-deep">{title}</h1>
          <p className="text-xs text-[#4A606D] leading-relaxed">{message}</p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 pt-1">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-deep text-white text-xs font-semibold"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Retry</span>
          </button>
        )}
        <Link
          to={actionTo}
          className="px-3.5 py-2 rounded-lg border border-line bg-paper text-xs font-semibold text-deep hover:bg-white"
        >
          {actionLabel}
        </Link>
      </div>
    </section>
  );
}
