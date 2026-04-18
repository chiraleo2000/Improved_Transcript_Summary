"""Azure Key Vault client with ChainedTokenCredential.

Ported from ``Azure_AI_Transcript_Summary/azure_keyvault_client.py`` with the
same public API (``get_secret_secure``) so legacy modules can be copied in
with zero changes.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from azure.identity import (
    AzureCliCredential,
    ChainedTokenCredential,
    DefaultAzureCredential,
    ManagedIdentityCredential,
)
from azure.keyvault.secrets import SecretClient

logger = logging.getLogger(__name__)


class AzureKeyVaultClient:
    def __init__(self) -> None:
        self.use_key_vault = os.getenv("USE_KEY_VAULT", "False").lower() == "true"
        self.key_vault_url = os.getenv("AZURE_KEY_VAULT_URL")
        self.client: Optional[SecretClient] = None

        if self.use_key_vault and self.key_vault_url:
            try:
                credential = ChainedTokenCredential(
                    ManagedIdentityCredential(),
                    AzureCliCredential(),
                    DefaultAzureCredential(),
                )
                self.client = SecretClient(vault_url=self.key_vault_url, credential=credential)
                logger.info("Key Vault client initialized: %s", self.key_vault_url)
            except Exception as exc:  # pragma: no cover
                logger.warning("Key Vault init failed: %s", exc)
                self.client = None

    def get_secret(self, name: str, fallback_env: Optional[str] = None) -> Optional[str]:
        normalized = name.replace("_", "-").lower()
        if self.client:
            try:
                return self.client.get_secret(normalized).value
            except Exception as exc:  # pragma: no cover
                logger.warning("KV miss %s: %s", normalized, exc)
        return os.getenv(fallback_env or name)


_kv: Optional[AzureKeyVaultClient] = None


def get_keyvault_client() -> AzureKeyVaultClient:
    global _kv
    if _kv is None:
        _kv = AzureKeyVaultClient()
    return _kv


def get_secret_secure(name: str, fallback_env: Optional[str] = None, required: bool = False) -> Optional[str]:
    v = get_keyvault_client().get_secret(name, fallback_env)
    if required and not v:
        raise ValueError(f"Required secret not found: {name}")
    return v
