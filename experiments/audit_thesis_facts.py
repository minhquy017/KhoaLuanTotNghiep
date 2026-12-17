# -*- coding: utf-8 -*-
"""Kiểm toán toàn bộ số liệu thực tế từ code, NetworkX KG, DB và log benchmark."""
import json
import sqlite3
import sys
from pathlib import Path
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 1. Benchmark 100-query exact numerators/denominators & empty responses
with open(ROOT / "experiments" / "results" / "benchmark_spatial_rag_results.json", "r", encoding="utf-8") as f:
    b100 = json.load(f)

print("=== 1. BENCHMARK 100 QUERIES EXACT STATS ===")
for m in ["zero_shot", "naive_rag", "spatial_graphrag"]:
    rows = [r[m] for r in b100["results"]]
    n = len(rows)
    has_grd = sum(1 for x in rows if x["grounding_rate"] > 0)
    fully_valid = sum(1 for x in rows if x["grounding_rate"] > 0 and x["violation_rate"] == 0)
    empty_or_zero_grd = sum(1 for x in rows if x["grounding_rate"] == 0)
    viol_gt0 = sum(1 for x in rows if x["violation_rate"] > 0)
    avg_grd = sum(x["grounding_rate"] for x in rows) / n
    avg_hal = sum(x["hallucination_rate"] for x in rows) / n
    avg_viol = sum(x["violation_rate"] for x in rows) / n
    avg_dist = sum(x["avg_distance_km"] for x in rows) / n
    avg_dish = sum(x["dish_alignment"] for x in rows) / n
    avg_lat = sum(x["latency"] for x in rows) / n
    print(f"{m:18s}: n={n} | has_grd={has_grd}/{n} | fully_valid={fully_valid}/{n} | zero_grd={empty_or_zero_grd}/{n} | viol>0={viol_gt0}/{n} | grd={avg_grd:.2f} | hal={avg_hal:.2f} | viol={avg_viol:.2f} | dist={avg_dist:.2f} | dish={avg_dish:.2f} | lat={avg_lat:.2f}")

# Find a Group 1 failure case (dish_alignment == 0) for Spatial GraphRAG
g1_zero = [r for r in b100["results"] if r["q"]["category"] == "Spatial_Culinary" and r["spatial_graphrag"]["dish_alignment"] == 0]
print(f"Group 1 Spatial_Culinary with dish_alignment==0: {len(g1_zero)}/40")
for r in g1_zero[:3]:
    print("  Sample G1 fail:", r["q"]["id"], r["q"]["query"], "| target_dish=", r["q"].get("target_dish"), "| SG=", r["spatial_graphrag"], "| ZS=", r["zero_shot"], "| NR=", r["naive_rag"])

# 2. NetworkX KG exact node/edge breakdown (648 active nodes!)
print("\n=== 2. NETWORKX KG EXACT STATS ===")
from src.graph.graph_retriever import get_graph_retriever
gr = get_graph_retriever()
G = gr.G
hue_places = [n for n, d in G.nodes(data=True) if d.get("node_type") == "Place" and d.get("is_hue", 1) == 1]
dishes = [n for n, d in G.nodes(data=True) if d.get("node_type") == "Dish"]
hue_city = [n for n, d in G.nodes(data=True) if d.get("node_type") == "Location" and "hue" in str(n).lower()]

# Hue subgraph edges
hue_place_set = set(hue_places)
serves_hue = [(u, v, d) for u, v, d in G.edges(data=True) if d.get("relation") == "SERVES" and u in hue_place_set]
orig_hue = [(u, v, d) for u, v, d in G.edges(data=True) if d.get("relation") == "ORIGINATED_FROM" and "hue" in str(v).lower()]
serves_dishes = set(v for _, v, _ in serves_hue)
orig_dishes = set(u for u, _, _ in orig_hue)
active_nodes = len(hue_places) + len(serves_dishes) + 1  # places + dishes with SERVES + TP Hue
print(f"Hue places: {len(hue_places)}, Total dishes: {len(dishes)}, Hue SERVES edges: {len(serves_hue)}, Unique SERVES dishes: {len(serves_dishes)}")
print(f"Hue ORIGINATED_FROM edges: {len(orig_hue)}, Unique orig dishes: {len(orig_dishes)}, Overlap SERVES & ORIG: {len(serves_dishes & orig_dishes)}")
print(f"Active nodes (612 places + {len(serves_dishes)} SERVES dishes + 1 Hue city) = {active_nodes}")
print(f"Dishes with ONLY ORIGINATED_FROM (no SERVES): {len(orig_dishes - serves_dishes)}")
print(f"Dishes with neither SERVES nor Hue ORIGINATED_FROM: {len(set(dishes) - serves_dishes - orig_dishes)}")

# Print 25 SERVES edges sorted by mentions/confidence for P2 audit
serves_sorted = sorted(serves_hue, key=lambda x: (x[2].get("mention_count", 0), x[2].get("confidence", 0)), reverse=True)
print("\nTop 25 SERVES edges in Hue KG:")
for i, (u, v, d) in enumerate(serves_sorted[:25], 1):
    pname = G.nodes[u].get("name", u)
    dname = G.nodes[v].get("name", v)
    print(f"  {i:02d}. {pname} -> {dname} | conf={d.get('confidence')} | mentions={d.get('mention_count')}")

# 3. Data collection timestamps from files / DB
print("\n=== 3. DATA TIMESTAMPS ===")
for p in sorted((ROOT / "data").rglob("*")):
    if p.is_file() and p.suffix in {".db", ".sqlite", ".csv", ".json", ".gpickle", ".graphml"}:
        mt = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        print(f"  {p.relative_to(ROOT)} | {p.stat().st_size:,} bytes | mtime={mt}")

# 4. Sample itinerary TC-76 from ItineraryPlanner
print("\n=== 4. SAMPLE ITINERARY (TC-76: 1 day Couples) ===")
from src.planner.itinerary_planner import get_itinerary_planner
planner = get_itinerary_planner()
plan = planner.plan_itinerary(num_days=1, trip_type="Couples")
print(planner.format_itinerary_markdown(plan)[:2200])

