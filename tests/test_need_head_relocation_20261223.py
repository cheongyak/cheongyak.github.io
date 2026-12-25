"""신청자격 요약 표 머리 첫 칸 '이전기관(산업단지)' (12-21 주간 원문 대조 P1, 2026-12-23 밤 자동 개선).
2026000569 에르노 클래식 청주: '이전기관(산업단지) 기관추천 다자녀가구 신혼부부 노부모부양 생애최초 신생아 1순위 2순위' /
'세대주 요건 - - - - 필요 - - - -' — '필요'는 노부모부양 칸뿐, 일반공급(1·2순위)은 세대주 요건 없음.
이 칸을 몰라 표를 놓치고 노부모부양 신청자격 문장('… 거주하는 무주택세대주')을 일반공급으로 읽어 세대원이 '신청 불가'가 됐다."""
import pathlib
import re

from app import notice_pdf

ROOT = pathlib.Path(__file__).resolve().parent.parent


def text(no):
    return (ROOT / "evidence" / "notices" / f"{no}.txt").read_text(encoding="utf-8")


def test_569_relocation_column_head_not_required():
    t = text("2026000569")
    assert re.search(r"이전기관\(산업단지\) 기관추천 다자녀가구 신혼부부 노부모부양 생애최초 신생아 1순위 2순위", t)
    assert "세대주 요건 - - - - 필요 - - - -" in t
    assert notice_pdf.parse_notice(t)["need_head"] is False


def test_595_relocation_column_split_line():
    # 같은 표 머리가 '이전기관 / (산업단지) / 기관추천 …' 세 줄로 나뉜 꼴 (2026000595 용인반도체클러스터 라온프라이빗 파크원)
    assert notice_pdf.parse_notice(text("2026000595"))["need_head"] is False


def _flat(head, cells):
    return re.sub(r"\s+", "", f"신청자격 특별공급 일반공급 {head} 1순위 2순위 청약통장 자격요건 가입 세대주 요건 {cells}")


def test_relocation_column_cell_count_and_last_cell():
    head = "이전기관(산업단지) 기관추천 다자녀가구 신혼부부 노부모부양 생애최초 신생아"
    assert notice_pdf.need_head_general(_flat(head, "- - - - 필요 - - - -"))[0] is False
    assert notice_pdf.need_head_general(_flat(head, "- - - - 필요 - - - 필요"))[0] is True     # 2순위 칸 '필요'면 세대주
    assert notice_pdf.need_head_general(_flat(head, "- - - 필요 - - - -")) is None              # 칸 수가 안 맞으면 표를 쓰지 않음
