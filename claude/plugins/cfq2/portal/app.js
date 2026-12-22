// The report. No libraries and no build step; it runs from a local folder. Data comes from data/*.js, which
// register themselves in window.CFQ_DATA. Everything from the data reaches the page as text, never as markup.
"use strict";

const app = document.getElementById("app"), tip = document.getElementById("tip");
const search = document.getElementById("search"), repoSelect = document.getElementById("repo");
const INDEX = (window.CFQ_DATA || {}).index || { repos: [], plans: [] };
const REPOS = Object.fromEntries(INDEX.repos.map((r) => [r.key, r]));
const DAY = 86400000;

// --- elements ----------------------------------------------------------------------------------

const SVG = new Set(["svg", "g", "rect", "line", "text", "circle", "path"]);

/** h("div.card", {onclick}, "text", child, [children]) */
function h(spec, attrs, ...children) {
  const [tag, ...classes] = spec.split(".");
  const inSvg = SVG.has(tag) || (attrs && attrs.svg);
  const e = inSvg ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  if (classes.length) e.setAttribute("class", classes.join(" "));
  if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) { children.unshift(attrs); attrs = null; }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false || k === "svg") continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "tip") hover(e, v);
    else if (k === "href" && !/^(#|https:|[a-z-]+:\/\/)/.test(v)) continue;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
  return e;
}

function hover(e, text) {
  const show = (ev) => {
    tip.textContent = text;
    tip.hidden = false;
    const box = e.getBoundingClientRect(), x = ev.clientX || box.left, y = ev.clientY || box.bottom;
    tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8)) + "px";
    tip.style.top = (y + 18 + tip.offsetHeight > innerHeight ? y - tip.offsetHeight - 10 : y + 18) + "px";
  };
  e.addEventListener("pointermove", show);
  e.addEventListener("focus", show);
  for (const off of ["pointerleave", "blur"]) e.addEventListener(off, () => { tip.hidden = true; });
}

/** `code`, **bold** and *emphasis* of a line. */
function inline(text) {
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*|(?<![\w*])\*[^*\s][^*]*\*(?![\w*]))/).map((s, i) => i % 2 === 0 ? s
    : s[0] === "`" ? h("code", s.slice(1, -1)) : s.startsWith("**") ? h("b", s.slice(2, -2)) : h("em", s.slice(1, -1)));
}

/** The Markdown a plan uses: headings, nested lists, code, tables, quotes, paragraphs, and `Field:` lines. */
function markdown(text) {
  const root = h("div.prose"), lines = (text || "").split("\n"), lists = [];
  let para = null;
  const close = () => { para = null; lists.length = 0; };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i], item = /^(\s*)([-*]|\d+\.)\s+(.*)$/.exec(line), title = /^(#{1,6})\s+(.*)$/.exec(line);
    if (line.trim().startsWith("```")) {
      const code = [];
      while (++i < lines.length && !lines[i].trim().startsWith("```")) code.push(lines[i]);
      close();
      root.append(h("pre", h("code", code.join("\n"))));
    } else if (!line.trim()) {
      para = null;
    } else if (title) {
      close();
      root.append(h(title[1].length < 3 ? "h2" : "h3", inline(title[2])));
    } else if (item) {
      para = null;
      const depth = item[1].length;
      while (lists.length && lists[lists.length - 1].depth > depth) lists.pop();
      if (!lists.length || lists[lists.length - 1].depth < depth) {
        const list = h(/\d/.test(item[2]) ? "ol" : "ul", { start: /\d/.test(item[2]) ? parseInt(item[2], 10) : null });
        (lists.length ? lists[lists.length - 1].last : root).append(list);
        lists.push({ depth, list, last: null });
      }
      const top = lists[lists.length - 1];
      top.last = h("li", inline(item[3]));
      top.list.append(top.last);
    } else if (/^\s+/.test(line) && lists.length) {
      lists[lists.length - 1].last.append(" ", ...inline(line.trim()));
    } else if (line.startsWith("|")) {
      close();
      const cells = (l) => l.replace(/^\||\|\s*$/g, "").split("|").map((c) => c.trim()), rows = [];
      for (; i < lines.length && lines[i].startsWith("|"); i++) if (!/^[|\s:-]+$/.test(lines[i])) rows.push(cells(lines[i]));
      i--;
      root.append(h("div.scroll", h("table", rows.map((r, n) => h("tr", r.map((c) => h(n ? "td" : "th", inline(c))))))));
    } else {
      lists.length = 0;
      const field = /^([A-Z][a-z]+):(.*)$/.exec(line);
      if (!para || field) root.append(para = h("p"));
      else para.append(" ");
      para.append(...(field ? [h("b", field[1] + ":"), ...inline(field[2])] : inline(line.replace(/^>\s?/, ""))));
    }
  }
  return root;
}

// --- numbers -----------------------------------------------------------------------------------

const sum = (list, f = (x) => x) => list.reduce((n, x) => n + (f(x) || 0), 0);
const median = (list) => { const s = [...list].sort((a, b) => a - b), m = s.length >> 1; return !s.length ? null : s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const usd = (n) => n === null || n === undefined ? "–" : n > 0 && n < 0.01 ? "<$0.01" : "$" + (n >= 1000 ? Math.round(n).toLocaleString("en-US") : n.toFixed(2));
const tokens = (n) => n === null || n === undefined ? "–" : n < 1000 ? String(Math.round(n)) : n < 1e6 ? (n / 1000).toFixed(n < 1e4 ? 1 : 0) + "K" : (n / 1e6).toFixed(1) + "M";
const span = (s) => { const m = Math.round(s / 60); return !s ? "–" : s < 60 ? Math.round(s) + " s" : m < 60 ? m + " min" : Math.floor(m / 60) + " h " + m % 60 + " min"; };
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const day = (iso) => iso ? new Date(iso.length === 10 ? iso + "T12:00" : iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "–";
const moment = (iso) => iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "–";
const age = (iso) => { const d = Math.floor((Date.now() - Date.parse(iso)) / DAY); return d < 1 ? "today" : d === 1 ? "yesterday" : d < 60 ? `${d} days ago` : day(iso); };
const cost = (c) => !c || c.usd === null || c.usd === undefined ? "–" : usd(c.usd) + (c.unpriced ? " + ?" : "");
const total = (p) => p.plan.usd === null && p.run.usd === null ? null : (p.plan.usd || 0) + (p.run.usd || 0);
const dimCost = (c) => h("span", { tip: c && c.output ? `${plural(c.turns, "response")} · ${tokens(c.output)} output tokens${c.unpriced ? "\nPart of it ran on a model without a known price" : ""}` : "Nothing recorded" }, cost(c));

// --- colours: they belong to the thing, not to its rank ------------------------------------------

const FAMILY = { sonnet: 1, haiku: 2, opus: 3, fable: 4, sol: 5, luna: 6, terra: 7, astra: 8 };
const family = (model) => Object.keys(FAMILY).find((f) => model.includes(f)) || model;
const modelClass = (model) => "c" + (FAMILY[family(model)] || 0);
const ROLES = { planning: ["Planning", 1], orchestrator: ["Orchestrator", 2], worker: ["Workers", 3], search: ["Search agents", 4], reviewer: ["Review", 5], approval: ["Approvals", 6] };
const key = (cls, label) => h("span.key", h("i.dot." + cls), label);
const models = (map) => h("span.row.small", [...new Set(Object.keys(map).map(family))].map((f) => key(modelClass(f), f)));

const STATUS = { done: ["✔", "Done"], started: ["▶", "In work"], parked: ["○", "Parked"], waiting: ["◷", "Waiting"], open: ["○", "Open"], blocked: ["✖", "Blocked"], skipped: ["↷", "Skipped"], warn: ["⚠", "Attention"] };
const pill = (status, text) => h("span.pill." + status, { "data-icon": (STATUS[status] || ["•"])[0] }, text || (STATUS[status] || [0, status])[1]);

// --- pieces ------------------------------------------------------------------------------------

const planHref = (p, tab, pkg) => `#/plan/${p.repo}/${p.id}${tab ? "/" + tab : ""}${pkg ? "/" + pkg : ""}`;
const planName = (p) => (p.number ? `#${p.number} ` : "") + p.title;
const card = (title, ...body) => h("section.card", title && h("h2", title), body);
const tile = (k, v, s) => h("div.card.tile", h("div.k", k), h("div.v", v), s && h("div.s", s));
const none = (text) => h("p.dim", text);

function copyButton(label, text, hint) {
  const b = h("button.small", { tip: hint, onclick: async () => {
    try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; setTimeout(() => { b.textContent = label; }, 1500); }
    catch (e) { b.replaceWith(h("code", text)); }  // no clipboard: show it, so that it can be selected
  } }, label);
  return b;
}

/** columns: [label, value(row), {num, sort(row), cls}] */
function table(columns, rows, { row, sorted } = {}) {
  let by = sorted ? columns.findIndex((c) => c[0] === sorted) : -1, down = true;
  const body = h("tbody"), head = h("tr");
  function draw() {
    const pick = by >= 0 && columns[by][2].sort;
    const list = !pick ? rows : [...rows].sort((a, b) => {
      const x = pick(a), y = pick(b);
      if (x === y) return 0;
      if (x === null || x === undefined || x === "") return 1;  // unknown stays last in both directions
      if (y === null || y === undefined || y === "") return -1;
      return (x < y ? -1 : 1) * (down ? -1 : 1);
    });
    head.replaceChildren(...columns.map(([label, , o = {}], i) => h("th" + (o.num ? ".n" : "") + (o.cls ? "." + o.cls : ""),
      { "aria-sort": i === by ? (down ? "descending" : "ascending") : null },
      o.sort ? h("button", { onclick: () => { down = i === by ? !down : true; by = i; draw(); } }, label + (i === by ? (down ? " ↓" : " ↑") : "")) : label)));
    body.replaceChildren(...list.flatMap((r) => {
      const tr = h("tr", columns.map(([, value, o = {}]) => h("td" + (o.num ? ".n" : "") + (o.cls ? "." + o.cls : ""), value(r))));
      return row ? row(tr, r) : [tr];
    }));
  }
  draw();
  return h("div.scroll", h("table", h("thead", head), body));
}

function choice(options, current, pick) {
  const bar = h("div.chips", { role: "group" });
  const draw = () => bar.replaceChildren(...options.map(([id, label]) =>
    h("button", { "aria-pressed": String(id === current), onclick: () => { current = id; draw(); pick(id); } }, label)));
  draw();
  return bar;
}

function flagItem(p, f, withPlan) {
  const command = `cd "${(REPOS[p.repo] || {}).path}" && "${INDEX.cli}" ack ${p.id} ${f.code}${f.package ? " --package " + f.package : ""}`;
  return h("div.item",
    h("div.row", h("span.grow", f.level === "warn" ? "⚠ " : "ℹ ", h("a", { href: planHref(p, "packages", f.package) }, withPlan ? planName(p) : f.package ? "Package " + f.package : "Plan",
        withPlan && f.package ? ` / ${f.package}` : "")),
      f.level === "warn" && f.code !== "after" && copyButton(f.acked ? "Undo" : "Mark as seen", command + (f.acked ? " --undo" : ""), "Copies a command. Run it in a terminal, then reload this page.")),
    h("div", f.text, f.detail && h("span.dim", " — " + f.detail)),
    f.acked && h("div.dim.small", `Seen on ${day(f.acked.at)}${f.acked.note ? ": " + f.acked.note : ""}`));
}

// --- charts ------------------------------------------------------------------------------------

function ticks(max) {
  const raw = max / 4, base = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map((m) => m * base).find((s) => s >= raw);
  return Array.from({ length: Math.ceil(max / step - 1e-9) + 1 }, (_, i) => i * step);
}

/** bars: [{label, name, href, parts: [[key, value]]}]; keys: {key: [label, class]} */
function columns(bars, keys, format) {
  const W = 1080, H = 250, left = 58, bottom = 26, top = 10, max = Math.max(...bars.map((b) => sum(b.parts, (p) => p[1])));
  if (!bars.length || !(max > 0)) return none("Nothing recorded yet.");
  const marks = ticks(max), y = (v) => H - bottom - (v / marks[marks.length - 1]) * (H - bottom - top);
  const band = (W - left) / bars.length, width = Math.min(24, band * 0.7), every = Math.ceil(bars.length / (W / 70));
  const svg = h("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Column chart; the numbers are in the table below" });
  for (const t of marks) svg.append(h("line.grid", { x1: left, x2: W, y1: y(t), y2: y(t) }), h("text", { x: left - 8, y: y(t) + 4, "text-anchor": "end" }, format(t)));
  bars.forEach((b, i) => {
    const x = left + band * i + (band - width) / 2, parts = b.parts.filter((p) => p[1] > 0);
    const text = [b.name, ...parts.map((p) => `${keys[p[0]][0]}: ${format(p[1])}`), parts.length > 1 ? `Total: ${format(sum(parts, (p) => p[1]))}` : ""].filter(Boolean).join("\n");
    const g = h("a", { svg: true, href: b.href, tip: text, "aria-label": text.replace(/\n/g, ", ") }, h("rect.hit", { x: left + band * i, y: top, width: band, height: H - bottom - top }));
    let base = 0;
    parts.forEach((p, n) => {
      const y1 = y(base), y0 = y(base += p[1]), last = n === parts.length - 1, height = Math.max(1, y1 - y0 - (n ? 2 : 0)), r = last ? Math.min(4, height, width / 2) : 0, b0 = y0 + height;
      g.append(h("path." + keys[p[0]][1], { d: `M${x},${b0}V${y0 + r}Q${x},${y0} ${x + r},${y0}H${x + width - r}Q${x + width},${y0} ${x + width},${y0 + r}V${b0}Z` }));
    });
    if (i % every === 0) g.append(h("text", { x: x + width / 2, y: H - 8, "text-anchor": "middle" }, b.label));
    svg.append(g);
  });
  const shown = Object.keys(keys).filter((k) => bars.some((b) => b.parts.some((p) => p[0] === k && p[1] > 0)));
  return h("div", shown.length > 1 && h("div.legend.small", shown.map((k) => key(keys[k][1], keys[k][0]))), h("div.scroll", svg),
    h("details", h("summary", "Numbers"), table([["", (b) => b.href ? h("a", { href: b.href }, b.name) : b.name],
      ...shown.map((k) => [keys[k][0], (b) => format(sum(b.parts.filter((p) => p[0] === k), (p) => p[1])), { num: true }]),
      ...(shown.length > 1 ? [["Total", (b) => format(sum(b.parts, (p) => p[1])), { num: true }]] : [])], bars)));
}

/** One dot per finished package, by planned size, on a logarithmic scale. */
function sizeChart(packages) {
  const sizes = ["S", "M", "L"].filter((s) => packages.some((k) => k.size === s));
  const list = packages.filter((k) => k.size && k.cost && k.cost.usd > 0);
  if (!list.length) return none("No finished package with a size and a recorded cost yet.");
  const W = 1080, rowH = 62, left = 40, right = 120, H = sizes.length * rowH + 26, values = list.map((k) => k.cost.usd);
  const lo = Math.floor(Math.log10(Math.min(...values))), hi = Math.max(lo + 1, Math.ceil(Math.log10(Math.max(...values))));
  const x = (v) => left + (Math.log10(v) - lo) / (hi - lo) * (W - left - right);
  const svg = h("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Cost of packages by planned size" });
  for (let e = lo; e <= hi; e++) svg.append(h("line.grid", { x1: x(10 ** e), x2: x(10 ** e), y1: 4, y2: H - 24 }), h("text", { x: x(10 ** e), y: H - 8, "text-anchor": "middle" }, 10 ** e < 0.01 ? "$" + 10 ** e : usd(10 ** e)));
  sizes.forEach((s, i) => {
    const mine = list.filter((k) => k.size === s), mid = i * rowH + rowH / 2, med = median(mine.map((k) => k.cost.usd));
    svg.append(h("text", { x: 8, y: mid + 4 }, s));
    mine.forEach((k, n) => svg.append(h("a", { svg: true, href: planHref(k.plan, "packages", k.id), "aria-label": `${k.title}: ${usd(k.cost.usd)}`,
      tip: `${planName(k.plan)} / ${k.id}\n${k.title}\n${usd(k.cost.usd)} · +${k.added} −${k.removed} lines` },
      h("circle.c1", { cx: x(k.cost.usd), cy: mid + ((n * 7) % 5 - 2) * 6, r: 5 }))));
    if (med) svg.append(h("line.med", { x1: x(med), x2: x(med), y1: mid - 24, y2: mid + 24 }), h("text", { x: W - right + 14, y: mid + 4 }, `median ${usd(med)}`));
  });
  return h("div", h("div.scroll", svg), h("details", h("summary", "Numbers"), table([["Size", (s) => s], ...[["Packages", (l) => l.length], ["Cheapest", (l) => usd(Math.min(...l))], ["Median", (l) => usd(median(l))], ["Most expensive", (l) => usd(Math.max(...l))]]
    .map(([label, f]) => [label, (s) => { const l = list.filter((k) => k.size === s).map((k) => k.cost.usd); return l.length ? f(l) : "–"; }, { num: true }])], sizes)));
}

/** Horizontal bars with their parts and the total: [{label, href, parts: [[key, value, tip]]}] */
function bars(list, keys) {
  const max = Math.max(...list.map((b) => sum(b.parts, (p) => p[1])));
  return h("div.bars", list.map((b) => [b.href ? h("a", { href: b.href }, b.label) : h("span", b.label),
    h("div.bar", b.parts.filter((p) => p[1] > 0).map((p) => h("i." + keys[p[0]][1], { style: `width:${100 * p[1] / max}%`, tip: `${keys[p[0]][0]}: ${usd(p[1])}` }))),
    h("span.n", usd(sum(b.parts, (p) => p[1])))]));
}

// --- overview ----------------------------------------------------------------------------------

function overview(tab, repo) {
  const plans = INDEX.plans.filter((p) => !repo || p.repo === repo), repos = INDEX.repos.filter((r) => !repo || r.key === repo);
  const done = plans.filter((p) => p.status === "done"), open = plans.filter((p) => p.status !== "done");
  const packages = plans.flatMap((p) => p.packages.map((k) => ({ ...k, plan: p })));
  const recent = (days, before = 0) => done.filter((p) => { const d = (Date.now() - Date.parse(p.finished)) / DAY; return d >= before && d < before + days; });
  const last = recent(30), previous = recent(30, 30), spent = sum(last, total), earlier = sum(previous, total);
  const perPackage = packages.filter((k) => k.status === "done" && k.cost).map((k) => k.cost.usd);
  const inbox = repos.flatMap((r) => r.inbox.map((e) => ({ ...e, repo: r }))).sort((a, b) => a.date < b.date ? 1 : -1);
  const audits = repos.flatMap((r) => r.audits.map((a) => ({ ...a, repo: r }))).sort((a, b) => a.at < b.at ? 1 : -1);
  const left = sum(open, (p) => p.packages.filter((k) => k.status === "open" || k.status === "blocked").length);

  const page = [h("div.tiles",
    tile("Finished in the last 30 days", plural(last.length, "plan"), previous.length ? `${previous.length} in the 30 days before` : null),
    tile("Their list price", usd(spent), earlier ? `${usd(earlier)} in the 30 days before` : "what it would cost by the token"),
    tile("Usual price of a package", usd(median(perPackage)), "median of all finished ones, without planning"),
    tile("Still to do", plural(left, "package"), `in ${plural(open.length, "open plan")}`))];

  const now = open.filter((p) => p.status === "started"), next = open.filter((p) => p.status === "parked").slice(0, 3), waiting = open.filter((p) => p.status === "waiting").slice(0, 3);
  const nowCard = card("Now", now.length + next.length + waiting.length ? h("div.items", [...now, ...next, ...waiting].map((p) => {
    const n = p.packages.filter((k) => k.status === "done" || k.status === "skipped").length, current = p.packages.find((k) => k.status === "open");
    return h("div.item", h("div.row", h("a.grow", { href: planHref(p) }, planName(p)), pill(p.status, p.high && p.status === "parked" ? "Parked, first" : null)),
      p.status === "started" && h("div.row.small", h("div.meter.grow", { title: `${n} of ${p.packages.length}` }, h("i", { style: `width:${100 * n / p.packages.length}%` })), h("span.n", `${n}/${p.packages.length}`)),
      h("div.dim.small", [!repo && REPOS[p.repo].name, p.status === "started" ? (current ? `next: ${current.id} ${current.title}` : "nothing open, finish it") : p.status === "waiting" ? `comes after ${p.waits.map((w) => { const q = INDEX.plans.find((x) => x.repo === p.repo && x.id === w); return q ? planName(q) : w; }).join(", ")}` : plural(p.packages.length, "package"),
        p.status === "started" && "last worked on " + age(p.seen)].filter(Boolean).join(" · ")));
  })) : none("Nothing is parked or in work."));

  const warnings = plans.flatMap((p) => p.flags.filter((f) => f.level === "warn").map((f) => [p, f])), fresh = warnings.filter(([, f]) => !f.acked), seen = warnings.filter(([, f]) => f.acked);
  const other = [
    ...repos.flatMap((r) => r.broken.map((b) => h("div.item", "⚠ ", h("b", r.name), ": ", b, h("div.dim.small", "Ask the skill cfq in this repository to repair the queue.")))),
    ...repos.filter((r) => r.auditDue).map((r) => h("div.item", "⚠ ", h("b", r.name), ": audit due", h("div.dim.small", `${plural(r.sinceAudit, "commit")} since the last one. The skills pfq and cfq start it.`))),
    ...now.filter((p) => Date.now() - Date.parse(p.seen) > 7 * DAY).map((p) => h("div.item", "⚠ ", h("a", { href: planHref(p) }, planName(p)), h("div.dim.small", `In work, but nothing happened since ${day(p.seen)}`)))];
  const attention = card("Needs attention", fresh.length + other.length ? h("div.items", other, fresh.slice(0, 8).map(([p, f]) => flagItem(p, f, true)), fresh.length > 8 && h("div.item.dim", `${fresh.length - 8} more, see the plans marked with ⚠`)) : none("Nothing."),
    seen.length > 0 && h("details", h("summary", `${seen.length} seen`), h("div.items", seen.map(([p, f]) => flagItem(p, f, true)))));
  page.push(h("div.two", nowCard, attention));

  const query = repo ? `?repo=${repo}` : "";
  const tabs = [["plans", `Plans (${plans.length})`], ["trends", "Trends"], ["inbox", `Inbox (${inbox.length})`], ["audits", `Audits (${audits.length})`], !repo && ["repos", `Repositories (${repos.length})`]].filter(Boolean);
  if (!tabs.some((t) => t[0] === tab)) tab = "plans";
  page.push(h("nav.tabs", { "aria-label": "Views" }, tabs.map(([id, label]) => h("a", { href: `#/${id}${query}`, "aria-current": id === tab ? "page" : null }, label))));

  if (tab === "plans") page.push(planTable(plans, repo));
  if (tab === "trends") page.push(...trends(done, packages));
  if (tab === "inbox") page.push(card(null, inbox.length ? table([["Date", (e) => day(e.date)], ...(repo ? [] : [["Repository", (e) => e.repo.name]]), ["Finding", (e) => markdown(e.text)]], inbox) : none("The inbox is empty.")));
  if (tab === "audits") page.push(card(null, audits.length ? table([["Date", (a) => day(a.at)], ...(repo ? [] : [["Repository", (a) => a.repo.name]]), ["Result", (a) => markdown(a.result)], ["Cost", (a) => dimCost(a.cost), { num: true }]], audits) : none("No audit yet.")));
  if (tab === "repos") page.push(card(null, table([
    ["Repository", (r) => h("a", { href: `#/?repo=${r.key}` }, r.name), { sort: (r) => r.name }],
    ["Open", (r) => r.open, { num: true, sort: (r) => r.open }], ["Done", (r) => r.done, { num: true, sort: (r) => r.done }],
    ["Inbox", (r) => r.inbox.length, { num: true, sort: (r) => r.inbox.length }], ["Problems", (r) => r.warn || "–", { num: true, sort: (r) => r.warn }],
    ["Commits since audit", (r) => r.sinceAudit + (r.auditDue ? " ⚠" : ""), { num: true, sort: (r) => r.sinceAudit }],
    ["List price", (r) => usd(r.usd), { num: true, sort: (r) => r.usd }], ["Last worked on", (r) => r.seen ? age(r.seen) : "–", { sort: (r) => r.seen }]],
  repos.map((r) => { const mine = plans.filter((p) => p.repo === r.key); return { ...r, open: mine.filter((p) => p.status !== "done").length, done: mine.filter((p) => p.status === "done").length, usd: sum(mine, total),
    warn: sum(mine, (p) => p.flags.filter((f) => f.level === "warn" && !f.acked).length) + r.broken.length, seen: mine.map((p) => p.seen).sort().pop() || "" }; }), { sorted: "Last worked on" })));
  return page;
}

let group = "all";
function planTable(plans, repo) {
  const host = h("div"), groups = { all: () => true, open: (p) => p.status !== "done", done: (p) => p.status === "done", unmerged: (p) => p.status === "done" && !p.merged, flagged: (p) => p.flags.some((f) => f.level === "warn" && !f.acked) };
  const labels = { all: "All", open: "Open", done: "Done", unmerged: "Not merged", flagged: "With problems" };
  const draw = () => {
    const words = search.value.trim().toLowerCase().replace(/^#/, "").split(/\s+/).filter(Boolean);
    const list = plans.filter(groups[group]).filter((p) => { const hay = `${p.id} ${p.title} ${p.goal} ${REPOS[p.repo].name} ${p.packages.map((k) => k.title).join(" ")}`.toLowerCase(); return words.every((w) => hay.includes(w)); });
    const order = { started: 4, parked: 3, waiting: 2, done: 1 };
    host.replaceChildren(card(null, list.length ? table([
      ["Plan", (p) => [h("a", { href: planHref(p) }, planName(p)), p.high && " ", p.high && pill("parked", "first"), h("div.goal", !repo && h("b", REPOS[p.repo].name + " "), p.goal.replace(/[`*]/g, ""))], { sort: (p) => p.number + p.title }],
      ["Status", (p) => [pill(p.status), p.status === "waiting" && h("div.dim.small", "after " + p.waits.map((w) => "#" + w.split("-")[0]).join(", ")), p.status === "done" && h("div.dim.small", p.merged ? "merged" : "not merged")], { sort: (p) => order[p.status] }],
      ["Packages", (p) => `${p.packages.filter((k) => k.status === "done" || k.status === "skipped").length}/${p.packages.length}`, { num: true, cls: "hide" }],
      ["Models", (p) => models(p.models), { cls: "hide" }],
      ["Planning", (p) => dimCost(p.plan), { num: true, cls: "hide", sort: (p) => p.plan.usd }], ["Implementation", (p) => dimCost(p.run), { num: true, sort: (p) => p.run.usd }],
      ["Notes", (p) => { const w = p.flags.filter((f) => f.level === "warn" && !f.acked).length, i = p.flags.filter((f) => f.level === "info").length; return h("span.n", { tip: p.flags.map((f) => (f.package ? f.package + ": " : "") + f.text).join("\n") || "none" }, w ? `⚠ ${w} ` : "", i ? `ℹ ${i}` : "", !w && !i && "–"); }, { sort: (p) => sum(p.flags, (f) => f.level === "warn" && !f.acked ? 1000 : 1) }],
      ["Last worked on", (p) => day(p.finished || p.seen), { sort: (p) => p.finished || p.seen }]], list, { sorted: "Last worked on", row: (tr, p) => {
        tr.classList.add("go");
        tr.addEventListener("click", (e) => { if (!e.target.closest("a, button")) location.hash = planHref(p); });
        return [tr];
      } }) : none(plans.length ? "No plan matches." : "No plans yet. The skill pfq makes one.")));
  };
  search.oninput = draw;
  draw();
  return h("div", choice(Object.keys(groups).map((g) => [g, `${labels[g]} (${plans.filter(groups[g]).length})`]), group, (g) => { group = g; draw(); }), host);
}

function trends(done, packages) {
  const view = h("div"), state = { by: "part", per: "plan", unit: "usd" };
  const parts = (list) => {
    const value = (c) => (c && c[state.unit]) || 0, all = {};
    for (const p of list) {
      if (state.by === "part") { all.planning = (all.planning || 0) + value(p.plan); all.run = (all.run || 0) + value(p.run); }
      else for (const [m, c] of Object.entries(p.models)) all[family(m)] = (all[family(m)] || 0) + value(c);
    }
    return all;
  };
  const draw = () => {
    const sorted = [...done].sort((a, b) => a.finished < b.finished ? -1 : 1), months = {};
    for (const p of sorted) (months[p.finished.slice(0, 7)] = months[p.finished.slice(0, 7)] || []).push(p);
    const keys = state.by === "part" ? { planning: ["Planning", "c1"], run: ["Implementation", "c2"] }
      : Object.fromEntries([...Object.keys(FAMILY), ...new Set(done.flatMap((p) => Object.keys(p.models).map(family)).filter((f) => !FAMILY[f]))].map((f) => [f, [f, modelClass(f)]]));
    const make = (label, name, href, list) => { const all = parts(list); return { label, name, href, parts: Object.keys(keys).map((k) => [k, all[k] || 0]) }; };
    view.replaceChildren(columns(state.per === "plan" ? sorted.slice(-60).map((p) => make(p.number || "·", planName(p), planHref(p), [p]))
      : Object.entries(months).map(([m, list]) => make(m, `${m}, ${plural(list.length, "plan")}`, null, list)), keys, state.unit === "usd" ? usd : tokens));
  };
  draw();
  const set = (k) => (v) => { state[k] = v; draw(); };
  const finished = packages.filter((k) => k.status === "done"), byModel = {};
  for (const k of finished) if (k.workers.length) (byModel[family(k.workers[0])] = byModel[family(k.workers[0])] || []).push(k);
  const share = (list, f) => Math.round(100 * list.filter(f).length / list.length) + " %";
  return [
    card("What finished plans cost", h("div.row", choice([["plan", "Per plan"], ["month", "Per month"]], "plan", set("per")), choice([["part", "Planning and implementation"], ["model", "By model"]], "part", set("by")), choice([["usd", "List price"], ["output", "Output tokens"]], "usd", set("unit"))), view),
    card("Planned size and real cost", h("p.dim", "Every dot is a finished package. If M costs no more than S, the sizes say little."), sizeChart(finished)),
    card("How well the worker models do", h("p.dim", "By the first model that worked on a package. Packages the orchestrator did itself are not counted."), Object.keys(byModel).length ? table([
      ["Model", (r) => key(modelClass(r[0]), r[0])], ["Packages", (r) => r[1].length, { num: true, sort: (r) => r[1].length }],
      ["First check green", (r) => share(r[1], (k) => k.greenFirst), { num: true }], ["Defects found by reading", (r) => share(r[1], (k) => k.defects > 0), { num: true }],
      ["Stronger model needed", (r) => share(r[1], (k) => k.workers.length > 1), { num: true }], ["Usual price", (r) => usd(median(r[1].filter((k) => k.cost).map((k) => k.cost.usd))), { num: true }],
      ["Usual time", (r) => span(median(r[1].map((k) => k.active || 0))), { num: true }]], Object.entries(byModel), { sorted: "Packages" }) : none("No worker has finished a package yet."))];
}

// --- plan --------------------------------------------------------------------------------------

function planPage(p, tab, open) {
  const repo = REPOS[p.repo] || {}, link = (id) => { const q = INDEX.plans.find((x) => x.repo === p.repo && x.id === id); return q ? h("a", { href: planHref(q) }, planName(q)) : h("span", id + " (missing)"); };
  const later = INDEX.plans.filter((x) => x.repo === p.repo && x.after.includes(p.id)), doneCount = p.packages.filter((k) => k.status === "done" || k.status === "skipped").length;
  const red = sum(p.packages, (k) => k.red), checks = sum(p.packages, (k) => k.checks), found = sum(p.packages, (k) => k.found.length), all = total(p);
  const facts = [["Branch", p.branch && h("code", p.branch)], ["", p.status === "done" && (p.merged ? `merged into ${repo.main}` : `not merged into ${repo.main || "the default branch"}`)],
    ["Comes after", p.after.length && p.after.map((id, i) => [i > 0 && ", ", link(id)])], ["Before", later.length && later.map((x, i) => [i > 0 && ", ", link(x.id)])], ["Tools", p.tools.join(", ")]].filter((f) => f[1]);
  const page = [
    h("p.small", h("a", { href: "#/" }, "All repositories"), " › ", h("a", { href: `#/?repo=${p.repo}` }, repo.name)),
    h("div.row", h("h1", planName(p)), pill(p.status), p.high && pill("parked", "first")),
    markdown(p.goal),
    h("div.row.small", facts.map(([k, v]) => h("span", k && h("span.dim", k + " "), v)), h("span.grow"), p.editor && h("a", { href: p.editor }, "Open folder"), copyButton("Copy path", p.folder)),
    h("div.tiles", { style: "margin-top:1rem" },
      tile("List price", usd(all), `planning ${cost(p.plan)}, implementation ${cost(p.run)}`),
      tile("Working time", span(p.plan.active + p.run.active), `planning ${span(p.plan.active)}, implementation ${span(p.run.active)}`),
      tile("Packages", `${doneCount}/${p.packages.length}`, p.finished ? `finished ${day(p.finished)}` : p.started ? `started ${day(p.started)}` : `parked ${day(p.parked)}`),
      tile("Checks", checks, `${red} red; reading found ${plural(found, "more defect")}`))];
  if (p.flags.length) {
    const warn = p.flags.filter((f) => f.level === "warn"), info = p.flags.filter((f) => f.level !== "warn");
    page.push(card(null, warn.length > 0 && h("div.items", warn.map((f) => flagItem(p, f))), info.length > 0 && h("details", { open: !warn.length && info.length < 4 }, h("summary", plural(info.length, "note")), h("div.items", info.map((f) => flagItem(p, f))))));
  }
  const tabs = [["packages", `Packages (${p.packages.length})`], ["cost", "Cost"], ["plan", "Plan"], ["history", "History"], p.finish && ["result", "Final review"]].filter(Boolean);
  if (!tabs.some((t) => t[0] === tab)) tab = "packages";
  page.push(h("nav.tabs", { "aria-label": "Views" }, tabs.map(([id, label]) => h("a", { href: planHref(p, id), "aria-current": id === tab ? "page" : null }, label))));
  page.push({ packages: () => packageTable(p, open, repo), cost: () => costTab(p), plan: () => card(null, markdown(p.text.replace(/^# .*\n/, ""))), history: () => historyTab(p, repo), result: () => card(null,
    h("h3", "What the reviewer found"), markdown(p.finish.review), h("h3", "Final check"), h("ul", p.finish.checks.map((c) => h("li", h("code", c)))), p.finish.untranslated && [h("h3", "Without translation"), h("p", p.finish.untranslated)]) }[tab]());
  return page;
}

const commitLink = (repo, sha) => sha && (repo.commitUrl ? h("a.mono", { href: repo.commitUrl + sha, target: "_blank", rel: "noopener" }, sha.slice(0, 8)) : h("code", sha.slice(0, 8)));

function packageTable(p, open, repo) {
  return card(null, table([
    ["Package", (k) => h("button.toggle", { "aria-expanded": "false" }, h("span.caret", "▸"), ` ${k.id} ${k.title}`)],
    ["Size", (k) => k.size || "–"], ["Status", (k) => [pill(k.status), k.note && h("div.dim.small", k.note)]],
    ["Worker", (k) => k.workers.length ? models(Object.fromEntries(k.workers.map((m) => [m, 1]))) : h("span.dim", k.status === "done" ? "orchestrator" : "–"), { cls: "hide" }],
    ["Lines", (k) => k.files ? `+${k.added} −${k.removed}` : "–", { num: true, cls: "hide" }], ["Checks", (k) => k.checks ? `${k.checks}${k.red ? `, ${k.red} red` : ""}` : "–", { num: true, cls: "hide" }],
    ["Time", (k) => span(k.active), { num: true, cls: "hide" }], ["List price", (k) => dimCost(k.cost), { num: true }]], p.packages, { row: (tr, k) => {
    const cell = h("td", { colspan: 8 }), more = h("tr", { hidden: true }, cell), button = tr.querySelector("button");
    const toggle = () => {
      const show = more.hidden;
      if (show && !cell.firstChild) cell.append(packageDetail(p, k, repo));
      more.hidden = !show;
      tr.classList.toggle("open", show);
      button.setAttribute("aria-expanded", String(show));
    };
    tr.classList.add("go");
    tr.addEventListener("click", (e) => { if (!e.target.closest("a")) toggle(); });
    if (k.id === open) { toggle(); setTimeout(() => tr.scrollIntoView({ block: "center" })); }
    return [tr, more];
  } }));
}

function packageDetail(p, k, repo) {
  const commits = k.history.filter((e) => e.event === "commit"), checks = k.history.filter((e) => e.event === "check");
  const files = commits.flatMap((e) => e.paths || []);
  return h("div.detail",
    h("div", h("h3", "What was planned"), k.needs.length > 0 && h("p.dim", "Needs " + k.needs.join(", ")), k.text ? markdown(k.text.replace(/^Needs:.*\n?/m, "")) : none("The plan says no more.")),
    h("div",
      commits.length > 0 && [h("h3", "What was done"), commits.map((e) => [h("p", commitLink(repo, e.commit || k.commit), " ", h("span.dim", moment(e.at))), e.message && markdown(e.message)])],
      k.found.length > 0 && [h("h3", "Found by reading the change"), h("ul", k.found.map((f) => h("li", inline(f))))],
      checks.length > 0 && [h("h3", "Checks"), h("ul", checks.map((e) => h("li", e.ok ? "✔ green" : "✖ red", h("span.dim", ` · ${moment(e.at)} · ${span(e.seconds)}${e.red ? " · new tests fail without the change" : ""}`),
        (e.ok ? e.commands || [] : e.failed).map((c) => h("div", h("code", c))))))],
      files.length > 0 && h("details", { open: files.length < 9 }, h("summary", plural(files.length, "file")), h("div.scroll", h("table", files.map(([name, added, removed]) => h("tr", h("td", h("code", name)), h("td.n", added === null ? "binary" : `+${added} −${removed}`))))))));
}

function costTab(p) {
  if (!p.usage.length) return card(null, none("No usage recorded."));
  const role = (r) => r.kind === "plan" ? "planning" : ROLES[r.role] ? r.role : "worker", keys = Object.fromEntries(Object.entries(ROLES).map(([k, [label, c]]) => [k, [label, "c" + c]]));
  const by = (list) => Object.keys(ROLES).map((k) => [k, sum(list.filter((r) => role(r) === k), (r) => r.usd)]), parts = by(p.usage).filter((x) => x[1] > 0), all = sum(parts, (x) => x[1]);
  const run = p.usage.filter((r) => r.kind === "run"), rest = run.filter((r) => !r.package);
  const list = [...p.packages.filter((k) => run.some((r) => r.package === k.id)).map((k) => ({ label: `${k.id} ${k.title}`, href: planHref(p, "packages", k.id), parts: by(run.filter((r) => r.package === k.id)) })),
    rest.length > 0 && { label: "Final review and end", parts: by(rest) }].filter(Boolean);
  const columnsOf = ["work", "package", "role", "agent", "model", "turns", "input", "read", "output", "usd"], tsv = [columnsOf.join("\t"), ...p.usage.map((r) => columnsOf.map((c) => c === "work" ? r.kind : r[c] ?? "").join("\t"))].join("\n");
  return h("div",
    all > 0 && card("Where the money went", h("div.seg", parts.map(([k, v]) => h("i." + keys[k][1], { style: `flex:${v} 0 0`, tip: `${keys[k][0]}: ${usd(v)}` }))),
      h("div.legend", parts.map(([k, v]) => h("span.key", h("i.dot." + keys[k][1]), keys[k][0], h("b", usd(v)), h("span.dim", Math.round(100 * v / all) + " %"))))),
    list.length > 0 && all > 0 && card("Price of each package", bars(list, keys)),
    card("Exact numbers", h("p.dim", "Input counts new and cached-for-later tokens; what is read from the cache is much cheaper. The list price is what the tokens would cost one by one; with a subscription you do not pay it."), table([
      ["Work", (r) => r.total ? "Total" : r.kind === "plan" ? "Planning" : r.package ? `Package ${r.package}` : "Review and end"], ["Who", (r) => r.total ? "" : [ROLES[r.role] ? ROLES[r.role][0] : r.role, r.agent && h("div.dim.small", r.agent)]],
      ["Model", (r) => r.total ? "" : key(modelClass(r.model), r.model)], ...[["Responses", "turns"], ["Input", "input"], ["From cache", "read"], ["Output", "output"]].map(([l, k]) => [l, (r) => tokens(r[k]), { num: true }]),
      ["List price", (r) => r.usd === null ? "unknown" : usd(r.usd), { num: true }]], [...p.usage, { total: true, turns: sum(p.usage, (r) => r.turns), input: sum(p.usage, (r) => r.input), read: sum(p.usage, (r) => r.read), output: sum(p.usage, (r) => r.output), usd: all }], { row: (tr, r) => { if (r.total) tr.classList.add("total"); return [tr]; } }),
      copyButton("Copy for a spreadsheet", tsv)));
}

function historyTab(p, repo) {
  const events = [...p.sessions.flatMap((s) => [[s.from, `${s.kind === "plan" ? "Planned" : "Started"} in ${s.host === "codex" ? "Codex" : "Claude Code"}`], s.kind === "run" && s.to !== s.from && !s.open && [s.to, "Session ended"]]).filter(Boolean),
    ...p.packages.flatMap((k) => k.history.map((e) => [e.at, h("span", h("a", { href: planHref(p, "packages", k.id) }, k.id), " ", { check: e.ok ? "✔ checks green" : "✖ checks red", commit: "committed", open: "reopened" }[e.event] || e.event, e.event === "commit" && [" ", commitLink(repo, e.commit || k.commit)], h("span.dim", e.note ? " — " + e.note : e.failed && e.failed.length ? " — " + e.failed.join(", ") : ""))])),
    p.finish && [p.finish.at, "Finished"]].filter(Boolean).sort((a, b) => a[0] < b[0] ? -1 : 1);
  let before = null;
  return card(null, table([["When", (e) => { const d = moment(e[0]), same = before === d; before = d; return h("span" + (same ? ".dim" : ""), d); }], ["What", (e) => e[1]]], events));
}

// --- start -------------------------------------------------------------------------------------

function load(name) {
  if (window.CFQ_DATA[name]) return Promise.resolve(window.CFQ_DATA[name]);
  return new Promise((done) => {
    const s = h("script", { onload: () => done(window.CFQ_DATA[name]), onerror: () => done(null) });
    s.src = `data/${name.split("/").map(encodeURIComponent).join("/")}.js`;
    document.head.append(s);
  });
}

async function render() {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?"), parts = path.split("/").map(decodeURIComponent);
  const isPlan = parts[0] === "plan", repo = isPlan ? parts[1] : new URLSearchParams(query).get("repo") || "", hash = location.hash;
  tip.hidden = true;
  search.oninput = null;
  repoSelect.replaceChildren(h("option", { value: "" }, "All repositories"), ...[...INDEX.repos].sort((a, b) => a.name.localeCompare(b.name)).map((r) => h("option", { value: r.key, selected: r.key === repo }, r.name)));
  let page;
  if (!window.CFQ_DATA) page = [none("No data. Run tools/report.py of the plugin cfq2.")];
  else if (isPlan) {
    const known = INDEX.plans.find((x) => x.repo === parts[1] && x.id === parts[2]);  // never a path from the address
    const p = known ? await load(`${known.repo}/${known.id}`) : null;
    if (hash !== location.hash) return;
    page = p ? planPage(p, parts[3], parts[4]) : [none("This plan does not exist (any more)."), h("a", { href: "#/" }, "Back to the overview")];
    document.title = p ? `${planName(p)} – cfq` : "cfq report";
  } else {
    page = overview(parts[0] || "plans", REPOS[repo] ? repo : "");
    document.title = (REPOS[repo] ? REPOS[repo].name + " – " : "") + "cfq report";
  }
  app.replaceChildren(...page);
}

repoSelect.addEventListener("change", () => { location.hash = repoSelect.value ? `#/?repo=${repoSelect.value}` : "#/"; });
search.addEventListener("keydown", (e) => { if (e.key === "Enter" && location.hash.startsWith("#/plan/")) location.hash = "#/"; });
document.addEventListener("keydown", (e) => { if (e.key === "/" && !/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) { e.preventDefault(); search.focus(); } });
let shown = null;
window.addEventListener("hashchange", async () => { const place = location.hash.split("/").slice(0, 4).join("/"), y = scrollY; await render(); scrollTo(0, place === shown ? y : 0); shown = place; });
shown = location.hash.split("/").slice(0, 4).join("/");
render();
