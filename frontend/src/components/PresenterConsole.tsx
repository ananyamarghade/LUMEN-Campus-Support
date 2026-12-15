import { useEffect, useState } from "react";
import { ExternalLink, FastForward, RotateCcw, X } from "lucide-react";
import { api, getStudentToken, setCsrfToken, setStudentToken } from "../api";
import type { DemoPersona } from "../types";

interface PresenterConsoleProps {
  open: boolean;
  onClose: () => void;
  onPersonaChanged: () => void;
}

export function PresenterConsole({ open, onClose, onPersonaChanged }: PresenterConsoleProps) {
  const [personas, setPersonas] = useState<DemoPersona[]>([]);
  const [consoleUrl, setConsoleUrl] = useState("");
  const [currentWeek, setCurrentWeek] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusText, setStatusText] = useState("");
  const activeToken = getStudentToken();

  useEffect(() => {
    if (!open) return;
    api
      .getDemoPersonas()
      .then((res) => {
        setPersonas(res.personas);
        if (res.campus_lms_console) setConsoleUrl(res.campus_lms_console);
        if (typeof res.current_week === "number") setCurrentWeek(res.current_week);
      })
      .catch(() => setStatusText("Unable to load personas"));
  }, [open]);

  if (!open) return null;

  const handleSelect = async (studentId: string) => {
    setBusy(true);
    try {
      const res = await api.switchPersona(studentId);
      setStudentToken(res.token);
      if (res.csrf_token) setCsrfToken(res.csrf_token);
      setStatusText(`Active: ${res.student.name}`);
      onPersonaChanged();
    } catch {
      setStatusText("Switch error");
    } finally {
      setBusy(false);
    }
  };

  const handleAdvance = async () => {
    setBusy(true);
    try {
      await api.advanceDemoClock();
      setStatusText("Week advanced");
      onPersonaChanged();
    } catch {
      setStatusText("Clock error");
    } finally {
      setBusy(false);
    }
  };

  const handleReset = async () => {
    setBusy(true);
    try {
      await api.resetDemo();
      setStatusText("Seed restored");
      onPersonaChanged();
    } catch {
      setStatusText("Reset error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-deep/30 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Presenter Console"
    >
      <div className="w-full max-w-lg rounded-xl bg-surface border border-line p-6 space-y-4">
        <div className="flex items-center justify-between border-b border-line pb-3">
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-deep">Presenter Console</h2>
            {currentWeek !== null && (
              <span className="text-xs font-semibold px-2 py-0.5 rounded bg-paper border border-line text-deep tabular-nums">
                Week {currentWeek}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg border border-line text-ink hover:bg-paper"
            aria-label="Close presenter console"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-[#4A606D]">Persona</div>
          <div
            tabIndex={0}
            aria-label="Persona switcher list"
            className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-56 overflow-y-auto pr-1 focus:outline-none focus:ring-2 focus:ring-deep rounded"
          >
            {personas.map((p) => {
              const isSelected = activeToken === p.token;
              return (
                <button
                  key={p.id}
                  type="button"
                  disabled={busy}
                  onClick={() => handleSelect(p.id)}
                  className={`text-left px-3 py-2 rounded-lg border text-xs transition ${
                    isSelected
                      ? "bg-deep text-white border-deep"
                      : "bg-paper text-ink border-line hover:bg-white"
                  }`}
                >
                  <div className="font-semibold">{p.name}</div>
                  <div className={isSelected ? "text-white/80" : "text-[#4A606D]"}>
                    {p.state}
                    {p.primary_pattern ? ` · ${p.primary_pattern}` : ""}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-line">
          <button
            type="button"
            disabled={busy}
            onClick={handleAdvance}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-deep text-white text-xs font-medium"
          >
            <FastForward className="w-3.5 h-3.5" />
            <span>Advance Week</span>
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-line bg-surface text-ink text-xs font-medium hover:bg-paper"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset Seed</span>
          </button>
          {consoleUrl && (
            <a
              href={consoleUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-line bg-paper text-infoTone text-xs font-medium hover:bg-white ml-auto"
            >
              <span>Campus LMS Console</span>
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          )}
        </div>

        {statusText && (
          <div className="text-xs text-[#4A606D]" role="status">
            {statusText}
          </div>
        )}
      </div>
    </div>
  );
}
