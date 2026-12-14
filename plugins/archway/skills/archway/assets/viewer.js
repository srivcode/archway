/* archway — live architecture viewer.
 * Reads the model JSON embedded in the page and renders an interactive, animated map:
 * HLA ↔ LLD drill-down, overlays, journeys playback, failure simulation, delta compare,
 * detail panels, search, zoom/pan, deep links, SVG export and live reload.
 * Layout: ELK (layered, orthogonal) when loaded, otherwise a built-in column layout. */
(() => {
"use strict";
const DATA = JSON.parse(document.getElementById("model-data").textContent);
const NS = "http://www.w3.org/2000/svg";
const $ = (s, r = document) => r.querySelector(s);

// ---------- palettes ----------
const dict = o => Object.assign(Object.create(null), o);
const LAYER = dict({agent:"#7c3aed", cloud:"#0891b2", backend:"#2563eb", frontend:"#ea580c", data:"#16a34a", platform:"#64748b", actor:"#0f766e"});
const TRUST = ["#dc2626", "#d97706", "#2563eb", "#16a34a"];
const RISK = dict({high:"#dc2626", medium:"#d97706", low:"#16a34a", none:"#94a3b8"});
const CLASSIF = dict({public:"#94a3b8", internal:"#0891b2", confidential:"#d97706", restricted:"#dc2626"});
const STATUS = dict({new:"#16a34a", changed:"#d97706", removed:"#dc2626", existing:"#64748b", unverified:"#94a3b8"});
const OWNER_PAL = ["#2563eb","#7c3aed","#ea580c","#0891b2","#16a34a","#db2777","#ca8a04","#4f46e5","#0d9488","#9333ea"];
const RANK = dict({high:3, medium:2, low:1});

// ---------- indexes ----------
// null-prototype maps: ids such as "constructor" or "__proto__" in a model must not hit Object.prototype
const zones = dict(Object.fromEntries((DATA.zones || []).map(z => [z.id, z])));
const comps = dict(Object.fromEntries((DATA.components || []).map(c => [c.id, c])));
const actors = dict(Object.fromEntries((DATA.actors || []).map(a => [a.id, {...a, _actor:true, kind:"actor", layer:"actor"}])));
// a parent cycle (a -> b -> a) would hide every node in it: break it at the node that closes the loop
for (const c of Object.values(comps)) {
  const seen = new Set([c.id]); let p = c.parent;
  while (p && comps[p]) { if (seen.has(p)) { delete c.parent; break; } seen.add(p); p = comps[p].parent; }
}
const nodes = dict({...actors, ...comps});
const kids = dict({});
for (const c of DATA.components || []) if (c.parent && comps[c.parent]) (kids[c.parent] ||= []).push(c.id);
const flows = DATA.flows || [];
const flowById = Object.fromEntries(flows.map(f => [f.id, f]));
const threats = DATA.threats || [];
const decisions = DATA.decisions || [];
const tests = DATA.tests || [];
const issues = [...(DATA.report?.errors || []), ...(DATA.report?.warns || [])];
const owners = [...new Set(Object.values(nodes).map(n => n.owner).filter(Boolean))];
const layersPresent = [...new Set(Object.values(comps).map(c => c.layer).filter(Boolean))];

const descendants = (id, seen = new Set()) => (kids[id] || []).filter(k => !seen.has(k) && seen.add(k))
  .flatMap(k => [k, ...descendants(k, seen)]);
const ancestors = id => { const out = []; let p = comps[id]?.parent; while (p && comps[p] && !out.includes(p)) { out.push(p); p = comps[p].parent; } return out; };
const threatsOn = (id, deep = true) => threats.filter(t => t.target === id || (deep && descendants(id).includes(t.target)));
const maxRisk = list => list.reduce((m, t) => (RANK[(t.residual || "").toLowerCase()] || 0) > (RANK[m] || 0) ? (t.residual || "").toLowerCase() : m, "none");
const zoneOf = id => nodes[id]?.zone;
const crosses = f => zoneOf(f.from) && zoneOf(f.to) && zoneOf(f.from) !== zoneOf(f.to);
const weak = v => !v || ["none", "n/a", ""].includes(String(v).trim().toLowerCase());

// ---------- state ----------
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
// past these sizes ELK takes seconds and animated particles cost more than they explain
const BIG = {nodes: 90, edges: 150};
const state = {
  level: "hla", expanded: new Set(), overlay: "layer", layers: new Set([...layersPresent, "actor"]),
  delta: "delta", labels: false, animate: !REDUCED,
  sel: null, failMode: false, failed: new Set(), scenario: null, query: "", theme: null,
  view: {x: 40, y: 40, k: 1}, panel: !matchMedia("(max-width: 700px)").matches,
};
const SKEY = "archway:" + (DATA.meta?.name || "model");
let restored = false, bigNoticed = false;
try { const s = JSON.parse(sessionStorage.getItem(SKEY) || "null"); if (s) {
  Object.assign(state, s, {expanded: new Set(s.expanded), layers: new Set(s.layers), failed: new Set(s.failed), scenario: null});
  restored = true;
} } catch (e) { /* storage unavailable */ }
const save = () => { try { sessionStorage.setItem(SKEY, JSON.stringify({...state, expanded:[...state.expanded], layers:[...state.layers], failed:[...state.failed], scenario:null})); } catch (e) {} };

// ---------- theme ----------
function applyTheme() {
  const t = state.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = t;
}
applyTheme();
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
function hexToRgb(h) { h = h.replace("#", ""); if (h.length === 3) h = [...h].map(c => c + c).join(""); const n = parseInt(h, 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function tint(hex, a) {
  const s = css("--surface") || "#ffffff"; const b = s.startsWith("#") ? hexToRgb(s) : [255, 255, 255]; const c = hexToRgb(hex);
  return `rgb(${c.map((v, i) => Math.round(v * a + b[i] * (1 - a))).join(",")})`;
}

// ---------- visibility ----------
function deltaOk(n) {
  if (!DATA.hasBaseline) return true;
  if (state.delta === "before") return n.status !== "new";
  if (state.delta === "after") return n.status !== "removed";
  return true;
}
const flowDeltaOk = f => !DATA.hasBaseline || (state.delta === "before" ? !f._new : state.delta === "after" ? !f._removed : true);
const isExpanded = id => !!kids[id] && state.expanded.has(id);
function shown(id) {
  const n = nodes[id]; if (!n || !deltaOk(n)) return false;
  if (n._actor) return state.layers.has("actor");
  if (n.parent && comps[n.parent]) return shown(n.parent) && isExpanded(n.parent);
  return state.layers.has(n.layer);
}
function rep(id) { let c = id; while (c && !shown(c)) c = comps[c]?.parent; return c && shown(c) ? c : null; }

// ---------- text measuring ----------
const mctx = document.createElement("canvas").getContext("2d");
function tw(t, size, bold) { mctx.font = `${bold ? 620 : 400} ${size}px ${css("--font") || "sans-serif"}`; return mctx.measureText(String(t || "")).width; }
function fit(t, size, max, bold) { t = String(t || ""); if (tw(t, size, bold) <= max) return t; while (t.length > 1 && tw(t + "…", size, bold) > max) t = t.slice(0, -1); return t + "…"; }
function nodeSize(n) {
  if (n._actor) return {w: Math.max(132, tw(n.name, 13, true) + 58), h: 48};
  const w = Math.max(tw(n.name || n.id, 13, true) + 52, Math.min(tw(n.tech || n.kind, 11) + 36, 270));
  return {w: Math.min(Math.max(w, 150), 280), h: 60};
}

// ---------- graph build ----------
function buildGraph() {
  const edges = new Map();
  for (const f of flows) {
    if (!flowDeltaOk(f)) continue;
    const a = rep(f.from), b = rep(f.to);
    if (!a || !b || a === b || ancestors(b).includes(a) || ancestors(a).includes(b)) continue;
    const key = a + "→" + b;
    if (!edges.has(key)) edges.set(key, {key, id: "e" + edges.size, from: a, to: b, flows: []});
    edges.get(key).flows.push(f);
  }
  const elkNode = id => {
    const n = nodes[id], ch = (kids[id] || []).filter(shown);
    if (ch.length && isExpanded(id)) return {id, _compound: true, layoutOptions: {"elk.padding": "[top=44,left=16,bottom=16,right=16]"}, children: ch.map(elkNode)};
    const s = nodeSize(n); return {id, width: s.w, height: s.h};
  };
  const tops = Object.keys(nodes).filter(id => shown(id) && !(nodes[id].parent && comps[nodes[id].parent]));
  const byZone = {};
  for (const id of tops) (byZone[nodes[id].zone || "_none"] ||= []).push(id);
  const children = Object.entries(byZone)
    .sort((a, b) => (zones[a[0]]?.trust ?? 9) - (zones[b[0]]?.trust ?? 9))
    .map(([z, ids]) => z === "_none" ? ids.map(elkNode) : [{id: "zone:" + z, _zone: z, layoutOptions: {"elk.padding": "[top=36,left=16,bottom=16,right=16]"}, children: ids.map(elkNode)}]).flat();
  const elkEdges = [...edges.values()].map(e => {
    const label = e.flows.length > 1 ? `${e.flows[0].id} +${e.flows.length - 1}` : `${e.flows[0].id} ${e.flows[0].protocol || ""}`.trim();
    e.label = label;
    return {id: e.id, sources: [e.from], targets: [e.to]};
  });
  return {graph: {id: "root", layoutOptions: {
    "elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.hierarchyHandling": "INCLUDE_CHILDREN",
    "elk.edgeRouting": "ORTHOGONAL", "elk.json.edgeCoords": "ROOT", "elk.json.shapeCoords": "ROOT",
    "elk.layered.spacing.nodeNodeBetweenLayers": "54", "elk.spacing.nodeNode": "22", "elk.spacing.edgeNode": "16",
    "elk.spacing.edgeEdge": "9", "elk.layered.spacing.edgeNodeBetweenLayers": "16", "elk.spacing.edgeLabel": "4",
    "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES", "elk.padding": "[top=20,left=20,bottom=20,right=20]",
  }, children, edges: elkEdges}, edges};
}

// Fallback layout when ELK is unavailable: zones as columns by trust, nodes stacked.
function fallbackLayout(g) {
  const place = (n, x, y) => {
    n.x = x; n.y = y;
    if (n.children && n.children.length) {
      const top = n._zone ? 36 : 44; let cy = y + top, w = 0;
      for (const c of n.children) { place(c, x + 16, cy); cy += c.height + 22; w = Math.max(w, c.width); }
      n.width = w + 32; n.height = cy - y - 22 + 16;
    }
  };
  let x = 20, H = 0;
  for (const c of g.children) { place(c, x, 20); x += c.width + 90; H = Math.max(H, c.height); }
  const pos = {}; const walk = n => { pos[n.id] = n; (n.children || []).forEach(walk); }; g.children.forEach(walk);
  for (const e of g.edges) {
    const a = pos[e.sources[0]], b = pos[e.targets[0]];
    const ltr = a.x <= b.x;
    const s = {x: ltr ? a.x + a.width : a.x, y: a.y + a.height / 2}, t = {x: ltr ? b.x : b.x + b.width, y: b.y + b.height / 2};
    const mx = (s.x + t.x) / 2;
    e.sections = [{startPoint: s, bendPoints: [{x: mx, y: s.y}, {x: mx, y: t.y}], endPoint: t}];
  }
  g.width = x; g.height = H + 40; return g;
}

const countNodes = g => (g.children || []).reduce((n, c) => n + 1 + countNodes(c), 0);
async function layout(g) {
  const big = countNodes(g) > BIG.nodes || (g.edges || []).length > BIG.edges;
  if (big && !bigNoticed) {
    bigNoticed = true; state.animate = false; syncToolbar?.();
    note(`Large map (${countNodes(g)} boxes, ${(g.edges || []).length} links): motion is off and a fast layout is used. ` +
         "Hide layers or drill into one area for the full layout.");
  }
  if (typeof ELK !== "undefined" && !big) {
    try { return await new ELK().layout(g); } catch (e) { console.warn("ELK failed, using fallback layout", e); }
  }
  return fallbackLayout(g);
}

// ---------- svg helpers ----------
function el(tag, attrs, parent) { const e = document.createElementNS(NS, tag); for (const k in attrs || {}) if (attrs[k] != null) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; }
function rounded(pts, r = 9) {
  let d = `M${pts[0].x},${pts[0].y}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const p0 = pts[i - 1], p1 = pts[i], p2 = pts[i + 1];
    const d1 = Math.hypot(p1.x - p0.x, p1.y - p0.y) || 1, d2 = Math.hypot(p2.x - p1.x, p2.y - p1.y) || 1, rr = Math.min(r, d1 / 2, d2 / 2);
    d += ` L${p1.x + (p0.x - p1.x) * rr / d1},${p1.y + (p0.y - p1.y) * rr / d1} Q${p1.x},${p1.y} ${p1.x + (p2.x - p1.x) * rr / d2},${p1.y + (p2.y - p1.y) * rr / d2}`;
  }
  const l = pts[pts.length - 1]; return d + ` L${l.x},${l.y}`;
}
function shapePath(kind, w, h) {
  const r = 10;
  switch (kind) {
    case "datastore": case "vector-store": case "object-store": case "cache": {
      const e = 7; return `M0,${e} A${w / 2},${e} 0 0 1 ${w},${e} L${w},${h - e} A${w / 2},${e} 0 0 1 0,${h - e} Z M0,${e} A${w / 2},${e} 0 0 0 ${w},${e}`;
    }
    case "agent": { const c = 14; return `M${c},0 L${w - c},0 L${w},${h / 2} L${w - c},${h} L${c},${h} L0,${h / 2} Z`; }
    case "llm": case "actor": return `M${h / 2},0 L${w - h / 2},0 A${h / 2},${h / 2} 0 0 1 ${w - h / 2},${h} L${h / 2},${h} A${h / 2},${h / 2} 0 0 1 ${h / 2},0 Z`;
    case "tool": return `M12,0 L${w - r},0 Q${w},0 ${w},${r} L${w},${h - r} Q${w},${h} ${w - r},${h} L12,${h} L0,${h / 2} Z`;
    case "queue": case "stream": return `M8,0 L${w},0 L${w - 8},${h} L0,${h} Z`;
    default: return `M${r},0 L${w - r},0 Q${w},0 ${w},${r} L${w},${h - r} Q${w},${h} ${w - r},${h} L${r},${h} Q0,${h} 0,${h - r} L0,${r} Q0,0 ${r},0 Z`;
  }
}
function decorate(g, kind, w, h, color) {
  if (kind === "ui" || kind === "bff") { el("line", {x1: 0, y1: 12, x2: w, y2: 12, stroke: color, "stroke-opacity": .5}, g); [8, 15, 22].forEach(x => el("circle", {cx: x, cy: 6, r: 2, fill: color, "fill-opacity": .6}, g)); }
  if (kind === "gateway" || kind === "waf" || kind === "cdn" || kind === "mcp-server") { el("line", {x1: 8, y1: 0, x2: 8, y2: h, stroke: color, "stroke-opacity": .55}, g); el("line", {x1: w - 8, y1: 0, x2: w - 8, y2: h, stroke: color, "stroke-opacity": .55}, g); }
  if (kind === "queue" || kind === "stream") [0, 1, 2].forEach(i => el("line", {x1: w - 30 + i * 7, y1: 14, x2: w - 34 + i * 7, y2: h - 14, stroke: color, "stroke-opacity": .5}, g));
}

// ---------- colouring ----------
function nodeColor(n) {
  switch (state.overlay) {
    case "security": return TRUST[Math.max(0, Math.min(3, zones[n.zone]?.trust ?? 1))];
    case "risk": return n._actor ? LAYER.actor : RISK[maxRisk(threatsOn(n.id))];
    case "owner": return n._actor ? LAYER.actor : OWNER_PAL[owners.indexOf(n.owner) % OWNER_PAL.length] || "#64748b";
    case "data": return n._actor ? LAYER.actor : CLASSIF[(n.data_classification || "").toLowerCase()] || "#94a3b8";
    case "delta": return n._actor ? LAYER.actor : STATUS[n.status || "existing"] || "#64748b";
    default: return LAYER[n.layer] || "#64748b";
  }
}
function edgeColor(e) {
  const f = e.flows;
  if (state.failed.size && impact.failedAll.has(e.to)) return "#dc2626";
  switch (state.overlay) {
    case "security": {
      const cross = f.some(crosses); if (!cross) return "#94a3b8";
      return f.some(x => crosses(x) && (weak(x.auth) || weak(x.encryption))) ? "#dc2626" : "#16a34a";
    }
    case "data": { const best = f.reduce((m, x) => Math.max(m, ["public", "internal", "confidential", "restricted"].indexOf((x.data_classification || "internal").toLowerCase())), 0); return Object.values(CLASSIF)[best]; }
    case "delta": return f.some(x => x._removed) ? STATUS.removed : f.some(x => x._new) ? STATUS.new : "#94a3b8";
    case "risk": { const r = maxRisk(threats.filter(t => f.some(x => x.id === t.target))); return r === "none" ? "#94a3b8" : RISK[r]; }
    default: return css("--muted") || "#64748b";
  }
}

// ---------- failure impact ----------
let impact = {failedAll: new Set(), degraded: new Set(), buffering: new Set(), users: new Set()};
function computeImpact() {
  const failedAll = new Set([...state.failed].flatMap(id => [id, ...descendants(id)]));
  const degraded = new Set(), buffering = new Set();
  let changed = true;
  while (changed) {
    changed = false;
    for (const f of flows) {
      if (f._removed) continue;
      const hit = failedAll.has(f.to) || degraded.has(f.to);
      if (!hit || failedAll.has(f.from)) continue;
      if (f.sync === false) { if (failedAll.has(f.to) && !degraded.has(f.from)) buffering.add(f.from); continue; }
      if (!degraded.has(f.from)) { degraded.add(f.from); changed = true; }
    }
  }
  for (const id of [...failedAll, ...degraded]) for (const a of ancestors(id)) if (!failedAll.has(a)) degraded.add(a);
  for (const id of degraded) buffering.delete(id);
  const users = new Set([...degraded, ...failedAll].filter(id => actors[id]));
  impact = {failedAll, degraded, buffering, users};
}
const visImpactClass = id => {
  const all = [id, ...descendants(id)];
  if (all.some(x => impact.failedAll.has(x)) && impact.failedAll.has(id)) return "failed";
  if (impact.degraded.has(id) || all.some(x => impact.failedAll.has(x) || impact.degraded.has(x))) return "degraded";
  if (impact.buffering.has(id)) return "buffering";
  return "";
};

// ---------- render ----------
const svg = $("#map"), vp = $("#vp");
let L = null, edgeObjs = [], nodeEls = {}, prevPos = {}, lastGraph = null, rendering = 0;

async function relayout(opts = {}) {
  const ticket = ++rendering;
  $("#busy").style.display = L ? "none" : "flex";
  const {graph, edges} = buildGraph();
  const res = await layout(graph);
  if (ticket !== rendering) return;
  $("#busy").style.display = "none";
  lastGraph = {res, edges};
  draw(res, edges);
  if (opts.fit) fitView();
  L = res; save();
}

function collect(res) {
  const pos = {};
  const walk = (n) => { pos[n.id] = n; (n.children || []).forEach(walk); };
  (res.children || []).forEach(walk); return pos;
}

function draw(res, edges) {
  computeImpact();
  vp.innerHTML = "";
  $("#empty")?.remove();
  if (!(res.children || []).length) {
    $(".canvas").append(H("div", {id: "empty", class: "empty", role: "status"},
      Object.keys(nodes).length ? "Nothing to show with the current filters: turn layers back on, or clear the search."
        : "This model has no components or actors yet. Add some to the model file and render again."));
  }
  const gZ = el("g", {}, vp), gC = el("g", {}, vp), gE = el("g", {}, vp), gP = el("g", {}, vp), gN = el("g", {}, vp), gL = el("g", {class: "labels"}, vp);
  svg.classList.toggle("hide-labels", !state.labels);
  const defs = el("defs", {}, vp); const markers = {};
  const marker = c => { const id = "m" + c.replace(/[^a-z0-9]/gi, ""); if (!markers[id]) { const m = el("marker", {id, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse"}, defs); el("path", {d: "M0,0 L10,5 L0,10 z", fill: c}, m); markers[id] = 1; } return `url(#${id})`; };
  const pos = collect(res); const newPos = {};
  nodeEls = {};
  const place = (g, id, x, y) => { const p = prevPos[id]; g.style.transform = `translate(${(p || {x}).x}px,${(p || {y}).y}px)`; newPos[id] = {x, y}; if (p) requestAnimationFrame(() => requestAnimationFrame(() => g.style.transform = `translate(${x}px,${y}px)`)); else g.classList.add("fresh"); };
  const sizeAnim = (r, id, w, h) => { const p = prevPos[id]; r.style.width = (p?.w ?? w) + "px"; r.style.height = (p?.h ?? h) + "px"; newPos[id] = {...newPos[id], w, h}; if (p) requestAnimationFrame(() => requestAnimationFrame(() => { r.style.width = w + "px"; r.style.height = h + "px"; })); };

  for (const [id, n] of Object.entries(pos)) {
    if (n._zone || id.startsWith("zone:")) {
      const z = zones[id.slice(5)] || {}; const c = TRUST[Math.max(0, Math.min(3, z.trust ?? 1))];
      const g = el("g", {class: "zone"}, gZ); place(g, id, n.x, n.y);
      const r = el("rect", {class: "zbox", rx: 14, fill: tint(c, .05), stroke: tint(c, .45), "stroke-dasharray": "6 5"}, g); sizeAnim(r, id, n.width, n.height);
      const tl = Math.max(0, Math.min(3, z.trust ?? 1));  // label colour via CSS: darker shades that pass 4.5:1 contrast
      const t = el("text", {x: 14, y: 22, class: `zt t${tl}`}, g); t.textContent = `${z.name || id.slice(5)} · trust ${z.trust ?? "?"}`;
    } else if (n.children && n.children.length) {
      const c = comps[id]; const col = nodeColor(c);
      const g = el("g", {class: "cmp", "data-id": id}, gC); place(g, id, n.x, n.y);
      const r = el("rect", {class: "cbox", rx: 12, fill: tint(col, .06), stroke: col, "stroke-width": 1.4}, g); sizeAnim(r, id, n.width, n.height);
      const head = el("g", {class: "chead"}, g);
      el("rect", {x: 0, y: 0, width: n.width, height: 34, fill: "transparent"}, head);
      const tn = el("text", {class: "cn", x: 14, y: 20}, head); tn.textContent = c.name || id;
      const tk = el("text", {class: "ck", x: 14 + tw(c.name || id, 12.5, true) + 10, y: 20}, head); tk.textContent = `${c.kind || ""} · ${kids[id].length} components · click to collapse`;
      head.addEventListener("click", ev => { ev.stopPropagation(); state.expanded.delete(id); relayout(); });
      g.addEventListener("click", ev => { if (ev.target.closest(".node")) return; ev.stopPropagation(); select({type: "node", id}); });
      nodeEls[id] = g;
    } else drawNode(gN, id, n, place);
  }
  prevPos = {...prevPos, ...newPos};

  // edges
  edgeObjs = [];
  const resEdges = Object.fromEntries((res.edges || []).map(e => [e.id, e]));
  for (const e of edges.values()) {
    const r = resEdges[e.id]; if (!r || !r.sections) continue;
    const pts = r.sections.flatMap((s, i) => [...(i ? [] : [s.startPoint]), ...(s.bendPoints || []), s.endPoint]);
    const d = rounded(pts); const col = edgeColor(e);
    const async = e.flows.every(f => f.sync === false), removed = e.flows.every(f => f._removed);
    const inferred = e.flows.every(f => f.confidence === "low");
    const g = el("g", {class: `edge fresh ${async ? "async" : ""} ${removed ? "removed" : ""} ${inferred ? "inferred" : ""}`, "data-key": e.key}, gE);
    const ln = el("path", {class: "ln", d, stroke: col, "marker-end": marker(col)}, g);
    const hit = el("path", {class: "hit", d}, g);
    hit.addEventListener("click", ev => { ev.stopPropagation(); select({type: "edge", key: e.key}); });
    g.setAttribute("tabindex", "0"); g.setAttribute("role", "button");
    g.setAttribute("aria-label", `Flow ${e.flows.map(f => f.id).join(", ")}: ${nodes[e.from]?.name || e.from} to ${nodes[e.to]?.name || e.to}` +
      `${async ? ", async" : ""}${inferred ? ", inferred" : ""}`);
    g.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); ev.stopPropagation(); select({type: "edge", key: e.key}); } });
    hit.addEventListener("mousemove", ev => tip(ev, `${e.flows.map(f => f.id).join(", ")}  ${nodes[e.from]?.name} → ${nodes[e.to]?.name}`, e.flows.map(f => `${f.protocol || ""} · ${f.sync === false ? "async" : "sync"} · ${f.auth || "no auth"}`)));
    hit.addEventListener("mouseleave", () => tip());
    // labels
    { let best = 0, bi = 0; for (let i = 1; i < pts.length; i++) { const L2 = Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y); if (L2 > best) { best = L2; bi = i; } }
      const a = pts[bi - 1], b = pts[bi]; const w = tw(e.label, 10) + 12; const cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
      const lg = el("g", {class: "elabel fresh", "data-key": e.key}, gL);
      el("rect", {x: cx - w / 2, y: cy - 8, width: w, height: 16, rx: 4}, lg);
      const t = el("text", {x: cx - w / 2 + 6, y: cy + 3.5}, lg); t.textContent = e.label; }
    if (state.overlay === "security" && e.flows.some(crosses)) {
      const mid = pts[Math.floor(pts.length / 2)]; const bad = e.flows.some(x => crosses(x) && (weak(x.auth) || weak(x.encryption)));
      const t = el("text", {class: "lock fresh", x: mid.x - 6, y: mid.y - 6}, gL); t.textContent = bad ? "⚠" : "🔒";
    }
    const len = ln.getTotalLength(); const n = Math.max(1, Math.round(len / 150));
    const pts2 = [];
    for (let i = 0; i < n; i++) pts2.push(async ? el("rect", {class: "pt", width: 6, height: 6, x: -3, y: -3, rx: 1.5, fill: col}, gP) : el("circle", {class: "pt", r: 3.2, fill: col}, gP));
    edgeObjs.push({e, g, ln, len, async, parts: pts2, col, intoFailed: impact.failedAll.has(e.to), labelEls: [...gL.querySelectorAll(`[data-key="${CSS.escape(e.key)}"]`)]});
  }
  applyHighlight();
  renderLegend();
  requestAnimationFrame(drawMini);
}

function drawNode(gN, id, n, place) {
  const d = nodes[id]; const col = nodeColor(d); const w = n.width, h = n.height;
  const g = el("g", {class: `node ${visImpactClass(id)}`, "data-id": id}, gN); place(g, id, n.x, n.y);
  el("path", {class: "halo", d: shapePath(d.kind, w, h)}, g);
  const sh = el("path", {class: "shape", d: shapePath(d.kind, w, h), fill: tint(col, d._actor ? .16 : .1), stroke: col}, g);
  if (d.kind === "external" || d.status === "unverified") sh.setAttribute("stroke-dasharray", "5 4");
  if (d.status === "removed" && DATA.hasBaseline) { sh.setAttribute("stroke-dasharray", "4 3"); g.style.opacity = .7; }
  decorate(g, d.kind, w, h, col);
  if (d._actor) {
    const ic = el("g", {transform: `translate(24,${h / 2})`}, g);
    el("circle", {cx: 0, cy: -6, r: 5, fill: col}, ic); el("path", {d: "M-9,10 Q0,-4 9,10 Z", fill: col}, ic);
    const t = el("text", {class: "nm", x: 42, y: h / 2 + 4.5}, g); t.textContent = fit(d.name || id, 13, w - 54, true);
  } else {
    const pad = ["tool", "agent"].includes(d.kind) ? 20 : d.kind === "gateway" || d.kind === "mcp-server" ? 16 : 14;
    const t1 = el("text", {class: "nm", x: pad, y: 26}, g); t1.textContent = fit(d.name || id, 13, w - pad - 18, true);
    const t2 = el("text", {class: "tc", x: pad, y: 44}, g); t2.textContent = fit(d.tech || d.kind, 11, w - pad - 14);
  }
  // risk badge
  const th = threatsOn(id); if (th.length && !d._actor) {
    const rc = RISK[maxRisk(th)]; const b = el("g", {class: "badge", transform: `translate(${w - 4},4)`}, g);
    el("circle", {r: 9, fill: rc}, b); const t = el("text", {x: 0, y: 3.5, "text-anchor": "middle"}, b); t.textContent = th.length;
  }
  // status tag
  if (DATA.hasBaseline && ["new", "changed", "removed"].includes(d.status)) {
    const sc = STATUS[d.status]; const tg = el("g", {transform: `translate(10,-9)`}, g);
    el("rect", {width: tw(d.status.toUpperCase(), 9.5, true) + 10, height: 15, rx: 4, fill: sc}, tg);
    const t = el("text", {x: 5, y: 11, fill: "#fff"}, tg); t.textContent = d.status.toUpperCase(); t.style.fill = "#fff"; t.style.fontSize = "9.5px"; t.style.fontWeight = 700;
  }
  // expandable
  const ch = (kids[id] || []).filter(k => nodes[k] && deltaOk(nodes[k]));
  if (ch.length) {
    const x = el("g", {class: "xpand", transform: `translate(${w - 34},${h - 9})`}, g);
    el("rect", {width: 40, height: 18, rx: 9, fill: tint(col, .25), stroke: col}, x);
    const t = el("text", {x: 20, y: 12.5, "text-anchor": "middle"}, x); t.textContent = `⊕ ${ch.length}`;
    x.addEventListener("click", ev => { ev.stopPropagation(); state.expanded.add(id); relayout(); });
  }
  g.addEventListener("click", ev => { ev.stopPropagation(); if (state.failMode && !d._actor) { toggleFail(id); return; } select({type: "node", id}); });
  g.addEventListener("dblclick", ev => { ev.stopPropagation(); if (kids[id]) { state.expanded.add(id); relayout(); } });
  g.addEventListener("mousemove", ev => tip(ev, d.name || id, [d._actor ? (d.type || "actor") : `${d.kind || ""} · ${d.layer || ""}`, d.tech], d.responsibility));
  // keyboard access: Tab to a component, Enter/Space to select, + to drill in
  g.setAttribute("tabindex", "0"); g.setAttribute("role", "button");
  g.setAttribute("aria-label", `${d.name || id}, ${d._actor ? "actor" : d.kind || "component"}` +
    `${kids[id] ? `, ${kids[id].length} parts (press + to open)` : ""}${state.failed.has(id) ? ", failed (simulated)" : ""}`);
  g.addEventListener("focus", () => { if (!g.matches(":hover")) ensureVisible(id); });
  g.addEventListener("keydown", ev => {
    if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); ev.stopPropagation(); g.dispatchEvent(new MouseEvent("click", {bubbles: true})); }
    else if (ev.key === "+" && kids[id]) { state.expanded.add(id); relayout(); }
  });
  g.addEventListener("mouseleave", () => tip());
  nodeEls[id] = g;
}

// ---------- highlight / selection ----------
function applyHighlight() {
  const sel = state.sel; let hl = null;
  for (const id in nodeEls) nodeEls[id].classList.remove("sel", "hl", "match");
  edgeObjs.forEach(o => { o.g.classList.remove("hl", "trail", "current"); o.labelEls.forEach(l => l.classList.remove("hl")); o.parts.forEach(p => p.classList.remove("hl")); });
  if (state.scenario) {
    hl = new Set(); const sc = state.scenario;
    sc.steps.slice(0, sc.i + 1).forEach((s, k) => { const o = edgeFor(s.flow); if (o) { o.g.classList.add(k === sc.i ? "current" : "trail", "hl"); o.labelEls.forEach(l => l.classList.add("hl")); hl.add(o.e.from); hl.add(o.e.to); } });
  } else if (sel?.type === "node" && nodeEls[sel.id]) {
    hl = new Set([sel.id, ...descendants(sel.id), ...ancestors(sel.id)]); nodeEls[sel.id].classList.add("sel");
    edgeObjs.forEach(o => { if (hl.has(o.e.from) || hl.has(o.e.to) || o.e.from === sel.id || o.e.to === sel.id) { o.g.classList.add("hl"); o.labelEls.forEach(l => l.classList.add("hl")); o.parts.forEach(p => p.classList.add("hl")); hl.add(o.e.from); hl.add(o.e.to); } });
  } else if (sel?.type === "edge") {
    const o = edgeObjs.find(x => x.e.key === sel.key); if (o) { hl = new Set([o.e.from, o.e.to]); o.g.classList.add("hl"); o.labelEls.forEach(l => l.classList.add("hl")); o.parts.forEach(p => p.classList.add("hl")); }
  }
  svg.classList.toggle("focus", !!hl);
  if (hl) for (const id of hl) { nodeEls[id]?.classList.add("hl"); }
  if (state.query) {
    const q = state.query.toLowerCase();
    for (const id in nodeEls) { const n = nodes[id]; if ([id, n.name, n.tech, n.owner, n.kind].some(v => String(v || "").toLowerCase().includes(q))) nodeEls[id].classList.add("match"); }
  }
}
function select(s) {
  state.sel = s; state.scenario = null; $("#player").classList.remove("on");
  applyHighlight(); renderPanel(); save();
  try { history.replaceState(null, "", s ? `#${s.type === "node" ? "n=" + encodeURIComponent(s.id) : s.type === "edge" ? "e=" + encodeURIComponent(s.key) : s.type + "=" + encodeURIComponent(s.id || "")}` : location.pathname + location.search); } catch (e) {}
}
function focusNode(id) {
  const r = rep(id);
  if (!r) { // reveal: expand ancestors, enable its layer
    const top = [id, ...ancestors(id)].pop(); state.layers.add(nodes[top]?.layer || "actor"); ancestors(id).forEach(a => state.expanded.add(a));
    relayout().then(() => { select({type: "node", id}); centerOn(id); }); syncToolbar(); return;
  }
  if (r !== id) { ancestors(id).forEach(a => state.expanded.add(a)); relayout().then(() => { select({type: "node", id}); centerOn(id); }); return; }
  select({type: "node", id}); centerOn(id);
}

// ---------- panel ----------
const H = (tag, attrs = {}, ...children) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (v == null) continue; if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v); }
  for (const c of children.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
};
const link = (txt, fn) => H("a", {class: "lnk", role: "button", tabindex: "0", onclick: fn, onkeydown: ev => { if (ev.key === "Enter") fn(ev); }}, txt);
const nlink = id => link(nodes[id]?.name || id, () => focusNode(id));
const kv = rows => H("dl", {class: "kv"}, ...rows.filter(r => r[1] != null && r[1] !== "" && !(Array.isArray(r[1]) && !r[1].length)).flatMap(([k, v]) => [H("dt", {}, k), H("dd", {}, ...(Array.isArray(v) ? v.flatMap((x, i) => i ? [", ", x] : [x]) : [v]))]));
const pill = (txt, cls = "") => H("span", {class: "pill " + cls}, txt);
// Evidence "path#L12" becomes a link into the source repo when the model records an https source URL.
function evidenceItem(ev) {
  const src = DATA.meta?.source || {};
  const [path, line] = String(ev).split("#");
  if (typeof src.url === "string" && /^https:\/\/(github\.com|gitlab\.com)\//.test(src.url) && path && !path.includes("..")) {
    const full = (src.subdir ? src.subdir.replace(/\/$/, "") + "/" : "") + path;
    const href = `${src.url}/blob/${encodeURIComponent(src.ref || "HEAD")}/${full.split("/").map(encodeURIComponent).join("/")}${line ? "#" + line : ""}`;
    return H("li", {}, H("a", {class: "lnk", href, target: "_blank", rel: "noopener noreferrer"}, H("code", {}, String(ev))));
  }
  return H("li", {}, H("code", {}, String(ev)));
}
// a section with nothing in it (no items, or an empty list element) is left out, heading included
const section = (title, ...c) => c.flat().filter(x => x && !(x.nodeType === 1 && !x.childNodes.length)).length ? [H("h3", {}, title), ...c] : [];

function threatList(list) {
  const sorted = [...list].sort((a, b) => (RANK[(b.residual || "").toLowerCase()] || 0) - (RANK[(a.residual || "").toLowerCase()] || 0));
  return H("ul", {class: "list"}, ...sorted.map(t => H("li", {},
    pill(t.category || "?"), pill(`residual ${t.residual || "?"}`, (t.residual || "").toLowerCase()), H("b", {}, t.id), " ", t.description || "",
    t.target ? H("div", {}, H("small", {}, "on "), flowById[t.target] ? link(t.target, () => select({type: "flow", id: t.target})) : nlink(t.target)) : null,
    (t.controls || []).length ? H("ul", {}, ...(t.controls || []).map(c => H("li", {}, c))) : null,
    t.owner ? H("small", {}, `owner: ${t.owner}`) : null)));
}
function issueList(id) {
  const its = issues.filter(i => i.target === id); if (!its.length) return null;
  return H("ul", {class: "list"}, ...its.map(i => H("li", {}, pill(i.severity, i.severity === "ERROR" ? "high" : "medium"), H("small", {}, `[${i.rule}] `), i.message)));
}

function renderPanel() {
  computeImpact();
  const p = $("#panel .inner"); p.innerHTML = ""; const s = state.sel;
  const put = items => p.append(...(items || []).flat().filter(x => x != null && x !== false));  // null sections print "null"
  if (state.failed.size) put(failurePanel());
  if (!s) { put(overviewPanel()); return; }
  if (s.type === "node") put(nodePanel(s.id));
  else if (s.type === "edge") { const e = lastGraph?.edges.get(s.key); if (e) put(edgePanel(e)); }
  else if (s.type === "flow") put(flowById[s.id] ? flowPanel(flowById[s.id]) : [H("p", {}, "Not found")]);
  else if (s.type === "adr") { const d = decisions.find(x => x.id === s.id); put(d ? adrPanel(d) : [H("p", {}, "Not found")]); }
}

function overviewPanel() {
  const m = DATA.meta || {}, c = DATA.context || {}; const rep_ = DATA.report || {};
  const byRisk = r => threats.filter(t => (t.residual || "").toLowerCase() === r).length;
  const qas = [...(DATA.quality_attributes || [])].sort((a, b) => (a.rank || 99) - (b.rank || 99));
  return [
    H("h2", {}, m.name || "Architecture"),
    H("p", {}, H("small", {class: "muted"}, [m.mode, m.level, m.status, m.version && `v${m.version}`].filter(Boolean).join(" · "))),
    c.problem ? H("p", {}, c.problem) : null,
    m.source?.url && /^https:\/\//.test(m.source.url) ? H("p", {}, H("small", {}, "Source: "), H("a", {class: "lnk", href: m.source.url, target: "_blank", rel: "noopener noreferrer"}, m.source.url.replace(/^https:\/\//, "")), m.source.ref ? H("small", {}, ` @ ${String(m.source.ref).slice(0, 10)}`) : null) : null,
    m.mode === "as-is" ? H("p", {}, H("small", {}, `As-is map: every component and flow links to its evidence. ${(rep_.errors || []).length + (rep_.warns || []).length} items are left to verify (open a component, or see the Document tab).`)) : null,
    H("div", {class: "statgrid"},
      ...[[Object.keys(comps).length, "components"], [flows.length, "flows"], [decisions.length, "decisions"],
        [byRisk("high"), "high risks"], [byRisk("medium"), "medium risks"], [(rep_.errors || []).length, "gate errors"]]
        .map(([n, l]) => H("div", {class: "stat"}, H("b", {}, n), H("span", {}, l)))),
    ...section("Quality attributes", H("ul", {class: "list"}, ...qas.map(q => H("li", {}, q.rank ? pill("#" + q.rank) : null, H("b", {}, q.attribute || q.id), " — ", q.target || "", H("div", {}, H("small", {}, q.measure || "")))))),
    ...section("Journeys", H("ul", {class: "list"}, ...scenarios().map(sc => H("li", {class: "click", onclick: () => startScenario(sc.id)}, "▶ ", H("b", {}, sc.title), H("div", {}, H("small", {}, `${sc.steps.length} steps${sc.auto ? " · auto-traced" : ""}`)))))),
    ...section("Top risks", threatList(threats.filter(t => ["high", "medium"].includes((t.residual || "").toLowerCase())))),
    ...section("Decisions", H("ul", {class: "list"}, ...decisions.map(d => H("li", {class: "click", onclick: () => select({type: "adr", id: d.id})}, H("b", {}, d.id), " ", d.title || "", " ", pill(d.status || ""))))),
    H("h3", {}, "How to use"),
    H("p", {}, H("small", {}, "Click a component or flow for details. ⊕ or double-click drills into components (HLA → LLD). Pick a journey to watch a request travel. Turn on Failure sim and click components to see the blast radius. Keys: / search · F fit · Space play · ←/→ step · Esc clear.")),
  ];
}

function nodePanel(id) {
  const n = nodes[id]; if (!n) return [H("p", {}, "Not found")];
  const z = zones[n.zone] || {};
  const out = flows.filter(f => f.from === id || descendants(id).includes(f.from));
  const inc = flows.filter(f => f.to === id || descendants(id).includes(f.to));
  const adrs = decisions.filter(d => (d.affects || []).includes(id));
  const th = threatsOn(id);
  const tset = new Set([...th.flatMap(t => t.tests || []), ...tests.filter(t => (t.verifies || []).includes(id)).map(t => t.id)]);
  const flowLi = (f, dir) => H("li", {class: "click", onclick: () => select({type: "flow", id: f.id})}, H("b", {}, f.id), ` ${dir === "out" ? "→ " + (nodes[f.to]?.name || f.to) : "← " + (nodes[f.from]?.name || f.from)}`, H("div", {}, H("small", {}, `${f.protocol || ""} · ${f.sync === false ? "async" : "sync"} · ${f.auth || "no auth"}`)));
  return [
    H("div", {}, pill(n._actor ? (n.type || "actor") : n.kind || ""), n.layer && !n._actor ? pill(n.layer) : null, n.status ? pill(n.status, n.status === "removed" ? "high" : n.status === "new" ? "low" : n.status === "changed" ? "medium" : "") : null),
    H("h2", {}, n.name || id), n.responsibility ? H("p", {}, n.responsibility) : null,
    kv([["Id", id], ["Tech", n.tech], ["Owner", n.owner], ["Zone", `${z.name || n.zone || "?"} (trust ${z.trust ?? "?"})`], ["Data", n.data_classification],
      ["Parent", n.parent ? nlink(n.parent) : null], ["Autonomy", n.autonomy], ["Model", n.model], ["Tools", (n.tools || []).map(nlink)],
      ["Side effects", n.side_effects], ["Human approval", n.human_approval == null ? null : String(n.human_approval)],
      ["Encryption at rest", n.encryption_at_rest], ["Backup", n.backup]]),
    H("div", {class: "btnrow"},
      kids[id] ? H("button", {onclick: () => { isExpanded(id) ? state.expanded.delete(id) : state.expanded.add(id); relayout(); }}, isExpanded(id) ? "⊖ Collapse" : `⊕ Drill into ${kids[id].length} components`) : null,
      !n._actor ? H("button", {onclick: () => toggleFail(id)}, state.failed.has(id) ? "Restore" : "💥 Simulate failure") : null,
      H("button", {onclick: () => startScenario(traceFrom(id).id)}, "▶ Trace journeys from here")),
    ...section("Changes vs baseline", n._before ? kv(Object.entries(n._before).map(([k, v]) => [k, H("span", {}, H("s", {}, String(v || "∅")), " → ", String(n[k] || "∅"))])) : null),
    ...section("Components", kids[id] ? H("ul", {class: "list"}, ...kids[id].map(k => H("li", {class: "click", onclick: () => focusNode(k)}, H("b", {}, nodes[k].name), H("div", {}, H("small", {}, `${nodes[k].kind} · ${nodes[k].responsibility || ""}`))))) : null),
    ...section("Interfaces", (n.interfaces || []).length ? H("ul", {class: "list"}, ...(n.interfaces || []).map(i => H("li", {}, H("code", {}, i.name), " ", pill(i.style || ""), i.contract ? H("div", {}, H("small", {}, i.contract)) : null))) : null),
    ...section("Outgoing flows", out.length ? H("ul", {class: "list"}, ...out.map(f => flowLi(f, "out"))) : null),
    ...section("Incoming flows", inc.length ? H("ul", {class: "list"}, ...inc.map(f => flowLi(f, "in"))) : null),
    ...section(`Threats (${th.length})`, th.length ? threatList(th) : null),
    ...section("Decisions", adrs.length ? H("ul", {class: "list"}, ...adrs.map(d => H("li", {class: "click", onclick: () => select({type: "adr", id: d.id})}, H("b", {}, d.id), " ", d.title))) : null),
    ...section("Verified by", tset.size ? H("ul", {class: "list"}, ...[...tset].map(t => { const x = tests.find(y => y.id === t) || {id: t}; return H("li", {}, H("b", {}, x.id), " ", pill(x.type || ""), x.description || ""); })) : null),
    ...section("Evidence", (n.evidence || []).length ? H("ul", {class: "list"}, ...(n.evidence || []).map(evidenceItem)) : null),
    ...section("Security notes", (n.security_notes || []).length ? H("div", {}, ...n.security_notes.map(x => pill(x))) : null),
    ...section("Validation", issueList(id)),
  ];
}

function flowPanel(f) {
  if (!f) return [H("p", {}, "Not found")];
  const za = zones[zoneOf(f.from)] || {}, zb = zones[zoneOf(f.to)] || {}; const cross = crosses(f);
  const th = threats.filter(t => t.target === f.id);
  const scs = scenarios().filter(sc => sc.steps.some(s => s.flow === f.id));
  return [
    H("div", {}, pill("flow"), pill(f.sync === false ? "async" : "sync"), cross ? pill("crosses trust boundary", (weak(f.auth) || weak(f.encryption)) ? "high" : "low") : null, f._new ? pill("new", "low") : null, f._removed ? pill("removed", "high") : null),
    H("h2", {}, `${f.id}: ${nodes[f.from]?.name || f.from} → ${nodes[f.to]?.name || f.to}`),
    f.description ? H("p", {}, f.description) : null,
    kv([["From", nlink(f.from)], ["To", nlink(f.to)], ["Protocol", f.protocol], ["Auth", f.auth || "—"], ["Encryption", f.encryption || "—"], ["Data", f.data_classification],
      ["Confidence", f.confidence ? `${f.confidence}${f.confidence === "low" ? " (inferred, verify)" : ""}` : null],
      ["Zones", cross ? `${za.name || "?"} (trust ${za.trust ?? "?"}) → ${zb.name || "?"} (trust ${zb.trust ?? "?"})` : (za.name || "same zone")]]),
    ...section("Evidence", (f.evidence || []).length ? H("ul", {class: "list"}, ...f.evidence.map(evidenceItem)) : null),
    ...section(`Threats (${th.length})`, th.length ? threatList(th) : null),
    ...section("Appears in journeys", scs.length ? H("ul", {class: "list"}, ...scs.map(sc => H("li", {class: "click", onclick: () => startScenario(sc.id)}, "▶ ", sc.title))) : null),
    ...section("Validation", issueList(f.id)),
  ];
}
function edgePanel(e) {
  if (e.flows.length === 1) return flowPanel(e.flows[0]);
  return [H("h2", {}, `${nodes[e.from]?.name} → ${nodes[e.to]?.name}`), H("p", {}, `${e.flows.length} flows are grouped at this zoom level. Drill into the containers to separate them.`),
    H("ul", {class: "list"}, ...e.flows.map(f => H("li", {class: "click", onclick: () => select({type: "flow", id: f.id})}, H("b", {}, f.id), ` ${nodes[f.from]?.name} → ${nodes[f.to]?.name}`, H("div", {}, H("small", {}, `${f.protocol || ""} · ${f.auth || "no auth"}`)))))];
}
function adrPanel(d) {
  if (!d) return [H("p", {}, "Not found")];
  return [H("div", {}, pill("decision"), pill(d.status || "", d.status === "accepted" ? "low" : "")), H("h2", {}, `${d.id}: ${d.title || ""}`),
    ...section("Context", d.context ? H("p", {}, d.context) : null),
    ...section("Options considered", (d.options || []).length ? H("ul", {}, ...d.options.map(o => H("li", {}, o))) : null),
    ...section("Decision", d.decision ? H("p", {}, d.decision) : null),
    ...section("Consequences", (d.consequences || []).length ? H("ul", {}, ...d.consequences.map(o => H("li", {}, o))) : null),
    ...section("Drivers", (d.drivers || []).length ? H("div", {}, ...d.drivers.map(q => { const qa = (DATA.quality_attributes || []).concat(DATA.requirements || []).find(x => x.id === q); return pill(`${q}${qa ? ": " + (qa.attribute || qa.text || "") : ""}`); })) : null),
    ...section("Affects", (d.affects || []).length ? H("div", {}, ...d.affects.flatMap((a, i) => [i ? ", " : "", nlink(a)])) : null)];
}
function failurePanel() {
  const names = s => H("span", {}, ...[...s].map(id => nlink(id)).flatMap((x, i) => i ? [", ", x] : [x]));
  const recorded = threats.filter(t => (t.category || "").toUpperCase() === "D" && [...impact.failedAll].some(id => t.target === id || flows.some(f => f.id === t.target && (f.to === id || f.from === id))));
  const resTests = tests.filter(t => ["chaos", "dr-drill", "load"].includes(t.type));
  return [H("div", {class: "stat", style: "border-color:var(--bad);margin-bottom:10px"},
    H("b", {style: "color:var(--bad);font-size:15px"}, "💥 Failure simulation"),
    kv([["Failed", names(state.failed)], ["Degraded (sync callers)", impact.degraded.size ? names([...impact.degraded].filter(x => !actors[x])) : "none"],
      ["Buffering (async producers)", impact.buffering.size ? names(impact.buffering) : "none"], ["Users affected", impact.users.size ? names(impact.users) : "none"]]),
    recorded.length ? H("div", {}, H("small", {}, "Recorded availability controls:"), H("ul", {}, ...recorded.flatMap(t => (t.controls || []).map(c => H("li", {}, c))))) : H("p", {}, H("small", {}, "No denial-of-service / availability threat is recorded for the failed parts. Consider adding one with controls (redundancy, fallback, queueing).")),
    resTests.length ? H("p", {}, H("small", {}, "Resilience tests: " + resTests.map(t => t.id).join(", "))) : null,
    H("div", {class: "btnrow"}, H("button", {onclick: () => { state.failed.clear(); relayout(); renderPanel(); }}, "Restore all")))];
}

// ---------- journeys ----------
let _scs = null;
function traceFrom(start, register = true) {
  const seen = new Set([start]), q = [start], steps = [];
  while (q.length && steps.length < 14) {
    const cur = q.shift();
    const out = flows.filter(f => flowDeltaOk(f) && (f.from === cur || descendants(cur).includes(f.from))).sort((a, b) => (a.sync === false) - (b.sync === false));
    for (const f of out) { if (steps.some(s => s.flow === f.id)) continue; steps.push({flow: f.id, note: f.description || ""}); if (!seen.has(f.to)) { seen.add(f.to); q.push(f.to); } if (steps.length >= 14) break; }
  }
  const sc = {id: "trace:" + start, title: `Trace from ${nodes[start]?.name || start}`, steps, auto: true};
  if (register) {
    _scs = [...scenarios().filter(s => s.id !== sc.id), sc];
    const sel = $("#scSel"); if (sel && ![...sel.options].some(o => o.value === sc.id)) sel.append(H("option", {value: sc.id}, sc.title));
  }
  return sc;
}
function scenarios() {
  if (_scs) return _scs;
  const given = (DATA.scenarios || []).map(s => ({...s, steps: (s.steps || []).map(x => typeof x === "string" ? {flow: x} : x).filter(x => flowById[x.flow])}));
  _scs = given.length ? given : Object.keys(actors).map(a => traceFrom(a, false)).filter(s => s.steps.length);
  return _scs;
}
function edgeFor(fid) { const f = flowById[fid]; if (!f) return null; const a = rep(f.from), b = rep(f.to); return edgeObjs.find(o => o.e.from === a && o.e.to === b) || edgeObjs.find(o => o.e.from === b && o.e.to === a) || null; }
function startScenario(id) {
  const sc = scenarios().find(s => s.id === id); if (!sc || !sc.steps.length) return;
  // reduced motion: open the journey paused on step 1; the person steps through it or presses play
  state.sel = null; state.scenario = {...sc, i: 0, t0: performance.now(), playing: !REDUCED};
  $("#player").classList.add("on"); $("#scSel").value = id; showStep(); renderPanel();
}
function showStep() {
  const sc = state.scenario; if (!sc) return; const st = sc.steps[sc.i], f = flowById[st?.flow];
  if (!f) { stopScenario(); return; }
  $("#phTitle").textContent = sc.title; $("#phStep").textContent = `${sc.i + 1} / ${sc.steps.length}`;
  $("#phPlay").textContent = sc.playing ? "❚❚" : "▶";
  $("#phCap").innerHTML = "";
  $("#phCap").append(H("b", {}, `${nodes[f.from]?.name || f.from} → ${nodes[f.to]?.name || f.to}`), " ", st.note || f.description || "",
    H("div", {}, H("small", {}, `${f.id} · ${f.protocol || ""} · ${f.sync === false ? "async" : "sync"} · auth: ${f.auth || "none"} · ${f.encryption || "no encryption"}`)),
    ...(edgeFor(f.id) ? [] : [H("div", {}, H("small", {}, "(inside a collapsed container: drill in to see this hop)"))]));
  $("#phBar").style.width = `${(sc.i + 1) / sc.steps.length * 100}%`;
  sc.t0 = performance.now(); applyHighlight(); tip();
  const p = $("#panel .inner"); p.innerHTML = ""; p.append(...flowPanel(f));
}
function stepScenario(d) { const sc = state.scenario; if (!sc) return; sc.i = Math.max(0, Math.min(sc.steps.length - 1, sc.i + d)); showStep(); }
function stopScenario() { state.scenario = null; $("#player").classList.remove("on"); $("#scSel").value = ""; applyHighlight(); renderPanel(); }

// ---------- failure sim ----------
function toggleFail(id) { state.failed.has(id) ? state.failed.delete(id) : state.failed.add(id); $("#banner").classList.toggle("on", state.failMode || state.failed.size > 0); relayout(); renderPanel(); }

// ---------- animation ----------
let token = null;
function frame(now) {
  const t = now / 1000;
  const playing = state.scenario;
  for (const o of edgeObjs) {
    const dim = playing && !o.g.classList.contains("current");
    const speed = o.async ? 38 : 78; const n = o.parts.length;
    for (let i = 0; i < n; i++) {
      const p = o.parts[i];
      if (!state.animate || dim) { p.style.display = "none"; continue; }
      p.style.display = "";
      let u = ((t * speed / o.len) + i / n) % 1;
      let op = 1;
      if (o.intoFailed) { u = u * 0.82; op = 1 - u / 0.82; }
      const pt = o.ln.getPointAtLength(u * o.len);
      p.setAttribute("transform", `translate(${pt.x},${pt.y})`); p.style.opacity = op;
    }
  }
  if (playing) {
    const sc = state.scenario; const o = edgeFor(sc.steps[sc.i].flow);
    const el_ = (dur => Math.min(1, (now - sc.t0) / dur))(1300);
    if (o) {
      if (!token) { token = el("circle", {class: "token", r: 7, fill: css("--accent") || "#2563eb", stroke: "#fff", "stroke-width": 2}, vp); }
      const flip = o.e.from !== rep(flowById[sc.steps[sc.i].flow].from);
      const u = flip ? 1 - el_ : el_; const pt = o.ln.getPointAtLength(u * o.len);
      token.setAttribute("cx", pt.x); token.setAttribute("cy", pt.y); token.style.display = "";
    } else if (token) token.style.display = "none";
    if (sc.playing && now - sc.t0 > 2100) { if (sc.i < sc.steps.length - 1) stepScenario(1); else { sc.playing = false; $("#phPlay").textContent = "↻"; } }
  } else if (token) { token.remove(); token = null; }
  requestAnimationFrame(frame);
}

// ---------- view: zoom / pan ----------
function setView() { vp.setAttribute("transform", `translate(${state.view.x},${state.view.y}) scale(${state.view.k})`); updateMini(); }
function fitView(all) {
  if (!lastGraph) return; const r = lastGraph.res; const b = svg.getBoundingClientRect();
  const W = r.width || 800, Hh = r.height || 600; let k = Math.min(1.25, Math.max(.15, Math.min((b.width - 40) / W, (b.height - 40) / Hh)));
  // stay readable on wide screens (the minimap shows the rest); on phones fit the whole map, the minimap is hidden
  if (!all && k < .68 && b.width >= 700) { k = .68; state.view = {k, x: 20, y: Math.max(20, (b.height - Hh * k) / 2)}; }
  else state.view = {k, x: (b.width - W * k) / 2, y: Math.max(20, (b.height - Hh * k) / 2)};
  setView(); save();
}
// ---------- minimap ----------
const mini = $("#mini");
function drawMini() {
  if (!lastGraph || !mini) return; const r = lastGraph.res; const W = r.width || 1, Hh = r.height || 1;
  const mw = 220, s_ = Math.min(mw / W, 130 / Hh); mini.setAttribute("width", W * s_); mini.setAttribute("height", Hh * s_);
  mini.innerHTML = ""; const g = el("g", {transform: `scale(${s_})`}, mini); mini._s = s_;
  const pos = collect(r);
  for (const [id, n] of Object.entries(pos)) {
    if (id.startsWith("zone:")) { const z = zones[id.slice(5)] || {}; el("rect", {x: n.x, y: n.y, width: n.width, height: n.height, rx: 10, fill: tint(TRUST[Math.max(0, Math.min(3, z.trust ?? 1))], .12)}, g); }
    else if (!(n.children && n.children.length)) { const c = nodeColor(nodes[id] || {}); el("rect", {x: n.x, y: n.y, width: n.width, height: n.height, rx: 6, fill: impact.failedAll.has(id) ? "#dc2626" : tint(c, .55)}, g); }
  }
  mini._vr = el("rect", {class: "vr", fill: "none", stroke: css("--accent") || "#2563eb", "stroke-width": 2 / s_}, g);
  updateMini();
}
function updateMini() {
  if (!mini || !mini._vr) return; const b = svg.getBoundingClientRect(), v = state.view;
  mini._vr.setAttribute("x", -v.x / v.k); mini._vr.setAttribute("y", -v.y / v.k); mini._vr.setAttribute("width", b.width / v.k); mini._vr.setAttribute("height", b.height / v.k);
}
if (mini) {
  const go = ev => { const rb = mini.getBoundingClientRect(), s_ = mini._s || 1, b = svg.getBoundingClientRect();
    const gx = (ev.clientX - rb.left) / s_, gy = (ev.clientY - rb.top) / s_; state.view.x = b.width / 2 - gx * state.view.k; state.view.y = b.height / 2 - gy * state.view.k; setView(); };
  let md = false; mini.addEventListener("pointerdown", ev => { md = true; mini.setPointerCapture(ev.pointerId); go(ev); });
  mini.addEventListener("pointermove", ev => md && go(ev)); mini.addEventListener("pointerup", () => { md = false; save(); });
}
function ensureVisible(id) {  // keyboard focus: pan only if the box is off screen
  const p = prevPos[id]; if (!p) return; const b = svg.getBoundingClientRect(), k = state.view.k;
  const x = p.x * k + state.view.x, y = p.y * k + state.view.y;
  if (x < 0 || y < 0 || x + (p.width || 160) * k > b.width || y + (p.height || 60) * k > b.height) centerOn(id);
}
function centerOn(id) {
  const p = prevPos[id]; if (!p) return; const b = svg.getBoundingClientRect(); const k = Math.max(state.view.k, .8);
  state.view = {k, x: b.width / 2 - (p.x + 80) * k - 190, y: b.height / 2 - (p.y + 30) * k}; setView();
}
function zoomBy(f, cx, cy) {
  const b = svg.getBoundingClientRect(); cx ??= b.width / 2; cy ??= b.height / 2;
  const k = Math.min(3, Math.max(.12, state.view.k * f)); const r = k / state.view.k;
  state.view = {k, x: cx - (cx - state.view.x) * r, y: cy - (cy - state.view.y) * r}; setView(); save();
}
svg.addEventListener("pointerleave", () => tip());
svg.addEventListener("wheel", ev => { ev.preventDefault(); const b = svg.getBoundingClientRect(); zoomBy(Math.exp(-ev.deltaY * .0015), ev.clientX - b.left, ev.clientY - b.top); }, {passive: false});
let drag = null;
svg.addEventListener("pointerdown", ev => { if (ev.target.closest(".node,.edge,.chead,.xpand")) return; drag = {x: ev.clientX, y: ev.clientY, vx: state.view.x, vy: state.view.y, moved: false}; svg.setPointerCapture(ev.pointerId); svg.classList.add("panning"); });
svg.addEventListener("pointermove", ev => { if (!drag) return; const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true; state.view.x = drag.vx + dx; state.view.y = drag.vy + dy; setView(); });
svg.addEventListener("pointerup", ev => { if (drag && !drag.moved && !state.scenario) select(null); drag = null; svg.classList.remove("panning"); save(); });

// ---------- tooltip ----------
const tipEl = $("#tip");
// Tooltip content is always built from text nodes: model text is never parsed as HTML.
function tip(ev, title, lines = [], note) {
  if (!ev) { tipEl.style.display = "none"; return; }
  tipEl.replaceChildren(H("b", {}, title), ...lines.filter(Boolean).flatMap(l => [H("br"), l]), ...(note ? [H("br"), H("i", {}, note)] : []));
  tipEl.style.display = "block"; tipEl.style.left = Math.min(innerWidth - 290, ev.clientX + 14) + "px"; tipEl.style.top = ev.clientY + 14 + "px";
}

// ---------- legend ----------
function renderLegend() {
  const lg = $("#legend"); let rows = [];
  const sw = (c, t, dashed) => H("div", {class: "row"}, H("i", {style: `background:${tint(c, .15)};border-color:${c};${dashed ? "border-style:dashed" : ""}`}), t);
  switch (state.overlay) {
    case "security": rows = [0, 1, 2, 3].map(i => sw(TRUST[i], `trust ${i}`)).concat([sw("#16a34a", "🔒 boundary flow: auth + encryption"), sw("#dc2626", "⚠ boundary flow missing auth or encryption")]); break;
    case "risk": rows = ["high", "medium", "low", "none"].map(r => sw(RISK[r], `max residual risk: ${r}`)); break;
    case "owner": rows = owners.map((o, i) => sw(OWNER_PAL[i % OWNER_PAL.length], o)); break;
    case "data": rows = Object.entries(CLASSIF).map(([k, v]) => sw(v, k)); break;
    case "delta": rows = Object.entries(STATUS).map(([k, v]) => sw(v, k, k === "removed")); break;
    default: rows = layersPresent.map(l => sw(LAYER[l] || "#64748b", l)).concat([sw(LAYER.actor, "actor")]);
  }
  const inferredNote = flows.some(f => f.confidence === "low") ? " · dotted = inferred, verify" : "";
  lg.innerHTML = ""; lg.append(...rows, H("div", {class: "hint"}, "● sync flow   ■ async flow (dashed) · badge = threats on component" + inferredNote));
}

// ---------- toolbar ----------
const press = (b, on) => { if (b) { b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(!!on)); } };
function syncToolbar() {
  document.querySelectorAll("#lvl button").forEach(b => press(b, b.dataset.v === state.level));
  document.querySelectorAll("#delta button").forEach(b => press(b, b.dataset.v === state.delta));
  document.querySelectorAll(".lchip").forEach(c => { c.classList.toggle("off", !state.layers.has(c.dataset.l)); c.setAttribute("aria-pressed", String(state.layers.has(c.dataset.l))); });
  $("#ov").value = state.overlay; press($("#btnLabels"), state.labels); press($("#btnAnim"), state.animate);
  press($("#btnFail"), state.failMode); press($("#btnPanel"), state.panel);
  $("#banner").classList.toggle("on", state.failMode || state.failed.size > 0);
  $("#main").classList.toggle("nopanel", !state.panel);
}
function note(msg) { const n = $("#note"); if (!n) return; n.textContent = msg; n.classList.add("on"); clearTimeout(note.t); note.t = setTimeout(() => n.classList.remove("on"), 9000); }
function buildToolbar() {
  const lc = $("#layers");
  for (const l of [...layersPresent, "actor"]) {
    lc.append(H("button", {type: "button", class: "lchip", "data-l": l, "aria-label": `${l} layer`, onclick: () => { state.layers.has(l) ? state.layers.delete(l) : state.layers.add(l); syncToolbar(); relayout(); }}, H("i", {style: `background:${LAYER[l] || "#64748b"}`, "aria-hidden": "true"}), l));
  }
  document.querySelectorAll("#lvl button").forEach(b => b.addEventListener("click", () => {
    state.level = b.dataset.v; state.expanded = b.dataset.v === "lld" ? new Set(Object.keys(kids)) : new Set(); syncToolbar(); relayout({fit: true});
  }));
  if (DATA.hasBaseline) { $("#deltaWrap").style.display = ""; document.querySelectorAll("#delta button").forEach(b => b.addEventListener("click", () => { state.delta = b.dataset.v; syncToolbar(); relayout(); })); }
  $("#ov").addEventListener("change", e => { state.overlay = e.target.value; relayout(); });
  const sel = $("#scSel"); sel.append(H("option", {value: ""}, "Play a journey…"), ...scenarios().map(s => H("option", {value: s.id}, s.title)));
  sel.addEventListener("change", e => e.target.value ? startScenario(e.target.value) : stopScenario());
  $("#q").addEventListener("input", e => { state.query = e.target.value.trim(); applyHighlight(); });
  $("#q").addEventListener("keydown", e => { if (e.key === "Enter") { const q = state.query.toLowerCase(); const hit = Object.keys(nodes).find(id => [id, nodes[id].name, nodes[id].tech].some(v => String(v || "").toLowerCase().includes(q))); if (hit) focusNode(hit); } });
  $("#btnLabels").addEventListener("click", () => { state.labels = !state.labels; svg.classList.toggle("hide-labels", !state.labels); syncToolbar(); save(); });
  $("#btnAnim").addEventListener("click", () => { state.animate = !state.animate; syncToolbar(); save(); });
  $("#btnFail").addEventListener("click", () => { state.failMode = !state.failMode; if (!state.failMode) { state.failed.clear(); relayout(); } syncToolbar(); renderPanel(); });
  $("#btnPanel").addEventListener("click", () => { state.panel = !state.panel; syncToolbar(); save(); });
  $("#btnTheme").addEventListener("click", () => { state.theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; applyTheme(); relayout(); });
  $("#btnExport").addEventListener("click", exportSvg);
  $("#zin").addEventListener("click", () => zoomBy(1.25)); $("#zout").addEventListener("click", () => zoomBy(.8)); $("#zfit").addEventListener("click", () => fitView(true));
  $("#legend").addEventListener("click", () => $("#legend").classList.toggle("min"));
  $("#phPrev").addEventListener("click", () => stepScenario(-1)); $("#phNext").addEventListener("click", () => stepScenario(1));
  $("#phPlay").addEventListener("click", () => { const sc = state.scenario; if (!sc) return; if (!sc.playing && sc.i === sc.steps.length - 1) sc.i = 0; sc.playing = !sc.playing; showStep(); });
  $("#phClose").addEventListener("click", stopScenario);
  document.querySelectorAll(".tabs button").forEach(b => b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", String(x === b)); x.tabIndex = x === b ? 0 : -1; });
    const doc = b.dataset.t === "doc"; $("#doc").classList.toggle("on", doc); $("#main").style.display = doc ? "none" : ""; $("#toolbar").style.display = doc ? "none" : "";
    if (doc) renderDocDiagrams();
  }));
  addEventListener("keydown", e => {
    if (e.target.matches("input,select,textarea")) { if (e.key === "Escape") e.target.blur(); return; }
    if (e.key === "/") { e.preventDefault(); $("#q").focus(); }
    else if (e.key === "f" || e.key === "F") fitView(true);
    else if (e.key === "Escape") { if (state.scenario) stopScenario(); else select(null); }
    else if (e.key === " " && state.scenario) { e.preventDefault(); $("#phPlay").click(); }
    else if (e.key === "ArrowRight" && state.scenario) stepScenario(1);
    else if (e.key === "ArrowLeft" && state.scenario) stepScenario(-1);
  });
  addEventListener("resize", () => { clearTimeout(window.__rz); window.__rz = setTimeout(updateMini, 150); });
  syncToolbar();
}

// ---------- document tab ----------
let docDone = false;
async function renderDocDiagrams() {
  if (docDone) return; docDone = true;
  try {
    // Single-file build with Subresource Integrity: a tampered CDN file is refused by the browser.
    if (!window.mermaid) await new Promise((ok, err) => {
      const s = document.createElement("script");
      s.src = "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js";
      s.integrity = "sha384-EOXBFmc3gx5mb+vn0vPvvGqACToJD24hhacX5Yx+8NUUQrHIle/Qi5Bg9o3zKwW2";
      s.crossOrigin = "anonymous"; s.onload = ok; s.onerror = err; document.head.append(s);
    });
    const m = window.mermaid;
    m.initialize({startOnLoad: false, securityLevel: "strict", theme: document.documentElement.dataset.theme === "dark" ? "dark" : "default"});
    await m.run({querySelector: "#doc pre.mermaid"});
  } catch (e) { console.warn("Mermaid unavailable; diagram sources shown as text", e); }
}

// ---------- export ----------
function exportSvg() {
  if (!lastGraph) return;
  const clone = svg.cloneNode(true); const src = svg.querySelectorAll("*"), dst = clone.querySelectorAll("*");
  const props = ["fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "font-size", "font-weight", "font-family", "display"];
  src.forEach((s, i) => { const cs = getComputedStyle(s); props.forEach(p => dst[i].style.setProperty(p, cs.getPropertyValue(p))); dst[i].style.removeProperty("transition"); });
  clone.querySelectorAll(".pt,.token,.hit").forEach(n => n.remove());
  const r = lastGraph.res; clone.setAttribute("viewBox", `0 0 ${r.width} ${r.height}`); clone.setAttribute("width", r.width); clone.setAttribute("height", r.height);
  clone.querySelector("#vp").setAttribute("transform", ""); clone.setAttribute("xmlns", NS);
  clone.style.background = css("--bg");
  const blob = new Blob([new XMLSerializer().serializeToString(clone)], {type: "image/svg+xml"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = (DATA.meta?.name || "architecture").replace(/[^\w-]+/g, "_") + ".svg"; a.click();
}

// ---------- live reload ----------
if (window.__LIVE__ && location.protocol.startsWith("http")) {
  try {
    const es = new EventSource("/__events");
    es.onmessage = ev => { if (ev.data === "reload") { save(); location.reload(); } };
    $("#liveChip").style.display = "";
  } catch (e) {}
}

// ---------- boot ----------
buildToolbar(); renderPanel(); requestAnimationFrame(frame);
relayout({fit: !restored}).then(() => {
  if (restored) setView();
  const h = decodeURIComponent(location.hash.slice(1));
  if (restored && state.sel) { applyHighlight(); renderPanel(); }
  else if (h.startsWith("n=") && nodes[h.slice(2)]) focusNode(h.slice(2));
  else if (h.startsWith("flow=") && flowById[h.slice(5)]) select({type: "flow", id: h.slice(5)});
  else if (h.startsWith("adr=")) select({type: "adr", id: h.slice(4)});
  else if (state.sel) { applyHighlight(); renderPanel(); }
});
window.__archway = {state, relayout, select, startScenario, toggleFail, focusNode};
})();
