import base64
import hashlib
import os

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet

from backend.app.env_config import get_demo_password, get_runtime_data_dir

_hasher = PasswordHasher()


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(stored_hash: str, plain: str) -> bool:
    try:
        return _hasher.verify(stored_hash, plain)
    except VerifyMismatchError:
        return False


def get_fernet() -> Fernet:
    env_key = os.environ.get("LUMEN_WELLBEING_FERNET_KEY")
    if env_key:
        return Fernet(env_key.encode("utf-8"))
    if os.environ.get("VERCEL"):
        seed_material = ":".join(
            [
                os.environ.get("VERCEL_PROJECT_ID", ""),
                os.environ.get("VERCEL_GIT_REPO_ID", ""),
                get_demo_password(),
                "fernet",
            ]
        )
        derived = base64.urlsafe_b64encode(hashlib.sha256(seed_material.encode("utf-8")).digest())
        return Fernet(derived)
    key_file = get_runtime_data_dir() / ".wellbeing_fernet.key"
    if key_file.exists():
        raw_key = key_file.read_bytes().strip()
    else:
        raw_key = Fernet.generate_key()
        key_file.write_bytes(raw_key)
    return Fernet(raw_key)


def encrypt_note(note: str | None) -> str | None:
    if note is None or note.strip() == "":
        return None
    token = get_fernet().encrypt(note.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_note(note_encrypted: str | None) -> str | None:
    if not note_encrypted:
        return None
    plain = get_fernet().decrypt(note_encrypted.encode("utf-8"))
    return plain.decode("utf-8")
