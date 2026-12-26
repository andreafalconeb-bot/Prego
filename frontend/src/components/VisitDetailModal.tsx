import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, fetchEventPhotoUrl, fetchSettings, fetchVisitDetail, payAtEntry } from "../api/client";
import type { Settings, VisitDetail } from "../api/types";
import { formatDateTime, formatDuration } from "../utils/format";
import { AnomalyBadge, OutcomeBadge, Plate, StatusBadge } from "./Badges";

export function VisitDetailModal({ visitId, onClose }: { visitId: number; onClose: () => void }) {
  const [visit, setVisit] = useState<VisitDetail | null>(null);
  const [photos, setPhotos] = useState<Record<number, string>>({});
  const [settings, setSettings] = useState<Settings | null>(null);

  const [payNotes, setPayNotes] = useState("");
  const [paySubmitting, setPaySubmitting] = useState(false);
  const [payError, setPayError] = useState<string | null>(null);

  function load() {
    fetchVisitDetail(visitId).then((v) => {
      setVisit(v);
      v.detection_events.forEach((event) => {
        if (!event.photo_path) return;
        fetchEventPhotoUrl(event.id)
          .then((url) => {
            setPhotos((prev) => ({ ...prev, [event.id]: url }));
          })
          .catch(() => {});
      });
    });
  }

  useEffect(() => {
    load();
    fetchSettings().then(setSettings);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visitId]);

  async function submitPayAtEntry(e: FormEvent) {
    e.preventDefault();
    setPayError(null);
    setPaySubmitting(true);
    try {
      await payAtEntry(visitId, { notes: payNotes || undefined });
      setPayNotes("");
      load();
    } catch (err) {
      setPayError(err instanceof ApiError ? err.message : "No se pudo registrar el pago");
    } finally {
      setPaySubmitting(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div>
            <div className="section-title" style={{ marginBottom: 4 }}>
              {visit ? <Plate value={visit.plate} /> : "Cargando..."}
            </div>
            {visit && (
              <div style={{ display: "flex", gap: 6 }}>
                <StatusBadge status={visit.status} />
                <AnomalyBadge anomaly={visit.anomaly} />
              </div>
            )}
          </div>
          <button className="close-btn" onClick={onClose} aria-label="Cerrar">
            ×
          </button>
        </div>

        {visit && (
          <>
            <dl className="kv" style={{ marginBottom: 20 }}>
              <dt>Entrada</dt>
              <dd>{formatDateTime(visit.entry_time)}</dd>
              <dt>Salida</dt>
              <dd>{formatDateTime(visit.exit_time)}</dd>
              <dt>Duración</dt>
              <dd>{formatDuration(visit.entry_time, visit.exit_time)}</dd>
              <dt>N° Ticket</dt>
              <dd>{visit.ticket_number || "—"}</dd>
              <dt>Ticket impreso</dt>
              <dd>{visit.ticket_printed ? "Sí" : "No"}</dd>
              <dt>Reingresos</dt>
              <dd>{visit.reentry_count}</dd>
              {visit.subscriber_group_name && (
                <>
                  <dt>Abonado</dt>
                  <dd>{visit.subscriber_group_name}</dd>
                </>
              )}
              {visit.expected_amount != null && (
                <>
                  <dt>Monto esperado</dt>
                  <dd>
                    {visit.expected_amount === 0
                      ? "$0.00 (cubierto por cuota de abonado o visita anulada)"
                      : `$${visit.expected_amount.toFixed(2)}`}
                  </dd>
                </>
              )}
              {visit.anomaly && (
                <>
                  <dt>Nota</dt>
                  <dd>{visit.anomaly_note}</dd>
                </>
              )}
            </dl>

            {visit.status === "OPEN" && visit.paid_at_entry && (
              <p className="hint-text" style={{ marginBottom: 20 }}>
                Pagado al llegar. Autorizado para una salida automática hasta las{" "}
                {formatDateTime(visit.exit_authorized_until)}.
              </p>
            )}

            {visit.status === "OPEN" && !visit.paid_at_entry && settings?.pay_on_entry_enabled && (
              <form
                onSubmit={submitPayAtEntry}
                style={{ display: "flex", gap: 10, alignItems: "flex-end", flexWrap: "wrap", marginBottom: 20 }}
              >
                <div className="field" style={{ maxWidth: 140 }}>
                  <label>Monto (tope diario)</label>
                  <input value={settings ? `$${settings.tariff_daily_cap_amount.toFixed(2)}` : "—"} disabled />
                </div>
                <div className="field" style={{ flex: 1, minWidth: 160 }}>
                  <label>Notas (opcional)</label>
                  <input value={payNotes} onChange={(e) => setPayNotes(e.target.value)} />
                </div>
                <button className="btn" type="submit" disabled={paySubmitting}>
                  {paySubmitting ? "Registrando..." : "Marcar pagado al llegar"}
                </button>
                {payError && <div className="error-text" style={{ width: "100%" }}>{payError}</div>}
              </form>
            )}

            <div className="section-title">Historial de detecciones</div>
            <div className="timeline">
              {visit.detection_events.map((event) => (
                <div className="timeline-item" key={event.id}>
                  {photos[event.id] ? (
                    <img src={photos[event.id]} alt={`Foto ${event.plate_raw}`} />
                  ) : (
                    <div className="timeline-item img" />
                  )}
                  <div className="meta">
                    <strong>{formatDateTime(event.detected_at)}</strong>
                    <span>{event.direction === "IN" ? "Entrada" : "Salida"}</span>
                    <OutcomeBadge outcome={event.outcome} />
                    {event.confidence != null && (
                      <span className="muted">Confianza: {(event.confidence * 100).toFixed(0)}%</span>
                    )}
                    {event.outcome === "MANUAL_OVERRIDE" && (
                      <span className="muted">
                        Operador: {event.operator_username || "—"} · Motivo: {event.override_reason}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
