export interface ApiAnswerQuestionRequest {
  question_id: string;
  selected_option: string;
}

export interface ApiAttachCapsulePayload {
  sections: (string)[];
}

export interface ApiAuthorizeIntegrationRequest {
  access_token?: string | null;
  base_url?: string | null;
  code?: string | null;
  csv_text?: string | null;
  display_name?: string | null;
  mapping_override?: Record<string, unknown> | null;
  scopes?: (string)[];
  student_id?: string | null;
}

export interface ApiBatchSupportRequestPayload {
  attach_capsule?: boolean;
  capsule_sections?: (string)[];
  category?: string;
  departments: (string)[];
  detail?: string;
}

export interface ApiCheckInSubmitPayload {
  connection?: number | null;
  financial_strain?: number | null;
  help_topic?: string | null;
  note?: string | null;
  overwhelm?: number | null;
  routine?: number | null;
  stress?: number | null;
  wants_support?: boolean;
  week_start?: string | null;
}

export interface ApiConsentPatchPayload {
  granted: boolean;
  scope: string;
}

export interface ApiCreateCapsuleRequest {
  expires_hours?: number;
  sections: (string)[];
  title?: string;
  view_limit?: number | null;
}

export interface ApiCreateSupportRequestPayload {
  attach_capsule?: boolean;
  capsule_sections?: (string)[];
  category: string;
  department?: string | null;
  detail?: string;
}

export interface ApiDemoPersonaRequest {
  student_id: string;
}

export interface ApiLoginPayload {
  email: string;
  password: string;
}

export interface ApiOfficerDecisionPayload {
  assigned_owner?: string | null;
  decision: string;
  followup_due_at?: string | null;
  reason?: string;
  target_desk?: string | null;
}

export interface ApiOncallUpdatePayload {
  action_note?: string;
  status: string;
}

export interface ApiPatchActionRequest {
  status: string;
}

export interface ApiPreviewCapsuleRequest {
  sections: (string)[];
}

export interface ApiPrivacySettingsPayload {
  financial_strain_enabled: boolean;
}

export interface ApiRequestClosurePayload {
  answer: string;
}

export interface ApiStaffAssignPayload {
  assignee: string;
}

export interface ApiStaffCloseOutcomePayload {
  outcome?: string;
}

export interface ApiStaffFollowupDuePayload {
  followup_due_at?: string | null;
}

export interface ApiStaffInternalNotePayload {
  note?: string;
}

export interface ApiStaffNotePayload {
  detail?: string;
}

export interface ApiStaffRedirectPayload {
  department: string;
  detail?: string;
}

export interface ApiStaffStatusPayload {
  detail?: string;
  status: string;
}

export interface ApiStudentLoginRequest {
  email: string;
  password: string;
}

export interface ApiWellbeingAnswerPayload {
  selected_option: string;
}

export interface GeneratedEndpointSpec {
  method: string;
  path: string;
  operationId: string;
}

export const GENERATED_ENDPOINTS: Record<string, GeneratedEndpointSpec> = {
  "read_public_capsule_capsule__token__get": { method: "GET", path: "/capsule/{token}", operationId: "read_public_capsule_capsule__token__get" },
  "health_health_get": { method: "GET", path: "/health", operationId: "health_health_get" },
  "get_academic_health_v1_academic_health_get": { method: "GET", path: "/v1/academic-health", operationId: "get_academic_health_v1_academic_health_get" },
  "get_action_plan_v1_action_plan_get": { method: "GET", path: "/v1/action-plan", operationId: "get_action_plan_v1_action_plan_get" },
  "patch_action_v1_actions__action_id__patch": { method: "PATCH", path: "/v1/actions/{action_id}", operationId: "patch_action_v1_actions__action_id__patch" },
  "admin_audit_log_route_v1_admin_audit_log_get": { method: "GET", path: "/v1/admin/audit-log", operationId: "admin_audit_log_route_v1_admin_audit_log_get" },
  "admin_overview_route_v1_admin_overview_get": { method: "GET", path: "/v1/admin/overview", operationId: "admin_overview_route_v1_admin_overview_get" },
  "admin_run_retention_route_v1_admin_retention_run_post": { method: "POST", path: "/v1/admin/retention/run", operationId: "admin_run_retention_route_v1_admin_retention_run_post" },
  "student_login_v1_auth_login_post": { method: "POST", path: "/v1/auth/login", operationId: "student_login_v1_auth_login_post" },
  "student_logout_v1_auth_logout_post": { method: "POST", path: "/v1/auth/logout", operationId: "student_logout_v1_auth_logout_post" },
  "student_session_status_v1_auth_session_get": { method: "GET", path: "/v1/auth/session", operationId: "student_session_status_v1_auth_session_get" },
  "get_capsules_v1_capsules_get": { method: "GET", path: "/v1/capsules", operationId: "get_capsules_v1_capsules_get" },
  "post_capsule_v1_capsules_post": { method: "POST", path: "/v1/capsules", operationId: "post_capsule_v1_capsules_post" },
  "preview_capsule_v1_capsules_preview_post": { method: "POST", path: "/v1/capsules/preview", operationId: "preview_capsule_v1_capsules_preview_post" },
  "revoke_capsule_v1_capsules__capsule_id__delete": { method: "DELETE", path: "/v1/capsules/{capsule_id}", operationId: "revoke_capsule_v1_capsules__capsule_id__delete" },
  "get_capsule_access_log_v1_capsules__capsule_id__access_log_get": { method: "GET", path: "/v1/capsules/{capsule_id}/access-log", operationId: "get_capsule_access_log_v1_capsules__capsule_id__access_log_get" },
  "get_ui_config_route_v1_config_ui_get": { method: "GET", path: "/v1/config/ui", operationId: "get_ui_config_route_v1_config_ui_get" },
  "advance_demo_clock_v1_demo_advance_post": { method: "POST", path: "/v1/demo/advance", operationId: "advance_demo_clock_v1_demo_advance_post" },
  "switch_demo_persona_v1_demo_persona_post": { method: "POST", path: "/v1/demo/persona", operationId: "switch_demo_persona_v1_demo_persona_post" },
  "list_demo_personas_v1_demo_personas_get": { method: "GET", path: "/v1/demo/personas", operationId: "list_demo_personas_v1_demo_personas_get" },
  "reset_demo_environment_v1_demo_reset_post": { method: "POST", path: "/v1/demo/reset", operationId: "reset_demo_environment_v1_demo_reset_post" },
  "get_finding_v1_findings__finding_id__get": { method: "GET", path: "/v1/findings/{finding_id}", operationId: "get_finding_v1_findings__finding_id__get" },
  "post_finding_answer_v1_findings__finding_id__answers_post": { method: "POST", path: "/v1/findings/{finding_id}/answers", operationId: "post_finding_answer_v1_findings__finding_id__answers_post" },
  "get_runway_v1_findings__finding_id__runway_get": { method: "GET", path: "/v1/findings/{finding_id}/runway", operationId: "get_runway_v1_findings__finding_id__runway_get" },
  "get_home_v1_home_get": { method: "GET", path: "/v1/home", operationId: "get_home_v1_home_get" },
  "list_integrations_v1_integrations_get": { method: "GET", path: "/v1/integrations", operationId: "list_integrations_v1_integrations_get" },
  "delete_integration_v1_integrations__integration_id__delete": { method: "DELETE", path: "/v1/integrations/{integration_id}", operationId: "delete_integration_v1_integrations__integration_id__delete" },
  "get_dead_letters_v1_integrations__integration_id__dead_letters_get": { method: "GET", path: "/v1/integrations/{integration_id}/dead-letters", operationId: "get_dead_letters_v1_integrations__integration_id__dead_letters_get" },
  "post_replay_dead_letters_v1_integrations__integration_id__dead_letters_replay_post": { method: "POST", path: "/v1/integrations/{integration_id}/dead-letters/replay", operationId: "post_replay_dead_letters_v1_integrations__integration_id__dead_letters_replay_post" },
  "get_runs_v1_integrations__integration_id__runs_get": { method: "GET", path: "/v1/integrations/{integration_id}/runs", operationId: "get_runs_v1_integrations__integration_id__runs_get" },
  "trigger_sync_v1_integrations__integration_id__sync_post": { method: "POST", path: "/v1/integrations/{integration_id}/sync", operationId: "trigger_sync_v1_integrations__integration_id__sync_post" },
  "authorize_integration_v1_integrations__provider__authorize_post": { method: "POST", path: "/v1/integrations/{provider}/authorize", operationId: "authorize_integration_v1_integrations__provider__authorize_post" },
  "officer_reviews_list_route_v1_officer_reviews_get": { method: "GET", path: "/v1/officer/reviews", operationId: "officer_reviews_list_route_v1_officer_reviews_get" },
  "officer_review_decision_route_v1_officer_reviews__review_id__decision_post": { method: "POST", path: "/v1/officer/reviews/{review_id}/decision", operationId: "officer_review_decision_route_v1_officer_reviews__review_id__decision_post" },
  "oncall_urgent_list_route_v1_oncall_urgent_get": { method: "GET", path: "/v1/oncall/urgent", operationId: "oncall_urgent_list_route_v1_oncall_urgent_get" },
  "oncall_urgent_acknowledge_route_v1_oncall_urgent__urgent_id__acknowledge_post": { method: "POST", path: "/v1/oncall/urgent/{urgent_id}/acknowledge", operationId: "oncall_urgent_acknowledge_route_v1_oncall_urgent__urgent_id__acknowledge_post" },
  "oncall_urgent_update_route_v1_oncall_urgent__urgent_id__update_post": { method: "POST", path: "/v1/oncall/urgent/{urgent_id}/update", operationId: "oncall_urgent_update_route_v1_oncall_urgent__urgent_id__update_post" },
  "get_progress_v1_progress_get": { method: "GET", path: "/v1/progress", operationId: "get_progress_v1_progress_get" },
  "staff_desk_metrics_route_v1_staff_desk_metrics_get": { method: "GET", path: "/v1/staff/desk-metrics", operationId: "staff_desk_metrics_route_v1_staff_desk_metrics_get" },
  "staff_manager_insights_route_v1_staff_manager_insights_get": { method: "GET", path: "/v1/staff/manager-insights", operationId: "staff_manager_insights_route_v1_staff_manager_insights_get" },
  "staff_manager_insights_csv_route_v1_staff_manager_insights_export_csv_get": { method: "GET", path: "/v1/staff/manager-insights/export.csv", operationId: "staff_manager_insights_csv_route_v1_staff_manager_insights_export_csv_get" },
  "staff_list_requests_route_v1_staff_requests_get": { method: "GET", path: "/v1/staff/requests", operationId: "staff_list_requests_route_v1_staff_requests_get" },
  "staff_get_request_detail_route_v1_staff_requests__request_id__get": { method: "GET", path: "/v1/staff/requests/{request_id}", operationId: "staff_get_request_detail_route_v1_staff_requests__request_id__get" },
  "staff_assign_route_v1_staff_requests__request_id__assign_post": { method: "POST", path: "/v1/staff/requests/{request_id}/assign", operationId: "staff_assign_route_v1_staff_requests__request_id__assign_post" },
  "staff_read_capsule_route_v1_staff_requests__request_id__capsule_get": { method: "GET", path: "/v1/staff/requests/{request_id}/capsule", operationId: "staff_read_capsule_route_v1_staff_requests__request_id__capsule_get" },
  "staff_close_outcome_route_v1_staff_requests__request_id__close_post": { method: "POST", path: "/v1/staff/requests/{request_id}/close", operationId: "staff_close_outcome_route_v1_staff_requests__request_id__close_post" },
  "staff_set_followup_due_route_v1_staff_requests__request_id__followup_due_post": { method: "POST", path: "/v1/staff/requests/{request_id}/followup-due", operationId: "staff_set_followup_due_route_v1_staff_requests__request_id__followup_due_post" },
  "staff_save_note_route_v1_staff_requests__request_id__notes_post": { method: "POST", path: "/v1/staff/requests/{request_id}/notes", operationId: "staff_save_note_route_v1_staff_requests__request_id__notes_post" },
  "staff_redirect_route_v1_staff_requests__request_id__redirect_post": { method: "POST", path: "/v1/staff/requests/{request_id}/redirect", operationId: "staff_redirect_route_v1_staff_requests__request_id__redirect_post" },
  "staff_resolve_route_v1_staff_requests__request_id__resolve_post": { method: "POST", path: "/v1/staff/requests/{request_id}/resolve", operationId: "staff_resolve_route_v1_staff_requests__request_id__resolve_post" },
  "staff_respond_route_v1_staff_requests__request_id__respond_post": { method: "POST", path: "/v1/staff/requests/{request_id}/respond", operationId: "staff_respond_route_v1_staff_requests__request_id__respond_post" },
  "staff_status_route_v1_staff_requests__request_id__status_post": { method: "POST", path: "/v1/staff/requests/{request_id}/status", operationId: "staff_status_route_v1_staff_requests__request_id__status_post" },
  "stream_events_v1_stream_get": { method: "GET", path: "/v1/stream", operationId: "stream_events_v1_stream_get" },
  "receive_lms_webhook_v1_webhooks_lms_post": { method: "POST", path: "/v1/webhooks/lms", operationId: "receive_lms_webhook_v1_webhooks_lms_post" },
  "wellbeing_login_v1_wellbeing_auth_login_post": { method: "POST", path: "/v1/wellbeing/auth/login", operationId: "wellbeing_login_v1_wellbeing_auth_login_post" },
  "get_checkin_history_route_v1_wellbeing_checkins_get": { method: "GET", path: "/v1/wellbeing/checkins", operationId: "get_checkin_history_route_v1_wellbeing_checkins_get" },
  "post_checkin_route_v1_wellbeing_checkins_post": { method: "POST", path: "/v1/wellbeing/checkins", operationId: "post_checkin_route_v1_wellbeing_checkins_post" },
  "get_checkin_form_route_v1_wellbeing_checkins_form_get": { method: "GET", path: "/v1/wellbeing/checkins/form", operationId: "get_checkin_form_route_v1_wellbeing_checkins_form_get" },
  "list_consents_route_v1_wellbeing_consents_get": { method: "GET", path: "/v1/wellbeing/consents", operationId: "list_consents_route_v1_wellbeing_consents_get" },
  "grant_consent_route_v1_wellbeing_consents__scope__grant_post": { method: "POST", path: "/v1/wellbeing/consents/{scope}/grant", operationId: "grant_consent_route_v1_wellbeing_consents__scope__grant_post" },
  "revoke_consent_route_v1_wellbeing_consents__scope__revoke_post": { method: "POST", path: "/v1/wellbeing/consents/{scope}/revoke", operationId: "revoke_consent_route_v1_wellbeing_consents__scope__revoke_post" },
  "get_directory_route_v1_wellbeing_directory_get": { method: "GET", path: "/v1/wellbeing/directory", operationId: "get_directory_route_v1_wellbeing_directory_get" },
  "post_wellbeing_answer_route_v1_wellbeing_findings__finding_id__answers_post": { method: "POST", path: "/v1/wellbeing/findings/{finding_id}/answers", operationId: "post_wellbeing_answer_route_v1_wellbeing_findings__finding_id__answers_post" },
  "get_helplines_route_v1_wellbeing_helplines_get": { method: "GET", path: "/v1/wellbeing/helplines", operationId: "get_helplines_route_v1_wellbeing_helplines_get" },
  "get_wellbeing_home_route_v1_wellbeing_home_get": { method: "GET", path: "/v1/wellbeing/home", operationId: "get_wellbeing_home_route_v1_wellbeing_home_get" },
  "get_privacy_route_v1_wellbeing_privacy_get": { method: "GET", path: "/v1/wellbeing/privacy", operationId: "get_privacy_route_v1_wellbeing_privacy_get" },
  "patch_privacy_consent_route_v1_wellbeing_privacy_consents_patch": { method: "PATCH", path: "/v1/wellbeing/privacy/consents", operationId: "patch_privacy_consent_route_v1_wellbeing_privacy_consents_patch" },
  "delete_privacy_data_route_v1_wellbeing_privacy_data_delete": { method: "DELETE", path: "/v1/wellbeing/privacy/data", operationId: "delete_privacy_data_route_v1_wellbeing_privacy_data_delete" },
  "export_privacy_data_route_v1_wellbeing_privacy_export_get": { method: "GET", path: "/v1/wellbeing/privacy/export", operationId: "export_privacy_data_route_v1_wellbeing_privacy_export_get" },
  "patch_privacy_settings_route_v1_wellbeing_privacy_settings_patch": { method: "PATCH", path: "/v1/wellbeing/privacy/settings", operationId: "patch_privacy_settings_route_v1_wellbeing_privacy_settings_patch" },
  "get_my_requests_route_v1_wellbeing_requests_get": { method: "GET", path: "/v1/wellbeing/requests", operationId: "get_my_requests_route_v1_wellbeing_requests_get" },
  "create_my_request_route_v1_wellbeing_requests_post": { method: "POST", path: "/v1/wellbeing/requests", operationId: "create_my_request_route_v1_wellbeing_requests_post" },
  "create_batch_requests_route_v1_wellbeing_requests_batch_post": { method: "POST", path: "/v1/wellbeing/requests/batch", operationId: "create_batch_requests_route_v1_wellbeing_requests_batch_post" },
  "detach_request_capsule_route_v1_wellbeing_requests__request_id__capsule_delete": { method: "DELETE", path: "/v1/wellbeing/requests/{request_id}/capsule", operationId: "detach_request_capsule_route_v1_wellbeing_requests__request_id__capsule_delete" },
  "attach_request_capsule_route_v1_wellbeing_requests__request_id__capsule_post": { method: "POST", path: "/v1/wellbeing/requests/{request_id}/capsule", operationId: "attach_request_capsule_route_v1_wellbeing_requests__request_id__capsule_post" },
  "submit_request_closure_route_v1_wellbeing_requests__request_id__closure_post": { method: "POST", path: "/v1/wellbeing/requests/{request_id}/closure", operationId: "submit_request_closure_route_v1_wellbeing_requests__request_id__closure_post" },
  "post_request_followup_route_v1_wellbeing_requests__request_id__followup_post": { method: "POST", path: "/v1/wellbeing/requests/{request_id}/followup", operationId: "post_request_followup_route_v1_wellbeing_requests__request_id__followup_post" },
  "list_urgent_requests_route_v1_wellbeing_urgent_get": { method: "GET", path: "/v1/wellbeing/urgent", operationId: "list_urgent_requests_route_v1_wellbeing_urgent_get" },
  "create_urgent_request_route_v1_wellbeing_urgent_post": { method: "POST", path: "/v1/wellbeing/urgent", operationId: "create_urgent_request_route_v1_wellbeing_urgent_post" },
};

export async function callGeneratedEndpoint<T>(
  key: keyof typeof GENERATED_ENDPOINTS,
  pathParams: Record<string, string> = {},
  token?: string,
  body?: unknown
): Promise<T> {
  const spec = GENERATED_ENDPOINTS[key];
  let url = spec.path;
  for (const [pk, pv] of Object.entries(pathParams)) {
    url = url.replace(`{${pk}}`, encodeURIComponent(pv));
  }
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const resp = await fetch(url, {
    method: spec.method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!resp.ok) throw new Error(await resp.text());
  return (await resp.json()) as T;
}
