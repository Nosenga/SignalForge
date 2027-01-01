/* SignalForge dashboard. Plain JS, no libraries. life.js loads first (counters, clocks, live quotes). */
const $ = (id) => document.getElementById(id);
const toDate = (s) => new Date(s.endsWith('Z') || /[+-]\d\d:\d\d$/.test(s) ? s : s + 'Z');
const fmtTime = (s) => s ? toDate(s).toLocaleString([], {dateStyle:'medium', timeStyle:'short'}) : '–';
const fmtShort = (s) => s ? toDate(s).toLocaleString([], {weekday:'short', hour:'2-digit', minute:'2-digit'}) : '–';
const fmtClock = (s) => s ? new Date(s).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'}) : '–';
const ago = (s) => { const m = Math.round((Date.now() - toDate(s)) / 60000);
  return m < 60 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)} days ago`; };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const TF = {'1d':'D1','1h':'H1','15min':'M15','30min':'M30','4h':'H4','5min':'M5'};
const tfOf = (s) => TF[s.interval] || (s.strategy_name || '').split('_').pop();
const setupName = (n) => { const p = (n || '').split('_'); p.pop();
  return ({'EMA Pullback':'EMA pullback', 'EMA Trend':'EMA crossover', 'SMC Sweep':'Liquidity sweep'})[p.join(' ')] || p.join(' ') || n; };
const sideBadge = (side) => side === 'BUY' ? '<span class="badge badge-green">▲ BUY</span>'
  : side === 'SELL' ? '<span class="badge badge-red">▼ SELL</span>' : '<span class="badge badge-yellow">● ' + esc(side || 'HOLD') + '</span>';
const trendBadge = (t, title = '') => {
  const tt = title ? ` title="${esc(title)}"` : '';
  return t === 'up' ? `<span class="badge badge-green"${tt}>▲ Up</span>`
    : t === 'down' ? `<span class="badge badge-red"${tt}>▼ Down</span>`
    : t ? `<span class="badge badge-yellow"${tt}>● Flat</span>` : '<span class="text-3">–</span>'; };
const statusBadge = (s) => {
  const r = s.result_r != null ? ` ${s.result_r > 0 ? '+' : ''}${s.result_r}R` : '';
  if (s.status === 'PENDING') return `<span class="badge badge-blue">OPEN${s.tp1_hit ? ' · TP1 ✓' : ''}</span>`;
  if (s.status === 'WIN') return `<span class="badge badge-green">WIN${r}</span>`;
  if (s.status === 'LOSS') return `<span class="badge badge-red">LOSS${r}</span>`;
  if (s.status === 'HELD') return '<span class="badge badge-yellow" title="Inside a high-impact news window: not to be entered, not tracked">HELD · news</span>';
  if (s.status === 'EXPIRED') return `<span class="badge badge-yellow">EXPIRED${r}</span>`;
  if (s.status === 'RETIRED') return '<span class="badge badge-yellow" title="Symbol or timeframe no longer scanned">RETIRED</span>';
  return '<span class="badge badge-yellow">' + esc(s.status) + '</span>';
};
const verdictBadge = (s) => !s.verdict ? '<span class="text-3">–</span>' :
  `<span class="badge ${s.verdict === 'Supportive' ? 'badge-green' : s.verdict === 'Cautious' ? 'badge-red' : 'badge-yellow'}" title="Advisory only. ${esc((s.verdict_factors || []).join(' | '))}">${esc(s.verdict)} ${s.verdict_score > 0 ? '+' : ''}${s.verdict_score}</span>`;
const resultBadge = (r) => r === 'WIN' ? '<span class="badge badge-green">WIN</span>'
  : r === 'LOSS' ? '<span class="badge badge-red">LOSS</span>' : '<span class="badge badge-blue">OPEN</span>';
const signed = (n, suffix = 'R') => `<span class="${n > 0 ? 'text-green' : n < 0 ? 'text-red' : ''}">${n > 0 ? '+' : ''}${n}${suffix}</span>`;

function toast(msg, kind = 'info') {
  const icons = {success:'✓', error:'✕', info:'i', warning:'!'};
  const el = document.createElement('div');
  el.className = `toast toast-${kind}`;
  const life = kind === 'error' ? 6000 : 3500;
  el.innerHTML = `<span class="toast-icon">${icons[kind]}</span><span>${esc(msg)}</span>`;
  $('toasts').appendChild(el);
  setTimeout(() => { el.classList.add('leaving'); setTimeout(() => el.remove(), 260); }, life);
}

async function api(path, opts) {
  const r = await fetch(path, opts);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || r.statusText);
  return body;
}

async function copyText(text, label) {
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
    else {   // phones opening the dashboard over the LAN (http) have no clipboard API
      const t = document.createElement('textarea'); t.value = text; t.style.position = 'fixed'; t.style.opacity = '0';
      document.body.appendChild(t); t.select(); document.execCommand('copy'); t.remove();
    }
    toast(`${label} ${text} copied`, 'success');
  } catch (e) { toast('Copy failed: ' + e.message, 'error'); }
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('.copy');
  if (b) { e.stopPropagation(); copyText(b.dataset.v, b.dataset.l);
    b.classList.add('copied'); b.textContent = '✓'; setTimeout(() => { b.classList.remove('copied'); b.textContent = 'copy'; }, 1400); }
});

// ------------------------------------------------------------------ news
function renderNews(n) {
  const set = (html) => { $('newsList').innerHTML = html; $('newsSide').innerHTML = html; };
  if (!n || n.mode === 'off') return set('<li class="empty">News guard is off (NEWS_GUARD in .env).</li>');
  if (!n.usable) return set('<li class="empty text-yellow">News calendar unavailable. Check ForexFactory before entering.</li>');
  set((n.upcoming || []).slice(0, 6).map(e => { const left = toDate(e.time) - Date.now();
    return `<li class="${left > 0 && left < 3600e3 ? 'soon' : ''}"><time>${fmtShort(e.time)}</time><b>${esc(e.currency)}</b><span>${esc(e.title)}</span></li>`; }).join('')
    || '<li class="empty">No high-impact news for your symbols in the next 24 hours.</li>');
}

// ------------------------------------------------------------------ market
let lastResults = [];
function marketClosed(results) {
  const ok = results.filter(r => r.status !== 'error');
  return ok.length > 0 && ok.every(r => (r.note || '').includes('old'));
}

const prevTrend = {}, prevClose = {};
// ------------------------------------------------------------------ market organisation
const MAJORS = ['EURUSD', 'GBPUSD', 'AUDUSD', 'NZDUSD', 'USDCAD', 'USDCHF', 'USDJPY'];
const CRYPTO = ['BTC', 'ETH', 'LTC', 'XRP', 'SOL', 'ADA', 'DOGE', 'BNB'];
function assetClass(sym) {
  if (/^(XAU|XAG|XPT|XPD)/.test(sym) || /PLATINUM|PALLADIUM/i.test(sym)) return 'metals';
  if (/OIL|BRENT|WTI|NGAS|NATGAS/.test(sym)) return 'energy';
  if (CRYPTO.some(c => sym.startsWith(c))) return 'crypto';
  if (/\d/.test(sym)) return 'indices';
  if (/^[A-Z]{6}$/.test(sym)) return MAJORS.includes(sym) ? 'majors' : 'crosses';
  return 'other';
}
const GROUPS = [['live', 'Your live symbols'], ['majors', 'Forex majors'], ['crosses', 'Forex crosses & exotics'], ['metals', 'Metals'],
                ['indices', 'Indices'], ['energy', 'Energy'], ['crypto', 'Crypto'], ['other', 'Other']];
const TABS = [['all', 'All'], ['live', 'Live'], ['forex', 'Forex'], ['metals', 'Metals'], ['indices', 'Indices'], ['energy', 'Energy'], ['crypto', 'Crypto']];
const mkt = { tab: localStorage.getItem('sf_mkt_tab') || 'all', sort: localStorage.getItem('sf_mkt_sort') || 'name',
              aligned: localStorage.getItem('sf_mkt_aligned') === '1', folded: new Set(JSON.parse(localStorage.getItem('sf_mkt_folded') || '[]')) };
const liveSyms = () => (lastStatus && lastStatus.symbols) || [];
const inTab = (sym, tab) => tab === 'all' ? true : tab === 'live' ? liveSyms().includes(sym)
  : tab === 'forex' ? ['majors', 'crosses'].includes(assetClass(sym)) : assetClass(sym) === tab;
function alignment(tfs) {   // +n all up, -n all down, else 0; strength = how many timeframes agree
  const ts = ['D1', 'H4', 'H1', 'M15', 'M5'].filter(tf => tfs[tf] && !tfs[tf].error).map(tf => tfs[tf].trend);
  const up = ts.filter(t => t === 'up').length, down = ts.filter(t => t === 'down').length;
  return { all: ts.length && (up === ts.length ? 1 : down === ts.length ? -1 : 0), score: Math.abs(up - down) + (up === ts.length || down === ts.length ? 10 : 0) };
}
function saveMkt() {
  localStorage.setItem('sf_mkt_tab', mkt.tab); localStorage.setItem('sf_mkt_sort', mkt.sort);
  localStorage.setItem('sf_mkt_aligned', mkt.aligned ? '1' : '0'); localStorage.setItem('sf_mkt_folded', JSON.stringify([...mkt.folded]));
}
function paintMarketQuotes() {
  document.querySelectorAll('td.live-q[data-q]').forEach(td => {
    const q = SFLife.quotes[td.dataset.q]; if (!q) return;
    const sp = td.firstElementChild, old = sp.textContent;
    sp.textContent = q.bid;
    if (old !== String(q.bid) && old !== '–') SFLife.flash(sp, SFLife.quoteDir(td.dataset.q));
  });
}
function quoteSymbols() {
  const syms = signalRows.filter(s => s.status === 'PENDING').map(s => s.symbol);
  if (location.hash === '#market') document.querySelectorAll('td.live-q[data-q]').forEach(td => syms.push(td.dataset.q));
  return syms;
}

function renderMarket(results) {
  lastResults = results;
  if (!results.length) {
    $('marketRows').innerHTML = '<tr><td colspan="10" class="empty">No scan yet. Press Scan now.</td></tr>';
    $('marketBanner').innerHTML = ''; $('cards').innerHTML = ''; return;
  }
  const closed = marketClosed(results);
  const latest = results.map(r => r.bar_close).filter(Boolean).sort().pop();
  $('marketBanner').innerHTML = closed ? `<div class="banner"><span><b>Market closed.</b> Last candle closed ${fmtTime(latest)}. New signals start again when the market reopens (Sunday night / Monday).</span></div>` : '';
  const bySym = {};
  results.forEach(r => (bySym[r.symbol] = bySym[r.symbol] || {})[r.timeframe || TF[r.interval]] = r);
  const q = ($('mktFilter').value || '').trim().toUpperCase();
  const openBy = {}; signalRows.filter(x => x.status === 'PENDING').forEach(x => openBy[x.symbol] = (openBy[x.symbol] || 0) + 1);
  const rowHtml = ([sym, tfs]) => {
    const cell = (tf) => { const r = tfs[tf]; if (!r) return '<td><span class="text-3">–</span></td>';
      if (r.error) return `<td><span class="badge badge-red" title="${esc(r.error)}">Error</span></td>`;
      const k = sym + tf, changed = prevTrend[k] && prevTrend[k] !== r.trend; prevTrend[k] = r.trend;
      return `<td><span class="${changed ? 'pop' : ''}">${trendBadge(r.trend, (r.reason || '') + (r.indicators ? ` · RSI ${r.indicators.rsi14}` : ''))}</span></td>`; };
    const main = tfs.M5 || tfs.M15 || tfs.H1 || tfs.H4 || tfs.D1 || {};
    const order = ['D1', 'H4', 'H1', 'M15', 'M5'].filter(tf => tfs[tf] && !tfs[tf].error);
    const ts = order.map(tf => tfs[tf].trend);
    const td = !ts.length ? '<span class="text-3">–</span>'
      : ts.every(t => t === 'up') ? '<span class="badge badge-green badge-aligned" title="Every timeframe points up">▲ All aligned</span>'
      : ts.every(t => t === 'down') ? '<span class="badge badge-red badge-aligned" title="Every timeframe points down">▼ All aligned</span>'
      : `<span class="badge badge-yellow" title="${esc(order.map((tf, k) => tf + ' ' + ts[k]).join(', '))}">● Mixed</span>`;
    const close = (main.indicators || {}).close;
    if (close != null) setTimeout(() => { prevClose[sym] = close; });
    const waiting = [...new Set(Object.values(tfs).map(r => r.reason).filter(Boolean))][0] || '';
    return `<tr class="m-row"><td class="mono sym-cell"><b>${esc(sym)}</b>${openBy[sym] ? `<a class="open-pill" href="#signals" title="Open signals on ${esc(sym)}">${openBy[sym]} open</a>` : ''}</td>${cell('D1')}${cell('H4')}${cell('H1')}${cell('M15')}${cell('M5')}<td>${td}</td>
      <td class="num mono opt"><span class="${close != null && prevClose[sym] != null && close !== prevClose[sym] ? (close > prevClose[sym] ? 'flash-up' : 'flash-down') : ''}">${close ?? '–'}</span></td>
      <td class="live-q" data-q="${esc(sym)}"><span>${SFLife.quotes[sym] ? SFLife.quotes[sym].bid : '–'}</span></td><td class="opt text-3 wait-cell" title="${esc(waiting)}"><span>${esc(waiting)}</span></td></tr>`;
  };
  // filter -> group -> sort
  let entries = Object.entries(bySym).filter(([sym, tfs]) => (!q || sym.includes(q)) && inTab(sym, mkt.tab) && (!mkt.aligned || alignment(tfs).all));
  const live = liveSyms();
  const groupOf = (sym) => live.includes(sym) ? 'live' : assetClass(sym);
  const cmp = mkt.sort === 'trend' ? (a, b) => alignment(b[1]).score - alignment(a[1]).score || a[0].localeCompare(b[0])
    : mkt.sort === 'open' ? (a, b) => (openBy[b[0]] || 0) - (openBy[a[0]] || 0) || a[0].localeCompare(b[0])
    : (a, b) => a[0].localeCompare(b[0]);
  let html = '';
  GROUPS.forEach(([g, label]) => {
    const rows = entries.filter(([sym]) => groupOf(sym) === g).sort(cmp); if (!rows.length) return;
    const al = rows.map(([, tfs]) => alignment(tfs).all), up = al.filter(x => x === 1).length, dn = al.filter(x => x === -1).length;
    const folded = mkt.folded.has(g) && !q;
    html += `<tr class="grp-row ${g === 'live' ? 'grp-live' : ''} ${folded ? 'collapsed' : ''}" data-g="${g}"><td colspan="10"><span class="chev">▼</span><span class="g-name">${esc(label)}</span>
      <span class="g-meta">${rows.length} symbol${rows.length > 1 ? 's' : ''} · aligned <span class="text-green">▲${up}</span> <span class="text-red">▼${dn}</span> · ${rows.length - up - dn} mixed</span></td></tr>`;
    html += rows.map(rowHtml).join('').replaceAll('<tr class="m-row">', `<tr class="m-row ${folded ? 'hide' : ''}" data-g="${g}">`);
  });
  $('marketRows').innerHTML = html || '<tr><td colspan="10" class="empty">No symbols match these filters.</td></tr>';
  $('mktCount').textContent = `${entries.length} of ${Object.keys(bySym).length} symbols`;
  const counts = Object.fromEntries(TABS.map(([t]) => [t, Object.keys(bySym).filter(sym => inTab(sym, t)).length]));
  $('mktTabs').innerHTML = TABS.filter(([t]) => t === 'all' || counts[t]).map(([t, l]) =>
    `<button type="button" class="mkt-tab ${mkt.tab === t ? 'active' : ''}" data-t="${t}">${l}<span class="n">${counts[t]}</span></button>`).join('');
  $('cards').innerHTML = results.map((r, ci) => {
    const i = r.indicators || {};
    const note = closed ? (r.note || '').replace(/;?\s*Latest candle is old[^;]*/,'').trim() : r.note;
    return `<div class="mcard" style="--d:${Math.min(ci, 20) * 0.03}s">
      <div style="display:flex;justify-content:space-between"><span><span class="sym">${esc(r.symbol)}</span> <span class="tf">${esc(r.timeframe || r.interval)}</span></span>
        ${r.error ? '<span class="badge badge-red">Error</span>' : trendBadge(r.trend)}</div>
      ${r.error ? `<div class="err">${esc(r.error)}</div>` : `
      <div class="kv"><span>Close</span><span>${i.close}</span><span>EMA 20 / 50</span><span>${i.ema20} / ${i.ema50}</span>
        <span>EMA 200</span><span>${i.ema200}</span><span>RSI 14</span><span>${i.rsi14}</span><span>ATR 14</span><span>${i.atr14}</span></div>
      <div class="notes"><span>EMA: ${esc(r.reason)}</span><span>SMC: ${esc(r.smc_state || '–')}</span>
        ${r.htf_trend ? `<span>H4 trend: ${esc(r.htf_trend)} (M15/H1 trade only with it)</span>` : ''}
        ${note ? `<span class="text-yellow">${esc(note)}</span>` : ''}
        <span>Candle closed ${fmtTime(r.bar_close)} · ${esc(r.provider)}</span></div>`}
    </div>`; }).join('');
}

$('mktTabs').addEventListener('click', (e) => { const b = e.target.closest('.mkt-tab'); if (!b) return;
  mkt.tab = b.dataset.t; saveMkt(); renderMarket(lastResults); });
$('mktSort').value = mkt.sort; $('mktAligned').checked = mkt.aligned;
$('mktSort').onchange = () => { mkt.sort = $('mktSort').value; saveMkt(); renderMarket(lastResults); };
$('mktAligned').onchange = () => { mkt.aligned = $('mktAligned').checked; saveMkt(); renderMarket(lastResults); };
$('mktFold').onclick = () => {
  const gs = [...document.querySelectorAll('#marketRows .grp-row')].map(r => r.dataset.g);
  const allFolded = gs.every(g => mkt.folded.has(g));
  gs.forEach(g => allFolded ? mkt.folded.delete(g) : mkt.folded.add(g));
  $('mktFold').textContent = allFolded ? 'Fold all' : 'Unfold all'; saveMkt(); renderMarket(lastResults);
};
$('marketRows').addEventListener('click', (e) => {
  const gr = e.target.closest('.grp-row'); if (!gr) return;
  const g = gr.dataset.g, fold = !mkt.folded.has(g);
  fold ? mkt.folded.add(g) : mkt.folded.delete(g); saveMkt();
  gr.classList.toggle('collapsed', fold);
  document.querySelectorAll(`#marketRows tr.m-row[data-g="${g}"]`).forEach((r, i) => {
    r.classList.toggle('hide', fold);
    if (!fold) { r.classList.remove('row-in'); void r.offsetWidth; r.classList.add('row-in'); r.style.setProperty('--d', Math.min(i, 15) * 0.03 + 's'); }
  });
});

$('detailsBtn').onclick = () => {
  const c = $('cards'); c.hidden = !c.hidden;
  $('detailsBtn').textContent = c.hidden ? 'Show indicator details' : 'Hide indicator details';
};

// ------------------------------------------------------------------ trade now
function levelRow(label, v, entry, cls = '') {
  if (v == null) return '';
  const d = Math.abs(v - entry);
  return `<span class="lab">${label}</span><span class="val ${cls}">${v}</span>
    <span class="dist">${label === 'Entry' ? '' : '±' + +d.toFixed(5)}</span>
    <button class="copy" data-v="${v}" data-l="${label}" title="Copy ${label}">copy</button>`;
}

const lotText = (s) => s.sizing
  ? `<b>Lot ${s.sizing.lot}</b> (risks ${s.sizing.risk_money} ${esc(s.sizing.currency || '')}, ${s.sizing.risk_pct}%)${s.sizing.over_risk ? ' <span class="text-yellow" title="Even the broker minimum lot risks more than your RISK_PERCENT">min lot</span>' : ''}`
  : `Lot ${s.lot_size}`;
const tpLadder = (s) => (s.tp_levels && s.tp_levels.length)
  ? s.tp_levels.map(t => `${t.name} ${t.price} (${t.r}R${Math.abs(t.price - s.tp_price) < 1e-9 ? ', tracked' : ''})`).join(' · ') : '';

const watchBadge = (s) => !isProven(s)
  ? '<span class="badge badge-yellow" title="Watch-only: this setup did NOT pass the held-out backtest on this symbol (reports/symbol_scan_all.md). Tracked separately to see if it holds up.">UNPROVEN</span>' : '';

const mlBadge = (s) => s.ml_p == null ? '' :
  `<span class="badge ${s.ml_band === 'High' ? 'badge-green' : s.ml_band === 'Low' ? 'badge-red' : 'badge-yellow'}" title="Advisory ML score: estimated win chance ${Math.round(s.ml_p * 100)}% (typical ${Math.round((s.ml_base || 0) * 100)}%). Never blocks a signal. Unproven: coin flip on past data.">ML ${esc(s.ml_band)} ${Math.round(s.ml_p * 100)}%</span>`;

function tradeCard(s) {
  const held = s.status === 'HELD';
  const factors = (s.verdict_factors || []).filter(f => !f.startsWith('News:'));
  const plan = s.tp1_price != null
    ? `<div class="plan">${s.tp1_hit ? '✓ TP1 reached: half banked, stop moved to entry. ' : ''}Plan: close half at <b>TP1</b>, move the stop to entry, let the rest run to <b>TP2</b>.</div>` : '';
  return `<div class="tcard ${held ? 'held' : ''} ${!isProven(s) ? 'watch' : ''}" data-id="${s.id}">
    <div class="tcard-head">
      <div><div class="tcard-title">${sideBadge(s.side)}<span class="sym">${esc(s.symbol)}</span><span class="tf">${esc(tfOf(s))}</span>${Date.now() - toDate(s.timestamp) < 15 * 60e3 ? '<span class="new-tag">NEW</span>' : ''}</div>
        <div class="meta">${esc(setupName(s.strategy_name))} · ${fmtTime(s.timestamp)} (${ago(s.timestamp)})</div></div>
      <div class="tcard-badges">${watchBadge(s)}${verdictBadge(s)}${mlBadge(s)}</div>
    </div>
    ${!isProven(s) ? '<div class="watch-tag">Watch-only: not proven in testing. Demo only, or just watch it.</div>' : ''}
    ${held ? '<div class="held-tag">Held back for news: do not enter</div>' : ''}
    <div class="levels">
      ${levelRow('Entry', s.entry_price, s.entry_price)}
      ${s.exit_rule ? `<div class="plan">No stop and no target in this rule. <b>Exit:</b> ${esc(s.exit_rule)}.<br><span class="meta">Reference ${s.sl_price} (2.5 ATR) only sets the lot size and counts R; it is not a stop.</span></div>`
      : levelRow('SL', s.sl_price, s.entry_price, 'text-red')}
      ${s.exit_rule ? '' : (s.tp_levels && s.tp_levels.length) ? s.tp_levels.map(t => levelRow(t.name, t.price, s.entry_price, 'text-green')).join('')
        : s.tp1_price != null ? levelRow('TP1', s.tp1_price, s.entry_price, 'text-green') + levelRow('TP2', s.tp_price, s.entry_price, 'text-green')
        : levelRow('TP', s.tp_price, s.entry_price, 'text-green')}
    </div>
    ${held ? '' : liveRow(s)}
    ${held ? '' : challengeLine(s)}
    ${plan}
    ${s.why ? `<div class="why">${esc(s.why)}${s.why_source && s.why_source !== 'rules' ? ` <span class="meta">(AI note, explains only)</span>` : ''}</div>` : ''}
    ${s.news_note ? `<div class="note ${/held|care|unavailable/.test(s.news_note) ? 'warn' : ''}">${esc(s.news_note)}</div>` : ''}
    ${s.why_caution && s.why_caution !== s.news_note ? `<div class="note warn">${esc(s.why_caution)}</div>` : ''}
    ${factors.length ? `<details class="more"><summary>Why the insight says ${esc(s.verdict)}</summary><ul>${factors.map(f => `<li>${esc(f)}</li>`).join('')}</ul></details>` : ''}
    <div class="tcard-foot">
      <span class="meta">${lotText(s)} · check the spread first</span>
      ${held ? '' : `<button class="btn btn-ghost btn-sm" onclick="closeSignal(${s.id})">Mark closed</button>`}
    </div>
  </div>`;
}

// ------------------------------------------------------------------ live price on cards (MT5 ticks)
function liveRow(s) {
  const risk = Math.abs(s.entry_price - s.sl_price); if (!risk) return '';
  const maxR = (s.tp_levels && s.tp_levels.length) ? Math.max(...s.tp_levels.map(t => t.r)) : 2;
  const e = 100 / (maxR + 1);
  const tps = (s.tp_levels || []).map(t => `<span class="tp" style="left:${(t.r + 1) / (maxR + 1) * 100}%" title="${esc(t.name)}"></span>`).join('');
  return `<div class="live-row" hidden data-sym="${esc(s.symbol)}" data-side="${esc(s.side)}" data-entry="${s.entry_price}" data-sl="${s.sl_price}" data-max="${maxR}">
    <div class="live-top"><span>Live <span class="live-price">–</span></span><span class="live-r">–</span></div>
    <div class="track" style="--e:${e}%"><span class="entry"></span>${tps}<span class="dot"></span></div>
    <div class="track-labels"><span>SL −1R</span><span>entry</span><span>TP ${maxR}R</span></div></div>`;
}
function paintLiveRows() {
  document.querySelectorAll('.live-row').forEach(row => {
    const sym = row.dataset.sym, q = SFLife.quotes[sym];
    if (!q) { row.hidden = true; return; }
    row.hidden = false;
    const buy = row.dataset.side === 'BUY', entry = +row.dataset.entry, sl = +row.dataset.sl, maxR = +row.dataset.max;
    const px = buy ? q.bid : q.ask;                       // the price you would close at
    const r = (buy ? px - entry : entry - px) / Math.abs(entry - sl);
    const priceEl = row.querySelector('.live-price'), rEl = row.querySelector('.live-r'), dot = row.querySelector('.dot');
    const old = priceEl.textContent;
    priceEl.textContent = px;
    if (old !== '–' && old !== String(px)) SFLife.flash(priceEl, +px > +old ? 1 : -1);
    rEl.textContent = (r > 0 ? '+' : '') + r.toFixed(2) + 'R';
    rEl.className = 'live-r ' + (r > 0 ? 'text-green' : r < 0 ? 'text-red' : '');
    dot.style.left = Math.min(100, Math.max(0, (r + 1) / (maxR + 1) * 100)) + '%';
    dot.className = 'dot ' + (r > 0.05 ? 'up' : r < -0.05 ? 'down' : '');
  });
}
const seenIds = new Set(); let firstCards = true;
function animateCards() {
  let k = 0;
  document.querySelectorAll('#tradeNow .tcard[data-id], #tradeWatch .tcard[data-id]').forEach(c => {
    const id = +c.dataset.id;
    if (firstCards) { c.classList.add('enter'); c.style.setProperty('--d', Math.min(k++, 12) * 0.06 + 's'); }
    else if (!seenIds.has(id)) c.classList.add('is-new');
    seenIds.add(id);
  });
  firstCards = false;
  paintLiveRows();
}

function renderTradeNow(rows) {
  const live = rows.filter(s => s.status === 'PENDING' || (s.status === 'HELD' && Date.now() - toDate(s.timestamp) < 24 * 3600e3))
    .sort((a, b) => (a.status === 'HELD') - (b.status === 'HELD'));
  const proven = live.filter(isProven), watch = live.filter(s => !isProven(s));
  const openN = proven.filter(s => s.status === 'PENDING').length;
  SFLife.countUp($('statOpen'), openN);
  document.querySelectorAll('.nav-open').forEach(x => { x.textContent = openN || ''; });
  $('watchCount').textContent = `(${watch.filter(s => s.status === 'PENDING').length} open)`;
  $('tradeWatch').innerHTML = watch.map(tradeCard).join('') || '<div class="empty box">No watch-only signals open.</div>';
  const cards = proven.map(tradeCard).join('');
  $('tradeNow').innerHTML = cards || `<div class="empty box">No open signals right now. Setups only fire when all their rules line up, so quiet periods are normal. New ones also arrive in Telegram.</div>`;
  const done = signalRows.filter(s => ['WIN', 'LOSS', 'EXPIRED'].includes(s.status)).sort((a, b) => toDate(b.closed_at || b.timestamp) - toDate(a.closed_at || a.timestamp)).slice(0, 6);
  $('recent').innerHTML = done.map(s => `<li><span class="mono">${esc(s.symbol)}</span><small>${esc(setupName(s.strategy_name))} ${esc(tfOf(s))}${isProven(s) ? '' : ' · unproven'}</small>${statusBadge(s)}</li>`).join('')
    || '<li class="empty">Nothing closed yet.</li>';
  if (signalRows.length) animateCards();
}

// ------------------------------------------------------------------ signals table
const openRows = new Set();
function detailRow(s) {
  const li = (arr) => arr.length ? `<ul>${arr.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '<span class="text-3">–</span>';
  const result = s.status === 'PENDING' ? (s.tp1_hit ? 'Open, TP1 reached (stop at entry)' : 'Open')
    : s.status === 'HELD' ? 'Held back for news, never tracked'
    : `${s.status}${s.result_r != null ? ` (${s.result_r > 0 ? '+' : ''}${s.result_r}R)` : ''}${s.exit_price != null ? ` at ${s.exit_price}` : ''}${s.closed_at ? ', ' + fmtTime(s.closed_at) : ''}${s.result_detail ? ' · ' + s.result_detail : ''}`;
  return `<tr class="detail-row"><td></td><td colspan="10"><div class="detail-grid">
    <div><h4>Why</h4>${s.why ? esc(s.why) + (s.why_source && s.why_source !== 'rules' ? ` <span class="text-3">(AI note via ${esc(s.why_source)})</span>` : '') : '<span class="text-3">No explanation (signal is older than the feature)</span>'}
      ${s.why_caution && s.why_caution !== s.news_note ? `<div class="text-yellow" style="margin-top:.25rem">${esc(s.why_caution)}</div>` : ''}</div>
    <div><h4>Insight verdict (advisory)</h4>${s.verdict ? verdictBadge(s) + li(s.verdict_factors || []) : '<span class="text-3">None</span>'}</div>
    <div><h4>ML score (advisory)</h4>${s.ml_p != null ? mlBadge(s) + `<div class="text-3">Estimated win chance; typical signal ${Math.round((s.ml_base || 0) * 100)}%. Unproven, never blocks.</div>` : '<span class="text-3">None</span>'}</div>
    <div><h4>News</h4>${s.news_note ? esc(s.news_note) : '<span class="text-3">–</span>'}</div>
    <div><h4>Plan and result</h4>Entry ${s.entry_price}. ${s.tp1_price != null ? `TP1 ${s.tp1_price}: close half, stop to entry; TP2 ${s.tp_price}: the rest.<br>` : `TP ${s.tp_price}, SL ${s.sl_price}.<br>`}${esc(result)}
      ${tpLadder(s) ? `<div>${esc(tpLadder(s))}</div>` : ''}
      <div class="text-3">${esc(s.strategy_name)} · ${lotText(s)}</div></div>
  </div></td></tr>`;
}

function renderSignals(rows, opts = {}) {
  const stCls = (st) => ({PENDING: 'st-open', WIN: 'st-win', LOSS: 'st-loss', EXPIRED: 'st-exp'})[st] || '';
  $('signals').innerHTML = rows.length ? rows.map(s => `<tr class="sig-row ${stCls(s.status)} ${openRows.has(s.id) ? 'open' : ''}" data-id="${s.id}">
      <td><span class="caret">▶</span></td>
      <td>${fmtTime(s.timestamp)}</td><td class="mono">${esc(s.symbol)} <span class="tf">${esc(tfOf(s))}</span> ${watchBadge(s)}</td><td>${sideBadge(s.side)}</td>
      <td class="num opt">${s.entry_price}</td><td class="num text-red opt">${s.exit_rule ? '<span class="meta" title="No stop in this rule">none</span>' : s.sl_price}</td>
      <td class="num text-green opt">${s.exit_rule ? `<span class="meta" title="${esc(s.exit_rule)}">rule exit</span>` : (s.tp_levels && s.tp_levels.length) ? s.tp_levels.map(t => `${t.name} ${t.price}`).join('<br>') : `${s.tp1_price != null ? `TP1 ${s.tp1_price}<br>TP2 ` : ''}${s.tp_price}`}</td>
      <td class="opt">${esc(setupName(s.strategy_name))}</td><td class="opt">${verdictBadge(s)}</td>
      <td>${statusBadge(s)}${s.status === 'PENDING' ? `<span class="row-r" data-sym="${esc(s.symbol)}" data-side="${esc(s.side)}" data-entry="${s.entry_price}" data-sl="${s.sl_price}" title="Running result at the live MT5 price"></span>` : ''}</td>
    </tr>${openRows.has(s.id) ? detailRow(s) : ''}`).join('')
    : '<tr><td colspan="10" class="empty">No signals with this status.</td></tr>';
  animateRows(opts.animate);
  renderSigSummary();
}

// All signals: slide rows in on first view / filter change, glow new rows, flash rows whose result changed.
const rowSeen = new Map(); let rowsFirst = true;
function animateRows(stagger) {
  let k = 0;
  document.querySelectorAll('#signals .sig-row').forEach(tr => {
    const id = +tr.dataset.id, st = signalRows.find(x => x.id === id)?.status;
    if (stagger || rowsFirst) { tr.classList.add('row-in'); tr.style.setProperty('--d', Math.min(k++, 20) * 0.025 + 's'); }
    else if (!rowSeen.has(id)) tr.classList.add('row-new');
    else if (rowSeen.get(id) !== st) tr.classList.add('row-flip');
    rowSeen.set(id, st);
  });
  rowsFirst = false;
  paintRowR();
}
function paintRowR() {
  document.querySelectorAll('#signals .row-r').forEach(el => {
    const q = SFLife.quotes[el.dataset.sym]; if (!q) return;
    const buy = el.dataset.side === 'BUY', entry = +el.dataset.entry, sl = +el.dataset.sl, px = buy ? q.bid : q.ask;
    const r = (buy ? px - entry : entry - px) / Math.abs(entry - sl), txt = (r > 0 ? '+' : '') + r.toFixed(2) + 'R';
    if (el.textContent && el.textContent !== txt) SFLife.flash(el, parseFloat(txt) > parseFloat(el.textContent) ? 1 : -1);
    el.textContent = txt; el.className = 'row-r ' + (r > 0 ? 'text-green' : r < 0 ? 'text-red' : '');
  });
}
function renderSigSummary() {
  const cnt = (st) => signalRows.filter(s => s.status === st).length, f = $('statusFilter').value;
  const items = [['', 'All', signalRows.length, ''], ['PENDING', 'Open', cnt('PENDING'), 'c-open'], ['WIN', 'Won', cnt('WIN'), 'c-win'],
                 ['LOSS', 'Lost', cnt('LOSS'), 'c-loss'], ['EXPIRED', 'Expired', cnt('EXPIRED'), 'c-exp']];
  const box = $('sigSummary');
  if (!box.children.length) box.innerHTML = items.map(([v, l, , c]) => `<button type="button" class="sum-chip ${c}" data-f="${v}"><span class="lt"></span>${l} <b>0</b></button>`).join('');
  items.forEach(([v, , n]) => { const ch = box.querySelector(`[data-f="${v}"]`); ch.classList.toggle('active', v === f);
    SFLife.countUp(ch.querySelector('b'), n, {bump: false}); });
}

let signalRows = [];
let activeList = null;   // ACTIVE_STRATEGIES from the engine; null until status loads
// Proven = not flagged watch-only AND the setup is still in ACTIVE_STRATEGIES today.
// Older signals from setups that were since demoted count as watch-only on the Trade page.
const isProven = (s) => !s.watch_only && (!activeList || !activeList.length
  || activeList.includes(s.strategy_name) || activeList.includes(`${s.strategy_name}:${s.symbol}`));
$('signals').addEventListener('click', (e) => {
  const tr = e.target.closest('.sig-row'); if (!tr) return;
  const id = +tr.dataset.id;
  openRows.has(id) ? openRows.delete(id) : openRows.add(id);
  renderSignals(filtered());
});
const filtered = () => { const f = $('statusFilter').value; return f ? signalRows.filter(s => s.status === f) : signalRows; };
$('statusFilter').onchange = () => renderSignals(filtered(), {animate: true});
$('sigSummary').addEventListener('click', (e) => { const c = e.target.closest('.sum-chip'); if (!c) return;
  $('statusFilter').value = c.dataset.f; renderSignals(filtered(), {animate: true}); });

async function loadSignals() {
  try {
    signalRows = (await api('/api/signals')).sort((a, b) => toDate(b.timestamp) - toDate(a.timestamp));
    renderTradeNow(signalRows);
    renderSignals(filtered());
  } catch (e) { toast('Could not load signals: ' + e.message, 'error'); }
}

async function closeSignal(id) {
  try { await api(`/api/signals/${id}/close`, {method:'POST'}); toast('Signal marked closed', 'success'); loadSignals(); }
  catch (e) { toast(e.message, 'error'); }
}

// ------------------------------------------------------------------ status loop
const setLive = (c) => { $('liveBadge').className = 'badge badge-' + c; $('liveDot').className = 'status-dot status-dot-' + c; };
async function loadStatus() {
  try {
    const s = await api('/api/engine/status');
    const prevActive = JSON.stringify(activeList);
    activeList = s.active_strategies || [];
    if (prevActive !== JSON.stringify(activeList)) renderTradeNow(signalRows);
    $('disclaimer').textContent = s.disclaimer;
    const td = s.usage.twelvedata || Object.values(s.usage)[0] || {};
    if (td.calls_today !== undefined) SFLife.countUp($('statCalls'), td.calls_today, {after: td.per_day_limit ? `<span class="text-3" style="font-size:1rem"> / ${td.per_day_limit}</span>` : '', bump: false});
    else $('statCalls').textContent = '–';
    $('callsSub').textContent = td.per_day_limit ? 'of the daily limit' : 'no daily limit';
    $('statNext').textContent = fmtClock(s.next_scan_at);
    SFLife.setNextScan(s.last_scan_at, s.next_scan_at);
    SFLife.initClocks((s.intervals || []).map(i => TF[i] || i));
    if (window.__lastScan && s.last_scan_at && s.last_scan_at !== window.__lastScan) SFLife.sweep('once');
    window.__lastScan = s.last_scan_at;
    $('tgState').innerHTML = s.telegram ? 'Telegram: <span class="text-green">on</span>' : 'Telegram: <span class="text-3">off (see SIGNALS.md)</span>';
        const prevTracked = window.__tracked || '';
    const nowTracked = JSON.stringify(s.last_tracked || []);
    if (prevTracked && nowTracked !== prevTracked) (s.last_tracked || []).forEach(t => { celebrate(t); toast(`${t.result}: ${t.side} ${t.symbol} ${t.timeframe} (${t.r > 0 ? '+' : ''}${t.r}R)`, t.result === 'WIN' ? 'success' : t.result === 'LOSS' ? 'error' : 'warning'); });
    window.__tracked = nowTracked;
    $('engineMeta').textContent = s.configured
      ? `${s.symbols.join(', ')} · ${s.intervals.map(i => TF[i] || i).join(' + ')} · SL ${s.sl_atr_mult}×ATR · RR 1:${s.risk_reward}${s.htf_filter ? ' · ' + (TF[s.htf_filter] || s.htf_filter) + ' trend filter' : ''}`
      : 'No price source. Set DATA_PROVIDER=mt5 in .env (with MetaTrader 5 open) and restart.';
    setLive(s.configured ? 'green' : 'yellow');
    $('liveText').textContent = s.configured ? (s.last_scan_at ? 'Scanned ' + fmtClock(s.last_scan_at) : 'First scan running') : 'No price source';
    renderNews(s.news); lastStatus = s; renderHealth(s); renderEngine(s);
    if (s.last_results.length || !s.configured) renderMarket(s.last_results);
  } catch (e) {
    $('engineMeta').textContent = 'SignalForge is not answering. Start it with start_signalforge.bat.';
    setLive('red'); $('liveText').textContent = 'Offline';
  }
}

// ------------------------------------------------------------------ status page: engine and health
let prevHealth = {}, lastStatus = null;
const kv = (rows) => rows.map(([k, v]) => `<span>${esc(k)}</span><span>${v}</span>`).join('');
function renderEngine(s) {
  const p = (s.usage || {})[s.primary_provider] || {}, tfs = (s.intervals || []).map(i => TF[i] || i).join(', ');
  $('engineKv').innerHTML = kv([
    ['Last scan', s.last_scan_at ? fmtTime(s.last_scan_at) : 'not yet'], ['Next scan', s.next_scan_at ? fmtTime(s.next_scan_at) : '–'],
    ['Prices from', esc(s.primary_provider || 'not set up')], ['Price reads today', `${p.calls_today ?? 0}${p.per_day_limit ? ' of ' + p.per_day_limit : ', no limit'}`],
    ['Live symbols', esc((s.symbols || []).join(', '))], ['Timeframes', esc(tfs)],
    ['Stop and target', `${s.sl_atr_mult} × ATR, 1:${s.risk_reward}`], ['Trend filter', s.htf_filter ? esc(TF[s.htf_filter] || s.htf_filter) : 'off']]);
  $('footStatus').innerHTML = [[s.configured, 'Prices'], [s.auto_scan, 'Scanner'], [s.telegram, 'Telegram']]
    .map(([ok, name]) => `<li><span class="status-dot status-dot-${ok ? 'green' : 'yellow'}"></span>${name} ${ok ? 'on' : 'off'}</li>`).join('');
}
function renderHealth(s) {
  const usage = s.usage || {}, p = usage[s.primary_provider] || {};
  const n = s.news || {}, l = s.llm || {}, ml = s.ml || {}, pos = s.positioning || {}, perr = pos.errors || {};
  const stale = s.next_scan_at && Date.now() - toDate(s.next_scan_at) > 10 * 60e3;
  const cards = [
    ['Prices', !s.configured || p.error ? 'bad' : 'ok', s.primary_provider || 'none',
      p.error || `${s.primary_provider === 'mt5' ? 'MetaTrader 5 terminal' : s.primary_provider}${s.fallback_provider ? ', falls back to ' + s.fallback_provider : ''}. ${p.calls_today ?? 0} reads today.`],
    ['Scanner', !s.auto_scan ? 'warn' : stale ? 'bad' : 'ok', s.auto_scan ? (stale ? 'late' : 'running') : 'manual',
      s.auto_scan ? `Checks after every candle close. Last ${s.last_scan_at ? fmtClock(s.last_scan_at) : '–'}, next ${s.next_scan_at ? fmtClock(s.next_scan_at) : '–'}.` : 'AUTO_SCAN is off: use Scan now.'],
    ['Live quotes', SFLife.source === 'mt5' && Object.keys(SFLife.quotes).length ? 'ok' : 'warn', SFLife.source === 'mt5' ? 'mt5' : 'none',
      SFLife.source === 'mt5' ? 'Bid/ask from your MT5 terminal every 4 seconds (read-only).' : 'Needs DATA_PROVIDER=mt5 with MetaTrader 5 open.'],
    ['News guard', n.mode === 'off' ? '' : n.usable ? 'ok' : 'bad', n.mode === 'off' ? 'off' : n.usable ? n.mode : 'down',
      n.mode === 'off' ? 'NEWS_GUARD=off' : n.usable ? `ForexFactory calendar, updated ${n.fetched_at ? fmtTime(n.fetched_at) : '–'}.` : (n.error || 'Calendar unavailable: check ForexFactory yourself.')],
    ['Telegram', s.telegram ? 'ok' : '', s.telegram ? 'on' : 'off', s.telegram ? 'Alerts go to your chat. Use "Send test alert" below.' : 'Not set up (see SIGNALS.md).'],
    ['AI notes', !l.enabled ? '' : l.last_error || l.cooling_down ? 'warn' : 'ok', l.enabled ? l.provider : 'off',
      !l.enabled ? (l.problem || 'Rule-based text only.') : l.last_error ? 'Using rule-based text: ' + l.last_error : `${l.calls_today} of ${l.max_calls_per_day} free calls today. Explains only.`],
    ['ML score', !ml.enabled ? '' : ml.problem || !ml.loaded ? 'bad' : 'warn', !ml.enabled ? 'off' : ml.problem || !ml.loaded ? 'error' : 'advisory',
      !ml.enabled ? 'ML_SCORE=false' : ml.problem ? ml.problem : `Loaded (test AUC ${ml.test_auc ?? '–'}). ${ml.passed_backtest ? 'Passed' : 'Did not pass'} its backtest, so it never blocks.`],
    ['COT positioning', perr.cot ? 'bad' : pos.cot_updated ? 'ok' : '', perr.cot ? 'down' : pos.cot_updated ? 'on' : 'waiting',
      perr.cot || (pos.cot_updated ? 'CFTC weekly data, fetched ' + fmtTime(pos.cot_updated) : 'Fetched with the first new signal.')],
    ['Retail sentiment', !pos.sentiment_configured ? '' : perr.sentiment ? 'bad' : 'ok', !pos.sentiment_configured ? 'off' : perr.sentiment ? 'error' : 'on',
      !pos.sentiment_configured ? 'Optional free Myfxbook login in .env.' : perr.sentiment || 'Myfxbook community outlook.'],
  ];
  $('healthGrid').innerHTML = cards.map(([name, cls, state, sub]) => {
    const changed = prevHealth[name] && prevHealth[name] !== cls ? 'changed' : '';
    prevHealth[name] = cls;
    return `<div class="hcard ${cls} ${changed}" title="${esc(sub)}"><span class="light"></span>
      <div><div class="h-name">${esc(name)}<span class="h-state">${esc(state)}</span></div><div class="h-sub">${esc(sub)}</div></div></div>`;
  }).join('');
}

// Test buttons: busy spinner, then a green tick or a red shake.
async function feedback(btn, label, fn) {
  btn.classList.remove('is-ok', 'is-bad'); btn.classList.add('is-busy');
  btn.innerHTML = '<span class="animate-spin" style="display:inline-block">⟳</span> ' + label;
  let ok = false;
  try { ok = await fn(); } catch (e) { toast(e.message, 'error'); }
  btn.classList.remove('is-busy'); btn.classList.add(ok ? 'is-ok' : 'is-bad');
  btn.textContent = ok ? '✓ ' + btn.dataset.label : '✕ ' + btn.dataset.label;
  setTimeout(() => { btn.classList.remove('is-ok', 'is-bad'); btn.textContent = btn.dataset.label; }, 2500);
}

// Win / loss moment: burst on the Live results tile.
function celebrate(t) {
  if (t.result !== 'WIN' && t.result !== 'LOSS') return;
  const win = t.result === 'WIN';
  SFLife.tile($('statResults'), win ? 'win' : 'loss'); SFLife.burst($('statResults'), win);
}

// ------------------------------------------------------------------ results tabs
document.querySelectorAll('.tab').forEach(t => t.onclick = () => {
  document.querySelectorAll('.tab').forEach(x => x.classList.toggle('active', x === t));
  document.querySelectorAll('.tabpane').forEach(p => p.classList.toggle('active', p.id === t.dataset.tab));
});

async function loadStats() {
  try {
    const st = await api('/api/signals/stats');
    const all = st.summary.find(g => g.strategy === 'ALL');
    if (all) SFLife.countUp($('statResults'), all.net_r, {decimals: 1, sign: true, colour: true, unit: 'R',
      after: `<span class="text-3" style="font-size:1rem"> · ${all.wins}W ${all.losses}L</span>`});
    else $('statResults').innerHTML = '<span class="text-3" style="font-size:1rem">none closed yet</span>';
    if (st.summary.length) {
      const label = (g) => g.strategy === 'ALL' ? 'All live signals' : g.strategy === 'UNPROVEN' ? 'All watch-only (unproven)' : g.strategy.replace(' (unproven)', '');
      const table = (groups) => `<div class="table-wrap"><table class="table"><thead><tr><th>Setup</th><th class="num">Closed</th><th class="num opt">Wins</th><th class="num opt">Losses</th><th class="num opt">Expired</th><th class="num">Win rate</th><th class="num">Net</th></tr></thead><tbody>
        ${groups.map(g => `<tr class="${g.strategy === 'ALL' || g.strategy === 'UNPROVEN' ? 'row-strong' : ''}"><td>${esc(label(g))}</td>
          <td class="num">${g.signals}</td><td class="num text-green opt">${g.wins}</td><td class="num text-red opt">${g.losses}</td><td class="num opt">${g.expired}</td>
          <td class="num">${g.win_rate == null ? '–' : g.win_rate + '%' + `<span class="wbar" title="Win rate"><span data-w="${g.win_rate}"></span></span>`}</td><td class="num">${signed(g.net_r)}</td></tr>`).join('')}</tbody></table></div>`;
      const watch = st.summary.filter(g => g.strategy.endsWith('(unproven)')), main = st.summary.filter(g => !watch.includes(g));
      const open = $('watchStats') && $('watchStats').open;       // keep it open when the page refreshes itself
      $('liveStats').innerHTML = table(main)
        + (watch.length ? `<details class="sub" id="watchStats" ${open ? 'open' : ''}><summary>Each watch-only setup <span class="text-3">(${watch.length})</span></summary>${table(watch)}</details>` : '')
        + `<p class="foot-note">${st.open} still open. Results use the same candles as the signals (mid prices), so your broker's fills and spread will differ a little. Held and retired signals are not counted. A few weeks of results is still a small sample.</p>`;
    }
  } catch (e) { /* stats are optional */ }
  try {
    const vs = await api('/api/signals/verdict-stats');
    if (vs.groups.length) $('verdictStats').innerHTML = `<div class="table-wrap content-fade-in"><table class="table"><thead><tr><th>Insight verdict</th><th class="num">Closed</th><th class="num">Wins</th><th class="num">Losses</th><th class="num">Win rate</th><th class="num">Avg</th><th class="num">Net</th></tr></thead><tbody>
      ${vs.groups.map(g => `<tr><td>${esc(g.verdict)}</td><td class="num">${g.signals}</td><td class="num text-green">${g.wins}</td><td class="num text-red">${g.losses}</td>
        <td class="num">${g.win_rate == null ? '–' : g.win_rate + '%' + `<span class="wbar" title="Win rate"><span data-w="${g.win_rate}"></span></span>`}</td><td class="num">${signed(g.avg_r)}</td><td class="num">${signed(g.net_r)}</td></tr>`).join('')}
      </tbody></table></div><p class="foot-note">${esc(vs.note)}</p>`;
  } catch (e) { /* optional */ }
  try {
    const ms = await api('/api/signals/ml-stats');
    if (ms.groups.length) $('mlStats').innerHTML = `<div class="table-wrap content-fade-in"><table class="table"><thead><tr><th>ML score</th><th class="num">Closed</th><th class="num">Wins</th><th class="num">Losses</th><th class="num">Predicted win rate</th><th class="num">Actual win rate</th><th class="num">Avg</th><th class="num">Net</th></tr></thead><tbody>
      ${ms.groups.map(g => `<tr class="${g.band === 'ALL' ? 'row-strong' : ''}"><td>${g.band === 'ALL' ? 'All scored signals' : '' + esc(g.band)}</td><td class="num">${g.signals}</td><td class="num text-green">${g.wins}</td><td class="num text-red">${g.losses}</td>
        <td class="num">${g.predicted_win_rate}%</td><td class="num">${g.win_rate == null ? '–' : g.win_rate + '%' + `<span class="wbar" title="Win rate"><span data-w="${g.win_rate}"></span></span>`}</td><td class="num">${signed(g.avg_r)}</td><td class="num">${signed(g.net_r)}</td></tr>`).join('')}
      </tbody></table></div><p class="foot-note">${esc(ms.note)}</p>`;
  } catch (e) { /* optional */ }
}

$('aiBtn').dataset.label = 'Test AI note'; $('tgBtn').dataset.label = 'Send test alert';
$('aiBtn').onclick = () => feedback($('aiBtn'), 'Asking AI…', async () => {
  const r = await api('/api/explain/test', {method:'POST'});
  if (r.ok) toast(`AI notes work (${r.source}, ${r.model}): ${r.why}`, 'success');
  else toast('AI notes not working: ' + (r.problem || 'unknown'), 'error');
  loadStatus(); return !!r.ok;
});
$('tgBtn').onclick = () => feedback($('tgBtn'), 'Sending…', async () => {
  await api('/api/telegram/test', {method:'POST'}); toast('Test message sent to Telegram', 'success'); return true;
});

$('scanBtn').onclick = async () => {
  const btn = $('scanBtn'), html = btn.innerHTML;
  btn.disabled = true; btn.innerHTML = '<span class="animate-spin" style="display:inline-block">⟳</span> Scanning…'; SFLife.sweep('run');
  try {
    const r = await api('/api/scan', {method:'POST'});
    renderMarket(r.results); await loadSignals(); await loadStatus(); await loadStats();
    const fresh = r.results.filter(x => x.new || (x.smc && x.smc.new)).length;
    const errs = r.results.filter(x => x.status === 'error').length;
    toast(fresh ? `${fresh} new signal${fresh > 1 ? 's' : ''}` : 'Scan done, no new signals', fresh ? 'success' : 'info');
    if (errs) toast(`${errs} symbol/timeframe scan${errs > 1 ? 's' : ''} failed: see the Market section`, 'warning');
  }
  catch (e) { toast(e.message, 'error'); }
  finally { btn.disabled = false; btn.innerHTML = html; SFLife.sweep(null); }
};

function renderBackfill(b) {
  const sum = b.summary.map(g => `<tr class="${['ALL','ACTIVE'].includes(g.strategy) ? 'row-strong' : ''}">
      <td>${esc(g.strategy === 'ALL' ? 'All setups' : g.strategy === 'ACTIVE' ? 'Live setups only' : g.strategy)}${g.active ? '' : '<span class="off">(off)</span>'}</td>
      <td class="num">${g.signals}</td><td class="num text-green">${g.wins}</td><td class="num text-red">${g.losses}</td><td class="num">${g.open}</td>
      <td class="num">${g.win_rate == null ? '–' : g.win_rate + '%' + `<span class="wbar" title="Win rate"><span data-w="${g.win_rate}"></span></span>`}</td><td class="num">${signed(g.net_r)}</td></tr>`).join('');
  const rows = b.signals.map(s => `<tr>
      <td>${fmtTime(s.time)}</td><td class="mono">${esc(s.symbol)}</td><td>${esc(s.timeframe)}</td><td>${sideBadge(s.side)}</td>
      <td>${esc(s.setup)}${s.active ? '' : '<span class="off">(off)</span>'}</td>
      <td class="num">${s.entry}</td><td class="num">${s.sl}</td><td class="num">${s.tp1 != null ? `TP1 ${s.tp1}<br>TP2 ` : ''}${s.tp}</td>
      <td>${resultBadge(s.result)}</td><td>${s.closed_time ? fmtTime(s.closed_time) : '–'}</td></tr>`).join('');
  const errs = b.errors.map(e => `<div class="err">${esc(e.symbol)} ${esc(e.interval)}: ${esc(e.error)}</div>`).join('');
  $('backfill').innerHTML = `<div class="content-fade-in">
    <div class="tile hist">${esc(b.note)}</div>${errs}
    <div class="table-wrap"><table class="table"><thead><tr><th>Setup</th><th class="num">Signals</th><th class="num">Wins (TP)</th><th class="num">Losses (SL)</th><th class="num">Still open</th><th class="num">Win rate</th><th class="num">Net</th></tr></thead>
      <tbody>${sum || '<tr><td colspan="7" class="empty">No signals in this period.</td></tr>'}</tbody></table></div>
    <p class="foot-note">Net is in R: a win = +2R (TP is twice the SL distance), a loss = −1R. Breakeven win rate is about 34% before spread. Setups marked (off) don't create live signals. M15 history only reaches back about 3 weeks.</p>
    <div class="table-wrap" style="margin-top:1rem"><table class="table"><thead><tr><th>Time</th><th>Symbol</th><th>TF</th><th>Side</th><th>Setup</th><th class="num">Entry</th><th class="num">SL</th><th class="num">TP</th><th>Result</th><th>Closed</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="10" class="empty">No signals in this period.</td></tr>'}</tbody></table></div></div>`;
}

$('bfBtn').onclick = async () => {
  const btn = $('bfBtn');
  btn.disabled = true; btn.textContent = 'Loading…';
  $('backfill').innerHTML = '<div class="skeleton" style="height:180px"></div>';
  try { renderBackfill(await api('/api/backfill?days=' + $('bfDays').value)); }
  catch (e) { $('backfill').innerHTML = `<div class="err">${esc(e.message)}</div>`; toast(e.message, 'error'); }
  finally { btn.disabled = false; btn.textContent = 'Show past signals'; }
};

$('tradeNow').innerHTML = '<div class="tcard"><div class="skeleton" style="height:140px"></div></div>';
$('watchBox').open = localStorage.getItem('sf_watch_open') === '1';
$('watchBox').addEventListener('toggle', () => localStorage.setItem('sf_watch_open', $('watchBox').open ? '1' : '0'));
$('mktFilter').addEventListener('input', () => { if (lastResults) renderMarket(lastResults); });

// ------------------------------------------------------------------ prop-firm challenge mode (display only)
let ch = null;
const money = (v, c) => (v < 0 ? '−' : '') + (c === 'USD' || !c ? '$' : c + ' ') + Math.abs(v).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
function challengeLine(s) {
  if (!ch || !ch.enabled) return '';
  const l = (ch.lots || {})[s.id];
  if (!l) return '';
  if (l.lot == null) return `<div class="ch-line">Challenge lot: <span class="text-3">can't work it out (${esc(l.why || 'no MT5 data')})</span></div>`;
  const room = Math.min(ch.today.room, ch.total.room);
  const cls = ch.status === 'FAILED' || l.risk_money > room || l.over_max_risk ? 'bad' : ch.status === 'PASSED' || l.over_risk || l.risk_money > room * 0.5 ? 'warn' : '';
  const warn = ch.status === 'FAILED' ? ' · challenge failed by your log'
    : ch.status === 'PASSED' ? ' · target reached, no need to risk it'
    : l.risk_money > room ? ` · could break ${room === ch.today.room ? "today's " + ch.daily_loss_percent + '%' : 'the ' + ch.max_loss_percent + '% max'} limit (room ${money(room)})`
    : l.over_max_risk ? ` · even ${l.lot} lot risks ${l.risk_pct}%, over the firm's ${ch.max_risk_percent}% max per trade: skip this one`
    : l.over_risk ? ` · even the minimum lot risks ${l.risk_pct}%, more than your ${ch.risk_percent}%` : '';
  return `<div class="ch-line ${cls}">Challenge: <b>lot ${l.lot}</b> · risks ${money(l.risk_money)}${l.margin != null ? ` · margin ${money(l.margin)} at 1:${ch.leverage}` : ''}${warn}</div>`;
}
function renderChallenge() {
  document.querySelectorAll('.nav-challenge').forEach(a => { a.hidden = !ch || !ch.enabled; });
  if (!ch || !ch.enabled) { $('chStrip').hidden = true; return; }
  const C = ch.currency, pct = (v) => (v * 100).toFixed(0) + '%';
  // strip on Trade now
  const strip = $('chStrip'); strip.hidden = false;
  strip.className = 'ch-strip ' + (ch.status === 'FAILED' || !ch.can_trade ? 'bad' : ch.status === 'PASSED' ? 'good' : '');
  strip.innerHTML = `<span class="ch-title">${esc(ch.name)}</span><span>Balance <b>${money(ch.current_balance, C)}</b></span>
    ${ch.has_target ? `<span>Target <b>${pct(ch.progress)}</b> (${money(ch.to_target, C)} to go)</span>` : `<span>Profit <b>${money(ch.profit, C)}</b>${ch.payout_estimate != null ? ` · payout ≈ <b>${money(ch.payout_estimate, C)}</b>` : ''}</span>`}
    <span>Today's room <b>${money(ch.today.room, C)}</b></span>${ch.trailing ? `<span>Floor <b>${money(ch.total.floor, C)}</b></span>` : ''}
    <span><b>${ch.trades_left_today}</b> losing trades left today at ${money(ch.risk_money, C)}</span><span class="text-3">${ch.status === 'ACTIVE' ? '' : ch.status}</span>`;
  // page
  $('chName').textContent = '' + ch.name;
  $('chSub').textContent = `Started ${money(ch.balance, C)} · risk ${ch.risk_percent}% (${money(ch.risk_money, C)}) a trade · 1:${ch.leverage} · ${ch.trades} trade${ch.trades === 1 ? '' : 's'} logged, ${ch.wins} won`;
  const st = $('chStatus'); st.textContent = ch.status; st.className = 'badge ch-status ' + ch.status;
  SFLife.countUp($('chProfit'), ch.profit, {money: (v) => money(v, C), decimals: 2, sign: true, colour: true, bump: false});
  if (ch.has_target) {
    $('chM1Title').textContent = 'Profit target';
    $('chTargetPct').textContent = `${pct(ch.progress)} of ${ch.target_percent}%`;
    $('chGoalSub').textContent = ch.status === 'PASSED' ? 'Target reached stop and check the firm\'s other rules (min. days etc.)' : `${money(ch.to_target, C)} to go to ${money(ch.balance + ch.target_money, C)}`;
  } else {
    const c = ch.consistency;
    $('chM1Title').textContent = c ? `Profit · consistency (${c.limit}%)` : 'Profit';
    $('chTargetPct').textContent = c && c.share != null ? `best day ${pct(c.share)}` : '';
    $('chGoalSub').innerHTML = (ch.payout_estimate != null ? `Payout at ${ch.profit_split}% ≈ <b>${money(ch.payout_estimate, C)}</b>` : '')
      + (c ? (ch.profit <= 0 ? ` · no profit yet` : c.ok ? ` · <span class="text-green">consistent ✓</span> (${c.green_days} green day${c.green_days === 1 ? '' : 's'})`
        : ` · <span class="text-yellow">best day ${money(c.best_day, C)} is over ${c.limit}%: make ${money(c.profit_needed, C)} more on other days</span>`) : '');
  }
  const setBar = (wrapId, barId, used) => { const w = $(wrapId); if (w) { w.classList.toggle('warn', used >= .5 && used < .8); w.classList.toggle('danger', used >= .8); }
    requestAnimationFrame(() => { $(barId).style.width = Math.min(100, used * 100) + '%'; }); };
  // goal bar: target progress, or (no target) how close the best day is to the consistency limit, inverted so full = consistent
  const c1 = ch.consistency, goal = ch.has_target ? ch.progress : c1 && c1.share != null ? Math.min(1, (c1.limit / 100) / c1.share) : 0;
  $('chGoalWrap').title = ch.has_target ? 'Progress to the profit target' : 'Full = your best day is within the consistency limit';
  requestAnimationFrame(() => { $('chGoalBar').style.width = Math.min(100, goal * 100) + '%'; });
  SFLife.countUp($('chDayRoom'), ch.today.room, {money: (v) => money(v, C), decimals: 2, colour: false, unit: '', bump: false});
  $('chDayPct').textContent = `${pct(ch.today.used)} used`;
  const resetIn = (toDate(ch.today.resets_at) - Date.now()) / 1000;
  $('chDaySub').textContent = `Limit ${money(ch.today.limit, C)} (${ch.daily_loss_percent}%) · today ${money(ch.today.pnl, C)} · resets in ${SFLife.fmtLeft(resetIn)}`;
  setBar('chDayBarWrap', 'chDayBar', ch.today.used);
  SFLife.countUp($('chMaxRoom'), ch.total.room, {money: (v) => money(v, C), decimals: 2, colour: false, unit: '', bump: false});
  $('chMaxPct').textContent = `${pct(ch.total.used)} used`;
  $('chMaxTitle').textContent = ch.trailing ? 'Trailing max loss room' : 'Max loss room';
  $('chMaxSub').textContent = ch.trailing
    ? `Floor ${money(ch.total.floor, C)} = highest balance ${money(ch.peak_balance, C)} − ${ch.max_loss_percent}%${ch.trailing_lock ? ` (stops at ${money(ch.balance, C)})` : ''}. It moves up when you make new highs.`
    : `Never below ${money(ch.total.floor, C)} (${ch.max_loss_percent}% of ${money(ch.balance, C)})`;
  setBar('chMaxBarWrap', 'chMaxBar', ch.total.used);
  const room = Math.min(ch.today.room, ch.total.room);
  $('chAlert').innerHTML = ch.status === 'FAILED' ? `<div class="ch-alert bad">${esc(ch.breached)}. Check your firm's dashboard; if it agrees, this attempt is over. Set CHALLENGE_START for the next one.</div>`
    : ch.status === 'PASSED' ? `<div class="ch-alert good">Profit target reached by your log. Don't add risk now; check the firm's dashboard and any minimum trading days.</div>`
    : ch.payout_ready && room >= ch.risk_money ? `<div class="ch-alert good">By your log you could ask for a payout of about ${money(ch.payout_estimate, C)} (${ch.profit_split}% of ${money(ch.profit, C)}). Check the firm's payout rules first.</div>`
    : room < ch.risk_money ? `<div class="ch-alert bad">No room for another ${money(ch.risk_money, C)} loss ${room === ch.today.room ? 'today' : 'at all'}: one more full stop could break the rule. Stop for ${room === ch.today.room ? 'today' : 'now'}.</div>`
    : ch.trades_left_today <= 2 ? `<div class="ch-alert warn">Only ${ch.trades_left_today} more losing trade${ch.trades_left_today === 1 ? '' : 's'} at ${money(ch.risk_money, C)} before today's ${ch.daily_loss_percent}% limit.</div>` : '';
  $('chQuick').innerHTML = [['+2R', 2], ['+1R', 1], ['BE', 0], ['−1R', -1]].map(([l, k]) =>
    `<button class="btn btn-ghost btn-sm" data-v="${(k * ch.risk_money).toFixed(2)}" title="${money(k * ch.risk_money, C)}">${l}</button>`).join('');
  let bal = ch.balance; const asc = [...ch.journal].reverse().map(t => (bal += t.pnl, {...t, after: bal})).reverse();
  $('chJournal').innerHTML = asc.length ? asc.map((t, i) => `<tr class="row-in" style="--d:${Math.min(i, 15) * 0.03}s"><td>${fmtTime(t.closed_at)}</td><td class="mono">${esc(t.symbol || '–')}</td>
    <td class="num mono ${t.pnl > 0 ? 'text-green' : t.pnl < 0 ? 'text-red' : ''}">${money(t.pnl, C)}</td><td class="num mono">${money(t.after, C)}</td>
    <td class="opt text-3">${esc(t.note || '')}</td><td><button class="ch-del" data-id="${t.id}" title="Remove this entry">✕</button></td></tr>`).join('')
    : '<tr><td colspan="6" class="empty">No trades logged yet. After you close a trade on the challenge account, enter its P/L above.</td></tr>';
  $('chRules').innerHTML = `<b>Type</b> ${esc(ch.type)} · ${ch.has_target ? `<b>Target</b> +${ch.target_percent}% = ${money(ch.target_money, C)}` : '<b>Target</b> none'} · <b>Daily loss</b> ${ch.daily_loss_percent}% of ${ch.daily_basis === 'day_start' ? "the day's starting balance" : 'the starting balance'}, day starts ${String(ch.day_reset_utc_hour).padStart(2, '0')}:00 UTC ·
    <b>Max loss</b> ${ch.max_loss_percent}%${ch.trailing ? ` trailing (from your highest balance${ch.trailing_lock ? ', stops at the start' : ''})` : ''}, floor now ${money(ch.total.floor, C)} ·
    <b>Your risk</b> ${ch.risk_percent}% = ${money(ch.risk_money, C)} a trade${ch.max_risk_percent ? ` (firm's max ${ch.max_risk_percent}% = ${money(ch.balance * ch.max_risk_percent / 100, C)})` : ''} ·
    ${ch.consistency_percent ? `<b>Consistency</b> best day ≤ ${ch.consistency_percent}% of total profit · ` : ''}${ch.profit_split ? `<b>Split</b> ${ch.profit_split}% · ` : ''}<b>Leverage</b> 1:${ch.leverage}.<br>
    Balance here = start + the trades you log, so open (floating) losses aren't counted: your firm counts them, so its dashboard is the final word.
    Lot sizes use HFM's contract sizes from your MT5 terminal; check one lot size on the challenge platform once. Change any of this in .env (CHALLENGE_*). Display only: SignalForge never places trades.`;
}
async function loadChallenge() {
  try { ch = await api('/api/challenge'); renderChallenge(); if (signalRows.length) renderTradeNow(signalRows); }
  catch (e) { /* optional */ }
}
$('chQuick').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) { $('chPnl').value = b.dataset.v; $('chPnl').focus(); } });
$('chAdd').onclick = async () => {
  const pnl = parseFloat($('chPnl').value);
  if (isNaN(pnl)) { toast('Enter the P/L in dollars, e.g. -12.50 or 25', 'warning'); return; }
  const btn = $('chAdd');
  try {
    await api('/api/challenge/trades', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({pnl, symbol: $('chSym').value || null, note: $('chNote').value || null})});
    $('chPnl').value = ''; $('chNote').value = '';
    btn.classList.add('is-ok'); setTimeout(() => btn.classList.remove('is-ok'), 1200);
    if (pnl > 0) SFLife.burst($('chProfit'), true); else if (pnl < 0) SFLife.tile($('chDayRoom'), 'loss');
    toast(`Logged ${money(pnl, ch && ch.currency)}`, pnl >= 0 ? 'success' : 'info');
    await loadChallenge();
  } catch (e) { toast(e.message, 'error'); }
};
$('chJournal').addEventListener('click', async (e) => {
  const b = e.target.closest('.ch-del'); if (!b) return;
  if (!b.classList.contains('sure')) { b.classList.add('sure'); b.textContent = 'Remove?'; setTimeout(() => { b.classList.remove('sure'); b.textContent = '✕'; }, 3000); return; }
  try { await api('/api/challenge/trades/' + b.dataset.id, {method: 'DELETE'}); toast('Entry removed', 'info'); await loadChallenge(); }
  catch (err) { toast(err.message, 'error'); }
});

// ------------------------------------------------------------------ pages
const PAGES = ['trade', 'market', 'signals', 'results', 'challenge', 'status'];
function showPage() {
  const name = PAGES.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'trade';
  document.querySelectorAll('.page').forEach(p => p.classList.toggle('on', p.dataset.page === name));
  document.querySelectorAll('.nav-link').forEach(a => a.dataset.page === name ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  $('menu').hidden = true; $('menuBtn').setAttribute('aria-expanded', 'false');
  paintMarketQuotes();
}
window.addEventListener('hashchange', () => { showPage(); window.scrollTo(0, 0); });
$('menuBtn').onclick = () => { const m = $('menu'); m.hidden = !m.hidden; $('menuBtn').setAttribute('aria-expanded', String(!m.hidden)); };

// ------------------------------------------------------------------ background: the slow candles behind every Forge.
// Simulated decoration, so it has no prices.
(() => {
  const el = $('backdrop'), x = el.getContext('2d'), calm = matchMedia('(prefers-reduced-motion: reduce)').matches, STEP = 12;
  let W = 0, H = 0, off = 0, last = 0, lo = 0, hi = 0, on = localStorage.getItem('sf-background') !== 'off';
  const k = [];
  const next = (o) => { const c = o + (Math.random() - .49) * 6; return {o, c, h: Math.max(o, c) + Math.random() * 2.4, l: Math.min(o, c) - Math.random() * 2.4}; };
  const draw = () => {
    while (k.length < W / STEP + 3) k.push(next(k.length ? k[k.length - 1].c : 1000));
    x.clearRect(0, 0, W, H);
    const a = Math.min(...k.map(c => c.l)), b = Math.max(...k.map(c => c.h));
    lo = lo ? lo + (a - lo) * .06 : a; hi = hi ? hi + (b - hi) * .06 : b;
    const y = v => H * (.88 - (v - lo) / (hi - lo || 1) * .74);
    x.globalAlpha = .13;
    k.forEach((c, i) => { const X = i * STEP - off; x.fillStyle = c.c >= c.o ? '#00e676' : '#ff3d57'; x.fillRect(X - .5, y(c.h), 1, y(c.l) - y(c.h)); x.fillRect(X - 3.5, y(Math.max(c.o, c.c)), 7, Math.max(1, Math.abs(y(c.o) - y(c.c)))); });
  };
  const size = () => { const d = Math.min(devicePixelRatio || 1, 2); W = innerWidth; H = innerHeight; el.width = W * d; el.height = H * d; x.setTransform(d, 0, 0, d, 0, 0); draw(); };
  const loop = (t) => {                                 // about 20 pictures a second, which leaves the PC to MT5
    if (!on || calm) return;
    requestAnimationFrame(loop);
    if (t - last < 50) return;
    off += STEP * Math.min(.1, (t - last) / 1000) / 3; last = t;
    if (off >= STEP) { off -= STEP; k.shift(); }
    draw();
  };
  const show = () => { document.body.classList.toggle('still', !on); document.querySelectorAll('.bg-btn').forEach(b => b.setAttribute('aria-pressed', on)); };
  document.querySelectorAll('.bg-btn').forEach(b => b.onclick = () => { on = !on; localStorage.setItem('sf-background', on ? 'on' : 'off'); show(); if (on) requestAnimationFrame(loop); });
  addEventListener('resize', size); show(); size(); requestAnimationFrame(loop);
})();
$('year').textContent = new Date().getFullYear();
showPage();
loadStatus(); loadSignals(); loadStats(); loadChallenge();
SFLife.pollQuotes(quoteSymbols, () => { paintLiveRows(); paintMarketQuotes(); paintRowR(); if (lastStatus) renderHealth(lastStatus); });
setInterval(() => { loadStatus(); loadSignals(); loadStats(); loadChallenge(); }, 60000);
