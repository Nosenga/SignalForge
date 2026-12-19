/* SignalForge "life" layer: counters, countdown rings, candle clocks, flashes, bursts, live quotes.
   Plain JS, no libraries, nothing paid. Respects prefers-reduced-motion. Loaded before the main script. */
(function () {
  const reduced = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const el = (id) => document.getElementById(id);
  const pad = (n) => String(n).padStart(2, '0');
  const fmtLeft = (sec) => {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
    return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
  };

  // ---------------------------------------------------------------- count-up numbers
  const shown = new WeakMap();
  function countUp(node, to, opts = {}) {
    if (!node) return;
    const dec = opts.decimals || 0, sign = !!opts.sign, after = opts.after || '';
    const fmt = (v) => (sign && v > 0 ? '+' : '') + v.toFixed(dec);
    const from = shown.has(node) ? shown.get(node) : (opts.from ?? 0);
    shown.set(node, to);
    const cls = opts.colour ? (to > 0 ? 'text-green' : to < 0 ? 'text-red' : '') : '';
    const paint = (v) => { node.innerHTML = `<span class="${cls}">${fmt(v)}${opts.unit || ''}</span>${after}`; };
    if (reduced() || from === to) { paint(to); return; }
    const t0 = performance.now(), dur = 900;
    const step = (t) => {
      const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      paint(from + (to - from) * e);
      if (k < 1) requestAnimationFrame(step); else paint(to);
    };
    requestAnimationFrame(step);
    const tile = node.closest('.bento');
    if (tile && shown.has(node) && opts.bump !== false) { tile.classList.remove('bump'); void tile.offsetWidth; tile.classList.add('bump'); }
  }

  // ---------------------------------------------------------------- flashes, pops, bursts
  function flash(node, dir) {
    if (!node || !dir) return;
    const c = dir > 0 ? 'flash-up' : 'flash-down';
    node.classList.remove('flash-up', 'flash-down'); void node.offsetWidth; node.classList.add(c);
  }
  function pop(node) { if (!node) return; node.classList.remove('pop'); void node.offsetWidth; node.classList.add('pop'); }
  function tile(node, kind) {
    const t = node && node.closest('.bento'); if (!t) return;
    t.classList.remove('win', 'loss'); void t.offsetWidth; t.classList.add(kind);
  }
  function burst(node, win) {
    if (reduced() || !node) return;
    const r = node.getBoundingClientRect();
    const b = document.createElement('div'); b.className = 'burst';
    b.style.left = (r.left + r.width / 2) + 'px'; b.style.top = (r.top + r.height / 2) + 'px';
    const colours = win ? ['#00e676', '#3b82f6', '#a855f7', '#fbbf24', '#fff'] : ['#ff3d57', '#d12c42'];
    const n = win ? 34 : 12;
    for (let i = 0; i < n; i++) {
      const p = document.createElement('i'), a = Math.random() * Math.PI * 2, d = (win ? 70 : 40) + Math.random() * (win ? 110 : 50);
      p.style.background = colours[i % colours.length];
      p.style.setProperty('--x', Math.cos(a) * d + 'px');
      p.style.setProperty('--y', Math.sin(a) * d + (win ? -30 : 20) + 'px');
      p.style.setProperty('--r', (Math.random() * 720 - 360) + 'deg');
      p.style.setProperty('--dl', (Math.random() * .12) + 's');
      b.appendChild(p);
    }
    document.body.appendChild(b); setTimeout(() => b.remove(), 1700);
  }

  // ---------------------------------------------------------------- scan sweep
  function sweep(mode) {
    const s = el('scanSweep'); if (!s) return;
    s.classList.remove('run', 'once'); void s.offsetWidth;
    if (mode) s.classList.add(mode);
  }

  // ---------------------------------------------------------------- next-scan ring
  let scanFrom = null, scanTo = null;
  function setNextScan(lastIso, nextIso) {
    scanTo = nextIso ? Date.parse(nextIso) : null;
    scanFrom = lastIso ? Date.parse(lastIso) : null;
    if (scanTo && (!scanFrom || scanFrom >= scanTo)) scanFrom = scanTo - 300e3;
  }
  function paintScanRing(now) {
    const fg = el('nextRing'), sub = el('nextIn'); if (!fg) return;
    const C = 2 * Math.PI * 19;
    fg.style.strokeDasharray = C;
    if (!scanTo) { fg.style.strokeDashoffset = C; if (sub) sub.textContent = ''; return; }
    const left = (scanTo - now) / 1000, total = (scanTo - scanFrom) / 1000;
    const k = Math.min(1, Math.max(0, 1 - left / total));
    fg.style.strokeDashoffset = C * (1 - k);
    if (sub) sub.textContent = left > 0 ? 'in ' + fmtLeft(left) : 'scanning…';
  }

  // ---------------------------------------------------------------- candle-close clocks
  // MT5 broker time on HFM = New York time + 7h, so H4 and D1 candles close on the broker's
  // 4-hour grid and at broker midnight (5 pm New York). M5/M15/H1 line up with UTC.
  function nyOffsetMin(d) {
    try {
      const p = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour12: false,
        year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).formatToParts(d);
      const g = (t) => +p.find(x => x.type === t).value;
      const asUtc = Date.UTC(g('year'), g('month') - 1, g('day'), g('hour') % 24, g('minute'));
      return Math.round((asUtc - d.getTime()) / 60000);
    } catch (e) { return -300; }
  }
  const FRAMES = [['M5', 300], ['M15', 900], ['H1', 3600], ['H4', 14400], ['D1', 86400]];
  function secondsToClose(sec, now) {
    if (sec <= 3600) return sec - Math.floor(now / 1000) % sec;
    const shift = (nyOffsetMin(new Date(now)) + 7 * 60) * 60;     // broker = UTC + shift
    const broker = Math.floor(now / 1000) + shift;
    return sec - (broker % sec);
  }
  let clockFrames = null;
  function initClocks(frames) {
    const box = el('clocks'); if (!box) return;
    const want = frames && frames.length ? frames : FRAMES.map(f => f[0]);
    const key = want.join(',');
    if (clockFrames === key) return; clockFrames = key;
    box.innerHTML = '<span class="meta" style="align-self:center">Next candle close:</span>' + FRAMES.filter(f => want.includes(f[0])).map(([n]) =>
      `<span class="clock" data-tf="${n}" title="Time until the current ${n} candle closes (broker time). Signals are checked right after each close.">
        <svg viewBox="0 0 22 22"><circle class="bg" cx="11" cy="11" r="8"/><circle class="fg" cx="11" cy="11" r="8"/></svg>
        <b>${n}</b><span class="t">–</span></span>`).join('');
  }
  const lastLeft = {};
  function weekendLeft(now) {
    // Forex/gold/index candles stop from Friday's broker midnight until Monday 00:00 broker time.
    const shift = (nyOffsetMin(new Date(now)) + 7 * 60) * 60, broker = Math.floor(now / 1000) + shift;
    const day = new Date(broker * 1000).getUTCDay();                 // 6 = Saturday, 0 = Sunday (broker)
    if (day !== 6 && day !== 0) return 0;
    const intoDay = broker % 86400;
    return (day === 6 ? 2 : 1) * 86400 - intoDay;
  }
  function paintClocks(now) {
    const box = el('clocks'), wk = weekendLeft(now);
    if (box) {
      box.classList.toggle('weekend', wk > 0);
      let w = el('clockWeekend');
      if (wk > 0 && !w) { w = document.createElement('span'); w.id = 'clockWeekend'; w.className = 'clock'; box.appendChild(w); }
      if (w) { w.hidden = !wk; if (wk) w.innerHTML = `🌙 <b>Forex, gold &amp; indices closed</b><span class="t">opens in ${Math.floor(wk / 86400) ? Math.floor(wk / 86400) + 'd ' : ''}${Math.floor(wk % 86400 / 3600)}h ${pad(Math.floor(wk % 3600 / 60))}m</span>`; }
    }
    if (wk > 0) return;
    document.querySelectorAll('#clocks .clock[data-tf]').forEach(c => {
      const tf = c.dataset.tf, sec = FRAMES.find(f => f[0] === tf)[1];
      const left = secondsToClose(sec, now), C = 2 * Math.PI * 8;
      const fg = c.querySelector('.fg');
      fg.style.strokeDasharray = C; fg.style.strokeDashoffset = C * (left / sec);
      c.querySelector('.t').textContent = fmtLeft(left);
      c.classList.toggle('soon', left <= Math.min(60, sec / 5));
      if (lastLeft[tf] != null && left > lastLeft[tf] + 1) { c.classList.remove('closing'); void c.offsetWidth; c.classList.add('closing'); }
      lastLeft[tf] = left;
    });
  }

  setInterval(() => { const now = Date.now(); paintScanRing(now); paintClocks(now); }, 1000);

  // ---------------------------------------------------------------- live quotes
  let quotes = {}, prevMid = {}, source = null, qTimer = null;
  async function pollQuotes(symbolsFn, onUpdate) {
    clearTimeout(qTimer);
    try {
      const syms = [...new Set(symbolsFn())].slice(0, 40);
      if (syms.length && document.visibilityState === 'visible') {
        const r = await fetch('/api/quotes?symbols=' + encodeURIComponent(syms.join(','))).then(r => r.json());
        source = r.source;
        const fresh = r.quotes || {};
        Object.entries(fresh).forEach(([k, q]) => { prevMid[k] = quotes[k] ? (quotes[k].bid + quotes[k].ask) / 2 : null; quotes[k] = q; });
        onUpdate(fresh);
      }
    } catch (e) { /* server restarting: try again next tick */ }
    qTimer = setTimeout(() => pollQuotes(symbolsFn, onUpdate), 4000);
  }
  const quoteDir = (sym) => {
    const q = quotes[sym]; if (!q || prevMid[sym] == null) return 0;
    const m = (q.bid + q.ask) / 2; return m > prevMid[sym] ? 1 : m < prevMid[sym] ? -1 : 0;
  };

  window.SFLife = { reduced, countUp, flash, pop, tile, burst, sweep, setNextScan, initClocks, fmtLeft,
                    pollQuotes, quoteDir, get quotes() { return quotes; }, get source() { return source; } };
})();

/* Fill win-rate bars as soon as they appear (animated from 0). */
(function () {
  const seen = new Set();
  const fill = () => document.querySelectorAll('.wbar > span[data-w]:not([data-done])').forEach(b => {
    b.dataset.done = '1';
    const row = b.closest('tr'), key = (row && row.cells[0] ? row.cells[0].textContent : '') + '|' + b.dataset.w;
    if (seen.has(key)) { b.style.transition = 'none'; b.style.width = Math.min(100, +b.dataset.w) + '%'; return; }   // no replay every minute
    seen.add(key);
    requestAnimationFrame(() => requestAnimationFrame(() => { b.style.width = Math.min(100, +b.dataset.w) + '%'; }));
  });
  new MutationObserver(fill).observe(document.documentElement, { childList: true, subtree: true });
})();

/* Drop one-shot entrance classes once they finish, so hover lift and tilt can take over the transform. */
document.addEventListener('animationend', (e) => {
  const t = e.target;
  if (t.classList && t.classList.contains('tcard') && (e.animationName === 'sfFadeUp' || e.animationName === 'sfNewCard')) t.classList.remove('enter', 'is-new');
  if (t.classList && t.classList.contains('mcard') && e.animationName === 'sfFlipIn') t.style.animation = 'none';
});
