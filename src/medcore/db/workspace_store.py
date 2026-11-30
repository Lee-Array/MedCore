from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from medcore.core.auth import generate_session_token, hash_password, verify_password


class UserRecord(BaseModel):
    id: str
    email: str
    display_name: str
    role: str = "user"  # user | admin
    specialty: str = ""
    is_active: bool = True
    created_at: str
    last_login_at: str | None = None


class UserAdminSummary(UserRecord):
    conversation_count: int = 0
    memory_count: int = 0
    bookmark_count: int = 0


class MemoryRecord(BaseModel):
    id: str
    user_id: str
    category: str = "preference"  # specialty | preference | clinical_focus | fact
    content: str
    source: str = "explicit"  # explicit | auto | llm_auto
    scope: str = "user"  # user | team
    status: str = "active"  # active | superseded
    created_at: str
    updated_at: str


class ConversationSummary(BaseModel):
    id: str
    user_id: str
    title: str
    module: str = "literature_qa"
    created_at: str
    updated_at: str
    message_count: int = 0


class ChatMessageRecord(BaseModel):
    id: str
    conversation_id: str
    role: str  # user | assistant
    content: str
    plan: dict[str, Any] | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    verification: dict[str, Any] | None = None
    synthesis_mode: str | None = None
    trace: list[dict[str, Any]] = Field(default_factory=list)
    loaded_skills: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str


class ConversationDetail(BaseModel):
    conversation: ConversationSummary
    messages: list[ChatMessageRecord] = Field(default_factory=list)


class BookmarkRecord(BaseModel):
    user_id: str
    pmid: str
    note: str = ""
    tags: list[str] = Field(default_factory=list)
    saved_at: str


class ScheduledJobRecord(BaseModel):
    id: str
    user_id: str
    name: str
    job_type: str = "epub_radar"  # epub_radar | topic_digest
    topic: str
    interval_minutes: int = 1440  # default daily
    enabled: bool = True
    last_run_at: str | None = None
    next_run_at: str | None = None
    last_status: str | None = None
    created_at: str
    updated_at: str


class JobRunRecord(BaseModel):
    id: str
    job_id: str
    user_id: str
    status: str = "ok"  # ok | error
    summary: str = ""
    report_markdown: str = ""
    item_count: int = 0
    started_at: str
    finished_at: str


class WorkspaceStore:
    """
    Multi-tenant persistent storage for:
      - users & bearer sessions (ToC auth + admin management)
      - per-user conversations & multi-turn chat messages
      - per-user long-term memories
      - per-user saved literature bookmarks
    """

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id            TEXT PRIMARY KEY,
                    email         TEXT NOT NULL UNIQUE,
                    display_name  TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role          TEXT NOT NULL DEFAULT 'user',
                    specialty     TEXT NOT NULL DEFAULT '',
                    is_active     INTEGER NOT NULL DEFAULT 1,
                    created_at    TEXT NOT NULL,
                    last_login_at TEXT
                );

                CREATE TABLE IF NOT EXISTS user_sessions (
                    token       TEXT PRIMARY KEY,
                    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at  TEXT NOT NULL,
                    created_at  TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions (user_id);

                CREATE TABLE IF NOT EXISTS conversations (
                    id          TEXT PRIMARY KEY,
                    user_id     TEXT NOT NULL DEFAULT 'guest',
                    title       TEXT NOT NULL,
                    module      TEXT NOT NULL DEFAULT 'literature_qa',
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id                TEXT PRIMARY KEY,
                    conversation_id   TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    role              TEXT NOT NULL,
                    content           TEXT NOT NULL,
                    plan_json         TEXT,
                    citations_json    TEXT NOT NULL DEFAULT '[]',
                    verification_json TEXT,
                    synthesis_mode    TEXT,
                    created_at        TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conv
                    ON messages (conversation_id, created_at);

                CREATE TABLE IF NOT EXISTS user_memories (
                    id          TEXT PRIMARY KEY,
                    user_id     TEXT NOT NULL,
                    category    TEXT NOT NULL DEFAULT 'preference',
                    content     TEXT NOT NULL,
                    source      TEXT NOT NULL DEFAULT 'explicit',
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_memories_user
                    ON user_memories (user_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS user_bookmarks (
                    user_id    TEXT NOT NULL,
                    pmid       TEXT NOT NULL,
                    note       TEXT NOT NULL DEFAULT '',
                    tags_json  TEXT NOT NULL DEFAULT '[]',
                    saved_at   TEXT NOT NULL,
                    PRIMARY KEY (user_id, pmid)
                );

                CREATE TABLE IF NOT EXISTS scheduled_jobs (
                    id               TEXT PRIMARY KEY,
                    user_id          TEXT NOT NULL DEFAULT 'guest',
                    name             TEXT NOT NULL,
                    job_type         TEXT NOT NULL DEFAULT 'epub_radar',
                    topic            TEXT NOT NULL,
                    interval_minutes INTEGER NOT NULL DEFAULT 1440,
                    enabled          INTEGER NOT NULL DEFAULT 1,
                    last_run_at      TEXT,
                    next_run_at      TEXT,
                    last_status      TEXT,
                    created_at       TEXT NOT NULL,
                    updated_at       TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_user ON scheduled_jobs (user_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS job_runs (
                    id              TEXT PRIMARY KEY,
                    job_id          TEXT NOT NULL REFERENCES scheduled_jobs(id) ON DELETE CASCADE,
                    user_id         TEXT NOT NULL,
                    status          TEXT NOT NULL DEFAULT 'ok',
                    summary         TEXT NOT NULL DEFAULT '',
                    report_markdown TEXT NOT NULL DEFAULT '',
                    item_count      INTEGER NOT NULL DEFAULT 0,
                    started_at      TEXT NOT NULL,
                    finished_at     TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_job_runs_job ON job_runs (job_id, finished_at DESC);
                """
            )
            # Seamless migration from single-user schema if upgrading an existing DB
            conv_cols = {r["name"] for r in conn.execute("PRAGMA table_info(conversations)").fetchall()}
            if "user_id" not in conv_cols:
                conn.execute("ALTER TABLE conversations ADD COLUMN user_id TEXT NOT NULL DEFAULT 'guest'")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations (user_id, updated_at DESC)"
            )

            # Seamless migration for message trace & skills persistence
            msg_cols = {r["name"] for r in conn.execute("PRAGMA table_info(messages)").fetchall()}
            if "trace_json" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN trace_json TEXT NOT NULL DEFAULT '[]'")
            if "skills_json" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN skills_json TEXT NOT NULL DEFAULT '[]'")

            # Seamless migration for memory scope & status (conflict resolution)
            mem_cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_memories)").fetchall()}
            if "scope" not in mem_cols:
                conn.execute("ALTER TABLE user_memories ADD COLUMN scope TEXT NOT NULL DEFAULT 'user'")
            if "status" not in mem_cols:
                conn.execute("ALTER TABLE user_memories ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")

            # Migrate legacy saved_articles table if present
            legacy = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='saved_articles'"
            ).fetchone()
            if legacy:
                rows = conn.execute("SELECT pmid, note, tags_json, saved_at FROM saved_articles").fetchall()
                for r in rows:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO user_bookmarks (user_id, pmid, note, tags_json, saved_at)
                        VALUES ('guest', ?, ?, ?, ?)
                        """,
                        (r["pmid"], r["note"], r["tags_json"], r["saved_at"]),
                    )
                conn.execute("DROP TABLE saved_articles")

    @staticmethod
    def _now_iso() -> str:
        return dt.datetime.now(dt.timezone.utc).isoformat()

    # =========================================================================
    # Users & Sessions (ToC Multi-User Auth)
    # =========================================================================

    def register_user(
        self,
        email: str,
        password: str,
        display_name: str,
        specialty: str = "",
    ) -> tuple[UserRecord, str]:
        clean_email = email.strip().lower()
        if not clean_email or "@" not in clean_email:
            raise ValueError("请输入有效的邮箱地址")
        if len(password) < 6:
            raise ValueError("密码长度至少需要 6 位")

        now = self._now_iso()
        user_id = f"u_{uuid.uuid4().hex[:12]}"
        pw_hash = hash_password(password)

        with self._connect() as conn:
            existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
            if existing:
                raise ValueError("该邮箱已被注册")

            # First registered user automatically becomes admin for convenient ToC platform ops
            total_users = int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])
            role = "admin" if total_users == 0 else "user"

            conn.execute(
                """
                INSERT INTO users (id, email, display_name, password_hash, role, specialty, is_active, created_at, last_login_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (user_id, clean_email, display_name.strip() or clean_email.split("@")[0], pw_hash, role, specialty.strip(), now, now),
            )
            token = self._create_session_in_tx(conn, user_id)

        user = UserRecord(
            id=user_id,
            email=clean_email,
            display_name=display_name.strip() or clean_email.split("@")[0],
            role=role,
            specialty=specialty.strip(),
            is_active=True,
            created_at=now,
            last_login_at=now,
        )
        # Seed initial specialty memory if provided at registration
        if specialty.strip():
            self.add_memory(
                user_id=user_id,
                content=f"主攻临床科室/方向：{specialty.strip()}",
                category="specialty",
                source="explicit",
            )
        return user, token

    def authenticate_user(self, email: str, password: str) -> tuple[UserRecord, str] | None:
        clean_email = email.strip().lower()
        now = self._now_iso()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                return None
            if not bool(row["is_active"]):
                raise ValueError("该账号已被管理员禁用")
            conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, row["id"]))
            token = self._create_session_in_tx(conn, row["id"])
        user = self._row_to_user(row)
        user.last_login_at = now
        return user, token

    def _create_session_in_tx(self, conn: sqlite3.Connection, user_id: str, ttl_days: int = 30) -> str:
        token = generate_session_token()
        now = dt.datetime.now(dt.timezone.utc)
        expires = (now + dt.timedelta(days=ttl_days)).isoformat()
        conn.execute(
            "INSERT INTO user_sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (token, user_id, expires, now.isoformat()),
        )
        return token

    def get_user_by_token(self, token: str) -> UserRecord | None:
        if not token:
            return None
        now = self._now_iso()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.* FROM user_sessions AS s
                JOIN users AS u ON u.id = s.user_id
                WHERE s.token = ? AND s.expires_at > ? AND u.is_active = 1
                """,
                (token, now),
            ).fetchone()
        return self._row_to_user(row) if row else None

    def revoke_session(self, token: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
            return cur.rowcount > 0

    def update_user_profile(
        self,
        user_id: str,
        display_name: str | None = None,
        specialty: str | None = None,
    ) -> UserRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return None
            new_name = display_name.strip() if display_name is not None and display_name.strip() else row["display_name"]
            new_spec = specialty.strip() if specialty is not None else row["specialty"]
            conn.execute(
                "UPDATE users SET display_name = ?, specialty = ? WHERE id = ?",
                (new_name, new_spec, user_id),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row_to_user(updated)

    def list_users_admin(self) -> list[UserAdminSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT u.*,
                    (SELECT COUNT(*) FROM conversations c WHERE c.user_id = u.id) AS conv_cnt,
                    (SELECT COUNT(*) FROM user_memories m WHERE m.user_id = u.id) AS mem_cnt,
                    (SELECT COUNT(*) FROM user_bookmarks b WHERE b.user_id = u.id) AS bm_cnt
                FROM users AS u
                ORDER BY u.created_at DESC
                """
            ).fetchall()
        return [
            UserAdminSummary(
                **self._row_to_user(r).model_dump(),
                conversation_count=int(r["conv_cnt"]),
                memory_count=int(r["mem_cnt"]),
                bookmark_count=int(r["bm_cnt"]),
            )
            for r in rows
        ]

    def set_user_active(self, target_user_id: str, is_active: bool) -> UserRecord | None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET is_active = ? WHERE id = ?",
                (1 if is_active else 0, target_user_id),
            )
            if not is_active:
                conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (target_user_id,))
            row = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()
        return self._row_to_user(row) if row else None

    @staticmethod
    def _row_to_user(r: sqlite3.Row) -> UserRecord:
        return UserRecord(
            id=r["id"],
            email=r["email"],
            display_name=r["display_name"],
            role=r["role"],
            specialty=r["specialty"],
            is_active=bool(r["is_active"]),
            created_at=r["created_at"],
            last_login_at=r["last_login_at"],
        )

    # =========================================================================
    # Per-User Long-Term Memory
    # =========================================================================

    def add_memory(
        self,
        user_id: str,
        content: str,
        category: str = "preference",
        source: str = "explicit",
        scope: str = "user",
        supersede_same_category: bool = False,
    ) -> MemoryRecord:
        clean = content.strip()
        now = self._now_iso()
        with self._connect() as conn:
            # Deduplicate identical active memory for same user
            existing = conn.execute(
                "SELECT * FROM user_memories WHERE user_id = ? AND status = 'active' AND LOWER(content) = LOWER(?)",
                (user_id, clean),
            ).fetchone()
            if existing:
                conn.execute("UPDATE user_memories SET updated_at = ? WHERE id = ?", (now, existing["id"]))
                return MemoryRecord(
                    id=existing["id"],
                    user_id=existing["user_id"],
                    category=existing["category"],
                    content=existing["content"],
                    source=existing["source"],
                    scope=existing["scope"],
                    status=existing["status"],
                    created_at=existing["created_at"],
                    updated_at=now,
                )
            if supersede_same_category:
                conn.execute(
                    """
                    UPDATE user_memories
                    SET status = 'superseded', updated_at = ?
                    WHERE user_id = ? AND category = ? AND scope = ? AND status = 'active'
                    """,
                    (now, user_id, category, scope),
                )
            mem_id = f"mem_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO user_memories (id, user_id, category, content, source, scope, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (mem_id, user_id, category, clean, source, scope, now, now),
            )
        return MemoryRecord(
            id=mem_id,
            user_id=user_id,
            category=category,
            content=clean,
            source=source,
            scope=scope,
            status="active",
            created_at=now,
            updated_at=now,
        )

    def list_memories(
        self,
        user_id: str,
        limit: int = 50,
        include_superseded: bool = False,
    ) -> list[MemoryRecord]:
        with self._connect() as conn:
            if include_superseded:
                rows = conn.execute(
                    "SELECT * FROM user_memories WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM user_memories
                    WHERE (user_id = ? OR scope = 'team') AND status = 'active'
                    ORDER BY updated_at DESC LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
        return [
            MemoryRecord(
                id=r["id"],
                user_id=r["user_id"],
                category=r["category"],
                content=r["content"],
                source=r["source"],
                scope=r["scope"],
                status=r["status"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def delete_memory(self, user_id: str, memory_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM user_memories WHERE id = ? AND user_id = ?",
                (memory_id, user_id),
            )
            return cur.rowcount > 0

    # =========================================================================
    # Per-User Conversations & Multi-Turn Messages
    # =========================================================================

    def create_conversation(
        self,
        title: str,
        user_id: str = "guest",
        module: str = "literature_qa",
    ) -> ConversationSummary:
        conv_id = uuid.uuid4().hex[:12]
        now = self._now_iso()
        clean_title = title.strip()[:80] or "新建医学检索对话"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations (id, user_id, title, module, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (conv_id, user_id, clean_title, module, now, now),
            )
        return ConversationSummary(
            id=conv_id,
            user_id=user_id,
            title=clean_title,
            module=module,
            created_at=now,
            updated_at=now,
            message_count=0,
        )

    def list_conversations(self, user_id: str = "guest", limit: int = 50) -> list[ConversationSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(m.id) AS message_count
                FROM conversations AS c
                LEFT JOIN messages AS m ON m.conversation_id = c.id
                WHERE c.user_id = ?
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [
            ConversationSummary(
                id=r["id"],
                user_id=r["user_id"],
                title=r["title"],
                module=r["module"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                message_count=int(r["message_count"]),
            )
            for r in rows
        ]

    def get_conversation(self, conversation_id: str, user_id: str = "guest") -> ConversationDetail | None:
        with self._connect() as conn:
            c_row = conn.execute(
                "SELECT * FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, user_id),
            ).fetchone()
            if c_row is None:
                return None
            m_rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
                (conversation_id,),
            ).fetchall()

        messages = [
            ChatMessageRecord(
                id=r["id"],
                conversation_id=r["conversation_id"],
                role=r["role"],
                content=r["content"],
                plan=json.loads(r["plan_json"]) if r["plan_json"] else None,
                citations=json.loads(r["citations_json"]) if r["citations_json"] else [],
                verification=json.loads(r["verification_json"]) if r["verification_json"] else None,
                synthesis_mode=r["synthesis_mode"],
                trace=json.loads(r["trace_json"]) if r["trace_json"] else [],
                loaded_skills=json.loads(r["skills_json"]) if r["skills_json"] else [],
                created_at=r["created_at"],
            )
            for r in m_rows
        ]
        summary = ConversationSummary(
            id=c_row["id"],
            user_id=c_row["user_id"],
            title=c_row["title"],
            module=c_row["module"],
            created_at=c_row["created_at"],
            updated_at=c_row["updated_at"],
            message_count=len(messages),
        )
        return ConversationDetail(conversation=summary, messages=messages)

    def delete_conversation(self, conversation_id: str, user_id: str = "guest") -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, user_id),
            )
            return cur.rowcount > 0

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        plan: dict[str, Any] | None = None,
        citations: list[dict[str, Any]] | None = None,
        verification: dict[str, Any] | None = None,
        synthesis_mode: str | None = None,
        trace: list[dict[str, Any]] | None = None,
        loaded_skills: list[dict[str, Any]] | None = None,
    ) -> ChatMessageRecord:
        msg_id = uuid.uuid4().hex[:12]
        now = self._now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, role, content, plan_json,
                    citations_json, verification_json, synthesis_mode,
                    trace_json, skills_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    conversation_id,
                    role,
                    content,
                    json.dumps(plan, ensure_ascii=False) if plan is not None else None,
                    json.dumps(citations or [], ensure_ascii=False),
                    json.dumps(verification, ensure_ascii=False) if verification is not None else None,
                    synthesis_mode,
                    json.dumps(trace or [], ensure_ascii=False),
                    json.dumps(loaded_skills or [], ensure_ascii=False),
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        return ChatMessageRecord(
            id=msg_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            plan=plan,
            citations=citations or [],
            verification=verification,
            synthesis_mode=synthesis_mode,
            trace=trace or [],
            loaded_skills=loaded_skills or [],
            created_at=now,
        )

    # =========================================================================
    # Per-User Bookmarks (Personal Space)
    # =========================================================================

    def save_bookmark(
        self,
        pmid: str,
        user_id: str = "guest",
        note: str = "",
        tags: list[str] | None = None,
    ) -> BookmarkRecord:
        now = self._now_iso()
        tag_list = [t.strip() for t in (tags or []) if t.strip()]
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_bookmarks (user_id, pmid, note, tags_json, saved_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, pmid) DO UPDATE SET
                    note = excluded.note,
                    tags_json = excluded.tags_json,
                    saved_at = excluded.saved_at
                """,
                (user_id, pmid, note, json.dumps(tag_list, ensure_ascii=False), now),
            )
        return BookmarkRecord(user_id=user_id, pmid=pmid, note=note, tags=tag_list, saved_at=now)

    def remove_bookmark(self, pmid: str, user_id: str = "guest") -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM user_bookmarks WHERE user_id = ? AND pmid = ?",
                (user_id, pmid),
            )
            return cur.rowcount > 0

    def list_bookmarks(self, user_id: str = "guest") -> list[BookmarkRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM user_bookmarks WHERE user_id = ? ORDER BY saved_at DESC",
                (user_id,),
            ).fetchall()
        return [
            BookmarkRecord(
                user_id=r["user_id"],
                pmid=r["pmid"],
                note=r["note"],
                tags=json.loads(r["tags_json"]) if r["tags_json"] else [],
                saved_at=r["saved_at"],
            )
            for r in rows
        ]

    # =========================================================================
    # Scheduled & Async Automation Jobs (Phase 2)
    # =========================================================================

    @staticmethod
    def _row_to_job(r: sqlite3.Row) -> ScheduledJobRecord:
        return ScheduledJobRecord(
            id=r["id"],
            user_id=r["user_id"],
            name=r["name"],
            job_type=r["job_type"],
            topic=r["topic"],
            interval_minutes=int(r["interval_minutes"]),
            enabled=bool(r["enabled"]),
            last_run_at=r["last_run_at"],
            next_run_at=r["next_run_at"],
            last_status=r["last_status"],
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )

    def create_job(
        self,
        user_id: str,
        name: str,
        topic: str,
        job_type: str = "epub_radar",
        interval_minutes: int = 1440,
    ) -> ScheduledJobRecord:
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        now_dt = dt.datetime.now(dt.timezone.utc)
        now = now_dt.isoformat()
        next_run = (now_dt + dt.timedelta(minutes=max(5, interval_minutes))).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO scheduled_jobs (
                    id, user_id, name, job_type, topic, interval_minutes,
                    enabled, last_run_at, next_run_at, last_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, NULL, ?, NULL, ?, ?)
                """,
                (job_id, user_id, name.strip(), job_type, topic.strip(), max(5, interval_minutes), next_run, now, now),
            )
            row = conn.execute("SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_job(row)

    def list_jobs(self, user_id: str = "guest") -> list[ScheduledJobRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scheduled_jobs WHERE user_id = ? ORDER BY updated_at DESC",
                (user_id,),
            ).fetchall()
        return [self._row_to_job(r) for r in rows]

    def get_job(self, job_id: str, user_id: str | None = None) -> ScheduledJobRecord | None:
        with self._connect() as conn:
            if user_id is None:
                row = conn.execute("SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM scheduled_jobs WHERE id = ? AND user_id = ?",
                    (job_id, user_id),
                ).fetchone()
        return self._row_to_job(row) if row else None

    def set_job_enabled(self, job_id: str, user_id: str, enabled: bool) -> ScheduledJobRecord | None:
        now = self._now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE scheduled_jobs SET enabled = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (1 if enabled else 0, now, job_id, user_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_job(row)

    def delete_job(self, job_id: str, user_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM scheduled_jobs WHERE id = ? AND user_id = ?",
                (job_id, user_id),
            )
            return cur.rowcount > 0

    def list_due_jobs(self) -> list[ScheduledJobRecord]:
        now = self._now_iso()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM scheduled_jobs
                WHERE enabled = 1 AND (next_run_at IS NULL OR next_run_at <= ?)
                ORDER BY next_run_at ASC
                """,
                (now,),
            ).fetchall()
        return [self._row_to_job(r) for r in rows]

    def record_job_run(
        self,
        job_id: str,
        user_id: str,
        status: str,
        summary: str,
        report_markdown: str,
        item_count: int,
        started_at: str,
        interval_minutes: int,
    ) -> JobRunRecord:
        run_id = f"run_{uuid.uuid4().hex[:10]}"
        finished_dt = dt.datetime.now(dt.timezone.utc)
        finished_at = finished_dt.isoformat()
        next_run = (finished_dt + dt.timedelta(minutes=max(5, interval_minutes))).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO job_runs (
                    id, job_id, user_id, status, summary, report_markdown,
                    item_count, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, job_id, user_id, status, summary, report_markdown, item_count, started_at, finished_at),
            )
            conn.execute(
                """
                UPDATE scheduled_jobs
                SET last_run_at = ?, next_run_at = ?, last_status = ?, updated_at = ?
                WHERE id = ?
                """,
                (finished_at, next_run, status, finished_at, job_id),
            )
        return JobRunRecord(
            id=run_id,
            job_id=job_id,
            user_id=user_id,
            status=status,
            summary=summary,
            report_markdown=report_markdown,
            item_count=item_count,
            started_at=started_at,
            finished_at=finished_at,
        )

    def list_job_runs(self, job_id: str, user_id: str, limit: int = 20) -> list[JobRunRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM job_runs
                WHERE job_id = ? AND user_id = ?
                ORDER BY finished_at DESC LIMIT ?
                """,
                (job_id, user_id, limit),
            ).fetchall()
        return [
            JobRunRecord(
                id=r["id"],
                job_id=r["job_id"],
                user_id=r["user_id"],
                status=r["status"],
                summary=r["summary"],
                report_markdown=r["report_markdown"],
                item_count=int(r["item_count"]),
                started_at=r["started_at"],
                finished_at=r["finished_at"],
            )
            for r in rows
        ]
