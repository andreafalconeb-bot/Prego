import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { fetchDisplayState } from "../api/client";
import type { DisplayState } from "../api/types";
import { formatDateTime, formatDuration } from "../utils/format";

const POLL_MS = 4000;

function useClock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000 * 15);
    return () => clearInterval(id);
  }, []);
  return now.toLocaleTimeString("es", { hour: "2-digit", minute: "2-digit" });
}

const IconCamera = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M4 7h3l1.5-2h7L17 7h3a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z" />
    <circle cx="12" cy="13" r="3.5" />
  </svg>
);

export function DisplayScreen() {
  const { cameraId } = useParams();
  const [state, setState] = useState<DisplayState | null>(null);
  const [error, setError] = useState(false);
  const clock = useClock();

  useEffect(() => {
    if (!cameraId) return;
    let cancelled = false;
    function poll() {
      fetchDisplayState(Number(cameraId))
        .then((s) => {
          if (!cancelled) {
            setState(s);
            setError(false);
          }
        })
        .catch(() => {
          if (!cancelled) setError(true);
        });
    }
    poll();
    const id = setInterval(poll, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [cameraId]);

  const accent = state?.camera_role === "EXIT" ? "var(--k-teal)" : "var(--k-amber)";

  return (
    <div className="kiosk" style={{ ["--k-accent" as string]: accent }}>
      <style>{`
        .kiosk{
          --k-bg: #0a0f1a;
          --k-page-bg: #050810;
          --k-panel: #10192b;
          --k-panel-2: #0d1524;
          --k-border: #22304a;
          --k-ink: #eef2fb;
          --k-ink-dim: #93a1bc;
          --k-ink-faint: #5c6b88;
          --k-amber: #f5a524;
          --k-teal: #2dd4bf;
          --k-display: 'Sora', system-ui, sans-serif;
          --k-body: 'IBM Plex Sans', system-ui, sans-serif;
          --k-mono: 'IBM Plex Mono', ui-monospace, monospace;

          position: fixed;
          inset: 0;
          background: radial-gradient(120% 140% at 15% 0%, var(--k-panel) 0%, var(--k-page-bg) 55%);
          color: var(--k-ink);
          font-family: var(--k-body);
          color-scheme: dark;
          display: flex;
          flex-direction: column;
        }
        .kiosk .topbar{
          display: flex;
          align-items: center;
          justify-content: space-between;
          padding: clamp(18px, 3vw, 36px) clamp(28px, 5vw, 64px) 0;
          font-family: var(--k-display);
        }
        .kiosk .brand{
          display: flex;
          align-items: center;
          gap: 12px;
          color: var(--k-ink-dim);
          font-size: clamp(14px, 1.8vw, 20px);
          font-weight: 600;
          letter-spacing: 0.02em;
          text-transform: uppercase;
        }
        .kiosk .brand .dot{ width: 11px; height: 11px; border-radius: 50%; background: var(--k-accent, var(--k-amber)); }
        .kiosk .clock{
          font-family: var(--k-mono);
          font-variant-numeric: tabular-nums;
          font-size: clamp(18px, 2.6vw, 28px);
          font-weight: 600;
        }
        .kiosk .view{
          flex: 1;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: clamp(14px, 2.4vw, 26px);
          padding: clamp(10px, 3vw, 30px) clamp(24px, 6vw, 80px) clamp(40px, 6vw, 80px);
          text-align: center;
        }
        .kiosk .plate-chip{
          font-family: var(--k-mono);
          font-weight: 600;
          font-size: clamp(48px, 10vw, 128px);
          letter-spacing: 0.06em;
          color: var(--k-ink);
          background: var(--k-panel);
          border: 3px solid var(--k-accent, var(--k-amber));
          border-radius: 20px;
          padding: 0.15em 0.55em 0.22em;
          line-height: 1;
        }
        .kiosk .meta-line{ font-size: clamp(16px, 2.4vw, 26px); color: var(--k-ink-dim); }
        .kiosk .meta-line strong{ color: var(--k-ink); font-weight: 600; font-variant-numeric: tabular-nums; }
        .kiosk .notice{ margin-top: clamp(8px, 1.6vw, 18px); max-width: 760px; }
        .kiosk .notice-title{
          font-family: var(--k-display);
          font-weight: 700;
          font-size: clamp(22px, 3.4vw, 36px);
          color: var(--k-amber);
          margin: 0 0 8px;
        }
        .kiosk .notice-body{ font-size: clamp(15px, 2vw, 22px); color: var(--k-ink-dim); line-height: 1.45; }
        .kiosk .tip{
          display: inline-flex;
          align-items: center;
          gap: 12px;
          margin-top: clamp(6px, 1.2vw, 14px);
          padding: 14px 24px;
          border-radius: 999px;
          background: var(--k-panel-2);
          border: 1px solid var(--k-border);
          font-size: clamp(14px, 1.8vw, 19px);
          max-width: 760px;
        }
        .kiosk .tip svg{ flex: none; width: 1.4em; height: 1.4em; color: var(--k-amber); }
        .kiosk .status-pill{
          display: inline-flex;
          align-items: center;
          gap: 10px;
          padding: 10px 22px;
          border-radius: 999px;
          font-family: var(--k-display);
          font-weight: 600;
          font-size: clamp(14px, 2vw, 20px);
        }
        .kiosk .status-pill.paid{ background: rgba(45,212,191,0.12); color: var(--k-teal); border: 1px solid rgba(45,212,191,0.4); }
        .kiosk .status-pill.pending{ background: rgba(245,165,36,0.12); color: var(--k-amber); border: 1px solid rgba(245,165,36,0.4); }
        .kiosk .status-pill .dot{ width: 9px; height: 9px; border-radius: 50%; background: currentColor; }
        .kiosk .goodbye{ font-family: var(--k-display); font-weight: 700; font-size: clamp(24px, 4vw, 40px); }
        .kiosk .alert{
          margin-top: clamp(8px, 1.6vw, 18px);
          max-width: 760px;
          background: rgba(211,61,61,0.12);
          border: 1px solid rgba(211,61,61,0.45);
          border-radius: 16px;
          padding: clamp(16px, 2.4vw, 28px);
        }
        .kiosk .alert-title{
          font-family: var(--k-display);
          font-weight: 700;
          font-size: clamp(20px, 3vw, 30px);
          color: #ff8080;
          margin: 0 0 8px;
        }
        .kiosk .alert-body{ font-size: clamp(15px, 2vw, 21px); color: var(--k-ink); line-height: 1.5; }
        .kiosk .alert-grace{ margin-top: 10px; font-size: clamp(13px, 1.6vw, 17px); color: var(--k-ink-dim); }
        .kiosk .idle{ color: var(--k-ink-faint); font-size: clamp(18px, 2.6vw, 28px); font-family: var(--k-display); font-weight: 600; }
      `}</style>

      <div className="topbar">
        <div className="brand">
          <span className="dot" />
          {state?.parking_name ?? "Estacionamiento"} · {state?.camera_role === "EXIT" ? "Salida" : "Entrada"}
        </div>
        <div className="clock">{clock}</div>
      </div>

      <div className="view">
        {error && <div className="idle">No se pudo conectar con el sistema.</div>}

        {!error && state && !state.has_data && <div className="idle">Esperando el próximo vehículo…</div>}

        {!error && state?.has_data && state.camera_role !== "EXIT" && (
          <>
            <div className="plate-chip">{state.plate}</div>
            <div className="meta-line">
              Entrada registrada: <strong>{formatDateTime(state.entry_time ?? state.detected_at)}</strong>
            </div>

            {state.subscriber_over_capacity ? (
              <div className="alert">
                <div className="alert-title">No hay cupo en tu grupo de abonados</div>
                <div className="alert-body">
                  {state.subscriber_group_name && <>El grupo "{state.subscriber_group_name}" </>}
                  ya tiene todos sus puestos ocupados en este momento. ¿Deseás ingresar como{" "}
                  <strong>visitante normal</strong> (pagando la tarifa vigente) o preferís retirarte?
                </div>
                <div className="alert-grace">
                  Si salís dentro de los próximos {state.subscriber_over_capacity_grace_minutes} minutos, no se te
                  cobra nada.
                </div>
              </div>
            ) : (
              <>
                <div className="notice">
                  <div className="notice-title">Este estacionamiento no entrega ticket</div>
                  <div className="notice-body">
                    A la salida te identificamos automáticamente por tu placa — no necesitás guardar
                    nada en el auto.
                  </div>
                </div>
                <div className="tip">
                  <IconCamera />
                  <span>
                    Te recomendamos tomar una foto a esta pantalla — placa y hora de entrada — para tu
                    comodidad.
                  </span>
                </div>
              </>
            )}
          </>
        )}

        {!error && state?.has_data && state.camera_role === "EXIT" && (
          <>
            <div className="plate-chip">{state.plate}</div>
            {state.entry_time && (
              <div className="meta-line">
                Tiempo total: <strong>{formatDuration(state.entry_time, state.exit_time)}</strong>
              </div>
            )}
            <div className={`status-pill ${state.paid_at_entry ? "paid" : "pending"}`}>
              <span className="dot" />
              {state.paid_at_entry ? "Pagado al llegar — tarifa del día" : "Pendiente de cobro en caja"}
            </div>
            <div className="goodbye">¡Buen viaje! Vuelve pronto.</div>
          </>
        )}
      </div>
    </div>
  );
}
