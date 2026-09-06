import re

from fastapi import APIRouter, HTTPException

from schemas import GitHubRequest
from services import scoring
from services.ai import AIResponseError, analyze_github
from services.github_service import fetch_github_data

router = APIRouter()

# Advice to chase popularity metrics. The system prompt forbids it; this
# enforces it, because popularity is not a measure of engineering ability and
# a developer with few stars has not demonstrated a weakness.
_POPULARITY_METRIC = re.compile(r"\b(stars?|starred|followers?|watchers?|forks?)\b", re.I)
_POPULARITY_CHASE = re.compile(
    r"\b(gain|gaining|get|getting|attract|attracting|increase|increasing|boost|boosting|"
    r"grow|growing|more|promote|promoting|market|marketing|advertis\w*|share|sharing|"
    r"visibility|popularity|traction|low|lack\w*|few|no)\b",
    re.I,
)


def _is_popularity_chasing(text: str) -> bool:
    return bool(_POPULARITY_METRIC.search(text) and _POPULARITY_CHASE.search(text))


@router.post("/github")
async def analyze_github_profile(body: GitHubRequest):
    # Accept full URLs like https://github.com/octocat or a bare username.
    username = body.username.strip().rstrip("/")
    if "github.com/" in username:
        username = username.split("github.com/")[-1].split("/")[0]
    if not username:
        raise HTTPException(status_code=400, detail="Username is required")

    try:
        evidence = await fetch_github_data(username)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch GitHub data: {e}")

    # ── Deterministic scores first. The model never supplies these. ──
    scores = scoring.github_scores(evidence)
    evidence["ranked_repos"] = scoring.rank_repositories(evidence["repos"])

    try:
        insight = await analyze_github(evidence, scores)
    except AIResponseError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI analysis failed: {e}")

    user = evidence["user"]
    known_repos = {r["name"]: r for r in evidence["repos"] if r.get("name")}

    # Drop any highlighted repo the model invented, and restore GitHub's real
    # metadata alongside the model's commentary so the two stay distinguishable.
    top_repos = []
    for repo in insight.topRepos:
        actual = known_repos.get(repo.name)
        if not actual:
            continue
        top_repos.append(
            {
                "name": actual["name"],
                "description": repo.description,
                "impact": repo.impact,
                "actualDescription": actual.get("description") or "",
                "url": actual.get("html_url") or "",
                "language": actual.get("language") or "",
                "stars": actual.get("stargazers_count", 0),
                "hasReadme": actual.get("has_readme") if actual.get("readme_checked") else None,
            }
        )

    suggestions = []
    dropped_popularity = 0
    for s in insight.suggestions:
        if _is_popularity_chasing(f"{s.issue} {s.recommendation} {s.reason}"):
            dropped_popularity += 1
            continue
        suggestions.append(s.model_dump())

    strengths = [s for s in insight.strengths if not _is_popularity_chasing(s)]

    notes = list(insight.evidenceNotes)
    if dropped_popularity:
        notes.append(
            f"{dropped_popularity} AI-generated recommendation(s) were discarded for treating "
            "stars, forks or followers as a measure of ability. Popularity is not a skill signal."
        )
    if not evidence["readme_fetch_ok"]:
        notes.append(
            "README contents could not be retrieved from GitHub (likely an unauthenticated "
            "API rate limit), so documentation was not scored and no documentation "
            "weakness is being claimed."
        )
    if not evidence["language_bytes_available"]:
        notes.append(
            "GitHub's per-language byte data was unavailable, so language diversity was not "
            "scored. The chart below counts each repository's primary language instead."
        )

    # Honest fallback for the language chart: real bytes when available,
    # otherwise repo counts, explicitly labelled so the UI can say which.
    if evidence["language_bytes_available"] and evidence["language_bytes"]:
        languages = evidence["language_bytes"]
        language_unit = "bytes"
    else:
        languages = {}
        for repo in evidence["repos"]:
            lang = repo.get("language")
            if lang:
                languages[lang] = languages.get(lang, 0) + 1
        language_unit = "repositories"

    return {
        **scores,
        "summary": insight.summary,
        "strengths": strengths,
        "suggestions": suggestions,
        "topRepos": top_repos,
        "evidenceNotes": notes,
        "username": username,
        "name": user.get("name") or username,
        "avatarUrl": user.get("avatar_url", ""),
        "bio": user.get("bio") or "",
        "publicRepos": user.get("public_repos", 0),
        "followers": user.get("followers", 0),
        "languages": languages,
        "languageUnit": language_unit,
        "analyzedRepoCount": evidence["analyzed_repo_count"],
        "totalRepoCount": evidence["total_repo_count"],
    }
