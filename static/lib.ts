// Shared by every page: DOM, HTTP and formatting helpers. Plain global scripts, no bundler.
// Source is TypeScript; `npm run build` compiles static/*.ts (the .js files are committed).

type VehicleType = "car" | "motorcycle";

/** A search as it appears in the page's address. Values are text; numbers are digits only. */
const QUERY_KEYS = [
  "vehicle_type", "brand", "model", "region", "city", "price_min", "price_max", "year_min", "year_max",
  "mileage_max", "fuel", "transmission", "seller_type", "cc",
] as const;
type QueryKey = (typeof QUERY_KEYS)[number];
type Query = Partial<Record<QueryKey, string>>;

interface Item {
  slug: string;
  name: string;
}

const $ = <T extends HTMLElement>(id: string): T => {
  const el = document.getElementById(id);
  if (!el) throw new Error(`#${id} missing`);
  return el as T;
};

type Child = Node | string | null | false | undefined;

/** Build an element. Text is added as text nodes, so scraped content can never inject HTML. */
function h(tag: string, props: Record<string, string | ((ev: Event) => void)> = {}, ...children: Child[]): HTMLElement {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (typeof value === "function") el.addEventListener(name, value);
    else el.setAttribute(name, value);
  }
  el.append(...children.filter((c): c is Node | string => c !== null && c !== undefined && c !== false && c !== ""));
  return el;
}

const button = (label: string, className: string, onClick: () => void): HTMLButtonElement =>
  h("button", { type: "button", class: className, click: onClick }, label) as HTMLButtonElement;

/** An error the API explained: `suggestions` are names it thinks were meant. */
class ApiFailure extends Error {
  constructor(message: string, readonly status: number, readonly code = "", readonly suggestions: string[] = []) {
    super(message);
  }
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiFailure("Não consigo ligar ao servidor do MotoRadar. Verifica se está a funcionar.", 0);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    if (body?.error) throw new ApiFailure(body.error.message, res.status, body.error.code, body.error.suggestions);
    const detail = Array.isArray(body?.detail)
      ? body.detail.map((d: { loc: string[]; msg: string }) => `${d.loc[d.loc.length - 1]}: ${d.msg}`).join(". ")
      : body?.detail;
    throw new ApiFailure(detail ?? res.statusText, res.status);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

// ---------------------------------------------------------------- formatting
/** 12000 -> "12.000". Not toLocaleString: pt-PT leaves four-digit numbers ungrouped, which misaligns columns. */
const number = (n: number): string => String(Math.round(n)).replace(/\B(?=(\d{3})+$)/g, ".");
const euro = (n: number): string => `${number(n)} €`;
const km = (n: number): string => `${number(n)} km`;
const count = (n: number, one: string, many = `${one}s`): string => `${number(n)} ${n === 1 ? one : many}`;
const pad = (n: number): string => String(n).padStart(2, "0");

/** The API speaks in stable English ids; this is how each one reads in Portuguese. */
const WORDS: Record<string, string> = {
  petrol: "gasolina", diesel: "gasóleo", electric: "elétrico", hybrid: "híbrido", plugin_hybrid: "híbrido plug-in", lpg: "GPL", cng: "GNC", hydrogen: "hidrogénio",
  manual: "manual", automatic: "automática", automatic_dct: "automática (DCT)", automatic_cvt: "automática (CVT)",
  city_car: "citadino", small_city_car: "citadino pequeno", hatchback: "utilitário", sedan: "berlina", estate: "carrinha", suv: "SUV", mpv: "monovolume",
  coupe: "coupé", convertible: "descapotável", naked: "naked", supersport: "supersport", sport_touring: "sport-touring", touring: "touring", trail: "trail",
  enduro: "enduro", cruiser: "cruiser", scooter: "scooter", motorcycle_125: "classe 125 cc", classic_national: "clássica", quad: "quad", trike: "triciclo",
  utility: "utilitária",
  private: "particular", dealer: "profissional", national: "nacional", imported: "importado",
  yellow: "amarelo", blue: "azul", beige: "bege", white: "branco", brown: "castanho", grey: "cinzento", gold: "dourado", orange: "laranja",
  silver: "prateado", black: "preto", purple: "roxo", green: "verde", red: "vermelho", anthracite: "antracite", other: "outra",
};
const word = (value: string): string => WORDS[value] ?? value.replace(/_/g, " ");
const capital = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

function ago(iso: string): string {
  const minutes = Math.max(0, (Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "agora mesmo";
  if (minutes < 60) return `há ${Math.round(minutes)} min`;
  if (minutes < 60 * 24) return `há ${Math.round(minutes / 60)} h`;
  const days = Math.round(minutes / 60 / 24);
  if (days < 60) return days === 1 ? "ontem" : `há ${days} dias`;
  if (days < 700) {
    const months = Math.round(days / 30);
    return months === 1 ? "há 1 mês" : `há ${months} meses`;
  }
  const years = Math.round(days / 365);
  return years === 1 ? "há 1 ano" : `há ${years} anos`;
}
const day = (iso: string): string => new Date(iso).toLocaleDateString("pt-PT", { day: "numeric", month: "long", year: "numeric" });
const dayTime = (iso: string): string => `${day(iso)}, ${new Date(iso).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" })}`;

// ---------------------------------------------------------------- the search, in other forms
/** The same search as parameters of GET /api/v1/listings. */
function toApiParams(q: Query): URLSearchParams {
  const params = new URLSearchParams();
  for (const name of QUERY_KEYS) if (q[name] && name !== "cc") params.set(name, q[name]!);
  if (q.cc) {
    // Cars advertise the exact size (1968 for a "2000"). Same rule as the API, so a link and a search agree.
    const tolerance = q.vehicle_type === "motorcycle" ? 0 : 60;
    params.set("displacement_min", String(Math.max(0, Number(q.cc) - tolerance)));
    params.set("displacement_max", String(Number(q.cc) + tolerance));
  }
  return params;
}

function toPageUrl(q: Query): string {
  const params = new URLSearchParams();
  for (const name of QUERY_KEYS) if (q[name]) params.set(name, q[name]!);
  return `/?${params}`;
}

/** A small number plate that stands for a search. */
function miniPlate(q: Query, href?: string): HTMLElement {
  const what = [q.brand, q.model].filter(Boolean).join(" – ");
  return h(
    href ? "a" : "span",
    href ? { class: "mini", href, "data-link": "" } : { class: "mini" },
    h("span", { class: "mini-eu", "aria-hidden": "true" }, "P"),
    h("span", { class: "mini-what" }, what),
    q.year_min && h("span", { class: "mini-yy", "aria-hidden": "true" }, q.year_min.slice(-2)),
  );
}

async function copyText(text: string, control: HTMLElement): Promise<void> {
  const label = control.textContent ?? "";
  try {
    await navigator.clipboard.writeText(text);
    control.textContent = "Copiado";
  } catch {
    control.textContent = "Seleciona o texto e copia-o";
  }
  window.setTimeout(() => (control.textContent = label), 1800);
}

/** Searches offered to someone who has none yet. */
const STARTERS: { query: Query; note: string }[] = [
  { query: { vehicle_type: "car", brand: "Renault", model: "Clio", year_min: "2013" }, note: "Todo o país, desde 2013" },
  {
    query: { vehicle_type: "car", brand: "BMW", model: "116", year_min: "2013", region: "lisboa", mileage_max: "150000" },
    note: "Lisboa, até 150.000 km",
  },
  { query: { vehicle_type: "motorcycle", brand: "Yamaha", model: "MT-07" }, note: "Mota, qualquer ano" },
];
