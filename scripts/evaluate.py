r"""Automated thesis evaluation script comparing llm_only vs naive_rag vs agent_full.

Usage:
    .\.venv\Scripts\python.exe scripts\evaluate.py
    .\.venv\Scripts\python.exe scripts\evaluate.py --modes agent_full
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import List, Dict, Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.agent import run_campus_agent, URL_REGEX
from app.tools import get_allowed_urls


def evaluate_mode(dataset: List[Dict[str, Any]], mode: str) -> Dict[str, Any]:
    allowed_urls = get_allowed_urls()
    total = len(dataset)
    intent_correct = 0
    url_cases = 0
    url_hit1 = 0
    hallucinated_cases = 0
    latencies: List[int] = []
    details = []

    for idx, item in enumerate(dataset, 1):
        res = None
        for attempt in range(3):
            try:
                res = run_campus_agent(item["query"], mode=mode)
                break
            except Exception as e:
                if attempt == 2:
                    raise
                print(f"[RETRY {attempt+1}] {mode} {item['id']}: {e}", flush=True)
                time.sleep(2.0)
        latencies.append(res["latency_ms"])
        if idx % 10 == 0 or idx == total:
            print(f"  [{mode}] progress: {idx}/{total}", flush=True)

        # 1. Intent accuracy (only meaningful for agent_full)
        is_intent_ok = (res["intent"] == item["expected_intent"])
        if is_intent_ok:
            intent_correct += 1

        # 2. Expected URL Hit@1 (either top returned link or present in answer text)
        exp_url = item.get("expected_url", "").strip()
        hit = False
        if exp_url:
            url_cases += 1
            links = res.get("links", [])
            if links and links[0]["url"].rstrip("/") == exp_url.rstrip("/"):
                hit = True
            elif exp_url.rstrip("/") in res.get("answer", ""):
                hit = True
            if hit:
                url_hit1 += 1

        # 3. URL hallucination check: any URL in final answer not in verified whitelist
        found_urls = [u.rstrip(".,;:!?。，；：！？") for u in URL_REGEX.findall(res.get("answer", ""))]
        fake_urls = [u for u in found_urls if u not in allowed_urls and u.rstrip("/") not in allowed_urls]
        if fake_urls:
            hallucinated_cases += 1

        details.append({
            "id": item["id"],
            "query": item["query"],
            "intent": res["intent"],
            "expected_intent": item["expected_intent"],
            "url_hit": hit if exp_url else None,
            "fake_urls": fake_urls,
            "blocked_urls": res.get("blocked_urls", []),
            "latency_ms": res["latency_ms"],
        })

    return {
        "mode": mode,
        "total": total,
        "intent_accuracy": round(intent_correct / total * 100, 1) if mode == "agent_full" else None,
        "url_hit_rate": round(url_hit1 / url_cases * 100, 1) if url_cases else 0.0,
        "url_hallucination_rate": round(hallucinated_cases / total * 100, 1),
        "avg_latency_s": round(sum(latencies) / len(latencies) / 1000.0, 2) if latencies else 0.0,
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        default=str(ROOT_DIR / "tests" / "eval_dataset.json"),
    )
    parser.add_argument(
        "--modes",
        nargs="+",
        default=["llm_only", "naive_rag", "agent_full"],
        choices=["llm_only", "naive_rag", "agent_full"],
    )
    args = parser.parse_args()

    dataset = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    summaries = [evaluate_mode(dataset, m) for m in args.modes]

    print("\n| 方案模式 | 意图识别率 | 业务链接命中率 | 链接幻觉率 | 平均响应耗时(s) |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for s in summaries:
        ia = f"{s['intent_accuracy']}%" if s["intent_accuracy"] is not None else "—"
        print(f"| `{s['mode']}` | {ia} | {s['url_hit_rate']}% | {s['url_hallucination_rate']}% | {s['avg_latency_s']}s |")

    out_path = ROOT_DIR / "tests" / "eval_results.json"
    out_path.write_text(json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDetailed results saved to: {out_path}")


if __name__ == "__main__":
    main()
