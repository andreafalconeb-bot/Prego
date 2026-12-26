import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  API_BASE_URL,
  createCamera,
  deleteCamera,
  fetchCameras,
  regenerateCameraWebhookToken,
  updateCamera,
} from "../api/client";
import type { Camera, CameraRole } from "../api/types";
import { useAuth } from "../auth/AuthContext";

const emptyForm = { name: "", role: "ENTRY" as CameraRole, location: "", stream_url: "" };

function webhookUrl(camera: Camera): string {
  return `${API_BASE_URL}/api/tgw/alarm/${camera.id}/${camera.webhook_token}`;
}

export function Cameras() {
  const { user } = useAuth();
  const isAdmin = user?.role === "ADMIN";
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [copiedId, setCopiedId] = useState<number | null>(null);

  function load() {
    fetchCameras().then(setCameras);
  }

  useEffect(load, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await createCamera({ ...form, location: form.location || null, stream_url: form.stream_url || null });
      setForm(emptyForm);
      load();
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(camera: Camera) {
    await updateCamera(camera.id, { active: !camera.active });
    load();
  }

  async function remove(camera: Camera) {
    if (!confirm(`¿Eliminar la cámara "${camera.name}"?`)) return;
    await deleteCamera(camera.id);
    load();
  }

  async function copyWebhookUrl(camera: Camera) {
    await navigator.clipboard.writeText(webhookUrl(camera));
    setCopiedId(camera.id);
    setTimeout(() => setCopiedId((id) => (id === camera.id ? null : id)), 2000);
  }

  async function regenerateToken(camera: Camera) {
    if (!confirm(`¿Regenerar el token de webhook de "${camera.name}"? La URL anterior dejará de funcionar.`)) return;
    await regenerateCameraWebhookToken(camera.id);
    load();
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Cámaras</h2>
          <p>
            Configura las cámaras de entrada y salida. El campo "URL de transmisión" queda listo para
            cuando se conecte una cámara IP/RTSP real; por ahora las lecturas se generan desde el
            simulador. La columna "Webhook ANPR" te da la URL que hay que configurar en una cámara TGW
            (u otra compatible) para que te mande sus lecturas de placa directo.
          </p>
        </div>
      </div>

      {isAdmin && (
        <div className="card">
          <div className="section-title">Agregar cámara</div>
          <form onSubmit={submit} style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "flex-end" }}>
            <div className="field">
              <label>Nombre</label>
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
            </div>
            <div className="field">
              <label>Rol</label>
              <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as CameraRole })}>
                <option value="ENTRY">Entrada</option>
                <option value="EXIT">Salida</option>
                <option value="GENERAL">General</option>
              </select>
            </div>
            <div className="field">
              <label>Ubicación</label>
              <input value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} />
            </div>
            <div className="field">
              <label>URL de transmisión (RTSP/HTTP)</label>
              <input
                value={form.stream_url}
                onChange={(e) => setForm({ ...form, stream_url: e.target.value })}
                placeholder="rtsp://usuario:clave@192.168.1.10/stream1"
              />
            </div>
            <button className="btn" type="submit" disabled={saving}>
              Agregar
            </button>
          </form>
        </div>
      )}

      <div className="card">
        <table>
          <thead>
            <tr>
              <th>Nombre</th>
              <th>Rol</th>
              <th>Ubicación</th>
              <th>URL de transmisión</th>
              <th>Webhook ANPR (TGW)</th>
              <th>Pantalla</th>
              <th>Estado</th>
              {isAdmin && <th></th>}
            </tr>
          </thead>
          <tbody>
            {cameras.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td>{c.role === "ENTRY" ? "Entrada" : c.role === "EXIT" ? "Salida" : "General"}</td>
                <td>{c.location || "—"}</td>
                <td>{c.stream_url || "—"}</td>
                <td>
                  {c.webhook_token ? (
                    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                      <button className="btn secondary" onClick={() => copyWebhookUrl(c)}>
                        {copiedId === c.id ? "¡Copiada!" : "Copiar URL"}
                      </button>
                      {isAdmin && (
                        <button className="btn secondary" onClick={() => regenerateToken(c)}>
                          Regenerar
                        </button>
                      )}
                    </div>
                  ) : (
                    "—"
                  )}
                </td>
                <td>
                  {c.role === "ENTRY" || c.role === "EXIT" ? (
                    <a href={`/display/${c.id}`} target="_blank" rel="noreferrer">
                      Ver pantalla
                    </a>
                  ) : (
                    "—"
                  )}
                </td>
                <td>
                  <span className={`badge ${c.active ? "open" : "exited"}`}>{c.active ? "Activa" : "Inactiva"}</span>
                </td>
                {isAdmin && (
                  <td style={{ display: "flex", gap: 8 }}>
                    <button className="btn secondary" onClick={() => toggleActive(c)}>
                      {c.active ? "Desactivar" : "Activar"}
                    </button>
                    <button className="btn danger" onClick={() => remove(c)}>
                      Eliminar
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
