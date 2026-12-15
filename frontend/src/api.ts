export { GENERATED_ENDPOINTS, callGeneratedEndpoint } from "./api.generated";
import type {
  AcademicHealthPayload,
  ActionPlanPayload,
  CampusDeskData,
  DemoPersona,
  HelplinesPayload,
  HomePayload,
  IntegrationsPayload,
  PrivacyOverviewPayload,
  ProgressPayload,
  RunwayData,
  SupportRequestData,
  UiConfigPayload,
  UrgentRequestRecord,
  WellbeingHomePayload,
} from "./types";

const TOKEN_STORAGE_KEY = "lumen_student_token";
let cachedCsrfToken = "";

export function getStudentToken(): string {
  return window.localStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

export function setStudentToken(token: string): void {
  if (!token) {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    return;
  }
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function setCsrfToken(token: string): void {
  cachedCsrfToken = token;
}

function readCookie(name: string): string {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return "";
}

function getCsrfToken(): string {
  return cachedCsrfToken || readCookie("lumen_csrf");
}

async function requestJson<T>(path: string, init?: RequestInit, useAuth = true): Promise<T> {
  const headers = new Headers(init?.headers || {});
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }
  const method = (init?.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }
  if (useAuth) {
    const tok = getStudentToken();
    if (tok) {
      headers.set("Authorization", `Bearer ${tok}`);
    }
  }
  const resp = await fetch(path, { ...init, headers, credentials: "include" });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(text || `HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  getSession: () =>
    requestJson<{
      authenticated: boolean;
      role: string | null;
      student: { id: string; name: string; email: string } | null;
      csrf_token: string;
      expires_at: string | null;
    }>("/v1/auth/session"),
  login: async (email: string, password: string) => {
    const res = await requestJson<{
      authenticated: boolean;
      role: string;
      student: { id: string; name: string; email: string };
      csrf_token: string;
      expires_at: string;
    }>(
      "/v1/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ email, password }),
      },
      false
    );
    setCsrfToken(res.csrf_token || "");
    setStudentToken("");
    return res;
  },
  logout: async () => {
    await requestJson("/v1/auth/logout", { method: "POST" }, false).catch(() => null);
    setCsrfToken("");
    setStudentToken("");
  },
  getHome: () => requestJson<HomePayload>("/v1/home"),
  getAcademicHealth: () => requestJson<AcademicHealthPayload>("/v1/academic-health"),
  getActionPlan: () => requestJson<ActionPlanPayload>("/v1/action-plan"),
  getProgress: () => requestJson<ProgressPayload>("/v1/progress"),
  getRunway: (findingId: string, targetPct: number) =>
    requestJson<RunwayData>(`/v1/findings/${findingId}/runway?target=${targetPct}`),
  answerQuestion: (findingId: string, questionId: string, selectedOption: string) =>
    requestJson(`/v1/findings/${findingId}/answers`, {
      method: "POST",
      body: JSON.stringify({ question_id: questionId, selected_option: selectedOption }),
    }),
  patchAction: (actionId: string, status: "done" | "dismissed") =>
    requestJson(`/v1/actions/${actionId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  previewCapsule: (sections: string[]) =>
    requestJson<Record<string, unknown>>("/v1/capsules/preview", {
      method: "POST",
      body: JSON.stringify({ sections }),
    }),
  createCapsule: (payload: { title: string; sections: string[]; expires_hours: number; view_limit: number | null }) =>
    requestJson<{ id: string; token: string; share_path: string }>("/v1/capsules", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  revokeCapsule: (capsuleId: string) =>
    requestJson(`/v1/capsules/${capsuleId}`, { method: "DELETE" }),
  readPublicCapsule: (token: string) =>
    requestJson<{
      title: string;
      expires_at: string;
      view_count: number;
      view_limit: number | null;
      content: Record<string, unknown>;
    }>(`/capsule/${token}`, { headers: { Accept: "application/json" } }, false),
  getIntegrations: () => requestJson<IntegrationsPayload>("/v1/integrations"),
  authorizeIntegration: (provider: string, body: Record<string, unknown>) =>
    requestJson<{
      step: string;
      authorize_url?: string;
      integration?: unknown;
      run_id?: string;
    }>(`/v1/integrations/${provider}/authorize`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  syncIntegration: (integrationId: string) =>
    requestJson<{
      run_id: string;
      status: string;
      fetched_count: number;
      accepted_count: number;
      duplicate_count: number;
      rejected_count: number;
    }>(`/v1/integrations/${integrationId}/sync`, { method: "POST" }),
  replayDeadLetters: (integrationId: string) =>
    requestJson(`/v1/integrations/${integrationId}/dead-letters/replay`, { method: "POST" }),
  disconnectIntegration: (integrationId: string) =>
    requestJson(`/v1/integrations/${integrationId}`, { method: "DELETE" }),
  getDemoPersonas: () =>
    requestJson<{
      personas: DemoPersona[];
      campus_lms_url?: string;
      campus_lms_console: string;
      current_week?: number | null;
    }>(
      "/v1/demo/personas",
      undefined,
      false
    ),
  switchPersona: (studentId: string) =>
    requestJson<{ student: { id: string; name: string }; token: string; csrf_token?: string }>(
      "/v1/demo/persona",
      { method: "POST", body: JSON.stringify({ student_id: studentId }) },
      false
    ),
  advanceDemoClock: () => requestJson("/v1/demo/advance", { method: "POST" }, false),
  resetDemo: () => requestJson("/v1/demo/reset", { method: "POST" }, false),
  getUiConfig: () => requestJson<UiConfigPayload>("/v1/config/ui"),
  getWellbeingHome: () => requestJson<WellbeingHomePayload>("/v1/wellbeing/home"),
  submitCheckin: (body: {
    stress: number | null;
    overwhelm?: number | null;
    connection: number | null;
    routine?: number | null;
    financial_strain?: number | null;
    help_topic?: string | null;
    wants_support: boolean;
    note?: string;
  }) =>
    requestJson("/v1/wellbeing/checkins", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  answerWellbeingQuestion: (findingId: string, selectedOption: string) =>
    requestJson<WellbeingHomePayload>(`/v1/wellbeing/findings/${findingId}/answers`, {
      method: "POST",
      body: JSON.stringify({ selected_option: selectedOption }),
    }),
  getSupportRequests: () =>
    requestJson<{ requests: SupportRequestData[]; typical_by_desk: Record<string, number | null> }>(
      "/v1/wellbeing/requests"
    ),
  createSupportRequest: (body: {
    category: string;
    department?: string;
    attach_capsule: boolean;
    capsule_sections: string[];
    detail: string;
  }) =>
    requestJson<SupportRequestData>("/v1/wellbeing/requests", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createBatchSupportRequests: (body: {
    departments: string[];
    category?: string;
    attach_capsule: boolean;
    capsule_sections: string[];
    detail: string;
  }) =>
    requestJson<{ capsule_id: string | null; requests: SupportRequestData[] }>(
      "/v1/wellbeing/requests/batch",
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    ),
  submitRequestClosure: (requestId: string, answer: "yes" | "partly" | "no") =>
    requestJson<SupportRequestData>(`/v1/wellbeing/requests/${requestId}/closure`, {
      method: "POST",
      body: JSON.stringify({ answer }),
    }),
  createUrgentRequest: () =>
    requestJson<
      UrgentRequestRecord & {
        not_monitored_notice: string;
        emergency_steps: string[];
        helplines: HelplinesPayload["helplines"];
      }
    >("/v1/wellbeing/urgent", { method: "POST" }),
  listUrgentRequests: () =>
    requestJson<{ urgent_requests: UrgentRequestRecord[] }>("/v1/wellbeing/urgent"),
  sendRequestFollowup: (requestId: string) =>
    requestJson<SupportRequestData>(`/v1/wellbeing/requests/${requestId}/followup`, {
      method: "POST",
    }),
  attachRequestCapsule: (requestId: string, sections: string[]) =>
    requestJson<SupportRequestData>(`/v1/wellbeing/requests/${requestId}/capsule`, {
      method: "POST",
      body: JSON.stringify({ sections }),
    }),
  detachRequestCapsule: (requestId: string) =>
    requestJson<SupportRequestData>(`/v1/wellbeing/requests/${requestId}/capsule`, {
      method: "DELETE",
    }),
  getCampusDirectory: () =>
    requestJson<{ desks: CampusDeskData[]; clarifying_answer: string | null }>("/v1/wellbeing/directory"),
  getHelplines: () => requestJson<HelplinesPayload>("/v1/wellbeing/helplines"),
  getPrivacyOverview: () => requestJson<PrivacyOverviewPayload>("/v1/wellbeing/privacy"),
  patchConsent: (scope: string, granted: boolean) =>
    requestJson("/v1/wellbeing/privacy/consents", {
      method: "PATCH",
      body: JSON.stringify({ scope, granted }),
    }),
  patchPrivacySettings: (financialStrainEnabled: boolean) =>
    requestJson("/v1/wellbeing/privacy/settings", {
      method: "PATCH",
      body: JSON.stringify({ financial_strain_enabled: financialStrainEnabled }),
    }),
  exportPrivacyData: () => requestJson<Record<string, unknown>>("/v1/wellbeing/privacy/export"),
  deletePrivacyData: () => requestJson("/v1/wellbeing/privacy/data", { method: "DELETE" }),
};
