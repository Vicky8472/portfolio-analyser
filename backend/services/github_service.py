"""
GitHub evidence collection.

Collects enough to actually support the claims the analyzer makes:
profile fields, per-repository metadata, real language *byte* counts from the
/languages endpoint, and README presence/content.

Two principles:

* A failed fetch is recorded as UNKNOWN, never as absence. ``readme_checked``
  distinguishes "we looked and there is no README" (a 404 — real evidence)
  from "we could not look" (rate limit, network error — not evidence).
* Stars and forks are collected as metadata but are not used to select or rank
  repositories. See ``scoring.rank_repositories``.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Any

import httpx

log = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"

# How many repositories get the expensive per-repo calls (/languages + README).
# Two extra requests each, so this is the main rate-limit lever.
DETAIL_LIMIT = 12
README_EXCERPT_CHARS = 1500


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _candidate_score(repo: dict) -> tuple:
    """Cheap pre-filter to choose which repos deserve detail requests.

    Uses only fields already present in the list response. Deliberately
    excludes stars so an unpopular but well-documented project is not skipped
    before its README is ever looked at.
    """
    pushed = _parse_iso(repo.get("pushed_at") or repo.get("updated_at"))
    recency = pushed.timestamp() if pushed else 0.0
    return (
        not repo.get("fork", False),
        bool((repo.get("description") or "").strip()),
        bool(repo.get("topics")),
        repo.get("size", 0) > 0,
        recency,
    )


async def _fetch_languages(client: httpx.AsyncClient, full_name: str) -> dict[str, int] | None:
    """Real byte counts per language. None means 'could not determine'."""
    try:
        res = await client.get(f"{GITHUB_API}/repos/{full_name}/languages")
        if res.status_code == 200:
            data = res.json()
            return {k: int(v) for k, v in data.items() if isinstance(v, (int, float))}
        log.info("languages fetch for %s returned %s", full_name, res.status_code)
    except httpx.HTTPError as exc:
        log.info("languages fetch for %s failed: %s", full_name, exc)
    return None


async def _fetch_readme(client: httpx.AsyncClient, full_name: str) -> dict[str, Any]:
    """README presence and content.

    Returns ``{"checked": bool, "present": bool, "length": int, "excerpt": str}``.
    ``checked=False`` means the question is unanswered and must not be
    reported as a missing README.
    """
    try:
        res = await client.get(
            f"{GITHUB_API}/repos/{full_name}/readme",
            headers={"Accept": "application/vnd.github.raw"},
        )
        if res.status_code == 200:
            text = res.text or ""
            return {
                "checked": True,
                "present": bool(text.strip()),
                "length": len(text),
                "excerpt": text[:README_EXCERPT_CHARS],
            }
        if res.status_code == 404:
            # Definitive: GitHub says this repository has no README.
            return {"checked": True, "present": False, "length": 0, "excerpt": ""}
        log.info("readme fetch for %s returned %s", full_name, res.status_code)
    except httpx.HTTPError as exc:
        log.info("readme fetch for %s failed: %s", full_name, exc)
    return {"checked": False, "present": False, "length": 0, "excerpt": ""}


async def _enrich(client: httpx.AsyncClient, repo: dict, sem: asyncio.Semaphore) -> dict:
    full_name = repo.get("full_name") or f"{repo.get('owner', {}).get('login')}/{repo.get('name')}"
    async with sem:
        languages, readme = await asyncio.gather(
            _fetch_languages(client, full_name),
            _fetch_readme(client, full_name),
        )

    return {
        "name": repo.get("name"),
        "full_name": full_name,
        "description": repo.get("description"),
        "language": repo.get("language"),
        "language_bytes": languages or {},
        "language_bytes_available": languages is not None,
        "stargazers_count": repo.get("stargazers_count", 0),
        "forks_count": repo.get("forks_count", 0),
        "topics": repo.get("topics") or [],
        "fork": repo.get("fork", False),
        "archived": repo.get("archived", False),
        "homepage": repo.get("homepage"),
        "html_url": repo.get("html_url"),
        "pushed_at": repo.get("pushed_at"),
        "updated_at": repo.get("updated_at"),
        "size": repo.get("size", 0),
        "readme_checked": readme["checked"],
        "has_readme": readme["present"],
        "readme_length": readme["length"],
        "readme_excerpt": readme["excerpt"],
    }


async def fetch_github_data(username: str) -> dict[str, Any]:
    """Collect all GitHub evidence for one user."""
    async with httpx.AsyncClient(headers=_headers(), timeout=20) as client:
        user_res = await client.get(f"{GITHUB_API}/users/{username}")
        if user_res.status_code == 404:
            raise ValueError(f"GitHub user '{username}' not found")
        user_res.raise_for_status()
        user = user_res.json()

        repos_res = await client.get(
            f"{GITHUB_API}/users/{username}/repos",
            params={"sort": "updated", "per_page": 100, "type": "owner"},
        )
        repos_res.raise_for_status()
        raw_repos = repos_res.json()

        candidates = sorted(raw_repos, key=_candidate_score, reverse=True)[:DETAIL_LIMIT]
        sem = asyncio.Semaphore(6)
        repos = await asyncio.gather(*(_enrich(client, r, sem) for r in candidates))

    repos = list(repos)

    # Aggregate real byte counts. Only repos whose /languages call succeeded
    # contribute, so the distribution is never a repo-count stand-in.
    language_bytes: dict[str, int] = {}
    for repo in repos:
        if not repo["language_bytes_available"]:
            continue
        for lang, count in repo["language_bytes"].items():
            language_bytes[lang] = language_bytes.get(lang, 0) + count

    readme_fetch_ok = any(r["readme_checked"] for r in repos)
    language_bytes_ok = any(r["language_bytes_available"] for r in repos)

    return {
        "user": user,
        "repos": repos,
        "analyzed_repo_count": len(repos),
        "total_repo_count": len(raw_repos),
        "language_bytes": language_bytes,
        "language_bytes_available": language_bytes_ok,
        "readme_fetch_ok": readme_fetch_ok,
    }
