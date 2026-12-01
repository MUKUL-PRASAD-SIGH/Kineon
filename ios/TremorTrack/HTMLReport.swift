// The interactive doctor report: one self-contained HTML file the doctor opens in any browser.
// Charts use uPlot (loaded from a CDN, so they need a connection when opened); every table works offline.
// Drag on a chart to zoom, double-click to reset, hover for values. Times are shown in the patient's time zone.
// Like the PDF it is exported from the phone and not signed; the signed report comes from the clinic dashboard.
import Foundation
import TremorKit

enum HTMLReport {
    static func make(_ a: ReportAnalysis) -> String {
        let i = a.input
        func t(_ d: Date) -> Double { (d.timeIntervalSince1970 * 1000).rounded() / 1000 }
        func r1(_ v: Double?) -> Any { v.map { ($0 * 10).rounded() / 10 } ?? NSNull() }

        // Every reading the phone holds (not only the PDF period), so the doctor can change the range.
        let all = i.points.sorted { $0.at < $1.at }
        let readings: [[Any]] = all.compactMap { p in
            guard p.result.status == .ok, let s = p.result.tremorScore else { return nil }
            return [t(p.at), r1(s), r1(p.result.bandLow), r1(p.result.bandHigh), r1(p.result.dominantHz),
                    p.result.activity?.rawValue ?? ""]
        }
        let refused: [[Any]] = all.filter { $0.result.status != .ok }
            .map { [t($0.at), ScoreDisplay.reasonText($0.result.reason)] }
        let doses: [[Any]] = i.doses.sorted { $0.takenAt < $1.takenAt }
            .map { [t($0.takenAt), $0.label, $0.tags.map(\.title).joined(separator: ", ")] }

        var live: Any = NSNull()
        if let s = i.session, s.signal.count >= Int(5 * LiveTremor.rate) {
            live = [
                "start": t(s.start), "duration": s.duration,
                "signal": s.signal.map { ($0 * 10).rounded() / 10 },
                "rate": LiveTremor.rate,
                "medianHz": r1(s.medianFrequency), "medianMg": r1(s.medianIntensity),
                "scores": s.scores.map { [t($0.at), ReportText.scoreText($0)] },
                "spectrum": a.spectrum.map { [$0.hz, ($0.power * 1000).rounded() / 1000] },
            ] as [String: Any]
        }

        let meds = i.medical.medications.map {
            ["name": [$0.name, $0.strength].filter { !$0.isEmpty }.joined(separator: " "), "schedule": $0.schedule]
        }

        let payload: [String: Any] = [
            "patient": ["name": i.patientName ?? "", "id": i.patientId],
            "tz": TimeZone.current.identifier,
            "created": t(i.created),
            "period": ["start": t(i.periodStart), "end": t(i.periodEnd), "label": i.periodLabel],
            "usual": r1(i.usual), "typicalHz": r1(i.typicalHz),
            "illustrative": i.illustrative, "simulated": i.simulated,
            "medical": a.medicalLines.map { [$0.0, $0.1] },
            "meds": meds,
            "readings": readings, "refused": refused, "doses": doses,
            "summary": [
                "count": a.readings.count, "refused": a.refusedCount,
                "mean": r1(a.mean), "median": r1(a.median), "p10": r1(a.p10), "p90": r1(a.p90),
                "min": r1(a.minScore), "max": r1(a.maxScore), "aboveUsual": r1(a.aboveUsualPct),
                "medianHz": r1(a.medianHz), "doses": a.doses.count,
                "refusals": a.refusals.map { [$0.reason, $0.count] },
            ] as [String: Any],
            "days": a.days.map { [t($0.date), $0.readings, $0.refused, r1($0.mean), r1($0.max), r1($0.aboveUsualPct), $0.doses] },
            "heat": a.heat.map { [t($0.day), $0.hour, r1($0.mean), $0.count] },
            "afterDose": a.afterDose.map { [$0.startMin, r1($0.mean), $0.count] },
            "live": live,
        ]
        let json = (try? JSONSerialization.data(withJSONObject: payload)).flatMap { String(data: $0, encoding: .utf8) } ?? "{}"
        let safeJSON = json.replacingOccurrences(of: "</", with: "<\\/")
        let title = "Kineon tremor report · \(i.patientName ?? i.patientId)"
        return template
            .replacingOccurrences(of: "__TITLE__", with: escape(title))
            .replacingOccurrences(of: "__DATA__", with: safeJSON)
    }

    private static func escape(_ s: String) -> String {
        s.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: ">", with: "&gt;")
    }

    // swiftlint:disable line_length
    private static let template = #"""
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/uplot@1.6.30/dist/uPlot.min.css">
<script src="https://cdn.jsdelivr.net/npm/uplot@1.6.30/dist/uPlot.iife.min.js"></script>
<style>
:root{--ink:#16202a;--muted:#5b6672;--line:#e3e7ec;--bg:#f5f7f9;--card:#fff;--teal:#0e9aa7;--indigo:#5856d6;--orange:#e8890c;--red:#d93a3a;--green:#2e9d5b}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
header{background:var(--card);border-bottom:1px solid var(--line);padding:20px 28px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:0 0 10px}h3{font-size:14px;margin:14px 0 6px;color:var(--muted)}
.sub{color:var(--muted)}main{max-width:1180px;margin:0 auto;padding:20px 16px 48px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:16px}
.flags div{color:var(--orange);font-weight:600;margin-top:6px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}
.stat{border:1px solid var(--line);border-radius:10px;padding:10px 12px}.stat b{display:block;font-size:22px}.stat span{color:var(--muted);font-size:12px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:860px){.grid2{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}th{color:var(--muted);font-weight:600;cursor:pointer}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.toolbar{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;align-items:center}
button{border:1px solid var(--line);background:#fff;border-radius:8px;padding:5px 10px;font:inherit;cursor:pointer}button.on{background:var(--teal);color:#fff;border-color:var(--teal)}
.hint{color:var(--muted);font-size:12px}
.sep{display:inline-block;width:1px;height:22px;background:var(--line);margin:0 6px;vertical-align:middle}
#ranges,#zoomTools{display:inline-flex;gap:6px;flex-wrap:wrap;align-items:center}
.zstatus{font-size:13px;margin:6px 0 4px;color:var(--ink)}
.u-over{touch-action:pan-y}
.heat{overflow-x:auto}.heat td{width:30px;height:24px;text-align:center;font-size:11px;padding:0;border:1px solid #fff}.heat th{font-size:11px;padding:2px 4px;cursor:default}
.bars{display:flex;align-items:flex-end;gap:6px;height:180px;padding-top:18px}.bar{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%}
.bar i{display:block;width:100%;border-radius:6px 6px 0 0;background:var(--indigo)}.bar i.hi{background:var(--orange)}.bar small{color:var(--muted);font-size:11px;margin-top:4px;white-space:nowrap}.bar em{font-style:normal;font-size:11px;font-weight:600}
.kv{display:grid;grid-template-columns:190px 1fr;gap:4px 12px}.kv dt{color:var(--muted)}.kv dd{margin:0}
.legend-dot{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px;vertical-align:middle}
footer{color:var(--muted);font-size:12px;max-width:1180px;margin:0 auto;padding:0 16px 40px}
.nochart{color:var(--muted);font-style:italic}
@media print{body{background:#fff}.toolbar button,.dl{display:none}.card{break-inside:avoid;border-color:#ccc}}
</style></head><body>
<header><h1 id="title"></h1><div class="sub" id="meta"></div><div class="flags" id="flags"></div></header>
<main>
<section class="card"><h2>Summary <span class="sub" id="periodLabel"></span></h2><div class="stats" id="stats"></div><div id="refusals"></div></section>
<section class="card"><h2>Tremor over time</h2>
<div class="toolbar"><span id="ranges"></span><span class="sep"></span><span id="zoomTools"></span></div>
<div class="hint">Zoom: scroll or pinch on the chart, drag across a stretch, or use + and −. Double-click fits the readings. Hover for values. Shaded: likely range · dashed: usual level · purple: doses.</div>
<div class="zstatus" id="zoomStatus"></div>
<div id="timeline"></div><h3>Dominant frequency (Hz)</h3><div id="freq"></div></section>
<div class="grid2">
<section class="card"><h2>Tremor after a dose</h2><div class="hint">Average score in each 30 minutes after the most recent dose. Orange: clearly above the usual level.</div><div class="bars" id="afterDose"></div></section>
<section class="card"><h2>Patient</h2><dl class="kv" id="medical"></dl><h3>Prescribed medicines</h3><div id="meds"></div></section>
</div>
<section class="card"><h2>When tremor is high: day × hour</h2><div class="hint">Average score per hour. Darker is higher; hover a cell for the number of readings.</div><div class="heat" id="heat"></div></section>
<section class="card"><h2>Day by day</h2><table id="daysTable"></table></section>
<section class="card" id="liveCard" hidden><h2>Live recording</h2><div class="sub" id="liveMeta"></div>
<h3>Waveform (milli-g, high-pass filtered)</h3><div class="toolbar" id="waveTools"></div>
<div class="hint">Opens on the first 5 seconds. Zoom in to see individual tremor cycles; zoom out for the whole recording.</div><div class="zstatus" id="waveStatus"></div><div id="wave"></div>
<div class="grid2"><div><h3>Frequency spectrum</h3><div class="toolbar" id="specTools"></div><div id="spectrum"></div></div><div><h3>10-second windows</h3><table id="liveScores"></table></div></div></section>
<section class="card"><h2>Doses logged</h2><table id="dosesTable"></table></section>
<section class="card"><h2>All readings</h2><div class="toolbar"><button class="dl" id="dlCsv">Download CSV</button><span class="hint" id="readCount"></span></div>
<details><summary>Show the readings table</summary><table id="readTable"></table></details></section>
</main>
<footer>Scores are 0–100 tremor intensity from 10-second wrist windows; readings the system could not score are listed as refusals with the reason and are never counted as zero.
Kineon tracks tremor. It doesn't diagnose. This report was exported from the patient's phone and is not signed; for a verified report use the clinic dashboard.</footer>
<script>
const D = __DATA__;
const tz = D.tz;
const fmt = (s, o) => new Intl.DateTimeFormat(undefined, Object.assign({timeZone: tz}, o)).format(new Date(s * 1000));
const dt = s => fmt(s, {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'});
const dDay = s => fmt(s, {weekday:'short', day:'numeric', month:'short'});
const num = v => v == null ? '–' : (Math.round(v * 10) / 10).toString();
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const higher = s => D.usual != null && s > D.usual + 0.25 * D.usual + 5;

$('title').textContent = 'Tremor report · ' + (D.patient.name || D.patient.id);
$('meta').textContent = `Patient ID ${D.patient.id} · created ${dt(D.created)} · times in ${tz}`;
if (D.illustrative) $('flags').innerHTML += '<div>Illustrative data from an invented demo patient.</div>';
if (D.simulated) $('flags').innerHTML += '<div>The live recording uses a SIMULATED signal.</div>';
$('periodLabel').textContent = '· ' + D.period.label;

const S = D.summary;
const stat = (v, l) => `<div class="stat"><b>${v}</b><span>${l}</span></div>`;
$('stats').innerHTML = [
  stat(S.count, 'scored readings'), stat(S.refused, 'not enough data'), stat(num(S.mean), 'average score'),
  stat(num(S.median), 'median'), stat(`${num(S.p10)}–${num(S.p90)}`, 'typical range (10th–90th %)'),
  stat(num(S.max), 'highest'), stat(num(D.usual), 'usual level'),
  stat(S.aboveUsual == null ? '–' : num(S.aboveUsual) + '%', 'of readings above usual'),
  stat(S.medianHz == null ? '–' : num(S.medianHz) + ' Hz', 'typical frequency'), stat(S.doses, 'doses logged')].join('');
if (S.refusals.length) $('refusals').innerHTML = '<h3>Why readings were not scored</h3><table><tr><th>Reason</th><th class="n">Readings</th></tr>' +
  S.refusals.map(r => `<tr><td>${esc(r[0])}</td><td class="n">${r[1]}</td></tr>`).join('') + '</table>';

const charts = typeof uPlot !== 'undefined';
const width = el => Math.max(300, el.clientWidth || 900);
const tzDate = charts ? (ts => uPlot.tzDate(new Date(ts * 1000), tz)) : null;

function dosesAndUsual(u) {
  const ctx = u.ctx; ctx.save();
  const {left, top, width: w, height: h} = u.bbox;
  if (D.usual != null) {
    const y = u.valToPos(D.usual, 'y', true);
    ctx.strokeStyle = '#8a949e'; ctx.setLineDash([5, 5]); ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(left + w, y); ctx.stroke(); ctx.setLineDash([]);
  }
  ctx.strokeStyle = 'rgba(88,86,214,.55)'; ctx.fillStyle = '#5856d6'; ctx.font = `${11 * devicePixelRatio}px sans-serif`;
  for (const d of D.doses) {
    if (d[0] < u.scales.x.min || d[0] > u.scales.x.max) continue;
    const x = u.valToPos(d[0], 'x', true);
    ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, top + h); ctx.stroke();
    if (u.scales.x.max - u.scales.x.min < 3 * 86400) ctx.fillText('💊 ' + d[1], x + 4, top + 14 * devicePixelRatio);
  }
  ctx.restore();
}

// Zoom and pan for charts that share an x axis: buttons, mouse wheel / trackpad pinch at the pointer,
// two-finger pinch and pan on touch screens, drag to zoom to a stretch, double-click to fit the data.
const groups = new Map();
function zoomGroup(name, charts, o) {
  const g = {charts, o, busy: false, autoY: true};
  groups.set(name, g);
  const tb = $(o.toolbar);
  tb.innerHTML = `<button data-z="fit" title="Zoom to where the readings are">Fit to data</button>
    <button data-z="out" title="Zoom out">−</button><button data-z="in" title="Zoom in">+</button>
    <button data-z="left" title="Move earlier">◀</button><button data-z="right" title="Move later">▶</button>
    <button data-z="reset">Reset</button>` + (o.autoY ? ` <label class="hint"><input type="checkbox" data-z="auto" checked> Auto scale</label>` : '');
  const cur = () => { const sc = charts[0].scales.x; return [sc.min, sc.max]; };
  g.set = (min, max) => {
    const [b0, b1] = o.bounds;
    let span = Math.max(o.minSpan, Math.min(max - min, b1 - b0));
    if (min < b0) min = b0; if (min + span > b1) min = b1 - span;
    g.busy = true; for (const u of charts) u.setScale('x', {min, max: min + span}); g.busy = false;
    status();
  };
  g.fit = () => {
    const [a, b] = cur(), xs = o.dataX();
    let inView = xs.filter(x => x >= a && x <= b);
    if (inView.length < 2) inView = xs;
    if (!inView.length) return;
    const lo = inView[0], hi = inView[inView.length - 1], pad = Math.max(o.minSpan / 2, (hi - lo) * 0.04);
    g.set(lo - pad, hi + pad);
  };
  const status = () => { if (o.status) { const [a, b] = cur(); $(o.status).innerHTML = o.status && o.describe(a, b); } };
  g.changed = u => { if (g.busy) return; const sc = u.scales.x; g.busy = true;
    for (const c of charts) if (c !== u) c.setScale('x', {min: sc.min, max: sc.max}); g.busy = false; status(); };
  const zoomAt = (x, f) => { const [a, b] = cur(); g.set(x - (x - a) * f, x + (b - x) * f); };
  tb.onclick = e => {
    const z = e.target.dataset.z; if (!z || z === 'auto') return;
    const [a, b] = cur(), mid = (a + b) / 2, span = b - a;
    if (z === 'in') zoomAt(mid, 0.5); else if (z === 'out') zoomAt(mid, 2);
    else if (z === 'left') g.set(a - span * 0.4, b - span * 0.4); else if (z === 'right') g.set(a + span * 0.4, b + span * 0.4);
    else if (z === 'fit') g.fit(); else if (z === 'reset') o.reset();
  };
  tb.onchange = e => { if (e.target.dataset.z === 'auto') { g.autoY = e.target.checked; const [a, b] = cur(); g.set(a, b); } };
  for (const u of charts) {
    const over = u.over;
    over.addEventListener('wheel', e => {
      e.preventDefault();
      const [a, b] = cur();
      if (Math.abs(e.deltaX) > Math.abs(e.deltaY) || e.shiftKey) {
        const d = (e.shiftKey ? e.deltaY : e.deltaX) / over.clientWidth * (b - a); g.set(a + d, b + d); return;
      }
      zoomAt(u.posToVal(e.offsetX, 'x'), Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.0025)));
    }, {passive: false});
    over.addEventListener('dblclick', () => g.fit());
    let t0 = null;
    const pts = e => [...e.touches].map(t => t.clientX - over.getBoundingClientRect().left);
    over.addEventListener('touchstart', e => { if (e.touches.length === 2) { const p = pts(e); t0 = {p, x: cur()}; } }, {passive: true});
    over.addEventListener('touchmove', e => {
      if (e.touches.length !== 2 || !t0) return;
      e.preventDefault();
      const p = pts(e), [a, b] = t0.x, w = over.clientWidth;
      const d0 = Math.max(10, Math.abs(t0.p[1] - t0.p[0])), d1 = Math.max(10, Math.abs(p[1] - p[0]));
      const m0 = (t0.p[0] + t0.p[1]) / 2, m1 = (p[0] + p[1]) / 2;
      const span = (b - a) * d0 / d1, anchor = a + (b - a) * m0 / w;
      const min = anchor - span * m1 / w; g.set(min, min + span);
    }, {passive: false});
    over.addEventListener('touchend', () => { t0 = null; });
  }
  return g;
}
const onX = name => [(u, key) => { if (key === 'x' && groups.has(name)) groups.get(name).changed(u); }];
const autoRange = (name, lo, hi, minPad) => (u, dmin, dmax) => {
  const g = groups.get(name);
  if (!g || !g.autoY || dmin == null || dmax == null || !isFinite(dmin)) return [lo, hi];
  const pad = Math.max(minPad, (dmax - dmin) * 0.12);
  return [Math.max(lo, Math.floor(dmin - pad)), Math.min(hi, Math.ceil(dmax + pad))];
};

let timeline, freq;
if (!charts) {
  $('timeline').innerHTML = '<p class="nochart">Charts need an internet connection to load. The tables below work offline.</p>';
} else if (D.readings.length) {
  // Break lines across gaps longer than 8 hours instead of drawing a line through missing data.
  const rows = [];
  D.readings.forEach((r, i) => {
    if (i && r[0] - D.readings[i - 1][0] > 8 * 3600) rows.push([r[0] - 1, null, null, null, null, '']);
    rows.push(r);
  });
  const xs = rows.map(r => r[0]);
  const sync = uPlot.sync('kineon');
  const timeOpts = (h, series, extra) => Object.assign({
    width: width($('timeline')), height: h, tzDate,
    cursor: {sync: {key: sync.key}, drag: {x: true, y: false}},
    series, axes: [{}, {size: 46}]}, extra || {});
  timeline = new uPlot(timeOpts(340, [
    {},
    {label: 'Likely low', stroke: 'transparent', points: {show: false}, value: (u, v) => num(v)},
    {label: 'Likely high', stroke: 'transparent', points: {show: false}, value: (u, v) => num(v)},
    {label: 'Score', stroke: '#0e9aa7', width: 2, points: {size: 5, fill: '#0e9aa7'}, value: (u, v) => num(v)},
  ], {bands: [{series: [2, 1], fill: 'rgba(14,154,167,.15)'}],
      scales: {x: {time: true}, y: {range: autoRange('time', 0, 100, 4)}},
      hooks: {draw: [dosesAndUsual], setScale: onX('time')}}),
    [xs, rows.map(r => r[2]), rows.map(r => r[3]), rows.map(r => r[1])], $('timeline'));
  freq = new uPlot(timeOpts(170, [{}, {label: 'Hz', stroke: '#e8890c', width: 0, points: {size: 5, fill: '#e8890c', space: 0}, value: (u, v) => num(v)}],
    {scales: {x: {time: true}, y: {range: autoRange('time', 2, 13, 0.5)}}, hooks: {setScale: onX('time')}}),
    [xs, rows.map(r => r[4])], $('freq'));
  const last = xs[xs.length - 1], first = xs[0];
  const ranges = [['24 h', 86400], ['7 days', 7 * 86400], ['30 days', 30 * 86400], ['All', null]];
  $('ranges').innerHTML = ranges.map((r, i) => `<button data-i="${i}">${r[0]}</button>`).join('');
  const span = (a, b) => { const s = b - a; return s >= 2 * 86400 ? `${(s / 86400).toFixed(1)} days` : s >= 2 * 3600 ? `${(s / 3600).toFixed(1)} hours` : `${Math.round(s / 60)} minutes`; };
  const tg = zoomGroup('time', [timeline, freq], {
    toolbar: 'zoomTools', status: 'zoomStatus', autoY: true, minSpan: 10 * 60,
    bounds: [first - 3600, last + 3600], dataX: () => D.readings.map(r => r[0]),
    reset: () => setRange(3),
    describe: (a, b) => {
      const v = D.readings.filter(r => r[0] >= a && r[0] <= b).map(r => r[1]);
      const d = D.doses.filter(x => x[0] >= a && x[0] <= b).length;
      const avg = v.length ? v.reduce((p, c) => p + c, 0) / v.length : null;
      return `<b>${dt(a)} – ${dt(b)}</b> (${span(a, b)}) · ${v.length} readings` +
        (v.length ? ` · average <b>${num(avg)}</b> · lowest ${num(Math.min(...v))} · highest ${num(Math.max(...v))}` : '') + (d ? ` · ${d} doses` : '');
    },
  });
  const setRange = i => {
    const s = ranges[i][1];
    tg.set(s ? Math.max(first, last - s) : first - 3600, last + 600);
    document.querySelectorAll('#ranges button').forEach((b, j) => b.classList.toggle('on', j === i));
  };
  $('ranges').onclick = e => { if (e.target.dataset.i) setRange(+e.target.dataset.i); };
  const pSpan = D.period.end - D.period.start;
  setRange(pSpan <= 86400 * 1.1 ? 0 : pSpan <= 7.1 * 86400 ? 1 : 2);
  tg.fit();
  addEventListener('resize', () => { for (const u of [timeline, freq]) u.setSize({width: width($('timeline')), height: u.height}); });
} else {
  $('timeline').innerHTML = '<p class="nochart">No scored readings yet.</p>';
}

// After-dose bars.
const ad = D.afterDose;
if (ad.length) {
  const top = Math.max(50, ...ad.map(b => b[1]));
  $('afterDose').innerHTML = ad.map(b => {
    const h = Math.max(2, 100 * b[1] / top);
    const label = b[0] % 60 === 0 ? `${b[0] / 60} h` : `${Math.floor(b[0] / 60)}½ h`;
    return `<div class="bar" title="${b[0]}–${b[0] + 30} min after a dose: average ${num(b[1])} from ${b[2]} readings"><em>${Math.round(b[1])}</em><i class="${higher(b[1]) ? 'hi' : ''}" style="height:${h}%"></i><small>${label}</small></div>`;
  }).join('');
} else $('afterDose').innerHTML = '<p class="nochart">Needs logged doses and readings after them.</p>';

// Patient.
$('medical').innerHTML = D.medical.length ? D.medical.map(m => `<dt>${esc(m[0])}</dt><dd>${esc(m[1])}</dd>`).join('') : '<dd class="nochart">No medical details entered.</dd>';
$('meds').innerHTML = D.meds.length ? '<table>' + D.meds.map(m => `<tr><td><b>${esc(m.name)}</b></td><td>${esc(m.schedule)}</td></tr>`).join('') + '</table>' : '<p class="nochart">None entered.</p>';

// Heatmap.
if (D.heat.length) {
  const days = [...new Set(D.heat.map(h => h[0]))].sort((a, b) => a - b);
  const top = Math.max(50, ...D.heat.map(h => h[2]));
  const cell = new Map(D.heat.map(h => [h[0] + ':' + h[1], h]));
  let html = '<table><tr><th></th>' + [...Array(24).keys()].map(h => `<th>${h}</th>`).join('') + '</tr>';
  for (const d of days) {
    html += `<tr><th>${dDay(d)}</th>`;
    for (let h = 0; h < 24; h++) {
      const c = cell.get(d + ':' + h);
      if (!c) { html += '<td style="background:#f1f3f5"></td>'; continue; }
      const a = Math.min(1, c[2] / top), hi = higher(c[2]);
      const bg = hi ? `rgba(232,137,12,${0.25 + 0.75 * a})` : `rgba(14,154,167,${0.12 + 0.88 * a})`;
      html += `<td style="background:${bg};color:${a > 0.55 ? '#fff' : '#16202a'}" title="${dDay(d)} ${h}:00 — average ${num(c[2])} (${c[3]} readings)">${Math.round(c[2])}</td>`;
    }
    html += '</tr>';
  }
  $('heat').innerHTML = html + '</table><p class="hint"><span class="legend-dot" style="background:#0e9aa7"></span>at or below usual <span class="legend-dot" style="background:#e8890c"></span>clearly above usual · hours across the top</p>';
} else $('heat').innerHTML = '<p class="nochart">No scored readings in this period.</p>';

// Sortable tables.
function table(el, head, rows) {
  const draw = () => el.innerHTML = '<tr>' + head.map((h, i) => `<th class="${h[1] ? 'n' : ''}" data-i="${i}">${h[0]}</th>`).join('') + '</tr>' +
    rows.map(r => '<tr>' + r.map((c, i) => `<td class="${head[i][1] ? 'n' : ''}">${c[0]}</td>`).join('') + '</tr>').join('');
  let dir = 1, by = -1;
  el.onclick = e => { const i = e.target.dataset.i; if (i == null) return; dir = by == i ? -dir : 1; by = i;
    rows.sort((a, b) => (a[i][1] > b[i][1] ? 1 : a[i][1] < b[i][1] ? -1 : 0) * dir); draw(); };
  draw();
}
table($('daysTable'), [['Day'], ['Scored', 1], ['Not enough data', 1], ['Average', 1], ['Highest', 1], ['% above usual', 1], ['Doses', 1]],
  D.days.map(d => [[dDay(d[0]), d[0]], [d[1], d[1]], [d[2], d[2]], [num(d[3]), d[3] ?? -1], [num(d[4]), d[4] ?? -1],
    [d[5] == null ? '–' : num(d[5]) + '%', d[5] ?? -1], [d[6], d[6]]]));
table($('dosesTable'), [['Taken'], ['Medicine'], ['Noted']], D.doses.map(d => [[dt(d[0]), d[0]], [esc(d[1]), d[1]], [esc(d[2]), d[2]]]));
$('readCount').textContent = `${D.readings.length} scored and ${D.refused.length} not scored, all periods`;
const allRows = D.readings.map(r => [r[0], 'scored', r[1], r[2], r[3], r[4], r[5], ''])
  .concat(D.refused.map(r => [r[0], 'not enough data', null, null, null, null, '', r[1]])).sort((a, b) => a[0] - b[0]);
table($('readTable'), [['Time'], ['Result'], ['Score', 1], ['Low', 1], ['High', 1], ['Hz', 1], ['Activity'], ['Reason']],
  allRows.map(r => [[dt(r[0]), r[0]], [r[1], r[1]], [num(r[2]), r[2] ?? -1], [num(r[3]), r[3] ?? -1], [num(r[4]), r[4] ?? -1], [num(r[5]), r[5] ?? -1], [esc(r[6]), r[6]], [esc(r[7]), r[7]]]));
$('dlCsv').onclick = () => {
  const lines = ['time_iso,result,score,likely_low,likely_high,dominant_hz,activity,reason'].concat(allRows.map(r =>
    [new Date(r[0] * 1000).toISOString(), r[1], r[2] ?? '', r[3] ?? '', r[4] ?? '', r[5] ?? '', r[6], '"' + String(r[7]).replace(/"/g, '""') + '"'].join(',')));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([lines.join('\n')], {type: 'text/csv'}));
  a.download = `kineon-${D.patient.id}-readings.csv`; a.click();
};

// Live recording.
if (D.live) {
  const L = D.live; $('liveCard').hidden = false;
  $('liveMeta').textContent = `${dt(L.start)} · ${Math.round(L.duration)} s · typical frequency ${L.medianHz == null ? '–' : num(L.medianHz) + ' Hz'} · typical intensity ${L.medianMg == null ? '–' : num(L.medianMg) + ' mg'}`;
  table($('liveScores'), [['Time'], ['Result']], L.scores.map(s => [[fmt(s[0], {hour:'2-digit', minute:'2-digit', second:'2-digit'}), s[0]], [esc(s[1]), s[1]]]));
  if (charts) {
    const xs = L.signal.map((_, i) => i / L.rate);
    const wave = new uPlot({width: width($('wave')), height: 240, cursor: {drag: {x: true, y: false}},
      scales: {x: {time: false}, y: {range: autoRange('wave', -1000, 1000, 2)}},
      series: [{label: 'seconds', value: (u, v) => v == null ? '' : v.toFixed(2) + ' s'},
               {label: 'mg', stroke: '#d93a3a', width: 1.2, points: {show: false}, value: (u, v) => num(v)}],
      axes: [{label: 'seconds'}, {size: 46}], hooks: {setScale: onX('wave')}}, [xs, L.signal], $('wave'));
    const dur = xs[xs.length - 1] || 1;
    zoomGroup('wave', [wave], {
      toolbar: 'waveTools', status: 'waveStatus', autoY: true, minSpan: 0.5, bounds: [0, dur], dataX: () => xs,
      reset: () => groups.get('wave').set(0, dur),
      describe: (a, b) => `<b>${a.toFixed(1)} – ${b.toFixed(1)} s</b> (${(b - a).toFixed(1)} s on screen)` +
        ((b - a) <= 3 ? ' · individual tremor cycles visible' : ''),
    }).set(0, Math.min(dur, 5));
    if (L.spectrum.length) {
      const spec = new uPlot({width: Math.max(300, $('spectrum').clientWidth || 500), height: 210, cursor: {drag: {x: true, y: false}},
        scales: {x: {time: false}, y: {range: [0, 1.05]}},
        series: [{label: 'Hz', value: (u, v) => v == null ? '' : v.toFixed(2) + ' Hz'}, {label: 'relative power', stroke: '#5856d6', width: 2, fill: 'rgba(88,86,214,.12)', value: (u, v) => num(v)}],
        axes: [{label: 'Hz'}, {size: 40}], hooks: {setScale: onX('spec')}}, [L.spectrum.map(p => p[0]), L.spectrum.map(p => p[1])], $('spectrum'));
      zoomGroup('spec', [spec], {toolbar: 'specTools', minSpan: 1, bounds: [1, 15], dataX: () => L.spectrum.map(p => p[0]),
        reset: () => groups.get('spec').set(1, 15)});
    }
  }
}
</script></body></html>
"""#
}
