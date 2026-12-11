"""Rebuild the brands and models in app/sources/*_catalog.json from live pages.

Run when a site adds brands or models:   python -m scripts.refresh_catalog
"""

import json
from pathlib import Path

from app.sources import http, olx, standvirtual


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


if __name__ == "__main__":
    refresh_olx()
    refresh_standvirtual()
