"""기능 notice_alt (2026-12-22 운영자: '공고문이 PDF 가 아니면(HWP·HWPX·이미지) 그 형식도 텍스트를 뽑거나, 못 뽑으면 실패 사유를 남겨 줘' ·
'본문이 끝내 안 받아지는 공고는 공고문 미수집으로 표시'). 옛 .hwp 읽기 · 그림 PDF 글자 인식(참고용) · GH 첨부 없는 게시글 본문."""
import io
import shutil
import struct
import zlib
from pathlib import Path

import pytest

from app import gh_rental, notice_alt, sh_rental

ROOT = Path(__file__).resolve().parents[1]
END, FREE = 0xFFFFFFFE, 0xFFFFFFFF


def rec(tag: int, payload: bytes, big: bool = False) -> bytes:
    if big or len(payload) >= 0xFFF:
        return struct.pack("<I", tag | (0xFFF << 20)) + struct.pack("<I", len(payload)) + payload
    return struct.pack("<I", tag | (len(payload) << 20)) + payload


def para(s: str) -> bytes:
    return rec(66, b"\0" * 22) + rec(67, s.encode("utf-16-le"))


def cfb(streams: dict) -> bytes:
    """시험용 복합 문서: 512바이트 구역, 작은 스트림 없이(cutoff 0) FileHeader 와 BodyText/Section* 를 담는다."""
    names = list(streams)
    secs = [n for n in names if n.startswith("BodyText/")]
    views = [n for n in names if n.startswith("ViewText/")]
    ents = [("Root Entry", 5, FREE, FREE, 1, b"")]
    ents.append(("FileHeader", 2, FREE, 2, FREE, streams["FileHeader"]))
    vdir = 3 + len(secs)
    ents.append(("BodyText", 1, FREE, vdir if views else FREE, 3 if secs else FREE, b""))
    for i, n in enumerate(secs):
        ents.append((n.split("/")[1], 2, FREE, 4 + i if i + 1 < len(secs) else FREE, FREE, streams[n]))
    if views:
        ents.append(("ViewText", 1, FREE, FREE, vdir + 1, b""))
        for i, n in enumerate(views):
            ents.append((n.split("/")[1], 2, FREE, vdir + 2 + i if i + 1 < len(views) else FREE, FREE, streams[n]))
    dir_secs = (len(ents) * 128 + 511) // 512
    fat, blobs, starts = [], [], []
    nxt = 1 + dir_secs                       # 0 = FAT, 1.. = 디렉터리
    for e in ents:
        d = e[5]
        if not d:
            starts.append(END)
            continue
        n = (len(d) + 511) // 512
        starts.append(nxt)
        blobs.append(d + b"\0" * (n * 512 - len(d)))
        nxt += n
    fat = [0xFFFFFFFD] + [i + 2 if i + 1 < dir_secs else END for i in range(dir_secs)]
    for e, st in zip(ents, starts):
        if st == END:
            continue
        n = (len(e[5]) + 511) // 512
        fat += [st + i + 1 if i + 1 < n else END for i in range(n)]
    assert len(fat) <= 128
    fat += [FREE] * (128 - len(fat))
    head = bytearray(512)
    head[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHHHH", head, 24, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<I", head, 44, 1)
    struct.pack_into("<I", head, 48, 1)
    struct.pack_into("<IIIII", head, 56, 0, END, 0, END, 0)
    struct.pack_into("<109I", head, 76, 0, *([FREE] * 108))
    d = bytearray(dir_secs * 512)
    for i, (name, typ, l, r, c, data) in enumerate(ents):
        nb = name.encode("utf-16-le")
        d[i * 128:i * 128 + len(nb)] = nb
        struct.pack_into("<HB", d, i * 128 + 64, len(nb) + 2, typ)
        struct.pack_into("<III", d, i * 128 + 68, l, r, c)
        struct.pack_into("<IQ", d, i * 128 + 116, starts[i] if starts[i] != END else 0, len(data))
    return bytes(head) + struct.pack("<128I", *fat) + bytes(d) + b"".join(blobs)


def hwp(paras: list, flags: int = 1, sections: int = 1) -> bytes:
    fh = b"HWP Document File".ljust(32, b"\0") + struct.pack("<II", 0x05010000, flags) + b"\0" * 216
    body = b"".join(para(p) for p in paras)
    if flags & 1:
        co = zlib.compressobj(9, zlib.DEFLATED, -15)
        body = co.compress(body) + co.flush()
    return cfb({"FileHeader": fh, **{f"BodyText/Section{i}": body for i in range(sections)}})


LINE = "입주자 모집공고일 현재 경기도에 거주하는 무주택세대구성원으로서 소득·자산 기준을 충족하는 분 "


def test_hwp_text_compressed_and_controls():
    ctrl = "신청접수" + chr(11) + "\0" * 7 + " 2026.12.21(월) ~ 2026.12.23(수)"       # 11 = 표·그림 자리(여덟 글자 자리)
    t, m = notice_alt.hwp_to_text(hwp([ctrl, "임대보증금\t" + "\0" * 7 + "54,000,000원"] + [LINE] * 12))
    assert t and "HWP 읽음" in m
    assert "신청접수 2026.12.21(월) ~ 2026.12.23(수)" in t and "임대보증금 54,000,000원" in t
    assert t.count("무주택세대구성원") == 12 and "\0" not in t


def test_hwp_text_uncompressed_two_sections_and_long_record():
    t, _ = notice_alt.hwp_to_text(hwp([LINE * 60], flags=0, sections=2))     # 4095바이트를 넘는 문단: 크기가 다음 4바이트에
    assert t and t.count("무주택세대구성원") == 120


@pytest.mark.parametrize("flags,word", [(3, "암호"), (5, "배포용")])
def test_hwp_text_locked_says_why(flags, word):
    t, m = notice_alt.hwp_to_text(hwp([LINE] * 12, flags=flags), allow_dist=False)
    assert t is None and word in m


def test_hwp_text_not_guessing():
    assert notice_alt.hwp_to_text(b"")[0] is None
    assert "HWPX" in notice_alt.hwp_to_text(b"PK\x03\x04zip")[1]
    assert notice_alt.hwp_to_text(b"%PDF-1.4 ...")[0] is None                 # 복합 문서가 아니면 해석 실패
    t, m = notice_alt.hwp_to_text(hwp(["짧은 글"]))
    assert t is None and "글자를 못 읽는 HWP" in m                            # 500자 미만은 못 읽은 것


def test_ocr_reasons_without_tool(monkeypatch):
    assert notice_alt.ocr_pdf(b"not pdf") == (None, "PDF 아님")
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert notice_alt.ocr_pdf(b"%PDF-1.4")[1] == "글자 인식 도구(tesseract) 없음"


def image_pdf() -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    font = next((p for p in ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc") if Path(p).exists()), None)
    if not font:
        pytest.skip("한글 글꼴 없음")
    f = ImageFont.truetype(font, 34)
    img = Image.new("RGB", (1654, 2339), "white")
    d = ImageDraw.Draw(img)
    lines = ["동작구 신혼부부 맞춤형 공공주택 입주자 모집공고", "임대보증금 54,000,000원 월임대료 312,500원", "입주자모집공고일 현재 서울특별시에 거주하는 무주택세대구성원"] * 9
    for i, l in enumerate(lines):
        d.text((90, 90 + i * 70), l, font=f, fill="black")
    b = io.BytesIO()
    img.save(b, format="PDF", resolution=200)
    return b.getvalue()


def test_ocr_image_pdf_is_marked_reference_only():
    if not shutil.which("tesseract"):
        pytest.skip("tesseract 없음")
    t, m = notice_alt.ocr_pdf(image_pdf())
    if t is None and "kor" in m:
        pytest.skip(m)
    assert t.startswith(notice_alt.OCR_HEAD) and "— 1쪽 —" in t and "무주택세대구성원" in t
    assert "참고용, 판정에 안 씀" in m


class R:
    def __init__(self, content=b"", text="", status=200):
        self.content, self.text, self.status_code = content, text, status


class C:
    def __init__(self, by_url=None, page=""):
        self.by, self.page, self.got = by_url or {}, page, []

    def get(self, url, params=None):
        self.got.append(url)
        return R(text=self.page) if params else R(content=self.by.get(url, b""), status=200 if url in self.by else 404)

    def post(self, *a, **k):
        return R()


def test_gh_no_attachment_keeps_post_body(tmp_path, monkeypatch):
    """GH-65394 안양냉천 (2026-11-25 게시): 첨부 없이 'GH주택청약센터를 참고' 한 문장 — 본문을 그대로 남기고 숫자는 만들지 않는다"""
    page = (ROOT / "evidence/qa/gh/view-65394.html").read_text(encoding="utf-8")
    monkeypatch.setattr(gh_rental, "TEXT_DIR", tmp_path)
    text, msg, ocr_n, body = gh_rental.alt_text(C(page=page), [], "65394", "공고문 PDF 없음", tmp_path / "65394.txt")
    assert text is None and ocr_n is None
    assert body == "안양냉천 경기행복주택 입주자 모집을 진행하오니, 자세한 사항은 GH주택청약센터(https://apply.gh.or.kr/)를 참고하시기 바랍니다."
    assert msg.startswith("첨부 파일 없음 — 게시글 본문") and (tmp_path / "body" / "65394.txt").read_text(encoding="utf-8").strip() == body
    assert not (tmp_path / "65394.txt").exists()


def test_gh_reads_every_hwp_notice(tmp_path, monkeypatch):
    """GH-65449 장기전세: 단지별 공고문 .hwp 4개 — 모두 읽어 파일 이름 줄로 나눈다. 서식·명단은 읽지 않는다"""
    monkeypatch.setattr(gh_rental, "TEXT_DIR", tmp_path)
    files = [{"name": "(261211)_가단지_장기전세주택_예비입주자_모집공고.hwp", "url": "u1"}, {"name": "(261211)_나단지_장기전세주택_입주자_모집공고.hwp", "url": "u2"},
             {"name": "신청서 서식(공고).hwp", "url": "u3"}]
    c = C({"u1": hwp(["가단지 " + LINE] * 12), "u2": hwp([LINE] * 12, flags=3)})
    text, msg, _, _ = gh_rental.alt_text(c, files, "65449", "공고문 PDF 없음", tmp_path / "65449.txt")
    assert text.count("가단지 입주자") == 12 and text.startswith("═══ (261211)_가단지")
    assert "공고문 1/2개" in msg and "암호" in msg and c.got == ["u1", "u2"]
    assert (tmp_path / "65449.txt").read_text(encoding="utf-8") == text


def test_sh_image_pdf_ocr_goes_to_side_file(tmp_path, monkeypatch):
    """SH-314821 동작구 신혼부부 맞춤형: 공고문 PDF 가 그림(26자) — 글자 인식본은 ocr/ 에 따로, 공고 글(읽기 규칙 입력)은 None 그대로"""
    monkeypatch.setattr(sh_rental, "TEXT_DIR", tmp_path)
    monkeypatch.setattr(notice_alt, "ocr_pdf", lambda data, **k: (notice_alt.OCR_HEAD + "— 1쪽 —\n인식한 글", "그림 PDF 글자 인식 12자(1쪽) — 참고용, 판정에 안 씀"))
    pdf = {"oriFileNm": "1_ 공고_최적화.pdf", "brdId": "GS0401", "seq": "314821", "fileSeq": "1", "fileTp": "A"}
    files = [pdf, {"oriFileNm": "2_ 제출서류 양식.hwpx", "brdId": "GS0401", "seq": "314821", "fileSeq": "2"}]
    c = C({sh_rental.file_url(pdf): b"%PDF-1.4"})
    text, msg, n = sh_rental.alt_text(c, files, pdf, "314821", "글자를 못 읽는 PDF(26자)")
    assert text is None and n and "참고용, 판정에 안 씀" in msg
    assert (tmp_path / "ocr" / "314821.txt").read_text(encoding="utf-8").startswith("※ 글자 인식본(OCR)")
    assert sh_rental.alt_text(C(), files, pdf, "314821", "글자를 못 읽는 PDF(26자)")[1].endswith("글자 인식본 있음(참고용, 판정에 안 씀)")   # 다음 실행: 다시 받지 않음


def test_screen_shows_notice_miss_behind_switch():
    html = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    assert "on('notice_alt') && N.notice_miss ? `<div class=\"note warn\" id=\"rsec-miss\"><b style=\"font-size:14px\">공고문 미수집</b>" in html
    assert "on('notice_alt') && N.notice_miss ? '공고문 미수집' : '일정 공고문 확인'" in html
    import json
    f = json.loads((ROOT / "docs/config.json").read_text(encoding="utf-8"))["features"]
    assert f.get("notice_alt") is True



def dist_hwp(paras: list, seed: int = 0x1234ABCD, broken: bool = False) -> bytes:
    """시험용 배포용 문서: ViewText/Section0 = 열쇠 레코드(태그 28, 256바이트) + AES-128(ECB) 암호문(압축한 본문)."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    plain = bytearray(struct.pack("<I", seed) + bytes((i * 7 + 3) & 0xFF for i in range(252)))
    off = 4 + (seed & 0xF)
    key = bytes(plain[off:off + 16])
    st, n, k, enc = seed, 0, 0, bytearray(plain)
    for i in range(256):
        if n == 0:
            st = (st * 214013 + 2531011) & 0xFFFFFFFF
            k = (st >> 16) & 0xFF
            st = (st * 214013 + 2531011) & 0xFFFFFFFF
            n = ((st >> 16) & 0xF) + 1
        if i >= 4:
            enc[i] ^= k
        n -= 1
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = co.compress(b"".join(para(p) for p in paras)) + co.flush()
    body += b"\0" * (-len(body) % 16)
    e = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    sec = (b"\0" * 4 if broken else struct.pack("<I", 28 | (256 << 20))) + bytes(enc) + e.update(body) + e.finalize()
    fh = b"HWP Document File".ljust(32, b"\0") + struct.pack("<II", 0x05010000, 5) + b"\0" * 216
    return cfb({"FileHeader": fh, "BodyText/Section0": b"\0" * 16, "ViewText/Section0": sec})


def test_hwp_distribution_doc_is_read_only_with_switch():
    """기능 hwp_dist (2026-12-23 운영자 '1234전부진행' ②): 배포용 문서(GH-65449 장기전세 공고문)는 스위치가 켜져 있을 때만 풀어 읽는다"""
    d = dist_hwp(["신청접수 2026.12.28(월) ~ 2026.12.30(수)"] + [LINE] * 12)
    assert notice_alt.hwp_to_text(d, allow_dist=False) == (None, "배포용 HWP(본문이 암호화되어 있음)")
    t, m = notice_alt.hwp_to_text(d)
    assert t and m.endswith("(배포용 문서)") and "신청접수 2026.12.28(월) ~ 2026.12.30(수)" in t and t.count("무주택세대구성원") == 12
    t, m = notice_alt.hwp_to_text(dist_hwp([LINE] * 12, broken=True))
    assert t is None and "해석 실패" in m                       # 열쇠 자료가 없으면 추측하지 않는다
