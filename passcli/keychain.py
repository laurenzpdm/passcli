from __future__ import annotations

import getpass
import subprocess

SERVICE = "passcli-vault-master"


def _account() -> str:
    return getpass.getuser()


def store(password: str) -> None:
    account = _account()
    # Clear any existing entry first so re-enabling doesn't collide.
    subprocess.run(
        ["security", "delete-generic-password", "-a", account, "-s", SERVICE],
        capture_output=True,
    )
    subprocess.run(
        [
            "security",
            "add-generic-password",
            "-a", account,
            "-s", SERVICE,
            "-w", password,
            "-A",  # allow any locally-run process under this account to read it
            "-U",
        ],
        check=True,
        capture_output=True,
    )


def retrieve() -> str | None:
    account = _account()
    result = subprocess.run(
        ["security", "find-generic-password", "-a", account, "-s", SERVICE, "-w"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout.rstrip("\n") or None


def remove() -> None:
    account = _account()
    subprocess.run(
        ["security", "delete-generic-password", "-a", account, "-s", SERVICE],
        capture_output=True,
    )


def is_enabled() -> bool:
    return retrieve() is not None
