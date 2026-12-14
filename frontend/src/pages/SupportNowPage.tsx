import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Clock, PhoneCall, ShieldAlert } from "lucide-react";
import { api, getStudentToken } from "../api";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { PageSkeleton } from "../components/Skeletons";
import { StatusBadge } from "../components/StatusBadge";
import type { HelplinesPayload, UrgentCreateResponse, UrgentRequestRecord } from "../types";

export function SupportNowPage() {
  const [data, setData] = useState<HelplinesPayload | null>(null);
  const [urgentList, setUrgentList] = useState<UrgentRequestRecord[]>([]);
  const [createdUrgent, setCreatedUrgent] = useState<UrgentCreateResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [submittingUrgent, setSubmittingUrgent] = useState(false);
  const [errorText, setErrorText] = useState("");
  const [urgentMessage, setUrgentMessage] = useState("");

  const loadHelplines = useCallback(async () => {
    setErrorText("");
    setLoading(true);
    try {
      const [res, urgRes] = await Promise.all([
        api.getHelplines(),
        api.listUrgentRequests().catch(() => ({ urgent_requests: [] })),
      ]);
      setData(res);
      setUrgentList(urgRes.urgent_requests);
    } catch (err) {
      setErrorText(err instanceof Error ? err.message : "Unable to load campus emergency contacts.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHelplines();
  }, [loadHelplines]);

  const handleUrgentHelp = async () => {
    setSubmittingUrgent(true);
    setUrgentMessage("");
    try {
      const res = await api.createUrgentRequest();
      setCreatedUrgent(res);
      setUrgentMessage("Urgent request logged with the on-call responder desk. Follow the immediate steps below right away.");
      const listRes = await api.listUrgentRequests().catch(() => ({ urgent_requests: [] }));
      setUrgentList(listRes.urgent_requests);
    } catch (err) {
      setUrgentMessage(
        err instanceof Error
          ? err.message
          : "Sign in as a student to send a campus urgent request, or call the emergency contacts below right away."
      );
    } finally {
      setSubmittingUrgent(false);
    }
  };

  if (loading && !data) {
    return <PageSkeleton />;
  }

  if (!data) {
    return (
      <ErrorStateCard
        title="Unable to load emergency support contacts"
        message={errorText || "If you need immediate help, contact local emergency services or campus security."}
        onRetry={loadHelplines}
        actionTo="/"
        actionLabel="Return to Home"
      />
    );
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
            Immediate Support Options
          </p>
          <h1 className="text-2xl font-bold text-deep">Need to talk to someone now?</h1>
        </div>
        {getStudentToken() !== null && (
          <button
            type="button"
            disabled={submittingUrgent}
            onClick={handleUrgentHelp}
            data-primary-action="true"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-deep text-white text-sm font-semibold hover:opacity-95"
          >
            <ShieldAlert className="w-4 h-4" aria-hidden="true" />
            <span>{submittingUrgent ? "Sending urgent request..." : "I need urgent help now"}</span>
          </button>
        )}
      </header>

      <section className="rounded-xl bg-[#FEF6E6] border border-[#F0D39A] p-5 flex items-start gap-3">
        <AlertCircle className="w-5 h-5 text-amberTone shrink-0 mt-0.5" aria-hidden="true" />
        <div className="text-sm text-deep">
          <p className="font-semibold">{createdUrgent?.not_monitored_notice || data.notice}</p>
          <p className="text-xs text-ink/85 mt-1">
            LUMEN notices changes against your personal range and is not a clinical service.
          </p>
        </div>
      </section>

      {urgentMessage && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-4 py-3 text-xs font-medium text-deep flex items-center gap-2"
        >
          <CheckCircle2 className="w-4 h-4 text-infoTone shrink-0" aria-hidden="true" />
          <span>{urgentMessage}</span>
        </div>
      )}

      {urgentList.length > 0 && (
        <section aria-labelledby="urgent-status-heading" className="rounded-xl bg-surface border border-line p-5 space-y-3">
          <h2 id="urgent-status-heading" className="text-base font-semibold text-deep">
            On-Call Desk Acknowledgement Status
          </h2>
          <div className="space-y-2">
            {urgentList.map((u) => (
              <div
                key={u.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-paper px-4 py-3 text-xs"
              >
                <div>
                  <div className="font-semibold text-deep">Urgent request #{u.id}</div>
                  <div className="text-[#4A606D] mt-0.5">
                    Sent {new Date(u.created_at).toLocaleString()}
                  </div>
                </div>
                <StatusBadge
                  tone={u.acknowledged_at ? "green" : "amber"}
                  label={u.acknowledgement_label}
                  iconKind={u.acknowledged_at ? "check" : "attention"}
                />
              </div>
            ))}
          </div>
        </section>
      )}

      <section aria-labelledby="steps-heading" className="rounded-xl bg-surface border border-line p-6 space-y-3">
        <h2 id="steps-heading" className="text-base font-semibold text-deep">
          Immediate Steps
        </h2>
        <ol className="list-decimal pl-5 space-y-2 text-sm text-ink">
          {(createdUrgent?.emergency_steps || data.emergency_steps).map((step: string, idx: number) => (
            <li key={idx}>{step}</li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="helplines-heading" className="space-y-3">
        <h2 id="helplines-heading" className="text-base font-semibold text-deep">
          Support Lines and Campus Duty Contacts
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.helplines.map((h) => (
            <article key={h.id} className="rounded-xl bg-surface border border-line p-5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-base font-semibold text-deep">{h.name}</h3>
                <span className="inline-flex items-center gap-1 text-xs text-[#4A606D]">
                  <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{h.availability}</span>
                </span>
              </div>
              <p className="text-xs text-[#4A606D]">{h.description}</p>
              <div className="pt-2 border-t border-line flex items-center gap-2 text-sm font-semibold text-deep">
                <PhoneCall className="w-4 h-4 text-infoTone shrink-0" aria-hidden="true" />
                <span>{h.number ? h.number : h.number_placeholder}</span>
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
