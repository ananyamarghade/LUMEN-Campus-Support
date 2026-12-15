import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AlertCircle, CheckCircle2, Link2, RefreshCw, RotateCcw, Trash2, Upload } from "lucide-react";
import { api } from "../api";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { PageSkeleton } from "../components/Skeletons";
import { StatusBadge } from "../components/StatusBadge";
import type { IntegrationsPayload, UiConfigPayload } from "../types";

interface IntegrationsPageProps {
  refreshSignal: number;
  liveSyncBanner: string;
}

export function IntegrationsPage({ refreshSignal, liveSyncBanner }: IntegrationsPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState<IntegrationsPayload | null>(null);
  const [allScopes, setAllScopes] = useState<{ id: string; label: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState("");
  const [selectedProvider, setSelectedProvider] = useState<string>("campus_lms");
  const [selectedScopes, setSelectedScopes] = useState<string[]>([]);
  const [baseUrl, setBaseUrl] = useState<string>("");
  const [tokenInput, setTokenInput] = useState<string>("");
  const [csvText, setCsvText] = useState<string>(
    "event_type,record_id,course_id,assessment_id,score,max_score,graded_at"
  );
  const [statusMessage, setStatusMessage] = useState<string>("");
  const [busy, setBusy] = useState(false);

  const loadIntegrations = useCallback(async () => {
    setErrorText("");
    try {
      const [res, cfg]: [IntegrationsPayload, UiConfigPayload] = await Promise.all([
        api.getIntegrations(),
        api.getUiConfig(),
      ]);
      setData(res);
      setAllScopes(cfg.integration_scopes);
      setSelectedScopes((prev) => (prev.length > 0 ? prev : cfg.integration_scopes.map((s) => s.id)));
    } catch (err) {
      setErrorText(err instanceof Error ? err.message : "Unable to load connected sources right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    loadIntegrations();
  }, [loadIntegrations, refreshSignal]);

  useEffect(() => {
    const code = searchParams.get("code");
    if (!code) return;
    setBusy(true);
    setStatusMessage("Completing Campus LMS OAuth authorization...");
    api
      .authorizeIntegration("campus_lms", {
        code,
        scopes: selectedScopes,
      })
      .then(async (res) => {
        const created = res.integration as { id?: string } | undefined;
        if (created?.id) {
          const run = await api.syncIntegration(created.id);
          setStatusMessage(
            `Connected and synced: ${run.accepted_count} accepted, ${run.duplicate_count} duplicates, ${run.rejected_count} rejected.`
          );
        }
        setSearchParams({});
        await loadIntegrations();
      })
      .catch((err: Error) => {
        setStatusMessage(`Authorization error: ${err.message}`);
        setSearchParams({});
      })
      .finally(() => setBusy(false));
  }, [searchParams, setSearchParams, selectedScopes, loadIntegrations]);

  const toggleScope = (scopeId: string) => {
    setSelectedScopes((prev) =>
      prev.includes(scopeId) ? prev.filter((s) => s !== scopeId) : [...prev, scopeId]
    );
  };

  const handleConnect = async () => {
    setBusy(true);
    setStatusMessage("");
    try {
      if (selectedProvider === "campus_lms") {
        const res = await api.authorizeIntegration("campus_lms", {
          base_url: `${window.location.origin}/integrations`,
          scopes: selectedScopes,
        });
        if (res.authorize_url) {
          window.location.href = res.authorize_url;
          return;
        }
      } else if (selectedProvider === "csv_upload") {
        const res = await api.authorizeIntegration("csv_upload", {
          scopes: selectedScopes,
          csv_text: csvText,
        });
        setStatusMessage(`CSV import complete (${res.step}).`);
        await loadIntegrations();
      } else {
        const res = await api.authorizeIntegration(selectedProvider, {
          base_url: baseUrl,
          access_token: tokenInput,
          scopes: selectedScopes,
        });
        setStatusMessage(`Source connected (${res.step}).`);
        await loadIntegrations();
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Connection error");
    } finally {
      setBusy(false);
    }
  };

  const handleSync = async (integrationId: string) => {
    setBusy(true);
    try {
      const run = await api.syncIntegration(integrationId);
      setStatusMessage(
        `Sync finished: ${run.fetched_count} fetched, ${run.accepted_count} accepted, ${run.duplicate_count} duplicates, ${run.rejected_count} rejected.`
      );
      await loadIntegrations();
    } finally {
      setBusy(false);
    }
  };

  const handleReplay = async (integrationId: string) => {
    setBusy(true);
    try {
      await api.replayDeadLetters(integrationId);
      setStatusMessage("Dead-letter queue replayed.");
      await loadIntegrations();
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnect = async (integrationId: string) => {
    setBusy(true);
    try {
      await api.disconnectIntegration(integrationId);
      setStatusMessage("Source disconnected and its imported records deleted.");
      await loadIntegrations();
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
        title="Unable to load integrations"
        message={errorText || "Verify LUMEN backend services are running and retry."}
        onRetry={loadIntegrations}
        actionTo="/"
        actionLabel="Return to Home"
      />
    );
  }

  const activeMapping = data.mappings.find((m) => m.provider === selectedProvider);

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
          Connected Platforms and Privacy Controls
        </p>
        <h1 className="text-2xl font-bold text-deep">Integrations</h1>
      </header>

      {(statusMessage || liveSyncBanner) && (
        <div
          role="status"
          className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-4 py-3 text-xs font-medium text-deep flex items-center gap-2"
        >
          <CheckCircle2 className="w-4 h-4 text-infoTone shrink-0" aria-hidden="true" />
          <span>{liveSyncBanner || statusMessage}</span>
        </div>
      )}

      <section aria-labelledby="connected-sources-heading" className="space-y-4">
        <h2 id="connected-sources-heading" className="text-base font-semibold text-deep">
          Connected Sources
        </h2>
        {data.integrations.length === 0 ? (
          <div className="rounded-xl bg-surface border border-line p-6 text-sm text-[#4A606D]">
            No data sources are currently connected. Use the Connect flow below to authorize Campus LMS or import a CSV export.
          </div>
        ) : (
          data.integrations.map((src) => (
            <div key={src.id} className="rounded-xl bg-surface border border-line p-5 space-y-4 min-w-0">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <h3 className="text-base font-semibold text-deep">{src.display_name}</h3>
                    <StatusBadge tone="green" label={src.status} iconKind="check" />
                  </div>
                  <div className="text-xs text-[#4A606D] mt-1 break-words">
                    Provider: {src.provider} · Scopes: {src.scopes.join(", ")}
                  </div>
                  <div className="text-xs text-[#4A606D] mt-0.5">
                    Last sync: {src.last_synced_at ? new Date(src.last_synced_at).toLocaleString() : "Never"}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {src.provider !== "csv_upload" && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleSync(src.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-deep text-white text-xs font-medium"
                    >
                      <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Sync now</span>
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleDisconnect(src.id)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-line bg-paper text-ink text-xs font-medium hover:bg-white"
                  >
                    <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Disconnect and delete data</span>
                  </button>
                </div>
              </div>

              {src.runs.length > 0 && (
                <div className="overflow-x-auto">
                  <div className="text-xs font-semibold text-deep mb-1.5">Recent Sync Runs</div>
                  <table className="w-full text-left border-collapse text-xs tabular-nums">
                    <thead>
                      <tr className="border-b border-line text-[#4A606D]">
                        <th className="py-1.5 pr-3">Trigger</th>
                        <th className="py-1.5 pr-3">Status</th>
                        <th className="py-1.5 pr-3">Fetched</th>
                        <th className="py-1.5 pr-3">Accepted</th>
                        <th className="py-1.5 pr-3">Duplicates</th>
                        <th className="py-1.5 pr-3">Rejected</th>
                        <th className="py-1.5">Time</th>
                      </tr>
                    </thead>
                    <tbody>
                      {src.runs.slice(0, 5).map((r) => (
                        <tr key={r.id} className="border-b border-line/60">
                          <td className="py-1.5 pr-3">{r.trigger_type}</td>
                          <td className="py-1.5 pr-3">{r.status}</td>
                          <td className="py-1.5 pr-3">{r.fetched_count}</td>
                          <td className="py-1.5 pr-3">{r.accepted_count}</td>
                          <td className="py-1.5 pr-3">{r.duplicate_count}</td>
                          <td className="py-1.5 pr-3">{r.rejected_count}</td>
                          <td className="py-1.5">{new Date(r.started_at).toLocaleTimeString()}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {src.dead_letters.length > 0 && (
                <div className="rounded-lg border border-[#F0D39A] bg-[#FEF6E6] p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-deep">
                      <AlertCircle className="w-4 h-4 text-amberTone" aria-hidden="true" />
                      <span>Dead-Letter Records ({src.dead_letters.filter((d) => !d.replayed).length} pending)</span>
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleReplay(src.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-surface border border-line text-xs font-medium text-deep"
                    >
                      <RotateCcw className="w-3 h-3" aria-hidden="true" />
                      <span>Replay Dead Letters</span>
                    </button>
                  </div>
                  <div className="space-y-1 text-xs">
                    {src.dead_letters.slice(0, 5).map((dl) => (
                      <div key={dl.id} className="flex items-center justify-between gap-2 text-ink">
                        <span>
                          {dl.event_type} — reason: {dl.failure_reason}
                        </span>
                        <span className="text-[#4A606D]">{dl.replayed ? "Replayed" : "Pending"}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))
        )}
      </section>

      <section aria-labelledby="connect-source-heading" className="rounded-xl bg-surface border border-line p-6 space-y-5">
        <div className="flex items-center gap-2">
          <Link2 className="w-4 h-4 text-infoTone" aria-hidden="true" />
          <h2 id="connect-source-heading" className="text-base font-semibold text-deep">
            Connect a New Source
          </h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          {data.mappings.map((m) => (
            <button
              key={m.provider}
              type="button"
              onClick={() => setSelectedProvider(m.provider)}
              className={`text-left rounded-lg border p-3 text-xs transition ${
                selectedProvider === m.provider
                  ? "border-deep bg-deep text-white"
                  : "border-line bg-paper text-deep hover:bg-white"
              }`}
            >
              <div className="font-semibold">{m.display_name}</div>
              <div className={selectedProvider === m.provider ? "text-white/80 mt-0.5" : "text-[#4A606D] mt-0.5"}>
                Auth: {m.auth_mode}
              </div>
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="space-y-4 min-w-0">
            <div>
              <div className="text-xs font-semibold text-deep mb-2">1. Consent Scopes (Data Minimisation)</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {allScopes.map((sc) => {
                  const allowedByProvider = activeMapping ? activeMapping.scopes.includes(sc.id) : true;
                  return (
                    <label
                      key={sc.id}
                      className={`flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-xs ${
                        allowedByProvider ? "bg-paper text-deep" : "bg-paper/50 text-[#4A606D] opacity-60"
                      }`}
                    >
                      <input
                        type="checkbox"
                        disabled={!allowedByProvider}
                        checked={selectedScopes.includes(sc.id) && allowedByProvider}
                        onChange={() => toggleScope(sc.id)}
                        className="accent-[#032D42]"
                      />
                      <span>{sc.label}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            {(selectedProvider === "canvas_rest" || selectedProvider === "moodle_ws") && (
              <div className="space-y-3">
                <div>
                  <label htmlFor="provider-url" className="block text-xs font-semibold text-deep mb-1">
                    Platform Base URL
                  </label>
                  <input
                    id="provider-url"
                    type="url"
                    placeholder="https://lms.university.edu"
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-deep"
                  />
                </div>
                <div>
                  <label htmlFor="provider-tok" className="block text-xs font-semibold text-deep mb-1">
                    API Access Token
                  </label>
                  <input
                    id="provider-tok"
                    type="password"
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm text-deep"
                  />
                </div>
              </div>
            )}

            {selectedProvider === "csv_upload" && (
              <div className="space-y-2">
                <label htmlFor="csv-input" className="block text-xs font-semibold text-deep">
                  CSV Payload or File Upload
                </label>
                <input
                  type="file"
                  accept=".csv,text/csv"
                  aria-label="Upload CSV file"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (!file) return;
                    file.text().then((txt) => setCsvText(txt));
                  }}
                  className="block text-xs text-ink"
                />
                <textarea
                  id="csv-input"
                  rows={5}
                  value={csvText}
                  onChange={(e) => setCsvText(e.target.value)}
                  className="w-full rounded-lg border border-line bg-paper p-2.5 font-mono text-xs text-deep"
                />
              </div>
            )}

            <button
              type="button"
              disabled={busy}
              onClick={handleConnect}
              data-primary-action="true"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-deep text-white text-xs font-semibold"
            >
              {selectedProvider === "csv_upload" ? (
                <Upload className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <Link2 className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              <span>
                {selectedProvider === "campus_lms"
                  ? "Authorize via Campus LMS Consent Screen"
                  : selectedProvider === "csv_upload"
                    ? "Import CSV Using Mapping"
                    : "Save Connection"}
              </span>
            </button>
          </div>

          <div className="rounded-lg border border-line bg-paper p-4 space-y-2 min-w-0">
            <div className="text-xs font-semibold uppercase tracking-wider text-[#4A606D]">
              2. Field Mapping Preview (Applied Before First Sync)
            </div>
            {activeMapping && (
              <div
                tabIndex={0}
                aria-label="Field mapping preview"
                className="space-y-2 max-h-72 overflow-y-auto pr-1 text-xs focus:outline-none focus:ring-2 focus:ring-deep rounded"
              >
                {Object.entries(activeMapping.mappings).map(([eventType, spec]) => (
                  <div key={eventType} className="rounded-md bg-surface border border-line p-2.5">
                    <div className="font-semibold text-deep">{eventType}</div>
                    <div className="text-[11px] text-infoTone mb-1">Source: {spec.source_endpoint}</div>
                    <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-[11px]">
                      {Object.entries(spec.fields).map(([canonicalKey, sourceKey]) => (
                        <div key={canonicalKey} className="truncate">
                          <span className="font-medium text-deep">{canonicalKey}</span> ←{" "}
                          <span className="text-[#4A606D]">{sourceKey}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
