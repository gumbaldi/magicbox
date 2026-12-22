// Draws every page of a built report without a browser: node render_report.js <report folder>.
// Prints {pages, errors, text}. Only what app.js uses of the DOM is imitated here.
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm");
const dir = process.argv[2], errors = [], ids = {}, listeners = {};

class Node {
  constructor(tag, text) { this.tag = tag; this.text = text; this.childNodes = []; this.attributes = {}; this.style = {}; this.on = {}; this.value = ""; }
  append(...list) { for (const c of list) this.childNodes.push(c instanceof Node ? c : new Node("#text", String(c))); }
  replaceChildren(...list) { this.childNodes = []; this.append(...list); }
  replaceWith() {}
  setAttribute(k, v) { this.attributes[k] = String(v); }
  addEventListener(k, f) { (this.on[k] = this.on[k] || []).push(f); }
  get firstChild() { return this.childNodes[0]; }
  get textContent() { return this.tag === "#text" ? this.text : this.childNodes.map((c) => c.textContent).join(" "); }
  set textContent(t) { this.replaceChildren(t); }
  get classList() { return { add() {}, toggle() {} }; }
  all() { return [this, ...this.childNodes.flatMap((c) => c.all())]; }
  querySelector(tag) { return this.all().find((n) => n.tag === tag); }
  closest() { return null; }
  scrollIntoView() {}
}
for (const id of ["app", "tip", "search", "repo"]) ids[id] = new Node(id);
const location = { hash: "" };
const document = {
  createElement: (t) => new Node(t), createElementNS: (_, t) => new Node(t), getElementById: (id) => ids[id], addEventListener() {},
  head: { append(s) { run(path.join(dir, s.src)); s.on.load[0](); } },
};
const window = { addEventListener: (k, f) => { listeners[k] = f; } };
const context = vm.createContext({ window, document, location, Node, console, URLSearchParams, Date, scrollY: 0, scrollTo() {}, innerWidth: 1000, innerHeight: 800, setTimeout: (f) => f(), navigator: {} });
const run = (file) => vm.runInContext(fs.readFileSync(file, "utf8"), context, file);

(async () => {
  run(path.join(dir, "data", "index.js"));
  run(path.join(dir, "app.js"));
  const index = window.CFQ_DATA.index, repos = ["", ...index.repos.map((r) => `?repo=${r.key}`)];
  const pages = [...repos.flatMap((r) => ["plans", "trends", "inbox", "audits", "repos"].map((t) => `#/${t}${r}`)),
    ...index.plans.flatMap((p) => ["packages", "cost", "plan", "history", "result", ...p.packages.map((k) => `packages/${k.id}`)].map((t) => `#/plan/${p.repo}/${p.id}/${t}`))];
  const text = {};
  for (const page of pages) {
    location.hash = page;
    try {
      await listeners.hashchange();
      text[page] = ids.app.textContent;
      for (const n of ids.app.all()) if (["script", "img", "iframe"].includes(n.tag) || /^javascript:/i.test(n.attributes.href || "")) errors.push(`${page}: <${n.tag}>`);
      for (const b of ids.app.all().filter((n) => n.tag === "button" && n.on.click)) b.on.click[0]({ target: b });  // switches, sorting, folding
    } catch (e) { errors.push(`${page}: ${e.stack}`); }
  }
  const append = document.head.append;
  document.head.append = (s) => { errors.push(`loaded from the address: ${s.src}`); append(s); };
  location.hash = "#/plan/..%2F..%2Fevil/x";
  await listeners.hashchange();
  console.log(JSON.stringify({ pages: pages.length, errors, text }));
})();
