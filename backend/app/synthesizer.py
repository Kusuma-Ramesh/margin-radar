from __future__ import annotations

import json
import os
from typing import Optional

import httpx

from .schemas import CsmOutreachDraft, Incident, RemediationAction

_SYNTHESIS_CACHE: dict[tuple[str, float], RemediationAction] = {}


def _build_grounding_prompt(incident: Incident) -> str:
    dep = incident.evidence.correlated_deployment
    logs = incident.evidence.sql_api_logs
    tenants = incident.tenant_signals
    cloud = incident.cloud_signals

    context = {
        "incident_id": incident.id,
        "title": incident.title,
        "category": incident.category,
        "service_name": incident.service_name,
        "projected_30d_burn_usd": incident.projected_30d_burn,
        "arr_at_risk_usd": incident.arr_at_risk,
        "total_exposure_usd": incident.total_exposure_usd,
        "cloud_signals": [c.model_dump() for c in cloud],
        "tenant_signals": [t.model_dump() for t in tenants],
        "correlated_deployment": dep.model_dump() if dep else None,
        "sql_api_logs": [lg.model_dump() for lg in logs[:3]],
    }
    return (
        "You are MarginRadar's Grounded Remediation Synthesizer.\n"
        "Strictly cite ONLY facts, commit SHAs, file paths, query fingerprints, tenant names, "
        "and dollar figures present in the JSON evidence below. Do not invent numbers or metrics.\n"
        "Return valid JSON matching this schema:\n"
        "{\n"
        '  "summary": "2-sentence executive root cause and exposure summary",\n'
        '  "fix_type": "sql" | "terraform" | "code" | "mixed",\n'
        '  "fix_title": "Short remediation PR/migration title",\n'
        '  "fix_language": "sql" | "hcl" | "python",\n'
        '  "fix_diff": "Unified diff or executable SQL/Terraform patch",\n'
        '  "csm_subject": "Email subject if tenant_signals is non-empty, else null",\n'
        '  "csm_body": "Concise grounded CSM outreach email if tenant_signals is non-empty, else null"\n'
        "}\n\n"
        f"EVIDENCE:\n{json.dumps(context, indent=2)}"
    )


def _try_llm_synthesis(incident: Incident) -> Optional[RemediationAction]:
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not openai_key and not gemini_key:
        return None

    prompt = _build_grounding_prompt(incident)
    raw_json_text: Optional[str] = None

    try:
        with httpx.Client(timeout=12.0) as client:
            if openai_key:
                base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
                model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
                resp = client.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {openai_key}"},
                    json={
                        "model": model,
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": "Output strictly grounded JSON."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                raw_json_text = resp.json()["choices"][0]["message"]["content"]
            elif gemini_key:
                model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
                resp = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": gemini_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.1,
                            "responseMimeType": "application/json",
                        },
                    },
                )
                resp.raise_for_status()
                raw_json_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return None

    if not raw_json_text:
        return None

    try:
        parsed = json.loads(raw_json_text)
        csm_outreach: Optional[CsmOutreachDraft] = None
        if incident.tenant_signals and parsed.get("csm_subject") and parsed.get("csm_body"):
            top_tenant = max(incident.tenant_signals, key=lambda t: t.arr_usd)
            csm_outreach = CsmOutreachDraft(
                recipient_tenant=top_tenant.tenant_name,
                recipient_tier=top_tenant.tier,
                arr_usd=top_tenant.arr_usd,
                subject=str(parsed["csm_subject"]),
                body=str(parsed["csm_body"]),
                urgency="immediate" if incident.severity == "critical" else "high",
            )

        fix_type = parsed.get("fix_type", "code")
        if fix_type not in ("sql", "terraform", "code", "mixed"):
            fix_type = "code"

        return RemediationAction(
            synthesis_mode="llm",
            summary=str(parsed["summary"]),
            fix_type=fix_type,
            fix_title=str(parsed["fix_title"]),
            fix_language=str(parsed.get("fix_language", "sql")),
            fix_diff=str(parsed["fix_diff"]),
            csm_outreach=csm_outreach,
            estimated_recovery_usd=round(incident.total_exposure_usd * 0.92, 2),
        )
    except Exception:
        return None


def _deterministic_synthesis(incident: Incident) -> RemediationAction:
    dep = incident.evidence.correlated_deployment
    logs = incident.evidence.sql_api_logs
    cloud = incident.cloud_signals[0] if incident.cloud_signals else None
    top_tenant = max(incident.tenant_signals, key=lambda t: t.arr_usd) if incident.tenant_signals else None

    commit_ref = f"commit `{dep.commit_sha}` ({dep.pr_title})" if dep else "recent runtime traffic shift"
    primary_file = dep.changed_files[0] if (dep and dep.changed_files) else f"services/{incident.service_name}"
    top_log = logs[0] if logs else None

    # Build grounded engineering fix diff based on service + evidence
    if incident.service_name == "aws-rds-prod":
        is_audit = top_log and "audit_events" in top_log.query_fingerprint
        table_name = "audit_events" if is_audit else "ledger_entries"
        col_ts = "event_ts" if is_audit else "created_at"
        fix_type = "sql"
        fix_language = "sql"
        fix_title = f"Add CONCURRENTLY index & restore range predicate on {table_name}"
        if is_audit:
            fix_diff = (
                f"-- Grounded in {commit_ref} & log {top_log.log_id if top_log else 'slow-query'}\n"
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_audit_events_tenant_ts_trgm\n"
                f"  ON audit_events USING gin (tenant_id, (payload::text) gin_trgm_ops);\n\n"
                f"-- Patch {primary_file}: restore sargable time bound\n"
                f"- WHERE tenant_id = :tid AND payload::text ILIKE '%' || :term || '%'\n"
                f"+ WHERE tenant_id = :tid AND {col_ts} >= NOW() - INTERVAL '30 days'\n"
                f"+   AND payload::text ILIKE '%' || :term || '%';"
            )
        else:
            fix_diff = (
                f"-- Grounded in {commit_ref} ({primary_file})\n"
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_{table_name}_tenant_created\n"
                f"  ON {table_name} (tenant_id, {col_ts} DESC)\n"
                f"  INCLUDE (amount_cents);\n\n"
                f"-- Restore sargable range predicate instead of DATE_TRUNC() full scan\n"
                f"- WHERE tenant_id = :tid AND DATE_TRUNC('month', {col_ts}) = :month_bucket\n"
                f"+ WHERE tenant_id = :tid AND {col_ts} >= :month_start AND {col_ts} < :month_end;"
            )
    elif incident.service_name == "ai-inference-gpu":
        fix_type = "terraform"
        fix_language = "hcl"
        fix_title = "Re-enable embedding Redis cache & cap GPU HPA max_replicas"
        fix_diff = (
            f"# Grounded in {commit_ref} ({primary_file})\n"
            f"--- a/infra/terraform/gpu_autoscaling.tf\n"
            f"+++ b/infra/terraform/gpu_autoscaling.tf\n"
            f"@@ -14,4 +14,4 @@ resource \"kubernetes_horizontal_pod_autoscaler_v2\" \"vllm_gpu\" {{\n"
            f"-  max_replicas = 12\n"
            f"+  max_replicas = 4\n\n"
            f"# Patch services/rag/embedder.py\n"
            f"- cache_ttl_seconds = 0  # bypass cache for fresh chunk scoring\n"
            f"+ cache_ttl_seconds = 86400"
        )
    elif incident.service_name == "aws-s3-egress":
        fix_type = "terraform"
        fix_language = "hcl"
        fix_title = "Enforce S3 VPC Gateway Endpoint for internal analytics sync"
        fix_diff = (
            f"# Grounded in {commit_ref} ({primary_file})\n"
            f"--- a/infra/terraform/s3_vpc_routing.tf\n"
            f"+++ b/infra/terraform/s3_vpc_routing.tf\n"
            f"@@ -8,3 +8,4 @@ module \"analytics_egress\" {{\n"
            f"-  use_vpc_gateway_endpoint = false\n"
            f"+  use_vpc_gateway_endpoint = true\n"
            f"+  cache_control            = \"private, max-age=3600\""
        )
    elif top_log and top_log.error_code == "401_HMAC_MISMATCH":
        fix_type = "code"
        fix_language = "python"
        fix_title = "Restore SHA-256 HMAC grace window for enterprise webhook verification"
        fix_diff = (
            f"# Grounded in {commit_ref} ({primary_file})\n"
            f"--- a/services/webhooks/verifier.py\n"
            f"+++ b/services/webhooks/verifier.py\n"
            f"@@ -21,2 +21,3 @@ def verify_signature(headers, payload):\n"
            f"-    accepted_algos = ('sha512',)\n"
            f"+    # Keep SHA-256 enabled during enterprise migration window\n"
            f"+    accepted_algos = ('sha256', 'sha512')"
        )
    elif top_log and top_log.error_code == "OIDC_SESSION_EXPIRED":
        fix_type = "code"
        fix_language = "python"
        fix_title = "Refresh JWKS keyset cache & extend SSO token grace TTL"
        fix_diff = (
            f"# Grounded in {top_log.endpoint} ({top_log.error_code})\n"
            f"--- a/services/auth/oidc_verifier.py\n"
            f"+++ b/services/auth/oidc_verifier.py\n"
            f"@@ -42,2 +42,3 @@ def validate_tenant_jwks(tenant_id, token):\n"
            f"-    jwks_cache_ttl = 86400\n"
            f"+    jwks_cache_ttl = 300\n"
            f"+    force_refresh_on_kid_miss = True"
        )
    else:
        fix_type = "mixed"
        fix_language = "python"
        fix_title = "Restore exponential backoff & cap EKS worker fleet burst"
        fix_diff = (
            f"# Grounded in {commit_ref} ({primary_file})\n"
            f"--- a/workers/webhook_consumer.py\n"
            f"+++ b/workers/webhook_consumer.py\n"
            f"@@ -18,2 +18,2 @@\n"
            f"- backoff_seconds = 0\n"
            f"+ backoff_seconds = min(300, 2 ** attempt)\n\n"
            f"# infra/terraform/eks_karpenter.tf\n"
            f"- cpu_limit = \"256\"\n"
            f"+ cpu_limit = \"48\""
        )

    # Build grounded executive summary
    parts: list[str] = []
    if cloud:
        parts.append(
            f"{cloud.service_name} surged from ${cloud.baseline_hourly_cost:.2f}/hr to "
            f"${cloud.current_hourly_cost:.2f}/hr (z={cloud.z_score:.2f}), projecting "
            f"${cloud.projected_30d_burn:,.2f} in 30-day excess cloud spend."
        )
    if top_tenant:
        parts.append(
            f"{top_tenant.tenant_name} (${top_tenant.arr_usd:,.0f} ARR) shows a "
            f"{top_tenant.anomaly_type.replace('_', ' ')} (error rate {top_tenant.current_error_rate:.2f}%, "
            f"p95 {top_tenant.current_p95_ms:.0f}ms), placing ${incident.arr_at_risk:,.2f} ARR at risk."
        )
    if dep:
        parts.append(
            f"Temporally correlated with {commit_ref} deployed {abs(dep.temporal_delta_minutes):.0f}m before onset."
        )
    summary = " ".join(parts)

    # Build grounded CSM outreach if enterprise tenant is impacted
    csm_outreach: Optional[CsmOutreachDraft] = None
    if top_tenant:
        urgency = "immediate" if incident.severity == "critical" else "high"
        if top_tenant.anomaly_type == "usage_drop":
            issue_desc = (
                f"a sharp drop in active workspace requests "
                f"({top_tenant.current_requests:,.0f}/hr vs {top_tenant.baseline_requests:,.0f}/hr baseline) "
                f"and elevated latency ({top_tenant.current_p95_ms:.0f}ms p95)"
            )
            action_desc = (
                f"Our platform team isolated the issue to {top_log.endpoint if top_log else incident.service_name} "
                f"and is deploying a configuration fix to restore normal SSO/API session throughput within 30 minutes."
            )
        else:
            issue_desc = (
                f"elevated API latency ({top_tenant.current_p95_ms:.0f}ms p95 vs {top_tenant.baseline_p95_ms:.0f}ms baseline) "
                f"and {top_tenant.current_error_rate:.1f}% error rates on {top_log.endpoint if top_log else incident.service_name}"
            )
            action_desc = (
                f"Engineering traced the regression to {commit_ref} and prepared an immediate rollback/index patch "
                f"({fix_title}) with full SLA recovery targeted within 20 minutes."
            )

        csm_outreach = CsmOutreachDraft(
            recipient_tenant=top_tenant.tenant_name,
            recipient_tier=top_tenant.tier,
            arr_usd=top_tenant.arr_usd,
            subject=f"[{top_tenant.tenant_name}] Proactive Service Advisory & Remediation ETA",
            body=(
                f"Hi {top_tenant.tenant_name} Team,\n\n"
                f"Our automated reliability radar detected {issue_desc} impacting your {top_tenant.tier} workspace.\n\n"
                f"{action_desc}\n\n"
                f"No action is needed on your side. We are monitoring your error rate and p95 latency live and will send "
                f"a confirmation once metrics return to baseline.\n\n"
                f"Best regards,\n"
                f"Enterprise Customer Success & Reliability Engineering"
            ),
            urgency=urgency,
        )

    return RemediationAction(
        synthesis_mode="deterministic_fallback",
        summary=summary,
        fix_type=fix_type,
        fix_title=fix_title,
        fix_language=fix_language,
        fix_diff=fix_diff,
        csm_outreach=csm_outreach,
        estimated_recovery_usd=round(incident.total_exposure_usd * 0.92, 2),
    )


def synthesize_remediation(incident: Incident) -> RemediationAction:
    cache_key = (incident.id, incident.total_exposure_usd)
    if cache_key in _SYNTHESIS_CACHE:
        return _SYNTHESIS_CACHE[cache_key]

    action = _try_llm_synthesis(incident) or _deterministic_synthesis(incident)
    _SYNTHESIS_CACHE[cache_key] = action
    return action


def clear_synthesis_cache() -> None:
    _SYNTHESIS_CACHE.clear()
