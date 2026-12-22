"""기능 collect_retry (2026-12-22 운영자: '12/21·12/22 아침 청약홈 0건, 12/18·12/21 실거래 성공 0건 — 원인을 찾아 고치고 재시도·실패 알림이 필요한지 봐 줘')."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_zero_notices_retried_and_marked_for_backup_run(tmp_path, monkeypatch):
    """기능 collect_retry (2026-12-21·22 아침 청약홈 totalCount=0): 기다렸다 다시 받고, 끝내 0건이면 예비 예약 실행이 다시 돌게 표시를 남긴다"""
    import json
    from datetime import date
    import httpx
    from app import pipeline
    from app.sources.applyhome import ApplyhomeClient
    from app.sources.rtms import RtmsClient
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    monkeypatch.setattr(pipeline, "ApplyhomeClient", lambda: ApplyhomeClient("T", http))
    monkeypatch.setattr(pipeline, "RtmsClient", lambda: RtmsClient("T", http))
    prev = tmp_path / "prev.json"
    prev.write_text('[{"id": "1-084.0000A", "name": "지난 공고"}]', encoding="utf-8")
    monkeypatch.setattr(pipeline.notify, "PREVIOUS", prev)
    monkeypatch.setattr(pipeline, "DATA", tmp_path / "l.json")
    monkeypatch.setattr(pipeline, "RUN_LOG", tmp_path / "run-log.txt")
    monkeypatch.setattr(pipeline, "RETRY_WAITS", (0, 0))
    assert pipeline.run(today=date(2026, 12, 22)) == []
    log = (tmp_path / "run-log.txt").read_text(encoding="utf-8")
    assert log.count("[재시도] 청약홈 0건") == 2 and "[경고] 청약홈에서 공고를 0건" in log
    assert json.loads((tmp_path / "collect-state.json").read_text(encoding="utf-8"))["applyhome_zero"] is True


def test_backup_run_is_not_skipped_after_failed_run():
    y = (ROOT / ".github/workflows/collect.yml").read_text(encoding="utf-8")
    assert "d.get('applyhome_zero') or d.get('rtms_all_failed')" in y and "docs/daily-pushed.txt" in y
    assert y.count('cron: "') == 3                                         # 예약은 늘리지 않는다
    assert json.loads((ROOT / "docs/config.json").read_text(encoding="utf-8"))["features"].get("collect_retry") is True
