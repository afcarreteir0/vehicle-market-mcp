// Run with: node --test tests/test_agents_ui.cjs
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");
const script = readFileSync(path.join(__dirname, "../static/agents.js"), "utf8");

function demo() {
  const elements = new Map(), picks = [], requests = [], copies = [];
  function element(tag = "") {
    return {
      tag, textContent: "", children: [], disabled: false, listeners: {},
      addEventListener(name, fn) { this.listeners[name] = fn; },
      append(...children) { this.children.push(...children); },
      replaceChildren(...children) { this.children = children; },
    };
  }
  function $(id) {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  }
  $("run").textContent = "Executar";
  $("run-state").textContent = "Ainda nada executado.";
  const context = {
    STARTERS: [
      { query: { vehicle_type: "car", model: "Clio" }, note: "" },
      { query: { vehicle_type: "motorcycle", model: "MT-07" }, note: "" },
    ],
    URLSearchParams, location: { origin: "http://localhost" }, performance: { now: () => 0 },
    $, h(tag, props, ...children) {
      const el = element(tag);
      el.append(...children);
      if (tag === "input") picks.push(el);
      return el;
    },
    miniPlate: () => "", count: (n) => String(n),
    toApiParams: (q) => new URLSearchParams(q),
    document: { createTextNode: (text) => text, querySelectorAll: () => [] },
    api(url) { return new Promise((resolve, reject) => requests.push({ url, resolve, reject })); },
    copyText: (text) => copies.push(text),
  };
  vm.runInNewContext(script, context);
  return {
    $, requests, copies,
    select(i) { picks[i].listeners.change(); },
    run() { return $("run").listeners.click(); },
    copy() { $("copy-curl").listeners.click(); },
    answer() { return JSON.stringify($("answer").children); },
  };
}

const result = (model) => ({ meta: { total: 1 }, model });

test("switching after a completed result clears answer, status and rerun label", async () => {
  const ui = demo();
  const first = ui.run();
  ui.requests[0].resolve(result("Clio"));
  await first;
  assert.match(ui.answer(), /Clio/);
  ui.select(1);
  ui.copy();
  assert.match(ui.$("call").textContent, /motorcycle/);
  assert.match(ui.copies[0], /vehicle_type=motorcycle/);
  assert.equal(ui.answer(), "[]");
  assert.equal(ui.$("run-state").textContent, "Ainda nada executado.");
  assert.equal(ui.$("run").textContent, "Executar");
  assert.equal(ui.$("run").disabled, false);
});

test("late old success cannot overwrite an active motorcycle request", async () => {
  const ui = demo();
  const first = ui.run();
  ui.select(1);
  const second = ui.run();
  assert.match(ui.requests[1].url, /vehicle_type=motorcycle/);
  ui.requests[0].resolve(result("Clio"));
  await first;
  assert.equal(ui.answer(), "[]");
  assert.equal(ui.$("run").disabled, true);
  assert.match(ui.$("run-state").textContent, /A ler/);
  ui.requests[1].resolve(result("MT-07"));
  await second;
  assert.match(ui.answer(), /MT-07/);
  assert.equal(ui.$("run").disabled, false);
});

test("late old failure cannot overwrite the newer completed answer", async () => {
  const ui = demo();
  const first = ui.run();
  ui.select(1);
  const second = ui.run();
  ui.requests[1].resolve(result("MT-07"));
  await second;
  const state = ui.$("run-state").textContent;
  ui.requests[0].reject(new Error("old error"));
  await first;
  assert.match(ui.answer(), /MT-07/);
  assert.equal(ui.$("run-state").textContent, state);
  assert.equal(ui.$("run").disabled, false);
});

test("switching away and back still invalidates the first request", async () => {
  const ui = demo();
  const first = ui.run();
  ui.select(1);
  ui.select(0);
  ui.requests[0].resolve(result("Clio"));
  await first;
  assert.equal(ui.answer(), "[]");
  assert.equal(ui.$("run").disabled, false);
});

test("current error permits retry, and rerunning clears previous output", async () => {
  const ui = demo();
  let active = ui.run();
  ui.requests[0].reject(new Error("current error"));
  await active;
  assert.equal(ui.$("run-state").textContent, "current error");
  assert.equal(ui.$("run").disabled, false);
  active = ui.run();
  ui.requests[1].resolve(result("Clio"));
  await active;
  assert.match(ui.answer(), /Clio/);
  active = ui.run();
  assert.equal(ui.answer(), "[]");
  ui.requests[2].resolve(result("Clio"));
  await active;
  assert.match(ui.answer(), /Clio/);
});
