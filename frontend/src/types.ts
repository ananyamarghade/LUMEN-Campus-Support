export interface StudentProfile {
  id: string;
  name: string;
  email: string;
}

export interface QuestionOption {
  key: string;
  label: string;
}

export interface OpenQuestion {
  finding_id: string;
  question_id: string;
  prompt: string;
  options: QuestionOption[];
  expected_margin_gain: number;
}

export interface PassMarkNote {
  course_id: string;
  course_name: string;
  recent_median_pct: number;
  pass_mark_pct: number;
  message: string;
}

export interface DeadlineItem {
  assessment_id: string;
  course_id: string;
  course_name: string;
  title: string;
  due_at: string;
  due_label: string;
  weight_pct: number;
  week_load_pct: number;
  load_level: "elevated" | "normal";
}

export interface ChartMeta {
  title: string;
  caption: string;
  info: string;
  unit_label: string;
  onset_label: string | null;
}

export interface DeadlineStripItem {
  assessment_id: string;
  course_name: string;
  title: string;
  due_label: string;
  weight_pct: number;
  week_load_pct: number;
  elevated: boolean;
}

export interface DeadlineStripData {
  title: string;
  caption: string;
  info: string;
  median_load_pct: number;
  items: DeadlineStripItem[];
}

export interface TimelineChangeItem {
  date_label: string;
  title: string;
  source: string;
}

export interface HomePayload {
  student: StudentProfile;
  important_change: {
    finding_id: string | null;
    state: string;
    headline: string;
    summary: string;
    course_id: string | null;
    course_name: string | null;
    since: string | null;
    strength_label: "weak" | "moderate" | "strong";
    primary_pattern: string | null;
    secondary_pattern: string | null;
  };
  pass_mark_notes: PassMarkNote[];
  open_question: OpenQuestion | null;
  next_deadlines: DeadlineItem[];
  deadline_strip?: DeadlineStripData;
  what_changed_timeline?: TimelineChangeItem[];
  last_synced_at: string | null;
  connected_sources_count: number;
}

export interface SignalPoint {
  observed_at: string;
  week_index: number;
  value: number;
  baseline_mu: number;
  baseline_sigma: number;
  band_low: number;
  band_high: number;
  z_score: number;
  cusum: number;
  in_alarm: boolean;
  onset_at: string | null;
  meta: Record<string, unknown>;
}

export interface CourseSignalData {
  points: SignalPoint[];
  latest_value: number | null;
  mu: number | null;
  sigma: number | null;
  band_low: number | null;
  band_high: number | null;
  in_alarm: boolean;
  onset_at: string | null;
  chart_meta?: ChartMeta;
}

export interface CourseStandingData {
  completed_weight_pct: number;
  remaining_weight_pct: number;
  weighted_standing_pct: number;
  caption: string;
  info: string;
  items: { title: string; weight_pct: number; score_pct: number | null }[];
}

export interface CourseCard {
  course_id: string;
  code: string;
  name: string;
  instructor: string;
  signals: Record<"score_ratio" | "lateness_h" | "activity_log" | "attendance_rate", CourseSignalData>;
  standing?: CourseStandingData;
}

export interface EvidenceItem {
  key: string;
  label: string;
  match: number;
  detail: string;
}

export interface RivalPattern {
  pattern: string;
  label: string;
  strength_label: string;
  why_lower: string;
}

export interface FindingDetail {
  id: string;
  state: string;
  primary_pattern: string | null;
  primary_label: string | null;
  secondary_pattern: string | null;
  secondary_label: string | null;
  course_id: string | null;
  course_name: string;
  strength_label: string;
  onset_at: string | null;
  onset_label: string | null;
  summary_text: string;
  ranked_patterns: { pattern: string; label: string; strength_label: string }[];
  evidence_ledger: {
    support: EvidenceItem[];
    counter_evidence: EvidenceItem[];
    pass_mark_notes?: PassMarkNote[];
    self_report?: string | null;
  };
  rivals: RivalPattern[];
  what_would_change_this: string[];
  open_question: OpenQuestion | null;
  is_resolved: boolean;
  resolved_at: string | null;
  updated_at: string | null;
}

export interface TwoWeekStep {
  step: number;
  assessment_id: string;
  title: string;
  course_id: string;
  course_name: string;
  due_at: string;
  due_label: string;
  weight_pct: number;
}

export interface RunwayData {
  finding_id: string;
  course_id: string | null;
  course_name: string;
  calculation_note: string;
  baseline_band: {
    mu_pct: number;
    threshold_pct: number;
    low_pct: number;
    high_pct: number;
    threshold_text: string;
  };
  target_pct: number;
  current_standing_pct: number;
  resulting_standing_pct: number;
  completed_weight_pct: number;
  lands_in_usual_range: boolean;
  next_assessment: {
    assessment_id: string;
    title: string;
    weight_pct: number;
    due_at: string;
    due_label: string;
  } | null;
  two_week_plan: TwoWeekStep[];
}

export interface AcademicHealthPayload {
  courses: CourseCard[];
  load_index: {
    median_load_pct: number;
    points: SignalPoint[];
    chart_meta?: ChartMeta;
  };
  finding: FindingDetail | null;
  runway: RunwayData | null;
}

export interface ActionItemData {
  id: string;
  finding_id: string;
  action_code: string;
  pattern: string;
  route: "self" | "resource" | "human";
  title: string;
  body: string;
  why_this_fits: string;
  effort_minutes: number;
  target_signals: string[];
  course_id: string | null;
  course_name: string | null;
  status: string;
  is_primary: boolean;
  recovery_status: string | null;
  recovery_label: string | null;
  completed_at: string | null;
  created_at: string | null;
  trend_signal?: string;
  trend_points?: SignalPoint[];
  action_marker_label?: string | null;
  chart_meta?: ChartMeta;
}

export interface CapsuleAccessEntry {
  id: number;
  accessed_at: string;
  viewer_context: string;
  sections_shared: string[];
}

export interface CapsuleRecord {
  id: string;
  token: string;
  title: string;
  sections: string[];
  expires_at: string;
  view_limit: number | null;
  view_count: number;
  revoked: boolean;
  created_at: string;
  access_log: CapsuleAccessEntry[];
}

export interface ActionPlanPayload {
  primary_action: ActionItemData | null;
  secondary_actions: ActionItemData[];
  p2_plan: TwoWeekStep[];
  human_route: {
    recommended: boolean;
    reason: string;
    contacts: { role: string; name: string; note: string }[];
  };
  capsules: CapsuleRecord[];
}

export interface CheckinCalendarItem {
  week_label: string;
  week_start: string;
  submitted: boolean;
  direction: string;
}

export interface ProgressPayload {
  completed_actions: ActionItemData[];
  resolved_findings: FindingDetail[];
  episode_timeline: { timestamp: string; kind: string; title: string }[];
  checkin_calendar?: CheckinCalendarItem[];
}

export interface SyncRunData {
  id: string;
  trigger_type: string;
  status: string;
  fetched_count: number;
  accepted_count: number;
  duplicate_count: number;
  rejected_count: number;
  error_detail: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface DeadLetterData {
  id: string;
  event_type: string;
  failure_reason: string;
  replayed: boolean;
  created_at: string;
  payload: Record<string, unknown>;
}

export interface IntegrationData {
  id: string;
  provider: string;
  display_name: string;
  base_url: string;
  scopes: string[];
  status: string;
  last_synced_at: string | null;
  runs: SyncRunData[];
  dead_letters: DeadLetterData[];
}

export interface MappingSpec {
  provider: string;
  display_name: string;
  auth_mode: string;
  scopes: string[];
  mappings: Record<string, { source_endpoint: string; fields: Record<string, string> }>;
}

export interface IntegrationsPayload {
  integrations: IntegrationData[];
  mappings: MappingSpec[];
  campus_lms_url: string;
}

export interface DemoPersona {
  id: string;
  name: string;
  email: string;
  token: string;
  state: string;
  primary_pattern: string | null;
}

export interface AdaptiveFormSpec {
  core_items: string[];
  extra_items_shown: boolean;
  shown_items: string[];
  financial_strain_enabled: boolean;
  reason: string;
  checkin_number: number;
}

export interface WellbeingCheckinRow {
  id: string;
  week_start: string;
  stress: number | null;
  overwhelm: number | null;
  connection: number | null;
  routine: number | null;
  financial_strain: number | null;
  wants_support: boolean;
  has_note: boolean;
  source: "Demo history" | "Your check-in" | "Student Services desk" | "Imported file";
}

export interface YourOptionDesk {
  id: string;
  department: string;
  name: string;
  purpose: string;
  hours: string;
  location: string;
  category: string;
  open_now: boolean;
  why_seeing_this: string;
}

export interface OfficerReviewNotice {
  id: string;
  status: string;
  trigger_source: string;
  notice: string;
  target_desk: string | null;
  case_number: string | null;
  assigned_owner: string | null;
  created_at: string;
}

export interface UrgentRequestRecord {
  id: string;
  status: string;
  created_at: string;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  action_note: string | null;
  acknowledgement_label: string;
}

export interface JourneyStepData {
  key: string;
  label: string;
  completed: boolean;
  current: boolean;
  days: number;
  exceeded_typical: boolean;
}

export interface UiConfigPayload {
  checkin_scales: Record<string, { label: string; low_label: string; high_label: string; values: number[] }>;
  help_topic_options: { key: string; label: string }[];
  capsule_sections: { key: string; label: string; default_checked: boolean; wellbeing_only: boolean }[];
  consent_scopes?: { scope: string; label: string; default_on: boolean; description: string }[];
  integration_scopes: { id: string; label: string }[];
  journey_steps: { key: string; label: string }[];
  closure_options: { question: string; choices: { key: string; label: string }[] };
  tour_steps: { step: number; title: string; body: string }[];
  allowed_sources: string[];
  defaults: {
    capsule_title: string;
    capsule_expires_hours: number;
    capsule_view_limit: number;
    capsule_max_expires_hours: number;
  };
  desks: CampusDeskData[];
  student_messages: Record<string, string>;
  helpline_notice: string;
}

export interface GlanceChartPoint {
  week_label: string;
  week_start: string;
  value: number | null;
  band_low: number;
  band_high: number;
  is_onset: boolean;
}

export interface GlanceChartData {
  metric: string;
  label: string;
  direction: string;
  title: string;
  caption: string;
  info: string;
  unit_label: string;
  band_low: number;
  band_high: number;
  points: GlanceChartPoint[];
}

export interface WellbeingHomePayload {
  adaptive_form: AdaptiveFormSpec;
  what_we_noticed: {
    finding_id: string;
    state: string;
    primary_pattern: string | null;
    patterns: string[];
    strength_label: string;
    onset_at: string | null;
    summary: string;
    statements: string[];
    watching_notes: string[];
    context_link: string | null;
    academic_context: string | null;
    trend_status: string | null;
    clarifying_answer: string | null;
    source: "Demo history" | "Your check-in" | "Student Services desk" | "Imported file";
  } | null;
  clarifying_question: {
    finding_id: string;
    question_id: string;
    prompt: string;
    selected_option: string | null;
    options: { key: string; label: string }[];
  } | null;
  routed_suggestion: {
    department: string;
    label: string;
  } | null;
  latest_help_topic?: string | null;
  your_options?: YourOptionDesk[];
  officer_reviews?: OfficerReviewNotice[];
  urgent_requests?: UrgentRequestRecord[];
  series?: Record<string, { week_start: string; value: number; baseline_mu: number; baseline_sigma: number; in_alarm: boolean }[]>;
  glance_charts?: GlanceChartData[];
  recent_checkins: WellbeingCheckinRow[];
  helpline_notice: string;
}

export interface SupportRequestEventData {
  id: number;
  event_type: string;
  occurred_at: string;
  department: string;
  detail: string;
  source: string;
}

export interface SupportRequestData {
  id: string;
  student_id: string;
  department: string;
  category: string;
  status: string;
  assignee?: string;
  followup_due_at?: string | null;
  created_at: string;
  first_response_at: string | null;
  reply_status: string;
  days_open: number;
  redirected_count: number;
  typical_first_response_days: number | null;
  journey_steps?: JourneyStepData[];
  closure_pending?: boolean;
  closure_answer?: string | null;
  closure_outcome?: string | null;
  closure_prompt?: string;
  closure_choices?: { key: string; label: string }[];
  capsule_id: string | null;
  capsule_sections: string[];
  capsule_access_log: CapsuleAccessEntry[];
  can_followup: boolean;
  next_followup_at: string | null;
  source: string;
  events: SupportRequestEventData[];
}

export interface UrgentCreateResponse extends UrgentRequestRecord {
  not_monitored_notice: string;
  emergency_steps: string[];
  helplines: HelplinesPayload["helplines"];
}

export interface CampusDeskData {
  id: string;
  department: string;
  name: string;
  category: string;
  location: string;
  hours: string;
  description: string;
  purpose?: string;
  categories?: { key: string; label: string }[];
  recommended: boolean;
  open_now: boolean;
  typical_first_response_days: number | null;
}

export interface HelplinesPayload {
  notice: string;
  emergency_steps: string[];
  helplines: {
    id: string;
    name: string;
    availability: string;
    description: string;
    number: string;
    number_placeholder: string;
  }[];
}

export interface PrivacyOverviewPayload {
  consents: {
    scope: string;
    label?: string;
    active: boolean;
    description: string;
    default_on?: boolean;
    granted_at: string | null;
    revoked_at: string | null;
  }[];
  financial_strain_enabled: boolean;
  retention_days: number;
  stored_counts: Record<string, number>;
  who_can_see_what: { role: string; access: string }[];
}
