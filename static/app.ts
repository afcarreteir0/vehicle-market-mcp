// MotAlert UI. Source is TypeScript; `npm run build` compiles it to app.js
// (the compiled app.js is committed, so you only need Node if you edit this file).

type VehicleType = "car" | "motorcycle";

interface Criteria {
  name: string;
  vehicle_type: VehicleType;
  brand: string;
  model: string;
  location: string;
  price_min: number | null;
  price_max: number | null;
  year_min: number | null;
  mileage_max: number | null;
  cc: number | null;
  max_results: number;
  email: string;
}

interface Search {
  id: number;
  criteria: Criteria;
  last_run_at: string | null;
  status: "idle" | "running" | "done" | "error";
  message: string;
  total_results: number;
}

interface Listing {
  title: string;
  link: string;
  price: number | null;
  year: number | null;
  kms: number | null;
  location: string;
}

interface Result {
  listing: Listing;
  emailed: boolean;
}

interface Health {
  email_configured: boolean;
}

// ---------------------------------------------------------------- helpers
const $ = <T extends HTMLElement>(id: string): T => {
  const el = document.getElementById(id);
  if (!el) throw new Error(`#${id} missing`);
  return el as T;
};

/** Build an element. Children are added as text nodes, so scraped content can never inject HTML. */
function h(tag: string, props: Record<string, string> = {}, ...children: (Node | string)[]): HTMLElement {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) el.setAttribute(key, value);
  el.append(...children);
  return el;
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

const euro = (n: number | null): string => (n === null ? "—" : `${n.toLocaleString("pt-PT")} €`);

// ---------------------------------------------------------------- state
let searches: Search[] = [];
let selectedId: number | null = null;
let pollTimer: number | undefined;

// ---------------------------------------------------------------- rendering
// Searches saved before cars existed have no vehicle_type / model.
const searchTitle = (c: Criteria): string =>
  `${c.vehicle_type === "car" ? "🚗" : "🏍️"} ${[c.brand, c.model].filter(Boolean).join(" ")}`;

function describe(c: Criteria): string {
  const parts: string[] = [];
  if (c.location) parts.push(c.location);
  if (c.price_min !== null || c.price_max !== null) {
    parts.push(`${c.price_min ?? 0}–${c.price_max ?? "∞"} €`);
  }
  if (c.year_min !== null) parts.push(`${c.year_min}+`);
  if (c.mileage_max !== null) parts.push(`≤ ${c.mileage_max.toLocaleString("pt-PT")} km`);
  if (c.cc !== null) parts.push(`${c.cc} cc`);
  return parts.join(" · ") || "no extra filters";
}

function renderSearches(): void {
  const list = $("searches");
  list.replaceChildren();
  $("no-searches").hidden = searches.length > 0;

  for (const s of searches) {
    const running = s.status === "running";
    const runBtn = h("button", { class: "btn", type: "button" }, running ? "Running…" : "Run");
    (runBtn as HTMLButtonElement).disabled = running;
    runBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      void runSearch(s.id);
    });

    const delBtn = h("button", { class: "btn danger", type: "button" }, "Delete");
    delBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      void deleteSearch(s.id);
    });

    const li = h(
      "li",
      { class: s.id === selectedId ? "active" : "" },
      h("div", { class: "s-title" }, searchTitle(s.criteria)),
      h("div", { class: "s-sub" }, describe(s.criteria)),
      h(
        "div",
        { class: "s-actions" },
        runBtn,
        delBtn,
        h("span", { class: `badge ${s.status}` }, s.status),
        h("span", { class: "badge" }, `${s.total_results} ads`),
      ),
    );
    li.addEventListener("click", () => selectSearch(s.id));
    list.append(li);
  }
}

function adCard({ listing: l }: Result): HTMLElement {
  const facts = [l.year, l.kms !== null ? `${l.kms.toLocaleString("pt-PT")} km` : null, l.location]
    .filter((x) => x !== null && x !== "")
    .join(" · ");

  const card = h(
    "article",
    { class: "deal" },
    h("div", { class: "deal-top" }, h("div", { class: "deal-title" }, l.title), h("div", { class: "deal-price" }, euro(l.price))),
    h("div", { class: "facts" }, facts),
  );
  // Only ever link to https URLs (the link comes from scraped data).
  if (l.link.startsWith("https://")) {
    card.append(h("a", { href: l.link, target: "_blank", rel: "noopener noreferrer" }, `View ad on ${l.link.includes("standvirtual.com") ? "Standvirtual" : "OLX"} →`));
  }
  return card;
}

async function renderResults(): Promise<void> {
  const box = $("results");
  const search = searches.find((s) => s.id === selectedId);
  if (!search) {
    box.replaceChildren();
    $("results-title").textContent = "Results";
    $("run-message").textContent = "";
    $("no-results").hidden = false;
    return;
  }

  $("results-title").textContent = `Results — ${searchTitle(search.criteria)}`;
  $("run-message").textContent = search.message
    ? `${search.message}${search.last_run_at ? ` (last run ${new Date(search.last_run_at).toLocaleString("pt-PT")})` : ""}`
    : "Not run yet.";

  const results = await api<Result[]>(`/api/searches/${search.id}/results`);
  box.replaceChildren(...results.map(adCard));

  const empty = $("no-results");
  empty.hidden = results.length > 0;
  empty.textContent =
    search.status === "running"
      ? "Working on it…"
      : search.last_run_at
        ? "No ads found. Try fewer filters."
        : "Press Run to search OLX and Standvirtual.";
}

// ---------------------------------------------------------------- actions
async function refresh(): Promise<void> {
  searches = await api<Search[]>("/api/searches");
  if (selectedId !== null && !searches.some((s) => s.id === selectedId)) selectedId = null;
  if (selectedId === null && searches.length > 0) selectedId = searches[0].id;
  renderSearches();
  await renderResults();

  // Poll while something is running.
  window.clearTimeout(pollTimer);
  if (searches.some((s) => s.status === "running")) {
    pollTimer = window.setTimeout(() => void refresh(), 2000);
  }
}

function selectSearch(id: number): void {
  selectedId = id;
  renderSearches();
  void renderResults();
}

async function runSearch(id: number): Promise<void> {
  try {
    await api(`/api/searches/${id}/run`, { method: "POST" });
  } catch (err) {
    alert((err as Error).message);
  }
  selectedId = id;
  await refresh();
}

async function deleteSearch(id: number): Promise<void> {
  if (!confirm("Delete this search and its results?")) return;
  await api(`/api/searches/${id}`, { method: "DELETE" });
  await refresh();
}

function readCriteria(form: HTMLFormElement): Criteria {
  const data = new FormData(form);
  const text = (k: string): string => String(data.get(k) ?? "").trim();
  const num = (k: string): number | null => {
    const v = text(k);
    return v === "" ? null : Number(v);
  };
  return {
    name: "",
    vehicle_type: text("vehicle_type") as VehicleType,
    brand: text("brand"),
    model: text("model"),
    location: text("location"),
    price_min: num("price_min"),
    price_max: num("price_max"),
    year_min: num("year_min"),
    mileage_max: num("mileage_max"),
    cc: num("cc"),
    max_results: 10,
    email: text("email"),
  };
}

async function onSubmit(ev: Event): Promise<void> {
  ev.preventDefault();
  const form = ev.target as HTMLFormElement;
  const error = $("form-error");
  error.hidden = true;
  try {
    const created = await api<Search>("/api/searches", {
      method: "POST",
      body: JSON.stringify(readCriteria(form)),
    });
    selectedId = created.id;
    form.reset();
    await refresh();
  } catch (err) {
    error.textContent = (err as Error).message;
    error.hidden = false;
  }
}

async function loadHealth(): Promise<void> {
  try {
    const hl = await api<Health>("/api/health");
    $("health").replaceChildren(
      "Email: ",
      h("b", {}, hl.email_configured ? "on" : "off"),
    );
  } catch {
    $("health").textContent = "backend unreachable";
  }
}

// ---------------------------------------------------------------- start
$("search-form").addEventListener("submit", (e) => void onSubmit(e));
void loadHealth();
void refresh();
