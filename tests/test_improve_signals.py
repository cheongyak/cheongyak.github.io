"""자동 개선 루프 신호 모으기(tools/qa/improve_signals.py) — 네트워크 없이."""
import json

from tools.qa.improve_signals import collect, group_issues, loop_prs


def _repo(tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "verify-status.json").write_text(json.dumps({
        "ok": False,
        "flagged": {"SH-1": ["자동 검증(임대 공고문 못 읽음): 청년 소득 기준을 공고문에서 읽지 못함"], "2026000001": ["시세 근거 부족"]},
        "judge": {"total": 10, "passed": 10, "failed": []},
        "crosscheck": {"mismatches": []}, "golden": {"mismatches": []},
        "qa": {"gate": True, "filter_fails": 0, "snapshot_diffs": 2},
        "freshness": [{"name": "LH 임대", "hours": 30, "stale": True}, {"name": "분양", "hours": 3, "stale": False}],
        "warnings": [],
    }), encoding="utf-8")
    (d / "run-log.txt").write_text("[수집] 공고 10건\n[검증·정답 불일치] 2026000001 분양가\n[청약봇] 2026-11-03 질문 2건 · 👍0 👎1 · 7일 질문 2건\n", encoding="utf-8")
    (d / "config.json").write_text(json.dumps({"features": {"a": True, "b": False}}), encoding="utf-8")
    a = tmp_path / "evidence" / "audit"
    (a / "2026-10-26-blind").mkdir(parents=True)
    (a / "2026-11-02-blind").mkdir(parents=True)
    (a / "2026-10-26-blind" / "README.md").write_text("| 옛 공고 | 값 | x | **앱 오류** | A | **P1** |\n", encoding="utf-8")
    (a / "2026-11-02-blind" / "README.md").write_text(
        "| 공고 | 항목 |\n| --- | --- |\n| 2026000434 제주 | 실거주 의무 | 없음 | 원문 | **앱 오류** | B | **P1** 설명 |\n| 2026000999 | 세대주 | 같음 | **같은 뜻** |\n",
        encoding="utf-8")
    (tmp_path / "HANDOFF.md").write_text("# 인계\n## 진행 중인 일 (기준)\n- 운영자가 켤 것: x\n## 최근 끝난 일\n- y\n", encoding="utf-8")
    return tmp_path


def test_collects_without_network(tmp_path):
    r = collect(_repo(tmp_path))
    keys = {s["key"]: s for s in r["signals"]}
    assert keys["flagged:SH-1"]["owner"] == "아침 자동 고치기"      # 못 읽은 공고는 아침 자동 고치기 몫
    assert keys["flagged:2026000001"]["owner"] is None
    assert "qa:snapshot_diffs" in keys and "qa:filter_fails" not in keys
    assert "stale:LH 임대" in keys and "stale:분양" not in keys
    assert any(k.startswith("runlog:[검증·정답 불일치]") for k in keys)
    assert "bot-down" in keys
    audit = [s for s in r["signals"] if s["key"].startswith("audit:")]
    assert len(audit) == 1 and audit[0]["key"] == "audit:2026000434:실거주 의무" and "2026-11-02-blind" in audit[0]["source"] and audit[0]["severity"] == "P1"   # 가장 최근 보고의 '앱 오류'만
    assert "b" in keys["features-off"]["detail"]
    assert "운영자가 켤 것" in r["handoff"]["text"] and "최근 끝난 일" not in r["handoff"]["text"]
    assert r["loop_prs"] == [] and r["gh"] is False and r["gh_ok"] is None


def test_keys_survive_new_week_and_new_day(tmp_path):
    """같은 문제는 주가 바뀌어도(새 대조 폴더)·날짜가 바뀌어도 같은 key — 그래야 '고친 뒤 사라졌나'·'닫은 일 30일 안 고르기'가 맞다."""
    root = _repo(tmp_path)
    before = {s["key"] for s in collect(root)["signals"]}
    a = root / "evidence" / "audit" / "2026-11-09-blind"
    a.mkdir()
    a.joinpath("README.md").write_text((root / "evidence" / "audit" / "2026-11-02-blind" / "README.md").read_text(encoding="utf-8"), encoding="utf-8")
    log = root / "docs" / "run-log.txt"
    log.write_text(log.read_text(encoding="utf-8").replace("2026-11-03", "2026-11-04"), encoding="utf-8")
    after = {s["key"] for s in collect(root)["signals"]}
    assert before == after
    assert "audit:2026000434:실거주 의무" in after
    assert "bot-down" in after


def test_dates_are_removed_from_keys(tmp_path):
    root = _repo(tmp_path)
    (root / "docs" / "run-log.txt").write_text("[경고·수집 멈춤] LH 임대 2026-10-20 12:41 이후 42시간\n", encoding="utf-8")
    k = [s["key"] for s in collect(root)["signals"] if s["key"].startswith("runlog:")][0]
    assert "2026" not in k and "12:41" not in k


def test_issue_groups_and_loop_prs():
    bot = {"login": "github-actions[bot]"}
    issues = [{"number": n, "title": f"판정 검증 실패 2026-11-0{n % 5}", "user": bot} for n in range(1, 6)] + [{"number": 9, "title": "PR", "pull_request": {}, "user": bot},
              {"number": 10, "title": "아무나 쓴 이슈", "user": {"login": "stranger"}, "author_association": "NONE"},
              {"number": 11, "title": "아무나 쓴 이슈", "user": {"login": "stranger2"}, "author_association": "NONE"}]
    g = group_issues(issues)
    assert len(g) == 1 and g[0]["title"] == "열린 이슈 '판정 검증 실패' 5건" and g[0]["severity"] == "P1"
    prs = [{"number": 3, "title": "t", "labels": [{"name": "auto-improve"}], "head": {"ref": "auto/x"}, "state": "closed", "merged_at": "2026-11-05"},
           {"number": 4, "title": "u", "labels": [], "head": {"ref": "y"}, "state": "open"}]
    assert [p["number"] for p in loop_prs(prs)] == [3]


def test_audit_rows_under_error_heading(tmp_path):
    """11-23 보고 모양: '### 앱 오류 N건' 제목 아래 표 — 줄에 '앱 오류' 낱말이 없고 심각도가 굵지 않다(11-23 밤 신호 0건으로 놓침)."""
    root = _repo(tmp_path)
    a = root / "evidence" / "audit" / "2026-11-23-blind"
    a.mkdir()
    a.joinpath("README.md").write_text(
        "## 판정\n### 앱 오류 2건 (P0 0 · P1 0 · P2 2)\n| 공고 | 항목 | 앱 | 원문 | 단계 | 심각도 |\n|---|---|---|---|---|---|\n"
        "| 2026000563 더샵 · 2026000566 초량 | 가점제·추첨제 비율 | 못 읽음 | 원문 | A 원문 추출 | P2 (빠짐) |\n"
        "| 2026000560 문래 | 전매제한 | 등기 때까지 | 원문 | A 원문 추출 | P2 (상한 빠짐) |\n\n"
        "### 같은 뜻 1칸\n| 공고 | 항목 | 앱 | 원문 |\n|---|---|---|---|\n| 2026000505 경희궁 | 세대주 요건 | x | y |\n"
        "## 원인 후보\n| 2026000777 | 표 | P1 |\n### 앱 오류 0건\n| (없음) | - | - |\n### 앱 오류 1건\n| 공고번호 | 항목 | 심각도 |\n|---|---|---|\n| 2026000888 | 세대주 | P1 |\n**같은 뜻**\n| 2026000999 | 세대주 | 같음 |\n",
        encoding="utf-8")
    audit = {s["key"]: s for s in collect(root)["signals"] if s["key"].startswith("audit:")}
    assert set(audit) == {"audit:2026000563:가점제·추첨제 비율", "audit:2026000560:전매제한", "audit:2026000888:세대주"}   # 같은 뜻·다른 제목·'0건' 아래 표·머리·구분 줄·표 밖 글줄 뒤는 빼기
    assert audit["audit:2026000888:세대주"]["severity"] == "P1"
    assert all(s["severity"] == "P2" for k, s in audit.items() if k != "audit:2026000888:세대주")
    assert all("2026-11-23-blind" in s["source"] for s in audit.values())


def test_audit_real_reports_keep_keys(tmp_path):
    """저장소의 실제 주간 보고 — 옛 모양(판정 칸 '앱 오류')의 key 는 그대로, 11-23 보고는 앱 오류 3줄(563·560·910298)."""
    from pathlib import Path
    import shutil
    from tools.qa.improve_signals import from_blind_audit
    base = Path(__file__).resolve().parents[1] / "evidence" / "audit"
    want = {
        "2026-11-09-blind": {"audit:2026910283:실거주 의무", "audit:2026910283:분양가상한제"},
        "2026-11-16-blind": {"audit:2026820015:재당첨 제한"},
        "2026-11-23-blind": {"audit:2026000563:가점제·추첨제 비율", "audit:2026000560:전매제한", "audit:2026910298:계약금 비율"},
    }
    for name, keys in want.items():
        src = base / name / "README.md"
        assert src.exists(), name
        t = tmp_path / name
        (t / "evidence" / "audit" / name).mkdir(parents=True)
        shutil.copy(src, t / "evidence" / "audit" / name / "README.md")
        assert {s["key"] for s in from_blind_audit(t)} == keys, name


def test_pay_audit_missed_only_open_listings(tmp_path):
    """계약금 점검 'missed' 는 지금 목록에 있고 접수가 안 끝난 공고만 신호 (12-11·16·17 밤 손으로 찾던 것)."""
    root = _repo(tmp_path)
    q = root / "evidence" / "qa"
    q.mkdir(parents=True)
    q.joinpath("pay-audit.json").write_text(json.dumps({
        "flags": {"misread": ["2026000009"], "dominant": [], "missed": ["2026910001", "2026910002", "2026910003", "2026910004"]},
        "items": [{"id": "2026910001", "rows": {"5": 6}, "flag": "missed"}],
    }), encoding="utf-8")
    (root / "docs" / "listings.json").write_text(json.dumps([
        {"id": "2026910001-084.0000A", "name": "접수 전 단지", "apply": "2026-12-20", "apply_end": "2026-12-20", "contract_rate": 0.1},
        {"id": "2026910001-059.0000A", "name": "접수 전 단지", "apply": "2026-12-20", "apply_end": "2026-12-20", "contract_rate": 0.1},
        {"id": "2026910002-084.0000A", "name": "접수 끝난 단지", "apply": "2026-12-15", "apply_end": "2026-12-15", "contract_rate": 0.1},
        {"id": "2026910003-084.0000A", "name": "오늘 마감", "apply": "2026-12-18", "apply_end": "2026-12-18"},
        {"id": "2026000009-084.0000A", "name": "misread 는 verify-status 몫", "apply_end": "2026-12-30"},
    ]), encoding="utf-8")   # 2026910004 는 목록에 없음
    sig = {s["key"]: s for s in collect(root, today="2026-12-18")["signals"] if s["key"].startswith("pay-missed:")}
    assert set(sig) == {"pay-missed:2026910001", "pay-missed:2026910003"}       # 한 공고 여러 주택형은 하나, 끝난 접수·목록 밖·misread 는 뺌
    s = sig["pay-missed:2026910001"]
    assert s["area"] == "parse" and s["severity"] == "P2" and s["owner"] is None
    assert "10%" in s["detail"] and '"5": 6' in s["detail"] and "2026910001.txt" in s["detail"]
    assert "없음" in sig["pay-missed:2026910003"]["detail"]                  # 계약금 값이 없으면 '없음'
    assert not [k for k in (x["key"] for x in collect(root, today="2026-12-21")["signals"]) if k.startswith("pay-missed:")]


def test_pay_audit_absent_is_quiet(tmp_path):
    assert not [s for s in collect(_repo(tmp_path), today="2026-12-18")["signals"] if s["key"].startswith("pay-missed:")]
