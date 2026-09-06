"""
Deterministic scoring.

Design rule: CODE OWNS MEASURABLE SCORES, AI OWNS INTERPRETATION.

Every function here computes a score from evidence that was actually observed.
When the evidence needed for a metric was not collected (a README fetch failed,
a page is an unhydrated SPA shell, GitHub returned no language bytes), the
metric returns ``None`` rather than a made-up number. ``None`` travels all the
way to the UI as "not measured" — it is never coerced to 0.

Popularity signals (stars, forks, followers) are deliberately excluded from
every score in this module. They are carried as metadata only.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

# ── Module weights ────────────────────────────────────────────────────────
# Single source of truth. The PDF generator imports these directly and the
# frontend reads them from GET /api/config/scoring, so the two cannot diverge.
MODULE_WEIGHTS: dict[str, float] = {
    "github": 0.35,
    "resume": 0.45,
    "portfolio": 0.20,
}

# Floors for what counts as one of a developer's languages in the diversity
# calculation. An entry must clear BOTH to qualify: enough absolute code to be
# a language someone works in, and enough of a share to matter in the mix.
# If nothing qualifies at all, the calculation falls back to every entry, so a
# very small profile is still scored on the evidence it has.
MIN_LANGUAGE_BYTES = 1000
MIN_LANGUAGE_SHARE = 0.01

CAREER_LABELS: list[tuple[int, str]] = [
    (80, "Elite Developer Profile"),
    (65, "Strong Developer Profile"),
    (50, "Developing Profile"),
    (35, "Emerging Developer"),
    (0, "Profile Needs Attention"),
]


def career_label(score: int) -> str:
    for threshold, label in CAREER_LABELS:
        if score >= threshold:
            return label
    return CAREER_LABELS[-1][1]


def career_score(modules: dict[str, Any]) -> int:
    """Weighted career score across whichever modules have been run.

    ``modules`` maps module name -> analysis dict (or None). Weights are
    renormalised over the modules actually present, so running one analyzer
    does not silently score the others as zero.
    """
    pairs: list[tuple[float, float]] = []
    for name, weight in MODULE_WEIGHTS.items():
        payload = modules.get(name)
        if not payload:
            continue
        score = payload.get("overallScore")
        if isinstance(score, (int, float)):
            pairs.append((float(score), weight))
    if not pairs:
        return 0
    total_w = sum(w for _, w in pairs)
    return round(sum(s * w for s, w in pairs) / total_w)


# ── Helpers ───────────────────────────────────────────────────────────────


def clamp(value: float | int | None) -> int | None:
    """Clamp to 0-100. ``None`` stays ``None`` (unknown is not zero)."""
    if value is None:
        return None
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return None


def _ratio_points(numerator: float, denominator: float, points: float) -> float:
    if denominator <= 0:
        return 0.0
    return min(1.0, numerator / denominator) * points


def _band(value: float, low: float, high: float, points: float) -> float:
    """Full points inside [low, high], tapering to 0 outside the band."""
    if low <= value <= high:
        return points
    if value < low:
        return max(0.0, value / low) * points if low > 0 else 0.0
    overshoot = (value - high) / high if high > 0 else 1.0
    return max(0.0, 1.0 - overshoot) * points


def compose(parts: dict[str, tuple[int | None, float]]) -> int | None:
    """Weighted mean over sub-scores, skipping the ones that are None."""
    usable = [(s, w) for s, w in parts.values() if s is not None]
    if not usable:
        return None
    total_w = sum(w for _, w in usable)
    if total_w <= 0:
        return None
    return clamp(sum(s * w for s, w in usable) / total_w)


# ══════════════════════════════════════════════════════════════════════════
# GitHub
# ══════════════════════════════════════════════════════════════════════════


def score_github_profile(user: dict) -> int:
    """Profile completeness. Followers are intentionally not a factor."""
    points = 0.0
    if (user.get("name") or "").strip():
        points += 20
    if (user.get("bio") or "").strip():
        points += 25
    if (user.get("blog") or "").strip():
        points += 20
    if (user.get("location") or "").strip():
        points += 10
    if user.get("public_repos", 0) > 0:
        points += 25
    return clamp(points) or 0


def score_github_documentation(repos: list[dict], readme_fetch_ok: bool) -> int | None:
    """README coverage and substance.

    Returns None when README data could not be retrieved at all — we must not
    report a documentation weakness we did not actually observe.
    """
    if not readme_fetch_ok or not repos:
        return None
    inspected = [r for r in repos if r.get("readme_checked")]
    if not inspected:
        return None

    with_readme = [r for r in inspected if r.get("has_readme")]
    coverage = _ratio_points(len(with_readme), len(inspected), 60)

    # Substance: a README that is only a title line is not documentation.
    if with_readme:
        lengths = [r.get("readme_length", 0) for r in with_readme]
        mean_len = sum(lengths) / len(lengths)
        substance = _band(mean_len, 400, 6000, 40)
    else:
        substance = 0.0

    return clamp(coverage + substance)


def score_github_diversity(language_bytes: dict[str, int]) -> int | None:
    """Normalised Shannon entropy over real byte counts from /languages.

    Returns None when byte data is unavailable — repo counts are not a
    substitute (one 3-line shell script would weigh as much as a large app).

    Incidental entries are excluded first. GitHub reports things like a 31-byte
    Procfile or a one-line shell script as "languages"; they contribute
    essentially no entropy but still enlarge log(n) in the denominator, which
    *depresses* the score of a genuinely multi-language developer. A language
    must clear both an absolute and a proportional floor to count.
    """
    if not language_bytes:
        return None
    total = sum(language_bytes.values())
    if total <= 0:
        return None

    significant = {
        lang: count
        for lang, count in language_bytes.items()
        if count >= MIN_LANGUAGE_BYTES and count / total >= MIN_LANGUAGE_SHARE
    }
    if not significant:
        # Every entry is small — a genuinely tiny profile. Score the evidence
        # that exists rather than discarding all of it.
        significant = language_bytes

    top = sorted(significant.values(), reverse=True)[:8]
    top_total = sum(top)
    if top_total <= 0:
        return None
    if len(top) == 1:
        return 25  # a single language is focus, not a failure

    entropy = -sum((v / top_total) * math.log(v / top_total) for v in top if v > 0)
    max_entropy = math.log(len(top))
    if max_entropy <= 0:
        return 25
    return clamp(25 + (entropy / max_entropy) * 75)


def score_github_repositories(repos: list[dict]) -> int | None:
    """Repository craft signals. No stars, no forks-as-popularity."""
    if not repos:
        return None
    n = len(repos)
    described = sum(1 for r in repos if (r.get("description") or "").strip())
    topical = sum(1 for r in repos if r.get("topics"))
    original = sum(1 for r in repos if not r.get("fork"))
    homepaged = sum(1 for r in repos if (r.get("homepage") or "").strip())

    cutoff = datetime.now(timezone.utc) - timedelta(days=365)
    recent = 0
    for r in repos:
        pushed = _parse_iso(r.get("pushed_at") or r.get("updated_at"))
        if pushed and pushed >= cutoff:
            recent += 1

    points = (
        _ratio_points(described, n, 35)
        + _ratio_points(topical, n, 15)
        + _ratio_points(recent, n, 25)
        + _ratio_points(original, n, 15)
        + _ratio_points(homepaged, n, 10)
    )
    return clamp(points)


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def rank_repositories(repos: list[dict], limit: int = 8) -> list[dict]:
    """Rank by evidence of craft, not by popularity.

    Stars contribute at most 5 of ~115 available points, purely as a
    tie-breaker, so a junior developer with 0 stars is not pushed down.
    """
    now = datetime.now(timezone.utc)

    def repo_rank(r: dict) -> float:
        score = 0.0
        if r.get("has_readme"):
            score += 25
            if r.get("readme_length", 0) > 400:
                score += 10
        if (r.get("description") or "").strip():
            score += 15
        if r.get("topics"):
            score += 10
        if not r.get("fork"):
            score += 15
        if (r.get("homepage") or "").strip():
            score += 5

        pushed = _parse_iso(r.get("pushed_at") or r.get("updated_at"))
        if pushed:
            age_days = (now - pushed).days
            if age_days <= 180:
                score += 15
            elif age_days <= 365:
                score += 8

        total_bytes = sum((r.get("language_bytes") or {}).values())
        if total_bytes > 0:
            score += min(10.0, math.log10(total_bytes + 1) * 2)

        # Popularity: capped tie-breaker only.
        score += min(5.0, math.log10(r.get("stargazers_count", 0) + 1) * 2.5)
        return score

    return sorted(repos, key=repo_rank, reverse=True)[:limit]


def github_scores(evidence: dict) -> dict[str, int | None]:
    user = evidence.get("user", {})
    repos = evidence.get("repos", [])
    profile = score_github_profile(user)
    repository = score_github_repositories(repos)
    documentation = score_github_documentation(repos, evidence.get("readme_fetch_ok", False))
    diversity = score_github_diversity(evidence.get("language_bytes", {}))

    overall = compose(
        {
            "profile": (profile, 0.20),
            "repository": (repository, 0.35),
            "documentation": (documentation, 0.30),
            "diversity": (diversity, 0.15),
        }
    )
    return {
        "profileScore": profile,
        "repositoryScore": repository,
        "documentationScore": documentation,
        "diversityScore": diversity,
        "overallScore": overall if overall is not None else profile,
    }


# ══════════════════════════════════════════════════════════════════════════
# Resume
# ══════════════════════════════════════════════════════════════════════════

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}")
PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}")

# Profile links on a resume are usually written bare: "linkedin.com/in/name",
# "github.com/user" — no scheme, no www. Matching only https:// and www. missed
# them and cost the parseability score points for links that were plainly there.
#
# The second alternative therefore accepts a bare domain, but REQUIRES a path
# component. That requirement is what keeps it from overmatching: ordinary
# prose, "Node.js", "index.html" and PDF artefacts like "automation.in" have no
# following slash, and an alphabetic-only TLD rules out numbers such as
# "CGPA: 8.0". Emails are excluded by the lookbehind (and have no path anyway).
URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s)>\]]+"
    r"|(?<![\w@.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24}/[^\s)>\]]*",
    re.I,
)
BULLET_RE = re.compile(r"^\s*[-•▪◦*·–—]\s+", re.M)


def score_resume_parseability(parsed: dict) -> int:
    """ATS *content / parseability* score.

    Measures only what plain-text extraction can actually establish: whether
    the document yielded text, whether contact details are machine-findable,
    and whether standard section headings were recognised. It does not claim
    to measure fonts, columns, tables-as-layout, or any ATS vendor's behaviour.
    """
    text = parsed.get("text", "")
    sections = parsed.get("sections", {})
    points = 0.0

    if len(text.strip()) >= 200:
        points += 15
    elif len(text.strip()) >= 50:
        points += 7

    if EMAIL_RE.search(text):
        points += 10
    if PHONE_RE.search(text):
        points += 8
    if URL_RE.search(text):
        points += 5

    if "experience" in sections:
        points += 17
    if "skills" in sections:
        points += 15
    if "education" in sections:
        points += 10
    if "summary" in sections or "projects" in sections:
        points += 10

    if len(sections) >= 3:
        points += 5
    if BULLET_RE.search(text):
        points += 5

    return clamp(points) or 0


def score_resume_readability(parsed: dict) -> int:
    """Structural readability from measurable text shape."""
    text = parsed.get("text", "")
    sections = parsed.get("sections", {})
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return 0

    points = 0.0
    bullets = BULLET_RE.findall(text)
    if bullets:
        points += 25

    bullet_lines = [ln for ln in lines if BULLET_RE.match(ln)]
    if bullet_lines:
        avg_words = sum(len(ln.split()) for ln in bullet_lines) / len(bullet_lines)
        points += _band(avg_words, 8, 28, 30)
    else:
        avg_words = sum(len(ln.split()) for ln in lines) / len(lines)
        points += _band(avg_words, 8, 28, 15)

    points += min(1.0, len(sections) / 4) * 20

    long_lines = sum(1 for ln in lines if len(ln) > 200)
    points += (1 - min(1.0, long_lines / max(1, len(lines)) * 4)) * 15

    wall_paragraphs = sum(1 for ln in lines if len(ln) > 600)
    points += 10 if wall_paragraphs == 0 else max(0.0, 10 - wall_paragraphs * 4)

    return clamp(points) or 0


def match_keywords(terms: list[str], resume_text: str) -> tuple[list[str], list[str]]:
    """Deterministic presence test for JD terms against the resume text.

    The LLM extracts terms *from the job description* (grounded extraction);
    this function — not the model — decides what is actually absent.
    Returns (present, missing).
    """
    haystack = resume_text.lower()
    present: list[str] = []
    missing: list[str] = []
    seen: set[str] = set()

    for raw in terms:
        term = (raw or "").strip()
        if not term:
            continue
        key = term.lower()
        if key in seen:
            continue
        seen.add(key)

        escaped = re.escape(key)
        # Allow "node.js" to match "nodejs", "c++" to match at word edges.
        pattern = escaped.replace(r"\.", r"\.?").replace(r"\ ", r"[\s-]?")
        lead = r"(?<![a-z0-9])" if key[0].isalnum() else ""
        tail = r"(?![a-z0-9])" if key[-1].isalnum() else ""
        try:
            found = re.search(lead + pattern + tail, haystack) is not None
        except re.error:
            found = key in haystack

        (present if found else missing).append(term)

    return present, missing


def score_resume_jd_coverage(present: list[str], missing: list[str]) -> int | None:
    total = len(present) + len(missing)
    if total == 0:
        return None
    return clamp(len(present) / total * 100)


def resume_scores(parsed: dict, jd_coverage: int | None = None) -> dict[str, int | None]:
    parseability = score_resume_parseability(parsed)
    readability = score_resume_readability(parsed)
    return {
        "atsScore": parseability,
        "readabilityScore": readability,
        "jdCoverageScore": jd_coverage,
    }


def resume_overall(
    parseability: int,
    readability: int,
    technical: int | None,
    jd_coverage: int | None,
) -> int | None:
    return compose(
        {
            "parseability": (parseability, 0.30),
            "readability": (readability, 0.20),
            "technical": (technical, 0.30),
            "jd": (jd_coverage, 0.20),
        }
    )


# ══════════════════════════════════════════════════════════════════════════
# Portfolio
# ══════════════════════════════════════════════════════════════════════════


def score_portfolio_seo(page: dict) -> int:
    points = 0.0
    title = (page.get("title") or "").strip()
    if title:
        points += _band(len(title), 10, 70, 25)

    meta = (page.get("meta_description") or "").strip()
    if meta:
        points += _band(len(meta), 50, 160, 25)

    og = page.get("og_tags") or {}
    points += min(1.0, len(og) / 3) * 20

    h1s = page.get("h1s") or []
    if len(h1s) == 1:
        points += 20
    elif len(h1s) > 1:
        points += 10

    if page.get("h2s"):
        points += 10

    return clamp(points) or 0


def score_portfolio_accessibility(page: dict) -> int | None:
    """Deterministic a11y proxies. None when the DOM was never populated."""
    if page.get("spa_shell"):
        return None

    points = 0.0
    # Decorative images (alt="") are correctly marked and are excluded from the
    # denominator — they are not images that need a description, so they can
    # neither pass nor fail alt-text coverage.
    image_count = page.get("image_count", 0)
    decorative = page.get("images_decorative", 0)
    missing_alt = page.get("images_missing_alt", 0)
    meaningful_images = image_count - decorative
    if meaningful_images > 0:
        alt_coverage = (meaningful_images - missing_alt) / meaningful_images
    else:
        alt_coverage = 1.0  # no images needing description cannot fail alt-text
    points += max(0.0, min(1.0, alt_coverage)) * 40

    if (page.get("html_lang") or "").strip():
        points += 20
    if page.get("has_nav"):
        points += 20

    if page.get("h1s"):
        points += 12
    if page.get("h2s"):
        points += 8

    return clamp(points)


def score_portfolio_structure(page: dict) -> int | None:
    """Structural/navigational quality. Explicitly NOT visual UX."""
    if page.get("spa_shell"):
        return None

    points = 0.0
    if page.get("has_nav"):
        points += 25
    if page.get("h1s"):
        points += 15
    if page.get("h2s"):
        points += 20
    points += min(1.0, page.get("link_count", 0) / 5) * 20
    if page.get("image_count", 0) > 0:
        points += 10
    if (page.get("title") or "").strip():
        points += 10
    return clamp(points)


def score_portfolio_content(page: dict) -> int | None:
    """Content volume. None for an unhydrated shell — absence of extractable
    text is not evidence of absent content."""
    if page.get("spa_shell"):
        return None
    words = page.get("word_count", 0)
    return clamp(_band(words, 250, 2500, 100))


def portfolio_scores(page: dict) -> dict[str, int | None]:
    seo = score_portfolio_seo(page)
    accessibility = score_portfolio_accessibility(page)
    structure = score_portfolio_structure(page)
    content = score_portfolio_content(page)

    technical = compose(
        {
            "structure": (structure, 0.30),
            "accessibility": (accessibility, 0.30),
            "seo": (seo, 0.20),
            "content": (content, 0.20),
        }
    )
    return {
        "uxScore": structure,
        "accessibilityScore": accessibility,
        "seoScore": seo,
        "contentScore": content,
        "technicalScore": technical,
    }


def portfolio_overall(technical: int | None, career: int | None) -> int | None:
    """Technical/web quality and career presentation weigh equally, so SEO and
    accessibility cannot dominate a developer portfolio's score."""
    return compose({"technical": (technical, 0.5), "career": (career, 0.5)})
