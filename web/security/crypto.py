"""Encryption helpers for TOTP secrets using Fernet.

Environment:
  TWOFA_FERNET_KEY: base64 urlsafe 32-byte key (Fernet.generate_key())
Format: f1:<token>
If value not prefixed, treated as legacy plaintext.
"""
from __future__ import annotations
import os
from functools import lru_cache
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken

FERNET_PREFIX = 'f1:'
ENV_KEY = 'TWOFA_FERNET_KEY'

class EncryptionConfigError(RuntimeError):
    pass

@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    key = os.getenv(ENV_KEY)
    if not key:
        raise EncryptionConfigError(f'Missing {ENV_KEY}')
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except Exception as e:  # pragma: no cover
        raise EncryptionConfigError(f'Invalid {ENV_KEY}: {e}')

def encrypt_totp_secret(secret: str) -> str:
    if not secret:
        raise ValueError('secret required')
    token = _get_fernet().encrypt(secret.encode())
    return FERNET_PREFIX + token.decode()

def decrypt_totp_secret(cipher: str) -> Optional[str]:
    if not cipher:
        return None
    if cipher.startswith(FERNET_PREFIX):
        raw = cipher[len(FERNET_PREFIX):].encode()
        try:
            return _get_fernet().decrypt(raw).decode()
        except (InvalidToken, EncryptionConfigError):
            return None
        except Exception:
            return None
    return cipher

def is_encrypted(val: str) -> bool:
    return isinstance(val, str) and val.startswith(FERNET_PREFIX)

__all__ = ['encrypt_totp_secret','decrypt_totp_secret','is_encrypted','EncryptionConfigError']
