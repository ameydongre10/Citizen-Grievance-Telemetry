import type {
  ApiErrorBody,
  AuthTokenResponse,
  BridgeSyncResponse,
  ComplaintCreateResponse,
  DashboardMapResponse,
  DashboardSummaryResponse,
  DemoAdvanceClockResponse,
  DemoResetResponse,
  DetachComplaintResponse,
  FilingJobItem,
  IncidentDetailResponse,
  IncidentListItem,
  IncidentListResponse,
  IncidentMutationResponse,
  MergeIncidentsResponse,
  MockPortalSubmission,
  OtpRequestResponse,
  TrackingResponse,
  WardGeoJsonCollection,
  WardLeaderboardEntry,
  WardLookupResponse,
} from "./types";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string>;

  constructor(
    status: number,
    code: string,
    message: string,
    fields: Record<string, string> = {}
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

async function parseResponse<T>(res: Response): Promise<T> {
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    if (!res.ok) {
      throw new ApiClientError(
        res.status,
        `HTTP_${res.status}`,
        "Server returned an invalid response"
      );
    }
    throw new ApiClientError(500, "INVALID_JSON", "Invalid JSON from server");
  }

  if (!res.ok) {
    const err = body as Partial<ApiErrorBody>;
    throw new ApiClientError(
      res.status,
      err.code ?? `HTTP_${res.status}`,
      err.message ?? "Request failed",
      err.fields ?? {}
    );
  }

  return body as T;
}

export async function lookupWard(
  lat: number,
  lng: number,
  signal?: AbortSignal
): Promise<WardLookupResponse> {
  const url = `${API_BASE_URL}/wards/lookup?lat=${encodeURIComponent(
    lat.toFixed(6)
  )}&lng=${encodeURIComponent(lng.toFixed(6))}`;
  const res = await fetch(url, { cache: "no-store", signal });
  return parseResponse<WardLookupResponse>(res);
}

export async function requestOtp(phone: string): Promise<OtpRequestResponse> {
  const res = await fetch(`${API_BASE_URL}/auth/otp/request`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone }),
  });
  return parseResponse<OtpRequestResponse>(res);
}

export async function verifyOtp(
  phone: string,
  code: string
): Promise<AuthTokenResponse> {
  const res = await fetch(`${API_BASE_URL}/auth/otp/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phone, code }),
  });
  return parseResponse<AuthTokenResponse>(res);
}

export function getPhotoUrl(photoId: string): string {
  return `${API_BASE_URL}/photos/${encodeURIComponent(photoId)}`;
}

export async function fetchTracking(
  token: string,
  accessToken?: string | null
): Promise<TrackingResponse> {
  const headers: Record<string, string> = {};
  if (accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }
  const res = await fetch(
    `${API_BASE_URL}/track/${encodeURIComponent(token)}`,
    {
      cache: "no-store",
      headers,
    }
  );
  return parseResponse<TrackingResponse>(res);
}

export async function submitVerification(
  incidentId: string,
  accessToken: string,
  formData: FormData
): Promise<IncidentMutationResponse> {
  const res = await fetch(
    `${API_BASE_URL}/incidents/${encodeURIComponent(incidentId)}/verify`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: formData,
    }
  );
  return parseResponse<IncidentMutationResponse>(res);
}

export async function submitComplaint(
  accessToken: string,
  formData: FormData
): Promise<ComplaintCreateResponse> {
  const res = await fetch(`${API_BASE_URL}/complaints`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
    body: formData,
  });
  return parseResponse<ComplaintCreateResponse>(res);
}

export async function officerLogin(
  email: string,
  password: string
): Promise<AuthTokenResponse> {
  const res = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  return parseResponse<AuthTokenResponse>(res);
}

export async function fetchFilingJobs(
  accessToken: string
): Promise<FilingJobItem[]> {
  const res = await fetch(`${API_BASE_URL}/gov-bridge/jobs`, {
    cache: "no-store",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  return parseResponse<FilingJobItem[]>(res);
}

export async function runFilingJobNow(
  jobId: string,
  accessToken: string
): Promise<FilingJobItem> {
  const res = await fetch(
    `${API_BASE_URL}/gov-bridge/jobs/${encodeURIComponent(jobId)}/run`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
    }
  );
  return parseResponse<FilingJobItem>(res);
}

export async function retryFilingJob(
  jobId: string,
  accessToken: string
): Promise<FilingJobItem> {
  const res = await fetch(
    `${API_BASE_URL}/gov-bridge/jobs/${encodeURIComponent(jobId)}/retry`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
    }
  );
  return parseResponse<FilingJobItem>(res);
}

export async function saveManualReference(
  jobId: string,
  externalReference: string,
  accessToken: string
): Promise<FilingJobItem> {
  const res = await fetch(
    `${API_BASE_URL}/gov-bridge/jobs/${encodeURIComponent(
      jobId
    )}/manual-reference`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ external_reference: externalReference }),
    }
  );
  return parseResponse<FilingJobItem>(res);
}

export async function syncGovBridge(
  accessToken: string
): Promise<BridgeSyncResponse> {
  const res = await fetch(`${API_BASE_URL}/gov-bridge/sync`, {
    method: "POST",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  return parseResponse<BridgeSyncResponse>(res);
}

export async function fetchJobScreenshotBlobUrl(
  jobId: string,
  accessToken: string
): Promise<string> {
  const res = await fetch(
    `${API_BASE_URL}/gov-bridge/screenshots/${encodeURIComponent(jobId)}`,
    {
      cache: "no-store",
      headers: { Authorization: `Bearer ${accessToken}` },
    }
  );
  if (!res.ok) {
    throw new ApiClientError(
      res.status,
      "SCREENSHOT_ERROR",
      "Could not load job screenshot"
    );
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export async function createMockSubmission(payload: {
  complaint_id: string;
  category: string;
  ward_name: string;
  description: string;
  location_text: string;
}): Promise<MockPortalSubmission> {
  const res = await fetch(`${API_BASE_URL}/mock-portal-api/submissions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseResponse<MockPortalSubmission>(res);
}

export async function searchMockSubmissions(
  query?: string
): Promise<MockPortalSubmission[]> {
  const qs = query ? `?q=${encodeURIComponent(query)}` : "";
  const res = await fetch(
    `${API_BASE_URL}/mock-portal-api/submissions${qs}`,
    { cache: "no-store" }
  );
  return parseResponse<MockPortalSubmission[]>(res);
}

export async function updateMockSubmissionStatus(
  referenceNumber: string,
  portalStatus: "SUBMITTED" | "IN_PROGRESS" | "RESOLVED"
): Promise<MockPortalSubmission> {
  const res = await fetch(
    `${API_BASE_URL}/mock-portal-api/submissions/${encodeURIComponent(
      referenceNumber
    )}/status`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ portal_status: portalStatus }),
    }
  );
  return parseResponse<MockPortalSubmission>(res);
}

export interface DashboardFilterParams {
  ward_id?: string;
  category?: string;
  status?: string;
  date_from?: string;
  date_to?: string;
}

function buildFilterQuery(filters: DashboardFilterParams): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.ward_id) params.set("ward_id", filters.ward_id);
  if (filters.category) params.set("category", filters.category);
  if (filters.status) params.set("status", filters.status);
  if (filters.date_from) params.set("date_from", filters.date_from);
  if (filters.date_to) params.set("date_to", filters.date_to);
  return params;
}

export async function fetchDashboardSummary(
  accessToken: string,
  filters: DashboardFilterParams
): Promise<DashboardSummaryResponse> {
  const qs = buildFilterQuery(filters).toString();
  const res = await fetch(
    `${API_BASE_URL}/dashboard/summary${qs ? `?${qs}` : ""}`,
    {
      cache: "no-store",
      headers: { Authorization: `Bearer ${accessToken}` },
    }
  );
  return parseResponse<DashboardSummaryResponse>(res);
}

export async function fetchDashboardMap(
  accessToken: string,
  filters: DashboardFilterParams & {
    min_lat?: number;
    max_lat?: number;
    min_lng?: number;
    max_lng?: number;
    limit?: number;
  }
): Promise<DashboardMapResponse> {
  const params = buildFilterQuery(filters);
  if (filters.min_lat !== undefined) params.set("min_lat", String(filters.min_lat));
  if (filters.max_lat !== undefined) params.set("max_lat", String(filters.max_lat));
  if (filters.min_lng !== undefined) params.set("min_lng", String(filters.min_lng));
  if (filters.max_lng !== undefined) params.set("max_lng", String(filters.max_lng));
  if (filters.limit !== undefined) params.set("limit", String(filters.limit));
  const qs = params.toString();
  const res = await fetch(
    `${API_BASE_URL}/dashboard/map${qs ? `?${qs}` : ""}`,
    {
      cache: "no-store",
      headers: { Authorization: `Bearer ${accessToken}` },
    }
  );
  return parseResponse<DashboardMapResponse>(res);
}

export async function fetchWardsGeoJson(
  accessToken: string,
  wardId?: string
): Promise<WardGeoJsonCollection> {
  const qs = wardId ? `?ward_id=${encodeURIComponent(wardId)}` : "";
  const res = await fetch(`${API_BASE_URL}/wards/geojson${qs}`, {
    cache: "no-store",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  return parseResponse<WardGeoJsonCollection>(res);
}

export async function fetchWardLeaderboard(): Promise<WardLeaderboardEntry[]> {
  const res = await fetch(`${API_BASE_URL}/wards/leaderboard`, {
    cache: "no-store",
  });
  return parseResponse<WardLeaderboardEntry[]>(res);
}

export async function fetchIncidents(
  accessToken: string,
  filters: DashboardFilterParams & { page?: number; page_size?: number }
): Promise<IncidentListResponse> {
  const params = buildFilterQuery(filters);
  if (filters.page !== undefined) params.set("page", String(filters.page));
  if (filters.page_size !== undefined)
    params.set("page_size", String(filters.page_size));
  const qs = params.toString();
  const res = await fetch(`${API_BASE_URL}/incidents${qs ? `?${qs}` : ""}`, {
    cache: "no-store",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  return parseResponse<IncidentListResponse>(res);
}

export async function fetchIncidentDetail(
  incidentId: string,
  accessToken: string
): Promise<IncidentDetailResponse> {
  const res = await fetch(
    `${API_BASE_URL}/incidents/${encodeURIComponent(incidentId)}`,
    {
      cache: "no-store",
      headers: { Authorization: `Bearer ${accessToken}` },
    }
  );
  return parseResponse<IncidentDetailResponse>(res);
}

export async function fetchEscalations(
  accessToken: string,
  filters: DashboardFilterParams
): Promise<IncidentListItem[]> {
  const qs = buildFilterQuery(filters).toString();
  const res = await fetch(
    `${API_BASE_URL}/escalations${qs ? `?${qs}` : ""}`,
    {
      cache: "no-store",
      headers: { Authorization: `Bearer ${accessToken}` },
    }
  );
  return parseResponse<IncidentListItem[]>(res);
}

export async function assignIncident(
  incidentId: string,
  version: number,
  accessToken: string
): Promise<IncidentMutationResponse> {
  const res = await fetch(
    `${API_BASE_URL}/incidents/${encodeURIComponent(incidentId)}/assign`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ version }),
    }
  );
  return parseResponse<IncidentMutationResponse>(res);
}

export async function resolveIncident(
  incidentId: string,
  version: number,
  afterPhoto: File,
  accessToken: string
): Promise<IncidentMutationResponse> {
  const form = new FormData();
  form.set("version", String(version));
  form.set("photo", afterPhoto);
  const res = await fetch(
    `${API_BASE_URL}/incidents/${encodeURIComponent(incidentId)}/resolve`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}` },
      body: form,
    }
  );
  return parseResponse<IncidentMutationResponse>(res);
}

export async function rejectIncident(
  incidentId: string,
  version: number,
  reason: string,
  accessToken: string
): Promise<IncidentMutationResponse> {
  const res = await fetch(
    `${API_BASE_URL}/incidents/${encodeURIComponent(incidentId)}/reject`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ version, reason }),
    }
  );
  return parseResponse<IncidentMutationResponse>(res);
}

export async function detachComplaint(
  incidentId: string,
  complaintId: string,
  version: number,
  reason: string,
  accessToken: string
): Promise<DetachComplaintResponse> {
  const res = await fetch(
    `${API_BASE_URL}/incidents/${encodeURIComponent(incidentId)}/detach`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ complaint_id: complaintId, version, reason }),
    }
  );
  return parseResponse<DetachComplaintResponse>(res);
}

export async function mergeIncidents(
  sourceIncidentId: string,
  sourceVersion: number,
  targetIncidentId: string,
  targetVersion: number,
  reason: string,
  accessToken: string
): Promise<MergeIncidentsResponse> {
  const res = await fetch(`${API_BASE_URL}/incidents/merge`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({
      source_incident_id: sourceIncidentId,
      source_version: sourceVersion,
      target_incident_id: targetIncidentId,
      target_version: targetVersion,
      reason,
    }),
  });
  return parseResponse<MergeIncidentsResponse>(res);
}

export async function advanceDemoClock(
  hours: number,
  accessToken: string
): Promise<DemoAdvanceClockResponse> {
  const res = await fetch(`${API_BASE_URL}/demo/advance-clock`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ hours }),
  });
  return parseResponse<DemoAdvanceClockResponse>(res);
}

export async function resetDemoData(
  accessToken: string
): Promise<DemoResetResponse> {
  const res = await fetch(`${API_BASE_URL}/demo/reset`, {
    method: "POST",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  return parseResponse<DemoResetResponse>(res);
}

export async function checkApiHealth(): Promise<{
  status: string;
  database: string;
}> {
  const res = await fetch(`${API_BASE_URL}/health`, { cache: "no-store" });
  return parseResponse<{ status: string; database: string }>(res);
}
