"""
Drop-in MarginRadar Telemetry SDK (zero external dependencies).
Queues API request logs, SQL execution timings, and infra metrics
in a background daemon thread and flushes batches to POST /api/v1/ingest/batch.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Optional


class MarginRadarClient:
    """Thread-safe, non-blocking batch telemetry client for MarginRadar."""

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        service: str = "aws-rds-prod",
        flush_interval_sec: float = 2.0,
        max_batch_size: int = 25,
        source_label: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.service = service
        self.flush_interval_sec = flush_interval_sec
        self.max_batch_size = max_batch_size
        self.source_label = source_label
        self.api_key = (api_key or os.environ.get("MARGIN_RADAR_API_KEY", "")).strip() or None
        self._api_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._infra_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stop_event = threading.Event()
        self._worker = threading.Thread(
            target=self._flush_loop,
            name="margin-radar-sdk-flusher",
            daemon=True,
        )
        self._worker.start()
        atexit.register(self.close)

    def track_request(
        self,
        *,
        tenant_id: str,
        endpoint: str,
        status_code: int,
        latency_ms: float,
        tenant_name: Optional[str] = None,
        arr_usd: Optional[float] = None,
        sql_query: Optional[str] = None,
        rows_scanned: int = 100,
        service: Optional[str] = None,
    ) -> None:
        """Non-blocking enqueue of an application API/SQL telemetry event."""
        self._api_queue.put(
            {
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "tenant_id": tenant_id,
                "tenant_name": tenant_name,
                "arr_usd": arr_usd,
                "endpoint": endpoint,
                "status_code": int(status_code),
                "latency_ms": round(float(latency_ms), 2),
                "sql_query": sql_query,
                "rows_scanned": int(rows_scanned),
                "service": service or self.service,
            }
        )

    def track_infra_metric(
        self,
        *,
        hourly_cost_usd: float,
        cpu_pct: float,
        memory_pct: float = 50.0,
        service: Optional[str] = None,
    ) -> None:
        """Non-blocking enqueue of a service infrastructure metric."""
        self._infra_queue.put(
            {
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "service": service or self.service,
                "hourly_cost_usd": round(float(hourly_cost_usd), 2),
                "cpu_pct": round(float(cpu_pct), 1),
                "memory_pct": round(float(memory_pct), 1),
            }
        )

    def flush(self) -> Optional[dict[str, Any]]:
        api_logs: list[dict[str, Any]] = []
        infra_metrics: list[dict[str, Any]] = []

        while len(api_logs) < self.max_batch_size:
            try:
                api_logs.append(self._api_queue.get_nowait())
            except queue.Empty:
                break

        while len(infra_metrics) < self.max_batch_size:
            try:
                infra_metrics.append(self._infra_queue.get_nowait())
            except queue.Empty:
                break

        if not api_logs and not infra_metrics:
            return None

        payload: dict[str, Any] = {
            "api_logs": api_logs,
            "infra_metrics": infra_metrics,
        }
        if self.source_label:
            payload["source_label"] = self.source_label

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        req = urllib.request.Request(
            f"{self.base_url}/api/v1/ingest/batch",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError):
            return None

    def _flush_loop(self) -> None:
        while not self._stop_event.is_set():
            self.flush()
            self._stop_event.wait(self.flush_interval_sec)

    def close(self) -> None:
        self._stop_event.set()
        self.flush()


def fastapi_margin_middleware(client: MarginRadarClient) -> Callable:
    """
    Drop-in FastAPI/Starlette HTTP middleware factory:
        app.middleware("http")(fastapi_margin_middleware(mr_client))
    """

    async def _middleware(request: Any, call_next: Any) -> Any:
        t0 = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = getattr(response, "status_code", 200)
            return response
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            tenant_id = request.headers.get("x-tenant-id", "ten_acme")
            client.track_request(
                tenant_id=tenant_id,
                endpoint=str(request.url.path),
                status_code=status_code,
                latency_ms=elapsed_ms,
            )

    return _middleware
