import re

from fastapi import APIRouter, HTTPException

from schemas import PortfolioRequest
from services import scoring
from services.ai import AIResponseError, analyze_portfolio
from services.portfolio_service import UnsafeURLError, fetch_portfolio

router = APIRouter()

# "it is not there" / "you should put it there" phrasings, including stems like
# adding/includes/introduce so "consider adding OG tags" is caught alongside
# "no OG tags".
_ABSENCE = re.compile(
    r"\b(no|not|non|lack|lacks|lacking|missing|without|absent|omit\w*|"
    r"add\w*|includ\w*|introduc\w*|implement\w*|provid\w*|set up|specify\w*)\b"
)


def _contradicts_measurements(text: str, page: dict) -> bool:
    """Reject a claim that the parsed DOM positively disproves.

    The model is told not to contradict the measured facts; this enforces it
    for the handful of claims that are both common and cheaply checkable.
    """
    lowered = text.lower()

    if re.search(r"\balt\b|alt text|alt attribute", lowered):
        # images_missing_alt now counts only genuine gaps (absent attribute or
        # whitespace-only). Images marked decorative with alt="" are correct and
        # are not something the model may report as a missing description.
        if page.get("image_count", 0) > 0 and page.get("images_missing_alt", 0) == 0:
            return True

    if re.search(r"\bnav(igation)?\b", lowered) and page.get("has_nav"):
        if _ABSENCE.search(lowered):
            return True

    if "meta description" in lowered and (page.get("meta_description") or "").strip():
        if _ABSENCE.search(lowered):
            return True

    if re.search(r"lang(uage)? attribute|\blang=", lowered) and (page.get("html_lang") or "").strip():
        return True

    if re.search(r"open graph|\bog:", lowered) and page.get("og_tags"):
        if _ABSENCE.search(lowered):
            return True

    if re.search(r"page title|<title>", lowered) and (page.get("title") or "").strip():
        if _ABSENCE.search(lowered):
            return True

    return False


@router.post("/portfolio")
async def analyze_portfolio_endpoint(body: PortfolioRequest):
    url = body.url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        page = await fetch_portfolio(url)
    except UnsafeURLError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Could not fetch URL: {e}")

    # ── Deterministic scores from the parsed DOM ─────────────────────────
    scores = scoring.portfolio_scores(page)

    try:
        insight = await analyze_portfolio(page, scores)
    except AIResponseError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI analysis failed: {e}")

    notes = list(insight.evidenceNotes)

    # Content could not be read: career presentation is unscored, not zero.
    if page["spa_shell"]:
        career_score = None
        career_findings: list[str] = []
        notes.insert(
            0,
            "This site renders its content with JavaScript, so DevInsight could not read the "
            "page text. Content and developer-presentation were not evaluated — this is a "
            "limitation of HTML-only fetching, not a finding about your portfolio.",
        )
    else:
        career_score = insight.careerScore
        career_findings = insight.careerFindings

    kept_issues = [i for i in insight.issues if not _contradicts_measurements(i, page)]
    kept_suggestions = [
        s.model_dump()
        for s in insight.suggestions
        if not _contradicts_measurements(f"{s.issue} {s.recommendation}", page)
    ]
    dropped = (len(insight.issues) - len(kept_issues)) + (
        len(insight.suggestions) - len(kept_suggestions)
    )
    if dropped:
        notes.append(
            f"{dropped} AI-generated finding(s) were discarded because they contradicted the "
            "page data DevInsight actually measured."
        )

    overall = scoring.portfolio_overall(scores["technicalScore"], career_score)

    return {
        "overallScore": overall,
        "uxScore": scores["uxScore"],
        "accessibilityScore": scores["accessibilityScore"],
        "seoScore": scores["seoScore"],
        "contentScore": scores["contentScore"],
        "technicalScore": scores["technicalScore"],
        "careerScore": career_score,
        "careerFindings": career_findings,
        "summary": insight.summary,
        "strengths": insight.strengths,
        "issues": kept_issues,
        "suggestions": kept_suggestions,
        "evidenceNotes": notes,
        "contentAvailable": not page["spa_shell"],
        "url": page["url"],
        "meta": {
            "title": page["title"],
            "word_count": page["word_count"],
            "image_count": page["image_count"],
            "images_missing_alt": page["images_missing_alt"],
            "images_decorative": page["images_decorative"],
            "has_nav": page["has_nav"],
            "html_lang": page["html_lang"],
            "og_tags": page["og_tags"],
            "link_count": page["link_count"],
            "profile_links": page["profile_links"],
            "spa_shell": page["spa_shell"],
        },
    }
