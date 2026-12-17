# -*- coding: utf-8 -*-
import os, sys, json, time, base64, urllib.request, unicodedata
from pathlib import Path
from collections import defaultdict

ROOT = Path(r"d:\Khóa luận")
MANIFEST_PATH = ROOT / "data" / "processed" / "visual_oos_100" / "oos_manifest.json"
OUT_JSON = ROOT / "experiments" / "results" / "visual_hybrid_oos_34_results.json"
API_URL = "https://finale-armful-cameo.ngrok-free.dev/api/v1/chat"

ALIASES = {
    "place_8875": ["đại nội", "hoàng thành", "kinh thành", "ngọ môn"],
    "place_8876": ["thiên mụ"],
    "place_8880": ["tự đức", "khiêm lăng"],
    "place_8879": ["khải định", "ứng lăng"],
    "place_8878": ["minh mạng", "hiếu lăng"],
    "custom_attr_01": ["gia long", "thiên thọ lăng"],
    "place_9906": ["thiệu trị", "xương lăng"],
    "place_8881": ["đồng khánh", "tư lăng"],
    "custom_local_31": ["an định", "cung an định"],
    "place_9910": ["nam giao", "đàn nam giao"],
    "place_8922": ["văn miếu", "văn thánh"],
    "arch_truong_quoc_hoc": ["quốc học"],
    "place_8920": ["đông ba"],
    "place_8886": ["từ hiếu"],
    "place_8885": ["thanh toàn"],
    "custom_attr_hotinhtam": ["tịnh tâm"],
    "arch_ben_thuyen_van_lau": ["phu văn lâu", "nghinh lương đình"],
}

def strip_accents(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")

def main():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    by_pid = defaultdict(list)
    for item in manifest:
        by_pid[item["place_id"]].append(item)

    # Stratified 2 images per landmark (34 images across all 17 landmarks)
    subset = []
    for pid, items in by_pid.items():
        subset.extend(items[:2])

    print(f"Running live hybrid CLIP + Qwen2.5-VL evaluation on {len(subset)} stratified OOS images ({len(by_pid)} landmarks)...")
    results = []
    anchor_hit = 0
    top3_hit = 0
    answer_hit = 0
    latencies = []

    for i, item in enumerate(subset, 1):
        pid = item["place_id"]
        b64 = base64.b64encode((ROOT / item["file_path"]).read_bytes()).decode()
        payload = json.dumps({
            "query": "Đây là di tích nào ở Huế? Hãy nêu rõ tên di tích.",
            "image_base64": "data:image/jpeg;base64," + b64
        }).encode("utf-8")
        req = urllib.request.Request(API_URL, data=payload, headers={"Content-Type": "application/json"})
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                res = json.loads(r.read().decode("utf-8"))
        except Exception as e:
            print(f"  [{i}/{len(subset)}] ERR {item['image_id']}: {e}")
            continue
        dt = time.perf_counter() - t0
        latencies.append(dt)

        sc = res.get("session_context") or {}
        anchor_id = sc.get("anchor_place_id")
        mp_ids = [p.get("node_id") for p in res.get("matched_places", [])[:3]]
        ans = res.get("answer", "")
        ans_norm = strip_accents(ans.lower())

        a_hit = int(anchor_id == pid)
        m3_hit = int(pid in mp_ids or a_hit == 1)
        kw_hit = int(any(strip_accents(kw) in ans_norm for kw in ALIASES.get(pid, [item["place_name"].lower()])))

        anchor_hit += a_hit
        top3_hit += m3_hit
        answer_hit += kw_hit

        results.append({
            "image_id": item["image_id"],
            "true_place_id": pid,
            "true_name": item["place_name"],
            "anchor_id": anchor_id,
            "mp_ids": mp_ids,
            "anchor_hit": bool(a_hit),
            "top3_hit": bool(m3_hit),
            "answer_hit": bool(kw_hit),
            "latency_s": round(dt, 2),
        })
        print(f"  [{i:02d}/{len(subset)}] {item['place_name']:30s} | anchor={a_hit} top3={m3_hit} ans={kw_hit} | {dt:.1f}s")

    n = len(results)
    summary = {
        "n": n,
        "landmarks": len(by_pid),
        "anchor_top1_pct": round(anchor_hit / n * 100, 1),
        "top3_pct": round(top3_hit / n * 100, 1),
        "answer_mention_pct": round(answer_hit / n * 100, 1),
        "mean_latency_s": round(sum(latencies) / n, 2),
    }
    OUT_JSON.write_text(json.dumps({"summary": summary, "details": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== HYBRID OOS SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

