import datetime
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

# 現有賽季清單（出新賽季時在這裡加上新賽季名稱即可）
LEAGUES: List[str] = [
    "Runes of Aldur",
    "Forbidden Rites",
    "Standard",
]

ENDPOINTS: List[str] = [
    "https://poe.ninja/poe2/api/economy/exchange/current/overview",
    "https://poe.ninja/api/economy/exchange/current/overview",
]

CATEGORIES: List[str] = [
    "Currency",
    "Fragments",
    "AbyssalBones",
    "UncutGems",
    "LineageSupports",
    "Essences",
    "SoulCores",
    "Idols",
    "Runes",
    "Omens",
    "Expedition",
    "LiquidEmotions",
    "Catalysts",
]

OUTPUT_FILE = Path("ninja.json")
TIMEOUT = 20


def to_float(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(v)
        return n if n == n and abs(n) != float("inf") else None
    except (TypeError, ValueError):
        return None


def get_json(url: str, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PoE2ArbitrageSync/1.0",
        "Accept": "application/json",
    }
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
        if resp.status_code != 200:
            return None
        data = resp.json()
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def fetch_category(league: str, category: str) -> Dict[str, Any]:
    for base in ENDPOINTS:
        data = get_json(base, {"league": league, "type": category})
        if data and (data.get("lines") or data.get("items") or data.get("core")):
            return data
    return {}


def parse_category(payload: Dict[str, Any], category: str) -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    meta_map: Dict[str, Dict[str, Any]] = {}

    for raw_item in payload.get("items") or []:
        if not isinstance(raw_item, dict):
            continue
        item_id = str(raw_item.get("id") or raw_item.get("name") or "").strip()
        if item_id:
            meta_map[item_id] = {
                "id": item_id,
                "name": raw_item.get("name") or item_id,
                "category": category,
                "detailsId": raw_item.get("detailsId"),
            }

    for line in payload.get("lines") or []:
        if not isinstance(line, dict):
            continue
        key = str(line.get("id") or line.get("name") or "").strip()
        if not key:
            continue

        meta = meta_map.get(key, {})
        value = to_float(
            line.get("primaryValue")
            if line.get("primaryValue") is not None
            else line.get("chaosValue")
        )
        volume_per_hour = to_float(
            line.get("volumePrimaryValue")
            if line.get("volumePrimaryValue") is not None
            else (line.get("volume") if line.get("volume") is not None else line.get("count"))
        )

        pairs: List[Dict[str, Any]] = []
        for field in ("pairs", "exchangePairs", "rates", "conversions"):
            raw_pairs = line.get(field)
            if isinstance(raw_pairs, list):
                for p in raw_pairs:
                    if isinstance(p, dict):
                        pairs.append(p)

        entry = result.setdefault(
            key,
            {
                "id": key,
                "name": meta.get("name") or line.get("name") or key,
                "category": category,
                "value": value,
                "volumePerHour": volume_per_hour,
                "pairs": pairs,
                "raw": line,
            },
        )
        if value is not None:
            entry["value"] = value
        if volume_per_hour is not None:
            entry["volumePerHour"] = volume_per_hour
        if pairs:
            entry["pairs"] = pairs

    return result


def pick_major_currencies(items: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    targets = {
        "divine": ["divine", "divine-orb", "divine orb"],
        "chaos": ["chaos", "chaos-orb", "chaos orb"],
        "exalted": ["exalted", "exalted-orb", "exalted orb"],
    }
    output: Dict[str, Any] = {}
    for key, names in targets.items():
        found = None
        for k, v in items.items():
            if k.lower() in names or str(v.get("name") or "").lower() in names:
                found = v
                break
        if found:
            output[key] = {
                "id": found.get("id"),
                "name": found.get("name"),
                "value": found.get("value"),
                "volumePerHour": found.get("volumePerHour"),
                "pairs": found.get("pairs") or [],
            }
        else:
            output[key] = None
    return output


def build_league_data(league: str) -> Dict[str, Any]:
    merged_items: Dict[str, Dict[str, Any]] = {}
    fetched_cats: List[str] = []

    for cat in CATEGORIES:
        payload = fetch_category(league, cat)
        if payload:
            fetched_cats.append(cat)
            merged_items.update(parse_category(payload, cat))

    return {
        "league": league,
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "categories": fetched_cats,
        "majorCurrencies": pick_major_currencies(merged_items),
        "items": merged_items,
    }


def main() -> None:
    existing: Dict[str, Any] = {}
    if OUTPUT_FILE.exists():
        try:
            loaded = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except Exception:
            existing = {}

    leagues_obj: Dict[str, Any] = (
        dict(existing["leagues"])
        if isinstance(existing.get("leagues"), dict)
        else {}
    )

    for league in LEAGUES:
        block = build_league_data(league)
        if not block["items"] and league in leagues_obj and isinstance(leagues_obj[league], dict) and leagues_obj[league].get("items"):
            continue
        leagues_obj[league] = block

    final_json = {
        "source": "poe.ninja",
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "defaultLeague": LEAGUES[0] if LEAGUES else "Runes of Aldur",
        "leagues": leagues_obj,
    }

    OUTPUT_FILE.write_text(
        json.dumps(final_json, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Updated {OUTPUT_FILE} for leagues: {list(leagues_obj.keys())}")


if __name__ == "__main__":
    main()
