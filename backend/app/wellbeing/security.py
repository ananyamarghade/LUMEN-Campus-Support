import os
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet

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
    key_file = Path(__file__).resolve().parent.parent.parent.parent / "data" / ".wellbeing_fernet.key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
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
