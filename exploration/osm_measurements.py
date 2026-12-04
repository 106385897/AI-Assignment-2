"""Measurements for the OpenStreetMap research section.

Run from the project root:  python exploration/osm_measurements.py

Uses only the saved road network and CSV files (no download), so it is quick.
Reports how far each SCATS site had to be moved to reach a road node, whether
two sites share a node, how much longer road paths are than straight lines,
and how well connected the filtered SCATS graph is.
"""
import statistics
import time
from pathlib import Path

import matplotlib.pyplot as plt
import networkx as nx
import osmnx as ox
import pandas as pd


def main():
    start = time.perf_counter()
    graph = ox.load_graphml("data/boroondara_road_network.graphml")
    load_seconds = time.perf_counter() - start

    sites = pd.read_csv("data/scats_osm_nodes.csv")
    candidates = pd.read_csv("data/scats_osm_connections.csv")
    filtered = pd.read_csv("data/scats_filtered_connections.csv")

    print(f"Road graph: {len(graph.nodes)} nodes, {len(graph.edges)} edges "
          f"(loaded from file in {load_seconds:.1f} s)")

    # 1. Snap distance: SCATS coordinate -> matched road node
    snaps = []
    for _, site in sites.iterrows():
        node = graph.nodes[int(site["OSM_Node"])]
        snaps.append(ox.distance.great_circle(
            site["Latitude"], site["Longitude"], node["y"], node["x"]))
    sites["SnapMetres"] = snaps

    print(f"\nSCATS sites: {len(sites)}")
    print(f"Snap distance (m): mean {statistics.mean(snaps):.1f}, "
          f"median {statistics.median(snaps):.1f}, "
          f"min {min(snaps):.1f}, max {max(snaps):.1f}")
    for limit in (50, 100, 150):
        count = sum(1 for d in snaps if d <= limit)
        print(f"  within {limit} m: {count}/{len(snaps)}")

    print("\nFive worst-matched sites:")
    worst = sites.sort_values("SnapMetres", ascending=False).head(5)
    print(worst[["SCATS Number", "Description", "SnapMetres"]]
          .to_string(index=False))

    # 2. Do any two sites share one road node?
    counts = sites.groupby("OSM_Node").size()
    shared = counts[counts > 1]
    print(f"\nDistinct road nodes used: {sites['OSM_Node'].nunique()}/{len(sites)}")
    if shared.empty:
        print("No two sites share a road node.")
    else:
        for node, n in shared.items():
            ids = sites.loc[sites["OSM_Node"] == node, "SCATS Number"].tolist()
            print(f"  Node {node} is shared by sites {ids}")

    # 3. Candidate vs filtered connections, and road/straight-line ratio
    print(f"\nCandidate connections: {len(candidates)}")
    print(f"Kept after audit:      {len(filtered)}")
    print(f"Removed:               {len(candidates) - len(filtered)}")

    coords = sites.set_index("SCATS Number")[["Latitude", "Longitude"]]
    ratios = []
    for _, edge in filtered.iterrows():
        a = coords.loc[int(edge["From"])]
        b = coords.loc[int(edge["To"])]
        straight = ox.distance.great_circle(
            a["Latitude"], a["Longitude"], b["Latitude"], b["Longitude"])
        if straight > 0:
            ratios.append(edge["DistanceKM"] * 1000 / straight)
    print(f"Road distance / straight-line distance: "
          f"mean {statistics.mean(ratios):.2f}, "
          f"median {statistics.median(ratios):.2f}, max {max(ratios):.2f}")

    # 4. Connectivity of the filtered SCATS graph
    scats = nx.DiGraph()
    scats.add_nodes_from(int(s) for s in sites["SCATS Number"])
    for _, edge in filtered.iterrows():
        scats.add_edge(int(edge["From"]), int(edge["To"]))
    print(f"\nFiltered graph: {scats.number_of_nodes()} sites, "
          f"{scats.number_of_edges()} directed connections")
    print("Weakly connected components:",
          nx.number_weakly_connected_components(scats))
    print("Strongly connected components:",
          nx.number_strongly_connected_components(scats))

    # 5. Figure and per-site table
    figures = Path("outputs/figures")
    figures.mkdir(parents=True, exist_ok=True)
    plt.figure(figsize=(6, 3.5))
    plt.hist(snaps, bins=12, color="#3498db", edgecolor="white")
    plt.xlabel("Distance from SCATS coordinate to matched road node (m)")
    plt.ylabel("Number of sites")
    plt.tight_layout()
    plt.savefig(figures / "fig_osm_snap_distances.png", dpi=200)
    plt.close()

    sites[["SCATS Number", "Description", "SnapMetres"]].to_csv(
        "outputs/osm_snap_distances.csv", index=False)
    print("\nSaved outputs/figures/fig_osm_snap_distances.png "
          "and outputs/osm_snap_distances.csv")


if __name__ == "__main__":
    main()