"""
Pydantic schemas for LLM output and API responses.

Two jobs:

1. Reject structurally wrong model output so it can be repaired or surfaced as
   an error — never quietly reshaped into something that *looks* valid.
2. Constrain the interpretive fields the model is still allowed to own
   (prose, prioritised recommendations, rewrites), including hard limits on
   list length so nothing forces filler.

Scores that the code can measure are NOT accepted from the model at all; they
are computed in ``services.scoring`` and merged afterwards.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Priority = Literal["high", "medium", "low"]


class Recommendation(BaseModel):
    """Evidence -> analysis -> recommendation, in that order.

    ``issue`` must name what was actually observed. ``reason`` must explain why
    it matters. Either may be empty only when the model genuinely has nothing
    to add; the whole list may be empty when there is no meaningful issue.
    """

    model_config = ConfigDict(extra="ignore")

    issue: str = Field(default="", max_length=400)
    recommendation: str = Field(min_length=1, max_length=600)
    reason: str = Field(default="", max_length=400)
    priority: Priority = "medium"
    conditional: bool = Field(
        default=False,
        description="True when the advice depends on a fact not in evidence "
        "(e.g. 'if you have Docker experience, add it').",
    )


class RepoHighlight(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    impact: str = Field(default="", max_length=400)


class Rewrite(BaseModel):
    """A fact-preserving rewrite.

    ``before`` is verified against the source resume by the caller; anything
    that is not a verbatim substring is dropped rather than displayed.
    """

    model_config = ConfigDict(extra="ignore")

    section: str = Field(default="", max_length=80)
    before: str = Field(min_length=1, max_length=1200)
    after: str = Field(min_length=1, max_length=1200)


class KeywordSuggestion(BaseModel):
    """A term that could strengthen the resume.

    This is explicitly NOT "a skill the candidate lacks". ``conditional`` marks
    advice that only applies if the candidate actually has the experience.
    """

    model_config = ConfigDict(extra="ignore")

    term: str = Field(min_length=1, max_length=80)
    reason: str = Field(default="", max_length=300)
    conditional: bool = True


class SkillToLearn(BaseModel):
    """Kept strictly separate from resume keywords. Only ever populated when a
    target role or job description was supplied."""

    model_config = ConfigDict(extra="ignore")

    skill: str = Field(min_length=1, max_length=80)
    reason: str = Field(default="", max_length=300)


def _optional_score(value: Any) -> int | None:
    """Accept an int, or None/'unknown'/'' meaning 'not determinable'."""
    if value is None:
        return None
    if isinstance(value, str):
        if value.strip().lower() in {"", "null", "none", "unknown", "n/a", "na"}:
            return None
        try:
            value = float(value)
        except ValueError:
            return None
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return None


# ── What we ask the model for ─────────────────────────────────────────────


class GitHubInsight(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=1200)
    strengths: list[str] = Field(default_factory=list, max_length=6)
    suggestions: list[Recommendation] = Field(default_factory=list, max_length=6)
    topRepos: list[RepoHighlight] = Field(default_factory=list, max_length=6)
    evidenceNotes: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("strengths", "evidenceNotes", mode="before")
    @classmethod
    def _clean_strings(cls, v: Any) -> list[str]:
        return _clean_string_list(v)


class ResumeInsight(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=1200)
    strengths: list[str] = Field(default_factory=list, max_length=6)
    improvements: list[Recommendation] = Field(default_factory=list, max_length=6)
    rewrites: list[Rewrite] = Field(default_factory=list, max_length=5)
    keywordSuggestions: list[KeywordSuggestion] = Field(default_factory=list, max_length=8)
    skillsToConsiderLearning: list[SkillToLearn] = Field(default_factory=list, max_length=6)
    # Interpretive scores the code cannot measure. Nullable on purpose.
    technicalScore: int | None = None
    grammarScore: int | None = None
    evidenceNotes: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("technicalScore", "grammarScore", mode="before")
    @classmethod
    def _scores(cls, v: Any) -> int | None:
        return _optional_score(v)

    @field_validator("strengths", "evidenceNotes", mode="before")
    @classmethod
    def _clean_strings(cls, v: Any) -> list[str]:
        return _clean_string_list(v)


class JDTerms(BaseModel):
    """Terms extracted *from the job description only*. Grounded extraction —
    the model may not add technologies the JD does not mention."""

    model_config = ConfigDict(extra="ignore")

    terms: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("terms", mode="before")
    @classmethod
    def _clean_strings(cls, v: Any) -> list[str]:
        return _clean_string_list(v)


class PortfolioInsight(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=1200)
    strengths: list[str] = Field(default_factory=list, max_length=6)
    issues: list[str] = Field(default_factory=list, max_length=6)
    suggestions: list[Recommendation] = Field(default_factory=list, max_length=6)
    # Developer-career presentation, kept separate from web/technical quality.
    careerScore: int | None = None
    careerFindings: list[str] = Field(default_factory=list, max_length=6)
    evidenceNotes: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("careerScore", mode="before")
    @classmethod
    def _score(cls, v: Any) -> int | None:
        return _optional_score(v)

    @field_validator("strengths", "issues", "careerFindings", "evidenceNotes", mode="before")
    @classmethod
    def _clean_strings(cls, v: Any) -> list[str]:
        return _clean_string_list(v)


def _clean_string_list(v: Any) -> list[str]:
    """Tolerate a bare string or None where a list was requested; drop blanks.

    This is shape-tolerance, not content-invention: nothing is added.
    """
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    out: list[str] = []
    for item in v:
        if isinstance(item, str) and item.strip():
            out.append(item.strip()[:600])
        elif isinstance(item, dict):
            # Some models emit [{"text": "..."}] — take the first string value.
            for candidate in item.values():
                if isinstance(candidate, str) and candidate.strip():
                    out.append(candidate.strip()[:600])
                    break
    return out


# ── Request bodies ────────────────────────────────────────────────────────


class GitHubRequest(BaseModel):
    username: str


class PortfolioRequest(BaseModel):
    url: str
