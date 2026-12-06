"""시세 급감 검사 (기능 market_drop_check, 2026-12-02).
근거: 2026-11-28 07:30 수집에서 실거래가 API 가 전 지역 0건을 '성공'으로 답해, 지난 실행에 시세가 있던 241건이 모두
'최근 6개월 이 시군구 아파트 매매가 0건뿐' 으로 바뀌었는데 어떤 검사도 잡지 못했다(HANDOFF.md -147)."""
import json

from app import pipeline
from app.models import Listing
from app.pipeline import MARKET_FAIL_NOTE, market_drop_check

ZERO = "비교할 거래가 부족해요 — 최근 6개월 이 시군구 아파트 매매가 0건뿐이에요. 시세를 직접 확인하세요."
BASE = dict(name="가", address="서울특별시 광진구 구의동 1", region="서울", kind="일반", category="general", price=10.0)


def _prev(n):
    return [{"id": f"{i}-84A", "name": "가", "unit": "84A", "mkt_low": 12.0} for i in range(n)]


def _cur(n, lost, note=ZERO):
    out = []
    for i in range(n):
        if i < lost:
            out.append(Listing(id=f"{i}-84A", unit="84A", mkt_note=note, **BASE))
        else:
            out.append(Listing(id=f"{i}-84A", unit="84A", mkt_low=12.0, mkt_note="같은 구 매매 20건", **BASE))
    return out


def test_incident_1128_warns():
    """11-28 07:30 꼴: 241건 전부 시세가 조용히 사라짐 → 경고 한 줄"""
    log = []
    assert market_drop_check(_cur(241, 241), _prev(241), log) == 241
    assert len(log) == 1 and log[0].startswith("[경고·시세 급감]") and "241건 중 241건" in log[0]


def test_partial_region_drop_warns():
    """일부 지역만 0건 — 270건 중 30건(11%) → 경고"""
    log = []
    market_drop_check(_cur(270, 30), _prev(270), log)
    assert len(log) == 1


def test_normal_day_quiet():
    """12-01 06:13 꼴: 거래가 6개월 밖으로 밀려 4건이 사라지는 건 평소 일 → 경고 없음"""
    log = []
    assert market_drop_check(_cur(274, 4), _prev(274), log) == 4
    assert log == []


def test_boundary():
    """기준 경계: 10건 미만이거나 10% 미만이면 조용, 둘 다 넘으면 경고"""
    log = []
    market_drop_check(_cur(100, 9), _prev(100), log)      # 9건 — 수 미달
    market_drop_check(_cur(101, 10), _prev(101), log)     # 10건이지만 9.9% — 비율 미달
    assert log == []
    market_drop_check(_cur(100, 10), _prev(100), log)     # 10건·10% — 경고
    assert len(log) == 1


def test_fetch_failure_not_counted():
    """조회 실패(MARKET_FAIL_NOTE)는 [경고·시세] 가 이미 센다 — 두 번 알리지 않는다"""
    log = []
    assert market_drop_check(_cur(100, 50, note=MARKET_FAIL_NOTE), _prev(100), log) == 0
    assert log == []


def test_new_listings_and_prev_without_market_ignored():
    """지난 실행에 없던 공고·지난 실행에도 시세가 없던 주택형은 세지 않는다 (11-28 09:19 → 11-30 꼴)"""
    log = []
    prev = [{"id": f"{i}-84A", "mkt_low": None} for i in range(50)]
    assert market_drop_check(_cur(80, 80), prev, log) == 0 and log == []


def test_dict_rows_for_backtest():
    """되짚기 도구는 listings.json 의 dict 로 부른다"""
    cur = [json.loads(x.model_dump_json()) for x in _cur(50, 20)]
    log = []
    assert market_drop_check(cur, _prev(50), log) == 20 and len(log) == 1

