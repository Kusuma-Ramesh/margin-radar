from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from ..database import ensure_org_connectors, get_connection, get_current_org_id, init_db
from ..github_scanner import normalize_github_repo
from ..schemas import GitHubCommitFinding, GitHubScanResponse, GitHubStatusResponse
from ..sql_analyzer import analyze_sql_and_diff

_GH_POLLER_STATE: dict[str, Any] = {
    "org_id": None,
    "connected": False,
    "polling_active": False,
    "repo": None,
    "token": None,
    "poll_interval_sec": 30,
    "target_service": "aws-rds-prod",
    "last_seen_sha": None,
    "commits_synced_total": 0,
    "last_poll_at": None,
    "next_poll_at": None,
    "last_error": None,
}
_GH_POLLER_TASK: Optional[asyncio.Task] = None


def _load_org_github_row(org_id: str, db_path: str | None = None) -> Optional[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM org_github_connectors WHERE org_id = ?",
            (org_id,),
        ).fetchone()
    return dict(row) if row else None


def _save_org_github_state(
    org_id: str,
    repo: str,
    target_service: str = "aws-rds-prod",
    poll_interval_sec: int = 30,
    connected: bool = True,
    last_seen_sha: Optional[str] = None,
    commits_synced_total: int = 0,
    last_poll_at: Optional[str] = None,
    last_error: Optional[str] = None,
    db_path: str | None = None,
) -> None:
    init_db(db_path)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO org_github_connectors (
                org_id, repo, target_service, poll_interval_sec, connected,
                last_seen_sha, commits_synced_total, last_poll_at, last_error, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                org_id,
                repo,
                target_service,
                int(poll_interval_sec),
                1 if connected else 0,
                last_seen_sha,
                int(commits_synced_total),
                last_poll_at,
                last_error,
                now_iso,
            ),
        )


def get_github_status(
    db_path: str | None = None,
    org_id: Optional[str] = None,
) -> GitHubStatusResponse:
    target_org = org_id or get_current_org_id()
    row = _load_org_github_row(target_org, db_path=db_path)
    mem_matches = _GH_POLLER_STATE.get("org_id") == target_org
    if row is not None:
        return GitHubStatusResponse(
            connected=bool(int(row["connected"] or 0) == 1),
            polling_active=bool(mem_matches and _GH_POLLER_STATE["polling_active"]),
            repo=str(row["repo"]) if row["repo"] else None,
            token_configured=bool(
                (mem_matches and _GH_POLLER_STATE["token"]) or os.environ.get("GITHUB_TOKEN")
            ),
            poll_interval_sec=int(row["poll_interval_sec"] or 30),
            last_seen_sha=str(row["last_seen_sha"]) if row["last_seen_sha"] else None,
            commits_synced_total=int(row["commits_synced_total"] or 0),
            last_poll_at=str(row["last_poll_at"]) if row["last_poll_at"] else None,
            next_poll_at=_GH_POLLER_STATE["next_poll_at"] if mem_matches else None,
            last_error=str(row["last_error"]) if row["last_error"] else None,
        )
    if mem_matches:
        return GitHubStatusResponse(
            connected=bool(_GH_POLLER_STATE["connected"]),
            polling_active=bool(_GH_POLLER_STATE["polling_active"]),
            repo=_GH_POLLER_STATE["repo"],
            token_configured=bool(_GH_POLLER_STATE["token"] or os.environ.get("GITHUB_TOKEN")),
            poll_interval_sec=int(_GH_POLLER_STATE["poll_interval_sec"]),
            last_seen_sha=_GH_POLLER_STATE["last_seen_sha"],
            commits_synced_total=int(_GH_POLLER_STATE["commits_synced_total"]),
            last_poll_at=_GH_POLLER_STATE["last_poll_at"],
            next_poll_at=_GH_POLLER_STATE["next_poll_at"],
            last_error=_GH_POLLER_STATE["last_error"],
        )
    return GitHubStatusResponse(
        connected=False,
        polling_active=False,
        token_configured=bool(os.environ.get("GITHUB_TOKEN")),
    )


def filter_new_commits_since(
    commit_summaries: list[dict[str, Any]],
    last_seen_sha: Optional[str],
) -> list[dict[str, Any]]:
    """Returns commits strictly newer than last_seen_sha (preserving newest-first order)."""
    if not last_seen_sha:
        return commit_summaries
    fresh: list[dict[str, Any]] = []
    for c in commit_summaries:
        sha = str(c.get("sha") or "")
        if sha == last_seen_sha or sha[:7] == last_seen_sha[:7]:
            break
        fresh.append(c)
    return fresh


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
    org_id: Optional[str] = None,
) -> int:
    """
    Persists real GitHub commits and static diff findings into deploy_commits,
    deployments, sql_api_logs, stream_events, and connector_status scoped by org_id.
    Returns count of flagged commits.
    """
    init_db(db_path)
    target_org = org_id or get_current_org_id()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    flagged_count = 0

    with get_connection(db_path) as conn:
        ensure_org_connectors(conn, target_org)
        for c in commits:
            if c.findings:
                flagged_count += 1
            findings_json = json.dumps([f.model_dump() for f in c.findings])
            files_json = json.dumps(c.files_changed)
            ts_str = c.timestamp or now_iso

            conn.execute(
                """
                INSERT OR REPLACE INTO deploy_commits (
                    org_id, commit_sha, repo, author, timestamp, message, files_changed,
                    diff_text, risk_score, findings_json, html_url, data_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'REAL_GITHUB')
                """,
                (
                    target_org,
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
                    org_id, commit_sha, timestamp, author, repo, service_name, pr_title,
                    diff_summary, changed_files, code_snippet, data_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'REAL_GITHUB')
                """,
                (
                    target_org,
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
                        log_id, org_id, timestamp, service_name, tenant_id, tenant_name,
                        query_fingerprint, execution_time_ms, rows_scanned,
                        error_code, endpoint, stack_hint, data_source
                    ) VALUES (?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, 'REAL_GITHUB')
                    """,
                    (
                        f"gh_{target_org}_{c.short_sha}",
                        target_org,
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
                    event_id, org_id, timestamp, source, data_source, service,
                    tenant_id, tenant_name, hourly_cost_usd, latency_ms,
                    status_code, sql_query, z_score, triggered_incident_id
                ) VALUES (?, ?, ?, 'github_webhook', 'REAL_GITHUB', ?, NULL, NULL, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    f"evt_gh_{target_org}_{c.short_sha}",
                    target_org,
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
            WHERE org_id = ? AND connector_id = 'github'
            """,
            (now_iso, len(commits), f"Synced {repo} ({flagged_count} flagged)", target_org),
        )

    return flagged_count


async def fetch_and_analyze_commits(
    repo_input: str,
    max_commits: int = 10,
    github_token: Optional[str] = None,
    only_after_sha: Optional[str] = None,
) -> tuple[str, list[GitHubCommitFinding], float]:
    import time

    t0 = time.perf_counter()
    repo = normalize_github_repo(repo_input)
    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "MarginRadar-Poller/2.5",
    }
    token = (github_token or os.environ.get("GITHUB_TOKEN", "")).strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
        list_resp = await client.get(
            f"https://api.github.com/repos/{repo}/commits",
            params={"per_page": max_commits},
        )
        if list_resp.status_code == 404:
            raise ValueError(f"GitHub repository '{repo}' was not found or is private.")
        if list_resp.status_code == 403:
            raise RuntimeError("GitHub API rate limit exceeded. Supply a GITHUB_TOKEN or retry shortly.")
        list_resp.raise_for_status()
        raw_summaries: list[dict[str, Any]] = list_resp.json()

        summaries = filter_new_commits_since(raw_summaries[:max_commits], only_after_sha)
        if not summaries:
            return repo, [], round((time.perf_counter() - t0) * 1000.0, 2)

        async def fetch_detail(sha: str) -> dict[str, Any]:
            r = await client.get(f"https://api.github.com/repos/{repo}/commits/{sha}")
            return r.json() if r.status_code == 200 else {}

        details = await asyncio.gather(*[fetch_detail(str(c["sha"])) for c in summaries])

    findings_out: list[GitHubCommitFinding] = []
    for summary, detail in zip(summaries, details):
        sha = str(summary.get("sha", ""))
        commit_obj = summary.get("commit", {})
        author_obj = commit_obj.get("author", {}) or {}
        author_name = str(author_obj.get("name") or (summary.get("author") or {}).get("login") or "unknown")
        ts = str(author_obj.get("date") or "")
        message = str(commit_obj.get("message") or "").splitlines()[0][:140]
        html_url = str(summary.get("html_url") or f"https://github.com/{repo}/commit/{sha}")

        files = detail.get("files", []) if isinstance(detail, dict) else []
        files_changed = [str(f.get("filename")) for f in files[:15] if f.get("filename")]
        patches = [str(f.get("patch")) for f in files if f.get("patch")]
        combined_patch = "\n".join(patches)

        analysis = analyze_sql_and_diff(
            sql_query=None,
            code_diff=combined_patch,
            include_code_heuristics=True,
        )
        preview_lines = combined_patch.splitlines()[:18]
        patch_preview = "\n".join(preview_lines) if preview_lines else "(No text diff available)"

        findings_out.append(
            GitHubCommitFinding(
                sha=sha,
                short_sha=sha[:7],
                author=author_name,
                timestamp=ts,
                message=message,
                html_url=html_url,
                files_changed=files_changed,
                patch_preview=patch_preview,
                risk_score=analysis.risk_score,
                findings=analysis.static_findings,
            )
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return repo, findings_out, elapsed_ms


async def sync_github_repo_commits(
    repo_input: str,
    max_commits: int = 10,
    target_service: str = "aws-rds-prod",
    github_token: Optional[str] = None,
    db_path: str | None = None,
    org_id: Optional[str] = None,
    only_after_sha: Optional[str] = None,
) -> GitHubScanResponse:
    target_org = org_id or get_current_org_id()
    repo, commits, elapsed_ms = await fetch_and_analyze_commits(
        repo_input=repo_input,
        max_commits=max_commits,
        github_token=github_token,
        only_after_sha=only_after_sha,
    )
    flagged = await asyncio.to_thread(
        persist_real_github_commits,
        repo,
        commits,
        target_service,
        db_path,
        target_org,
    )
    existing = _load_org_github_row(target_org, db_path=db_path)
    prev_total = int(existing["commits_synced_total"] or 0) if existing else 0
    prev_sha = (str(existing["last_seen_sha"]) if existing and existing.get("last_seen_sha") else None)
    new_sha = commits[0].sha if commits else prev_sha
    new_total = prev_total + len(commits)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _save_org_github_state(
        org_id=target_org,
        repo=repo,
        target_service=target_service,
        poll_interval_sec=int(existing["poll_interval_sec"]) if existing else 30,
        connected=True,
        last_seen_sha=new_sha,
        commits_synced_total=new_total,
        last_poll_at=now_iso,
        last_error=None,
        db_path=db_path,
    )
    if _GH_POLLER_STATE.get("org_id") == target_org and commits:
        _GH_POLLER_STATE["last_seen_sha"] = new_sha
        _GH_POLLER_STATE["commits_synced_total"] = new_total
    return GitHubScanResponse(
        repo=repo,
        scanned_commits_count=len(commits),
        flagged_commits_count=flagged,
        commits=commits,
        scan_latency_ms=elapsed_ms,
        source="GitHub Public REST API",
    )


async def _github_poller_loop(db_path: str | None = None, org_id: Optional[str] = None) -> None:
    target_org = org_id or get_current_org_id()
    while _GH_POLLER_STATE["polling_active"] and _GH_POLLER_STATE.get("org_id") == target_org:
        await asyncio.sleep(int(_GH_POLLER_STATE["poll_interval_sec"]))
        if not _GH_POLLER_STATE["polling_active"] or _GH_POLLER_STATE.get("org_id") != target_org:
            break
        try:
            repo_in = str(_GH_POLLER_STATE["repo"] or "")
            if not repo_in:
                continue
            repo, new_commits, _ = await fetch_and_analyze_commits(
                repo_input=repo_in,
                max_commits=10,
                github_token=_GH_POLLER_STATE.get("token"),
                only_after_sha=_GH_POLLER_STATE.get("last_seen_sha"),
            )
            if new_commits:
                await asyncio.to_thread(
                    persist_real_github_commits,
                    repo,
                    new_commits,
                    str(_GH_POLLER_STATE["target_service"]),
                    db_path,
                    target_org,
                )
                _GH_POLLER_STATE["last_seen_sha"] = new_commits[0].sha
                _GH_POLLER_STATE["commits_synced_total"] = (
                    int(_GH_POLLER_STATE["commits_synced_total"]) + len(new_commits)
                )
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            _GH_POLLER_STATE["last_poll_at"] = now_iso
            _GH_POLLER_STATE["next_poll_at"] = (
                now_dt + timedelta(seconds=int(_GH_POLLER_STATE["poll_interval_sec"]))
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            _GH_POLLER_STATE["last_error"] = None
            _save_org_github_state(
                org_id=target_org,
                repo=repo,
                target_service=str(_GH_POLLER_STATE["target_service"]),
                poll_interval_sec=int(_GH_POLLER_STATE["poll_interval_sec"]),
                connected=True,
                last_seen_sha=_GH_POLLER_STATE.get("last_seen_sha"),
                commits_synced_total=int(_GH_POLLER_STATE["commits_synced_total"]),
                last_poll_at=now_iso,
                last_error=None,
                db_path=db_path,
            )
        except Exception as exc:
            _GH_POLLER_STATE["last_error"] = str(exc)
            now_dt = datetime.now(timezone.utc)
            _GH_POLLER_STATE["next_poll_at"] = (
                now_dt + timedelta(seconds=int(_GH_POLLER_STATE["poll_interval_sec"]))
            ).strftime("%Y-%m-%dT%H:%M:%SZ")


async def connect_github_poller(
    repo_input: str,
    github_token: Optional[str] = None,
    poll_interval_sec: int = 30,
    target_service: str = "aws-rds-prod",
    db_path: str | None = None,
    org_id: Optional[str] = None,
) -> tuple[GitHubStatusResponse, GitHubScanResponse]:
    global _GH_POLLER_TASK
    target_org = org_id or get_current_org_id()
    await disconnect_github_poller(org_id=target_org, db_path=db_path, cancel_only=True)

    clean_repo = normalize_github_repo(repo_input)
    _GH_POLLER_STATE["org_id"] = target_org
    _GH_POLLER_STATE["repo"] = clean_repo
    _GH_POLLER_STATE["token"] = (github_token or "").strip() or None
    _GH_POLLER_STATE["poll_interval_sec"] = poll_interval_sec
    _GH_POLLER_STATE["target_service"] = target_service
    _GH_POLLER_STATE["commits_synced_total"] = 0
    _GH_POLLER_STATE["last_seen_sha"] = None
    _GH_POLLER_STATE["last_error"] = None

    scan_res = await sync_github_repo_commits(
        repo_input=clean_repo,
        max_commits=10,
        target_service=target_service,
        github_token=_GH_POLLER_STATE["token"],
        db_path=db_path,
        org_id=target_org,
    )
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    _GH_POLLER_STATE["connected"] = True
    _GH_POLLER_STATE["polling_active"] = True
    _GH_POLLER_STATE["last_poll_at"] = now_iso
    _GH_POLLER_STATE["next_poll_at"] = (
        now_dt + timedelta(seconds=poll_interval_sec)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    _GH_POLLER_STATE["last_seen_sha"] = scan_res.commits[0].sha if scan_res.commits else None
    _GH_POLLER_STATE["commits_synced_total"] = scan_res.scanned_commits_count

    _save_org_github_state(
        org_id=target_org,
        repo=clean_repo,
        target_service=target_service,
        poll_interval_sec=poll_interval_sec,
        connected=True,
        last_seen_sha=_GH_POLLER_STATE["last_seen_sha"],
        commits_synced_total=scan_res.scanned_commits_count,
        last_poll_at=now_iso,
        last_error=None,
        db_path=db_path,
    )

    _GH_POLLER_TASK = asyncio.create_task(_github_poller_loop(db_path=db_path, org_id=target_org))
    return get_github_status(db_path=db_path, org_id=target_org), scan_res


async def disconnect_github_poller(
    org_id: Optional[str] = None,
    db_path: str | None = None,
    cancel_only: bool = False,
) -> GitHubStatusResponse:
    global _GH_POLLER_TASK
    target_org = org_id or get_current_org_id()
    if not cancel_only:
        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE org_github_connectors SET connected = 0, updated_at = ? WHERE org_id = ?",
                (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), target_org),
            )
    _GH_POLLER_STATE["polling_active"] = False
    _GH_POLLER_STATE["connected"] = False
    _GH_POLLER_STATE["next_poll_at"] = None
    if _GH_POLLER_TASK is not None:
        _GH_POLLER_TASK.cancel()
        try:
            await _GH_POLLER_TASK
        except asyncio.CancelledError:
            pass
        _GH_POLLER_TASK = None
    return get_github_status(db_path=db_path, org_id=target_org)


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
        headers={"Accept": "application/vnd.github+json", "User-Agent": "MarginRadar-Webhook/2.5"},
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
