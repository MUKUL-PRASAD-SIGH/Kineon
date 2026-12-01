"""The visit summary as files a doctor keeps: a one-page PDF, the daily totals as CSV, and an interactive HTML report.

All three are built from one VisitSummary (app/report/visit.py), signed like every export (main._signed_file), and
always carry the caveats. The HTML report loads uPlot from a CDN for its charts, as the iPhone's report does; its
tables work offline.
"""
import csv
import html
import io
import json
from datetime import timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from fpdf import FPDF  # noqa: E402

from app.report.render import ILLUSTRATIVE, _safe_cell  # noqa: E402
from app.report.render import _latin1 as _core_latin1  # noqa: E402
from app.schemas import DoseEvent, TimelinePoint, VisitPeriod, VisitSummary  # noqa: E402

TEAL, PURPLE, GREY, ORANGE = "#2f8f9d", "#6d5ae0", "#b9b6c8", "#d9822b"


def _latin1(s: str) -> str:
    """The PDF's core fonts are Latin-1: swap the dashes and ellipsis first so they don't print as '?'."""
    return _core_latin1(s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2026", "..."))


def _duration(minutes: float | None) -> str:
    if minutes is None:
        return "–"
    m = round(minutes)
    return f"{m} min" if m < 60 else f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{round(100 * x)}%"


def _num(x: float | None, unit: str = "", digits: int = 0) -> str:
    return "–" if x is None else f"{x:.{digits}f}{unit}"


def _tz(s: VisitSummary) -> timedelta:
    return timedelta(minutes=s.tz_offset_minutes)


# --- PDF -------------------------------------------------------------------------------------------------------

def _charts_png(s: VisitSummary) -> bytes:
    fig = plt.figure(figsize=(10, 5.6), dpi=140)
    grid = fig.add_gridspec(2, 2, height_ratios=[1.05, 1], hspace=0.55, wspace=0.22)
    ax = fig.add_subplot(grid[0, :])
    x = [d.date for d in s.days]
    ax.bar(x, [d.tremor_minutes for d in s.days], color=TEAL, label="tremor (min)")
    ax.bar(x, [d.possible_minutes for d in s.days], bottom=[d.tremor_minutes for d in s.days], color=GREY,
           label="possible tremor, model not sure (min)")
    if s.change_date:
        ax.axvline(s.change_date, color=PURPLE, ls="--", lw=1.2, label=f"change {s.change_date:%d %b}")
    ax.legend(fontsize=7, loc="lower left", bbox_to_anchor=(0, 1.02), ncol=3, frameon=False)
    ax.set_title("Tremor time per day", fontsize=10, loc="left", pad=18)
    ax.tick_params(labelsize=7)
    fig.autofmt_xdate(rotation=0, ha="center")
    for i, (bins, title, color) in enumerate([(s.by_hour, "Share of judged time with tremor, by hour of day", TEAL),
                                              (s.after_dose, "...after the most recent dose (half hours)", PURPLE)]):
        a = fig.add_subplot(grid[1, i])
        a.bar(range(len(bins)), [100 * (b.tremor_share or 0) for b in bins],
              color=[color if b.tremor_share is not None else "#eeeeee" for b in bins])
        step = 3 if len(bins) == 24 else 2
        a.set_xticks(range(0, len(bins), step), [bins[j].label.split("–")[0] for j in range(0, len(bins), step)], fontsize=6.5)
        a.set_ylabel("%", fontsize=7)
        a.tick_params(labelsize=7)
        a.set_title(title, fontsize=9, loc="left")
    for a in fig.axes:
        a.spines[["top", "right"]].set_visible(False)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def _kpis(p: VisitPeriod) -> list[tuple[str, str]]:
    return [("Tremor, share of judged time", _pct(p.tremor_share)),
            ("Tremor per day", _duration(p.tremor_minutes_per_day)),
            ("Possible tremor per day", _duration(p.possible_minutes_per_day)),
            ("Watch worn per day", _duration(p.worn_minutes_per_day)),
            ("Typical rhythm", _num(p.median_hz, " Hz", 1)),
            ("Emergencies", f"{p.emergencies} ({p.false_alarms} false alarm{'s' if p.false_alarms != 1 else ''})")]


def visit_pdf(s: VisitSummary) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_margins(12, 10, 12)
    pdf.set_xy(12, 10)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 8, "Kineon visit summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _latin1(f"Patient {s.patient_id} - {s.period.start:%d %b %Y} to {s.period.end:%d %b %Y} "
                           f"({(s.period.end - s.period.start).days + 1} days) - generated {s.generated_at + _tz(s):%d %b %Y %H:%M}"),
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Tracking report, not a diagnosis.", new_x="LMARGIN", new_y="NEXT")
    if s.illustrative:
        pdf.set_text_color(200, 0, 0)
        pdf.cell(0, 5, ILLUSTRATIVE, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
    pdf.ln(1)
    # Key numbers, two rows of three
    w = (210 - 24) / 3
    for row in range(2):
        y = pdf.get_y()
        for i, (label, value) in enumerate(_kpis(s.period)[row * 3:row * 3 + 3]):
            pdf.set_xy(12 + i * w, y)
            pdf.set_fill_color(244, 242, 250)
            pdf.rect(12 + i * w, y, w - 3, 13, style="F")
            pdf.set_xy(14 + i * w, y + 1.2)
            pdf.set_font("Helvetica", "", 7.5)
            pdf.cell(w - 6, 4, _latin1(label))
            pdf.set_xy(14 + i * w, y + 5.5)
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(w - 6, 6, _latin1(value))
        pdf.set_y(y + 15)
    if s.before and s.after:
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, _latin1(f"Before and after {s.change_date:%d %b %Y}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 8)
        cols = [("", 46), ("Days", 18), ("Tremor share", 28), ("Tremor min/day", 30), ("Possible min/day", 30), ("Hz", 16)]
        for name, cw in cols:
            pdf.cell(cw, 5, name, border="B")
        pdf.ln()
        for name, p in [("Before", s.before), ("After", s.after)]:
            for v, (_, cw) in zip([f"{name} ({p.start:%d %b}-{p.end:%d %b})", str(p.days_with_readings), _pct(p.tremor_share),
                                   _num(p.tremor_minutes_per_day), _num(p.possible_minutes_per_day), _num(p.median_hz, "", 1)], cols):
                pdf.cell(cw, 5, _latin1(v))
            pdf.ln()
        pdf.ln(1)
    pdf.image(io.BytesIO(_charts_png(s)), x=12, w=186)
    pdf.ln(1)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Findings (observations only)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8)
    for f in s.findings:
        pdf.multi_cell(0, 4, _latin1(f"- {f}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_fill_color(255, 246, 229)
    y = pdf.get_y()
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(0, 4.5, "Read with care", new_x="LMARGIN", new_y="NEXT", fill=True)
    pdf.set_font("Helvetica", "", 7.5)
    for c in s.caveats:
        pdf.multi_cell(0, 3.8, _latin1(f"- {c}"), new_x="LMARGIN", new_y="NEXT", fill=True)
    pdf.set_font("Helvetica", "I", 7)
    pdf.set_y(max(pdf.get_y() + 2, y))
    pdf.multi_cell(0, 3.5, "Signed by Kineon. To check a copy, compute its SHA-256 and look it up at /v1/verify/<sha256>: "
                           "any edit to the file makes the check fail.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


# --- CSV -------------------------------------------------------------------------------------------------------

def daily_csv(s: VisitSummary) -> bytes:
    out = io.StringIO()
    out.write("# Kineon daily tremor totals. Tracking report, not a diagnosis."
              + (f" {ILLUSTRATIVE}" if s.illustrative else "") + "\n")
    out.write(f"# Patient {s.patient_id}; local days at UTC{s.tz_offset_minutes / 60:+.1f} h; minutes are readings x 10 s. "
              "Tremor is a lower bound; possible tremor (model not sure) is never added to it.\n")
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["date", "worn_minutes", "judged_minutes", "tremor_minutes", "possible_tremor_minutes", "tremor_share_of_judged"])
    for d in s.days:
        share = round(d.tremor_minutes / d.judged_minutes, 3) if d.judged_minutes else ""
        w.writerow([d.date.isoformat(), d.worn_minutes, d.judged_minutes, d.tremor_minutes, d.possible_minutes, _safe_cell(share)])
    return out.getvalue().encode("utf-8")


# --- HTML ------------------------------------------------------------------------------------------------------

def visit_html(s: VisitSummary, readings: list[TimelinePoint], doses: list[DoseEvent]) -> bytes:
    """One self-contained file: the summary, then zoomable charts and every reading in the period."""
    start = min((p.at for p in readings), default=None)
    data = {
        "summary": json.loads(s.model_dump_json()),
        "readings": [[round(p.at.timestamp(), 3), p.result.tremor_score, p.result.band_low, p.result.band_high,
                      p.result.dominant_hz, p.result.status, p.result.reason] for p in readings],
        "doses": [[round(d.taken_at.timestamp(), 3), d.label] for d in doses if start is None or d.taken_at >= start],
    }
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    title = html.escape(f"Kineon visit summary - {s.patient_id}")
    return _HTML.replace("__TITLE__", title).replace("__DATA__", payload).encode("utf-8")


_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/uplot@1.6.30/dist/uPlot.min.css">
<script src="https://cdn.jsdelivr.net/npm/uplot@1.6.30/dist/uPlot.iife.min.js"></script>
<style>
body{font:14px/1.5 -apple-system,system-ui,Segoe UI,Roboto,sans-serif;color:#222139;background:#f6f5fa;margin:0}
main{max-width:1100px;margin:0 auto;padding:24px 18px 48px}h1{margin:0 0 4px;font-size:1.7rem}h2{font-size:1.05rem;margin:0 0 10px}
.card{background:#fff;border:1px solid #e8e5ef;border-radius:16px;padding:16px 18px;margin-top:14px}
.sub,.muted{color:#656377}.warn{background:#fff6e5;border-color:#f1d7a6}.ill{color:#b42323;font-weight:700}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}.kpi{background:#f4f2fa;border-radius:12px;padding:10px 12px}
.kpi b{display:block;font-size:1.35rem}table{border-collapse:collapse;width:100%;font-size:.86rem}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #eee}
th{color:#656377;font-weight:600;font-size:.75rem;text-transform:uppercase}.bars{display:grid;gap:5px}.bar{display:grid;grid-template-columns:110px 1fr 90px;gap:8px;align-items:center;font-size:.83rem}
.track{height:9px;background:#f1eef8;border-radius:9px;overflow:hidden}.fill{height:100%;background:#2f8f9d}.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:800px){.grid2{grid-template-columns:1fr}}button{font:inherit;border:1px solid #ddd;background:#fff;border-radius:8px;padding:3px 10px;cursor:pointer}
.tools{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:6px}#rangeText{font-weight:600}
</style></head><body><main>
<h1>Kineon visit summary</h1>
<div class="sub" id="meta"></div>
<p><b>Tracking report, not a diagnosis.</b> <span class="ill" id="ill"></span></p>
<section class="card"><div class="kpis" id="kpis"></div></section>
<section class="card" id="changeCard" hidden><h2 id="changeTitle"></h2><table id="changeTable"></table></section>
<section class="card"><h2>Findings (observations only)</h2><ul id="findings"></ul></section>
<section class="card warn"><h2>Read with care</h2><ul id="caveats"></ul></section>
<section class="card"><h2>Tremor over time</h2>
<div class="tools"><button id="zin">+</button><button id="zout">&minus;</button><button id="left">&larr;</button><button id="right">&rarr;</button><button id="fit">Fit</button><span id="rangeText"></span></div>
<div id="timeline"></div><p class="muted">Drag across a stretch or scroll on the chart to zoom, double-click to fit, hover for values.
Shaded: likely range. Purple lines: doses. Only scored readings are drawn; refused readings are never shown as zero.</p></section>
<section class="card"><h2>Tremor time per day</h2><table id="days"></table></section>
<div class="grid2"><section class="card"><h2>Tremor by hour of day</h2><div class="bars" id="hours"></div></section>
<section class="card"><h2>Tremor after the most recent dose</h2><div class="bars" id="afterDose"></div></section></div>
<section class="card"><h2>All readings</h2><button id="csv">Download CSV</button> <span class="muted" id="count"></span>
<details><summary>Show the table</summary><table id="readings"></table></details></section>
</main><script>
const D = __DATA__, S = D.summary, $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pct = x => x == null ? '–' : Math.round(100 * x) + '%', num = (x, u = '', d = 0) => x == null ? '–' : x.toFixed(d) + u;
const dur = m => { if (m == null) return '–'; const r = Math.round(m); return r < 60 ? r + ' min' : Math.floor(r / 60) + ' h' + (r % 60 ? ' ' + r % 60 + ' min' : ''); };
const P = S.period;
$('meta').textContent = `Patient ${S.patient_id} · ${P.start} to ${P.end} · generated ${new Date(S.generated_at).toLocaleString()}`;
if (S.illustrative) $('ill').textContent = 'ILLUSTRATIVE DATA - not a real patient.';
$('kpis').innerHTML = [['Tremor, share of judged time', pct(P.tremor_share)], ['Tremor per day', dur(P.tremor_minutes_per_day)],
  ['Possible tremor per day', dur(P.possible_minutes_per_day)], ['Watch worn per day', dur(P.worn_minutes_per_day)],
  ['Typical rhythm', num(P.median_hz, ' Hz', 1)], ['Emergencies', `${P.emergencies} (${P.false_alarms} false alarms)`]]
  .map(([k, v]) => `<div class="kpi">${esc(k)}<b>${esc(v)}</b></div>`).join('');
if (S.before && S.after) {
  $('changeCard').hidden = false; $('changeTitle').textContent = `Before and after ${S.change_date}`;
  $('changeTable').innerHTML = '<tr><th></th><th>Days</th><th>Tremor share</th><th>Tremor min/day</th><th>Possible min/day</th><th>Hz</th></tr>' +
    [['Before', S.before], ['After', S.after]].map(([n, p]) => `<tr><td>${n} (${p.start} – ${p.end})</td><td>${p.days_with_readings}</td><td>${pct(p.tremor_share)}</td><td>${num(p.tremor_minutes_per_day)}</td><td>${num(p.possible_minutes_per_day)}</td><td>${num(p.median_hz, '', 1)}</td></tr>`).join('');
}
$('findings').innerHTML = S.findings.map(f => `<li>${esc(f)}</li>`).join('');
$('caveats').innerHTML = S.caveats.map(f => `<li>${esc(f)}</li>`).join('');
$('days').innerHTML = '<tr><th>Day</th><th>Worn</th><th>Judged</th><th>Tremor</th><th>Possible</th><th>Share</th></tr>' +
  S.days.slice().reverse().filter(d => d.worn_minutes > 0).map(d => `<tr><td>${d.date}</td><td>${num(d.worn_minutes, ' min')}</td><td>${num(d.judged_minutes, ' min')}</td><td>${num(d.tremor_minutes, ' min')}</td><td>${num(d.possible_minutes, ' min')}</td><td>${d.judged_minutes ? pct(d.tremor_minutes / d.judged_minutes) : '–'}</td></tr>`).join('');
const bars = (bins, el) => { const max = Math.max(0.01, ...bins.map(b => b.tremor_share || 0));
  $(el).innerHTML = bins.map(b => `<div class="bar"><span>${esc(b.label)}</span><span class="track"><span class="fill" style="width:${b.tremor_share == null ? 0 : 100 * b.tremor_share / max}%;display:block"></span></span><span class="muted">${pct(b.tremor_share)} · ${b.readings}</span></div>`).join(''); };
bars(S.by_hour, 'hours'); bars(S.after_dose, 'afterDose');
const ok = D.readings.filter(r => r[1] != null);
$('count').textContent = `${D.readings.length} readings, ${ok.length} scored`;
$('readings').innerHTML = '<tr><th>Time</th><th>Result</th><th>Range</th><th>Hz</th></tr>' + D.readings.slice(-2000).reverse().map(r =>
  `<tr><td>${new Date(r[0] * 1000).toLocaleString()}</td><td>${r[1] != null ? r[1].toFixed(1) : 'Not counted: ' + esc(r[6] || r[5])}</td><td>${r[2] != null ? r[2].toFixed(0) + '–' + r[3].toFixed(0) : ''}</td><td>${r[4] != null ? r[4].toFixed(1) : ''}</td></tr>`).join('');
$('csv').onclick = () => { const rows = [['time', 'tremor_score', 'band_low', 'band_high', 'dominant_hz', 'status', 'reason'], ...D.readings.map(r => [new Date(r[0] * 1000).toISOString(), ...r.slice(1)])];
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([rows.map(r => r.map(v => v ?? '').join(',')).join('\\n')], {type: 'text/csv'}));
  a.download = `kineon-${S.patient_id}-readings.csv`; a.click(); };
if (typeof uPlot !== 'undefined' && ok.length) {
  // A null after each gap over 30 minutes, so the line does not run across nights with the watch off.
  const rows = []; ok.forEach((r, i) => { if (i && r[0] - ok[i - 1][0] > 1800) rows.push([ok[i - 1][0] + 1, null, null, null]); rows.push(r); });
  const xs = rows.map(r => r[0]);
  const dosesPlugin = {hooks: {draw: u => { const c = u.ctx; c.save(); c.strokeStyle = D.doses.length > 12 ? 'rgba(109,90,224,.35)' : '#6d5ae0'; c.fillStyle = '#5b42b6'; c.font = '11px sans-serif';
    for (const [t] of D.doses) { const x = u.valToPos(t, 'x', true); if (x < u.bbox.left || x > u.bbox.left + u.bbox.width) continue;
      c.beginPath(); c.moveTo(x, u.bbox.top); c.lineTo(x, u.bbox.top + u.bbox.height); c.stroke(); } c.restore(); }}};
  const u = new uPlot({width: Math.min(1060, document.querySelector('main').clientWidth - 40), height: 320, plugins: [dosesPlugin],
    cursor: {drag: {x: true, y: false}}, scales: {x: {time: true}, y: {range: [0, 100]}},
    series: [{}, {label: 'likely high', stroke: 'transparent', points: {show: false}}, {label: 'likely low', stroke: 'transparent', points: {show: false}},
      {label: 'Score', stroke: '#2f8f9d', width: 1.6, points: {show: false}, spanGaps: false}],
    bands: [{series: [1, 2], fill: 'rgba(47,143,157,.15)'}], hooks: {setScale: [() => status()]}},
    [xs, rows.map(r => r[3]), rows.map(r => r[2]), rows.map(r => r[1])], $('timeline'));
  const all = [xs[0], xs[xs.length - 1]];
  const set = (a, b) => u.setScale('x', {min: a, max: b});
  const status = () => { const {min, max} = u.scales.x; const v = ok.filter(r => r[0] >= min && r[0] <= max).map(r => r[1]);
    $('rangeText').textContent = `${new Date(min * 1000).toLocaleString()} – ${new Date(max * 1000).toLocaleString()} · ${v.length} readings` +
      (v.length ? ` · average ${(v.reduce((a, b) => a + b, 0) / v.length).toFixed(1)} · lowest ${Math.min(...v).toFixed(1)} · highest ${Math.max(...v).toFixed(1)}` : ''); };
  const zoom = f => { const {min, max} = u.scales.x, m = (min + max) / 2, h = (max - min) * f / 2; set(m - h, m + h); };
  const pan = f => { const {min, max} = u.scales.x, d = (max - min) * f; set(min + d, max + d); };
  $('zin').onclick = () => zoom(0.6); $('zout').onclick = () => zoom(1 / 0.6); $('left').onclick = () => pan(-0.25); $('right').onclick = () => pan(0.25);
  $('fit').onclick = () => set(...all); u.over.addEventListener('dblclick', () => set(...all));
  u.over.addEventListener('wheel', e => { e.preventDefault(); const {min, max} = u.scales.x; const at = u.posToVal(e.offsetX, 'x');
    const f = Math.exp(e.deltaY * 0.002), l = (at - min) / (max - min), span = (max - min) * f; set(at - span * l, at + span * (1 - l)); }, {passive: false});
  status();
} else { $('timeline').innerHTML = '<p class="muted">Charts need an internet connection (uPlot), or there are no scored readings.</p>'; }
</script></body></html>
"""
