import { useCallback, useEffect, useState } from "react";
import { Check, Clock, Inbox, Users } from "lucide-react";
import { api } from "../api";
import { CapsuleBuilder } from "../components/CapsuleBuilder";
import { ErrorStateCard } from "../components/ErrorStateCard";
import { RequestTimeline } from "../components/RequestTimeline";
import { ResourceFinder } from "../components/ResourceFinder";
import { PageSkeleton } from "../components/Skeletons";
import { SourceTag } from "../components/SourceTag";
import { StatusBadge } from "../components/StatusBadge";
import { WhySeeingExpander } from "../components/WhySeeingExpander";
import type {
  ActionItemData,
  ActionPlanPayload,
  CampusDeskData,
  SupportRequestData,
  UiConfigPayload,
} from "../types";

interface ActionPlanPageProps {
  refreshSignal: number;
}

export function ActionPlanPage({ refreshSignal }: ActionPlanPageProps) {
  const [data, setData] = useState<ActionPlanPayload | null>(null);
  const [uiCfg, setUiCfg] = useState<UiConfigPayload | null>(null);
  const [requests, setRequests] = useState<SupportRequestData[]>([]);
  const [desks, setDesks] = useState<CampusDeskData[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorText, setErrorText] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [reqNotice, setReqNotice] = useState("");

  const [newCategory, setNewCategory] = useState("");
  const [newDetail, setNewDetail] = useState("");
  const [attachOnNew, setAttachOnNew] = useState(false);
  const [reqCapsuleSections, setReqCapsuleSections] = useState<string[]>([]);
  const [submittingReq, setSubmittingReq] = useState(false);

  const [selectedSections, setSelectedSections] = useState<string[]>([]);
  const [capsuleTitle, setCapsuleTitle] = useState("");
  const [expiresHours, setExpiresHours] = useState(72);
  const [viewLimit, setViewLimit] = useState(10);
  const [preview, setPreview] = useState<Record<string, unknown> | null>(null);
  const [creatingCapsule, setCreatingCapsule] = useState(false);

  const loadData = useCallback(async () => {
    setErrorText("");
    try {
      const [planRes, reqRes, dirRes, cfgRes] = await Promise.all([
        api.getActionPlan(),
        api.getSupportRequests().catch(() => ({ requests: [], typical_by_desk: {} })),
        api.getCampusDirectory().catch(() => ({ desks: [], clarifying_answer: null })),
        api.getUiConfig(),
      ]);
      setData(planRes);
      setRequests(reqRes.requests);
      setDesks(dirRes.desks);
      setUiCfg(cfgRes);
      setCapsuleTitle((prev) => prev || cfgRes.defaults.capsule_title);
      setExpiresHours((prev) => prev || cfgRes.defaults.capsule_expires_hours);
      setViewLimit((prev) => prev || cfgRes.defaults.capsule_view_limit);
      setSelectedSections((prev) =>
        prev.length > 0
          ? prev
          : cfgRes.capsule_sections.filter((s) => s.default_checked).map((s) => s.key)
      );
      setReqCapsuleSections((prev) =>
        prev.length > 0
          ? prev
          : cfgRes.capsule_sections.filter((s) => s.default_checked).slice(0, 2).map((s) => s.key)
      );
      setNewCategory(
        (prev) =>
          prev ||
          cfgRes.desks[0]?.categories?.[0]?.key ||
          cfgRes.desks[0]?.category ||
          ""
      );
    } catch (err) {
      setErrorText(err instanceof Error ? err.message : "Unable to load your Action Plan right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setLoading(true);
    loadData();
  }, [loadData, refreshSignal]);

  useEffect(() => {
    if (selectedSections.length === 0) {
      setPreview(null);
      return;
    }
    api
      .previewCapsule(selectedSections)
      .then((res) => setPreview(res))
      .catch(() => setPreview(null));
  }, [selectedSections, refreshSignal]);

  const handleActionStatus = async (actionId: string, status: "done" | "dismissed") => {
    setBusyId(actionId);
    try {
      await api.patchAction(actionId, status);
      await loadData();
    } finally {
      setBusyId(null);
    }
  };

  const toggleSection = (key: string) => {
    setSelectedSections((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  const toggleReqSection = (key: string) => {
    setReqCapsuleSections((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  const handleCreateRequest = async () => {
    setSubmittingReq(true);
    setReqNotice("");
    try {
      await api.createSupportRequest({
        category: newCategory,
        attach_capsule: attachOnNew,
        capsule_sections: attachOnNew ? reqCapsuleSections : [],
        detail: newDetail,
      });
      setNewDetail("");
      setReqNotice("Support request submitted.");
      await loadData();
    } catch (err) {
      setReqNotice(err instanceof Error ? err.message : "Unable to submit request");
    } finally {
      setSubmittingReq(false);
    }
  };

  const handleFollowup = async (requestId: string) => {
    setBusyId(requestId);
    setReqNotice("");
    try {
      await api.sendRequestFollowup(requestId);
      setReqNotice("Follow-up sent to the assigned desk.");
      await loadData();
    } catch (err) {
      setReqNotice(err instanceof Error ? err.message : "Follow-up cooldown active.");
    } finally {
      setBusyId(null);
    }
  };

  const handleAttachCapsule = async (requestId: string) => {
    if (reqCapsuleSections.length === 0) return;
    setBusyId(requestId);
    try {
      await api.attachRequestCapsule(requestId, reqCapsuleSections);
      setReqNotice("Context Capsule attached to this request.");
      await loadData();
    } finally {
      setBusyId(null);
    }
  };

  const handleDetachCapsule = async (requestId: string) => {
    setBusyId(requestId);
    try {
      await api.detachRequestCapsule(requestId);
      setReqNotice("Context Capsule detached from this request.");
      await loadData();
    } finally {
      setBusyId(null);
    }
  };

  const handleClosureAnswer = async (requestId: string, answer: "yes" | "partly" | "no") => {
    setBusyId(requestId);
    try {
      await api.submitRequestClosure(requestId, answer);
      setReqNotice(
        answer === "yes"
          ? "Thank you — request marked resolved."
          : "Request reopened and the desk has been notified."
      );
      await loadData();
    } finally {
      setBusyId(null);
    }
  };

  const handleCreateCapsule = async () => {
    if (selectedSections.length === 0) return;
    setCreatingCapsule(true);
    try {
      await api.createCapsule({
        title: capsuleTitle,
        sections: selectedSections,
        expires_hours: expiresHours,
        view_limit: viewLimit,
      });
      await loadData();
    } finally {
      setCreatingCapsule(false);
    }
  };

  const handleRevoke = async (capsuleId: string) => {
    await api.revokeCapsule(capsuleId);
    await loadData();
  };

  if (loading && !data) {
    return <PageSkeleton />;
  }

  if (!data || !uiCfg) {
    return (
      <ErrorStateCard
        title="Unable to load your Action Plan"
        message={errorText || "Check your connection to LUMEN backend services and retry."}
        onRetry={loadData}
      />
    );
  }

  const sectionLabels = uiCfg.capsule_sections;
  const allCategories = uiCfg.desks.flatMap((d) =>
    d.categories && d.categories.length > 0
      ? d.categories.map((c) => ({
          key: c.key,
          label: `${d.name} — ${c.label}`,
        }))
      : [{ key: d.category, label: `${d.name} — ${d.description}` }]
  );

  const renderActionCard = (action: ActionItemData, isPrimary: boolean) => (
    <article
      key={action.id}
      className={`rounded-xl bg-surface border p-5 space-y-3 ${
        isPrimary ? "border-deep" : "border-line"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            tone={isPrimary ? "green" : "neutral"}
            label={isPrimary ? "Primary step" : "Secondary step"}
            iconKind="check"
          />
          <StatusBadge tone="blue" label={`Route: ${action.route}`} iconKind="info" />
          <span className="inline-flex items-center gap-1 text-xs text-[#4A606D] tabular-nums">
            <Clock className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{action.effort_minutes} min</span>
          </span>
        </div>
        {action.course_name && (
          <span className="text-xs font-semibold text-infoTone">{action.course_name}</span>
        )}
      </div>

      <h3 className="text-base font-semibold text-deep">{action.title}</h3>
      <p className="text-sm text-ink/90 leading-relaxed">{action.body}</p>

      <WhySeeingExpander explanation={action.why_this_fits} />

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <button
          type="button"
          disabled={busyId === action.id}
          onClick={() => handleActionStatus(action.id, "done")}
          data-primary-action={isPrimary ? "true" : undefined}
          className={
            isPrimary
              ? "inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-lumenGreen text-deep text-xs font-semibold hover:opacity-95"
              : "inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-line bg-paper text-deep text-xs font-semibold hover:bg-white"
          }
        >
          <Check className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Mark done</span>
        </button>
        <button
          type="button"
          disabled={busyId === action.id}
          onClick={() => handleActionStatus(action.id, "dismissed")}
          className="px-3.5 py-2 rounded-lg border border-line bg-surface text-xs font-medium text-[#4A606D] hover:bg-paper"
        >
          Dismiss
        </button>
      </div>
    </article>
  );

  return (
    <div className="space-y-6">
      <header>
        <p className="text-xs font-semibold uppercase tracking-wider text-infoTone mb-1">
          What You Can Do, Requests, and Context Sharing
        </p>
        <h1 className="text-2xl font-bold text-deep">Action Plan</h1>
      </header>

      <section aria-labelledby="actions-heading" className="space-y-4">
        <h2 id="actions-heading" className="text-base font-semibold text-deep">
          Recommended Steps
        </h2>
        {!data.primary_action ? (
          <div className="rounded-xl bg-surface border border-line p-6 text-sm text-[#4A606D]">
            No open action steps right now because your active records sit inside your usual range.
          </div>
        ) : (
          <div className="space-y-4">
            {renderActionCard(data.primary_action, true)}
            {data.secondary_actions.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {data.secondary_actions.map((a) => renderActionCard(a, false))}
              </div>
            )}
          </div>
        )}
      </section>

      <section aria-labelledby="requests-heading" className="rounded-xl bg-surface border border-line p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
          <div className="flex items-center gap-2">
            <Inbox className="w-4 h-4 text-infoTone" aria-hidden="true" />
            <h2 id="requests-heading" className="text-base font-semibold text-deep">
              My Requests
            </h2>
          </div>
          <SourceTag source="Student Services desk" />
        </div>

        {reqNotice && (
          <div role="status" aria-live="polite" className="rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-3.5 py-2 text-xs text-deep">
            {reqNotice}
          </div>
        )}

        <RequestTimeline
          requests={requests}
          busyId={busyId}
          canAttachCapsule={reqCapsuleSections.length > 0}
          onFollowup={handleFollowup}
          onAttachCapsule={handleAttachCapsule}
          onDetachCapsule={handleDetachCapsule}
          onClosureAnswer={handleClosureAnswer}
        />

        <div className="pt-3 border-t border-line space-y-3">
          <h3 className="text-sm font-semibold text-deep">Request Support</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label htmlFor="req-cat" className="block text-xs font-semibold text-deep mb-1">
                Request type
              </label>
              <select
                id="req-cat"
                value={newCategory}
                onChange={(e) => setNewCategory(e.target.value)}
                className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-xs text-deep"
              >
                {allCategories.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="req-detail" className="block text-xs font-semibold text-deep mb-1">
                Short topic summary (optional)
              </label>
              <input
                id="req-detail"
                type="text"
                value={newDetail}
                onChange={(e) => setNewDetail(e.target.value)}
                placeholder="Requesting an appointment time"
                className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-xs text-deep"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-xs text-deep cursor-pointer">
            <input
              type="checkbox"
              checked={attachOnNew}
              onChange={(e) => setAttachOnNew(e.target.checked)}
              className="accent-[#032D42]"
            />
            <span>Attach a Context Capsule (follows redirects across desks; detachable anytime)</span>
          </label>

          <div className="rounded-lg border border-line bg-paper p-3 space-y-1.5">
            <div className="text-[11px] font-semibold text-deep">
              Confirm which sections may be shared when attaching a capsule (wellbeing trends off by default):
            </div>
            <div className="flex flex-wrap gap-2">
              {sectionLabels.map((sec) => (
                <label key={sec.key} className="inline-flex items-center gap-1.5 text-[11px] text-deep">
                  <input
                    type="checkbox"
                    checked={reqCapsuleSections.includes(sec.key)}
                    onChange={() => toggleReqSection(sec.key)}
                    className="accent-[#032D42]"
                  />
                  <span>{sec.label}</span>
                </label>
              ))}
            </div>
          </div>

          <button
            type="button"
            disabled={submittingReq}
            onClick={handleCreateRequest}
            data-primary-action={!data.primary_action ? "true" : undefined}
            className={
              !data.primary_action
                ? "px-4 py-2 rounded-lg bg-deep text-white text-xs font-semibold"
                : "px-4 py-2 rounded-lg border border-line bg-paper text-deep text-xs font-semibold hover:bg-white"
            }
          >
            Submit Support Request
          </button>
        </div>
      </section>

      <ResourceFinder desks={desks} />

      {data.p2_plan.length > 0 && (
        <section aria-labelledby="p2-plan-heading" className="rounded-xl bg-surface border border-line p-5 space-y-3">
          <h2 id="p2-plan-heading" className="text-base font-semibold text-deep">
            Two-Week Deadline Sequence (Earliest Due, Weight-Aware)
          </h2>
          <div className="space-y-2">
            {data.p2_plan.map((item) => (
              <div
                key={item.assessment_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-paper px-3.5 py-2.5 text-xs"
              >
                <span className="font-semibold text-deep">
                  {item.step}. {item.course_name}: {item.title}
                </span>
                <span className="text-[#4A606D] tabular-nums">
                  {item.weight_pct}% weight · Due {item.due_label}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      <section
        aria-labelledby="human-route-heading"
        className={`rounded-xl border p-5 space-y-3 ${
          data.human_route.recommended
            ? "bg-[#FEF6E6] border-[#F0D39A]"
            : "bg-surface border-line"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="w-4 h-4 text-deep" aria-hidden="true" />
            <h2 id="human-route-heading" className="text-base font-semibold text-deep">
              Human Support Route
            </h2>
          </div>
          <StatusBadge
            tone={data.human_route.recommended ? "amber" : "neutral"}
            label={data.human_route.recommended ? "Recommended check-in" : "Student-initiated only"}
            iconKind="info"
          />
        </div>
        <p className="text-xs text-ink/90">
          {data.human_route.reason} Nothing is ever shared automatically unless you generate a Context Capsule link below.
        </p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {data.human_route.contacts.map((c) => (
            <div key={c.role} className="rounded-lg border border-line bg-surface p-3 text-xs">
              <div className="font-semibold text-infoTone">{c.role}</div>
              <div className="font-semibold text-deep mt-0.5">{c.name}</div>
              <p className="text-[#4A606D] mt-1">{c.note}</p>
            </div>
          ))}
        </div>
      </section>

      <CapsuleBuilder
        sectionLabels={sectionLabels}
        selectedSections={selectedSections}
        capsuleTitle={capsuleTitle}
        expiresHours={expiresHours}
        viewLimit={viewLimit}
        maxExpiresHours={uiCfg.defaults.capsule_max_expires_hours}
        preview={preview}
        creating={creatingCapsule}
        capsules={data.capsules}
        onTitleChange={setCapsuleTitle}
        onExpiresChange={setExpiresHours}
        onViewLimitChange={setViewLimit}
        onToggleSection={toggleSection}
        onCreate={handleCreateCapsule}
        onRevoke={handleRevoke}
      />
    </div>
  );
}
