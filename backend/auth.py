# DockForge — Developed by Shuvadip Khanra (ORCID: 0009-0007-7782-2909)
"""Multi-user authentication, recovery codes, session management, and workspace isolation."""
from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from backend.config import ROOT

AUTH_ENABLED_ENV = 'DOCKFORGE_AUTH_ENABLED'
SESSION_COOKIE_NAME = 'dockforge_session'
SESSION_TTL_SECONDS = 7 * 24 * 3600
SCRYPT_N = 32768
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
RECOVERY_CODE_COUNT = 6
RATE_LIMIT_WINDOW_SECONDS = 15 * 60
RATE_LIMIT_MAX_FAILURES = 5

USER_ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{2,31}$')
RESERVED_USER_IDS = frozenset({
    'root', 'system', 'anonymous', 'guest', 'null', 'none', 'auth', 'api', 'users', 'shared', 'default',
})
RECOVERY_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

_CURRENT_USER: contextvars.ContextVar['AuthUser | None'] = contextvars.ContextVar(
    'dockforge_current_user', default=None
)
_RATE_LOCK = threading.Lock()
_FAILED_ATTEMPTS: dict[str, list[float]] = {}


@dataclass(frozen=True)
class AuthUser:
    user_id: str
    display_name: str
    role: str
    workspace_dir: Path
    expires_at: int | None = None


class AuthError(Exception):
    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def is_auth_enabled() -> bool:
    raw = os.environ.get(AUTH_ENABLED_ENV, '0').strip().lower()
    return raw in ('1', 'true', 'yes', 'on')


def base_workspace_root() -> Path:
    from backend.workspace_preferences import WORKSPACE_ENV, default_workspace_dir
    raw = os.environ.get(WORKSPACE_ENV) or os.environ.get('DOCKFORGE_STORAGE_DIR')
    if raw:
        return Path(raw).expanduser().absolute()
    return default_workspace_dir()


def auth_storage_root() -> Path:
    """Independent root for .auth/auth.db so switching project folders never breaks login state."""
    from backend.workspace_preferences import AUTH_DIR_ENV, PINNED_AUTH_ENV, WORKSPACE_ENV, default_user_data_dir
    override = os.environ.get(AUTH_DIR_ENV) or os.environ.get(PINNED_AUTH_ENV)
    if override:
        return Path(override).expanduser().absolute()
    env_ws = os.environ.get(WORKSPACE_ENV) or os.environ.get('DOCKFORGE_STORAGE_DIR')
    if env_ws:
        return Path(env_ws).expanduser().absolute()
    return default_user_data_dir()


def get_current_user() -> AuthUser | None:
    return _CURRENT_USER.get()


def set_current_user(user: AuthUser | None) -> contextvars.Token:
    return _CURRENT_USER.set(user)


def reset_current_user(token: contextvars.Token) -> None:
    _CURRENT_USER.reset(token)


def normalize_user_id(raw: str) -> str:
    uid = (raw or '').strip().lower()
    if not USER_ID_RE.match(uid) or uid in RESERVED_USER_IDS or '..' in uid:
        raise AuthError(
            'User ID must be 3–32 characters (lowercase letters, digits, ., _, -) and start with a letter or digit.',
            422,
        )
    return uid


def validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128 or not password.strip():
        raise AuthError('Password must be 8–128 characters long.', 422)
    return password


def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        secret.encode('utf-8'),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
        maxmem=64 * 1024 * 1024,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode('ascii')
    dk_b64 = base64.urlsafe_b64encode(dk).decode('ascii')
    return f'scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${dk_b64}'


def verify_secret(secret: str, encoded: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_b64, dk_b64 = encoded.split('$', 5)
        if scheme != 'scrypt':
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode('ascii'))
        expected = base64.urlsafe_b64decode(dk_b64.encode('ascii'))
        actual = hashlib.scrypt(
            secret.encode('utf-8'),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
            maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _normalize_recovery_code(code: str) -> str:
    return re.sub(r'[^A-Za-z0-9]', '', (code or '').upper())


def _generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    codes: list[str] = []
    for _ in range(count):
        raw = ''.join(secrets.choice(RECOVERY_ALPHABET) for _ in range(12))
        codes.append(f'{raw[:4]}-{raw[4:8]}-{raw[8:12]}')
    return codes


def user_workspace_dir(user_id: str, root: Path | None = None) -> Path:
    uid = normalize_user_id(user_id)
    base = (root or base_workspace_root()).resolve()
    users_dir = (base / 'users').resolve()
    target = (users_dir / uid).resolve()
    if target.parent != users_dir:
        raise AuthError('Unsafe user workspace path.', 400)
    return target


def check_rate_limit(key: str) -> None:
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _RATE_LOCK:
        recent = [ts for ts in _FAILED_ATTEMPTS.get(key, []) if ts > cutoff]
        if recent:
            _FAILED_ATTEMPTS[key] = recent
        else:
            _FAILED_ATTEMPTS.pop(key, None)
        if len(recent) >= RATE_LIMIT_MAX_FAILURES:
            retry = max(1, int(RATE_LIMIT_WINDOW_SECONDS - (now - recent[0])))
            raise AuthError(f'Too many failed attempts. Please wait {retry} seconds and try again.', 429)


def record_auth_failure(key: str) -> None:
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _RATE_LOCK:
        recent = [ts for ts in _FAILED_ATTEMPTS.get(key, []) if ts > cutoff]
        recent.append(now)
        _FAILED_ATTEMPTS[key] = recent


def clear_auth_failures(key: str) -> None:
    with _RATE_LOCK:
        _FAILED_ATTEMPTS.pop(key, None)


_GUEST_RATE_LOCK = threading.Lock()
_GUEST_RATE_HITS: dict[str, list[float]] = {}


def check_guest_rate_limit(client_key: str) -> None:
    try:
        max_hits = max(1, int(os.environ.get('DOCKFORGE_GUEST_RATE_LIMIT', '6')))
    except ValueError:
        max_hits = 6
    try:
        window = max(10, int(os.environ.get('DOCKFORGE_GUEST_RATE_WINDOW', '600')))
    except ValueError:
        window = 600
    now = time.monotonic()
    with _GUEST_RATE_LOCK:
        hits = [t for t in _GUEST_RATE_HITS.get(client_key, []) if now - t < window]
        if len(hits) >= max_hits:
            _GUEST_RATE_HITS[client_key] = hits
            raise AuthError('Too many guest workspaces created. Please wait before starting another.', 429)
        hits.append(now)
        _GUEST_RATE_HITS[client_key] = hits


class AuthStore:
    def __init__(self, workspace_root: Path | None = None, auth_root: Path | None = None):
        self.workspace_root = (workspace_root or base_workspace_root()).absolute()
        self.auth_root = (auth_root or self.workspace_root).absolute()
        self.auth_dir = self.auth_root / '.auth'
        self.db_file = self.auth_dir / 'auth.db'
        self._init_lock = threading.Lock()
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        self.auth_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.auth_dir, 0o700)
        except OSError:
            pass
        con = sqlite3.connect(str(self.db_file), timeout=30.0)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA foreign_keys=ON')
        return con

    def initialize(self) -> None:
        if self._initialized and self.db_file.exists():
            return
        with self._init_lock:
            con = self._connect()
            try:
                con.executescript(
                    '''
                    CREATE TABLE IF NOT EXISTS users (
                        user_id TEXT PRIMARY KEY,
                        display_name TEXT NOT NULL,
                        password_hash TEXT NOT NULL,
                        role TEXT NOT NULL DEFAULT 'user',
                        disabled INTEGER NOT NULL DEFAULT 0,
                        created_at INTEGER NOT NULL,
                        updated_at INTEGER NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS sessions (
                        token_hash TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                        created_at INTEGER NOT NULL,
                        expires_at INTEGER NOT NULL,
                        last_seen_at INTEGER NOT NULL,
                        user_agent TEXT NOT NULL DEFAULT ''
                    );
                    CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
                    CREATE TABLE IF NOT EXISTS recovery_codes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                        code_hash TEXT NOT NULL,
                        used_at INTEGER
                    );
                    CREATE INDEX IF NOT EXISTS idx_recovery_user ON recovery_codes(user_id);
                    CREATE TABLE IF NOT EXISTS resource_owners (
                        resource_type TEXT NOT NULL,
                        resource_id TEXT NOT NULL,
                        user_id TEXT NOT NULL,
                        created_at INTEGER NOT NULL,
                        PRIMARY KEY (resource_type, resource_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_owners_user ON resource_owners(user_id, resource_type);
                    '''
                )
                cols = {r[1] for r in con.execute('PRAGMA table_info(users)').fetchall()}
                if 'expires_at' not in cols:
                    con.execute('ALTER TABLE users ADD COLUMN expires_at INTEGER')
                con.commit()
            finally:
                con.close()
            try:
                os.chmod(self.db_file, 0o600)
            except OSError:
                pass
            self._initialized = True

    def user_count(self) -> int:
        self.initialize()
        con = self._connect()
        try:
            row = con.execute("SELECT COUNT(*) AS c FROM users WHERE role != 'guest'").fetchone()
            return int(row['c']) if row else 0
        finally:
            con.close()

    def ensure_user_workspace(self, user_id: str) -> Path:
        udir = user_workspace_dir(user_id, self.workspace_root)
        udir.mkdir(parents=True, exist_ok=True)
        for _d in (udir.parent, udir):
            try:
                os.chmod(_d, 0o700)
            except OSError:
                pass
        return udir

    @staticmethod
    def guest_ttl_seconds() -> int:
        try:
            return max(1, int(os.environ.get('DOCKFORGE_GUEST_TTL_SECONDS', str(30 * 86400))))
        except ValueError:
            return 30 * 86400

    def purge_expired_guests(self) -> int:
        self.initialize()
        now = int(time.time())
        con = self._connect()
        expired_ids: list[str] = []
        try:
            rows = con.execute(
                "SELECT user_id FROM users WHERE role = 'guest' AND expires_at IS NOT NULL AND expires_at <= ?",
                (now,),
            ).fetchall()
            expired_ids = [r['user_id'] for r in rows]
            if expired_ids:
                for uid in expired_ids:
                    con.execute('DELETE FROM resource_owners WHERE user_id = ?', (uid,))
                    con.execute('DELETE FROM users WHERE user_id = ?', (uid,))
                con.commit()
        finally:
            con.close()
        users_root = (self.workspace_root / 'users').resolve()
        for uid in expired_ids:
            if not uid.startswith('guest_'):
                continue
            target = (users_root / uid).resolve()
            if target.parent == users_root and target.exists():
                shutil.rmtree(target, ignore_errors=True)
        return len(expired_ids)

    def guest_has_saved_data(self, user_id: str) -> bool:
        self.initialize()
        con = self._connect()
        try:
            owned = con.execute(
                'SELECT 1 FROM resource_owners WHERE user_id = ? LIMIT 1',
                (user_id,),
            ).fetchone()
            if owned:
                return True
        finally:
            con.close()

        users_root = (self.workspace_root / 'users').resolve()
        udir = (users_root / user_id).resolve()
        if udir.parent != users_root or not udir.is_dir():
            return False

        ignored_db_files = {'projects.sqlite3', 'projects.sqlite3-wal', 'projects.sqlite3-shm'}
        for entry in udir.iterdir():
            if entry.name not in ignored_db_files:
                return True

        proj_db = udir / 'projects.sqlite3'
        if proj_db.is_file():
            try:
                pcon = sqlite3.connect(proj_db)
                try:
                    tbl = pcon.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='projects'"
                    ).fetchone()
                    if tbl and pcon.execute('SELECT 1 FROM projects LIMIT 1').fetchone():
                        return True
                finally:
                    pcon.close()
            except sqlite3.Error:
                return True
        return False

    def cleanup_unsaved_guest(self, user_id: str) -> bool:
        self.initialize()
        if not user_id.startswith('guest_'):
            return False
        con = self._connect()
        try:
            row = con.execute(
                'SELECT role FROM users WHERE user_id = ?',
                (user_id,),
            ).fetchone()
            if not row or row['role'] != 'guest':
                return False
        finally:
            con.close()

        if self.guest_has_saved_data(user_id):
            return False

        con = self._connect()
        try:
            con.execute('DELETE FROM resource_owners WHERE user_id = ?', (user_id,))
            con.execute('DELETE FROM users WHERE user_id = ?', (user_id,))
            con.commit()
        finally:
            con.close()

        users_root = (self.workspace_root / 'users').resolve()
        target = (users_root / user_id).resolve()
        if target.parent == users_root and target.exists():
            shutil.rmtree(target, ignore_errors=True)
        return True

    def create_guest_user(self, display_name: str = '') -> AuthUser:
        self.purge_expired_guests()
        try:
            max_guests = max(1, int(os.environ.get('DOCKFORGE_MAX_ACTIVE_GUESTS', '100')))
        except ValueError:
            max_guests = 100
        con_cap = self._connect()
        try:
            active_guests = int(con_cap.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'guest'").fetchone()['c'])
        finally:
            con_cap.close()
        if active_guests >= max_guests:
            raise AuthError('Maximum active guest workspace limit reached. Please register an account.', 429)
        now = int(time.time())
        expires_at = now + self.guest_ttl_seconds()
        uid = f'guest_{secrets.token_hex(4)}'
        clean_name = (display_name or '').strip()[:80] or f'Guest ({uid[-4:]})'
        pw_hash = hash_secret(secrets.token_urlsafe(24))
        con = self._connect()
        try:
            con.execute(
                'INSERT INTO users (user_id, display_name, password_hash, role, disabled, created_at, updated_at, expires_at) '
                'VALUES (?, ?, ?, ?, 0, ?, ?, ?)',
                (uid, clean_name, pw_hash, 'guest', now, now, expires_at),
            )
            con.commit()
        finally:
            con.close()
        ws = self.ensure_user_workspace(uid)
        return AuthUser(user_id=uid, display_name=clean_name, role='guest', workspace_dir=ws, expires_at=expires_at)

    def register_user(self, user_id: str, password: str, display_name: str = '') -> tuple[AuthUser, list[str]]:
        self.initialize()
        uid = normalize_user_id(user_id)
        if uid.startswith('guest_'):
            raise AuthError("User IDs starting with 'guest_' are reserved for temporary guest sessions.", 400)
        pwd = validate_password(password)
        dname = (display_name or uid).strip()[:80] or uid
        now = int(time.time())
        pw_hash = hash_secret(pwd)
        codes = _generate_recovery_codes()
        code_hashes = [hash_secret(_normalize_recovery_code(c)) for c in codes]

        con = self._connect()
        try:
            con.execute('BEGIN IMMEDIATE')
            exists = con.execute('SELECT 1 FROM users WHERE user_id=?', (uid,)).fetchone()
            if exists:
                con.rollback()
                raise AuthError('That User ID is already registered. Please sign in or choose another.', 409)
            cnt = int(con.execute("SELECT COUNT(*) AS c FROM users WHERE role != 'guest'").fetchone()['c'])
            role = 'admin' if cnt == 0 else 'user'
            con.execute(
                'INSERT INTO users (user_id, display_name, password_hash, role, disabled, created_at, updated_at) '
                'VALUES (?, ?, ?, ?, 0, ?, ?)',
                (uid, dname, pw_hash, role, now, now),
            )
            for ch in code_hashes:
                con.execute('INSERT INTO recovery_codes (user_id, code_hash, used_at) VALUES (?, ?, NULL)', (uid, ch))
            con.commit()
        except AuthError:
            raise
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

        udir = self.ensure_user_workspace(uid)
        return AuthUser(user_id=uid, display_name=dname, role=role, workspace_dir=udir), codes

    def authenticate(self, user_id: str, password: str, client_key: str = 'local') -> AuthUser:
        self.initialize()
        raw_uid = (user_id or '').strip().lower()
        rate_key = f'login:{client_key}:{raw_uid}'
        check_rate_limit(rate_key)
        check_rate_limit(f'login_ip:{client_key}')

        con = self._connect()
        try:
            row = con.execute(
                'SELECT user_id, display_name, password_hash, role, disabled FROM users WHERE user_id=?',
                (raw_uid,),
            ).fetchone()
        finally:
            con.close()

        if not row or int(row['disabled']) != 0 or not verify_secret(password or '', row['password_hash']):
            record_auth_failure(rate_key)
            record_auth_failure(f'login_ip:{client_key}')
            raise AuthError('Invalid User ID or password.', 401)

        clear_auth_failures(rate_key)
        udir = self.ensure_user_workspace(row['user_id'])
        return AuthUser(
            user_id=row['user_id'],
            display_name=row['display_name'],
            role=row['role'],
            workspace_dir=udir,
        )

    def create_session(self, user_id: str, user_agent: str = '') -> str:
        self.initialize()
        token = secrets.token_urlsafe(32)
        thash = _hash_token(token)
        now = int(time.time())
        exp = now + SESSION_TTL_SECONDS
        ua = (user_agent or '')[:200]
        con = self._connect()
        try:
            con.execute('DELETE FROM sessions WHERE expires_at < ?', (now,))
            con.execute(
                'INSERT INTO sessions (token_hash, user_id, created_at, expires_at, last_seen_at, user_agent) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (thash, user_id, now, exp, now, ua),
            )
            con.commit()
        finally:
            con.close()
        return token

    def resolve_session(self, token: str | None) -> AuthUser | None:
        if not token:
            return None
        self.initialize()
        thash = _hash_token(token)
        now = int(time.time())
        con = self._connect()
        try:
            row = con.execute(
                'SELECT s.expires_at, u.user_id, u.display_name, u.role, u.disabled, '
                'u.expires_at AS user_expires_at '
                'FROM sessions s JOIN users u ON u.user_id = s.user_id '
                'WHERE s.token_hash = ?',
                (thash,),
            ).fetchone()
            if not row or int(row['disabled']) != 0 or int(row['expires_at']) < now:
                if row:
                    con.execute('DELETE FROM sessions WHERE token_hash=?', (thash,))
                    con.commit()
                return None
            guest_expired = (
                row['role'] == 'guest'
                and row['user_expires_at'] is not None
                and int(row['user_expires_at']) <= now
            )
            if not guest_expired:
                con.execute('UPDATE sessions SET last_seen_at=? WHERE token_hash=?', (now, thash))
                con.commit()
        finally:
            con.close()
        if guest_expired:
            self.purge_expired_guests()
            return None
        udir = self.ensure_user_workspace(row['user_id'])
        return AuthUser(
            user_id=row['user_id'],
            display_name=row['display_name'],
            role=row['role'],
            workspace_dir=udir,
            expires_at=row['user_expires_at'],
        )

    def revoke_session(self, token: str | None) -> None:
        if not token:
            return
        self.initialize()
        con = self._connect()
        try:
            con.execute('DELETE FROM sessions WHERE token_hash=?', (_hash_token(token),))
            con.commit()
        finally:
            con.close()

    def recover_password(
        self, user_id: str, recovery_code: str, new_password: str, client_key: str = 'local'
    ) -> AuthUser:
        self.initialize()
        raw_uid = (user_id or '').strip().lower()
        rate_key = f'recover:{client_key}:{raw_uid}'
        check_rate_limit(rate_key)
        pwd = validate_password(new_password)
        norm_code = _normalize_recovery_code(recovery_code)
        if len(norm_code) < 8:
            record_auth_failure(rate_key)
            raise AuthError('Invalid User ID or recovery code.', 401)

        con = self._connect()
        try:
            user_row = con.execute(
                'SELECT user_id, display_name, role, disabled FROM users WHERE user_id=?',
                (raw_uid,),
            ).fetchone()
            if not user_row or int(user_row['disabled']) != 0:
                record_auth_failure(rate_key)
                raise AuthError('Invalid User ID or recovery code.', 401)
            code_rows = con.execute(
                'SELECT id, code_hash FROM recovery_codes WHERE user_id=? AND used_at IS NULL',
                (raw_uid,),
            ).fetchall()
            matched_id = None
            for cr in code_rows:
                if verify_secret(norm_code, cr['code_hash']):
                    matched_id = int(cr['id'])
                    break
            if matched_id is None:
                record_auth_failure(rate_key)
                raise AuthError('Invalid User ID or recovery code.', 401)

            now = int(time.time())
            con.execute('UPDATE recovery_codes SET used_at=? WHERE id=?', (now, matched_id))
            con.execute('UPDATE users SET password_hash=?, updated_at=? WHERE user_id=?', (hash_secret(pwd), now, raw_uid))
            con.execute('DELETE FROM sessions WHERE user_id=?', (raw_uid,))
            con.commit()
        finally:
            con.close()

        clear_auth_failures(rate_key)
        udir = self.ensure_user_workspace(user_row['user_id'])
        return AuthUser(
            user_id=user_row['user_id'],
            display_name=user_row['display_name'],
            role=user_row['role'],
            workspace_dir=udir,
        )

    def change_password(self, user_id: str, current_password: str, new_password: str) -> None:
        self.initialize()
        con_chk = self._connect()
        try:
            r_chk = con_chk.execute('SELECT role FROM users WHERE user_id = ?', (user_id,)).fetchone()
            if r_chk and r_chk['role'] == 'guest':
                raise AuthError('Guest accounts do not support password or recovery changes', 403)
        finally:
            con_chk.close()
        pwd = validate_password(new_password)
        con = self._connect()
        try:
            row = con.execute('SELECT password_hash FROM users WHERE user_id=?', (user_id,)).fetchone()
            if not row or not verify_secret(current_password or '', row['password_hash']):
                raise AuthError('Current password is incorrect.', 401)
            now = int(time.time())
            con.execute('UPDATE users SET password_hash=?, updated_at=? WHERE user_id=?', (hash_secret(pwd), now, user_id))
            con.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))
            con.commit()
        finally:
            con.close()

    def regenerate_recovery_codes(self, user_id: str, current_password: str) -> list[str]:
        self.initialize()
        con_chk = self._connect()
        try:
            r_chk = con_chk.execute('SELECT role FROM users WHERE user_id = ?', (user_id,)).fetchone()
            if r_chk and r_chk['role'] == 'guest':
                raise AuthError('Guest accounts do not support password or recovery changes', 403)
        finally:
            con_chk.close()
        con = self._connect()
        try:
            row = con.execute('SELECT password_hash FROM users WHERE user_id=?', (user_id,)).fetchone()
            if not row or not verify_secret(current_password or '', row['password_hash']):
                raise AuthError('Current password is incorrect.', 401)
            codes = _generate_recovery_codes()
            con.execute('DELETE FROM recovery_codes WHERE user_id=?', (user_id,))
            for c in codes:
                con.execute(
                    'INSERT INTO recovery_codes (user_id, code_hash, used_at) VALUES (?, ?, NULL)',
                    (user_id, hash_secret(_normalize_recovery_code(c))),
                )
            con.commit()
            return codes
        finally:
            con.close()

    def remaining_recovery_codes(self, user_id: str) -> int:
        self.initialize()
        con = self._connect()
        try:
            row = con.execute(
                'SELECT COUNT(*) AS c FROM recovery_codes WHERE user_id=? AND used_at IS NULL',
                (user_id,),
            ).fetchone()
            return int(row['c']) if row else 0
        finally:
            con.close()

    # --- Per-user ownership tracking for shared background queues (engine_jobs / screening) ---
    def claim_resource(self, resource_type: str, resource_id: str, user_id: str) -> None:
        self.initialize()
        con = self._connect()
        try:
            con.execute(
                'INSERT OR REPLACE INTO resource_owners (resource_type, resource_id, user_id, created_at) '
                'VALUES (?, ?, ?, ?)',
                (resource_type, resource_id, user_id, int(time.time())),
            )
            con.commit()
        finally:
            con.close()

    def get_resource_owner(self, resource_type: str, resource_id: str) -> str | None:
        self.initialize()
        con = self._connect()
        try:
            row = con.execute(
                'SELECT user_id FROM resource_owners WHERE resource_type=? AND resource_id=?',
                (resource_type, resource_id),
            ).fetchone()
            return str(row['user_id']) if row else None
        finally:
            con.close()

    def list_owned_resources(self, resource_type: str, user_id: str) -> set[str]:
        self.initialize()
        con = self._connect()
        try:
            rows = con.execute(
                'SELECT resource_id FROM resource_owners WHERE resource_type=? AND user_id=?',
                (resource_type, user_id),
            ).fetchall()
            return {str(r['resource_id']) for r in rows}
        finally:
            con.close()


def get_auth_store() -> AuthStore:
    return AuthStore(workspace_root=base_workspace_root(), auth_root=auth_storage_root())
