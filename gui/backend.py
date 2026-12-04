"""Backend helpers for the TBRGS GUI.

Everything in this module is plain Python (no Tkinter), so it can be unit
tested without opening a window. It wraps the team's routing service, the
seven Part A search algorithms and the saved model-comparison files.
"""
import csv
import glob
import numbers
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"
MAX_ROUTES = 5

# Built-in defaults, used when the config file is missing or invalid.
DEFAULTS = {
    "routing": {"use_traffic": True, "max_routes": MAX_ROUTES},
    "gui": {
        "window_title": "TBRGS - Boroondara Traffic-Based Route Guidance",
        "default_origin": 2000,
        "default_destination": 3002,
    },
    "paths": {
        "route_map_png": "outputs/top_five_osm_routes.png",
        "figures_dir": "outputs/figures",
        "comparison_table": "outputs/comparison_table.csv",
    },
}


def use_project_root():
    """The routing code reads 'data/...' with relative paths, so work from the project root."""
    os.chdir(PROJECT_ROOT)
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))


# ---------------------------------------------------------------- config

def clamp_routes(value, maximum=MAX_ROUTES):
    """Turn any input into a route count between 1 and `maximum`."""
    try:
        number = int(str(value).strip())
    except ValueError:
        number = maximum
    return max(1, min(maximum, number))


def load_config(path=CONFIG_PATH):
    """Load the YAML config over the defaults. Never raises: bad input falls back."""
    config = {section: dict(values) for section, values in DEFAULTS.items()}
    try:
        import yaml
        with open(path, "r", encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle) or {}
        for section, values in loaded.items():
            if section in config and isinstance(values, dict):
                config[section].update(values)
    except Exception as error:  # missing file, bad YAML, pyyaml not installed
        print(f"Config not loaded ({error}); using built-in defaults.")
    config["routing"]["max_routes"] = clamp_routes(config["routing"].get("max_routes"))
    config["routing"]["use_traffic"] = bool(config["routing"].get("use_traffic", True))
    return config


def save_config(config, path=CONFIG_PATH):
    """Write the config back to YAML (used by the Settings tab)."""
    import yaml
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(config, handle, sort_keys=False)


# ------------------------------------------------------- sites and input

_network_cache = None


def load_network():
    """Return (graph, sites). `sites` maps SCATS number to name, latitude, longitude.

    Only sites that exist in the routing graph are kept, so every dropdown
    choice is guaranteed to be routable.
    """
    global _network_cache
    if _network_cache is None:
        from routing.top_five_routes import load_graph
        graph = load_graph(use_traffic=False)
        table = pd.read_csv(PROJECT_ROOT / "data" / "scats_sites_complete.csv")
        sites = {}
        for _, row in table.iterrows():
            site = int(row["SCATS Number"])
            if site in graph:
                sites[site] = {
                    "name": str(row["Description"]),
                    "lat": float(row["Latitude"]),
                    "lon": float(row["Longitude"]),
                }
        _network_cache = (graph, sites)
    return _network_cache


def site_label(site, sites):
    """Dropdown text such as '970 - WARRIGAL/HIGH ST RD'."""
    return f"{site} - {sites[site]['name']}" if site in sites else str(site)


def validate_site(text, valid_ids=None):
    """Return the SCATS number in `text` as an int, or raise ValueError with a clear message.

    Accepts a plain number ('2000') or dropdown text ('2000 - NAME').
    """
    text = str(text).strip()
    if not text:
        raise ValueError("Please enter a SCATS site number.")
    match = re.match(r"^(\d+)(\s*[-:].*)?$", text)
    if not match:
        raise ValueError(f"'{text}' is not a valid SCATS site number.")
    site = int(match.group(1))
    if valid_ids and site not in valid_ids:
        raise ValueError(f"{site} is not a known SCATS site in the Boroondara network.")
    return site


def validate_pair(start, destination):
    """Reject a trip that starts and ends at the same site."""
    if start == destination:
        raise ValueError("Origin and destination are the same site.")


# --------------------------------------------------------------- routing

def get_top_routes(start, destination, use_traffic=True, k=MAX_ROUTES):
    """Call the team's routing service and return at most k routes (may be empty)."""
    from routing.route_service import get_routes
    routes = get_routes(start, destination, use_traffic=use_traffic)
    return routes[:clamp_routes(k)]


def routes_to_rows(routes):
    """Flatten route dictionaries into display and CSV rows."""
    rows = []
    for route in routes:
        seconds = route.get("travel_time_seconds")
        rows.append({
            "route": route["route_number"],
            "travel_time_min": None if seconds is None else round(seconds / 60, 2),
            "distance_km": route["distance_km"],
            "sites": len(route["scats_sites"]),
            "path": " > ".join(str(s) for s in route["scats_sites"]),
            "source": ", ".join(route.get("flow_sources", [])) or "n/a",
        })
    return rows


def export_routes_csv(routes, path):
    """Save the displayed routes to a CSV file."""
    rows = routes_to_rows(routes)
    if not rows:
        raise ValueError("There are no routes to export.")
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# ------------------------------------------------- Part A algorithm panel

def _extract_path(result):
    """Find the list of SCATS sites in whatever an algorithm returned."""
    def is_path(value):
        return (isinstance(value, (list, tuple)) and len(value) > 0
                and all(isinstance(x, numbers.Integral) for x in value))

    if isinstance(result, dict):
        for key in ("path", "route"):
            if is_path(result.get(key)):
                return [int(x) for x in result[key]]
        return None
    if is_path(result):
        return [int(x) for x in result]
    if isinstance(result, (list, tuple)):
        for item in result:
            if is_path(item):
                return [int(x) for x in item]
    return None


def _path_time_seconds(graph, path):
    """Sum the travel-time edge weights along a path, or None if an edge is missing."""
    total = 0.0
    for a, b in zip(path, path[1:]):
        try:
            total += graph[a][b]["travel_time_seconds"]
        except KeyError:
            return None
    return total


def run_algorithms(start, destination):
    """Run all seven Part A algorithms on the same traffic-aware graph.

    Returns one row per algorithm. A failure in one algorithm is recorded in
    its row and does not stop the others.
    """
    from routing.top_five_routes import load_graph
    from routing.astar_traffic import astar, load_coordinates
    from routing.bfs_traffic import bfs
    from routing.dfs_traffic import dfs
    from routing.gbfs_traffic import gbfs
    from routing.ucs_traffic import ucs
    from routing.cus1_traffic import cus1
    from routing.cus2_traffic import cus2

    graph = load_graph(use_traffic=True, allow_historical_fallback=True)
    coords = load_coordinates()
    runners = [
        ("BFS", lambda: bfs(graph, start, destination)),
        ("DFS", lambda: dfs(graph, start, destination)),
        ("GBFS", lambda: gbfs(graph, coords, start, destination)),
        ("A*", lambda: astar(graph, coords, start, destination)),
        ("UCS", lambda: ucs(graph, start, destination)),
        ("CUS1", lambda: cus1(graph, start, destination)),
        ("CUS2", lambda: cus2(graph, coords, start, destination)),
    ]

    rows = []
    for name, run in runners:
        row = {"algorithm": name, "found": False, "path": [], "travel_time_seconds": None,
               "hops": None, "nodes_created": None, "runtime_ms": None, "error": ""}
        began = time.perf_counter()
        try:
            result = run()
            row["runtime_ms"] = round((time.perf_counter() - began) * 1000, 2)
            path = _extract_path(result)
            if path:
                row["found"] = True
                row["path"] = path
                row["hops"] = len(path) - 1
                row["travel_time_seconds"] = _path_time_seconds(graph, path)
            if isinstance(result, dict):
                row["nodes_created"] = result.get("nodes_created")
        except Exception as error:
            row["error"] = f"{type(error).__name__}: {error}"
        rows.append(row)
    return rows


# --------------------------------------------------------- model results

def read_comparison_table(path="outputs/comparison_table.csv"):
    """Load the model comparison table, or None if it does not exist."""
    full = PROJECT_ROOT / path
    return pd.read_csv(full) if full.exists() else None


def list_figures(folder="outputs/figures"):
    """Return the comparison graph files, sorted by name."""
    return sorted(glob.glob(str(PROJECT_ROOT / folder / "*.png")))


def get_assumptions():
    """Read the travel-time constants straight from the team's travel_time module."""
    try:
        from routing import travel_time as tt
        return {
            "Speed limit (km/h)": tt.MAX_SPEED,
            "Intersection delay (s)": tt.INTERSECTION_DELAY,
            "Assumed road capacity (veh/h)": tt.MAX_FLOW,
        }
    except Exception:
        return {}
