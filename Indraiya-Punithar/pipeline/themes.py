"""Reusable sacred documentary colour theme manager with anti-repeat history."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Curated sacred editorial palettes (disciplined 3-colour restraint matching temp1-temp5)
THEME_CATALOG: list[dict[str, str]] = [
    {
        "id": "royal_sapphire_gold",
        "name": "Royal Sapphire & Antique Gold",
        "primary": "#103260",
        "primary_glow": "#23589E",
        "primary_dark": "#07172E",
        "accent": "#D8B25E",
        "accent_soft": "#F1D99B",
        "ivory": "#FCFAF5",
        "mist": "#C8D6EA",
        "ink": "#132135",
        "muted": "#516178",
        "on_accent": "#FAF6EE",
        "symbolism": "Royal grace, wisdom, heaven opened; complements St. Stephen's Prado dalmatic.",
    },
    {
        "id": "burgundy_champagne",
        "name": "Burgundy & Champagne",
        "primary": "#6E182B",
        "primary_glow": "#A12C45",
        "primary_dark": "#29070F",
        "accent": "#E6CFA3",
        "accent_soft": "#F5E7C8",
        "ivory": "#FCF9F6",
        "mist": "#EBCAD0",
        "ink": "#2C141A",
        "muted": "#724F57",
        "on_accent": "#FDF9F3",
        "symbolism": "Martyrdom, sacrificial love, liturgical warmth.",
    },
    {
        "id": "emerald_gold",
        "name": "Emerald Green & Gold",
        "primary": "#0F4C3A",
        "primary_glow": "#1D785D",
        "primary_dark": "#062119",
        "accent": "#DDB85C",
        "accent_soft": "#F3DF9E",
        "ivory": "#FAFBF7",
        "mist": "#C2E0D5",
        "ink": "#102920",
        "muted": "#4B695F",
        "on_accent": "#F8FBF6",
        "symbolism": "Ordinary Time hope, growth in grace, renewal.",
    },
    {
        "id": "deep_purple_silver",
        "name": "Deep Purple & Silver",
        "primary": "#3D1E5B",
        "primary_glow": "#64388F",
        "primary_dark": "#1B0B2B",
        "accent": "#D4D8E2",
        "accent_soft": "#ECEEF3",
        "ivory": "#FAF9FC",
        "mist": "#D8CCE8",
        "ink": "#211430",
        "muted": "#615173",
        "on_accent": "#FBF9FE",
        "symbolism": "Penance, contemplation, sacred mystery.",
    },
    {
        "id": "teal_warm_gold",
        "name": "Teal & Warm Gold",
        "primary": "#0F4C5C",
        "primary_glow": "#1F7A8C",
        "primary_dark": "#062129",
        "accent": "#E0A955",
        "accent_soft": "#F4D59B",
        "ivory": "#F9FBFA",
        "mist": "#C1DCE2",
        "ink": "#102A31",
        "muted": "#4B6970",
        "on_accent": "#F6FBFB",
        "symbolism": "Living water, calm perseverance, serene contemplation.",
    },
    {
        "id": "wine_red_bronze",
        "name": "Wine Red & Bronze",
        "primary": "#5E1C28",
        "primary_glow": "#8F2F40",
        "primary_dark": "#25090F",
        "accent": "#C99362",
        "accent_soft": "#E8C39E",
        "ivory": "#FCF9F5",
        "mist": "#E5C6CB",
        "ink": "#2A1519",
        "muted": "#6F4E54",
        "on_accent": "#FDF9F4",
        "symbolism": "Deep devotion, endurance, sacred heritage.",
    },
    {
        "id": "forest_cream",
        "name": "Forest Green & Cream",
        "primary": "#1E3F2C",
        "primary_glow": "#336647",
        "primary_dark": "#0D1E14",
        "accent": "#E9D9B8",
        "accent_soft": "#F5ECDA",
        "ivory": "#FCFBF7",
        "mist": "#CBDACD",
        "ink": "#16261D",
        "muted": "#4E6357",
        "on_accent": "#FCF9F2",
        "symbolism": "Monastic peace, creation care, quiet faithfulness.",
    },
    {
        "id": "charcoal_rose_gold",
        "name": "Charcoal & Rose Gold",
        "primary": "#262830",
        "primary_glow": "#434754",
        "primary_dark": "#111216",
        "accent": "#DFA79A",
        "accent_soft": "#F3D1C9",
        "ivory": "#FAF9F8",
        "mist": "#D6D7DC",
        "ink": "#1C1E24",
        "muted": "#5E626E",
        "on_accent": "#FDFBF9",
        "symbolism": "Humility, quiet dignity, timeless documentary elegance.",
    },
    {
        "id": "midnight_ivory",
        "name": "Midnight Blue & Ivory",
        "primary": "#152342",
        "primary_glow": "#283E70",
        "primary_dark": "#080F1E",
        "accent": "#EFE5CF",
        "accent_soft": "#FAF4E7",
        "ivory": "#FCFAF7",
        "mist": "#C8D0E3",
        "ink": "#141D30",
        "muted": "#525D75",
        "on_accent": "#FAF7F2",
        "symbolism": "Night vigil, Marian serenity, heavenly light.",
    },
    {
        "id": "ochre_espresso",
        "name": "Deep Espresso & Sacred Ochre",
        "primary": "#3B2418",
        "primary_glow": "#66402B",
        "primary_dark": "#1A0E08",
        "accent": "#DCA950",
        "accent_soft": "#F2D59A",
        "ivory": "#FCF9F4",
        "mist": "#E1D0C5",
        "ink": "#241710",
        "muted": "#6B5244",
        "on_accent": "#FCF8F1",
        "symbolism": "Franciscan simplicity, desert spirituality, warm parchment.",
    },
]


def load_theme_history(history_path: Path) -> dict[str, Any]:
    if not history_path.exists():
        return {"schema_version": 1, "used_themes": []}
    return json.loads(history_path.read_text(encoding="utf-8"))


def get_theme_by_id(theme_id: str) -> dict[str, str]:
    for t in THEME_CATALOG:
        if t["id"] == theme_id:
            return dict(t)
    raise ValueError(f"Unknown theme_id '{theme_id}'. Available: {[t['id'] for t in THEME_CATALOG]}")


def select_daily_theme(
    history_path: Path,
    requested_theme_id: str | None = None,
    date_str: str | None = None,
) -> dict[str, str]:
    """Select an unused theme (or validate requested theme isn't previously used for a different date)."""
    history = load_theme_history(history_path)
    used_entries = history.get("used_themes", [])
    used_ids_other_dates = {
        e["theme_id"] for e in used_entries if not (date_str and e.get("date") == date_str)
    }

    if requested_theme_id:
        theme = get_theme_by_id(requested_theme_id)
        if requested_theme_id in used_ids_other_dates:
            raise ValueError(
                f"Theme '{requested_theme_id}' was already used on a previous date. "
                "Pick a unique unused theme to preserve daily visual variety."
            )
        return theme

    for theme in THEME_CATALOG:
        if theme["id"] not in used_ids_other_dates:
            return dict(theme)
    raise RuntimeError("All built-in themes have been used; add new unique palettes to THEME_CATALOG.")


def record_theme_usage(
    history_path: Path,
    date_str: str,
    saint_name: str,
    theme: dict[str, str],
) -> None:
    history = load_theme_history(history_path)
    used = [e for e in history.get("used_themes", []) if e.get("date") != date_str]
    used.append(
        {
            "date": date_str,
            "saint": saint_name,
            "theme_id": theme["id"],
            "name": theme["name"],
            "primary": theme["primary"],
            "accent": theme["accent"],
            "ivory": theme["ivory"],
        }
    )
    history["used_themes"] = used
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(json.dumps(history, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
