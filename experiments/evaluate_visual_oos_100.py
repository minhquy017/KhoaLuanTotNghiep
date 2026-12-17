# -*- coding: utf-8 -*-
import os, sys, json, time
import numpy as np
from pathlib import Path
from collections import defaultdict

ROOT = Path(r"d:\Khóa luận")
sys.path.insert(0, str(ROOT))

from src.rag.visual_retriever import get_visual_retriever

MANIFEST_PATH = ROOT / "data" / "processed" / "visual_oos_100" / "oos_manifest.json"
OUT_JSON = ROOT / "experiments" / "results" / "visual_oos_100_results.json"

def main():
    vr = get_visual_retriever()
    assert vr.is_ready(), "VisualRetriever not ready!"

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    print(f"Evaluating {len(manifest)} fresh out-of-sample images against 3528-image ChromaDB index...")

    top1_hit = 0
    top3_hit = 0
    fallback_count = 0
    sims = []
    latencies_ms = []
    grp_stats = defaultdict(lambda: {"n": 0, "top1": 0, "top3": 0, "fallback": 0, "sims": []})
    details = []

    for item in manifest:
        fp = str(ROOT / item["file_path"])
        true_pid = item["place_id"]
        grp = item["group"]

        t0 = time.perf_counter()
        matches, best_sim = vr.query_by_image(fp, n_results=3)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(dt_ms)

        pred_pids = [m["place_id"] for m in matches]
        t1 = int(len(pred_pids) > 0 and pred_pids[0] == true_pid)
        t3 = int(true_pid in pred_pids)
        is_fb = int(best_sim < 0.60)

        top1_hit += t1
        top3_hit += t3
        fallback_count += is_fb
        sims.append(best_sim)

        grp_stats[grp]["n"] += 1
        grp_stats[grp]["top1"] += t1
        grp_stats[grp]["top3"] += t3
        grp_stats[grp]["fallback"] += is_fb
        grp_stats[grp]["sims"].append(best_sim)

        details.append({
            "image_id": item["image_id"],
            "true_place_id": true_pid,
            "true_name": item["place_name"],
            "group": grp,
            "pred_top1_id": pred_pids[0] if pred_pids else None,
            "pred_top1_name": matches[0]["place_name"] if matches else None,
            "top1_sim": round(best_sim, 4),
            "top1_hit": bool(t1),
            "top3_hit": bool(t3),
            "triggered_fallback": bool(is_fb),
            "latency_ms": round(dt_ms, 2),
        })

    N = len(manifest)
    summary = {
        "total_images": N,
        "unique_landmarks": len({m["place_id"] for m in manifest}),
        "top1_acc_pct": round(top1_hit / N * 100, 1),
        "top1_count": top1_hit,
        "top3_acc_pct": round(top3_hit / N * 100, 1),
        "top3_count": top3_hit,
        "mean_cosine_sim": round(float(np.mean(sims)), 3),
        "fallback_count": fallback_count,
        "fallback_pct": round(fallback_count / N * 100, 1),
        "mean_latency_ms": round(float(np.mean(latencies_ms)), 1),
    }

    by_group = {}
    for g, st in grp_stats.items():
        n = st["n"]
        by_group[g] = {
            "n": n,
            "top1_pct": round(st["top1"] / n * 100, 1),
            "top1_count": st["top1"],
            "top3_pct": round(st["top3"] / n * 100, 1),
            "top3_count": st["top3"],
            "fallback_count": st["fallback"],
            "mean_sim": round(float(np.mean(st["sims"])), 3),
        }

    OUT_JSON.write_text(json.dumps({"summary": summary, "by_group": by_group, "details": details}, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== OUT-OF-SAMPLE SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("\n=== BY GROUP ===")
    print(json.dumps(by_group, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

