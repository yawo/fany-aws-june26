"""Secret provider abstraction.

v1 dev uses the env fallback. Production (documented in docs/security.md)
plugs in AWS Secrets Manager or HashiCorp Vault via the same protocol.
Cloud-agnostic: shared packages contain no AWS-specific SDKs.
"""

from __future__ import annotations

import os
from typing import Protocol


class SecretProvider(Protocol):
    """Protocol implemented by every secret backend."""

    def get(self, name: str) -> str:  # pragma: no cover - protocol
        ...


class EnvSecretProvider:
    """Read secrets from the process environment (dev fallback)."""

    def get(self, name: str) -> str:
        value = os.environ.get(name)
        if value is None or value == "":
            raise KeyError(f"Secret {name!r} not present in environment")
        return value


def get_secret_provider() -> SecretProvider:
    """Return the default secret provider for the current environment.

    Production deployments swap this for a Vault/AWS implementation that
    satisfies the same protocol; business logic is unchanged.
    """
    return EnvSecretProvider()
