import math
from datetime import datetime

from .. import models


def compute_visitor_charge(setting: models.Setting, entry_time: datetime, exit_time: datetime) -> float:
    """Primer bloque a monto plano, luego una fracción cada N minutos, hasta
    un tope diario. El tope aplica una sola vez por estadía continua, sin
    importar cuántos días calendario cruce (una entrada de noche que sale a
    la mañana siguiente paga el mismo tope que una de unas horas).
    """
    stay_minutes = (exit_time - entry_time).total_seconds() / 60.0
    if stay_minutes <= setting.tariff_first_block_minutes:
        amount = setting.tariff_first_block_amount
    else:
        extra_minutes = stay_minutes - setting.tariff_first_block_minutes
        fractions = math.ceil(extra_minutes / setting.tariff_fraction_minutes)
        amount = setting.tariff_first_block_amount + fractions * setting.tariff_fraction_amount
    return min(amount, setting.tariff_daily_cap_amount)


def compute_expected_amount(
    visit: models.Visit, setting: models.Setting, now: datetime | None = None
) -> float:
    """What the visit should be charged, per the configured tariff — a
    reference for the operator and for audit reconciliation, not an actual
    charge (collecting the money in cash/caja stays a manual TicketCharge).
    """
    if visit.status == models.VisitStatus.CANCELLED:
        return 0.0
    if visit.paid_at_entry:
        return setting.tariff_daily_cap_amount
    if visit.subscriber_group_id is not None and not visit.subscriber_over_capacity:
        # Within its group's cupo: already covered by the group's monthly
        # fee, no per-visit charge.
        return 0.0
    exit_time = visit.exit_time or now or datetime.utcnow()
    return compute_visitor_charge(setting, visit.entry_time, exit_time)


def compute_group_monthly_fee(group: models.SubscriberGroup, plate_count: int | None = None) -> float:
    """Cuota de referencia del grupo: precio por puesto × cantidad de
    puestos, más un recargo por cada placa habilitada que exceda la
    cantidad de puestos (no siempre contra 1 — un grupo de 4 puestos con 4
    placas no paga recargo).
    """
    if plate_count is None:
        plate_count = len(group.plates)
    extra_plates = max(0, plate_count - group.spot_count)
    return group.per_spot_monthly_fee * group.spot_count + group.extra_plate_monthly_fee * extra_plates
