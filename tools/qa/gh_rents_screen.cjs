// 기능 gh_rents 화면 검사 (2026-12-25): GH 공고에 임대조건 줄(rents)이 실리면 상세 '보증금·월 임대료'에 줄마다 보이는지,
// 월 임대료가 없는 장기전세 줄은 '전세보증금 … · 월 임대료 없음'으로 보이고 '월 0원'이 나오지 않는지, 타일·목록 한 줄도 같은지 본다.
// 사용: NODE_PATH=$(npm root -g) node tools/qa/gh_rents_screen.cjs [스크린샷 경로]
const { chromium } = require('playwright');
const { readFileSync, existsSync } = require('node:fs');
const { join, extname } = require('node:path');
const DOCS = join(__dirname, '../../docs');
const KST = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
(async () => {
  const b = await chromium.launch({ executablePath: existsSync('/opt/pw-browsers/chromium') ? '/opt/pw-browsers/chromium' : undefined });
  const page = await b.newPage({ viewport: { width: 390, height: 844 } });
  const errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.route('**/*', r => { const u = new URL(r.request().url()); if (u.hostname !== 'qa.local') return r.abort();
    const f = join(DOCS, u.pathname === '/' ? 'index.html' : decodeURIComponent(u.pathname.slice(1))); if (!existsSync(f)) return r.fulfill({ status: 404, body: '' });
    let body = readFileSync(f);
    if (u.pathname === '/config.json') { const c = JSON.parse(body); c.features = Object.assign({}, c.features, { lh_rental: true, gh_rental: true, gh_rents: !process.env.GH_RENTS_OFF }); body = JSON.stringify(c); }
    if (u.pathname === '/gh-rental.json') { const d = JSON.parse(body); Object.assign(d.notices[0], { _probe: true, posted: KST, close: null, schedule: [], notice_miss: null }); body = JSON.stringify(d); }   // 접수가 끝난 공고만 있으면 화면이 목록에서 빼므로 하나를 열린 공고로
    r.fulfill({ status: 200, body, contentType: { '.html': 'text/html', '.json': 'application/json' }[extname(f)] || 'application/octet-stream' }); });
  await page.goto('http://qa.local/', { waitUntil: 'networkidle' });
  await page.evaluate(() => new Promise(res => { loadRental(); const t = setInterval(() => { if (RENTAL && RENTAL.notices.some(x => x._probe)) { clearInterval(t); res(); } }, 50); setTimeout(res, 2500); }));
  const out = await page.evaluate(kst => {
    const i = RENTAL.notices.findIndex(x => x._probe); if (i < 0) return null;
    const keep = RENTAL.notices[i];
    const mk = rents => { const N = Object.assign({}, keep, { posted: kst, close: null, notice_miss: null, rents, schedule: [{ apply_start: kst, apply_end: kst, quote: 'q' }] }); RENTAL.notices[i] = N; S.rid = N.id; const o = { html: vRDetail(), from: lhRentFrom(N), min: rMin(N) }; RENTAL.notices[i] = keep; return o; };
    return { jeonse: mk([{ complex: '힐스테이트구리역', type: '59(B)형', group: null, deposit: 308935000, rent: 0, jeonse: true }, { complex: '대곡역두산위브', type: '34형', group: null, deposit: 170000000, rent: 0, jeonse: true }]),
      month: mk([{ complex: '안양냉천', type: '39', group: '대학생', deposit: 85680000, rent: 371280, jeonse: false }, { complex: '안양냉천', type: '39', group: '청년(소득有)', deposit: 90720000, rent: 393120, jeonse: false }]),
      none: mk([]) };
  }, KST);
  const fails = [];
  if (!out) fails.push('GH 공고를 화면에서 찾지 못함');
  else {
    const j = out.jeonse, m = out.month;
    if (!j.html.includes('<b>힐스테이트구리역 59(B)형</b>') || !j.html.includes('전세보증금 308,935,000원') || !j.html.includes('월 임대료 없음')) fails.push('전세 줄이 보이지 않음');
    if (/월 0원|월 0만/.test(j.html) || /월 0/.test(j.from) || /월 0/.test(j.min)) fails.push("전세인데 '월 0원'이 보임");
    if (j.from !== '전세보증금 1억 7,000만원~') fails.push('목록 한 줄(전세)이 다름: ' + j.from);
    if (!/1\.7억~<br><small[^>]*>전세<\/small>/.test(j.min)) fails.push('타일(전세)이 다름: ' + j.min);
    if (!m.html.includes('<b>안양냉천 39</b>') || !m.html.includes('보증금 85,680,000원 · 월 371,280원') || !m.html.includes('청년(소득有)') || !m.html.includes('보증금 90,720,000원 · 월 393,120원')) fails.push('월 임대료 줄이 보이지 않음');
    if (m.from !== '보증금 8,568만원~ · 월 37.1만원~') fails.push('목록 한 줄(월세)이 다름: ' + m.from);
    if (!out.none.html.includes('보증금·월 임대료와 주택 목록은 공고문을 확인하세요') || out.none.from !== '') fails.push('임대조건이 없을 때 안내가 다름');
    if (!j.html.includes('출처: GH 모집공고문 임대조건 표') || j.html.includes('서로 바꿀 수 있어요') || !m.html.includes('서로 바꿀 수 있어요(전환)')) fails.push('출처·전환 안내가 다름');
    if (process.argv[2]) { await page.evaluate(h => { document.body.innerHTML = '<main style="padding:12px;display:flex;flex-direction:column;gap:12px">' + h + '</main>'; }, j.html); await page.screenshot({ path: process.argv[2], fullPage: true }); }
  }
  for (const e of errs) fails.push('화면 오류: ' + e);
  await b.close();
  console.log(fails.length ? '[GH 임대조건 화면·실패]\n' + fails.join('\n') : `[GH 임대조건 화면] 통과 — 전세 '${out.jeonse.from}', 월세 '${out.month.from}'`);
  process.exit(fails.length ? 1 : 0);
})();
