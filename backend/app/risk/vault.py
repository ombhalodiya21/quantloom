from __future__ import annotations

import base64
import hashlib
import json
import logging
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import EncryptedBrokerCredential

logger = logging.getLogger(__name__)


def _normalize_single_fernet_key(raw_key: str) -> bytes:
    cleaned = raw_key.strip()
    try:
        Fernet(cleaned.encode("utf-8"))
        return cleaned.encode("utf-8")
    except Exception:
        digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)


def parse_fernet_keys(raw_keys: str) -> list[bytes]:
    """Parse comma-separated Fernet keys (first=primary encrypt, trailing=decrypt-only)."""
    parts = [part.strip() for part in raw_keys.split(",") if part.strip()]
    if not parts:
        logger.warning(
            "MASTER_ENCRYPTION_KEY is unset; generating ephemeral Fernet key for current process."
        )
        return [Fernet.generate_key()]
    return [_normalize_single_fernet_key(part) for part in parts]


def mask_secret(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        return ""
    if len(stripped) <= 4:
        return "••••"
    return f"••••{stripped[-4:]}"


class CredentialSummary(BaseModel):
    broker_id: str
    environment: str
    configured: bool
    api_key_masked: str
    whitelisted_static_ip: str | None = None
    secondary_static_ip: str | None = None
    updated_at: str


class EncryptedCredentialExportItem(BaseModel):
    broker_id: str
    environment: str
    api_key_masked: str
    encrypted_payload: str
    whitelisted_static_ip: str | None = None
    secondary_static_ip: str | None = None
    updated_at: str


class FernetCredentialVault:
    """Encrypts and persists broker API keys, TOTP secrets, and MPINs using MultiFernet."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        master_key: str = "",
    ) -> None:
        self.session_factory = session_factory
        self._key_ring: list[bytes] = parse_fernet_keys(master_key)
        self._primary_fernet = Fernet(self._key_ring[0])
        self._fernet = MultiFernet([Fernet(key) for key in self._key_ring])

    @property
    def key_count(self) -> int:
        return len(self._key_ring)

    def encrypt_dict(self, payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return self._fernet.encrypt(raw).decode("utf-8")

    def decrypt_dict(self, ciphertext: str) -> dict[str, Any]:
        try:
            plaintext = self._fernet.decrypt(ciphertext.encode("utf-8"))
        except InvalidToken as exc:
            raise ValueError(
                "Unable to decrypt stored broker credentials with current MASTER_ENCRYPTION_KEY."
            ) from exc
        parsed = json.loads(plaintext.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}

    async def save_credential(
        self,
        *,
        broker_id: str,
        environment: str,
        secrets_payload: dict[str, str],
        whitelisted_static_ip: str | None = None,
        secondary_static_ip: str | None = None,
    ) -> CredentialSummary:
        clean_id = broker_id.strip().lower()
        clean_primary_ip = (whitelisted_static_ip or "").strip() or None
        clean_secondary_ip = (secondary_static_ip or "").strip() or None
        primary_key = (
            secrets_payload.get("api_key")
            or secrets_payload.get("consumer_key")
            or secrets_payload.get("access_token")
            or secrets_payload.get("ucc")
            or ""
        )
        masked = mask_secret(primary_key)
        ciphertext = self.encrypt_dict(secrets_payload)

        async with self.session_factory() as session:
            row = await session.get(EncryptedBrokerCredential, clean_id)
            if row is None:
                row = EncryptedBrokerCredential(
                    broker_id=clean_id,
                    environment=environment,
                    encrypted_payload=ciphertext,
                    api_key_masked=masked,
                    whitelisted_static_ip=clean_primary_ip,
                    secondary_static_ip=clean_secondary_ip,
                )
                session.add(row)
            else:
                row.environment = environment
                row.encrypted_payload = ciphertext
                row.api_key_masked = masked
                row.whitelisted_static_ip = clean_primary_ip
                row.secondary_static_ip = clean_secondary_ip
            await session.commit()
            await session.refresh(row)

            return CredentialSummary(
                broker_id=row.broker_id,
                environment=row.environment,
                configured=True,
                api_key_masked=row.api_key_masked,
                whitelisted_static_ip=row.whitelisted_static_ip,
                secondary_static_ip=row.secondary_static_ip,
                updated_at=row.updated_at.isoformat(),
            )

    async def list_summaries(self) -> list[CredentialSummary]:
        async with self.session_factory() as session:
            rows = (await session.scalars(select(EncryptedBrokerCredential))).all()
            return [
                CredentialSummary(
                    broker_id=row.broker_id,
                    environment=row.environment,
                    configured=bool(row.encrypted_payload),
                    api_key_masked=row.api_key_masked,
                    whitelisted_static_ip=row.whitelisted_static_ip,
                    secondary_static_ip=row.secondary_static_ip,
                    updated_at=row.updated_at.isoformat(),
                )
                for row in rows
            ]

    async def export_encrypted_bundle(self) -> list[EncryptedCredentialExportItem]:
        """Export encrypted vault rows without returning plaintext credentials."""
        async with self.session_factory() as session:
            rows = (await session.scalars(select(EncryptedBrokerCredential))).all()
            return [
                EncryptedCredentialExportItem(
                    broker_id=row.broker_id,
                    environment=row.environment,
                    api_key_masked=row.api_key_masked,
                    encrypted_payload=row.encrypted_payload,
                    whitelisted_static_ip=row.whitelisted_static_ip,
                    secondary_static_ip=row.secondary_static_ip,
                    updated_at=row.updated_at.isoformat(),
                )
                for row in rows
            ]

    async def get_decrypted_secrets(
        self, broker_id: str
    ) -> tuple[dict[str, str], str, str | None] | None:
        """Internal-only decryption helper; never return these values in API responses."""
        async with self.session_factory() as session:
            row = await session.get(EncryptedBrokerCredential, broker_id.strip().lower())
            if row is None:
                return None
            decoded = self.decrypt_dict(row.encrypted_payload)
            clean_map = {str(k): str(v) for k, v in decoded.items()}
            if row.secondary_static_ip and not clean_map.get("secondary_static_ip"):
                clean_map["secondary_static_ip"] = row.secondary_static_ip
            return clean_map, row.environment, row.whitelisted_static_ip

    async def rotate_all_credentials(self) -> int:
        """Re-encrypt stored credentials under the primary key in a single transaction."""
        rotated_count = 0
        async with self.session_factory() as session, session.begin():
            rows = (await session.scalars(select(EncryptedBrokerCredential))).all()
            for row in rows:
                original = self.decrypt_dict(row.encrypted_payload)
                rotated_token = self._fernet.rotate(row.encrypted_payload.encode("utf-8"))
                # Validate strict decryption with primary key ONLY before committing transaction
                try:
                    verified_bytes = self._primary_fernet.decrypt(rotated_token)
                    verified_payload = json.loads(verified_bytes.decode("utf-8"))
                except (InvalidToken, json.JSONDecodeError) as exc:
                    raise ValueError(
                        "Primary-key validation failed during rotation "
                        f"for broker '{row.broker_id}'."
                    ) from exc
                if verified_payload != original:
                    raise ValueError(
                        f"Payload integrity mismatch during rotation for broker '{row.broker_id}'."
                    )
                row.encrypted_payload = rotated_token.decode("utf-8")
                rotated_count += 1
        return rotated_count
