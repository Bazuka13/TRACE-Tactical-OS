# traceplatform/models.py
"""Database schema (SQLAlchemy 2.0). Works on PostgreSQL (production) and SQLite (dev/tests).

The heavy per-frame data stays in the match store (parquet in object storage); the database
holds what is listed, searched and aggregated across matches.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey,
                        Integer, SmallInteger, String, Text, UniqueConstraint, Uuid)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

ROLES = ('owner', 'analyst', 'player', 'broadcaster')
MATCH_STATUS = ('pending', 'processing', 'ready', 'failed')
JOB_STATUS = ('queued', 'running', 'succeeded', 'failed')


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Organization(Base):
    __tablename__ = 'organizations'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = 'users'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(120), default='')
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)  # None: no password login
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuthSession(Base):
    """A signed-in session. Only the SHA-256 of the token is stored; the token itself lives in the client."""
    __tablename__ = 'auth_sessions'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_agent: Mapped[str] = mapped_column(String(255), default='')


class Membership(Base):
    __tablename__ = 'memberships'
    __table_args__ = (CheckConstraint("role IN ('owner','analyst','player','broadcaster')", name='ck_membership_role'),)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('organizations.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))


class DemoFile(Base):
    __tablename__ = 'demo_files'
    __table_args__ = (UniqueConstraint('org_id', 'sha256', name='uq_demo_org_sha'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('organizations.id', ondelete='CASCADE'), index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    original_name: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(512))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Match(Base):
    __tablename__ = 'matches'
    __table_args__ = (CheckConstraint("status IN ('pending','processing','ready','failed')", name='ck_match_status'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('organizations.id', ondelete='CASCADE'), index=True)
    demo_file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('demo_files.id', ondelete='CASCADE'), unique=True)
    status: Mapped[str] = mapped_column(String(20), default='pending', index=True)
    title: Mapped[str] = mapped_column(String(255), default='')
    map_name: Mapped[str | None] = mapped_column(String(64), index=True)
    team0_name: Mapped[str | None] = mapped_column(String(120))
    team1_name: Mapped[str | None] = mapped_column(String(120))
    score0: Mapped[int | None] = mapped_column(SmallInteger)
    score1: Mapped[int | None] = mapped_column(SmallInteger)
    n_rounds: Mapped[int | None] = mapped_column(SmallInteger)
    parser_version: Mapped[str | None] = mapped_column(String(20))
    validation_ok: Mapped[bool | None] = mapped_column(Boolean)
    validation: Mapped[dict | None] = mapped_column(JSON)
    meta: Mapped[dict | None] = mapped_column(JSON)
    store_prefix: Mapped[str | None] = mapped_column(String(512))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    demo_file: Mapped[DemoFile] = relationship()
    players: Mapped[list['MatchPlayer']] = relationship(cascade='all, delete-orphan', order_by='MatchPlayer.slot')
    rounds: Mapped[list['MatchRound']] = relationship(cascade='all, delete-orphan', order_by='MatchRound.round_num')


class Player(Base):
    __tablename__ = 'players'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    steamid: Mapped[int] = mapped_column(BigInteger, unique=True)
    name: Mapped[str] = mapped_column(String(120), default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MatchPlayer(Base):
    __tablename__ = 'match_players'
    match_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('matches.id', ondelete='CASCADE'), primary_key=True)
    slot: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('players.id', ondelete='CASCADE'), index=True)
    team_id: Mapped[int] = mapped_column(SmallInteger)
    name: Mapped[str] = mapped_column(String(120), default='')


class MatchRound(Base):
    __tablename__ = 'match_rounds'
    match_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('matches.id', ondelete='CASCADE'), primary_key=True)
    round_num: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    winner_team_id: Mapped[int] = mapped_column(SmallInteger)
    winner_side: Mapped[int] = mapped_column(SmallInteger)
    t_team_id: Mapped[int | None] = mapped_column(SmallInteger)
    reason: Mapped[str] = mapped_column(String(40), default='')
    plant_site: Mapped[str | None] = mapped_column(String(2))
    team0_score_before: Mapped[int] = mapped_column(SmallInteger, default=0)
    team1_score_before: Mapped[int] = mapped_column(SmallInteger, default=0)
    t_equip_value: Mapped[float | None] = mapped_column(Float)
    ct_equip_value: Mapped[float | None] = mapped_column(Float)


class Job(Base):
    __tablename__ = 'jobs'
    __table_args__ = (CheckConstraint("status IN ('queued','running','succeeded','failed')", name='ck_job_status'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20), default='queued', index=True)
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True)
    match_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('matches.id', ondelete='CASCADE'), nullable=True, index=True)
    payload: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
