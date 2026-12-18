// The search form, drawn as a number plate: blue = where, white = what, yellow = first registered from.

const form = $<HTMLFormElement>("search");
const plate = $("plate");
const field = (name: string): HTMLInputElement & HTMLSelectElement => form.elements.namedItem(name) as HTMLInputElement & HTMLSelectElement;

let regions: Item[] = [];

const vehicle = (): VehicleType => (form.elements.namedItem("vehicle_type") as RadioNodeList).value as VehicleType;

// ---------------------------------------------------------------- brand and model names
const catalogue = new Map<string, Promise<Item[]>>();

function names(path: string, list: "brands" | "models"): Promise<Item[]> {
  let found = catalogue.get(path);
  if (!found) {
    found = api<Record<string, Item[]>>(path).then((r) => r[list]);
    found.catch(() => catalogue.delete(path)); // not kept, so it is tried again
    catalogue.set(path, found);
  }
  return found;
}
const brandItems = (): Promise<Item[]> => names(`/api/v1/catalog/brands?vehicle_type=${vehicle()}`, "brands");
const modelItems = (): Promise<Item[]> => {
  const brand = field("brand").value.trim();
  if (!brand) return Promise.resolve([]);
  return names(`/api/v1/catalog/models?${new URLSearchParams({ vehicle_type: vehicle(), brand })}`, "models");
};

const plain = (text: string): string => text.normalize("NFD").replace(/[^a-zA-Z0-9]/g, "").toLowerCase();

/** A text field with suggestions (the ARIA combobox pattern). Free text stays allowed: the API resolves "vw" and "MT07". */
class Combo {
  private list = h("ul", { class: "options", role: "listbox", hidden: "" });
  private shown: Item[] = [];
  private active = -1;

  constructor(readonly input: HTMLInputElement, private items: () => Promise<Item[]>, private picked: () => void) {
    this.list.id = `${input.id}-options`;
    input.after(this.list);
    for (const [k, v] of Object.entries({ role: "combobox", "aria-expanded": "false", "aria-controls": this.list.id, "aria-autocomplete": "list" })) {
      input.setAttribute(k, v);
    }
    input.addEventListener("input", () => void this.open());
    input.addEventListener("click", () => void this.open());
    input.addEventListener("blur", () => this.close());
    input.addEventListener("keydown", (ev) => this.key(ev));
    this.list.addEventListener("pointerdown", (ev) => ev.preventDefault()); // keep the focus in the field
    this.list.addEventListener("click", (ev) => {
      const li = (ev.target as HTMLElement).closest("li");
      if (li) this.pick(Number(li.dataset.i));
    });
  }

  private async open(): Promise<void> {
    const items = await this.items().catch(() => [] as Item[]);
    if (document.activeElement !== this.input) return;
    const typed = plain(this.input.value);
    const exact = items.some((i) => plain(i.name) === typed);
    const starts = items.filter((i) => plain(i.name).startsWith(typed));
    const inside = typed.length > 1 ? items.filter((i) => !starts.includes(i) && plain(i.name).includes(typed)) : [];
    this.shown = exact && starts.length === 1 ? [] : [...starts, ...inside].slice(0, 60);
    this.active = -1;
    this.list.replaceChildren(
      ...this.shown.map((item, i) => h("li", { role: "option", id: `${this.list.id}-${i}`, "data-i": String(i), "aria-selected": "false" }, item.name)),
    );
    this.toggle(this.shown.length > 0);
  }

  private toggle(open: boolean): void {
    this.list.hidden = !open;
    this.input.setAttribute("aria-expanded", String(open));
    if (!open) this.input.removeAttribute("aria-activedescendant");
  }

  close(): void {
    this.toggle(false);
  }

  private move(step: number): void {
    const options = this.list.children;
    options[this.active]?.setAttribute("aria-selected", "false");
    this.active = (this.active + step + options.length) % options.length;
    options[this.active].setAttribute("aria-selected", "true");
    options[this.active].scrollIntoView({ block: "nearest" });
    this.input.setAttribute("aria-activedescendant", options[this.active].id);
  }

  private pick(i: number): void {
    this.input.value = this.shown[i].name;
    this.close();
    this.input.dispatchEvent(new Event("change", { bubbles: true }));
    fitPlate();
    this.picked();
  }

  private key(ev: KeyboardEvent): void {
    const open = !this.list.hidden;
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      if (!open) void this.open();
      else this.move(ev.key === "ArrowDown" ? 1 : this.active < 0 ? 0 : -1);
    } else if (ev.key === "Enter" && open && this.active >= 0) {
      ev.preventDefault(); // choose; a second Enter searches
      this.pick(this.active);
    } else if (ev.key === "Escape" && open) {
      ev.preventDefault();
      this.close();
    }
  }
}

// ---------------------------------------------------------------- lettering
const ruler = document.createElement("canvas").getContext("2d")!;

/** Make the letters as big as the plate allows, like on a real one. */
function fitPlate(): void {
  const what = $("plate-what");
  const style = getComputedStyle(plate);
  const max = Number(style.getPropertyValue("--max"));
  const twoLines = style.getPropertyValue("--lines").trim() === "2";
  ruler.font = "700 100px Overpass, Bahnschrift, 'DIN Alternate', 'Segoe UI', sans-serif";
  const inputs = [field("brand"), field("model")] as HTMLInputElement[];
  const widths = inputs.map((i) => ruler.measureText((i.value || i.placeholder).toUpperCase()).width + 8);
  const room = what.clientWidth - 36;
  // On two lines each word gets its own size, but a long one doesn't leave the other shouting.
  const fits = widths.map((w) => Math.min(max, (room / (twoLines ? w : widths[0] + widths[1] + 62)) * 100)); // 62 = the dash
  const size = Math.min(...fits);
  what.style.setProperty("--fs", `${size}px`);
  inputs.forEach((input, i) => {
    const own = Math.min(fits[i], size * 1.7);
    input.parentElement!.style.fontSize = `${own}px`;
    input.style.width = `${(widths[i] * own) / 100}px`;
  });
}

function drawPlate(): void {
  const year = field("year_min").value;
  $("year-text").textContent = year.slice(-2);
  $("year-note").textContent = year ? "ou mais recente" : "qualquer ano";
  const region = field("region") as HTMLSelectElement;
  $("region-text").textContent = region.selectedOptions[0]?.textContent ?? "Todo o país";
  document.body.dataset.vehicle = vehicle();
  const sites = sitesFor(vehicle());
  const labels = sites.map((s) => s.label);
  $("lead-sites").textContent = `${labels.slice(0, -1).join(", ")} e ${labels[labels.length - 1]}`;
  $("submit").textContent = `Pesquisar em ${sites.length} sites`;
  // Count the filters that are out of sight: which ones those are depends on the screen.
  const open = $("filters").classList.contains("open");
  const away = [...form.querySelectorAll<HTMLInputElement>(".field input, .field select")].filter((i) => i.value && !i.offsetParent).length;
  const all = !open && !field("price_max").offsetParent;
  $("more").textContent = open ? "Menos filtros" : `${all ? "Filtros" : "Mais filtros"}${away ? ` (${away} ${away === 1 ? "definido" : "definidos"})` : ""}`;
  fitPlate();
}

// ---------------------------------------------------------------- reading and filling the form
function readQuery(): Query {
  const q: Query = { vehicle_type: vehicle() };
  for (const name of QUERY_KEYS) {
    if (name === "vehicle_type") continue;
    const input = field(name);
    const value = input.hasAttribute("data-number") ? input.value.replace(/\D/g, "") : input.value.trim();
    if (value) q[name] = value;
  }
  return q;
}

function fillForm(q: Query): void {
  (form.elements.namedItem("vehicle_type") as RadioNodeList).value = q.vehicle_type === "motorcycle" ? "motorcycle" : "car";
  for (const name of QUERY_KEYS) {
    if (name === "vehicle_type") continue;
    const input = field(name);
    input.value = input.hasAttribute("data-number") && q[name] ? number(Number(q[name])) : (q[name] ?? "");
  }
  $("filters").classList.remove("dirty");
  showFormError(null);
  drawPlate();
}

function showFormError(err: ApiFailure | null, retry?: () => void): void {
  const box = $("form-error");
  box.hidden = !err;
  if (!err) return;
  // "Nenhuma marca de carros chamada 'Renaul'." -> a button that puts the right name on the plate
  const target = err.code === "unknown_model" ? "model" : err.code === "unknown_brand" ? "brand" : null;
  box.replaceChildren(
    err.message,
    ...(target
      ? err.suggestions.map((name) =>
          button(name, "linkish", () => {
            field(target).value = name;
            form.requestSubmit();
          }),
        )
      : []),
    ...(retry ? [button("Tentar de novo", "linkish", retry)] : []),
  );
}

// ---------------------------------------------------------------- wiring
const option = (value: string, label: string): HTMLElement => h("option", { value }, label);

async function setupForm(onSearch: (q: Query) => void): Promise<void> {
  plate.querySelector(".stars")!.innerHTML = [...Array(12).keys()]
    .map((i) => {
      const points = [...Array(10).keys()].map((p) => {
        const r = p % 2 ? 0.62 : 1.6;
        const a = (p * Math.PI) / 5;
        return `${(7.8 * Math.sin((i * Math.PI) / 6) + r * Math.sin(a)).toFixed(2)},${(-7.8 * Math.cos((i * Math.PI) / 6) - r * Math.cos(a)).toFixed(2)}`;
      });
      return `<polygon points="${points.join(" ")}"/>`;
    })
    .join("");

  const thisYear = new Date().getFullYear();
  for (let y = thisYear; y >= 1970; y--) {
    field("year_min").append(option(String(y), `${y} ou mais recente`));
    field("year_max").append(option(String(y), String(y)));
  }

  new Combo(field("brand"), brandItems, () => field("model").focus());
  new Combo(field("model"), modelItems, () => undefined);

  form.addEventListener("input", () => {
    $("filters").classList.add("dirty");
    drawPlate();
  });
  field("brand").addEventListener("change", () => showFormError(null));
  for (const radio of form.querySelectorAll<HTMLInputElement>("[name=vehicle_type]")) {
    radio.addEventListener("change", async () => {
      field("model").value = "";
      drawPlate();
      const brand = plain(field("brand").value);
      if (brand && !(await brandItems().catch(() => [])).some((b) => plain(b.name) === brand)) field("brand").value = "";
      fitPlate();
    });
  }
  for (const input of form.querySelectorAll<HTMLInputElement>("[data-number]")) {
    input.addEventListener("blur", () => {
      const digits = input.value.replace(/\D/g, "");
      input.value = digits && number(Number(digits));
    });
  }
  $("more").addEventListener("click", () => {
    const open = $("filters").classList.toggle("open");
    $("more").setAttribute("aria-expanded", String(open));
    drawPlate();
  });
  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    const q = readQuery();
    if (!q.brand) {
      showFormError(new ApiFailure("Põe primeiro uma marca na matrícula, por exemplo Renault.", 0));
      field("brand").focus();
      return;
    }
    (document.activeElement as HTMLElement | null)?.blur();
    onSearch(q);
  });
  new ResizeObserver(drawPlate).observe(plate);
  void document.fonts.ready.then(fitPlate);
  void document.fonts.load("700 100px Overpass").then(fitPlate, () => undefined);
  drawPlate();

  const options = await api<{ fuels: string[]; transmissions: string[]; regions: Item[] }>("/api/v1/catalog/filters");
  regions = options.regions;
  field("region").append(...regions.map((r) => option(r.slug, r.name)));
  field("fuel").append(...options.fuels.map((f) => option(f, capital(word(f)))));
  field("transmission").append(...options.transmissions.map((t) => option(t, capital(word(t)))));
}

// ---------------------------------------------------------------- sites
interface Site {
  name: string;
  label: string;
  carsOnly?: boolean;
}
const SITES: Site[] = [
  { name: "olx", label: "OLX" },
  { name: "standvirtual", label: "Standvirtual" },
  { name: "piscapisca", label: "PiscaPisca", carsOnly: true },
  { name: "autopt", label: "Auto.PT" },
];
const sitesFor = (type: VehicleType): Site[] => SITES.filter((site) => type === "car" || !site.carsOnly);
