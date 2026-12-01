import { lineChart } from "./charts.js";

const $ = (id) => document.getElementById(id);
const j = (p) => fetch(p).then((r) => r.json());
const [latest, currencies, recon, meta] = await Promise.all([j("api/v1/latest.json"), j("api/v1/currencies.json"), j("api/v1/reconciliation.json"), j("data/meta.json")]);
const names = Object.fromEntries(currencies.map((c) => [c.currency, c.name]));
const rates = { EUR: 1, ...Object.fromEntries(Object.entries(latest.rates).map(([c, v]) => [c, v.rate])) };
const codes = Object.keys(rates).sort();
const fmt = (v) => (v >= 100 ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : v.toPrecision(6).replace(/\.?0+$/, ""));

const ageH = (Date.now() - Date.parse(meta.generated_at)) / 3.6e6;
$("fresh").innerHTML = `Rebuilt ${meta.generated_at.slice(0, 16).replace("T", " ")} UTC ${ageH > 50 ? '<span class="badge b-bad">stale</span>' : '<span class="badge b-good">fresh</span>'}`;
$("kpis").innerHTML = [
  [fmt(rates.BDT / rates.USD), "BDT per USD"],
  [fmt(rates.BDT), "BDT per EUR"],
  [fmt(rates.USD), `USD per EUR (ECB ${latest.rates.USD.date})`],
  [codes.length - 1, `currencies · ${Number(meta.overall.ecb_observations).toLocaleString()} ECB observations`],
].map(([b, s]) => `<div class="kpi"><b>${b}</b><span>${s}</span></div>`).join("");

for (const id of ["from", "to", "cur"]) $(id).innerHTML = codes.map((c) => `<option value="${c}">${c}${names[c] ? " — " + names[c] : ""}</option>`).join("");
$("from").value = "USD"; $("to").value = "BDT"; $("cur").value = "USD";
function convert() {
  const a = +$("amt").value || 0, f = $("from").value, t = $("to").value;
  const v = (a / rates[f]) * rates[t];
  $("result").textContent = `${a.toLocaleString()} ${f} = ${fmt(v)} ${t}`;
  const src = (c) => (c === "EUR" ? "—" : `${latest.rates[c].source}, ${latest.rates[c].date}`);
  $("rinfo").textContent = `1 ${f} = ${fmt(rates[t] / rates[f])} ${t} · ${f}: ${src(f)} · ${t}: ${src(t)}`;
}
["amt", "from", "to"].forEach((id) => $(id).addEventListener("input", convert));
convert();

let days = 1825;
const histCache = {};
const hist = async (c) => (histCache[c] ??= c === "EUR" ? null : await j(`api/v1/history/${c}.json`));
async function chart() {
  document.querySelectorAll("#range button").forEach((b) => b.setAttribute("aria-selected", +b.dataset.d === days));
  const c = $("cur").value, base = $("base").value;
  const h = await hist(c);
  if (!h) { $("chart").textContent = "EUR is the base currency."; return; }
  let pts = h.data.map(([d, v]) => [Date.parse(d), v]);
  if (base === "USD") {
    const usd = new Map((await hist("USD")).data.map(([d, v]) => [Date.parse(d), v]));
    pts = pts.filter(([t]) => usd.has(t)).map(([t, v]) => [t, v / usd.get(t)]);
  }
  if (days) pts = pts.filter(([t]) => t >= Date.now() - days * 864e5);
  lineChart($("chart"), { series: [{ name: `${c} per ${base}`, points: pts }], yLabel: `${c} per 1 ${base}`, height: 240, zero: false });
}
$("cur").onchange = chart; $("base").onchange = chart;
$("range").onclick = (e) => { if (e.target.dataset.d !== undefined) { days = +e.target.dataset.d; chart(); } };
chart();

const exampleUrl = new URL("api/v1/latest/BDT.json", location.href).href;
$("example").textContent = `curl ${exampleUrl}\n` + JSON.stringify(await j("api/v1/latest/BDT.json"), null, 1).split("\n").slice(0, 9).join("\n") + "\n  …";
$("recon").innerHTML = `<thead><tr><th>snapshot</th><th>currency</th><th class="num">ECB</th><th class="num">secondary</th><th class="num">|diff|</th></tr></thead><tbody>${recon.slice(0, 12).map((r) => `<tr><td>${r.date.slice(0, 10)}</td><td>${r.currency}</td><td class="num">${r.ecb}</td><td class="num">${r.secondary}</td><td class="num">${r.abs_diff_pct}%</td></tr>`).join("")}</tbody>`;
