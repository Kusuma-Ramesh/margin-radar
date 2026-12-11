from __future__ import annotations

import re
import time

from .schemas import AnalyzeResponse, StaticFinding


def _extract_added_lines(diff_text: str | None) -> str:
    if not diff_text:
        return ""
    lines: list[str] = []
    for raw in diff_text.splitlines():
        stripped = raw.lstrip()
        # Skip diff headers and deleted lines
        if stripped.startswith("---") or stripped.startswith("+++") or stripped.startswith("@@"):
            continue
        if stripped.startswith("-"):
            continue
        if stripped.startswith("+"):
            lines.append(stripped[1:].strip())
        else:
            lines.append(raw)
    return "\n".join(lines).strip()


def analyze_sql_and_diff(
    sql_query: str | None = None,
    code_diff: str | None = None,
    include_code_heuristics: bool = False,
) -> AnalyzeResponse:
    """
    Deterministic static analyzer for SQL queries, Terraform/config patches,
    and Git commit diffs. Ignores deleted '-' lines in unified diffs.
    """
    t0 = time.perf_counter()
    sql = (sql_query or "").strip()
    added_diff = _extract_added_lines(code_diff)
    combined = f"{sql}\n{added_diff}".strip()
    findings: list[StaticFinding] = []

    if not combined:
        return AnalyzeResponse(
            risk_score=0,
            static_findings=[],
            analyzer_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    if re.search(r"SELECT\s+\*", combined, re.IGNORECASE) and not re.search(
        r"\bLIMIT\s+\d+", combined, re.IGNORECASE
    ):
        findings.append(
            StaticFinding(
                rule_id="SELECT_STAR_UNBOUNDED",
                severity="high",
                title="Unbounded SELECT * Full-Row Hydration",
                explanation="Fetching all columns without LIMIT bypasses covering indexes and saturates RDS/warehouse network egress.",
                matched_pattern="SELECT * (no LIMIT clause)",
                remediation_hint="Project explicit columns and enforce LIMIT / keyset pagination.",
            )
        )

    if re.search(r"(::text\s+I?LIKE|I?LIKE\s+['\"]%)", combined, re.IGNORECASE):
        findings.append(
            StaticFinding(
                rule_id="NON_SARGABLE_WILDCARD",
                severity="critical",
                title="Non-Sargable Leading Wildcard / JSONB Cast",
                explanation="Leading '%' wildcard with ::text cast disables B-Tree indexes and forces parallel sequential scans.",
                matched_pattern="::text ILIKE '%...'",
                remediation_hint="Use GIN trigram index (gin_trgm_ops) or indexed key-value predicate.",
            )
        )

    if re.search(r"WHERE[\s\S]*?(DATE_TRUNC|LOWER|COALESCE)\s*\(", combined, re.IGNORECASE):
        findings.append(
            StaticFinding(
                rule_id="FUNCTION_ON_INDEXED_COL",
                severity="high",
                title="Function Call Wrapping Indexed Predicate Column",
                explanation="Wrapping created_at/timestamp in DATE_TRUNC() or COALESCE() in WHERE prevents B-Tree index range scans.",
                matched_pattern="WHERE ... DATE_TRUNC(...) / COALESCE(...)",
                remediation_hint="Rewrite as sargable range predicate: created_at >= :start AND created_at < :end.",
            )
        )

    if re.search(
        r"FROM\s+(ledger_entries|audit_events|events|warehouse_\w+)", combined, re.IGNORECASE
    ) and not re.search(
        r"(created_at|event_ts|partition_date)\s*(>=|>|BETWEEN)", combined, re.IGNORECASE
    ):
        findings.append(
            StaticFinding(
                rule_id="MISSING_PARTITION_FILTER",
                severity="critical",
                title="Missing Partition / Time-Range Filter on High-Volume Table",
                explanation="Querying partitioned ledger/audit tables without a bounded created_at or event_ts range scans multi-million-row history.",
                matched_pattern="Missing created_at >= / event_ts >= partition filter",
                remediation_hint="Require a bounded time-window predicate (e.g. event_ts >= NOW() - INTERVAL '30 days').",
            )
        )

    if re.search(
        r"backoff(_seconds)?\s*=\s*0|max_replicas\s*=\s*(1[2-9]|[2-9]\d)|cpu_limit\s*=\s*['\"]?(128|256|512)",
        combined,
        re.IGNORECASE,
    ):
        findings.append(
            StaticFinding(
                rule_id="RETRY_STORM_NO_BACKOFF",
                severity="critical",
                title="Unbounded Retry Loop / Autoscaler Ceiling Spike",
                explanation="Zero backoff on queue consumers combined with raised replica/CPU caps causes runaway EKS/GPU autoscaling spend.",
                matched_pattern="backoff_seconds = 0 / elevated max_replicas",
                remediation_hint="Restore exponential backoff with jitter and enforce conservative HPA/Karpenter ceilings.",
            )
        )

    if re.search(
        r"use_vpc_gateway_endpoint\s*=\s*false|cache_ttl_seconds\s*=\s*0",
        combined,
        re.IGNORECASE,
    ):
        findings.append(
            StaticFinding(
                rule_id="PUBLIC_NAT_EGRESS_BYPASS",
                severity="high",
                title="VPC Gateway Endpoint / Cache Bypass Detected",
                explanation="Disabling S3 VPC Gateway Endpoint or zeroing cache TTL routes heavy payload traffic over paid public NAT/compute.",
                matched_pattern="use_vpc_gateway_endpoint = false / cache_ttl_seconds = 0",
                remediation_hint="Re-enable VPC Gateway Endpoint routing and restore cache_ttl_seconds >= 3600.",
            )
        )

    if re.search(
        r"accepted_algos\s*=\s*\(\s*['\"]sha512['\"]\s*,?\s*\)|remove.*sha256|strict.*hmac",
        combined,
        re.IGNORECASE,
    ):
        findings.append(
            StaticFinding(
                rule_id="BREAKING_AUTH_SCHEMA",
                severity="critical",
                title="Breaking Enterprise Webhook / Auth Signature Policy",
                explanation="Dropping legacy SHA-256 HMAC verification immediately breaks enterprise ERP webhook ingestion with 401 failures.",
                matched_pattern="accepted_algos = ('sha512',)",
                remediation_hint="Keep ('sha256', 'sha512') dual-support enabled with deprecation telemetry before cutover.",
            )
        )

    if include_code_heuristics:
        if re.search(r"requests\.(get|post|put|delete)\([^)]*\)", combined) and not re.search(
            r"timeout\s*=", combined
        ):
            findings.append(
                StaticFinding(
                    rule_id="MISSING_HTTP_TIMEOUT",
                    severity="medium",
                    title="HTTP Client Call Without Explicit Timeout",
                    explanation="Blocking outbound HTTP requests without a timeout can exhaust worker threads and spike p95 latency.",
                    matched_pattern="requests.*(...) without timeout=",
                    remediation_hint="Pass explicit timeout=(3.0, 10.0) on all outbound HTTP calls.",
                )
            )

        if re.search(r"echo\s*=\s*True|DEBUG\s*=\s*True", combined):
            findings.append(
                StaticFinding(
                    rule_id="VERBOSE_PROD_LOGGING",
                    severity="low",
                    title="Verbose SQL/Debug Logging Enabled",
                    explanation="SQL echo or debug flags in production increase log ingestion spend and latency overhead.",
                    matched_pattern="echo=True / DEBUG=True",
                    remediation_hint="Gate debug/echo flags behind environment-specific configuration.",
                )
            )

        if re.search(r"while\s+True\s*:", combined) and not re.search(
            r"sleep\(|break|return", combined
        ):
            findings.append(
                StaticFinding(
                    rule_id="UNBOUNDED_POLL_LOOP",
                    severity="high",
                    title="Potential Tight Loop Without Sleep/Backoff",
                    explanation="Unthrottled while True loops saturate CPU cores and trigger unnecessary autoscaler scale-outs.",
                    matched_pattern="while True: without sleep/break",
                    remediation_hint="Add bounded iterations or async sleep/backoff.",
                )
            )

    sev_weight = {"critical": 35, "high": 25, "medium": 15, "low": 5}
    risk_score = min(100, sum(sev_weight.get(f.severity, 10) for f in findings))
    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    return AnalyzeResponse(
        risk_score=risk_score,
        static_findings=findings,
        analyzer_latency_ms=elapsed,
    )
