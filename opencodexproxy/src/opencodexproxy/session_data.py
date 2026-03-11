from __future__ import annotations

import os
import time
from functools import lru_cache
from pathlib import Path
from threading import Lock

from pydantic import BaseModel, Field, ValidationError


class OAuthConfig(BaseModel):
    client_id: str = "app_EMoamEEZ73f0CkXaXp7hrann"
    authorization_endpoint: str = "https://auth.openai.com/oauth/authorize"
    token_endpoint: str = "https://auth.openai.com/oauth/token"
    redirect_uri: str = "http://localhost:1455/auth/callback"
    scope: str = "openid profile email offline_access"
    refresh_window_seconds: int = 300


class SessionData(BaseModel):
    oauth: OAuthConfig = Field(default_factory=OAuthConfig)
    auth_token: str = ""
    token_type: str = "Bearer"
    refresh_token: str = ""
    access_token_expires_at: int = 0
    oauth_state: str = ""
    oauth_code_verifier: str = ""


class SessionDataStore:
    def __init__(self, data_path: str):
        self._path = Path(data_path)
        self._lock = Lock()

    def get_auth_token(self) -> str | None:
        payload = self.load()
        token = payload.auth_token.strip()
        return token or None

    def get_refresh_token(self) -> str | None:
        payload = self.load()
        refresh_token = payload.refresh_token.strip()
        return refresh_token or None

    def get_token_type(self) -> str:
        payload = self.load()
        token_type = payload.token_type.strip()
        return token_type or "Bearer"

    def get_access_token_expires_at(self) -> int:
        payload = self.load()
        return payload.access_token_expires_at

    def get_oauth_config(self) -> OAuthConfig:
        payload = self.load()
        return payload.oauth

    def set_auth_token(self, auth_token: str) -> None:
        with self._lock:
            payload = self._load_unlocked()
            payload.auth_token = auth_token.strip()
            self._save_unlocked(payload)

    def set_oauth_tokens(
        self,
        *,
        access_token: str,
        token_type: str,
        refresh_token: str | None,
        expires_in: int | None,
    ) -> None:
        with self._lock:
            payload = self._load_unlocked()
            payload.auth_token = access_token.strip()
            payload.token_type = token_type.strip() or "Bearer"
            if refresh_token is not None:
                payload.refresh_token = refresh_token.strip()
            if expires_in is not None and expires_in > 0:
                payload.access_token_expires_at = int(time.time()) + int(expires_in)
            self._save_unlocked(payload)

    def set_oauth_pkce_state(self, *, state: str, code_verifier: str) -> None:
        with self._lock:
            payload = self._load_unlocked()
            payload.oauth_state = state
            payload.oauth_code_verifier = code_verifier
            self._save_unlocked(payload)

    def get_oauth_pkce_state(self) -> tuple[str, str]:
        payload = self.load()
        return payload.oauth_state, payload.oauth_code_verifier

    def clear_oauth_pkce_state(self) -> None:
        with self._lock:
            payload = self._load_unlocked()
            payload.oauth_state = ""
            payload.oauth_code_verifier = ""
            self._save_unlocked(payload)

    def load(self) -> SessionData:
        with self._lock:
            return self._load_unlocked()

    def _load_unlocked(self) -> SessionData:
        if not self._path.exists():
            payload = SessionData()
            self._save_unlocked(payload)
            return payload

        raw = self._path.read_text(encoding="utf-8").strip()
        if not raw:
            payload = SessionData()
            self._save_unlocked(payload)
            return payload

        try:
            return SessionData.model_validate_json(raw)
        except ValidationError as exc:
            raise RuntimeError(
                f"Invalid session data format in {self._path}. Expected JSON matching SessionData model."
            ) from exc

    def _save_unlocked(self, payload: SessionData) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(payload.model_dump_json(indent=2), encoding="utf-8")


@lru_cache
def get_session_data_store() -> SessionDataStore:
    data_path = os.getenv("SESSION_DATA_PATH", "data.json")
    return SessionDataStore(data_path)
