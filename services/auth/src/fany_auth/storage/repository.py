"""Auth store backends (AGENTS_15 §2.2).

:class:`InMemoryAuthStore` is hermetic: thread-safe, seeds a default org +
admin + analyst so the auth service is fully functional without a live
postgres (mirrors the AGENTS_14 hermetic-by-default posture). The admin
password is seeded to a documented dev value so ``POST /auth/login`` works
out of the box (the BFF + admin service already trust this principal).

:class:`PostgresAuthStore` is production; constructed lazily from
``AUTH_DATABASE_URL`` so the service boots without the container (the API
falls back to the in-memory store in dev). Schema lives in
``infra/init/auth_schema.sql``.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from fany_config import new_id

from fany_auth.models.mfa import UserMfa
from fany_auth.models.sso import (
    AttributeMapping,
    SsoConfiguration,
    SsoProviderType,
)
from fany_auth.models.user import User, UserCreate, UserUpdate
from fany_auth.services.backup_codes_service import (
    verify_backup_code,
)
from fany_auth.services.password_service import PasswordService

log = logging.getLogger("fany_auth.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _now_plus(hours: int) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


#: Default org + users seeded so the hermetic auth service is usable
#: immediately. These ids mirror the AGENTS_14 admin store seeds so the BFF,
#: admin, and auth services agree on the same principal ids in dev.
SEED_ORG_ID = "01HK153X000000000000000009"  # mirrors AGENTS_14 admin store
SEED_ADMIN_USER_ID = "01HK153X000000000000000008"  # mirrors AGENTS_14 admin user
SEED_ADMIN_EMAIL = "admin@fany.example"
SEED_ADMIN_PASSWORD = "fany-admin-dev-password"  # dev only; override in prod
SEED_ANALYST_USER_ID = "01HK153X000000000000000010"
SEED_ANALYST_EMAIL = "analyst@fany.example"
SEED_ANALYST_PASSWORD = "fany-analyst-dev-password"  # dev only


class InMemoryAuthStore:
    """Process-local auth store for tests + dev.

    Thread-safe so the HTTP API + any background worker can write concurrently.
    Seeds a default org + admin + analyst so ``POST /auth/login`` works out of
    the box (the BFF + admin service already trust these principal ids).
    """

    def __init__(self, *, password_service: PasswordService | None = None) -> None:
        self._lock = threading.RLock()
        self._users: dict[str, User] = {}
        self._users_by_email: dict[str, str] = {}
        self._users_by_provider: dict[tuple[str, str], str] = {}
        self._password_resets: dict[str, dict[str, Any]] = {}
        self._email_verifications: dict[str, dict[str, Any]] = {}  # S5
        self._password_service = password_service or PasswordService()
        # AGENTS_16 §2.2: MFA + SSO persistence (additive over AGENTS_15).
        self._mfa: dict[str, UserMfa] = {}
        self._sso: dict[str, SsoConfiguration] = {}
        self._sso_by_org: dict[str, list[str]] = {}
        self._seed()

    def _seed(self) -> None:
        now = _now()
        admin_hash = self._password_service.hash(SEED_ADMIN_PASSWORD)
        analyst_hash = self._password_service.hash(SEED_ANALYST_PASSWORD)
        self._users[SEED_ADMIN_USER_ID] = User(
            id=SEED_ADMIN_USER_ID,
            email=SEED_ADMIN_EMAIL,
            name="Fany Admin",
            password_hash=admin_hash,
            role="admin",
            organization_id=SEED_ORG_ID,
            organization_name="Fany",
            auth_provider="email",
            status="active",
            last_login_at=None,
            created_at=now,
        )
        self._users_by_email[SEED_ADMIN_EMAIL] = SEED_ADMIN_USER_ID
        self._users[SEED_ANALYST_USER_ID] = User(
            id=SEED_ANALYST_USER_ID,
            email=SEED_ANALYST_EMAIL,
            name="Fany Analyst",
            password_hash=analyst_hash,
            role="analyst",
            organization_id=SEED_ORG_ID,
            organization_name="Fany",
            auth_provider="email",
            status="active",
            last_login_at=None,
            created_at=now,
        )
        self._users_by_email[SEED_ANALYST_EMAIL] = SEED_ANALYST_USER_ID

    # --------------------------------------------------------------- users

    def get_user(self, user_id: str) -> User | None:
        with self._lock:
            return self._users.get(user_id)

    def get_user_by_email(self, email: str) -> User | None:
        with self._lock:
            uid = self._users_by_email.get(email.lower())
            if uid is None:
                return None
            return self._users.get(uid)

    def get_user_by_provider(self, *, provider: str, provider_id: str) -> User | None:
        with self._lock:
            uid = self._users_by_provider.get((provider, provider_id))
            if uid is None:
                return None
            return self._users.get(uid)

    def create_user(self, payload: UserCreate) -> User:
        with self._lock:
            email = str(payload.email).lower()
            if email in self._users_by_email:
                raise ValueError(f"user {email!r} already exists")
            password_hash = (
                self._password_service.hash(payload.password)
                if payload.auth_provider == "email" and payload.password
                else None
            )
            user = User(
                id=new_id(),
                email=payload.email,
                name=payload.name,
                password_hash=password_hash,
                role=payload.role,
                organization_id=payload.organization_id,
                organization_name="Fany" if payload.organization_id else None,
                auth_provider=payload.auth_provider,
                provider_id=payload.provider_id,
                avatar_url=payload.avatar_url,
                status="active" if payload.auth_provider != "email" else "pending",
                last_login_at=None,
                created_at=_now(),
            )
            self._users[user.id] = user
            self._users_by_email[email] = user.id
            if payload.auth_provider != "email" and payload.provider_id:
                self._users_by_provider[(payload.auth_provider, payload.provider_id)] = user.id
            return user

    def update_user(self, user_id: str, patch: UserUpdate) -> User:
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                raise KeyError(f"user {user_id!r} not found")
            updated = user.model_copy(update=patch.model_dump(exclude_unset=True))
            self._users[user_id] = updated
            return updated

    def set_password_hash(self, user_id: str, password_hash: str) -> User:
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                raise KeyError(f"user {user_id!r} not found")
            # Setting a password activates a pending email user (§2.2).
            status = "active" if user.status == "pending" else user.status
            updated = user.model_copy(update={"password_hash": password_hash, "status": status})
            self._users[user_id] = updated
            return updated

    # ------------------------------------------------------- password resets

    def create_password_reset(self, *, user_id: str, token_hash: str, expires_at: str) -> str:
        with self._lock:
            reset_id = new_id()
            self._password_resets[token_hash] = {
                "id": reset_id,
                "user_id": user_id,
                "token_hash": token_hash,
                "expires_at": expires_at,
                "used_at": None,
                "created_at": _now(),
            }
            return reset_id

    def consume_password_reset(self, token_hash: str) -> str | None:
        with self._lock:
            row = self._password_resets.get(token_hash)
            if row is None:
                return None
            if row["used_at"] is not None:
                return None
            now = _now()
            if row["expires_at"] < now:
                return None
            row["used_at"] = now
            return str(row["user_id"])

    # ------------------------------------------------- email verification (S5)

    def create_email_verification(self, *, user_id: str, token_hash: str, expires_at: str) -> str:
        with self._lock:
            vid = new_id()
            self._email_verifications[token_hash] = {
                "id": vid,
                "user_id": user_id,
                "expires_at": expires_at,
                "used_at": None,
                "created_at": _now(),
            }
            return vid

    def consume_email_verification(self, token_hash: str) -> str | None:
        with self._lock:
            row = self._email_verifications.get(token_hash)
            if row is None:
                return None
            if row["used_at"] is not None:
                return None
            now = _now()
            if row["expires_at"] < now:
                return None
            row["used_at"] = now
            return str(row["user_id"])

    # --------------------------------------------------------------- MFA (AGENTS_16 §2.2)

    def get_mfa(self, user_id: str) -> UserMfa | None:
        with self._lock:
            return self._mfa.get(user_id)

    def upsert_mfa(self, mfa: UserMfa) -> UserMfa:
        with self._lock:
            self._mfa[mfa.user_id] = mfa
            return mfa

    def delete_mfa(self, user_id: str) -> bool:
        with self._lock:
            return self._mfa.pop(user_id, None) is not None

    def consume_backup_code(self, user_id: str, code: str) -> bool:
        with self._lock:
            mfa = self._mfa.get(user_id)
            if mfa is None:
                return False
            for idx, hashed in enumerate(mfa.backup_codes):
                if verify_backup_code(code, hashed):
                    del mfa.backup_codes[idx]
                    self._mfa[user_id] = mfa
                    return True
            return False

    # --------------------------------------------------------------- SSO (AGENTS_16 §2.2)

    def get_sso_configuration(self, configuration_id: str) -> SsoConfiguration | None:
        with self._lock:
            return self._sso.get(configuration_id)

    def list_sso_configurations(self, *, organization_id: str) -> list[SsoConfiguration]:
        with self._lock:
            ids = self._sso_by_org.get(organization_id, [])
            return [self._sso[i] for i in ids if i in self._sso]

    def list_all_sso_configurations(self) -> list[SsoConfiguration]:
        with self._lock:
            return list(self._sso.values())

    def create_sso_configuration(
        self,
        *,
        organization_id: str,
        provider_type: SsoProviderType,
        name: str,
        config_encrypted: str,
        attribute_mapping: AttributeMapping,
        enabled: bool,
    ) -> SsoConfiguration:
        with self._lock:
            from fany_config import new_id

            now = _now()
            row = SsoConfiguration(
                id=new_id(),
                organization_id=organization_id,
                provider_type=provider_type,
                name=name,
                config_encrypted=config_encrypted,
                attribute_mapping=attribute_mapping,
                enabled=enabled,
                created_at=now,
                updated_at=now,
            )
            self._sso[row.id] = row
            self._sso_by_org.setdefault(organization_id, []).append(row.id)
            return row

    def update_sso_configuration(
        self,
        configuration_id: str,
        *,
        provider_type: SsoProviderType | None,
        name: str | None,
        config_encrypted: str | None,
        attribute_mapping: AttributeMapping | None,
        enabled: bool | None,
    ) -> SsoConfiguration:
        with self._lock:
            row = self._sso.get(configuration_id)
            if row is None:
                raise KeyError(f"sso configuration {configuration_id!r} not found")
            update: dict[str, object] = {"updated_at": _now()}
            if provider_type is not None:
                update["provider_type"] = provider_type
            if name is not None:
                update["name"] = name
            if config_encrypted is not None:
                update["config_encrypted"] = config_encrypted
            if attribute_mapping is not None:
                update["attribute_mapping"] = attribute_mapping
            if enabled is not None:
                update["enabled"] = enabled
            updated = row.model_copy(update=update)
            self._sso[configuration_id] = updated
            return updated

    def delete_sso_configuration(self, configuration_id: str) -> bool:
        with self._lock:
            row = self._sso.pop(configuration_id, None)
            if row is None:
                return False
            ids = self._sso_by_org.get(str(row.organization_id), [])
            if configuration_id in ids:
                ids.remove(configuration_id)
            return True

    # --------------------------------------------------------------- lifecycle

    def close(self) -> None:
        with self._lock:
            self._users.clear()
            self._users_by_email.clear()
            self._users_by_provider.clear()
            self._password_resets.clear()
            self._email_verifications.clear()
            self._mfa.clear()
            self._sso.clear()
            self._sso_by_org.clear()


class PostgresAuthStore:  # pragma: no cover - integration only
    """Production auth store backed by postgres (AGENTS_15 §2.2).

    Constructed lazily from ``AUTH_DATABASE_URL`` so the service boots without
    a live postgres (the API falls back to the in-memory store in dev).
    Schema lives in ``infra/init/auth_schema.sql``.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def _row_to_user(self, row: Any) -> User:
        def _iso(v: Any) -> str | None:
            if v is None:
                return None
            return v.isoformat() if hasattr(v, "isoformat") else str(v)

        return User(
            id=row[0],
            email=row[1],
            name=row[2],
            password_hash=row[3],
            role=row[4],
            organization_id=row[5],
            organization_name=row[6],
            auth_provider=row[7],
            provider_id=row[8],
            avatar_url=row[9],
            status=row[10],
            last_login_at=_iso(row[11]),
            created_at=_iso(row[12]) or _now(),
        )

    def get_user(self, user_id: str) -> User | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, email, name, password_hash, role, organization_id,
                          organization_name, auth_provider, provider_id, avatar_url,
                          status, last_login_at, created_at
                   FROM users WHERE id = %s""",
                (user_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return self._row_to_user(row)

    def get_user_by_email(self, email: str) -> User | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, email, name, password_hash, role, organization_id,
                          organization_name, auth_provider, provider_id, avatar_url,
                          status, last_login_at, created_at
                   FROM users WHERE email = %s""",
                (email,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return self._row_to_user(row)

    def get_user_by_provider(self, *, provider: str, provider_id: str) -> User | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, email, name, password_hash, role, organization_id,
                          organization_name, auth_provider, provider_id, avatar_url,
                          status, last_login_at, created_at
                   FROM users WHERE auth_provider = %s AND provider_id = %s""",
                (provider, provider_id),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return self._row_to_user(row)

    def create_user(self, payload: UserCreate) -> User:
        conn = self._connect()
        uid = new_id()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO users (id, email, name, password_hash, role,
                       organization_id, auth_provider, provider_id, avatar_url, status)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    uid,
                    payload.email,
                    payload.name,
                    None,  # password hash set separately via set_password_hash
                    payload.role,
                    payload.organization_id,
                    payload.auth_provider,
                    payload.provider_id,
                    payload.avatar_url,
                    "active" if payload.auth_provider != "email" else "pending",
                ),
            )
        conn.commit()
        result = self.get_user(uid)
        assert result is not None
        if payload.auth_provider == "email" and payload.password:
            return self.set_password_hash(uid, PasswordService().hash(payload.password))
        return result

    def update_user(self, user_id: str, patch: UserUpdate) -> User:
        conn = self._connect()
        fields: list[str] = []
        values: list[Any] = []
        data = patch.model_dump(exclude_unset=True)
        for col in ("name", "role", "status", "organization_id", "last_login_at"):
            if col in data:
                fields.append(f"{col} = %s")
                values.append(data[col])
        if fields:
            values.append(user_id)
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE users SET {', '.join(fields)} WHERE id = %s",
                    tuple(values),
                )
            conn.commit()
        result = self.get_user(user_id)
        assert result is not None
        return result

    def set_password_hash(self, user_id: str, password_hash: str) -> User:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE users SET password_hash = %s,
                       status = CASE WHEN status = 'pending' THEN 'active' ELSE status END
                   WHERE id = %s""",
                (password_hash, user_id),
            )
        conn.commit()
        result = self.get_user(user_id)
        assert result is not None
        return result

    def create_password_reset(self, *, user_id: str, token_hash: str, expires_at: str) -> str:
        conn = self._connect()
        reset_id = new_id()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO password_resets (id, user_id, token_hash, expires_at)
                   VALUES (%s, %s, %s, %s)""",
                (reset_id, user_id, token_hash, expires_at),
            )
        conn.commit()
        return reset_id

    def consume_password_reset(self, token_hash: str) -> str | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, user_id, expires_at, used_at FROM password_resets
                   WHERE token_hash = %s""",
                (token_hash,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            if row[3] is not None:
                return None
            now = datetime.now(UTC)
            exp = row[2]
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=UTC)
            if exp < now:
                return None
            cur.execute(
                "UPDATE password_resets SET used_at = NOW() WHERE id = %s",
                (row[0],),
            )
            conn.commit()
            return str(row[1])

    # ----------------------------------------------------------- MFA (AGENTS_16 §2.2)

    def get_mfa(self, user_id: str) -> UserMfa | None:
        import json

        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, mfa_enabled, mfa_secret_encrypted, backup_codes, "
                "verified_at, created_at FROM user_mfa WHERE user_id = %s",
                (user_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return UserMfa(
            user_id=str(row[0]),
            mfa_enabled=bool(row[1]),
            mfa_secret_encrypted=row[2],
            backup_codes=json.loads(row[3]) if row[3] else [],
            verified_at=str(row[4]) if row[4] else None,
            created_at=str(row[5]),
        )

    def upsert_mfa(self, mfa: UserMfa) -> UserMfa:
        import json

        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO user_mfa (user_id, mfa_enabled, mfa_secret_encrypted, "
                "backup_codes, verified_at, created_at) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (user_id) DO UPDATE SET mfa_enabled=EXCLUDED.mfa_enabled, "
                "mfa_secret_encrypted=EXCLUDED.mfa_secret_encrypted, "
                "backup_codes=EXCLUDED.backup_codes, verified_at=EXCLUDED.verified_at",
                (
                    mfa.user_id,
                    mfa.mfa_enabled,
                    mfa.mfa_secret_encrypted,
                    json.dumps(mfa.backup_codes),
                    mfa.verified_at,
                    mfa.created_at,
                ),
            )
        conn.commit()
        return mfa

    def delete_mfa(self, user_id: str) -> bool:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_mfa WHERE user_id = %s", (user_id,))
            n = int(cur.rowcount)
        conn.commit()
        return n > 0

    def consume_backup_code(self, user_id: str, code: str) -> bool:
        from fany_auth.services.backup_codes_service import verify_backup_code

        mfa = self.get_mfa(user_id)
        if mfa is None:
            return False
        for idx, hashed in enumerate(mfa.backup_codes):
            if verify_backup_code(code, hashed):
                del mfa.backup_codes[idx]
                self.upsert_mfa(mfa)
                return True
        return False

    # ----------------------------------------------------------- SSO (AGENTS_16 §2.2)

    def _row_to_sso(self, row: Any) -> SsoConfiguration:
        import json

        return SsoConfiguration(
            id=str(row[0]),
            organization_id=str(row[1]),
            provider_type=row[2],
            name=row[3],
            config_encrypted=row[4],
            attribute_mapping=AttributeMapping.model_validate(json.loads(row[5]) if row[5] else {}),
            enabled=bool(row[6]),
            created_at=str(row[7]),
            updated_at=str(row[8]),
        )

    def get_sso_configuration(self, configuration_id: str) -> SsoConfiguration | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, organization_id, provider_type, name, config_encrypted, "
                "attribute_mapping, enabled, created_at, updated_at "
                "FROM sso_configurations WHERE id = %s",
                (configuration_id,),
            )
            row = cur.fetchone()
        return self._row_to_sso(row) if row else None

    def list_sso_configurations(self, *, organization_id: str) -> list[SsoConfiguration]:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, organization_id, provider_type, name, config_encrypted, "
                "attribute_mapping, enabled, created_at, updated_at "
                "FROM sso_configurations WHERE organization_id = %s",
                (organization_id,),
            )
            rows = cur.fetchall()
        return [self._row_to_sso(r) for r in rows]

    def list_all_sso_configurations(self) -> list[SsoConfiguration]:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, organization_id, provider_type, name, config_encrypted, "
                "attribute_mapping, enabled, created_at, updated_at "
                "FROM sso_configurations ORDER BY created_at"
            )
            rows = cur.fetchall()
        return [self._row_to_sso(r) for r in rows]

    def create_sso_configuration(
        self,
        *,
        organization_id: str,
        provider_type: SsoProviderType,
        name: str,
        config_encrypted: str,
        attribute_mapping: AttributeMapping,
        enabled: bool,
    ) -> SsoConfiguration:
        import json

        from fany_config import new_id

        conn = self._connect()
        sid = new_id()
        now = _now()
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO sso_configurations (id, organization_id, provider_type, name, "
                "config_encrypted, attribute_mapping, enabled, created_at, updated_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    sid,
                    organization_id,
                    provider_type,
                    name,
                    config_encrypted,
                    json.dumps(attribute_mapping.model_dump()),
                    enabled,
                    now,
                    now,
                ),
            )
            cur.fetchone()
        conn.commit()
        result = self.get_sso_configuration(sid)
        assert result is not None
        return result

    def update_sso_configuration(
        self,
        configuration_id: str,
        *,
        provider_type: SsoProviderType | None,
        name: str | None,
        config_encrypted: str | None,
        attribute_mapping: AttributeMapping | None,
        enabled: bool | None,
    ) -> SsoConfiguration:
        import json

        sets: list[str] = []
        params: list[Any] = []
        if provider_type is not None:
            sets.append("provider_type = %s")
            params.append(provider_type)
        if name is not None:
            sets.append("name = %s")
            params.append(name)
        if config_encrypted is not None:
            sets.append("config_encrypted = %s")
            params.append(config_encrypted)
        if attribute_mapping is not None:
            sets.append("attribute_mapping = %s")
            params.append(json.dumps(attribute_mapping.model_dump()))
        if enabled is not None:
            sets.append("enabled = %s")
            params.append(enabled)
        if not sets:
            result = self.get_sso_configuration(configuration_id)
            if result is None:
                raise KeyError(f"sso configuration {configuration_id!r} not found")
            return result
        sets.append("updated_at = %s")
        params.append(_now())
        params.append(configuration_id)
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE sso_configurations SET {', '.join(sets)} WHERE id = %s",
                tuple(params),
            )
        conn.commit()
        result = self.get_sso_configuration(configuration_id)
        if result is None:
            raise KeyError(f"sso configuration {configuration_id!r} not found")
        return result

    def delete_sso_configuration(self, configuration_id: str) -> bool:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM sso_configurations WHERE id = %s",
                (configuration_id,),
            )
            n = int(cur.rowcount)
        conn.commit()
        return n > 0

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> Any:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08/13/14).
    """
    if use_memory or not dsn:
        return InMemoryAuthStore()
    return PostgresAuthStore(dsn)


__all__ = [
    "InMemoryAuthStore",
    "PostgresAuthStore",
    "SEED_ADMIN_EMAIL",
    "SEED_ADMIN_PASSWORD",
    "SEED_ADMIN_USER_ID",
    "SEED_ANALYST_EMAIL",
    "SEED_ANALYST_PASSWORD",
    "SEED_ANALYST_USER_ID",
    "SEED_ORG_ID",
    "build_store",
]
