// Revenue Lab demo. Reads precomputed JSON from data/ and draws hand-rolled SVG charts.
import { sampleSizePerArm, thresholdStats, niceTicks, fmtPct, fmtInt } from "./lib.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const CHANNEL_LABELS = {
  email: "Email sequence",
  cold_call: "Cold call",
  linkedin: "LinkedIn",
  event: "Event",
  paid_ad: "Paid ad",
  referral: "Referral",
};
const SHORT_LABELS = { ...CHANNEL_LABELS, email: "Email" };
const FEATURE_LABELS = {
  intercept: "Intercept",
  log_employees: "ln(employees / 150)",
  target_industry: "Target industry",
  ...CHANNEL_LABELS,
};
const CSS = getComputedStyle(document.documentElement);
const COLOR = {
  series: CSS.getPropertyValue("--series-1").trim() || "#257de0",
  truth: CSS.getPropertyValue("--series-truth").trim() || "#8a8a91",
  surface: "#ffffff",
};

const state = { results: null, scores: null, meta: null, method: "last_touch", threshold: null };

// ---------- small DOM helpers ----------
const $ = (id) => document.getElementById(id);

function svgEl(tag, attrs = {}, parent = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

function svgText(parent, x, y, text, attrs = {}) {
  const t = svgEl("text", { x, y, ...attrs }, parent);
  t.textContent = text;
  return t;
}

function fillTable(table, headers, rows, opts = {}) {
  table.replaceChildren();
  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  headers.forEach((h) => {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = h.label;
    if (h.num) th.className = "num";
    hr.appendChild(th);
  });
  thead.appendChild(hr);
  const tbody = document.createElement("tbody");
  rows.forEach((row, i) => {
    const tr = document.createElement("tr");
    row.forEach((cell, j) => {
      const td = document.createElement("td");
      if (headers[j].num) td.className = "num";
      if (cell instanceof Node) td.appendChild(cell);
      else td.textContent = cell;
      if (opts.cellClass) {
        const extra = opts.cellClass(i, j);
        if (extra) td.classList.add(extra);
      }
      tr.appendChild(td);
    });
    if (opts.rowHook) opts.rowHook(tr, i);
    tbody.appendChild(tr);
  });
  table.append(thead, tbody);
}

function signedPp(v, digits = 2) {
  return `${v >= 0 ? "+" : "\u2212"}${Math.abs(v).toFixed(digits)} pp`;
}

function signed(v, digits = 1) {
  return `${v >= 0 ? "" : "\u2212"}${Math.abs(v).toFixed(digits)}`;
}

/** Horizontal bar: square at the baseline (left), 4px rounded data end. */
function hbarPath(x, y, w, h, r = 4) {
  if (w <= 0) return "";
  const rr = Math.min(r, w, h / 2);
  return `M${x},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h - rr}Q${x + w},${y + h} ${x + w - rr},${y + h}H${x}Z`;
}

/** Vertical column: square at the baseline (bottom), 4px rounded top. */
function vbarPath(x, yTop, w, base, r = 4) {
  const h = base - yTop;
  if (h <= 0) return "";
  const rr = Math.min(r, h, w / 2);
  return `M${x},${base}V${yTop + rr}Q${x},${yTop} ${x + rr},${yTop}H${x + w - rr}Q${x + w},${yTop} ${x + w},${yTop + rr}V${base}Z`;
}

// ---------- tooltip ----------
function makeTooltip(container) {
  let tip = container.querySelector(".tooltip");
  if (!tip) {
    tip = document.createElement("div");
    tip.className = "tooltip";
    tip.hidden = true;
    tip.setAttribute("role", "status");
    container.appendChild(tip);
  }
  return {
    show(title, rows, x, y) {
      tip.replaceChildren();
      const t = document.createElement("div");
      t.className = "t-title";
      t.textContent = title;
      tip.appendChild(t);
      rows.forEach((r) => {
        const row = document.createElement("div");
        row.className = "t-row";
        const name = document.createElement("span");
        if (r.color) {
          const key = document.createElement("span");
          key.className = "key-line";
          key.style.background = r.color;
          name.appendChild(key);
        }
        name.appendChild(document.createTextNode(r.label));
        const val = document.createElement("span");
        val.className = "t-val";
        val.textContent = r.value;
        row.append(name, val);
        tip.appendChild(row);
      });
      tip.hidden = false;
      const cw = container.clientWidth;
      const tw = tip.offsetWidth;
      const left = Math.max(0, Math.min(cw - tw, x + 12));
      tip.style.left = `${left}px`;
      tip.style.top = `${Math.max(0, y - tip.offsetHeight - 8)}px`;
    },
    hide() { tip.hidden = true; },
  };
}

function bindHover(target, tooltip, fn) {
  const show = (ev) => {
    const box = target.ownerSVGElement.getBoundingClientRect();
    const own = target.getBoundingClientRect();
    const x = ev && ev.clientX !== undefined ? ev.clientX - box.left : own.left - box.left + own.width / 2;
    const y = ev && ev.clientY !== undefined ? ev.clientY - box.top : own.top - box.top;
    fn(x, y);
  };
  target.addEventListener("pointermove", show);
  target.addEventListener("pointerenter", show);
  target.addEventListener("focus", () => show(null));
  target.addEventListener("pointerleave", () => tooltip.hide());
  target.addEventListener("blur", () => tooltip.hide());
}

// ---------- charts ----------
function drawAttribution(container) {
  const r = state.results.attribution;
  const m = r.methods[state.method];
  const channels = Object.keys(CHANNEL_LABELS);
  const width = container.clientWidth;
  if (!width) return;
  const narrow = width < 520;
  const labelW = narrow ? 76 : 120;
  const rightPad = 52;
  const rowH = 40;
  const barH = 12;
  const top = 8;
  const height = top + channels.length * rowH + 26;
  const max = Math.max(...channels.map((c) => Math.max(m.share[c], r.truth[c].share)));
  const ticks = niceTicks(max, narrow ? 3 : 5);
  const xMax = ticks[ticks.length - 1];
  const plotW = width - labelW - rightPad;
  const x = (v) => labelW + (v / xMax) * plotW;

  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `Credit share by channel, ${m.label} vs planted truth` });
  const gridG = svgEl("g", {}, svg);
  const base = top + channels.length * rowH;
  ticks.forEach((t) => {
    svgEl("line", { x1: x(t), x2: x(t), y1: top - 4, y2: base, class: t === 0 ? "axis-line" : "grid-line" }, gridG);
    svgText(gridG, x(t), base + 18, fmtPct(t, 0), { "text-anchor": "middle" });
  });
  const tooltip = makeTooltip(container);
  channels.forEach((c, i) => {
    const y0 = top + i * rowH + (rowH - (2 * barH + 2)) / 2;
    const g = svgEl("g", {}, svg);
    svgText(g, labelW - 10, y0 + barH + 5, (narrow ? SHORT_LABELS : CHANNEL_LABELS)[c], { "text-anchor": "end", class: "strong" });
    svgEl("path", { d: hbarPath(x(0), y0, x(m.share[c]) - x(0), barH), fill: COLOR.series, class: "mark" }, g);
    svgEl("path", { d: hbarPath(x(0), y0 + barH + 2, x(r.truth[c].share) - x(0), barH), fill: COLOR.truth, class: "mark" }, g);
    svgText(g, x(m.share[c]) + 6, y0 + barH - 2, fmtPct(m.share[c]));
    svgText(g, x(r.truth[c].share) + 6, y0 + 2 * barH, fmtPct(r.truth[c].share));
    const diff = 100 * (m.share[c] - r.truth[c].share);
    const hit = svgEl("rect", { x: 0, y: top + i * rowH, width, height: rowH, class: "hit", tabindex: 0,
      "aria-label": `${CHANNEL_LABELS[c]}: ${m.label} ${fmtPct(m.share[c])}, planted ${fmtPct(r.truth[c].share)}` }, g);
    bindHover(hit, tooltip, (px, py) => tooltip.show(CHANNEL_LABELS[c], [
      { label: m.label.split(" (")[0], value: fmtPct(m.share[c]), color: COLOR.series },
      { label: "Planted truth", value: fmtPct(r.truth[c].share), color: COLOR.truth },
      { label: "Difference", value: `${signed(diff)} pp` },
    ], px, py));
  });
  container.querySelector("svg")?.remove();
  container.prepend(svg);
}

function drawCi(container) {
  const e = state.results.experiment;
  const width = container.clientWidth;
  if (!width) return;
  const height = 120;
  const padL = 16;
  const padR = 16;
  const [lo, hi] = e.ci95_pp;
  const minV = Math.floor(Math.min(-0.5, lo) - 0.5);
  const maxV = Math.ceil(Math.max(hi, e.true_lift_pp) + 0.5);
  const x = (v) => padL + ((v - minV) / (maxV - minV)) * (width - padL - padR);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `Lift ${signedPp(e.lift_pp)}, 95% interval ${signedPp(lo)} to ${signedPp(hi)}, planted ${signedPp(e.true_lift_pp)}` });
  const axisY = 92;
  for (let v = minV; v <= maxV; v += 1) {
    svgEl("line", { x1: x(v), x2: x(v), y1: 26, y2: axisY, class: v === 0 ? "axis-line" : "grid-line" }, svg);
    svgText(svg, x(v), axisY + 18, v === 0 ? "0" : `${v > 0 ? "+" : "\u2212"}${Math.abs(v)} pp`, { "text-anchor": "middle" });
  }
  // planted truth reference
  svgEl("line", { x1: x(e.true_lift_pp), x2: x(e.true_lift_pp), y1: 14, y2: axisY, class: "ref" }, svg);
  const tAnchor = x(e.true_lift_pp) > width - 120 ? "end" : "start";
  svgText(svg, x(e.true_lift_pp) + (tAnchor === "start" ? 6 : -6), 22, `Planted ${signedPp(e.true_lift_pp)}`, { "text-anchor": tAnchor, class: "halo" });
  const cy = 60;
  svgEl("line", { x1: x(lo), x2: x(hi), y1: cy, y2: cy, stroke: COLOR.series, "stroke-width": 2, "stroke-linecap": "round" }, svg);
  [lo, hi].forEach((v) => svgEl("line", { x1: x(v), x2: x(v), y1: cy - 7, y2: cy + 7, stroke: COLOR.series, "stroke-width": 2, "stroke-linecap": "round" }, svg));
  svgEl("circle", { cx: x(e.lift_pp), cy, r: 6, fill: COLOR.series, stroke: COLOR.surface, "stroke-width": 2 }, svg);
  svgText(svg, x(e.lift_pp), cy + 24, `Observed ${signedPp(e.lift_pp)}`, { "text-anchor": "middle", class: "strong halo" });
  const tooltip = makeTooltip(container);
  const hit = svgEl("rect", { x: x(lo) - 8, y: cy - 14, width: x(hi) - x(lo) + 16, height: 28, class: "hit", tabindex: 0,
    "aria-label": "Observed lift and interval" }, svg);
  bindHover(hit, tooltip, (px, py) => tooltip.show("Sequence B minus A", [
    { label: "Observed lift", value: signedPp(e.lift_pp), color: COLOR.series },
    { label: "95% interval", value: `${signedPp(lo)} to ${signedPp(hi)}` },
    { label: "Planted lift", value: signedPp(e.true_lift_pp) },
    { label: "p-value", value: e.p_value.toFixed(4) },
  ], px, py));
  container.querySelector("svg")?.remove();
  container.prepend(svg);
}

function drawPeeking(container) {
  const sim = state.results.experiment.aa_simulation;
  const width = container.clientWidth;
  if (!width) return;
  const narrow = width < 520;
  const height = narrow ? 220 : 260;
  const padL = 40;
  const padR = narrow ? 48 : 92;
  const padT = 12;
  const padB = 28;
  const days = sim.curve.day;
  const daily = sim.curve.daily;
  const weekly = sim.curve.weekly;
  const ticks = niceTicks(Math.max(...daily, 0.05), 4);
  const yMax = ticks[ticks.length - 1];
  const x = (d) => padL + ((d - 1) / (days.length - 1)) * (width - padL - padR);
  const y = (v) => padT + (1 - v / yMax) * (height - padT - padB);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `Cumulative false-positive rate by day. Daily peeking ends at ${fmtPct(sim.fpr_daily_peeking)}, weekly at ${fmtPct(sim.fpr_weekly_peeking)}, looking once gives ${fmtPct(sim.fpr_fixed_horizon)}.` });
  ticks.forEach((t) => {
    svgEl("line", { x1: padL, x2: width - padR, y1: y(t), y2: y(t), class: t === 0 ? "axis-line" : "grid-line" }, svg);
    svgText(svg, padL - 8, y(t) + 4, fmtPct(t, 0), { "text-anchor": "end" });
  });
  const step = narrow ? 42 : 21;
  for (let d = step; d <= days.length; d += step) {
    svgText(svg, x(d), height - 8, `Day ${d}`, { "text-anchor": "middle" });
  }
  svgEl("line", { x1: padL, x2: width - padR, y1: y(0.05), y2: y(0.05), class: "ref" }, svg);
  svgText(svg, width - padR + 6, y(0.05) + 4, "5%");
  const path = (vals) => vals.map((v, i) => `${i ? "L" : "M"}${x(days[i]).toFixed(2)},${y(v).toFixed(2)}`).join("");
  svgEl("path", { d: path(weekly), fill: "none", stroke: COLOR.truth, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
  svgEl("path", { d: path(daily), fill: "none", stroke: COLOR.series, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
  const last = days.length - 1;
  svgText(svg, width - padR + 6, y(daily[last]) + 4, `${fmtPct(daily[last])}${narrow ? "" : " daily"}`, { class: "strong" });
  svgText(svg, width - padR + 6, y(weekly[last]) + 4, `${fmtPct(weekly[last])}${narrow ? "" : " weekly"}`);

  const cross = svgEl("line", { y1: padT, y2: height - padB, class: "crosshair", visibility: "hidden" }, svg);
  const dotD = svgEl("circle", { r: 4, fill: COLOR.series, stroke: COLOR.surface, "stroke-width": 2, visibility: "hidden" }, svg);
  const dotW = svgEl("circle", { r: 4, fill: COLOR.truth, stroke: COLOR.surface, "stroke-width": 2, visibility: "hidden" }, svg);
  const tooltip = makeTooltip(container);
  const overlay = svgEl("rect", { x: padL, y: padT, width: width - padL - padR, height: height - padT - padB, class: "hit", tabindex: 0,
    "aria-label": "False-positive curve. Use the left and right arrow keys to move between days." }, svg);
  let idx = last;
  const showAt = (i) => {
    idx = Math.max(0, Math.min(last, i));
    const cx = x(days[idx]);
    [cross].forEach((l) => { l.setAttribute("x1", cx); l.setAttribute("x2", cx); l.setAttribute("visibility", "visible"); });
    dotD.setAttribute("cx", cx); dotD.setAttribute("cy", y(daily[idx])); dotD.setAttribute("visibility", "visible");
    dotW.setAttribute("cx", cx); dotW.setAttribute("cy", y(weekly[idx])); dotW.setAttribute("visibility", "visible");
    tooltip.show(`Day ${days[idx]}`, [
      { label: "Daily peeking", value: fmtPct(daily[idx]), color: COLOR.series },
      { label: "Weekly peeking", value: fmtPct(weekly[idx]), color: COLOR.truth },
    ], cx, y(daily[idx]));
  };
  const hideAll = () => {
    [cross, dotD, dotW].forEach((n) => n.setAttribute("visibility", "hidden"));
    tooltip.hide();
  };
  overlay.addEventListener("pointermove", (ev) => {
    const box = svg.getBoundingClientRect();
    const px = ((ev.clientX - box.left) / box.width) * width;
    showAt(Math.round(((px - padL) / (width - padL - padR)) * last));
  });
  overlay.addEventListener("pointerleave", hideAll);
  overlay.addEventListener("focus", () => showAt(idx));
  overlay.addEventListener("blur", hideAll);
  overlay.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") {
      ev.preventDefault();
      showAt(idx + (ev.key === "ArrowRight" ? 1 : -1) * (ev.shiftKey ? 7 : 1));
    }
  });
  container.querySelector("svg")?.remove();
  container.prepend(svg);
}

function drawDeciles(container) {
  const s = state.results.lead_score;
  const cal = s.calibration;
  const width = container.clientWidth;
  if (!width) return;
  const height = 240;
  const padL = 40;
  const padR = 76;
  const padT = 16;
  const padB = 28;
  const max = Math.max(...cal.map((d) => Math.max(d.observed_rate, d.mean_predicted)));
  const ticks = niceTicks(max, 4);
  const yMax = ticks[ticks.length - 1];
  const band = (width - padL - padR) / cal.length;
  const barW = Math.min(24, band * 0.6);
  const y = (v) => padT + (1 - v / yMax) * (height - padT - padB);
  const base = y(0);
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `Observed and predicted opportunity rate by score decile. Top decile observed ${fmtPct(cal[0].observed_rate)} vs base rate ${fmtPct(s.test_base_rate)}.` });
  ticks.forEach((t) => {
    svgEl("line", { x1: padL, x2: width - padR, y1: y(t), y2: y(t), class: t === 0 ? "axis-line" : "grid-line" }, svg);
    svgText(svg, padL - 8, y(t) + 4, fmtPct(t, 0), { "text-anchor": "end" });
  });
  const tooltip = makeTooltip(container);
  cal.forEach((d, i) => {
    const cx = padL + band * i + band / 2;
    const g = svgEl("g", {}, svg);
    svgEl("path", { d: vbarPath(cx - barW / 2, y(d.observed_rate), barW, base), fill: COLOR.series, class: "mark" }, g);
    svgEl("circle", { cx, cy: y(d.mean_predicted), r: 4, fill: COLOR.truth, stroke: COLOR.surface, "stroke-width": 2 }, g);
    svgText(g, cx, height - 8, String(d.decile), { "text-anchor": "middle" });
    const hit = svgEl("rect", { x: cx - band / 2, y: padT, width: band, height: base - padT, class: "hit", tabindex: 0,
      "aria-label": `Decile ${d.decile}: observed ${fmtPct(d.observed_rate)}, predicted ${fmtPct(d.mean_predicted)}` }, g);
    bindHover(hit, tooltip, (px, py) => tooltip.show(`Decile ${d.decile} (${d.n} accounts)`, [
      { label: "Observed", value: fmtPct(d.observed_rate), color: COLOR.series },
      { label: "Mean predicted", value: fmtPct(d.mean_predicted), color: COLOR.truth },
      { label: "Lift vs base", value: `${(d.observed_rate / s.test_base_rate).toFixed(2)}x` },
    ], px, py));
  });
  svgEl("line", { x1: padL, x2: width - padR, y1: y(s.test_base_rate), y2: y(s.test_base_rate), class: "ref" }, svg);
  svgText(svg, width - padR + 6, y(s.test_base_rate) + 4, `Base ${fmtPct(s.test_base_rate)}`);
  container.querySelector("svg")?.remove();
  container.prepend(svg);
}

// ---------- views ----------
function renderAttribution() {
  const r = state.results.attribution;
  const rob = r.robustness;
  const m = r.methods[state.method];
  const channels = Object.keys(CHANNEL_LABELS);
  const rank = r.ranking_by_mae.indexOf(state.method) + 1;
  $("legend-method").textContent = m.label;
  $("attr-summary").textContent = `Error ${m.mae_pp.toFixed(1)} pp on seed ${state.results.dataset.seed} (rank ${rank} of ${r.ranking_by_mae.length}). `
    + `Mean over seeds ${rob.seeds[0]} to ${rob.seeds[rob.seeds.length - 1]}: ${rob.mean_mae_pp[state.method].toFixed(1)} pp.`;
  let worst = channels[0];
  channels.forEach((c) => {
    if (Math.abs(m.share[c] - r.truth[c].share) > Math.abs(m.share[worst] - r.truth[worst].share)) worst = c;
  });
  const over = m.share[worst] > r.truth[worst].share;
  $("attr-callout").textContent = `Largest miss for this method: ${CHANNEL_LABELS[worst]} gets ${fmtPct(m.share[worst])} of the credit; `
    + `its planted incremental share is ${fmtPct(r.truth[worst].share)} (${over ? "over" : "under"}-credited by ${Math.abs(100 * (m.share[worst] - r.truth[worst].share)).toFixed(1)} pp).`;
  fillTable($("attr-share-table"),
    [{ label: "Channel" }, { label: "Method share", num: true }, { label: "Planted share", num: true }, { label: "Difference (pp)", num: true }],
    channels.map((c) => [CHANNEL_LABELS[c], fmtPct(m.share[c]), fmtPct(r.truth[c].share), signed(100 * (m.share[c] - r.truth[c].share))]));
  fillTable($("method-table"),
    [{ label: "Method" }, { label: `Seed ${state.results.dataset.seed}`, num: true }, { label: `Mean, seeds ${rob.seeds[0]}-${rob.seeds[rob.seeds.length - 1]}`, num: true }],
    r.ranking_by_mae.map((k) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "row-button";
      b.textContent = r.methods[k].label;
      b.setAttribute("aria-pressed", String(k === state.method));
      b.addEventListener("click", (ev) => { ev.stopPropagation(); selectMethod(k); });
      return [b, r.methods[k].mae_pp.toFixed(1), rob.mean_mae_pp[k].toFixed(1)];
    }),
    { rowHook: (tr, i) => {
      const k = r.ranking_by_mae[i];
      tr.classList.add("clickable");
      if (k === state.method) tr.classList.add("selected");
      tr.addEventListener("click", () => selectMethod(k));
    } });
  drawAttribution($("attr-chart"));
}

function renderIncrementalTable() {
  const r = state.results.attribution;
  const inc = r.methods.incremental;
  const channels = Object.keys(CHANNEL_LABELS);
  fillTable($("inc-table"),
    [{ label: "Channel" }, { label: "Estimate", num: true }, { label: "95% interval", num: true }, { label: "Planted", num: true }],
    channels.map((c) => [CHANNEL_LABELS[c], inc.credited_opps[c].toFixed(1),
      `${signed(inc.ci95[c][0])} to ${signed(inc.ci95[c][1])}`, r.truth[c].incremental_opps.toFixed(1)]));
  const zero = channels.filter((c) => inc.ci95[c][0] <= 0 && inc.ci95[c][1] >= 0).map((c) => CHANNEL_LABELS[c]);
  const list = zero.length > 1 ? `${zero.slice(0, -1).join(", ")} and ${zero[zero.length - 1]}` : zero.join("");
  $("inc-note").textContent = `The planted value sits inside the interval for ${inc.truth_inside_ci95} of ${channels.length} channels. `
    + (zero.length ? `Intervals for ${list} include zero: with ${fmtInt(state.results.dataset.rows.accounts)} accounts those effects cannot be told apart from noise.` : "");
}

function selectMethod(k) {
  state.method = k;
  $("method-select").value = k;
  renderAttribution();
}

function renderExperiment() {
  const e = state.results.experiment;
  const stats = [
    { label: "Reply rate, sequence A", value: fmtPct(e.rate_a, 2), note: `${fmtInt(e.arms.A.replies)} of ${fmtInt(e.arms.A.n)} contacts` },
    { label: "Reply rate, sequence B", value: fmtPct(e.rate_b, 2), note: `${fmtInt(e.arms.B.replies)} of ${fmtInt(e.arms.B.n)} contacts` },
    { label: "Lift, B minus A", value: signedPp(e.lift_pp), note: `95% CI ${signedPp(e.ci95_pp[0])} to ${signedPp(e.ci95_pp[1])}` },
    { label: "p-value", value: e.p_value.toFixed(4), note: `z = ${e.z.toFixed(2)}` },
  ];
  $("ab-stats").replaceChildren(...stats.map((s) => {
    const d = document.createElement("div");
    d.className = "stat";
    const l = document.createElement("div"); l.className = "label"; l.textContent = s.label;
    const v = document.createElement("div"); v.className = "value"; v.textContent = s.value;
    const n = document.createElement("div"); n.className = "note"; n.textContent = s.note;
    d.append(l, v, n);
    return d;
  }));
  $("ab-summary").textContent = `${e.outcome[0].toUpperCase()}${e.outcome.slice(1)}. Randomised by contact. `
    + `The planted lift of ${signedPp(e.true_lift_pp)} is ${e.true_lift_inside_ci ? "inside" : "outside"} the interval.`;
  const plan = e.power_plan;
  fillTable($("ab-table"), [{ label: "Check" }, { label: "Value", num: true }], [
    ["Planned contacts per arm", fmtInt(plan.required_per_arm)],
    ["Smallest arm reached", fmtInt(plan.actual_min_arm)],
    ["Significant at 0.05", e.significant_at_0_05 ? "Yes" : "No"],
    ["Sample ratio check, p", e.srm_p_value.toFixed(3)],
    ["Planted lift inside CI", e.true_lift_inside_ci ? "Yes" : "No"],
  ]);
  $("ab-callout").textContent = `Planned for ${(100 * plan.baseline).toFixed(0)}% baseline and a ${plan.mde_pp.toFixed(1)} pp lift at 80% power. `
    + `${plan.adequately_powered ? "Both arms passed the plan, so" : "An arm fell short of the plan, so"} `
    + `${e.significant_at_0_05 && e.true_lift_inside_ci ? "the test recovers the planted effect." : "read the result with care."}`;
  const sim = e.aa_simulation;
  $("peek-summary").textContent = `Looking once on day ${sim.days}: ${fmtPct(sim.fpr_fixed_horizon)} false positives. `
    + `Peeking weekly: ${fmtPct(sim.fpr_weekly_peeking)}. Daily: ${fmtPct(sim.fpr_daily_peeking)}. `
    + `Simulated at ${fmtPct(sim.rate)} reply rate and about ${Math.round(sim.daily_per_arm)} contacts per arm per day, the real test's pace.`;
  const rows = [];
  for (let i = 6; i < sim.curve.day.length; i += 7) rows.push(i);
  if (rows[rows.length - 1] !== sim.curve.day.length - 1) rows.push(sim.curve.day.length - 1);
  fillTable($("peek-table"), [{ label: "Day" }, { label: "Daily peeking", num: true }, { label: "Weekly peeking", num: true }],
    rows.map((i) => [String(sim.curve.day[i]), fmtPct(sim.curve.daily[i]), fmtPct(sim.curve.weekly[i])]));
  drawCi($("ci-chart"));
  drawPeeking($("peek-chart"));
  updateCalculator();
}

function updateCalculator() {
  const e = state.results.experiment;
  const base = parseFloat($("calc-base").value) / 100;
  const mde = parseFloat($("calc-mde").value) / 100;
  const alpha = parseFloat($("calc-alpha").value);
  const power = parseFloat($("calc-power").value);
  const n = Number.isFinite(base) && Number.isFinite(mde) ? sampleSizePerArm(base, mde, alpha, power) : null;
  const pace = (e.arms.A.n + e.arms.B.n) / e.enrolment_days;
  if (n === null) {
    $("calc-n").textContent = "-";
    $("calc-total").textContent = "-";
    $("calc-days").textContent = "-";
    $("calc-note").textContent = "Enter a baseline above 0% and a lift that keeps the variant rate below 100%.";
    return;
  }
  $("calc-n").textContent = fmtInt(n);
  $("calc-total").textContent = fmtInt(2 * n);
  $("calc-days").textContent = fmtInt(Math.ceil((2 * n) / pace));
  $("calc-note").textContent = `Pace: about ${Math.round(pace)} contacts enrolled per day across both arms, as in this dataset. Decide the sample size before the test starts and look once.`;
}

function renderScore() {
  const s = state.results.lead_score;
  $("score-split").textContent = `${fmtInt(s.split.train_accounts)} training and ${fmtInt(s.split.test_accounts)} test accounts, split by account with a fixed seed before any model was fitted. `
    + `${s.split.test_positives} test accounts opened an opportunity (base rate ${fmtPct(s.test_base_rate)}).`;
  fillTable($("model-table"),
    [{ label: "Model" }, { label: "AUC", num: true }, { label: "Top-decile rate", num: true }, { label: "Top-decile lift", num: true }],
    Object.values(s.models).map((m) => [m.label, m.auc.toFixed(3), fmtPct(m.top_decile_rate), `${m.top_decile_lift.toFixed(2)}x`]));
  fillTable($("decile-table"),
    [{ label: "Decile" }, { label: "Accounts", num: true }, { label: "Observed", num: true }, { label: "Predicted", num: true }],
    s.calibration.map((d) => [String(d.decile), String(d.n), fmtPct(d.observed_rate), fmtPct(d.mean_predicted)]));
  const outside = s.coefficients.filter((c) => !c.planted_inside_ci);
  $("coef-summary").textContent = `${s.planted_inside_ci} of ${s.coefficients.length} planted coefficients fall inside the learned 95% interval`
    + (outside.length ? `; ${outside.map((c) => FEATURE_LABELS[c.feature] || c.feature).join(", ")} ${outside.length === 1 ? "does" : "do"} not.` : ".")
    + ` Log-odds scale, trained on ${fmtInt(s.split.train_accounts)} accounts.`;
  fillTable($("coef-table"),
    [{ label: "Feature" }, { label: "Planted", num: true }, { label: "Learned", num: true }, { label: "95% interval", num: true }, { label: "Planted inside", num: true }],
    s.coefficients.map((c) => [FEATURE_LABELS[c.feature] || c.feature, c.planted.toFixed(2), c.learned.toFixed(2),
      `${signed(c.ci95[0], 2)} to ${signed(c.ci95[1], 2)}`, c.planted_inside_ci ? "Yes" : "No"]),
    { cellClass: (i, j) => (j === 4 && !s.coefficients[i].planted_inside_ci ? "flag" : null) });
  drawDeciles($("decile-chart"));
  const scores = state.scores.score;
  const slider = $("thr");
  slider.max = String(Math.ceil(Math.max(...scores) * 100) / 100);
  if (state.threshold === null) {
    const k = Math.max(0, Math.round(scores.length * 0.1) - 1);
    state.threshold = Math.round(scores[k] * 200) / 200;   // snap the top-decile cut to the slider step
  }
  slider.value = String(state.threshold);
  updateThreshold();
}

function updateThreshold() {
  const t = parseFloat($("thr").value);
  state.threshold = t;
  const st = thresholdStats(state.scores.score, state.scores.label, t);
  $("thr-value").textContent = t.toFixed(3);
  $("thr").setAttribute("aria-valuetext", `${t.toFixed(3)}: ${st.flagged} accounts flagged`);
  $("thr-flagged").textContent = `${fmtInt(st.flagged)}`;
  $("thr-precision").textContent = fmtPct(st.precision);
  $("thr-recall").textContent = fmtPct(st.recall);
  $("thr-note").textContent = `${fmtPct(st.flagged / st.total)} of ${fmtInt(st.total)} held-out accounts flagged; `
    + `${st.truePositives} of ${st.positives} that opened an opportunity are caught. Base rate ${fmtPct(state.results.lead_score.test_base_rate)}.`;
}

// ---------- tabs ----------
const TABS = { attribution: "tab-attribution", experiment: "tab-experiment", score: "tab-score" };
const RENDER = { attribution: renderAttribution, experiment: renderExperiment, score: renderScore };

function showTab(name, focus = false) {
  if (!TABS[name]) name = "attribution";
  Object.entries(TABS).forEach(([k, id]) => {
    const tab = $(id);
    const on = k === name;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    $(tab.getAttribute("aria-controls")).hidden = !on;
    if (on && focus) tab.focus();
  });
  if (state.results) RENDER[name]();
  if (location.hash.slice(1) !== name) history.replaceState(null, "", `#${name}`);
}

function bindTabs() {
  const names = Object.keys(TABS);
  names.forEach((k, i) => {
    const tab = $(TABS[k]);
    tab.addEventListener("click", () => showTab(k));
    tab.addEventListener("keydown", (ev) => {
      let j = null;
      if (ev.key === "ArrowRight") j = (i + 1) % names.length;
      if (ev.key === "ArrowLeft") j = (i - 1 + names.length) % names.length;
      if (ev.key === "Home") j = 0;
      if (ev.key === "End") j = names.length - 1;
      if (j !== null) { ev.preventDefault(); showTab(names[j], true); }
    });
  });
  window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));
}

function observeCharts() {
  const draw = { "attr-chart": drawAttribution, "ci-chart": drawCi, "peek-chart": drawPeeking, "decile-chart": drawDeciles };
  const widths = new Map();
  const ro = new ResizeObserver((entries) => {
    entries.forEach((en) => {
      const w = Math.round(en.contentRect.width);
      if (w > 0 && widths.get(en.target.id) !== w && state.results) {
        widths.set(en.target.id, w);
        draw[en.target.id](en.target);
      }
    });
  });
  Object.keys(draw).forEach((id) => ro.observe($(id)));
}

async function init() {
  bindTabs();
  try {
    const [results, scores, meta] = await Promise.all(
      ["data/results.json", "data/heldout_scores.json", "data/meta.json"].map((p) => fetch(p).then((res) => {
        if (!res.ok) throw new Error(`${p}: HTTP ${res.status}`);
        return res.json();
      })));
    Object.assign(state, { results, scores, meta });
  } catch (err) {
    const box = $("load-error");
    box.hidden = false;
    box.textContent = `Could not load the precomputed data (${err.message}). Serve the docs/ folder over HTTP, for example: python -m http.server -d docs`;
    return;
  }
  const select = $("method-select");
  state.results.attribution.ranking_by_mae.forEach((k) => {
    const o = document.createElement("option");
    o.value = k;
    o.textContent = state.results.attribution.methods[k].label;
    select.appendChild(o);
  });
  select.value = state.method;
  select.addEventListener("change", () => selectMethod(select.value));
  ["calc-base", "calc-mde", "calc-alpha", "calc-power"].forEach((id) => $(id).addEventListener("input", updateCalculator));
  $("calc").addEventListener("submit", (ev) => ev.preventDefault());
  $("thr").addEventListener("input", updateThreshold);
  $("snapshot").textContent = `Data: snapshot from ${state.meta.snapshot_date}, seed ${state.meta.seed}. Simulated accounts, touches and opportunities; no real companies or people.`;
  renderIncrementalTable();
  observeCharts();
  showTab(location.hash.slice(1) || "attribution");
}

init();
