"""The routes a router chooses from, read from one config file (configs/route_sets/<name>.json, one line per route).
Adding or removing a route is one line there. Decision record: docs/decisions/route-set-2026-12-11.md."""
import json
from pathlib import Path

ROUTE_SETS = Path(__file__).resolve().parents[2] / "configs" / "route_sets"
COST_KINDS = ("gpu_wall", "tabpfn_pilot")


def load(name_or_path: str = "router_7") -> dict:
    """The route set: {"name", "routes": [{"route", "cost"}], "dropped": [...]}, checked (no duplicates, a known cost
    kind on every route, no route both kept and dropped)."""
    p = Path(name_or_path)
    if not p.suffix:
        p = ROUTE_SETS / f"{name_or_path}.json"
    rs = json.loads(p.read_text())
    names = [r["route"] for r in rs["routes"]]
    bad = [r["route"] for r in rs["routes"] if r.get("cost") not in COST_KINDS]
    if len(set(names)) != len(names) or bad or set(names) & set(rs.get("dropped", [])):
        raise ValueError(f"{p}: duplicate routes, unknown cost kind {bad}, or a route both kept and dropped")
    return rs


def routes(name_or_path: str = "router_7", cost: str | None = None) -> list[str]:
    """The route names in file order, optionally only those with one cost kind."""
    return [r["route"] for r in load(name_or_path)["routes"] if cost is None or r["cost"] == cost]
