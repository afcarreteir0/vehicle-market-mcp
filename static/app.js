"use strict";
// MotAlert UI. Source is TypeScript; `npm run build` compiles it to app.js
// (the compiled app.js is committed, so you only need Node if you edit this file).
// ---------------------------------------------------------------- helpers
const $ = (id) => {
    const el = document.getElementById(id);
    if (!el)
        throw new Error(`#${id} missing`);
    return el;
};
/** Build an element. Children are added as text nodes, so scraped content can never inject HTML. */
function h(tag, props = {}, ...children) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(props))
        el.setAttribute(key, value);
    el.append(...children);
    return el;
}
async function api(path, init) {
    const res = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        ...init,
    });
    if (!res.ok) {
        let detail = res.statusText;
        try {
            const body = await res.json();
            detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
        }
        catch {
            /* not JSON */
        }
        throw new Error(detail);
    }
    return res.status === 204 ? undefined : (await res.json());
}
const euro = (n) => (n === null ? "—" : `${n.toLocaleString("pt-PT")} €`);
// ---------------------------------------------------------------- state
let searches = [];
let selectedId = null;
let pollTimer;
// ---------------------------------------------------------------- rendering
function describe(c) {
    const parts = [];
    if (c.location)
        parts.push(c.location);
    if (c.price_min !== null || c.price_max !== null) {
        parts.push(`${c.price_min ?? 0}–${c.price_max ?? "∞"} €`);
    }
    if (c.year_min !== null)
        parts.push(`${c.year_min}+`);
    if (c.mileage_max !== null)
        parts.push(`≤ ${c.mileage_max.toLocaleString("pt-PT")} km`);
    if (c.cc !== null)
        parts.push(`${c.cc} cc`);
    return parts.join(" · ") || "no extra filters";
}
function renderSearches() {
    const list = $("searches");
    list.replaceChildren();
    $("no-searches").hidden = searches.length > 0;
    for (const s of searches) {
        const running = s.status === "running";
        const runBtn = h("button", { class: "btn", type: "button" }, running ? "Running…" : "Run");
        runBtn.disabled = running;
        runBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            void runSearch(s.id);
        });
        const delBtn = h("button", { class: "btn danger", type: "button" }, "Delete");
        delBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            void deleteSearch(s.id);
        });
        const li = h("li", { class: s.id === selectedId ? "active" : "" }, h("div", { class: "s-title" }, s.criteria.brand), h("div", { class: "s-sub" }, describe(s.criteria)), h("div", { class: "s-actions" }, runBtn, delBtn, h("span", { class: `badge ${s.status}` }, s.status), h("span", { class: "badge" }, `${s.good_results} good / ${s.total_results}`)));
        li.addEventListener("click", () => selectSearch(s.id));
        list.append(li);
    }
}
function dealCard(r) {
    const { listing: l, deal: d } = r;
    const facts = [l.year, l.kms !== null ? `${l.kms.toLocaleString("pt-PT")} km` : null, l.location]
        .filter((x) => x !== null && x !== "")
        .join(" · ");
    const pills = h("div", { class: "scores" }, h("span", { class: "pill score" }, `Score ${d.score}/100`), h("span", { class: "pill" }, `Confidence ${d.confidence}%`));
    if (d.deal_type)
        pills.append(h("span", { class: "pill" }, d.deal_type));
    for (const flag of d.risk_flags)
        pills.append(h("span", { class: "pill risk" }, `⚠ ${flag}`));
    const card = h("article", { class: r.qualifies ? "deal" : "deal weak" }, h("div", { class: "deal-top" }, h("div", { class: "deal-title" }, l.title), h("div", { class: "deal-price" }, euro(l.price))), h("div", { class: "facts" }, facts), pills, h("p", { class: "reason" }, d.reason));
    // Only ever link to https URLs (the link comes from scraped data).
    if (l.link.startsWith("https://")) {
        card.append(h("a", { href: l.link, target: "_blank", rel: "noopener noreferrer" }, "View ad on OLX →"));
    }
    return card;
}
async function renderResults() {
    const box = $("results");
    const search = searches.find((s) => s.id === selectedId);
    if (!search) {
        box.replaceChildren();
        $("results-title").textContent = "Results";
        $("run-message").textContent = "";
        $("no-results").hidden = false;
        return;
    }
    $("results-title").textContent = `Results — ${search.criteria.brand}`;
    $("run-message").textContent = search.message
        ? `${search.message}${search.last_run_at ? ` (last run ${new Date(search.last_run_at).toLocaleString("pt-PT")})` : ""}`
        : "Not run yet.";
    const all = $("show-all").checked;
    const results = await api(`/api/searches/${search.id}/results?all=${all}`);
    box.replaceChildren(...results.map(dealCard));
    const empty = $("no-results");
    empty.hidden = results.length > 0;
    empty.textContent =
        search.status === "running"
            ? "Working on it…"
            : search.last_run_at
                ? "No good deals found (try lowering the minimum score, or tick “show non-qualifying”)."
                : "Press Run to search OLX.";
}
// ---------------------------------------------------------------- actions
async function refresh() {
    searches = await api("/api/searches");
    if (selectedId !== null && !searches.some((s) => s.id === selectedId))
        selectedId = null;
    if (selectedId === null && searches.length > 0)
        selectedId = searches[0].id;
    renderSearches();
    await renderResults();
    // Poll while something is running.
    window.clearTimeout(pollTimer);
    if (searches.some((s) => s.status === "running")) {
        pollTimer = window.setTimeout(() => void refresh(), 2000);
    }
}
function selectSearch(id) {
    selectedId = id;
    renderSearches();
    void renderResults();
}
async function runSearch(id) {
    try {
        await api(`/api/searches/${id}/run`, { method: "POST" });
    }
    catch (err) {
        alert(err.message);
    }
    selectedId = id;
    await refresh();
}
async function deleteSearch(id) {
    if (!confirm("Delete this search and its results?"))
        return;
    await api(`/api/searches/${id}`, { method: "DELETE" });
    await refresh();
}
function readCriteria(form) {
    const data = new FormData(form);
    const text = (k) => String(data.get(k) ?? "").trim();
    const num = (k) => {
        const v = text(k);
        return v === "" ? null : Number(v);
    };
    return {
        name: "",
        brand: text("brand"),
        location: text("location"),
        price_min: num("price_min"),
        price_max: num("price_max"),
        year_min: num("year_min"),
        mileage_max: num("mileage_max"),
        cc: num("cc"),
        min_score: num("min_score") ?? 70,
        min_confidence: num("min_confidence") ?? 65,
        max_results: 10,
        email: text("email"),
    };
}
async function onSubmit(ev) {
    ev.preventDefault();
    const form = ev.target;
    const error = $("form-error");
    error.hidden = true;
    try {
        const created = await api("/api/searches", {
            method: "POST",
            body: JSON.stringify(readCriteria(form)),
        });
        selectedId = created.id;
        form.reset();
        await refresh();
    }
    catch (err) {
        error.textContent = err.message;
        error.hidden = false;
    }
}
async function loadHealth() {
    try {
        const hl = await api("/api/health");
        $("health").replaceChildren("LLM: ", h("b", {}, hl.llm.startsWith("heuristic") ? "rule-based fallback" : hl.llm), " · Email: ", h("b", {}, hl.email_configured ? "on" : "off"));
    }
    catch {
        $("health").textContent = "backend unreachable";
    }
}
// ---------------------------------------------------------------- start
$("search-form").addEventListener("submit", (e) => void onSubmit(e));
$("show-all").addEventListener("change", () => void renderResults());
void loadHealth();
void refresh();
