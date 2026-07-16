import json
import os
import stat
import time
from pathlib import Path

from cryptography.fernet import InvalidToken

from . import crypto

VAULT_DIR = Path.home() / ".passcli"
VAULT_FILE = VAULT_DIR / "vault.enc"

CHECK_VALUE = "passcli-ok"


class VaultError(Exception):
    pass


def vault_exists() -> bool:
    return VAULT_FILE.exists()


def _secure_write(path: Path, data: bytes) -> None:
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def init_vault(password: str) -> None:
    if vault_exists():
        raise VaultError(f"Vault existiert bereits unter {VAULT_FILE}")
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(VAULT_DIR, stat.S_IRWXU)

    salt = crypto.new_salt()
    fernet = crypto.make_fernet(password, salt)
    data = {"check": CHECK_VALUE, "entries": []}
    token = fernet.encrypt(json.dumps(data).encode("utf-8"))
    _secure_write(VAULT_FILE, salt + token)


def load(password: str) -> dict:
    if not vault_exists():
        raise VaultError("Kein Vault gefunden. Erst 'passcli init' ausführen.")
    raw = VAULT_FILE.read_bytes()
    salt, token = raw[: crypto.SALT_SIZE], raw[crypto.SALT_SIZE :]
    fernet = crypto.make_fernet(password, salt)
    try:
        plaintext = fernet.decrypt(token)
    except InvalidToken as exc:
        raise VaultError("Falsches Master-Passwort oder beschädigter Vault.") from exc
    data = json.loads(plaintext)
    if data.get("check") != CHECK_VALUE:
        raise VaultError("Vault-Integritätsprüfung fehlgeschlagen.")
    return data


def save(password: str, data: dict) -> None:
    raw = VAULT_FILE.read_bytes()
    salt = raw[: crypto.SALT_SIZE]
    fernet = crypto.make_fernet(password, salt)
    token = fernet.encrypt(json.dumps(data).encode("utf-8"))
    _secure_write(VAULT_FILE, salt + token)


def change_master_password(old_password: str, new_password: str) -> None:
    data = load(old_password)
    salt = crypto.new_salt()
    fernet = crypto.make_fernet(new_password, salt)
    token = fernet.encrypt(json.dumps(data).encode("utf-8"))
    _secure_write(VAULT_FILE, salt + token)


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def find_entry(data: dict, name: str):
    matches = [e for e in data["entries"] if e["name"].lower() == name.lower()]
    return matches


def add_entry(data: dict, name: str, username: str, password: str, url: str = "", notes: str = "") -> None:
    data["entries"].append(
        {
            "name": name,
            "username": username,
            "password": password,
            "url": url,
            "notes": notes,
            "updated": now(),
        }
    )


def remove_entry(data: dict, name: str) -> int:
    before = len(data["entries"])
    data["entries"] = [e for e in data["entries"] if e["name"].lower() != name.lower()]
    return before - len(data["entries"])
