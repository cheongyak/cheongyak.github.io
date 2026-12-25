// 판정 검증 사례 실행 (기능: judge_cases): tests/judge/cases.json 의 기대값과 화면 판정 엔진(docs/index.html)의 결과를 비교한다.
// 사용: node tools/judge_check.cjs [--chromium /path/to/chrome]   (playwright 필요)
// 결과: 표준 출력 요약 + docs/judge-status.json, 하나라도 다르면 종료 코드 1
const { chromium } = require('playwright');   // NODE_PATH 로 전역 설치본도 찾는다
const { readFileSync, writeFileSync, existsSync } = require('node:fs');
const { join, extname } = require('node:path');

(async () => {
const ROOT = join(__dirname, '..');
const DOCS = join(ROOT, 'docs');
const cases = JSON.parse(readFileSync(join(ROOT, 'tests/judge/cases.json'), 'utf8'));
const listings = JSON.parse(readFileSync(join(ROOT, 'tests/judge/listings.json'), 'utf8'));
const lhNotices = existsSync(join(ROOT, 'tests/judge/lh_notices.json')) ? JSON.parse(readFileSync(join(ROOT, 'tests/judge/lh_notices.json'), 'utf8')) : [];   // 기능 lh_rental — 정답 데이터에서 만든 임대 공고 조건
  lhNotices.push(...(existsSync(join(ROOT, 'tests/judge/sh_notices.json')) ? JSON.parse(readFileSync(join(ROOT, 'tests/judge/sh_notices.json'), 'utf8')) : []));   // 기능 sh_judge — SH 정답 데이터에서 만든 공고 조건
  lhNotices.push(...(existsSync(join(ROOT, 'tests/judge/lh_synthetic.json')) ? JSON.parse(readFileSync(join(ROOT, 'tests/judge/lh_synthetic.json'), 'utf8')) : []));   // 공고문을 잘못 읽은 경우 모의 (make_judge_cases)
const exe = process.argv.includes('--chromium') ? process.argv[process.argv.indexOf('--chromium') + 1] : (existsSync('/opt/pw-browsers/chromium') ? '/opt/pw-browsers/chromium' : undefined);
const TYPES = { '.html':'text/html', '.json':'application/json', '.js':'text/javascript', '.png':'image/png', '.webmanifest':'application/manifest+json', '.txt':'text/plain' };

const browser = await chromium.launch(exe ? { executablePath: exe } : {});
const page = await browser.newPage();
const errors = [];
page.on('pageerror', e => errors.push(e.message));
await page.route('**/*', route => {
  const u = new URL(route.request().url());
  if (u.hostname !== 'judge.local') return route.abort();
  const f = join(DOCS, u.pathname === '/' ? 'index.html' : decodeURIComponent(u.pathname.slice(1)));
  if (!existsSync(f)) return route.fulfill({ status: 404, body: '' });
  route.fulfill({ status: 200, body: readFileSync(f), contentType: TYPES[extname(f)] || 'application/octet-stream' });
});
await page.goto('http://judge.local/', { waitUntil: 'networkidle' });
await page.waitForTimeout(500);

const results = await page.evaluate(({ cases, listings, lhNotices }) => {
  const lhById = Object.fromEntries(lhNotices.map(x => [x.id, x]));
  const byId = Object.fromEntries(listings.map(x => [x.id, fromApi(x)]));
  const out = [];
  for (const c of cases) {
    const L = byId[c.listing];
    S.profile = Object.assign({}, DEFAULT_PROFILE, c.profile); save();
    const p = S.profile;
    let got;
    try {
      if (c.fn === 'score') got = { parts: myScore(L, p).parts.map(x => x.v) };
      else if (c.fn === 'sp') { const r = spJudge(L, p, c.type); got = { s: r.s, ...(c.expect.stage ? { stage: r.stage ? r.stage[0] : null } : {}) }; }
      else if (c.fn === 'acct') { const it = accountItems(L, p) || []; got = { '가입기간': (it.find(i => i.k === '청약통장 가입기간') || {}).s, '예치금': (it.find(i => i.k === '예치금 (민영)') || {}).s }; }
      else if (c.fn === 'pubgen') { const it = pubGeneralItems(L, p); got = { '소득': (it.find(i => i.k.startsWith('소득')) || {}).s }; }
      else if (c.fn === 'town') { const it = townItems(L, p); got = {}; for (const k of Object.keys(c.expect)) got[k] = (it.find(i => i.k === k + ' (신혼희망타운)') || {}).s; }
      else if (c.fn === 'bucket') got = { b: eligBucket(L, p) };
      else if (c.fn === 'item') { const it = c.item === '거주지' ? residenceItem(L, p) : eligibility(L, p).items.find(i => i.k === c.item); got = { s: it ? it.s : 'none' }; }
      else if (c.fn === 'home') { const it = eligibility(L, p).items.find(i => i.k === '무주택 세대') || {}; got = { s: it.s }; }
      else if (c.fn === 'lhrent') { const r = rentalJudge(lhById[c.notice], p); got = {}; for (const k of Object.keys(c.expect)) got[k] = (r.groups.find(g => g.key === k) || {}).s; }
      else if (c.fn === 'contract') {   /* 기능 contract_from_notice: 공고문 분양대금 비율로 계약금·준비 여부 (사례에 공고 원자료와 스위치 값을 함께 둔다) */
        const F0 = CONFIG.features; CONFIG.features = Object.assign({}, F0, { contract_from_notice: c.feature });
        try { const L2 = fromApi(c.raw), f = funding(L2, p, planOpt(L2)); got = { amt: Math.round(f.contractAmt * 10000), ok: f.contractOk, mid: L2.midRate }; } finally { CONFIG.features = F0; } }
      else if (c.fn === 'dsr') {   /* 기능 dsr_detail: 스트레스 금리·기존 대출·받을 신용대출로 소득 기준 한도 (사례에 공고 원자료·대출 조건·스위치 값을 함께 둔다, 2026-11-23) */
        const F0 = CONFIG.features, LN0 = S.loan; CONFIG.features = Object.assign({}, F0, { dsr_detail: c.feature }); S.loan = Object.assign({}, c.loan);
        try { const L2 = fromApi(c.raw), f = funding(L2, p, planOpt(L2)), D = f.dsr; const r = v => Math.round(v * 10000);
          got = { st: D ? Math.round(D.st.add * 1000) : null, years: D ? D.years : null, dsr: r(f.loanDsr), exist: D ? r(D.existing) : null, fut: D ? r(D.fut) : null }; } finally { CONFIG.features = F0; S.loan = LN0; } }
      else if (c.fn === 'ltv') {   /* 기능 first_home_ltv: 생애최초·서민·실수요자 집값 기준 비율 (2026-11-23) */
        const F0 = CONFIG.features; CONFIG.features = Object.assign({}, F0, { first_home_ltv: c.feature });
        try { const L2 = fromApi(c.raw), f = funding(L2, p, planOpt(L2)); got = { ltv: Math.round(f.ltvRate * 100), amt: Math.round(f.loanLtv * 10000) }; } finally { CONFIG.features = F0; } }
      else if (c.fn === 'policy') {   /* 기능 policy_loan: 정책대출 자격·한도 (기준일 c.asOf 고정, 금리·만기는 기본값 4%·30년, 2026-11-24) */
        const LN0 = S.loan; S.loan = {};
        try { const L2 = fromApi(c.raw), inc = eok((p.income || 0) + (p.married ? (p.spouseIncome || 0) : 0)), D = dsrDetail(L2, p, inc), has = L2.mktBase > 0;
          const P = policyLoan(c.key, L2, p, D, has ? Math.min(L2.price, L2.mktBase) : L2.price, has ? Math.max(L2.price, L2.mktBase) : L2.price, L2.area, c.asOf);
          got = P.ok ? { ok: true, cap: Math.round(P.cap * 10000), ltv: Math.round(P.ltv * 100), dti: Math.round(P.dti * 100), loan: Math.round(P.loan * 10000) } : { ok: false, cap: null, ltv: null, dti: null, loan: 0 }; } finally { S.loan = LN0; } }
      else if (c.fn === 'region') { const L2 = fromApi(c.raw), r = residenceItem(L2, p), w = wsRegion(L2, p, 'newlywed'); got = { s: r.s, v: r.v.startsWith(c.expect.v) ? c.expect.v : r.v, pct: w ? w.pct : null, ...('few' in c.expect ? { few: /기회가 적어요/.test(r.note) } : {}), ...('reach' in c.expect ? { reach: wsPlan(L2, p, { type:'newlywed', pub: L2.houseDtl === '국민', stage:null }).reach } : {}) }; }   /* 지역별 배정 비율: 어느 몫인지·노릴 수 있는 몫 % (2026-12-21) */
      else if (c.fn === 'duty') got = { s: jeonseCheck(fromApi(c.raw)).status };   /* 실거주 의무 → 전세 가능 여부 (사례에 공고 원자료를 함께 둔다, 2026-11-11) */
      else if (c.fn === 'residence') { const r = residenceItem(L, p); got = { s: r.s, v: r.v.startsWith(c.expect.v) ? c.expect.v : r.v }; }
    } catch (e) { got = { error: e.message }; }
    out.push({ id: c.id, ok: JSON.stringify(got) === JSON.stringify(c.expect), got, expect: c.expect, basis: c.basis });
  }
  return out;
}, { cases, listings, lhNotices });

const bad = results.filter(r => !r.ok);
const status = { at: new Date().toISOString(), total: results.length, passed: results.length - bad.length, failed: bad.map(r => ({ id: r.id, expect: r.expect, got: r.got, basis: r.basis })), pageErrors: errors };
writeFileSync(join(DOCS, 'judge-status.json'), JSON.stringify(status, null, 1) + '\n');
console.log(`[판정 검증] 사례 ${results.length}건 중 ${results.length - bad.length}건 일치` + (bad.length ? ` · 불일치 ${bad.length}건` : ''));
for (const r of bad) console.log(`[판정 검증·불일치] ${r.id}: 기대 ${JSON.stringify(r.expect)} ≠ 화면 ${JSON.stringify(r.got)} (${r.basis})`);
if (errors.length) console.log('[판정 검증·화면 오류] ' + errors.join(' | '));
await browser.close();
process.exit(bad.length || errors.length ? 1 : 0);
})();
