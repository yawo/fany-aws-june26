"""JWT key rotation script (I8).

Generates a new RS256 key pair with a grace period where both old and new keys
are valid for verification. The old key is kept for verification only until the
grace period expires (default: 24h, covering all outstanding access tokens).

Usage:
    python scripts/rotate_jwt_keys.py --keys-dir /etc/fany/keys --grace-hours 24

Flow:
    1. Generate new RSA 2048-bit key pair
    2. Move current keys to .old suffix (grace period)
    3. Write new keys as current
    4. Remove .old keys older than grace period

Services read key files from disk. The auth service picks up new keys on next
request (file mtime check). Other services verify with the public key.

ponytail: file-based rotation; Vault integration is the documented upgrade path
when the team outgrows this.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path


def generate_rsa_keypair() -> tuple[bytes, bytes]:
    """Generate RSA 2048-bit key pair in PEM format."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def rotate(keys_dir: Path, grace_hours: int = 24) -> None:
    """Rotate JWT keys with grace period."""
    keys_dir.mkdir(parents=True, exist_ok=True)

    private_path = keys_dir / "jwt_private.pem"
    public_path = keys_dir / "jwt_public.pem"
    old_private = keys_dir / "jwt_private.pem.old"
    old_public = keys_dir / "jwt_public.pem.old"

    # Remove expired grace-period keys
    for old in (old_private, old_public):
        if old.exists():
            age_hours = (time.time() - old.stat().st_mtime) / 3600
            if age_hours > grace_hours:
                old.unlink()
                print(f"  Removed expired grace key: {old}")

    # Move current to .old (grace period)
    if private_path.exists():
        shutil.copy2(private_path, old_private)
        shutil.copy2(public_path, old_public)
        print(f"  Moved current keys to grace period ({grace_hours}h)")

    # Generate new keys
    private_pem, public_pem = generate_rsa_keypair()
    private_path.write_bytes(private_pem)
    public_path.write_bytes(public_pem)
    private_path.chmod(0o600)
    public_path.chmod(0o644)

    print(f"  New keys written to {keys_dir}")
    print(f"  Private: {private_path}")
    print(f"  Public:  {public_path}")
    print(f"  Grace period: {grace_hours}h (old keys still valid for verification)")
    print(f"  Timestamp: {datetime.now(UTC).isoformat()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Rotate JWT RS256 keys (I8)")
    parser.add_argument(
        "--keys-dir",
        type=Path,
        default=Path("/etc/fany/keys"),
        help="Directory to store key files",
    )
    parser.add_argument(
        "--grace-hours",
        type=int,
        default=24,
        help="Hours to keep old keys valid for verification",
    )
    args = parser.parse_args()

    print(f"JWT Key Rotation — {datetime.now(UTC).isoformat()}")
    try:
        rotate(args.keys_dir, args.grace_hours)
    except ImportError:
        print(
            "ERROR: cryptography package required. Install: pip install cryptography",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
