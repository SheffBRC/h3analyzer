"""Accounts and the personal cabinet: configuration and storage (users + saved matches).

Everything is optional: without ``GOOGLE_CLIENT_ID``, ``SESSION_SECRET`` and a database the site works exactly as
before. Storage is SQLAlchemy: Postgres in production (``DATABASE_URL``), a local SQLite file when the server runs
on the user's own machine. A matches' analysis is stored as an ``.h3a`` blob (see h3a.py), a few dozen KB each.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, Text, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


@dataclass(frozen=True)
class AccountsConfig:
    client_id: str = ""  # Google OAuth client id (public)
    session_secret: str = ""  # signs the session cookie
    database_url: str = ""
    max_matches: int = 30  # per user
    max_bytes: int = 30 * 1024 * 1024  # per user, packed
    allowed_emails: frozenset[str] = field(default_factory=frozenset)  # empty = everybody with a Google account
    secure_cookie: bool = True

    @property
    def enabled(self) -> bool:
        return bool(self.client_id and self.session_secret and self.database_url)

    @classmethod
    def from_env(cls) -> "AccountsConfig":
        local = os.environ.get("H3_ALLOW_LOCAL_PATH") == "1"  # the server runs on the user's own machine
        url = os.environ.get("DATABASE_URL", "")
        if not url and local:
            path = Path(os.environ.get("H3_ACCOUNTS_DB", Path.home() / ".h3analyzer" / "accounts.db"))
            path.parent.mkdir(parents=True, exist_ok=True)
            url = f"sqlite:///{path}"
        emails = frozenset(e.strip().lower() for e in os.environ.get("ALLOWED_EMAILS", "").split(",") if e.strip())
        return cls(
            client_id=os.environ.get("GOOGLE_CLIENT_ID", "").strip(), session_secret=os.environ.get("SESSION_SECRET", "").strip(),
            database_url=url, max_matches=int(os.environ.get("MAX_MATCHES_PER_USER", 30)),
            max_bytes=int(os.environ.get("MAX_BYTES_PER_USER", 30 * 1024 * 1024)), allowed_emails=emails, secure_cookie=not local,
        )


def normalize_url(url: str) -> str:
    """Hosted Postgres URLs come as postgres:// or postgresql://; SQLAlchemy needs the psycopg driver name."""
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sub: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # Google account id
    email: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255), default="")
    picture: Mapped[str] = mapped_column(String(512), default="")
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    meta: Mapped[str] = mapped_column(Text)  # JSON copy of the .h3a metadata, for the list view
    size: Mapped[int] = mapped_column(Integer)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    blob: Mapped[bytes] = mapped_column(LargeBinary)


class QuotaError(Exception):
    pass


class Store:
    def __init__(self, cfg: AccountsConfig):
        self.cfg = cfg
        url = normalize_url(cfg.database_url)
        args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        self.engine = create_engine(url, pool_pre_ping=True, connect_args=args)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self._lock = threading.Lock()
        Base.metadata.create_all(self.engine)

    # -- users ------------------------------------------------------------------------------------
    def upsert_user(self, sub: str, email: str, name: str, picture: str) -> User:
        with self.sessions.begin() as s:
            u = s.scalar(select(User).where(User.sub == sub))
            if u is None:
                u = User(sub=sub, email=email[:255], name=name[:255], picture=picture[:512])
                s.add(u)
            else:
                u.email, u.name, u.picture = email[:255], name[:255], picture[:512]
            s.flush()
            return u

    def get_user(self, uid: int) -> User | None:
        with self.sessions() as s:
            return s.get(User, uid)

    # -- matches ----------------------------------------------------------------------------------
    def usage(self, uid: int) -> tuple[int, int]:
        with self.sessions() as s:
            n, total = s.execute(select(func.count(Match.id), func.coalesce(func.sum(Match.size), 0)).where(Match.user_id == uid)).one()
            return int(n), int(total)

    def add_match(self, uid: int, title: str, meta: dict, blob: bytes) -> int:
        with self._lock:  # keeps the quota check and the insert together for one process
            n, total = self.usage(uid)
            if n >= self.cfg.max_matches:
                raise QuotaError(f"достигнут лимит: {self.cfg.max_matches} партий в кабинете")
            if total + len(blob) > self.cfg.max_bytes:
                raise QuotaError("кабинет переполнен: удалите старые партии")
            with self.sessions.begin() as s:
                m = Match(user_id=uid, title=title[:120], meta=json.dumps(meta, ensure_ascii=False), size=len(blob), blob=blob)
                s.add(m)
                s.flush()
                return m.id

    def list_matches(self, uid: int) -> list[dict]:
        with self.sessions() as s:
            rows = s.execute(select(Match.id, Match.title, Match.meta, Match.size, Match.created).where(Match.user_id == uid)
                             .order_by(Match.created.desc(), Match.id.desc())).all()
        out = []
        for id_, title, meta, size, created in rows:
            m = json.loads(meta)
            out.append({"id": id_, "title": title, "size": size, "created": created.isoformat(), "map": m.get("map"),
                        "players": m.get("players"), "days": m.get("days"), "files": m.get("files"), "version": m.get("version")})
        return out

    def get_blob(self, uid: int, mid: int) -> tuple[str, bytes] | None:
        with self.sessions() as s:
            m = s.scalar(select(Match).where(Match.id == mid, Match.user_id == uid))
            return (m.title, m.blob) if m else None

    def replace(self, uid: int, mid: int, meta: dict, blob: bytes) -> bool:
        with self._lock:
            n, total = self.usage(uid)
            with self.sessions.begin() as s:
                m = s.scalar(select(Match).where(Match.id == mid, Match.user_id == uid))
                if not m:
                    return False
                if total - m.size + len(blob) > self.cfg.max_bytes:
                    raise QuotaError("кабинет переполнен: удалите старые партии")
                m.meta, m.size, m.blob = json.dumps(meta, ensure_ascii=False), len(blob), blob
                return True

    def rename(self, uid: int, mid: int, title: str) -> bool:
        with self.sessions.begin() as s:
            m = s.scalar(select(Match).where(Match.id == mid, Match.user_id == uid))
            if not m:
                return False
            m.title = title[:120]
            return True

    def delete(self, uid: int, mid: int) -> bool:
        with self.sessions.begin() as s:
            m = s.scalar(select(Match).where(Match.id == mid, Match.user_id == uid))
            if not m:
                return False
            s.delete(m)
            return True
