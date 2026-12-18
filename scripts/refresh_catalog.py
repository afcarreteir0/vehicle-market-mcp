"""Rebuild the brands and models in app/sources/*_catalog.json from live pages.

Run when a site adds brands or models:   python -m scripts.refresh_catalog
"""

import gzip
import json
import re
import time
from pathlib import Path

import requests

from app.sources import autopt, http, olx, piscapisca, standvirtual
from app.schema import VehicleType


def _save(file: Path, catalog: dict[str, list[dict]]) -> None:
    # One brand per line: readable diffs without a huge file.
    lines = []
    for vehicle_type, brands in catalog.items():
        rows = ",\n  ".join(json.dumps(b, ensure_ascii=False) for b in brands)
        lines.append(f'"{vehicle_type}": [\n  {rows}\n]')
    file.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
    for vehicle_type, brands in catalog.items():
        print(file.stem, vehicle_type, len(brands), "brands,", sum(len(b["models"]) for b in brands), "models")


def _by_name(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda item: item["name"].lower())


def refresh_olx() -> None:
    state = olx.extract_state(http.get(f"{olx.BASE_URL}/carros-motos-e-barcos/carros/"))
    categories = state["categories"]["list"]

    models: dict[int, list[dict]] = {}
    for group in state["listing"]["filters"]["data"]["filter_enum_modelo"]:
        for option in group["options"]:
            for category_id in option["categories"]:
                models.setdefault(category_id, []).extend(
                    {"slug": v["value"], "name": v["label"]} for v in group["values"]
                )

    catalog = {}
    for vehicle_type, (root_id, _) in olx.CATEGORIES.items():
        brands = []
        for brand_id in categories[str(root_id)]["children"]:
            brand = categories.get(str(brand_id))
            if brand:
                unique = {m["slug"]: m for m in models.get(brand_id, [])}
                brands.append(
                    {
                        "id": brand_id,
                        "slug": brand["path"].split("/")[-1],
                        "name": "Volkswagen" if brand["name"] == "VW" else brand["name"],
                        "models": _by_name(list(unique.values())),
                    }
                )
        catalog[vehicle_type.value] = _by_name(brands)
    _save(olx.CATALOG_FILE, catalog)


def _options(state: dict) -> list[dict]:
    return [
        {"slug": option["id"], "name": option["name"]}
        for group in state["values"]
        for option in group["values"]
        if option["name"].lower() not in ("sonstige", "other", "outra")
    ]


def refresh_standvirtual() -> None:
    catalog = {}
    for vehicle_type, path in standvirtual.CATEGORIES.items():
        html = http.get(f"{standvirtual.BASE_URL}/{path}")
        states = standvirtual.extract_query(html, "filters")["filters"]["states"]

        makes: list[dict] = []
        models: dict[str, list[dict]] = {}  # make -> its models
        sub_models: dict[tuple[str, str], list[dict]] = {}  # (make, family) -> its models
        for state in states:
            when = {c["filterId"]: c["value"] for c in state.get("conditions") or []}
            if state["filterId"] == "filter_enum_make":
                makes = _options(state)
            elif state["filterId"] == "filter_enum_model":
                models[when["filter_enum_make"]] = _options(state)
            elif state["filterId"] == "filter_enum_engine_code":
                sub_models[when["filter_enum_make"], when["filter_enum_model"]] = _options(state)

        brands = []
        for make in _by_name(makes):
            families = []
            plain = {}
            for model in models.get(make["slug"], []):
                children = sub_models.get((make["slug"], model["slug"]))
                if children:
                    families.append({**model, "models": [c["slug"] for c in children]})
                    plain |= {c["slug"]: c for c in children}
                else:
                    plain[model["slug"]] = model
            brand = {**make, "models": _by_name(list(plain.values()))}
            if families:
                brand["families"] = _by_name(families)
            brands.append(brand)
        catalog[vehicle_type.value] = brands
    _save(standvirtual.CATALOG_FILE, catalog)


def _name(slug: str) -> str:
    """'proace-city' -> 'Proace City'. Only used for what no other site has: otherwise we use their name."""
    return " ".join(w.upper() if len(w) <= 2 or re.search(r"\d", w) else w.capitalize() for w in slug.split("-"))


def refresh_piscapisca() -> None:
    """Its sitemap lists every page: /carros/bmw, /carros/bmw/serie-3, /carros/bmw/serie-3/320."""
    sitemap = http.get(f"{piscapisca.BASE_URL}/lst/brands-models.xml")
    brands: dict[str, dict[str, list[str]]] = {}
    for path in sorted(re.findall(rf"<loc>{re.escape(piscapisca.BASE_URL)}/carros/([^<?]+)</loc>", sitemap)):
        brand, *rest = path.strip("/").split("/")
        models = brands.setdefault(brand, {})
        if rest and rest[0] != "outro":
            versions = models.setdefault(rest[0], [])
            versions.extend(rest[1:2])
    if not brands:
        raise SystemExit("PiscaPisca's sitemap has no brands: it probably changed")
    catalog = [
        {
            "slug": brand,
            "name": _name(brand),
            "models": [
                {"slug": model, "name": _name(model), **({"versions": versions} if versions else {})}
                for model, versions in models.items()
            ],
        }
        for brand, models in brands.items()
    ]
    _save(piscapisca.CATALOG_FILE, {"car": catalog})


def _sitemap(name: str) -> list[str]:
    """The addresses in one of Auto.PT's (gzipped) sitemaps."""
    time.sleep(1)
    response = requests.get(f"{autopt.BASE_URL}/sitemap/{name}.xml.gz", headers={"User-Agent": http.USER_AGENT}, timeout=30)
    response.raise_for_status()
    return re.findall(r"<loc>([^<]+)</loc>", gzip.decompress(response.content).decode("utf-8"))


def refresh_autopt() -> None:
    """Its sitemaps list every brand (/carros-usados/bmw) and model (/carros-usados/bmw/320)."""
    catalog = {}
    for vehicle_type, category, prefix in ((VehicleType.car, "carros-usados", "car"), (VehicleType.motorcycle, "motas-usadas", "bike")):
        brands: dict[str, list[str]] = {}
        for url in _sitemap(f"sitemap_{prefix}_makes"):
            brand = url.rstrip("/").removeprefix(f"{autopt.BASE_URL}/{category}").strip("/")
            if brand and "/" not in brand:
                brands.setdefault(brand, [])
        for url in _sitemap(f"sitemap_{prefix}_make_model"):
            brand, _, model = url.removeprefix(f"{autopt.BASE_URL}/{category}/").strip("/").partition("/")
            if brand in brands and model and "/" not in model and model not in brands[brand]:
                brands[brand].append(model)
        if not brands:
            raise SystemExit("Auto.PT's sitemap has no brands: it probably changed")
        catalog[vehicle_type.value] = _by_name(
            [{"slug": b, "name": _name(b), "models": [{"slug": m, "name": _name(m)} for m in models]} for b, models in brands.items()]
        )
    _save(autopt.CATALOG_FILE, catalog)


if __name__ == "__main__":
    refresh_olx()
    refresh_standvirtual()
    refresh_piscapisca()
    refresh_autopt()
