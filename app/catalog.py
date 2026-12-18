"""Turns what people type ("vw", "MT07", "Castelo Branco") into exact slugs.

Brands and models are those of OLX plus the ones only Standvirtual, PiscaPisca or Auto.PT has. Each source translates our slugs to its own.

Anything that can't be resolved is an error with suggestions: a typo must never look like
"no ads found".
"""

from difflib import get_close_matches

from app.schema import ApiError, CatalogItem, VehicleType
from app.sources import autopt, piscapisca, standvirtual
from app.sources.olx import CATALOG
from app.textutil import key

# Portuguese districts, with the sites' slugs (OLX's and Standvirtual's; no hyphens: "castelobranco").
REGIONS = [
    CatalogItem(slug=slug, name=name)
    for slug, name in {
        "aveiro": "Aveiro", "beja": "Beja", "braga": "Braga", "braganca": "Bragança",
        "castelobranco": "Castelo Branco", "coimbra": "Coimbra", "evora": "Évora", "faro": "Faro",
        "guarda": "Guarda", "leiria": "Leiria", "lisboa": "Lisboa", "portalegre": "Portalegre",
        "porto": "Porto", "santarem": "Santarém", "setubal": "Setúbal", "vianadocastelo": "Viana do Castelo",
        "vilareal": "Vila Real", "viseu": "Viseu",
    }.items()
]  # fmt: skip


ALIASES = {"vw": "volkswagen"}  # what people type -> a name or slug in the catalogue


def _match(text: str, items: list[CatalogItem]) -> CatalogItem | None:
    """Exact match on slug or name; otherwise an unambiguous prefix ("mercedes" -> Mercedes-Benz)."""
    wanted = ALIASES.get(key(text), key(text))
    for item in items:
        if wanted in (key(item.slug), key(item.name)):
            return item
    if len(wanted) >= 3:
        hits = [i for i in items if key(i.slug).startswith(wanted) or key(i.name).startswith(wanted)]
        if len(hits) == 1:
            return hits[0]
    return None


def _suggest(text: str, items: list[CatalogItem]) -> list[str]:
    wanted = key(text)
    by_key = {key(i.name): i.name for i in items}
    starts = [name for k, name in by_key.items() if wanted and (k.startswith(wanted) or wanted.startswith(k))]
    close = [by_key[k] for k in get_close_matches(wanted, by_key, n=5, cutoff=0.6)]
    return list(dict.fromkeys(close + starts))[:5]


def _union(*pairs: tuple[str, str]) -> list[CatalogItem]:
    """(slug, name) pairs without repeated slugs, by name."""
    unique: dict[str, str] = {}
    for slug, name in pairs:
        unique.setdefault(slug, name)
    items = [CatalogItem(slug=slug, name=name) for slug, name in unique.items()]
    return sorted(items, key=lambda item: item.name.lower())


def brands(vehicle_type: VehicleType) -> list[CatalogItem]:
    return _union(
        *((b["slug"], b["name"]) for b in CATALOG.get(vehicle_type.value, [])),
        *((b.slug, b.name) for b in standvirtual.NAMES[vehicle_type]),
        *((b.slug, b.name) for b in piscapisca.NAMES[vehicle_type]),
        *((b.slug, b.name) for b in autopt.NAMES[vehicle_type]),
    )


def models(vehicle_type: VehicleType, brand_slug: str) -> list[CatalogItem]:
    olx_models = next((b["models"] for b in CATALOG.get(vehicle_type.value, []) if b["slug"] == brand_slug), [])
    on_sv = standvirtual.brand_names(vehicle_type, brand_slug)
    on_pp = piscapisca.brand_names(vehicle_type, brand_slug)
    on_ap = autopt.brand_names(vehicle_type, brand_slug)
    return _union(
        *((m["slug"], m["name"]) for m in olx_models),
        *(on_sv.models.values() if on_sv else ()),
        *(on_pp.models.items() if on_pp else ()),
        *(on_ap.models.values() if on_ap else ()),
    )


def expand_model(vehicle_type: VehicleType, brand_slug: str, model_slug: str) -> list[str]:
    """What a model stands for: usually just itself, but "Série 3" is also 316, 318, 320..."""
    brand = standvirtual.brand_names(vehicle_type, brand_slug)
    return [model_slug] + (brand.families.get(model_slug, []) if brand else [])


def resolve_brand(vehicle_type: VehicleType, text: str) -> CatalogItem:
    items = brands(vehicle_type)
    if match := _match(text, items):
        return match
    raise ApiError(
        "unknown_brand",
        f"Não há nenhuma marca de {'carros' if vehicle_type.value == 'car' else 'motas'} chamada '{text}'.",
        suggestions=_suggest(text, items),
    )


def resolve_model(vehicle_type: VehicleType, brand: CatalogItem, text: str) -> CatalogItem:
    items = models(vehicle_type, brand.slug)
    if match := _match(text, items):
        return match
    message = f"{brand.name} não tem nenhum modelo chamado '{text}'."
    # "Tracer 700", "Clio RS": a model followed by a version.
    words = text.split()
    for count in range(len(words) - 1, 0, -1):
        wanted = key(" ".join(words[:count]))
        if base := next((i for i in items if wanted in (key(i.slug), key(i.name))), None):
            message += f" Experimenta model='{base.name}' com text='{' '.join(words[count:])}'."
            break
    raise ApiError("unknown_model", message, suggestions=_suggest(text, items))


def find_region(text: str) -> CatalogItem | None:
    return _match(text, REGIONS)


def resolve_region(text: str) -> CatalogItem:
    if match := find_region(text):
        return match
    raise ApiError(
        "unknown_region",
        f"'{text}' não é um distrito português que conheçamos. Para uma cidade, usa 'city'.",
        suggestions=_suggest(text, REGIONS),
    )
