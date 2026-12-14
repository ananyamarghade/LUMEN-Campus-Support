import { useCallback, useEffect, useState } from "react";
import { Download, Lock, ShieldCheck, Trash2 } from "lucide-react";
import { api } from "../api";
import { ConsentToggle } from "../components/ConsentToggle";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { PageSkeleton } from "../components/Skeletons";
import type { PrivacyOverviewPayload } from "../types";

interface PrivacyCentrePageProps {
  refreshSignal: number;
}

export function PrivacyCentrePage({ refreshSignal }: PrivacyCentrePageProps) {
  const [data, setData] = useState<PrivacyOverviewPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const loadPrivacy = useCallback(async () => {
    setErrorText("");
    try {
      const res = await api.getPrivacyOverview();
      setData(res);
    } catch (err) {
      setErrorText(
        err instanceof Error
          ? err.message
          : "No wellbeing privacy profile found for this student account yet."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    loadPrivacy();
  }, [loadPrivacy, refreshSignal]);

  const handleToggleConsent = async (scope: string, nextGranted: boolean) => {
    setBusy(true);
    setMessage("");
    try {
      await api.patchConsent(scope, nextGranted);
      setMessage(
        nextGranted
          ? `Consent granted for ${scope}.`
          : `Consent revoked for ${scope} and associated records removed.`
      );
      await loadPrivacy();
    } finally {
      setBusy(false);
    }
  };

  const handleToggleFinancial = async (enabled: boolean) => {
    setBusy(true);
    try {
      await api.patchPrivacySettings(enabled);
      await loadPrivacy();
    } finally {
      setBusy(false);
    }
  };

  const handleExport = async () => {
    setBusy(true);
    try {
      const exported = await api.exportPrivacyData();
      const blob = new Blob([JSON.stringify(exported, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "lumen-wellbeing-export.json";
      a.click();
      URL.revokeObjectURL(url);
      setMessage("Exported your wellbeing records as JSON.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteAll = async () => {
    setBusy(true);
    try {
      await api.deletePrivacyData();
      setMessage("Deleted your wellbeing check-ins, summaries, and support request records.");
      await loadPrivacy();
    } finally {
      setBusy(false);
    }
  };

  if (loading && !data) {
    return <PageSkeleton />;
  }

  if (!data) {
    return (
      <ErrorStateCard
        title="Unable to load Privacy Centre"
        message={errorText || "Check your student token or wellbeing consent status and retry."}
        onRetry={loadPrivacy}
        actionTo="/"
        actionLabel="Return to Home"
      />
    );
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
          Consent, Retention, and Data Controls
        </p>
        <h1 className="text-2xl font-bold text-deep">Privacy Centre</h1>
      </header>

      {message && (
        <div role="status" className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-4 py-2.5 text-xs text-deep">
          {message}
        </div>
      )}

      <section aria-labelledby="consents-heading" className="rounded-xl bg-surface border border-line p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-lumenGreen" aria-hidden="true" />
            <h2 id="consents-heading" className="text-base font-semibold text-deep">
              Consent Scopes
            </h2>
          </div>
          <span className="text-xs text-[#4A606D]">Revoking a scope deletes that scope&apos;s data</span>
        </div>

        <div className="space-y-2.5">
          {data.consents.map((c) => (
            <ConsentToggle
              key={c.scope}
              scope={c.scope}
              active={c.active}
              description={c.description}
              busy={busy}
              onToggle={handleToggleConsent}
            />
          ))}
        </div>

        <div className="pt-3 border-t border-line flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-deep">Optional financial strain check-in item</div>
            <p className="text-xs text-[#4A606D]">
              Off by default. Turn on only if you want financial strain included in expanded check-ins.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => handleToggleFinancial(!data.financial_strain_enabled)}
            className="px-3.5 py-2 rounded-lg border border-line bg-paper text-xs font-semibold text-deep hover:bg-white"
          >
            {data.financial_strain_enabled ? "Turn off" : "Enable optional item"}
          </button>
        </div>
      </section>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <section aria-labelledby="stored-heading" className="rounded-xl bg-surface border border-line p-6 space-y-3">
          <div className="flex items-center gap-2">
            <Lock className="w-4 h-4 text-infoTone" aria-hidden="true" />
            <h2 id="stored-heading" className="text-base font-semibold text-deep">
              What Is Stored
            </h2>
          </div>
          <p className="text-xs text-[#4A606D]">
            Records in wellbeing.db are retained for {data.retention_days} days and notes are encrypted at rest.
          </p>
          <dl className="grid grid-cols-2 gap-2 text-xs">
            {Object.entries(data.stored_counts).map(([k, v]) => (
              <div key={k} className="rounded-lg border border-line bg-paper p-3">
                <dt className="text-[#4A606D]">{k.replace(/_/g, " ")}</dt>
                <dd className="text-base font-bold text-deep tabular-nums mt-0.5">{v}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section aria-labelledby="visibility-heading" className="rounded-xl bg-surface border border-line p-6 space-y-3">
          <h2 id="visibility-heading" className="text-base font-semibold text-deep">
            Who Can See What
          </h2>
          <div className="space-y-2">
            {data.who_can_see_what.map((item) => (
              <div key={item.role} className="rounded-lg border border-line bg-paper p-3 text-xs">
                <div className="font-semibold text-deep">{item.role}</div>
                <p className="text-[#4A606D] mt-0.5">{item.access}</p>
              </div>
            ))}
          </div>
        </section>
      </div>

      <section className="rounded-xl bg-surface border border-line p-6 flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-[#4A606D]">
          Download a complete JSON copy of your wellbeing data or delete your stored records immediately.
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={handleExport}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-deep text-white text-xs font-semibold"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Export my data</span>
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleDeleteAll}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-line bg-paper text-ink text-xs font-semibold hover:bg-white"
          >
            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Delete my data</span>
          </button>
        </div>
      </section>
    </div>
  );
}
