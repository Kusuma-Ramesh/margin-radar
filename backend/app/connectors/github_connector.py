from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from ..database import get_connection, init_db
from ..github_scanner import normalize_github_repo, scan_public_github_repo
from ..schemas import GitHubCommitFinding, GitHubScanResponse
from ..sql_analyzer import analyze_sql_and_diff


def verify_github_signature(
    body_bytes: bytes,
    signature_header: Optional[str],
    secret: str,
) -> bool:
    """Verifies GitHub X-Hub-Signature-256 HMAC header using constant-time compare."""
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected_mac = hmac.new(
        secret.encode("utf-8"),
        msg=body_bytes,
        digestmod=hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(f"sha256={expected_mac}", signature_header.strip())


def persist_real_github_commits(
    repo: str,
    commits: list[GitHubCommitFinding],
    target_service: str = "aws-rds-prod",
    db_path: str | None = None,
) -> int:
    """
    Persists real GitHub commits and static diff findings into deploy_commits,
    deployments, sql_api_logs, stream_events, and connector_status.
    Returns count of flagged commits.
    """
    init_db(db_path)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    flagged_count = 0

    with get_connection(db_path) as conn:
        for c in commits:
            if c.findings:
                flagged_count += 1
            findings_json = json.dumps([f.model_dump() for f in c.findings])
            files_json = json.dumps(c.files_changed)
            ts_str = c.timestamp or now_iso

            conn.execute(
                """
                INSERT OR REPLACE INTO deploy_commits (
                    commit_sha, repo, author, timestamp, message, files_changed,
                    diff_text, risk_score, findings_json, html_url, data_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'REAL GITHUB')
                """,
                (
                    c.short_sha,
                    repo,
                    c.author,
                    ts_str,
                    c.message,
                    files_json,
                    c.patch_preview,
                    c.risk_score,
                    findings_json,
                    c.html_url,
                ),
            )

            conn.execute(
                """
                INSERT OR REPLACE INTO deployments (
                    commit_sha, timestamp, author, repo, service_name, pr_title,
                    diff_summary, changed_files, code_snippet, data_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'REAL GITHUB')
                """,
                (
                    c.short_sha,
                    ts_str,
                    c.author,
                    repo,
                    target_service,
                    c.message[:140] or f"Commit {c.short_sha} in {repo}",
                    f"Real commit synced from GitHub ({repo}) affecting {len(c.files_changed)} file(s).",
                    files_json,
                    c.patch_preview,
                ),
            )

            if c.findings:
                top_finding = c.findings[0]
                conn.execute(
                    """
                    INSERT OR REPLACE INTO sql_api_logs (
                        log_id, timestamp, service_name, tenant_id, tenant_name,
                        query_fingerprint, execution_time_ms, rows_scanned,
                        error_code, endpoint, stack_hint, data_source
                    ) VALUES (?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, 'REAL GITHUB')
                    """,
                    (
                        f"gh_{c.short_sha}",
                        now_iso,
                        target_service,
                        top_finding.matched_pattern,
                        float(c.risk_score * 15),
                        len(c.files_changed),
                        top_finding.rule_id,
                        f"github.com/{repo}/commit/{c.short_sha}",
                        top_finding.explanation,
                    ),
                )

            conn.execute(
                """
                INSERT OR REPLACE INTO stream_events (
                    event_id, timestamp, source, data_source, service,
                    tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                    status_code, sql_query, z_score, triggered_incident_id
                ) VALUES (?, ?, 'github_webhook', 'REAL GITHUB', ?, NULL, NULL, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    f"evt_gh_{c.short_sha}",
                    now_iso,
                    target_service,
                    0.0,
                    0.0,
                    422 if c.findings else 200,
                    f"{repo}@{c.short_sha}: {c.message[:75]}",
                    round(c.risk_score / 12.0, 2),
                ),
            )

        conn.execute(
            """
            UPDATE connector_status
            SET connected = 1,
                last_event_at = ?,
                events_count = events_count + ?,
                details = ?
            WHERE connector_id = 'github'
            """,
            (now_iso, len(commits), f"Synced {repo} ({flagged_count} flagged)"),
        )

    return flagged_count


async def sync_github_repo_commits(
    repo_input: str,
    max_commits: int = 10,
    target_service: str = "aws-rds-prod",
    db_path: str | None = None,
) -> GitHubScanResponse:
    scan_res = await scan_public_github_repo(repo_input, max_commits=max_commits)
    persist_real_github_commits(
        repo=scan_res.repo,
        commits=scan_res.commits,
        target_service=target_service,
        db_path=db_path,
    )
    return scan_res


def parse_github_push_payload_sync(
    payload: dict[str, Any],
    target_service: str = "aws-rds-prod",
    db_path: str | None = None,
) -> tuple[str, list[GitHubCommitFinding]]:
    """
    Synchronously parses a GitHub 'push' webhook payload, runs deterministic
    sql_analyzer across inline commit patches/diffs, and persists commits.
    """
    repo_obj = payload.get("repository") or {}
    raw_repo = str(repo_obj.get("full_name") or repo_obj.get("name") or "external/repo")
    try:
        repo = normalize_github_repo(raw_repo)
    except ValueError:
        repo = raw_repo

    raw_commits = payload.get("commits") or []
    if not raw_commits and payload.get("head_commit"):
        raw_commits = [payload["head_commit"]]

    findings_list: list[GitHubCommitFinding] = []
    for rc in raw_commits[:10]:
        sha = str(rc.get("id") or rc.get("sha") or "0000000")
        author_obj = rc.get("author") or {}
        author = str(author_obj.get("name") or author_obj.get("username") or "github-user")
        ts = str(rc.get("timestamp") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        msg = str(rc.get("message") or "").splitlines()[0][:140]
        html_url = str(rc.get("url") or f"https://github.com/{repo}/commit/{sha}")
        files_changed = list(
            dict.fromkeys(
                [str(f) for f in (rc.get("added") or [])]
                + [str(f) for f in (rc.get("modified") or [])]
                + [str(f) for f in (rc.get("removed") or [])]
            )
        )
        patch_text = str(rc.get("patch") or rc.get("diff") or "")
        analysis = analyze_sql_and_diff(
            sql_query=None,
            code_diff=patch_text or msg,
            include_code_heuristics=True,
        )
        preview = (
            "\n".join(patch_text.splitlines()[:18])
            if patch_text
            else f"# Push commit {sha[:7]}: {msg}"
        )
        findings_list.append(
            GitHubCommitFinding(
                sha=sha,
                short_sha=sha[:7],
                author=author,
                timestamp=ts,
                message=msg,
                html_url=html_url,
                files_changed=files_changed,
                patch_preview=preview,
                risk_score=analysis.risk_score,
                findings=analysis.static_findings,
            )
        )

    persist_real_github_commits(
        repo=repo,
        commits=findings_list,
        target_service=target_service,
        db_path=db_path,
    )
    return repo, findings_list


async def process_github_push_webhook(
    payload: dict[str, Any],
    target_service: str = "aws-rds-prod",
    db_path: str | None = None,
) -> tuple[str, list[GitHubCommitFinding]]:
    """
    Processes a real GitHub 'push' webhook payload. Attempts to fetch each commit's
    patch from GitHub REST API if not inline, then parses and persists findings.
    """
    repo_obj = payload.get("repository") or {}
    raw_repo = str(repo_obj.get("full_name") or repo_obj.get("name") or "external/repo")
    try:
        repo = normalize_github_repo(raw_repo)
    except ValueError:
        repo = raw_repo

    raw_commits = list(payload.get("commits") or [])
    if not raw_commits and payload.get("head_commit"):
        raw_commits = [payload["head_commit"]]

    enriched_commits: list[dict[str, Any]] = []
    async with httpx.AsyncClient(
        timeout=6.0,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "MarginRadar-Webhook/2.0"},
    ) as client:
        for rc in raw_commits[:10]:
            rc_copy = dict(rc)
            sha = str(rc_copy.get("id") or rc_copy.get("sha") or "")
            if not rc_copy.get("patch") and not rc_copy.get("diff") and "/" in repo and len(sha) >= 7:
                try:
                    resp = await client.get(f"https://api.github.com/repos/{repo}/commits/{sha}")
                    if resp.status_code == 200:
                        detail = resp.json()
                        patches = [
                            str(f.get("patch"))
                            for f in (detail.get("files") or [])
                            if f.get("patch")
                        ]
                        rc_copy["patch"] = "\n".join(patches)
                except Exception:
                    pass
            enriched_commits.append(rc_copy)

    enriched_payload = dict(payload)
    enriched_payload["commits"] = enriched_commits
    return parse_github_push_payload_sync(
        enriched_payload,
        target_service=target_service,
        db_path=db_path,
    )
