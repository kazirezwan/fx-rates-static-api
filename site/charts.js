// Tiny dependency-free SVG charts with hover tooltips (line + bar). MIT.
const NS = "http://www.w3.org/2000/svg";
const PALETTE = ["--s1","--s2","--s3","--s4","--s5","--s6","--s7","--s8"];
export const color = (i) => `var(${PALETTE[i % PALETTE.length]})`;
function el(tag, attrs = {}, parent) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parent) parent.appendChild(n);
  return n;
}
function niceTicks(min, max, count = 5) {
  if (min === max) { max = min + 1; }
  const span = max - min, step0 = span / count, mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) || mag * 10;
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step, out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(+v.toFixed(10));
  return out;
}
const fmtNum = (v) => Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(1) + "M" : Math.abs(v) >= 1e4 ? (v / 1e3).toFixed(0) + "k" : (+v.toFixed(2)).toString();
const fmtDate = (t) => new Date(t).toISOString().slice(0, 10);

/** lineChart(container, {series:[{name, points:[[x,y],...]}], time:true, yLabel, height, refLines:[{y,label}]}) */
export function lineChart(container, opts) {
  const { series, time = true, yLabel = "", height = 280, refLines = [] } = opts;
  container.innerHTML = ""; container.classList.add("chart");
  const W = Math.max(320, container.clientWidth || 900), H = height, m = { l: 48, r: 16, t: yLabel ? 24 : 12, b: 28 };
  const pts = series.flatMap((s) => s.points.filter((p) => p[1] != null && !Number.isNaN(p[1])));
  if (!pts.length) { container.textContent = "No data yet."; return; }
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]).concat(refLines.map((r) => r.y));
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const yt = niceTicks(opts.zero === false ? Math.min(...ys) : Math.min(0, ...ys), Math.max(...ys));
  const y0 = yt[0], y1 = yt[yt.length - 1];
  const X = (v) => m.l + ((v - x0) / (x1 - x0 || 1)) * (W - m.l - m.r);
  const Y = (v) => H - m.b - ((v - y0) / (y1 - y0 || 1)) * (H - m.t - m.b);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": yLabel || "line chart" }, container);
  for (const t of yt) {
    el("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), stroke: "var(--line)" }, svg);
    el("text", { x: m.l - 6, y: Y(t) + 4, "text-anchor": "end", "font-size": 11, fill: "var(--muted)" }, svg).textContent = fmtNum(t);
  }
  const nx = Math.max(2, Math.min(8, Math.floor((W - m.l - m.r) / 90)));
  const xTicks = time
    ? Array.from({ length: nx + 1 }, (_, i) => Math.round((x0 + ((x1 - x0) * i) / nx) / 86400000) * 86400000)
    : niceTicks(x0, x1, nx).filter((v) => v >= x0 && v <= x1);
  for (const v of [...new Set(xTicks)]) {
    el("text", { x: X(v), y: H - 8, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)" }, svg).textContent = time ? fmtDate(v).slice(5) : fmtNum(v);
  }
  if (yLabel) el("text", { x: 4, y: 11, "font-size": 11, fill: "var(--muted)" }, svg).textContent = yLabel;
  for (const r of refLines) {
    el("line", { x1: m.l, x2: W - m.r, y1: Y(r.y), y2: Y(r.y), stroke: "var(--bad)", "stroke-dasharray": "5 4" }, svg);
    el("text", { x: W - m.r, y: Y(r.y) - 4, "text-anchor": "end", "font-size": 11, fill: "var(--bad)" }, svg).textContent = r.label;
  }
  series.forEach((s, i) => {
    const d = s.points.filter((p) => p[1] != null).map((p, j) => `${j ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
    el("path", { d, fill: "none", stroke: s.color || color(i), "stroke-width": 2, "stroke-linejoin": "round" }, svg);
  });
  if (series.length > 1) {
    const lg = document.createElement("div"); lg.className = "legend";
    lg.innerHTML = series.map((s, i) => `<span><i style="background:${s.color || color(i)}"></i>${s.name}</span>`).join("");
    container.prepend(lg);
  }
  const tip = document.createElement("div"); tip.className = "tip"; container.appendChild(tip);
  const cross = el("line", { y1: m.t, y2: H - m.b, stroke: "var(--muted)", "stroke-dasharray": "3 3", visibility: "hidden" }, svg);
  const uniqX = [...new Set(xs)].sort((a, b) => a - b);
  svg.addEventListener("mousemove", (ev) => {
    const r = svg.getBoundingClientRect(), vx = ((ev.clientX - r.left) / r.width) * W;
    const xv = x0 + ((vx - m.l) / (W - m.l - m.r)) * (x1 - x0);
    let best = uniqX[0]; for (const u of uniqX) if (Math.abs(u - xv) < Math.abs(best - xv)) best = u;
    cross.setAttribute("x1", X(best)); cross.setAttribute("x2", X(best)); cross.setAttribute("visibility", "visible");
    const rows = series.map((s, i) => { const p = s.points.find((q) => q[0] === best); return p && p[1] != null ? `<div><i style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${s.color || color(i)};margin-right:5px"></i>${s.name}: <b>${fmtNum(p[1])}</b></div>` : ""; }).join("");
    tip.innerHTML = `<div class="muted">${time ? fmtDate(best) : fmtNum(best)}</div>${rows}`;
    tip.style.display = "block";
    const left = (X(best) / W) * r.width; tip.style.left = Math.min(left + 12, r.width - tip.offsetWidth - 4) + "px"; tip.style.top = "8px";
  });
  svg.addEventListener("mouseleave", () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); });
}

/** barChart(container, {labels, values, height, valueFmt, colors}) horizontal bars */
export function barChart(container, opts) {
  const { labels, values, valueFmt = fmtNum, colors } = opts;
  container.innerHTML = ""; container.classList.add("chart");
  const W = Math.max(320, container.clientWidth || 900), rowH = 26;
  const m = { l: Math.min(220, Math.max(90, Math.max(...labels.map((l) => Math.min(l.length, 30))) * 7 + 12)), r: 90 }, H = labels.length * rowH + 8;
  const max = Math.max(...values, 1);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "bar chart" }, container);
  labels.forEach((lab, i) => {
    const y = i * rowH + 4, w = ((W - m.l - m.r) * values[i]) / max;
    const t = el("text", { x: m.l - 8, y: y + 15, "text-anchor": "end", "font-size": 12, fill: "var(--ink)" }, svg);
    t.textContent = lab.length > 30 ? lab.slice(0, 29) + "…" : lab;
    el("title", {}, t).textContent = lab;
    el("rect", { x: m.l, y: y + 3, width: Math.max(w, 1), height: rowH - 8, rx: 4, fill: colors ? colors[i] : "var(--s1)" }, svg);
    el("text", { x: m.l + w + 6, y: y + 15, "font-size": 12, fill: "var(--muted)" }, svg).textContent = valueFmt(values[i]);
  });
}
