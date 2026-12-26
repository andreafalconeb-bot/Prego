export type CameraRole = "ENTRY" | "EXIT" | "GENERAL";
export type Direction = "IN" | "OUT";
export type VisitStatus = "OPEN" | "EXITED" | "CANCELLED";
export type DetectionOutcome =
  | "NEW_ENTRY"
  | "SAME_STAY_REENTRY"
  | "EXIT"
  | "DUPLICATE_ENTRY_ANOMALY"
  | "EXIT_WITHOUT_ENTRY_ANOMALY"
  | "MANUAL_OVERRIDE"
  | "CANCELLED_QUICK_EXIT";
export type UserRole = "ADMIN" | "OPERATOR";

export interface User {
  id: number;
  username: string;
  full_name: string | null;
  role: UserRole;
  active: boolean;
}

export interface Camera {
  id: number;
  name: string;
  role: CameraRole;
  location: string | null;
  stream_url: string | null;
  active: boolean;
  webhook_token: string | null;
  created_at: string;
}

export interface DetectionEvent {
  id: number;
  visit_id: number | null;
  camera_id: number;
  direction: Direction;
  plate_raw: string;
  confidence: number | null;
  photo_path: string | null;
  outcome: DetectionOutcome;
  detected_at: string;
  operator_username: string | null;
  override_reason: string | null;
}

export interface Visit {
  id: number;
  plate: string;
  status: VisitStatus;
  entry_time: string;
  exit_time: string | null;
  entry_camera_id: number | null;
  exit_camera_id: number | null;
  ticket_number: string | null;
  ticket_printed: boolean;
  ticket_printed_at: string | null;
  reentry_count: number;
  anomaly: boolean;
  anomaly_note: string | null;
  paid_at_entry: boolean;
  exit_authorized_until: string | null;
  subscriber_group_id: number | null;
  subscriber_group_name: string | null;
  subscriber_over_capacity: boolean;
  expected_amount: number | null;
}

export interface VisitDetail extends Visit {
  detection_events: DetectionEvent[];
}

export interface Settings {
  parking_name: string;
  address: string | null;
  reentry_threshold_minutes: number;
  timezone: string;
  printer_enabled: boolean;
  printer_connection_type: string;
  printer_target: string | null;
  pay_on_entry_enabled: boolean;
  quick_exit_grace_minutes: number;
  subscriber_over_capacity_grace_minutes: number;
  tariff_first_block_minutes: number;
  tariff_first_block_amount: number;
  tariff_fraction_minutes: number;
  tariff_fraction_amount: number;
  tariff_daily_cap_amount: number;
}

export interface TicketCharge {
  id: number;
  ticket_number: string | null;
  plate: string;
  amount: number;
  charged_at: string;
  charged_by: string | null;
  notes: string | null;
  matched_visit_id: number | null;
}

export interface AuditReport {
  start: string;
  end: string;
  total_charged: number;
  matched_count: number;
  visits_without_charge: Visit[];
  charges_without_visit: TicketCharge[];
  matched: { visit: Visit; charge: TicketCharge }[];
}

export interface DashboardData {
  vehicles_inside: number;
  entries_today: number;
  exits_today: number;
  tickets_printed_today: number;
  reentries_today: number;
  anomalies_today: number;
}

export interface VideoFrameCandidate {
  plate: string;
  confidence: number;
}

export interface VideoAnalyzeFrame {
  frame_index: number;
  timestamp_seconds: number | null;
  thumbnail_data_url: string;
  candidates: VideoFrameCandidate[];
}

export interface VideoAnalyzeResponse {
  frames: VideoAnalyzeFrame[];
  engine_note: string;
}

export type SubscriberSchedule = "ALL_DAY" | "DAY" | "NIGHT";

export interface SubscriberPlate {
  id: number;
  plate: string;
  label: string | null;
  active: boolean;
}

export interface SubscriberGroup {
  id: number;
  name: string;
  spot_count: number;
  schedule: SubscriberSchedule;
  day_start: string | null;
  day_end: string | null;
  active: boolean;
  notes: string | null;
  created_at: string;
  plates: SubscriberPlate[];
  occupied_count: number;
  per_spot_monthly_fee: number;
  extra_plate_monthly_fee: number;
  monthly_fee: number;
}

export interface DisplayState {
  parking_name: string;
  camera_role: CameraRole;
  has_data: boolean;
  plate: string | null;
  entry_time: string | null;
  exit_time: string | null;
  detected_at: string | null;
  paid_at_entry: boolean;
  exit_authorized_until: string | null;
  subscriber_group_name: string | null;
  subscriber_over_capacity: boolean;
  subscriber_over_capacity_grace_minutes: number;
}
