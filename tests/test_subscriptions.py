from datetime import datetime, timedelta, timezone

import pytest

from app.subscriptions.service import SubscriptionService


class Clock:
    def __init__(self):
        self.value = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


@pytest.fixture
def service(tmp_path):
    clock = Clock()
    return SubscriptionService(tmp_path / "vip.sqlite3", clock), clock


def test_new_member_and_manual_payment_review(service):
    svc, clock = service
    assert svc.ensure_member(42, "vip_user") == "pending_payment"
    svc.record_payment(42, "card", "receipt-001", 7)
    row = svc.get_subscription(42)
    assert row["status"] == "pending_review"
    assert svc.is_active(42) is False
    with svc.connect() as con:
        payment = con.execute("SELECT method,reference,status FROM vip_payments").fetchone()
    assert tuple(payment) == ("card", "receipt-001", "pending_review")
    assert svc.audit_log(42)[-1]["action"] == "payment_recorded_for_manual_review"


def test_approval_activates_for_30_days_and_join_eligibility(service):
    svc, clock = service
    svc.record_payment(52, "crypto", "chain-tx-reference", 7)
    expiry = svc.approve_payment(52, 7)
    assert expiry == clock() + timedelta(days=30)
    assert svc.is_active(52)
    clock.advance(days=30)
    assert not svc.is_active(52)
    assert svc.expire_due() == [52]
    assert svc.get_subscription(52)["status"] == "expired"
    assert svc.pending_revocations() == [52]
    svc.mark_access_revoked(52)
    svc.record_payment(52, "card", "second-cycle", 7)
    svc.approve_payment(52, 7)
    assert svc.pending_revocations() == []
    clock.advance(days=30)
    assert svc.expire_due() == [52]
    assert svc.pending_revocations() == [52]


def test_renewal_extends_from_current_expiry_and_manual_request(service):
    svc, clock = service
    svc.record_payment(53, "card", "initial", 7)
    first_expiry = svc.approve_payment(53, 7)
    clock.advance(days=20)
    svc.record_payment(53, "crypto", "renewal", 7)
    assert svc.is_active(53)  # a renewal pending review does not cut current access
    second_expiry = svc.approve_payment(53, 7)
    assert second_expiry == first_expiry + timedelta(days=30)
    assert svc.request_renewal(53) == "active"
    assert svc.is_active(53)


def test_invalid_or_duplicate_payment_reference_is_rejected(service):
    svc, _ = service
    with pytest.raises(ValueError):
        svc.record_payment(1, "wallet", "ref", 7)
    svc.record_payment(1, "crypto", "same-ref", 7)
    with pytest.raises(Exception):
        svc.record_payment(2, "crypto", "same-ref", 7)
    with pytest.raises(ValueError):
        svc.record_payment(3, "card", "4111111111111111", 7)
    with pytest.raises(ValueError):
        svc.record_payment(3, "crypto", "my private key: secret", 7)


def test_cancellation_and_refund_are_audited(service):
    svc, _ = service
    svc.record_payment(61, "card", "paid", 7)
    svc.approve_payment(61, 7)
    svc.end_subscription(61, 7, "refunded")
    assert svc.get_subscription(61)["status"] == "refunded"
    assert not svc.is_active(61)
    assert svc.audit_log(61)[-1]["action"] == "subscription_refunded"
    assert svc.pending_revocations() == [61]
    svc.mark_access_revoked(61)
    assert svc.pending_revocations() == []


def test_reminders_are_once_per_day(service):
    svc, clock = service
    svc.record_payment(71, "card", "reminder-test", 7)
    svc.approve_payment(71, 7)
    clock.advance(days=28)
    assert len(svc.due_reminders()) == 1
    svc.mark_reminder_sent(71)
    assert svc.due_reminders() == []
    clock.advance(days=1)
    assert len(svc.due_reminders()) == 1
