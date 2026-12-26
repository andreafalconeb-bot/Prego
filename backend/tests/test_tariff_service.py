from datetime import datetime, timedelta

from app import models
from app.services import tariff_service
from app.services.settings_service import get_settings


def _setting(db):
    return get_settings(db)


def test_stay_within_first_block_charges_flat_amount(db):
    setting = _setting(db)
    entry = datetime(2026, 1, 1, 8, 0)
    exit_ = entry + timedelta(minutes=30)
    assert tariff_service.compute_visitor_charge(setting, entry, exit_) == setting.tariff_first_block_amount


def test_stay_past_first_block_charges_fractions(db):
    setting = _setting(db)
    entry = datetime(2026, 1, 1, 8, 0)
    # First block (60 min) + 20 extra minutes -> 2 fractions of 15 min (ceil).
    exit_ = entry + timedelta(minutes=80)
    expected = setting.tariff_first_block_amount + 2 * setting.tariff_fraction_amount
    assert tariff_service.compute_visitor_charge(setting, entry, exit_) == expected


def test_exact_fraction_boundary_does_not_round_up_extra(db):
    setting = _setting(db)
    entry = datetime(2026, 1, 1, 8, 0)
    # First block (60 min) + exactly 30 extra minutes -> exactly 2 fractions.
    exit_ = entry + timedelta(minutes=90)
    expected = setting.tariff_first_block_amount + 2 * setting.tariff_fraction_amount
    assert tariff_service.compute_visitor_charge(setting, entry, exit_) == expected


def test_long_stay_is_capped_at_daily_amount(db):
    setting = _setting(db)
    entry = datetime(2026, 1, 1, 8, 0)
    exit_ = entry + timedelta(hours=10)
    assert tariff_service.compute_visitor_charge(setting, entry, exit_) == setting.tariff_daily_cap_amount


def test_cap_applies_once_even_when_crossing_midnight(db):
    setting = _setting(db)
    entry = datetime(2026, 1, 1, 20, 0)
    exit_ = datetime(2026, 1, 2, 10, 0)  # 14 hours, crosses a calendar day
    assert tariff_service.compute_visitor_charge(setting, entry, exit_) == setting.tariff_daily_cap_amount


def test_expected_amount_zero_for_cancelled_visit(db):
    setting = _setting(db)
    visit = models.Visit(
        plate="ABC123",
        status=models.VisitStatus.CANCELLED,
        entry_time=datetime(2026, 1, 1, 8, 0),
        exit_time=datetime(2026, 1, 1, 8, 2),
    )
    assert tariff_service.compute_expected_amount(visit, setting) == 0.0


def test_expected_amount_equals_daily_cap_when_paid_at_entry(db):
    setting = _setting(db)
    visit = models.Visit(
        plate="ABC123",
        status=models.VisitStatus.OPEN,
        entry_time=datetime(2026, 1, 1, 8, 0),
        paid_at_entry=True,
    )
    assert tariff_service.compute_expected_amount(visit, setting) == setting.tariff_daily_cap_amount


def test_expected_amount_zero_for_subscriber_within_capacity(db):
    setting = _setting(db)
    visit = models.Visit(
        plate="ABC123",
        status=models.VisitStatus.EXITED,
        entry_time=datetime(2026, 1, 1, 8, 0),
        exit_time=datetime(2026, 1, 1, 12, 0),
        subscriber_group_id=1,
        subscriber_over_capacity=False,
    )
    assert tariff_service.compute_expected_amount(visit, setting) == 0.0


def test_expected_amount_charges_visitor_tariff_for_over_capacity_subscriber(db):
    setting = _setting(db)
    entry = datetime(2026, 1, 1, 8, 0)
    exit_ = entry + timedelta(minutes=30)
    visit = models.Visit(
        plate="ABC123",
        status=models.VisitStatus.EXITED,
        entry_time=entry,
        exit_time=exit_,
        subscriber_group_id=1,
        subscriber_over_capacity=True,
    )
    assert tariff_service.compute_expected_amount(visit, setting) == setting.tariff_first_block_amount


def test_group_monthly_fee_with_no_extra_plates(db):
    group = models.SubscriberGroup(name="Juan Pérez", spot_count=1, per_spot_monthly_fee=1500, extra_plate_monthly_fee=300)
    assert tariff_service.compute_group_monthly_fee(group, plate_count=1) == 1500


def test_group_monthly_fee_with_extra_plates_counted_against_spot_count(db):
    # 1 puesto, 3 placas -> 2 placas "extra" (más allá del único puesto).
    group = models.SubscriberGroup(name="Juan Pérez", spot_count=1, per_spot_monthly_fee=1500, extra_plate_monthly_fee=300)
    assert tariff_service.compute_group_monthly_fee(group, plate_count=3) == 1500 + 2 * 300


def test_group_monthly_fee_for_multi_spot_group(db):
    # Clínica: 4 puestos, 15 placas -> 11 placas extra (15 - 4).
    group = models.SubscriberGroup(name="Clínica", spot_count=4, per_spot_monthly_fee=1500, extra_plate_monthly_fee=300)
    assert tariff_service.compute_group_monthly_fee(group, plate_count=15) == 4 * 1500 + 11 * 300


def test_group_with_one_plate_per_spot_has_no_surcharge(db):
    # 4 puestos, 4 placas -> sin recargo, una placa por puesto.
    group = models.SubscriberGroup(name="Clínica", spot_count=4, per_spot_monthly_fee=1500, extra_plate_monthly_fee=300)
    assert tariff_service.compute_group_monthly_fee(group, plate_count=4) == 4 * 1500


def test_visit_service_persists_expected_amount_on_normal_exit(db, entry_camera, exit_camera):
    from app.services import visit_service

    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)
    exit_ = visit_service.handle_detection(
        db, exit_camera, "abc123", 0.9, t0 + timedelta(minutes=80), None
    )
    assert exit_.outcome == models.DetectionOutcome.EXIT

    setting = _setting(db)
    visit = db.get(models.Visit, entry.visit_id)
    expected = setting.tariff_first_block_amount + 2 * setting.tariff_fraction_amount
    assert visit.expected_amount == expected


def test_visit_service_expected_amount_zero_on_cancellation(db, entry_camera, exit_camera):
    from app.services import visit_service

    t0 = datetime(2026, 1, 1, 8, 0, 0)
    entry = visit_service.handle_detection(db, entry_camera, "abc123", 0.9, t0, None)
    visit_service.handle_detection(db, exit_camera, "abc123", 0.9, t0 + timedelta(minutes=1), None)

    visit = db.get(models.Visit, entry.visit_id)
    assert visit.status == models.VisitStatus.CANCELLED
    assert visit.expected_amount == 0.0
