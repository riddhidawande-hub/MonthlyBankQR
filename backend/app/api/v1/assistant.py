"""Protected AI Financial Assistant endpoints."""

from typing import Annotated, List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rate_limit import enforce_rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.assistant_budget import (
    AssistantAskRequest,
    AssistantAskResponse,
    AssistantHistoryItem,
)
from app.services.assistant_service import (
    answer_financial_question,
    get_assistant_history,
)

router = APIRouter(prefix="/assistant", tags=["AI Financial Assistant"])


@router.post("/ask", response_model=AssistantAskResponse)
def ask_assistant(
    payload: AssistantAskRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistantAskResponse:
    """Answer a financial question grounded strictly in authenticated user records."""
    enforce_rate_limit(
        "assistant_ask",
        str(current_user.id),
        max_requests=30,
        window_seconds=60,
    )
    res = answer_financial_question(
        db=db,
        user_id=current_user.id,
        question=payload.question,
        month_str=payload.month,
        allow_external_llm=payload.allow_external_llm,
    )
    return AssistantAskResponse(**res)


@router.get("/history", response_model=List[AssistantHistoryItem])
def assistant_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=30, ge=1, le=100),
) -> List[AssistantHistoryItem]:
    """Return persisted assistant conversation history for the authenticated user."""
    rows = get_assistant_history(db, current_user.id, limit=limit)
    return [AssistantHistoryItem.model_validate(r) for r in rows]
