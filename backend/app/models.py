from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class GameSession(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="waiting")  # waiting|running|finished|aborted
    config: Mapped[dict] = mapped_column(JSON)
    winner_slot: Mapped[int | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Participant(Base):
    """slot 0..2 is the player id (A, B, C). `kind` is server-side only, never sent to clients."""
    __tablename__ = "participants"
    __table_args__ = (UniqueConstraint("session_id", "slot"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    slot: Mapped[int]
    kind: Mapped[str] = mapped_column(String(8))  # human|ai
    token: Mapped[str | None] = mapped_column(String(64), unique=True, default=None)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))

    round: Mapped[int]
    slot: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Vote(Base):
    __tablename__ = "votes"
    __table_args__ = (UniqueConstraint("session_id", "round", "voter_slot"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    round: Mapped[int]
    voter_slot: Mapped[int]
    candidate_slot: Mapped[int]
