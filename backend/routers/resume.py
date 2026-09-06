from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from services import scoring
from services.ai import (
    AIResponseError,
    analyze_resume,
    extract_jd_terms,
    verify_rewrites,
)
from services.resume_parser import parse_resume, prepare_for_analysis

router = APIRouter()

ALLOWED_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

ALL_SECTIONS = ["summary", "experience", "education", "skills", "projects", "certifications"]


@router.post("/resume")
async def analyze_resume_endpoint(
    file: UploadFile = File(...),
    targetRole: str | None = Form(default=None),
    jobDescription: str | None = Form(default=None),
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are supported")

    file_bytes = await file.read()

    try:
        parsed = parse_resume(file_bytes, file.content_type)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Could not parse file: {e}")

    if len(parsed["text"].strip()) < 50:
        raise HTTPException(status_code=422, detail="File appears to be empty or unreadable")

    target_role = (targetRole or "").strip() or None
    job_description = (jobDescription or "").strip() or None
    has_target = bool(target_role or job_description)

    notes: list[str] = []

    # ── Deterministic keyword matching ───────────────────────────────────
    # The model extracts terms FROM the job description; code decides which of
    # them are actually absent from the resume.
    present_terms: list[str] = []
    missing_terms: list[str] = []
    if job_description:
        try:
            jd_terms = await extract_jd_terms(job_description)
            present_terms, missing_terms = scoring.match_keywords(jd_terms, parsed["text"])
        except AIResponseError as e:
            notes.append(f"Job description terms could not be extracted: {e}")
        except Exception as e:
            notes.append(f"Job description terms could not be extracted: {e}")

    jd_coverage = scoring.score_resume_jd_coverage(present_terms, missing_terms)

    # ── Deterministic scores ─────────────────────────────────────────────
    det = scoring.resume_scores(parsed, jd_coverage)

    analysis_text, truncation_note = prepare_for_analysis(parsed["text"])
    if truncation_note:
        notes.append(truncation_note)

    try:
        insight = await analyze_resume(
            {**parsed, "text": analysis_text},
            det,
            target_role,
            job_description,
            missing_terms,
            present_terms,
        )
    except AIResponseError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI analysis failed: {e}")

    # ── Post-processing guards ───────────────────────────────────────────
    rewrites, rewrite_notes = verify_rewrites(insight.rewrites, parsed["text"])
    notes.extend(rewrite_notes)

    resume_lower = parsed["text"].lower()

    # A term the resume already contains is not a gap. Drop the contradiction.
    keyword_suggestions = [
        k.model_dump()
        for k in insight.keywordSuggestions
        if k.term.lower() not in resume_lower
    ]

    # Without a target role or job description there is no standard to be
    # missing against, so this list is not allowed to exist.
    if has_target:
        skills_to_learn = [s.model_dump() for s in insight.skillsToConsiderLearning]
    else:
        skills_to_learn = []
        if insight.skillsToConsiderLearning:
            notes.append(
                "Suggested skills to learn were withheld because no target role or job "
                "description was provided — there is no basis for calling a skill missing."
            )

    if not has_target:
        # Advice that cannot be verified must be phrased conditionally.
        for suggestion in keyword_suggestions:
            suggestion["conditional"] = True

    overall = scoring.resume_overall(
        det["atsScore"], det["readabilityScore"], insight.technicalScore, jd_coverage
    )

    detected = sorted(parsed["sections"].keys())
    return {
        "overallScore": overall,
        "atsScore": det["atsScore"],
        "atsScoreLabel": "ATS Content / Parseability",
        "readabilityScore": det["readabilityScore"],
        "technicalScore": insight.technicalScore,
        "grammarScore": insight.grammarScore,
        "jdCoverageScore": jd_coverage,
        "summary": insight.summary,
        "strengths": insight.strengths,
        "improvements": [i.model_dump() for i in insight.improvements],
        "rewrites": rewrites,
        # Only ever populated from job-description terms verified absent in code.
        "missingKeywords": missing_terms,
        "keywordSuggestions": keyword_suggestions,
        "skillsToConsiderLearning": skills_to_learn,
        "evidenceNotes": notes + list(insight.evidenceNotes),
        "detectedSections": detected,
        "notDetectedSections": [s for s in ALL_SECTIONS if s not in detected],
        "targetRole": target_role,
        "hasJobDescription": bool(job_description),
        "filename": file.filename,
    }
