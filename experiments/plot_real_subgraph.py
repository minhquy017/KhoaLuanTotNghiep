# -*- coding: utf-8 -*-
"""Vẽ lại Hình 1.3: Đồ thị con thực tế từ NetworkX đảm bảo 100% kết nối trực tiếp (Attraction --NEAR_BY--> Restaurant --SERVES--> Dish), không nút cô lập, chú thích ngoài khung vẽ."""
import shutil
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import networkx as nx

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.graph.graph_retriever import get_graph_retriever

G = get_graph_retriever().G

# Tìm nút tỉnh Thành phố Huế và tập địa điểm Huế
hue_prov = [n for n, d in G.nodes(data=True) if d.get("node_type") == "Province" and "huế" in str(d.get("name", "")).lower()][0]
hue_places = {u for u, v, d in G.edges(data=True) if d.get("relation") == "LOCATED_IN" and v == hue_prov}

# Tìm các nhà hàng có ít nhất 1 cạnh SERVES
rest_to_dishes = {}
for u, v, d in G.edges(data=True):
    if d.get("relation") == "SERVES" and u in hue_places:
        rest_to_dishes.setdefault(u, []).append((v, d.get("mention_count", 0)))

# Tìm các di tích (Attraction) có cạnh NEAR_BY nối TRỰC TIẾP tới các nhà hàng có cạnh SERVES
attr_to_rests = {}
for u, v, d in G.edges(data=True):
    if d.get("relation") == "NEAR_BY" and u in hue_places and v in hue_places:
        ut, vt = G.nodes[u].get("node_type"), G.nodes[v].get("node_type")
        if ut == "Attraction" and v in rest_to_dishes:
            attr_to_rests.setdefault(u, set()).add(v)
        elif vt == "Attraction" and u in rest_to_dishes:
            attr_to_rests.setdefault(v, set()).add(u)

# Ưu tiên chọn 3 di tích tiêu biểu có nhiều kết nối NEAR_BY tới nhà hàng có SERVES nhất
priority_kw = ["đại nội", "đông ba", "trường tiền", "thiên mụ", "tự đức", "an định", "quốc học"]
ranked_attrs = sorted(
    attr_to_rests.keys(),
    key=lambda n: (
        1 if any(k in str(G.nodes[n].get("name", "")).lower() for k in priority_kw) else 0,
        len(attr_to_rests[n]),
    ),
    reverse=True,
)
chosen_attrs = ranked_attrs[:3]

chosen_rests = set()
for a in chosen_attrs:
    # Lấy 2-3 nhà hàng có nhiều cạnh SERVES nhất nối trực tiếp tới di tích a
    rs = sorted(attr_to_rests[a], key=lambda r: len(rest_to_dishes[r]), reverse=True)[:3]
    chosen_rests.update(rs)

# Giới hạn tối đa 7 nhà hàng để đồ thị thoáng, rõ chữ
chosen_rests = set(sorted(chosen_rests, key=lambda r: len(rest_to_dishes[r]), reverse=True)[:7])

chosen_dishes = set()
for r in chosen_rests:
    ds = sorted(rest_to_dishes[r], key=lambda x: x[1], reverse=True)[:2]
    for d_id, _ in ds:
        chosen_dishes.add(d_id)

sub_nodes = set(chosen_attrs) | chosen_rests | chosen_dishes
SG = nx.DiGraph()
for n in sub_nodes:
    nd = G.nodes[n]
    name = str(nd.get("name", n))
    if len(name) > 22:
        name = name[:20] + "…"
    SG.add_node(n, label=name, ntype=nd.get("node_type", "Place"))

for u, v, d in G.edges(data=True):
    rel = d.get("relation")
    if rel == "SERVES" and u in chosen_rests and v in chosen_dishes:
        SG.add_edge(u, v, relation="SERVES")
    elif rel == "NEAR_BY" and ((u in chosen_attrs and v in chosen_rests) or (v in chosen_attrs and u in chosen_rests)):
        # Chuẩn hóa hướng vẽ từ Attraction -> Restaurant cho gọn
        a_node, r_node = (u, v) if u in chosen_attrs else (v, u)
        SG.add_edge(a_node, r_node, relation="NEAR_BY")

# Đảm bảo 0 nút cô lập
isolated = list(nx.isolates(SG))
SG.remove_nodes_from(isolated)
print(f"Chosen attrs: {[G.nodes[a].get('name') for a in chosen_attrs]}")
print(f"Subgraph: {SG.number_of_nodes()} nodes, {SG.number_of_edges()} edges, isolated={len(isolated)}")

# Bố trí 3 tầng rõ ràng (Attraction bên trái -> Restaurant ở giữa -> Dish bên phải) để KHÔNG BAO GIỜ chồng chéo!
attrs_list = [n for n in SG.nodes() if SG.nodes[n]["ntype"] == "Attraction"]
rests_list = [n for n in SG.nodes() if SG.nodes[n]["ntype"] not in ("Attraction", "Dish")]
dishes_list = [n for n in SG.nodes() if SG.nodes[n]["ntype"] == "Dish"]

pos = {}
for idx, n in enumerate(attrs_list):
    pos[n] = (0.0, 1.0 - (idx + 0.5) / max(len(attrs_list), 1))
for idx, n in enumerate(rests_list):
    pos[n] = (1.0, 1.0 - (idx + 0.5) / max(len(rests_list), 1))
for idx, n in enumerate(dishes_list):
    pos[n] = (2.0, 1.0 - (idx + 0.5) / max(len(dishes_list), 1))

fig, ax = plt.subplots(figsize=(13.5, 7.2))
color_map = {"Attraction": "#e74c3c", "Restaurant": "#3498db", "Cafe": "#1abc9c", "Hotel": "#9b59b6", "Dish": "#f39c12"}
node_colors = [color_map.get(SG.nodes[n]["ntype"], "#3498db") for n in SG.nodes()]
node_sizes = [1150 if SG.nodes[n]["ntype"] == "Attraction" else (850 if SG.nodes[n]["ntype"] == "Dish" else 950) for n in SG.nodes()]

nearby_e = [(u, v) for u, v, d in SG.edges(data=True) if d["relation"] == "NEAR_BY"]
serves_e = [(u, v) for u, v, d in SG.edges(data=True) if d["relation"] == "SERVES"]

nx.draw_networkx_edges(SG, pos, edgelist=nearby_e, edge_color="#5d6d7e", style="dashed", alpha=0.72, width=1.6, arrows=False, ax=ax)
nx.draw_networkx_edges(SG, pos, edgelist=serves_e, edge_color="#d35400", width=1.8, alpha=0.88, arrows=True, arrowsize=14, connectionstyle="arc3,rad=0.05", ax=ax)
nx.draw_networkx_nodes(SG, pos, node_color=node_colors, node_size=node_sizes, edgecolors="#2c3e50", linewidths=1.3, ax=ax)

# Đặt nhãn dịch nhẹ sang trái/phải/trên để không bao giờ bị cắt hoặc đè lên cạnh
for n, (x, y) in pos.items():
    nt = SG.nodes[n]["ntype"]
    lbl = SG.nodes[n]["label"]
    if nt == "Attraction":
        ax.text(x - 0.08, y, lbl, fontsize=9.2, fontweight="bold", ha="right", va="center", bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#e74c3c", alpha=0.9))
    elif nt == "Dish":
        ax.text(x + 0.08, y, lbl, fontsize=9.0, fontweight="bold", ha="left", va="center", bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#f39c12", alpha=0.9))
    else:
        ax.text(x, y + 0.055, lbl, fontsize=8.8, fontweight="bold", ha="center", va="bottom", bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#3498db", alpha=0.9))

ax.set_xlim(-0.75, 2.75)
ax.set_ylim(-0.08, 1.12)
ax.axis("off")

legend_elems = [
    Line2D([0], [0], marker="o", color="w", label="Di tích / Điểm tham quan (Attraction)", markerfacecolor="#e74c3c", markersize=10),
    Line2D([0], [0], marker="o", color="w", label="Nhà hàng / Quán ăn (Restaurant)", markerfacecolor="#3498db", markersize=10),
    Line2D([0], [0], marker="o", color="w", label="Món đặc sản (Dish)", markerfacecolor="#f39c12", markersize=10),
    Line2D([0], [0], color="#5d6d7e", lw=1.8, ls="--", label="Lân cận không gian (NEAR_BY)"),
    Line2D([0], [0], color="#d35400", lw=2.0, label="Phục vụ món ăn (SERVES)"),
]
ax.legend(handles=legend_elems, loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=3, frameon=True, facecolor="white", framealpha=0.95, fontsize=9.5)
ax.set_title(f"Đồ thị con thực tế trích xuất từ NetworkX ({SG.number_of_nodes()} nút, {SG.number_of_edges()} cạnh NEAR_BY & SERVES tại Huế)", fontsize=12, fontweight="bold", pad=12)

plt.tight_layout()
fig_docs = ROOT / "docs" / "figures" / "hue_kg_real_subgraph.png"
fig_tex = ROOT / "thesis-latex" / "img" / "hue_kg_real_subgraph.png"
plt.savefig(fig_docs, dpi=220, bbox_inches="tight")
shutil.copy2(fig_docs, fig_tex)
plt.close()
print("[OK] Regenerated clean connected subgraph:", fig_docs)

