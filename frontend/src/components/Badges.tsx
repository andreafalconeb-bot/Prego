import type { DetectionOutcome, VisitStatus } from "../api/types";

const STATUS_LABELS: Record<VisitStatus, string> = {
  OPEN: "Dentro",
  EXITED: "Salió",
  CANCELLED: "Anulada",
};

export function StatusBadge({ status }: { status: VisitStatus }) {
  return <span className={`badge ${status === "OPEN" ? "open" : "exited"}`}>{STATUS_LABELS[status]}</span>;
}

export function AnomalyBadge({ anomaly }: { anomaly: boolean }) {
  if (!anomaly) return null;
  return <span className="badge anomaly">Anomalía</span>;
}

const OUTCOME_LABELS: Record<DetectionOutcome, string> = {
  NEW_ENTRY: "Entrada nueva",
  SAME_STAY_REENTRY: "Reingreso (misma estadía)",
  EXIT: "Salida",
  DUPLICATE_ENTRY_ANOMALY: "Entrada duplicada (anomalía)",
  EXIT_WITHOUT_ENTRY_ANOMALY: "Salida sin entrada (anomalía)",
  MANUAL_OVERRIDE: "Override manual (anomalía)",
  CANCELLED_QUICK_EXIT: "Anulada (salida rápida, sin cobro)",
};

export function OutcomeBadge({ outcome }: { outcome: DetectionOutcome }) {
  const isAnomaly = outcome.includes("ANOMALY") || outcome === "MANUAL_OVERRIDE";
  const isReentry = outcome === "SAME_STAY_REENTRY";
  const isCancelled = outcome === "CANCELLED_QUICK_EXIT";
  const cls = isAnomaly ? "anomaly" : isCancelled ? "info" : isReentry ? "warn" : outcome === "NEW_ENTRY" ? "open" : "exited";
  return <span className={`badge ${cls}`}>{OUTCOME_LABELS[outcome]}</span>;
}

export function Plate({ value }: { value: string }) {
  return <span className="plate">{value}</span>;
}
