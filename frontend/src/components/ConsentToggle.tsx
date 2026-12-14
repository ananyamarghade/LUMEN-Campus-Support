import { StatusBadge } from "./StatusBadge";

interface ConsentToggleProps {
  scope: string;
  active: boolean;
  description: string;
  busy: boolean;
  onToggle: (scope: string, nextGranted: boolean) => void;
}

export function ConsentToggle({ scope, active, description, busy, onToggle }: ConsentToggleProps) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-paper p-3.5">
      <div className="max-w-xl">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-deep">{scope}</span>
          <StatusBadge
            tone={active ? "green" : "neutral"}
            label={active ? "Active" : "Off"}
            iconKind={active ? "check" : "info"}
          />
        </div>
        <p className="text-xs text-[#4A606D] mt-1">{description}</p>
      </div>
      <button
        type="button"
        disabled={busy}
        onClick={() => onToggle(scope, !active)}
        className={`px-3.5 py-2 rounded-lg text-xs font-semibold border ${
          active
            ? "bg-surface border-line text-ink hover:bg-white"
            : "bg-deep border-deep text-white"
        }`}
      >
        {active ? "Revoke and delete data" : "Grant consent"}
      </button>
    </div>
  );
}
