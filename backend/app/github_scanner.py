from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any

import httpx

from .schemas import GitHubCommitFinding, GitHubScanResponse
from .sql_analyzer import analyze_sql_and_diff


def normalize_github_repo(repo_input: str) -> str:
    cleaned = repo_input.strip().rstrip("/")
    cleaned = re.sub(r"^https?://(www\.)?github\.com/", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.removesuffix(".git")
    parts = [p for p in cleaned.split("/") if p]
    if len(parts) < 2:
        raise ValueError("Repository must be in 'owner/repo' format (e.g., tiangolo/fastapi)")
    return f"{parts[0]}/{parts[1]}"


async def scan_public_github_repo(
    repo_input: str,
    max_commits: int = 10,
) -> GitHubScanResponse:
    """
    Fetches recent commits and real file diffs from GitHub's public REST API
    and runs MarginRadar's deterministic sql_analyzer across every patch.
    """
    t0 = time.perf_counter()
    repo = normalize_github_repo(repo_input)

    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "MarginRadar-RepoScanner/2.0",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
        list_url = f"https://api.github.com/repos/{repo}/commits"
        list_resp = await client.get(list_url, params={"per_page": max_commits})
        if list_resp.status_code == 404:
            raise ValueError(f"GitHub repository '{repo}' was not found or is private.")
        if list_resp.status_code == 403:
            raise RuntimeError("GitHub API rate limit exceeded. Set GITHUB_TOKEN or retry shortly.")
        list_resp.raise_for_status()
        commit_summaries: list[dict[str, Any]] = list_resp.json()

        async def fetch_detail(sha: str) -> dict[str, Any]:
            detail_resp = await client.get(
                f"https://api.github.com/repos/{repo}/commits/{sha}"
            )
            if detail_resp.status_code == 200:
                return detail_resp.json()
            return {}

        details = await asyncio.gather(
            *[fetch_detail(str(c["sha"])) for c in commit_summaries[:max_commits]]
        )

    findings_out: list[GitHubCommitFinding] = []
    flagged_count = 0

    for summary, detail in zip(commit_summaries[:max_commits], details):
        sha = str(summary.get("sha", ""))
        commit_obj = summary.get("commit", {})
        author_obj = commit_obj.get("author", {}) or {}
        author_name = str(author_obj.get("name") or summary.get("author", {}).get("login") or "unknown")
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
        if analysis.static_findings:
            flagged_count += 1

        preview_lines = combined_patch.splitlines()[:18]
        patch_preview = "\n".join(preview_lines) if preview_lines else "(No text diff available — binary or merge commit)"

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
    return GitHubScanResponse(
        repo=repo,
        scanned_commits_count=len(findings_out),
        flagged_commits_count=flagged_count,
        commits=findings_out,
        scan_latency_ms=elapsed_ms,
        source="GitHub Public REST API",
    )
