import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  addSubscriberPlate,
  createSubscriberGroup,
  deleteSubscriberGroup,
  fetchSubscriberGroups,
  removeSubscriberPlate,
  updateSubscriberGroup,
} from "../api/client";
import type { SubscriberGroup, SubscriberSchedule } from "../api/types";
import { useAuth } from "../auth/AuthContext";

const emptyForm = {
  name: "",
  spot_count: 1,
  schedule: "ALL_DAY" as SubscriberSchedule,
  day_start: "",
  day_end: "",
  notes: "",
  per_spot_monthly_fee: 1500,
  extra_plate_monthly_fee: 300,
};

function formatMoney(amount: number): string {
  return amount.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

const scheduleLabel: Record<SubscriberSchedule, string> = {
  ALL_DAY: "24 horas",
  DAY: "Diurno",
  NIGHT: "Nocturno",
};

function PlateRow({ group, plateId, plate, label, active, onRemoved }: {
  group: SubscriberGroup;
  plateId: number;
  plate: string;
  label: string | null;
  active: boolean;
  onRemoved: (g: SubscriberGroup) => void;
}) {
  const { user } = useAuth();
  const isAdmin = user?.role === "ADMIN";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
      <span className="plate">{plate}</span>
      {label && <span className="muted">{label}</span>}
      {!active && <span className="badge exited">Inactiva</span>}
      {isAdmin && (
        <button
          className="btn secondary"
          style={{ padding: "2px 10px", fontSize: 12 }}
          onClick={async () => onRemoved(await removeSubscriberPlate(group.id, plateId))}
        >
          Quitar
        </button>
      )}
    </div>
  );
}

export function Subscribers() {
  const { user } = useAuth();
  const isAdmin = user?.role === "ADMIN";
  const [groups, setGroups] = useState<SubscriberGroup[]>([]);
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [plateDraft, setPlateDraft] = useState<Record<number, string>>({});

  function load() {
    fetchSubscriberGroups().then(setGroups);
  }

  useEffect(load, []);

  function replaceGroup(g: SubscriberGroup) {
    setGroups((prev) => prev.map((x) => (x.id === g.id ? g : x)));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await createSubscriberGroup({
        name: form.name,
        spot_count: form.spot_count,
        schedule: form.schedule,
        day_start: form.schedule === "ALL_DAY" ? null : form.day_start || null,
        day_end: form.schedule === "ALL_DAY" ? null : form.day_end || null,
        notes: form.notes || null,
        per_spot_monthly_fee: form.per_spot_monthly_fee,
        extra_plate_monthly_fee: form.extra_plate_monthly_fee,
      });
      setForm(emptyForm);
      load();
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(g: SubscriberGroup) {
    replaceGroup(await updateSubscriberGroup(g.id, { active: !g.active }));
  }

  async function remove(g: SubscriberGroup) {
    if (!confirm(`¿Eliminar el grupo "${g.name}"? Se perderán sus placas asociadas.`)) return;
    await deleteSubscriberGroup(g.id);
    load();
  }

  async function addPlate(g: SubscriberGroup) {
    const plate = (plateDraft[g.id] || "").trim();
    if (!plate) return;
    const updated = await addSubscriberPlate(g.id, { plate });
    replaceGroup(updated);
    setPlateDraft((prev) => ({ ...prev, [g.id]: "" }));
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Abonados (puesto fijo con cupo compartido)</h2>
          <p>
            Un grupo reserva un cupo de N vehículos que pueden estar adentro <strong>al mismo tiempo</strong>,
            compartido entre todas sus placas registradas. Sirve tanto para una persona con varios autos propios
            (cupo 1) como para una empresa o clínica con varias plazas reservadas para un pool más grande de
            placas (cupo N, con más de N placas habilitadas). Si entra un vehículo del grupo y ya no hay cupo
            libre, igual se deja pasar — no bloqueamos físicamente — pero la visita queda marcada como anomalía
            para que el operador lo revise.
          </p>
        </div>
      </div>

      {isAdmin && (
        <div className="card">
          <div className="section-title">Nuevo grupo</div>
          <form onSubmit={submit} style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "flex-end" }}>
            <div className="field">
              <label>Nombre</label>
              <input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Juan Pérez / Clínica XYZ"
                required
              />
            </div>
            <div className="field">
              <label>Cupo (vehículos simultáneos)</label>
              <input
                type="number"
                min={1}
                max={500}
                value={form.spot_count}
                onChange={(e) => setForm({ ...form, spot_count: Number(e.target.value) })}
                style={{ width: 90 }}
                required
              />
            </div>
            <div className="field">
              <label>Horario</label>
              <select
                value={form.schedule}
                onChange={(e) => setForm({ ...form, schedule: e.target.value as SubscriberSchedule })}
              >
                <option value="ALL_DAY">24 horas</option>
                <option value="DAY">Diurno</option>
                <option value="NIGHT">Nocturno</option>
              </select>
            </div>
            {form.schedule !== "ALL_DAY" && (
              <>
                <div className="field">
                  <label>Desde</label>
                  <input
                    type="time"
                    value={form.day_start}
                    onChange={(e) => setForm({ ...form, day_start: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label>Hasta</label>
                  <input
                    type="time"
                    value={form.day_end}
                    onChange={(e) => setForm({ ...form, day_end: e.target.value })}
                  />
                </div>
              </>
            )}
            <div className="field">
              <label>Precio por puesto (mensual)</label>
              <input
                type="number"
                min={0}
                step="0.01"
                value={form.per_spot_monthly_fee}
                onChange={(e) => setForm({ ...form, per_spot_monthly_fee: Number(e.target.value) })}
                style={{ width: 120 }}
              />
            </div>
            <div className="field">
              <label>Recargo por placa extra</label>
              <input
                type="number"
                min={0}
                step="0.01"
                value={form.extra_plate_monthly_fee}
                onChange={(e) => setForm({ ...form, extra_plate_monthly_fee: Number(e.target.value) })}
                style={{ width: 120 }}
              />
            </div>
            <div className="field" style={{ flex: 1, minWidth: 200 }}>
              <label>Notas</label>
              <input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            </div>
            <button className="btn" type="submit" disabled={saving}>
              Agregar grupo
            </button>
          </form>
        </div>
      )}

      {groups.map((g) => {
        const overCapacity = g.occupied_count > g.spot_count;
        return (
          <div className="card" key={g.id}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
              <div>
                <div className="section-title" style={{ marginBottom: 2 }}>
                  {g.name} {!g.active && <span className="badge exited">Inactivo</span>}
                </div>
                <div className="muted">
                  {scheduleLabel[g.schedule]}
                  {g.schedule !== "ALL_DAY" && g.day_start && g.day_end && ` (${g.day_start.slice(0, 5)} - ${g.day_end.slice(0, 5)})`}
                  {g.notes && ` · ${g.notes}`}
                </div>
                <div className="muted">
                  Cuota mensual de referencia: <strong>${formatMoney(g.monthly_fee)}</strong> (${formatMoney(g.per_spot_monthly_fee)}
                  {" × "}
                  {g.spot_count} puesto{g.spot_count !== 1 ? "s" : ""}
                  {g.plates.length > g.spot_count &&
                    ` + $${formatMoney(g.extra_plate_monthly_fee)} × ${g.plates.length - g.spot_count} placa(s) extra`}
                  )
                </div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <span className={`badge ${overCapacity ? "warn" : "open"}`}>
                  {g.occupied_count} / {g.spot_count} adentro
                </span>
                {isAdmin && (
                  <>
                    <button className="btn secondary" onClick={() => toggleActive(g)}>
                      {g.active ? "Desactivar" : "Activar"}
                    </button>
                    <button className="btn danger" onClick={() => remove(g)}>
                      Eliminar
                    </button>
                  </>
                )}
              </div>
            </div>

            <div style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 8 }}>
              {g.plates.length === 0 && <div className="muted">Sin placas registradas todavía.</div>}
              {g.plates.map((p) => (
                <PlateRow
                  key={p.id}
                  group={g}
                  plateId={p.id}
                  plate={p.plate}
                  label={p.label}
                  active={p.active}
                  onRemoved={replaceGroup}
                />
              ))}
            </div>

            {isAdmin && (
              <div style={{ marginTop: 12, display: "flex", gap: 8 }}>
                <input
                  placeholder="Nueva placa"
                  value={plateDraft[g.id] || ""}
                  onChange={(e) => setPlateDraft((prev) => ({ ...prev, [g.id]: e.target.value }))}
                  style={{ maxWidth: 180 }}
                />
                <button className="btn secondary" onClick={() => addPlate(g)}>
                  Agregar placa
                </button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
