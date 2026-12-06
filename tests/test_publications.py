from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.publications.service import PublicationService


@pytest.fixture
def service(tmp_path):
    return PublicationService(tmp_path / "picks.sqlite3")


def make_pick(service, **overrides):
    values = {"created_by": 17, "sport": "football", "event": "Lions - Tigers",
              "market": "Résultat final", "selection": "Lions", "decimal_odds": 1.85,
              "stake_percent": 1.5, "analysis": "Statistique fournie par l'administrateur."}
    values.update(overrides)
    return service.create_pick(**values)


def test_pick_is_saved_as_draft_with_distinct_normal_and_vip_copy(service):
    pick_id = make_pick(service)
    pick = service.get_pick(pick_id)
    assert pick["status"] == "draft"
    assert "Lions - Tigers" in pick["normal_text"]
    assert "Marché : Résultat final" in pick["vip_text"]
    assert "1.5 % de bankroll" in pick["vip_text"]
    assert pick["normal_text"] != pick["vip_text"]
    assert "aucun résultat" in pick["normal_text"].lower()


@pytest.mark.parametrize("sport", ["football", "basketball", "tennis", "hockey", "baseball", "american football", "rugby", "combat sports"])
def test_supported_sports(service, sport):
    pick_id = make_pick(service, sport=sport)
    assert service.get_pick(pick_id)["sport"] == sport


@pytest.mark.parametrize("overrides", [
    {"sport": "cricket"}, {"decimal_odds": 1.0}, {"decimal_odds": 1001},
    {"stake_percent": 0}, {"stake_percent": 101}, {"event": ""},
    {"selection": "bad|separator"}, {"analysis": "x" * 1201},
])
def test_invalid_manual_pick_is_rejected(service, overrides):
    with pytest.raises(ValueError):
        make_pick(service, **overrides)


def test_channel_delivery_is_idempotent_and_requires_both_channels(service):
    pick_id = make_pick(service)
    with pytest.raises(ValueError):
        service.mark_channel_published(pick_id, "normal", 17)
    service.record_preview(pick_id, 17)
    with pytest.raises(ValueError):
        service.mark_channel_published(pick_id, "normal", 18)
    assert service.mark_channel_published(pick_id, "normal", 17) is True
    assert service.mark_channel_published(pick_id, "normal", 17) is False
    assert service.get_pick(pick_id)["status"] == "draft"
    assert service.mark_channel_published(pick_id, "vip", 17) is True
    assert service.get_pick(pick_id)["status"] == "published"
    with pytest.raises(ValueError):
        service.mark_channel_published(pick_id, "vip", 17)
    assert [row["action"] for row in service.audit_log(pick_id)] == ["draft_created", "draft_previewed", "channel_posted", "channel_posted"]


def test_results_require_publication_and_daily_summary_uses_entered_results_only(service):
    first = make_pick(service)
    with pytest.raises(ValueError):
        service.settle(first, "won", 17)
    service.record_preview(first, 17)
    service.mark_channel_published(first, "normal", 17)
    service.mark_channel_published(first, "vip", 17)
    service.settle(first, "won", 17)
    second = make_pick(service, event="Owls - Foxes")
    service.record_preview(second, 17)
    service.mark_channel_published(second, "normal", 17)
    service.mark_channel_published(second, "vip", 17)
    text = service.daily_summary(datetime.now(ZoneInfo("Europe/Brussels")).date())
    assert "gagnés : 1" in text
    assert "Publications sans résultat saisi : 1" in text
    assert "aucun résultat futur n'est garanti" in text.lower()
