"""Exposes scoring configuration so the frontend cannot drift from the backend.

``services.scoring`` is the single source of truth for module weights; the PDF
generator imports it directly and the dashboard fetches it from here.
"""

from fastapi import APIRouter

from services import scoring

router = APIRouter()


@router.get("/config/scoring")
def scoring_config():
    return {
        "weights": scoring.MODULE_WEIGHTS,
        "labels": [{"minScore": t, "label": l} for t, l in scoring.CAREER_LABELS],
    }
