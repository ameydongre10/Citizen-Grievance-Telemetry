export type Category =
  | "garbage"
  | "water_sewage"
  | "pothole"
  | "streetlight"
  | "other";

export type Urgency = "Low" | "Medium" | "High" | "Critical";

export type WorkflowStatus =
  | "SUBMITTED"
  | "ASSIGNED"
  | "RESOLVED_PENDING_VERIFICATION"
  | "VERIFIED_CLOSED"
  | "UNVERIFIED_CLOSED"
  | "REOPENED"
  | "REJECTED";

export type FilingStatus =
  | "NOT_STARTED"
  | "QUEUED"
  | "FILED"
  | "FAILED"
  | "NEEDS_HUMAN";

export type SlaBand = "GREEN" | "AMBER" | "RED";

export interface ApiErrorBody {
  code: string;
  message: string;
  fields: Record<string, string>;
}

export interface WardSummary {
  id: string;
  code: string;
  name: string;
  is_sample: boolean;
}

export interface WardLookupResponse {
  assigned: boolean;
  ward: WardSummary | null;
}

export interface OtpRequestResponse {
  status: string;
  phone: string;
  expires_in_seconds: number;
  demo_mode: boolean;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user_id: string;
  role: string;
  ward_id: string | null;
  department: string | null;
}

export interface ComplaintCreateResponse {
  complaint_id: string;
  incident_id: string;
  tracking_token: string;
  status: WorkflowStatus;
  filing_status: FilingStatus;
  category: Category;
  urgency: Urgency;
  ward_id: string | null;
  needs_review: boolean;
  idempotent_replay: boolean;
  ai_used: boolean;
  ai_summary_en: string | null;
  created_at: string;
}

export interface TimelineEventItem {
  id: string;
  from_status: string | null;
  to_status: string;
  reason: string | null;
  created_at: string;
}

export interface SlaSummary {
  elapsed_seconds: number;
  allowed_seconds: number;
  percent: number;
  band: SlaBand;
  auto_escalated: boolean;
  is_clock_stopped: boolean;
}

export interface ImpactResponse {
  distinct_citizens: number;
  score: number;
  is_hotspot: boolean;
}

export interface PhotoSummary {
  id: string;
  photo_type: "before" | "after";
  created_at: string;
}

export interface VerificationSummary {
  confirm_count: number;
  reject_count: number;
  distinct_reporters: number;
  required_rejects_without_photo: number;
  window_ends_at: string | null;
  viewer_is_reporter: boolean | null;
  viewer_already_voted: boolean | null;
}

export interface TrackingResponse {
  tracking_token: string;
  complaint_text: string;
  filing_status: FilingStatus;
  external_reference: string | null;
  filing_last_error: string | null;
  incident_id: string;
  category: Category;
  urgency: Urgency;
  status: WorkflowStatus;
  rejection_reason: string | null;
  resolve_attempt: number;
  ward: WardSummary | null;
  sla: SlaSummary;
  impact: ImpactResponse;
  verification_summary: VerificationSummary;
  photos: PhotoSummary[];
  timeline: TimelineEventItem[];
  created_at: string;
  resolved_at: string | null;
  closed_at: string | null;
}

export interface IncidentMutationResponse {
  id: string;
  status: WorkflowStatus;
  version: number;
  assigned_officer_id: string | null;
  resolve_attempt: number;
  resolved_at: string | null;
  closed_at: string | null;
  rejection_reason: string | null;
}

export interface MockPortalSubmission {
  id: string;
  reference_number: string;
  complaint_id: string;
  category: Category;
  ward_name: string;
  description: string;
  location_text: string;
  portal_status: "SUBMITTED" | "IN_PROGRESS" | "RESOLVED";
  created_at: string;
  updated_at: string;
}

export interface FilingJobItem {
  id: string;
  complaint_id: string;
  incident_id: string;
  status: FilingStatus;
  adapter_name: string;
  external_reference: string | null;
  attempt_count: number;
  last_error: string | null;
  has_screenshot: boolean;
  manual_payload: {
    copy_text?: string;
    complaint_id?: string;
    category?: string;
    ward_name?: string;
    coordinates?: string;
  } | null;
  portal_status: string | null;
  next_retry_at: string | null;
  last_synced_at: string | null;
  category: Category;
  incident_status: WorkflowStatus;
  ward_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface BridgeSyncResponse {
  checked_count: number;
  moved_to_verification_count: number;
}

export interface DashboardSummaryResponse {
  open_count: number;
  at_risk_count: number;
  breached_count: number;
  fake_closures_count: number;
  generated_at_utc: string;
}

export interface MapIncidentPin {
  id: string;
  lat: number;
  lng: number;
  category: Category;
  urgency: Urgency;
  status: WorkflowStatus;
  sla_band: SlaBand;
  sla_percent: number;
  distinct_citizens: number;
  is_hotspot: boolean;
  ward_id: string | null;
  created_at: string;
}

export interface DashboardMapResponse {
  pins: MapIncidentPin[];
  total_in_bounds: number;
  truncated: boolean;
  generated_at_utc: string;
}

export interface IncidentListItem {
  id: string;
  ward_id: string | null;
  category: Category;
  urgency: Urgency;
  status: WorkflowStatus;
  version: number;
  sla_hours: number;
  sla_escalated: boolean;
  sla: SlaSummary;
  impact: ImpactResponse;
  needs_review: boolean;
  assigned_officer_id: string | null;
  created_at: string;
  resolved_at: string | null;
  updated_at: string;
}

export interface IncidentListResponse {
  items: IncidentListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface IncidentComplaintItem {
  id: string;
  citizen_id: string;
  lat: number;
  lng: number;
  gps_accuracy_m: number | null;
  text: string;
  status: WorkflowStatus;
  filing_status: FilingStatus;
  needs_review: boolean;
  tracking_token: string;
  created_at: string;
}

export interface IncidentDetailResponse extends IncidentListItem {
  ward: WardSummary | null;
  anchor_lat: number | null;
  anchor_lng: number | null;
  rejection_reason: string | null;
  review_reason: string | null;
  related_incident_id: string | null;
  link_type: string | null;
  resolve_attempt: number;
  escalated_at: string | null;
  escalation_count: number;
  ai_summary_en: string | null;
  ai_category: string | null;
  ai_confidence: number | null;
  closed_at: string | null;
  photos: PhotoSummary[];
  timeline: TimelineEventItem[];
  complaints: IncidentComplaintItem[];
}

export interface DetachComplaintResponse {
  source_incident_id: string;
  source_version: number;
  new_incident_id: string;
  complaint_id: string;
}

export interface MergeIncidentsResponse {
  source_incident_id: string;
  target_incident_id: string;
  target_version: number;
  moved_complaints_count: number;
}

export interface WardLeaderboardEntry {
  ward: WardSummary;
  rank: number | null;
  total_items: number;
  score: number | null;
  display_label: string;
  speed_score: number | null;
  sla_compliance_score: number | null;
  verification_pass_rate_score: number | null;
  fake_closures: number;
  false_closure_rate: number | null;
  penalty_points: number;
  missing_factors: string[];
}

export interface WardGeoJsonFeature {
  type: "Feature";
  properties: {
    id: string;
    code: string;
    name: string;
    is_sample: boolean;
  };
  geometry: {
    type: string;
    coordinates: number[][][] | number[][][][];
  };
}

export interface WardGeoJsonCollection {
  type: "FeatureCollection";
  features: WardGeoJsonFeature[];
}

export interface DemoAdvanceClockResponse {
  shifted_hours: number;
  escalated_count: number;
  auto_closed_count: number;
}

export interface DemoResetResponse {
  status: string;
  message: string;
}
