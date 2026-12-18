"""AssistantMessage ORM model for persisted AI Financial Assistant chat history."""

import uuid
from typing import Any, Dict, Optional

from sqlalchemy import Boolean, ForeignKey, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class AssistantMessage(Base, TimestampMixin):
    """Persisted user/assistant conversation turn scoped strictly to user_id."""

    __tablename__ = "assistant_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user, assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    selected_month: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)
    llm_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    supporting_data_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True
    )
