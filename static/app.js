"use strict";
// The search page: run a search, compare the ads, open one.
// The address always holds the state (?brand=...&ad=...), so reload, back and sharing work.
const MAX_ADS = 500; // loaded for one search: enough to compare, and sorting stays instant
const ROWS = 40; // shown at first
// ---------------------------------------------------------------- state
let ads = []; // what the list is made from, in the API's order (newest first)
let range = null;
let visible = ROWS;
let entering = false; // the next list drawn is new: its rows slide in one after the other
let order = []; // ids as listed, for previous / next
let current = {};
let shownKey = ""; // the address the page is showing, without ?ad=
let running = null;
const finished = new Map(); // so "back" doesn't search again
const seen = new Set(JSON.parse(localStorage.getItem("seen") ?? "[]"));
const plot = new Plot($("plot"), $("plot-read"), {
    hover: (id) => lightRow(id),
    open: (ad) => openAd(ad),
    range: (r) => setRange(r),
});
// ---------------------------------------------------------------- one ad, whatever it came from
const siteLabel = (url) => url.includes("standvirtual.com")
    ? "Standvirtual"
    : url.includes("piscapisca.pt")
        ? "PiscaPisca"
        : url.includes("auto.pt")
            ? "Auto.PT"
            : "OLX";
function fromListing(l) {
    return {
        id: l.id, title: l.title, url: l.source.url, site: siteLabel(l.source.url),
        alsoOn: l.source.syndicated_url ? siteLabel(l.source.syndicated_url) : "",
        photo: l.media.photos[0] ?? "", year: l.vehicle.year, month: l.vehicle.registration_month, km: l.vehicle.mileage_km,
        price: l.price.amount, fuel: l.vehicle.fuel, gearbox: l.vehicle.transmission, hp: l.vehicle.engine.power_hp,
        place: l.location.city ?? l.location.region ?? "", published: l.dates.published_at,
    };
}
const canOpen = (ad) => !ad.id.startsWith("http"); // ads saved long ago have no id
const isHttps = (url) => url.startsWith("https://"); // links come from scraped data
/** OLX and Standvirtual's photo server resizes on request. */
const sized = (url, size) => url.replace(/(olxcdn\.com\/.*;s=)\d+x\d+/, `$1${size}`);
/** Photo servers that refused us (PiscaPisca's does): they are not asked again, and the ad says where its photos are. */
const refused = new Set();
function rowPhoto(ad) {
    const none = (text) => h("div", { class: "row-photo no-photo" }, text);
    if (!isHttps(ad.photo))
        return none("Sem foto");
    const { host } = new URL(ad.photo);
    if (refused.has(host))
        return none(`Fotos na ${ad.site}`);
    const img = h("img", { class: "row-photo", src: sized(ad.photo, "400x300"), alt: "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer" });
    img.addEventListener("error", () => {
        refused.add(host);
        img.replaceWith(none(`Fotos na ${ad.site}`));
    }, { once: true });
    return img;
}
/** Year over month of first registration, like the yellow strip of a Portuguese plate. */
function dateTab(year, month, large = false) {
    const said = year ? `Primeira matrícula ${month ? `${pad(month)}/` : ""}${year}` : "Ano não indicado";
    return h("span", { class: `tab${large ? " tab-l" : ""}${year ? "" : " tab-none"}`, title: said }, h("span", { class: "sr" }, said), h("span", { "aria-hidden": "true" }, year ? pad(year % 100) : "?", month && year ? h("br") : "", month && year ? pad(month) : ""));
}
// ---------------------------------------------------------------- a search in words
function describe(q) {
    const region = regions.find((r) => r.slug === q.region)?.name ?? q.region;
    const n = (v) => number(Number(v));
    const years = q.year_min && q.year_max ? `${q.year_min} a ${q.year_max}` : q.year_min ? `desde ${q.year_min}` : q.year_max ? `até ${q.year_max}` : "";
    const prices = q.price_min && q.price_max ? `${n(q.price_min)} a ${n(q.price_max)} €` : q.price_max ? `até ${n(q.price_max)} €` : q.price_min ? `desde ${n(q.price_min)} €` : "";
    return [
        [q.city, region].filter(Boolean).join(", ") || "Todo o país",
        years,
        prices,
        q.mileage_max && `até ${n(q.mileage_max)} km`,
        q.fuel && word(q.fuel),
        q.transmission && word(q.transmission),
        q.cc && `${n(q.cc)} cc`,
        q.seller_type && (q.seller_type === "private" ? "particulares" : "profissionais"),
    ].filter(Boolean).join(", ");
}
const nameOf = (q) => [q.brand, q.model].filter(Boolean).join(" ");
// ---------------------------------------------------------------- the list
function row(ad, index = 0) {
    const facts = [ad.fuel && word(ad.fuel), ad.gearbox && word(ad.gearbox), ad.hp && `${ad.hp} cv`].filter(Boolean).join(", ");
    const link = h("a", canOpen(ad)
        ? { class: "row-title", href: withAd(ad.id) }
        : { class: "row-title", href: isHttps(ad.url) ? ad.url : "#", target: "_blank", rel: "noopener noreferrer" }, ad.title);
    if (canOpen(ad)) {
        link.addEventListener("click", (ev) => {
            if (ev.ctrlKey || ev.metaKey || ev.shiftKey)
                return; // new tab
            ev.preventDefault();
            openAd(ad);
        });
    }
    const li = h("li", { class: `row${seen.has(ad.id) ? " seen" : ""}${entering ? " enter" : ""}`, "data-id": ad.id, style: `--i:${Math.min(index, 12)}` }, rowPhoto(ad), dateTab(ad.year, ad.month), h("div", { class: "row-main" }, link, h("div", { class: "row-text" }, h("div", { class: "row-facts" }, capital(facts)), h("div", { class: "row-where" }, h("b", {}, ad.alsoOn ? `${ad.site} + ${ad.alsoOn}` : ad.site), ad.place && `, ${ad.place}`, ad.published && `, ${ago(ad.published)}`))), h("div", { class: "row-nums" }, h("div", { class: "row-km" }, ad.km === null ? h("span", { class: "blank" }, "km não indicados") : km(ad.km)), h("div", { class: "row-price" }, ad.price === null ? h("span", { class: "blank" }, "sem preço") : euro(ad.price))));
    li.addEventListener("pointerenter", () => plot.highlight(ad.id));
    li.addEventListener("pointerleave", () => plot.highlight(null));
    link.addEventListener("focus", () => plot.highlight(ad.id));
    return li;
}
function lightRow(id) {
    for (const li of $("ledger").querySelectorAll(".row"))
        li.classList.toggle("lit", li.dataset.id === id);
}
function sorted() {
    const by = $("sort").value;
    if (by === "newest")
        return ads;
    // Ads that don't state the value go last.
    const value = (a) => (by === "price" ? a.price : by === "km" ? a.km : a.year === null ? null : -(a.year * 12 + (a.month ?? 0))) ?? Number.MAX_SAFE_INTEGER;
    return [...ads].sort((a, b) => value(a) - value(b));
}
function renderLedger() {
    const kept = sorted().filter((ad) => !range || inRange(ad, range));
    const box = $("ledger");
    box.replaceChildren();
    order = [];
    const list = (items) => {
        order.push(...items.map((a) => a.id));
        box.append(h("ol", { class: "rows" }, ...items.map((a, i) => row(a, i))));
    };
    if (kept.length)
        list(kept.slice(0, visible));
    entering = false;
    const more = $("show-more");
    const unlisted = kept.length - order.length;
    more.hidden = unlisted <= 0;
    more.textContent = unlisted <= ROWS ? `Mostrar os últimos ${unlisted}` : `Mostrar mais ${ROWS} de ${number(unlisted)}`;
    const bar = $("range");
    bar.hidden = !range;
    if (range) {
        bar.replaceChildren(kept.length ? `${number(kept.length)} de ${number(ads.length)} anúncios, da caixa desenhada no gráfico` : "Nenhum anúncio na caixa que desenhaste", button("Mostrar todos", "linkish", () => setRange(null)));
    }
}
function setRange(r) {
    range = r;
    visible = ROWS;
    plot.setRange(r);
    renderLedger();
}
function showAds(list) {
    ads = list;
    range = null;
    visible = ROWS;
    $("bench").hidden = !list.length;
    entering = true;
    renderLedger();
    plot.set(list);
}
function drawReads(reads) {
    $("reads").replaceChildren(...reads.map((r) => h("li", { "data-state": r.state }, h("span", { class: "lane", "aria-hidden": "true" }, r.state === "done" && h("i", { style: `width:${r.share * 100}%` })), h("b", {}, r.site.label), " ", h("span", { class: "read-full" }, r.text), h("span", { class: "read-brief" }, r.brief))));
}
function readText(report) {
    const when = report.fetched_at ? `, ${ago(report.fetched_at)}` : "";
    const total = report.ads_on_site;
    if (report.complete)
        return total === null ? `tudo lido${when}` : `${count(total, "anúncio")}, tudo lido${when}`;
    const pages = `${report.pages_read}${report.pages_total ? ` de ${report.pages_total}` : ""} páginas lidas${when}`;
    return total === null ? pages : `tem ${count(total, "anúncio")}, ${pages}`;
}
const readBrief = (r) => r.complete ? "tudo lido" : r.pages_total ? `${r.pages_read} de ${r.pages_total} páginas` : "lido em parte";
const DROP = {
    price_max: "o limite de preço", mileage_max: "o limite de quilómetros", year_min: "o ano", region: "o distrito", city: "a cidade",
    fuel: "o combustível", transmission: "a caixa", cc: "a cilindrada", seller_type: "o tipo de vendedor", model: "o modelo",
};
async function runSearch(q) {
    running?.abort();
    const mine = (running = new AbortController());
    const { signal } = mine;
    const key = toPageUrl(q);
    current = q;
    setView("results");
    $("results-title").textContent = nameOf(q);
    document.title = `${nameOf(q)} | MotoRadar`;
    $("results-sub").textContent = describe(q);
    $("results-sub").className = "";
    $("as-api-url").textContent = `GET /api/v1/listings?${toApiParams(q)}`;
    $("as-api").hidden = false;
    $("results-actions").hidden = true;
    for (const id of ["notes", "empty", "bench"])
        $(id).hidden = true;
    showFormError(null);
    let result = finished.get(key);
    if (!result) {
        document.body.classList.add("reading");
        const reads = sitesFor(q.vehicle_type === "motorcycle" ? "motorcycle" : "car").map((site) => ({ site, state: "reading", text: "a ler…", brief: "a ler…", share: 0 }));
        drawReads(reads);
        road.start(reads.length);
        signal.addEventListener("abort", road.stop, { once: true });
        $("status").textContent = `A pesquisar em ${reads.map((r) => r.site.label).join(", ")}`;
        // Ask for each site on its own, so each one can report as soon as it is done...
        const notes = [];
        let found = 0;
        let wrong = null; // a name the catalogue doesn't know, or no server
        await Promise.all(reads.map(async (read) => {
            const params = toApiParams(q);
            params.set("source", read.site.name);
            params.set("limit", "1");
            try {
                const { meta } = await api(`/api/v1/listings?${params}`, { signal });
                const report = meta.sources[0];
                found += meta.total;
                notes.push(...meta.warnings);
                if (!report)
                    Object.assign(read, { state: "absent", text: "não tem este", brief: "não listado" });
                else if (!report.fetched_at)
                    Object.assign(read, { state: "failed", text: "não foi possível ler", brief: "não lido" });
                else {
                    const share = report.complete ? 1 : report.pages_total ? report.pages_read / report.pages_total : 0.5;
                    Object.assign(read, { state: "done", text: readText(report), brief: readBrief(report), share });
                }
            }
            catch (err) {
                if (!(err instanceof ApiFailure))
                    throw err;
                if (err.status === 422 || err.status === 0)
                    wrong = err;
                else
                    notes.push(err.message);
                Object.assign(read, { state: "failed", text: "não foi possível ler", brief: "não lido" });
            }
            if (signal.aborted)
                return;
            drawReads(reads);
            road.report(reads.filter((r) => r.state !== "reading").length, reads.length);
        })).catch((err) => {
            if (!signal.aborted)
                throw err;
        });
        if (signal.aborted)
            return;
        const failed = wrong;
        if (failed) {
            road.stop();
            document.body.classList.remove("reading");
            $("reads").replaceChildren();
            $("status").textContent = failed.message;
            showFormError(failed, failed.status === 0 ? () => void runSearch(q) : undefined);
            return;
        }
        // ...then for all of them together, from what was just stored: here the same ad on two sites counts once.
        const all = [];
        let total = 0;
        let name = {};
        try {
            for (let offset = 0; offset !== null && all.length < MAX_ADS;) {
                const params = toApiParams(q);
                params.set("refresh", "never");
                params.set("limit", "100");
                params.set("offset", String(offset));
                const page = await api(`/api/v1/listings?${params}`, { signal });
                all.push(...page.results.map(fromListing));
                total = page.meta.total;
                name = await properNames(page.query);
                offset = page.meta.next_offset;
            }
        }
        catch (err) {
            if (signal.aborted)
                return;
            road.stop();
            document.body.classList.remove("reading");
            showFormError(err, () => void runSearch(q));
            return;
        }
        if (found > total)
            notes.unshift(`${count(found - total, "anúncio")} ${found - total === 1 ? "estava publicado" : "estavam publicados"} em mais de um site. Aparece só uma vez aqui.`);
        if (total > all.length)
            notes.unshift(`A mostrar os ${number(all.length)} mais recentes. Acrescenta filtros para ver os restantes.`);
        result = { name, ads: all, total, reads, notes: [...new Set(notes)] };
        if (!reads.some((r) => r.state === "failed"))
            finished.set(key, result);
        await road.arrive(); // the car reaches the flag, then the ads appear
        if (signal.aborted)
            return;
    }
    document.body.classList.remove("reading");
    drawReads(result.reads);
    // "vw golf" was understood as Volkswagen Golf: say so on the plate.
    current = q = { ...q, ...result.name };
    for (const part of ["brand", "model"])
        if (q[part])
            field(part).value = q[part];
    fitPlate();
    $("results-title").textContent = `${count(result.total, "anúncio")} para ${nameOf(q)}`;
    $("status").textContent = `${count(result.total, "anúncio")} ${result.total === 1 ? "encontrado" : "encontrados"}`;
    document.title = `${nameOf(q)}, ${count(result.total, "anúncio")} | MotoRadar`;
    $("filters").classList.remove("dirty");
    $("results-actions").hidden = false;
    $("sort").parentElement.hidden = result.ads.length < 2;
    drawNotes(result.notes);
    showAds(result.ads);
    if (!result.ads.length)
        explainNothing(q, result.reads);
}
async function properNames(slugs) {
    const found = {};
    const brand = (await brandItems().catch(() => [])).find((b) => b.slug === slugs.brand)?.name;
    if (!brand)
        return found;
    found.brand = brand;
    const path = `/api/v1/catalog/models?${new URLSearchParams({ vehicle_type: vehicle(), brand })}`;
    const model = slugs.model && (await names(path, "models").catch(() => [])).find((m) => m.slug === slugs.model)?.name;
    if (model)
        found.model = model;
    return found;
}
function explainNothing(q, reads) {
    const failed = reads.filter((r) => r.state === "failed").map((r) => r.site.label);
    if (failed.length) {
        showEmpty(`Não foi possível ler ${failed.join(" e ")}`, "O site pode estar lento ou a recusar pedidos neste momento. Os teus filtros continuam aqui.", [
            button("Tentar de novo", "btn", () => void runSearch(q)),
        ]);
        return;
    }
    const set = Object.keys(DROP).filter((k) => q[k]);
    showEmpty("Nenhum anúncio cumpre tudo isto", set.length ? "Tira um filtro e pesquisa de novo:" : "Ninguém está a anunciar este veículo neste momento. Volta a ver mais tarde.", set.slice(0, 5).map((k) => button(`Sem ${DROP[k]}`, "btn btn-quiet", () => go(toPageUrl({ ...q, [k]: undefined })))));
}
function showEmpty(title, text, actions = []) {
    $("empty").hidden = false;
    $("empty").replaceChildren(h("h2", {}, title), h("p", {}, text), h("div", { class: "empty-acts" }, ...actions));
}
function drawNotes(notes) {
    const box = $("notes");
    box.hidden = !notes.length;
    box.replaceChildren(notes.length === 1
        ? h("p", {}, notes[0])
        : h("details", {}, h("summary", {}, `${notes.length} notas sobre esta pesquisa`), h("ul", {}, ...notes.map((n) => h("li", {}, n)))));
}
// ---------------------------------------------------------------- one ad in full
const withAd = (id) => {
    const url = new URL(shownKey || "/", location.origin);
    url.searchParams.set("ad", id);
    return url.pathname + url.search;
};
const dialog = $("ad");
let openId = "";
function openAd(ad) {
    if (!canOpen(ad)) {
        if (isHttps(ad.url))
            window.open(ad.url, "_blank", "noopener");
        return;
    }
    if (dialog.open)
        history.replaceState(history.state, "", withAd(ad.id));
    else
        history.pushState({ ad: true }, "", withAd(ad.id));
    void showAd(ad.id, ad);
}
async function showAd(id, ad) {
    openId = id;
    seen.add(id);
    localStorage.setItem("seen", JSON.stringify([...seen].slice(-2000)));
    $("ledger").querySelector(`[data-id="${CSS.escape(id)}"]`)?.classList.add("seen");
    if (ad)
        drawAd(ad, null);
    else
        dialog.replaceChildren(adBar(id), h("div", { class: "ad-body" }, h("h2", { id: "ad-title" }, "A abrir o anúncio…")));
    if (!dialog.open)
        dialog.showModal();
    dialog.scrollTop = 0;
    try {
        const full = await api(`/api/v1/listings/${encodeURIComponent(id)}`);
        if (openId === id && dialog.open)
            drawAd(fromListing(full.listing), full);
    }
    catch (err) {
        if (openId !== id || !dialog.open)
            return;
        const message = err.message;
        const retry = button("Tentar de novo", "linkish", () => void showAd(id, ad));
        const check = document.getElementById("ad-check");
        if (check)
            check.replaceChildren(`${message} `, retry);
        else
            dialog.replaceChildren(adBar(id), h("div", { class: "ad-body" }, h("h2", { id: "ad-title" }, "Não foi possível abrir este anúncio"), h("p", {}, message), retry));
    }
}
function adBar(id) {
    const i = order.indexOf(id);
    const step = (by, label) => {
        const b = button(label, "", () => stepAd(by));
        b.disabled = i < 0 || !order[i + by];
        b.dataset.step = String(by);
        return b;
    };
    return h("div", { class: "ad-bar" }, h("span", {}, i >= 0 ? `${i + 1} de ${number(order.length)} na lista` : ""), step(-1, "Anterior"), step(1, "Seguinte"), button("Fechar", "", closeAd));
}
function stepAd(by) {
    const next = ads.find((a) => a.id === order[order.indexOf(openId) + by]);
    if (!next || !canOpen(next))
        return;
    openAd(next);
    // The bar was rebuilt: keep the keyboard where it was.
    const again = dialog.querySelector(`[data-step="${by}"]`);
    (again && !again.disabled ? again : dialog.querySelector(".ad-bar button:last-child"))?.focus();
}
function photoStrip(ad, l) {
    const photos = (l?.media.photos.length ? l.media.photos : [ad.photo]).filter(isHttps);
    if (!photos.length)
        return null;
    const elsewhere = () => h("p", { class: "ad-elsewhere" }, `A ${ad.site} não deixa mostrar aqui as suas fotos. ${photos.length > 1 ? `As ${photos.length} fotos estão` : "A foto está"} no próprio anúncio.`);
    if (refused.has(new URL(photos[0]).host))
        return elsewhere();
    const strip = h("div", { class: "ad-strip", tabindex: "0", role: "group", "aria-label": count(photos.length, "foto") }, ...photos.map((p, i) => {
        const img = h("img", { src: sized(p, "1200x900"), alt: `Foto ${i + 1} de ${photos.length}`, loading: i ? "lazy" : "eager", referrerpolicy: "no-referrer" });
        img.addEventListener("error", () => {
            img.remove();
            if (!strip.children.length || i === 0)
                strip.closest(".ad-photos")?.replaceWith(elsewhere());
        }, { once: true });
        return img;
    }));
    if (photos.length === 1)
        return h("div", { class: "ad-photos" }, strip);
    const counter = h("span", { class: "ad-count" }, `1 / ${photos.length}`);
    strip.addEventListener("scroll", () => (counter.textContent = `${Math.round(strip.scrollLeft / strip.clientWidth) + 1} / ${photos.length}`), { passive: true });
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const turn = (by, sign, label) => {
        const b = button(sign, "", () => strip.scrollBy({ left: by * strip.clientWidth, behavior: calm ? "auto" : "smooth" }));
        b.setAttribute("aria-label", label);
        return b;
    };
    return h("div", { class: "ad-photos" }, strip, counter, h("div", { class: "ad-step" }, turn(-1, "‹", "Foto anterior"), turn(1, "›", "Foto seguinte")));
}
/** What the ad says, name by name. null = the seller didn't say; "" = doesn't apply, or not read yet. */
function factsOf(ad, l) {
    const facts = [
        ["Quilómetros", ad.km === null ? null : km(ad.km)],
        ["Combustível", ad.fuel && capital(word(ad.fuel))],
        ["Caixa", ad.gearbox && capital(word(ad.gearbox))],
        ["Potência", ad.hp === null ? null : `${ad.hp} cv`],
    ];
    if (l) {
        const v = l.vehicle;
        const e = v.engine;
        const size = e.displacement_cc
            ? `${number(e.displacement_cc)} cc`
            : e.displacement_min_cc
                ? `${number(e.displacement_min_cc)}${e.displacement_max_cc ? ` a ${number(e.displacement_max_cc)}` : "+"} cc`
                : null;
        const isCar = l.vehicle_type === "car";
        facts.push(["Cilindrada", size], ["Versão", v.version || ""], ["Carroçaria", v.body_type && capital(word(v.body_type))], ["Cor", v.color && capital(word(v.color))], ["Origem", v.origin && capital(word(v.origin))], ["Portas", isCar ? v.doors : ""], ["Lugares", isCar ? (v.seats ? String(v.seats) : null) : ""], ["Vendedor", capital(word(l.seller.type))]);
    }
    const places = [...new Set([l?.location.city ?? ad.place, l?.location.region].filter(Boolean))];
    facts.push(["Localização", places.join(", ") || null]);
    return facts;
}
function drawAd(ad, full) {
    const l = full?.listing;
    const focused = dialog.contains(document.activeElement) ? document.activeElement.textContent : null;
    const facts = factsOf(ad, l);
    const unsaid = facts.filter(([, value]) => value === null).map(([name]) => name.toLowerCase());
    const prices = [...(full?.price_history ?? [])].reverse();
    const outside = (url, label, className = "") => isHttps(url) && h("a", { class: className, href: url, target: "_blank", rel: "noopener noreferrer" }, label);
    const check = !full
        ? `A confirmar se ainda está na ${ad.site}…`
        : l.status === "removed"
            ? `Já não está na ${ad.site}. Isto é o que dizia.`
            : full.warnings.length
                ? `Não foi possível confirmar se ainda está na ${ad.site}. Abre-o lá para verificar.`
                : `Online na ${ad.site}, verificado ${l.dates.last_seen_at ? ago(l.dates.last_seen_at) : "agora mesmo"}.`;
    dialog.replaceChildren(adBar(ad.id), photoStrip(ad, l) ?? "", h("div", { class: "ad-body" }, h("div", { class: "ad-head" }, dateTab(ad.year, ad.month, true), h("div", {}, h("h2", { id: "ad-title" }, ad.title), h("p", { class: "ad-price" }, ad.price === null ? "Preço não indicado" : euro(ad.price), l?.price.negotiable && h("span", { class: "blank" }, " negociável")))), h("p", { class: `ad-check${l?.status === "removed" ? " gone" : ""}`, id: "ad-check", role: "status" }, check), h("div", { class: "ad-links" }, outside(ad.url, `Abrir na ${ad.site}`, "btn"), l?.source.syndicated_url && outside(l.source.syndicated_url, `Também na ${ad.alsoOn}`)), h("dl", {}, ...facts.filter(([, value]) => value).map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value)))), l && !l.summary_only && unsaid.length > 0 && h("p", { class: "ad-unsaid" }, `O vendedor não indicou: ${unsaid.join(", ")}.`), prices.length > 0 && h("h3", {}, "Preço pedido ao longo do tempo"), prices.length > 0 &&
        h("ul", { class: "ad-prices" }, ...prices.map((p, i) => h("li", {}, h("b", {}, p.amount === null ? "sem preço" : euro(p.amount)), h("span", {}, i === prices.length - 1 ? `quando o vimos pela primeira vez, ${day(p.seen_at)}` : `desde ${day(p.seen_at)}`)))), l?.description && h("h3", {}, "O que o vendedor escreveu"), l?.description && h("p", { class: "ad-text", lang: "pt" }, l.description)));
    if (focused)
        [...dialog.querySelectorAll("button, a")].find((el) => el.textContent === focused)?.focus();
}
function closeAd() {
    if (history.state?.ad)
        history.back(); // route() closes it
    else {
        history.replaceState(null, "", shownKey);
        hideAd();
    }
}
function hideAd() {
    if (!dialog.open)
        return;
    dialog.close();
    dialog.replaceChildren();
    const link = $("ledger").querySelector(`[data-id="${CSS.escape(openId)}"] .row-title`);
    openId = "";
    link?.focus({ preventScroll: true });
    link?.closest("li")?.scrollIntoView({ block: "nearest" });
}
dialog.addEventListener("cancel", (ev) => {
    ev.preventDefault();
    closeAd();
});
dialog.addEventListener("click", (ev) => {
    if (ev.target === dialog)
        closeAd(); // the backdrop
});
dialog.addEventListener("keydown", (ev) => {
    if (ev.target.classList.contains("ad-strip"))
        return; // there the arrows turn the photos
    if (ev.key === "ArrowRight")
        stepAd(1);
    if (ev.key === "ArrowLeft")
        stepAd(-1);
});
function setView(view) {
    document.body.dataset.view = view;
    if (view !== "results")
        document.body.classList.remove("reading");
    $("start").hidden = view !== "start";
    $("results").hidden = view !== "results";
    fitPlate();
}
function go(url) {
    history.pushState(null, "", url);
    route();
    window.scrollTo(0, 0);
}
function route() {
    const params = new URLSearchParams(location.search);
    const adId = params.get("ad");
    params.delete("ad");
    const search = params.toString();
    const key = search ? `/?${search}` : "/";
    if (key !== shownKey) {
        shownKey = key;
        void openPage(params).catch(fail);
    }
    if (adId)
        void showAd(adId, ads.find((a) => a.id === adId));
    else
        hideAd();
}
async function openPage(params) {
    const q = {};
    for (const name of QUERY_KEYS)
        if (params.get(name))
            q[name] = params.get(name);
    fillForm(q);
    if (q.brand)
        return runSearch({ ...q, vehicle_type: vehicle() });
    running?.abort();
    setView("start");
    document.title = "MotoRadar: carros e motas usados em Portugal";
}
function fail(err) {
    road.stop();
    document.body.classList.remove("reading");
    $("results").hidden = false;
    for (const id of ["bench", "notes", "results-actions"])
        $(id).hidden = true;
    $("results-title").textContent = "";
    $("results-sub").textContent = "";
    showEmpty("Algo correu mal", err.message, [button("Tentar de novo", "btn", () => location.reload())]);
}
// ---------------------------------------------------------------- start
$("starters").append(...STARTERS.map((s) => h("li", {}, miniPlate(s.query, toPageUrl(s.query)), h("small", {}, s.note))));
$("sort").addEventListener("change", () => {
    visible = ROWS;
    renderLedger();
});
$("show-more").addEventListener("click", () => {
    const from = order.length;
    visible += ROWS;
    renderLedger();
    $("ledger").querySelectorAll(".row-title")[from]?.focus({ preventScroll: true });
});
$("as-api-copy").addEventListener("click", () => void copyText(`${location.origin}/api/v1/listings?${toApiParams(current)}`, $("as-api-copy")));
document.addEventListener("click", (ev) => {
    const link = ev.target.closest("a[data-link], a[data-nav]");
    if (!link || ev.ctrlKey || ev.metaKey || ev.shiftKey)
        return;
    ev.preventDefault();
    go(link.getAttribute("href"));
});
window.addEventListener("popstate", route);
// On a narrow screen the list comes first: the chart opens on request.
const narrow = matchMedia("(max-width: 1180px)");
const foldPlot = () => {
    $("plot-box").open = !narrow.matches;
};
narrow.addEventListener("change", foldPlot);
foldPlot();
void (async () => {
    // The names of the districts are needed to describe a search, so wait for them; carry on without if they fail.
    await Promise.all([
        setupForm((q) => {
            const url = toPageUrl(q);
            finished.delete(url); // asked for again: look again
            if (url === shownKey)
                void runSearch(q).catch(fail);
            else
                go(url);
        }).catch(() => undefined),
    ]);
    route();
})();
