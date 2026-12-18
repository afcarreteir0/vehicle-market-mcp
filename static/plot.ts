// Asking price by mileage: one dot per ad. Only plots what the ads say; it doesn't rate them.

interface Ad {
  id: string;
  title: string;
  url: string;
  site: string;
  alsoOn: string;
  photo: string;
  year: number | null;
  month: number | null;
  km: number | null;
  price: number | null;
  fuel: string | null;
  gearbox: string | null;
  hp: number | null;
  place: string;
  published: string | null;
}

interface Box {
  km: [number, number];
  price: [number, number];
}
const inRange = (ad: Ad, r: Box): boolean =>
  ad.km !== null && ad.price !== null && ad.km >= r.km[0] && ad.km <= r.km[1] && ad.price >= r.price[0] && ad.price <= r.price[1];

const SVG = "http://www.w3.org/2000/svg";
function svg(tag: string, props: Record<string, string | number>, text = ""): SVGElement {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(props)) el.setAttribute(k, String(v));
  if (text) el.textContent = text;
  return el;
}

function niceStep(span: number, steps: number): number {
  const raw = span / steps;
  const power = 10 ** Math.floor(Math.log10(raw));
  return ([1, 2, 2.5, 5, 10].find((m) => m * power >= raw) ?? 10) * power;
}

/** An axis that fits nearly all ads. A typing mistake (999.999 km) must not squash the rest into a corner. */
function axis(values: number[], steps: number): { low: number; high: number; step: number } {
  const sorted = [...values].sort((a, b) => a - b);
  const at = (share: number): number => sorted[Math.round((sorted.length - 1) * share)];
  const [q1, q3] = [at(0.25), at(0.75)];
  const reach = Math.max(3 * (q3 - q1), q3 * 0.15);
  const max = Math.min(at(1), Math.max(q3 + reach, at(0.9)));
  const min = Math.max(at(0), q1 - reach);
  const step = niceStep(Math.max(max - min, max * 0.1, 1), steps);
  const low = Math.floor(min / step) * step;
  return { low, high: Math.max(Math.ceil(max / step) * step, low + step), step };
}

class Plot {
  private ads: Ad[] = [];
  private spots: { ad: Ad; x: number; y: number; el: SVGElement }[] = [];
  private lit: string | null = null;
  private range: Box | null = null;
  private width = 0;
  private fresh = false; // the next drawing is of a new search: its dots pop in

  constructor(
    private box: HTMLElement,
    private readout: HTMLElement,
    private on: { hover: (id: string | null) => void; open: (ad: Ad) => void; range: (r: Box) => void },
  ) {
    new ResizeObserver(() => {
      if (Math.abs(box.clientWidth - this.width) > 1) this.draw();
    }).observe(box);
  }

  set(ads: Ad[]): void {
    this.ads = ads;
    this.range = null;
    this.lit = null;
    this.fresh = true;
    this.draw();
    this.fresh = false;
  }

  setRange(range: Box | null): void {
    this.range = range;
    for (const s of this.spots) s.el.classList.toggle("out", !!range && !inRange(s.ad, range));
  }

  highlight(id: string | null): void {
    if (id === this.lit) return;
    this.lit = id;
    for (const s of this.spots) {
      const lit = s.ad.id === id;
      s.el.classList.toggle("lit", lit);
      s.el.setAttribute("r", lit ? "7" : "4");
      if (lit) s.el.parentNode!.append(s.el); // on top
    }
    this.read();
  }

  private read(): void {
    const ad = this.spots.find((s) => s.ad.id === this.lit)?.ad;
    if (ad) {
      this.readout.replaceChildren(
        h("b", {}, `${euro(ad.price!)}, ${km(ad.km!)}${ad.year ? `, ${ad.year}` : ""}`),
        h("br"),
        button(ad.title, "linkish", () => this.on.open(ad)),
      );
      return;
    }
    const missing = this.ads.length - this.spots.length;
    const off = this.spots.filter((s) => s.el.hasAttribute("data-off")).length;
    const mouse = matchMedia("(hover: hover)").matches;
    this.readout.textContent = [
      this.spots.length ? (mouse ? "Arrasta uma caixa para ficares só com esses anúncios. Clica num ponto para o abrir." : "Toca perto de um ponto para ver o anúncio.") : "",
      missing ? `${count(missing, "anúncio")} sem quilómetros ou preço ${missing === 1 ? "não é mostrado" : "não são mostrados"}.` : "",
      off ? `${count(off, "anúncio")} fora da escala ${off === 1 ? "está" : "estão"} na margem.` : "",
    ].filter(Boolean).join(" ");
  }

  private draw(): void {
    const known = this.ads.filter((a) => a.km !== null && a.price !== null);
    this.spots = [];
    this.width = this.box.clientWidth;
    if (!this.width) return;
    if (known.length < 2) {
      this.box.replaceChildren();
      this.read();
      return;
    }
    const W = this.width;
    const H = Math.round(Math.min(340, Math.max(230, W * 0.78)));
    const m = { top: 12, right: 10, bottom: 40, left: 62 };
    const ax = axis(known.map((a) => a.km!), W < 360 ? 3 : 4);
    const ay = axis(known.map((a) => a.price!), 5);
    const X = (v: number): number => m.left + ((v - ax.low) / (ax.high - ax.low)) * (W - m.left - m.right);
    const Y = (v: number): number => H - m.bottom - ((v - ay.low) / (ay.high - ay.low)) * (H - m.top - m.bottom);
    const clamp = (v: number, a: { low: number; high: number }): number => Math.min(a.high, Math.max(a.low, v));

    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img" }) as SVGSVGElement;
    root.setAttribute("aria-label", `Gráfico: preço pedido por quilómetros de ${count(known.length, "anúncio")}. Os mesmos valores estão na lista.`);
    for (let v = ay.low; v <= ay.high + 1; v += ay.step) {
      root.append(svg("line", { class: "grid", x1: m.left, x2: W - m.right, y1: Y(v), y2: Y(v) }));
      root.append(svg("text", { x: m.left - 8, y: Y(v) + 4, "text-anchor": "end" }, euro(v)));
    }
    for (let v = ax.low; v <= ax.high + 1; v += ax.step) {
      const [first, last] = [v === ax.low, v + ax.step > ax.high + 1];
      root.append(svg("text", { x: X(v), y: H - m.bottom + 22, "text-anchor": first ? "start" : last ? "end" : "middle" }, first ? km(v) : number(v)));
    }
    const dots = svg("g", {});
    for (const [i, ad] of known.entries()) {
      const [vx, vy] = [clamp(ad.km!, ax), clamp(ad.price!, ay)];
      const el = svg("circle", { class: this.fresh ? "dot pop" : "dot", cx: X(vx), cy: Y(vy), r: 4 });
      if (this.fresh) el.style.animationDelay = `${Math.min(i * 12, 600)}ms`;
      if (vx !== ad.km || vy !== ad.price) el.setAttribute("data-off", "");
      dots.append(el);
      this.spots.push({ ad, x: X(vx), y: Y(vy), el });
    }
    const brush = svg("rect", { class: "brush", x: 0, y: 0, width: 0, height: 0 });
    root.append(dots, brush);
    this.box.replaceChildren(root);
    this.lit = null;
    this.setRange(this.range);
    this.read();

    // ---- pointer: the nearest dot answers, so nobody has to hit 8 pixels
    const point = (ev: PointerEvent): { x: number; y: number } => {
      const r = root.getBoundingClientRect();
      return { x: ((ev.clientX - r.left) / r.width) * W, y: ((ev.clientY - r.top) / r.height) * H };
    };
    const nearest = (p: { x: number; y: number }, reach: number): Ad | null => {
      let best: Ad | null = null;
      let distance = reach;
      for (const s of this.spots) {
        const d = Math.hypot(s.x - p.x, s.y - p.y);
        if (d < distance) [best, distance] = [s.ad, d];
      }
      return best;
    };
    const point2value = (p: { x: number; y: number }): [number, number] => [
      ax.low + ((p.x - m.left) / (W - m.left - m.right)) * (ax.high - ax.low),
      ay.low + ((H - m.bottom - p.y) / (H - m.top - m.bottom)) * (ay.high - ay.low),
    ];
    let start: { x: number; y: number } | null = null;

    root.addEventListener("pointerdown", (ev) => {
      if (ev.pointerType !== "mouse" || ev.button !== 0) return;
      start = point(ev);
      root.setPointerCapture(ev.pointerId);
    });
    root.addEventListener("pointermove", (ev) => {
      if (ev.pointerType !== "mouse") return;
      const p = point(ev);
      if (start) {
        brush.setAttribute("x", String(Math.min(p.x, start.x)));
        brush.setAttribute("y", String(Math.min(p.y, start.y)));
        brush.setAttribute("width", String(Math.abs(p.x - start.x)));
        brush.setAttribute("height", String(Math.abs(p.y - start.y)));
        return;
      }
      this.hover(nearest(p, 26));
    });
    root.addEventListener("pointerleave", () => !start && this.hover(null));
    root.addEventListener("pointerup", (ev) => {
      if (ev.pointerType !== "mouse" || !start) return;
      const [a, b] = [start, point(ev)];
      start = null;
      brush.setAttribute("width", "0");
      brush.setAttribute("height", "0");
      if (Math.hypot(a.x - b.x, a.y - b.y) < 8) {
        const ad = nearest(b, 26);
        if (ad) this.on.open(ad);
        return;
      }
      const [k1, p1] = point2value(a);
      const [k2, p2] = point2value(b);
      // A box that reaches the edge of the scale includes the ads beyond it.
      const open = (lo: number, hi: number, s: { low: number; high: number }): [number, number] => [lo <= s.low ? 0 : lo, hi >= s.high ? Infinity : hi];
      this.on.range({ km: open(Math.min(k1, k2), Math.max(k1, k2), ax), price: open(Math.min(p1, p2), Math.max(p1, p2), ay) });
    });
    root.addEventListener("click", (ev) => {
      if ((ev as PointerEvent).pointerType !== "mouse") this.hover(nearest(point(ev as PointerEvent), 40));
    });
  }

  private hover(ad: Ad | null): void {
    this.highlight(ad?.id ?? null);
    this.on.hover(ad?.id ?? null);
  }
}
