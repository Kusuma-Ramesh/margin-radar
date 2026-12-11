"""
Concurrent HTTP Load Runner for scripts/real_target_service.py (Port 8001).

Usage:
    python scripts/run_real_traffic.py --mode normal --rounds 5
    python scripts/run_real_traffic.py --mode degrade --rounds 6
"""
from __future__ import annotations

import argparse
import concurrent.futures
import time
import urllib.error
import urllib.request


def _hit(method: str, url: str) -> tuple[int, float]:
    t0 = time.perf_counter()
    req = urllib.request.Request(url, method=method, data=b"{}" if method == "POST" else None)
    if method == "POST":
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return resp.status, (time.perf_counter() - t0) * 1000.0
    except urllib.error.HTTPError as exc:
        return exc.code, (time.perf_counter() - t0) * 1000.0
    except Exception:
        return 0, (time.perf_counter() - t0) * 1000.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Send real concurrent HTTP traffic to Target Microservice (:8001)")
    parser.add_argument("--url", default="http://localhost:8001", help="Target microservice URL")
    parser.add_argument("--mode", choices=["normal", "degrade"], default="normal", help="Traffic mode")
    parser.add_argument("--rounds", type=int, default=6, help="Number of concurrent batches")
    parser.add_argument("--concurrency", type=int, default=4, help="Worker threads per round")
    args = parser.parse_args()

    base = args.url.rstrip("/")
    degrade_flag = "true" if args.mode == "degrade" else "false"
    targets = [
        ("GET", f"{base}/api/v1/invoices/rollup?tenant_id=ten_stark&degrade={degrade_flag}"),
        ("POST", f"{base}/api/v1/webhooks/erp-sync?tenant_id=ten_acme&degrade={degrade_flag}"),
        ("POST", f"{base}/api/v1/ai/summarize?tenant_id=ten_globex&degrade={degrade_flag}"),
    ]

    print(f"[LoadRunner] Sending {args.rounds} rounds ({args.concurrency} workers) to {base} [mode={args.mode}]")
    for r in range(1, args.rounds + 1):
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = [pool.submit(_hit, m, u) for (m, u) in targets]
            results = [f.result() for f in futures]
        statuses = [s for s, _ in results]
        avg_ms = sum(ms for _, ms in results) / max(1, len(results))
        print(f"  round={r}/{args.rounds} statuses={statuses} avg_latency={avg_ms:.1f}ms")
        time.sleep(1.5)


if __name__ == "__main__":
    main()
