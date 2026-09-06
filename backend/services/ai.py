"""
Shared AI analysis layer.

Provider-agnostic (any OpenAI-compatible endpoint). Configure via .env:

  Ollama (local):   AI_BASE_URL=http://localhost:11434/v1
                    AI_API_KEY=ollama
                    AI_MODEL=llama3.2

  Groq:             AI_BASE_URL=https://api.groq.com/openai/v1
                    AI_API_KEY=gsk_...
                    AI_MODEL=llama-3.3-70b-versatile

  OpenRouter:       AI_BASE_URL=https://openrouter.ai/api/v1
                    AI_API_KEY=sk-or-...
                    AI_MODEL=meta-llama/llama-3.2-3b-instruct:free

Contract with the rest of the app:

  * The model receives structured evidence and the already-computed
    deterministic scores. It may interpret; it may not invent.
  * Every measurable score is computed in ``services.scoring`` and merged
    afterwards. Scores are not read from model output except for the two
    genuinely interpretive ones (resume technical/grammar, portfolio career),
    which are nullable.
  * Malformed output is repaired once, then raised as ``AIResponseError``.
    It is never coerced into valid-looking output.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from schemas import (
    GitHubInsight,
    JDTerms,
    PortfolioInsight,
    ResumeInsight,
    Rewrite,
)

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_client: AsyncOpenAI | None = None
# None = not probed yet, True/False = provider supports response_format json_object
_json_mode_supported: bool | None = None


class AIResponseError(RuntimeError):
    """The model did not return usable, valid output (after one repair attempt)."""


def get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=os.getenv("AI_BASE_URL", "http://localhost:11434/v1"),
            api_key=os.getenv("AI_API_KEY", "ollama"),
        )
    return _client


def _model() -> str:
    return os.getenv("AI_MODEL", "llama3.2")


# ══════════════════════════════════════════════════════════════════════════
# System prompt — the evidence discipline every analyzer inherits
# ══════════════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """You are an evidence-bound analyst inside a developer career tool.

Your single rule is: EVIDENCE -> ANALYSIS -> RECOMMENDATION.
Every statement you make must trace back to the evidence supplied in the user
message. You are an interpreter of supplied evidence, not a source of facts.

ABSOLUTE PROHIBITIONS
- Never invent facts. Do not invent technologies, frameworks, tools, metrics,
  achievements, job titles, employers, dates, projects, users, traffic,
  performance improvements, percentages, team sizes, or responsibilities.
- Never fabricate a number to make a sentence sound stronger. If the evidence
  contains no number, the output contains no number.
- Never state or imply that something is absent unless the evidence positively
  shows its absence. Evidence that was not collected is UNKNOWN, not missing.
  If a field is marked as not retrieved, unavailable, or not measured, say the
  information could not be determined and move on. Do not score it, do not
  list it as a weakness, do not recommend fixing it.
- Never contradict the measured facts or the computed scores supplied to you.
  They were calculated deterministically from the raw source. If your reading
  differs, defer to the measurement.

POPULARITY IS NOT ABILITY
- GitHub stars, forks, watchers and followers are popularity signals. They are
  not a measure of technical skill, code quality, or employability.
- A developer with zero stars and zero followers has NOT demonstrated a
  weakness. Never frame low popularity as a deficiency and never recommend
  chasing stars, followers, or trending topics.

MISSING vs. WORTH ADDING vs. WORTH LEARNING
Keep these three ideas strictly separate and never blur them:
  (a) ABSENT FROM THE DOCUMENT - the evidence shows the text/profile does not
      mention it. You may only say this about evidence you actually received.
  (b) WORTH ADDING - the person plausibly already has this (there is supporting
      evidence) but has not surfaced it. Phrase conditionally.
  (c) WORTH LEARNING - a genuine skill gap. Only ever raise this when a target
      role or job description was supplied and names it. Never otherwise.
Do not assume a technology is missing from someone's ability merely because it
was not detected in a document. Absence of evidence is not evidence of absence.

RECOMMENDATION DISCIPLINE
- Do not recommend a technology because it is popular, trending, or common on
  job boards. Recommend only what the supplied evidence and the developer
  career context actually support.
- Never tell someone to claim experience they may not have. When advice depends
  on an unverified fact, make it explicitly conditional and set
  "conditional": true. For example: "Your resume does not mention
  containerization. If you have hands-on Docker experience, consider adding it
  to the Skills section." - not "Learn Docker, AWS and Kubernetes."
- Do NOT force a fixed number of items. Arrays are variable length. If there
  are two meaningful strengths, return two. If there is one real issue, return
  one. If there is no meaningful issue at all, return an EMPTY array and say so
  in the summary. Padding a list with generic filler is a failure, not a
  fallback. A clean profile is allowed to receive zero recommendations.
- Rank by real impact: "priority" is "high" only for something that measurably
  hurts the developer's presentation, "low" for polish.

RESUME REWRITES ARE FACT-PRESERVING
- "before" MUST be text copied verbatim, character for character, from the
  resume supplied to you. Never paraphrase, reconstruct, or invent it. If you
  cannot quote an exact span, do not produce that rewrite at all.
- "after" may improve clarity, grammar, concision, action verbs and technical
  phrasing ONLY. It must preserve every fact in "before" and must introduce no
  new fact, no new technology, and no new number.
  BAD:  "Improved deployment efficiency by 40%"   (40% is not in the source)
  GOOD: "Improved deployment efficiency by automating installation"
        (only if the source supports automation of installation)

UNCERTAINTY
- Preferring "this could not be determined from the available evidence" over a
  confident guess is always the correct choice. Record such limits in
  "evidenceNotes".
- For nullable scores, return null when the evidence cannot support a number.
  Do not substitute a midpoint like 50 for "unsure".

OUTPUT
- Return ONLY a single valid JSON object matching the requested structure.
- No markdown fences, no commentary before or after the JSON."""


# ══════════════════════════════════════════════════════════════════════════
# Transport: JSON mode, robust parsing, one repair attempt
# ══════════════════════════════════════════════════════════════════════════


def _extract_json_object(text: str) -> str:
    """Pull the first balanced top-level JSON object out of a model response.

    Handles code fences and leading/trailing prose without regex-guessing at
    the closing brace (which breaks on nested objects).
    """
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text).strip()

    start = text.find("{")
    if start == -1:
        raise ValueError("no JSON object found in response")

    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    raise ValueError("unterminated JSON object in response")


def _parse_json(text: str) -> dict:
    payload = json.loads(_extract_json_object(text))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object at the top level")
    return payload


async def _complete(messages: list[dict], force_json: bool) -> str:
    """One chat completion, using JSON mode when the provider supports it.

    Support is probed once and cached: providers that reject `response_format`
    (many local/Ollama builds) fall back transparently.
    """
    global _json_mode_supported

    kwargs: dict[str, Any] = {
        "model": _model(),
        "messages": messages,
        "temperature": 0.2,
    }
    use_json = force_json and _json_mode_supported is not False
    if use_json:
        kwargs["response_format"] = {"type": "json_object"}

    try:
        response = await get_client().chat.completions.create(**kwargs)
    except Exception as exc:  # noqa: BLE001 - provider-specific error types vary
        if use_json and _looks_like_json_mode_rejection(exc):
            log.warning("provider rejected response_format=json_object; disabling JSON mode")
            _json_mode_supported = False
            kwargs.pop("response_format", None)
            response = await get_client().chat.completions.create(**kwargs)
        else:
            raise

    if use_json and _json_mode_supported is None:
        _json_mode_supported = True

    return response.choices[0].message.content or ""


def _looks_like_json_mode_rejection(exc: Exception) -> bool:
    blob = str(exc).lower()
    return "response_format" in blob or "json_object" in blob or "json mode" in blob


async def _ask_structured(user_prompt: str, model_cls: type[T], label: str) -> T:
    """Call the model, parse, validate. One repair round-trip, then give up.

    Raises AIResponseError rather than returning a plausible-looking stub —
    an honest failure is required, a fabricated success is not acceptable.
    """
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    raw = await _complete(messages, force_json=True)
    try:
        return model_cls.model_validate(_parse_json(raw))
    except (ValueError, json.JSONDecodeError, ValidationError) as exc:
        # Bind outside the handler; `exc` is unbound once the block exits.
        first_error = exc
        log.warning("%s: invalid model output, attempting repair (%s)", label, first_error)

    repair_messages = messages + [
        {"role": "assistant", "content": raw[:4000]},
        {
            "role": "user",
            "content": (
                "Your previous response was not valid for this schema.\n"
                f"Error: {first_error}\n\n"
                "Return the SAME analysis again as a single valid JSON object "
                "matching the requested structure exactly. Do not add any new "
                "facts, claims, numbers, or recommendations while fixing the "
                "format — only correct the JSON itself. No markdown fences, no "
                "commentary."
            ),
        },
    ]

    repaired = await _complete(repair_messages, force_json=True)
    try:
        return model_cls.model_validate(_parse_json(repaired))
    except (ValueError, json.JSONDecodeError, ValidationError) as second_error:
        log.error("%s: repair failed (%s)", label, second_error)
        raise AIResponseError(
            f"The AI provider returned output that could not be validated for {label}. "
            "No analysis was produced. Please retry."
        ) from second_error


# ══════════════════════════════════════════════════════════════════════════
# Post-processing guards
# ══════════════════════════════════════════════════════════════════════════

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%?")
_WS_RE = re.compile(r"\s+")


def _normalize(text: str) -> str:
    return _WS_RE.sub(" ", text).strip().lower()


def verify_rewrites(rewrites: list[Rewrite], source_text: str) -> tuple[list[dict], list[str]]:
    """Enforce fact preservation on resume rewrites.

    Two hard checks, both done in code rather than trusted to the model:

    1. ``before`` must appear verbatim in the source resume (whitespace
       normalised). A quote the model reconstructed from memory is dropped.
    2. ``after`` may not introduce a number that is absent from ``before``.
       This is the concrete guard against "improved throughput by 40%".

    Returns (kept, notes) where ``notes`` records what was discarded and why.
    """
    haystack = _normalize(source_text)
    kept: list[dict] = []
    dropped_not_verbatim = 0
    dropped_new_numbers = 0

    for rw in rewrites:
        before_norm = _normalize(rw.before)
        if len(before_norm) < 12 or before_norm not in haystack:
            dropped_not_verbatim += 1
            continue

        before_numbers = set(_NUMBER_RE.findall(rw.before.replace(",", "")))
        after_numbers = set(_NUMBER_RE.findall(rw.after.replace(",", "")))
        if after_numbers - before_numbers:
            dropped_new_numbers += 1
            continue

        kept.append(rw.model_dump())

    notes: list[str] = []
    if dropped_not_verbatim:
        notes.append(
            f"{dropped_not_verbatim} rewrite suggestion(s) were discarded because the "
            '"before" text did not appear verbatim in your resume.'
        )
    if dropped_new_numbers:
        notes.append(
            f"{dropped_new_numbers} rewrite suggestion(s) were discarded because the "
            "rewrite introduced a number that is not in your resume."
        )
    return kept, notes


def _evidence_block(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False, default=str)


def _fmt_scores(scores: dict[str, int | None]) -> str:
    """Render computed scores, naming the unmeasured ones explicitly."""
    lines = []
    for key, value in scores.items():
        if value is None:
            lines.append(f'- {key}: NOT MEASURED (evidence unavailable — do not infer or discuss as a deficiency)')
        else:
            lines.append(f"- {key}: {value}")
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════
# GitHub
# ══════════════════════════════════════════════════════════════════════════


async def analyze_github(evidence: dict, computed_scores: dict[str, int | None]) -> GitHubInsight:
    user = evidence.get("user", {})
    repos = evidence.get("ranked_repos", [])
    readme_ok = evidence.get("readme_fetch_ok", False)

    profile_block = {
        "username": user.get("login"),
        "name": user.get("name") or None,
        "bio": user.get("bio") or None,
        "location": user.get("location") or None,
        "website": user.get("blog") or None,
        "publicRepoCount": user.get("public_repos", 0),
    }

    repo_block = [
        {
            "name": r.get("name"),
            "description": r.get("description") or None,
            "primaryLanguage": r.get("language") or None,
            "languageBytes": r.get("language_bytes") or {},
            "topics": r.get("topics") or [],
            "isFork": bool(r.get("fork")),
            "hasHomepage": bool((r.get("homepage") or "").strip()),
            "lastPushed": r.get("pushed_at"),
            "url": r.get("html_url"),
            "readme": _readme_evidence(r, readme_ok),
            "popularity": {
                "stars": r.get("stargazers_count", 0),
                "forks": r.get("forks_count", 0),
                "note": "metadata only — not a measure of skill",
            },
        }
        for r in repos
    ]

    doc_note = (
        "READMEs were fetched successfully; documentation statements are supported."
        if readme_ok
        else (
            "README CONTENT COULD NOT BE RETRIEVED. You must not claim the repositories "
            "lack documentation, and must not recommend adding READMEs. Note the "
            "limitation in evidenceNotes instead."
        )
    )

    prompt = f"""Analyze this GitHub profile as a developer career reviewer.

## MEASURED SCORES (computed deterministically — do not restate as your own judgement, do not contradict)
{_fmt_scores(computed_scores)}

## EVIDENCE — PROFILE
{_evidence_block(profile_block)}

## EVIDENCE — LANGUAGE BYTES ACROSS REPOSITORIES (real byte counts from GitHub's /languages endpoint)
{_evidence_block(evidence.get("language_bytes", {}))}

## EVIDENCE — REPOSITORIES
Selected by documentation, completeness and activity — NOT by stars.
{_evidence_block(repo_block)}

## DOCUMENTATION EVIDENCE STATUS
{doc_note}

## FOLLOWERS
{user.get("followers", 0)} — popularity metadata only. Do not treat as skill, and do not
raise a low follower or star count as a weakness.

## TASK
Return JSON:
{{
  "summary": "<2-4 sentences, grounded strictly in the evidence above>",
  "strengths": ["<only genuine, evidence-backed strengths — 0 to 6 items, no filler>"],
  "suggestions": [
    {{"issue": "<what the evidence actually shows>",
      "recommendation": "<specific action>",
      "reason": "<why it helps this developer's presentation>",
      "priority": "high|medium|low",
      "conditional": <true if the advice depends on a fact not in evidence>}}
  ],
  "topRepos": [
    {{"name": "<must be one of the repository names above, exactly>",
      "description": "<what it does, based only on its description/topics/README evidence>",
      "impact": "<why it is worth highlighting to an employer>"}}
  ],
  "evidenceNotes": ["<anything that could not be determined from the evidence>"]
}}

"suggestions" may be empty if this profile has no meaningful issue.
Only include a repository in "topRepos" if the evidence describes what it does;
if a repository's purpose is unclear, leave it out rather than guessing."""

    return await _ask_structured(prompt, GitHubInsight, "GitHub analysis")


def _readme_evidence(repo: dict, readme_ok: bool) -> Any:
    if not readme_ok or not repo.get("readme_checked"):
        return "NOT RETRIEVED"
    if not repo.get("has_readme"):
        return {"present": False}
    return {
        "present": True,
        "length": repo.get("readme_length", 0),
        "excerpt": repo.get("readme_excerpt", ""),
    }


# ══════════════════════════════════════════════════════════════════════════
# Resume
# ══════════════════════════════════════════════════════════════════════════


async def extract_jd_terms(job_description: str) -> list[str]:
    """Extract required skills/technologies FROM THE JOB DESCRIPTION only.

    This is grounded extraction, not generation. Whether each term is actually
    absent from the resume is decided in code (scoring.match_keywords), never
    by the model.
    """
    prompt = f"""Extract the concrete skills, technologies, tools and domain terms that this
job description explicitly names.

## JOB DESCRIPTION
{job_description[:8000]}

## RULES
- Include ONLY terms that literally appear in the job description above.
- Do not add related, popular, or "commonly expected" technologies.
- Prefer the specific token a matcher can find (e.g. "PostgreSQL", "Docker",
  "React", "CI/CD"), not a phrase ("experience with modern databases").
- No duplicates. No soft skills unless named as a hard requirement.

Return JSON: {{"terms": ["<term>", ...]}}"""

    result = await _ask_structured(prompt, JDTerms, "job description term extraction")
    return result.terms


async def analyze_resume(
    parsed: dict,
    computed_scores: dict[str, int | None],
    target_role: str | None,
    job_description: str | None,
    missing_jd_terms: list[str],
    present_jd_terms: list[str],
) -> ResumeInsight:
    text = parsed.get("text", "")
    sections = parsed.get("sections", {})

    section_block = {
        "detected": sorted(sections.keys()),
        "notDetected": sorted(
            {"summary", "experience", "education", "skills", "projects", "certifications"}
            - set(sections.keys())
        ),
    }

    if job_description:
        keyword_task = f"""A job description WAS supplied. Term matching has already been done in code:

TERMS FROM THE JOB DESCRIPTION FOUND IN THE RESUME:
{_evidence_block(present_jd_terms)}

TERMS FROM THE JOB DESCRIPTION NOT FOUND IN THE RESUME:
{_evidence_block(missing_jd_terms)}

For "keywordSuggestions", work only from the NOT-FOUND list. For each, decide whether the
resume shows adjacent evidence that the candidate may already have it:
  - adjacent evidence exists -> "conditional": true, phrase as "if you have hands-on X, add it to ..."
  - no adjacent evidence     -> it may belong in "skillsToConsiderLearning" instead.
Never assume the candidate has a skill just because the job description asks for it.
Do not add any term that is not in the NOT-FOUND list above."""
    else:
        keyword_task = """NO job description and NO target role were supplied.

Therefore nothing can be called objectively "missing" — there is no standard to be missing
against. Rules for this case:
  - "skillsToConsiderLearning" MUST be an empty array. You have no target role to justify it.
  - "keywordSuggestions" may ONLY contain terms for which the resume ITSELF already shows
    supporting evidence but does not name explicitly (for example: the experience section
    describes building REST endpoints but "REST API" appears nowhere as a skill term).
    Every such item must have "conditional": true and cite the supporting evidence in
    "reason". If the resume has no such gap, return an empty array.
  - Do NOT list popular technologies the resume does not mention. That is fabrication."""

    role_line = (
        f"Target role supplied by the user: {target_role}"
        if target_role
        else "No target role was supplied."
    )

    prompt = f"""Review this resume as a developer career reviewer.

## MEASURED SCORES (computed deterministically from the extracted text — do not contradict)
{_fmt_scores(computed_scores)}

Note on atsScore: it measures ATS *content and parseability* only — text extractability,
findable contact details and recognisable section headings. It does NOT measure fonts,
columns, visual layout, or any specific ATS vendor's behaviour. Do not make claims about
those. Do not claim to know how a specific ATS product would parse this file.

## {role_line}

## DETECTED SECTIONS
{_evidence_block(section_block)}
A section listed under "notDetected" means the heading was not recognised in the extracted
text. It may still exist in the document under a non-standard heading — say "not detected"
rather than "missing".

## RESUME TEXT (complete extracted text)
{text}

## KEYWORD TASK
{keyword_task}

## TASK
Return JSON:
{{
  "summary": "<2-4 sentences grounded in the resume text>",
  "strengths": ["<evidence-backed strengths, 0-6 items, no filler>"],
  "improvements": [
    {{"issue": "<what the resume actually shows or omits>",
      "recommendation": "<specific action>",
      "reason": "<why it helps>",
      "priority": "high|medium|low",
      "conditional": <true if it depends on a fact you cannot verify>}}
  ],
  "rewrites": [
    {{"section": "<which section this line is from>",
      "before": "<EXACT verbatim span copied from the resume text above>",
      "after": "<same facts, better wording — no new facts, no new numbers>"}}
  ],
  "keywordSuggestions": [{{"term": "...", "reason": "...", "conditional": true}}],
  "skillsToConsiderLearning": [{{"skill": "...", "reason": "..."}}],
  "technicalScore": <0-100 or null — depth/specificity of technical content, or null if the
                     text is too sparse to judge>,
  "grammarScore": <0-100 or null — only if you can point to concrete language issues;
                   null if you cannot>,
  "evidenceNotes": ["<limits of what this analysis could determine>"]
}}

Every "before" is checked against the source in code. A rewrite whose "before" is not a
verbatim substring will be DISCARDED, as will any rewrite whose "after" introduces a number
that is not already in "before". Quote exactly, or omit the rewrite.
Any array may be empty. Do not pad."""

    return await _ask_structured(prompt, ResumeInsight, "resume analysis")


# ══════════════════════════════════════════════════════════════════════════
# Portfolio
# ══════════════════════════════════════════════════════════════════════════


async def analyze_portfolio(page: dict, computed_scores: dict[str, int | None]) -> PortfolioInsight:
    spa = bool(page.get("spa_shell"))

    measured = {
        "title": page.get("title") or None,
        "metaDescription": page.get("meta_description") or None,
        "h1s": page.get("h1s") or [],
        "h2s": page.get("h2s") or [],
        "linkCount": page.get("link_count", 0),
        "imageCount": page.get("image_count", 0),
        "imagesMissingAlt": page.get("images_missing_alt", 0),
        "hasNav": page.get("has_nav"),
        "htmlLang": page.get("html_lang") or None,
        "openGraphTags": page.get("og_tags") or {},
        "wordCount": page.get("word_count", 0),
        "outboundProfileLinks": page.get("profile_links") or {},
        "internalLinkTexts": page.get("link_texts") or [],
    }

    if spa:
        content_section = f"""## CONTENT EXTRACTION FAILED — CLIENT-RENDERED PAGE
This URL returned a JavaScript application shell, not rendered content. Detected signals:
{_evidence_block(page.get("spa_signals", {}))}

The visible text could not be inspected. This is a LIMITATION OF THIS TOOL, not a fault of
the portfolio. You MUST:
  - set "careerScore" to null
  - NOT say the portfolio has no content, thin content, or weak content
  - NOT evaluate positioning, projects, or technical depth
  - NOT recommend "adding more content"
  - record the limitation in "evidenceNotes"
You may still comment on the head-level SEO and structural facts listed above, since those
were genuinely observed."""
    else:
        content_section = f"""## EXTRACTED PAGE TEXT ({page.get("word_count", 0)} words)
{page.get("body_text", "")[:12000]}"""

    prompt = f"""Analyze this developer portfolio website.

## MEASURED SCORES (computed deterministically from the DOM — do not contradict)
{_fmt_scores(computed_scores)}

## MEASURED PAGE FACTS
These were parsed from the actual DOM. They are ground truth. Never state anything that
conflicts with them — for example, if imagesMissingAlt is 0, you may not say images lack
alt text; if hasNav is true, you may not say the site lacks navigation.
{_evidence_block(measured)}

{content_section}

## SCOPE — WHAT YOU CAN AND CANNOT JUDGE
This tool fetched HTML only. It did not render the page, load CSS, or take a screenshot.
Therefore you must NOT judge visual design, colour, typography, spacing, responsiveness,
animation, or "modern look". Those are not in evidence.

The structural score above covers navigation and heading structure. Accessibility and SEO
scores are already computed from the measured facts. Your distinctive job is the part code
cannot measure: DEVELOPER CAREER PRESENTATION.

## DEVELOPER CAREER PRESENTATION{"" if not spa else " — SKIP, CONTENT UNAVAILABLE"}
Judge, from the extracted text only:
  - clear developer positioning and professional identity (is it obvious what kind of
    engineer this is?)
  - project visibility: are projects present, named and described?
  - technology visibility: is the stack behind each project stated?
  - depth: is there case-study substance (problem, approach, outcome) or only titles?
  - clarity of the individual's technical contribution
  - presence of contact routes and professional links (GitHub, LinkedIn, email, live demos)
  - measurable achievements ONLY where the page actually states them — never infer impact

## TASK
Return JSON:
{{
  "summary": "<2-4 sentences, grounded in measured facts and extracted text>",
  "strengths": ["<evidence-backed, 0-6 items>"],
  "issues": ["<only issues the evidence positively shows, 0-6 items>"],
  "suggestions": [
    {{"issue": "...", "recommendation": "...", "reason": "...",
      "priority": "high|medium|low", "conditional": <bool>}}
  ],
  "careerScore": <0-100, or null if content could not be extracted>,
  "careerFindings": ["<specific observations about career presentation>"],
  "evidenceNotes": ["<what could not be determined and why>"]
}}

"issues" and "suggestions" may both be empty if the evidence shows no real problem.
Do not invent an issue to fill the list."""

    return await _ask_structured(prompt, PortfolioInsight, "portfolio analysis")
