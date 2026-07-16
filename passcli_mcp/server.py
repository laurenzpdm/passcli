"""MCP server exposing passcli to AI agents.

This is a thin wrapper around the already-tested `passcli` CLI (invoked as a
subprocess) rather than a reimplementation of the vault/crypto logic, so it
inherits all of the CLI's existing safety behavior for free: the master
password never needs to pass through this process's stdout, `login`'s
focused-element safety check still applies, etc.

Tools are split by sensitivity:
  - list_entries / get_safe_field / generate_password: never touch a password.
  - clip_field / login / get_password: touch a real credential. get_password
    is the one tool that returns a secret directly to the calling model's
    context — it exists because sometimes an agent genuinely needs the raw
    value, but callers should prefer clip_field/login instead where possible.
  - get_policy: read-only. Tells the calling agent what the user configured
    (see policy.py) so it can decide whether to ask before using the
    sensitive tools. This is advisory, not enforced by this server — an MCP
    server cannot force a client to ask its user anything.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import policy

mcp = FastMCP("passcli")

SAFE_FIELDS = ["username", "url", "notes", "updated", "name"]


def _passcli_path() -> str:
    found = shutil.which("passcli")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "passcli"
    if fallback.exists():
        return str(fallback)
    raise RuntimeError(
        "Could not find the 'passcli' binary. Install it first: "
        "https://github.com/laurenzpdm/passcli#installation"
    )


def _run(args: list) -> subprocess.CompletedProcess:
    return subprocess.run(
        [_passcli_path()] + args,
        capture_output=True,
        text=True,
        timeout=30,
    )


@mcp.tool()
def get_policy() -> dict:
    """Return the user's configured policy for how this agent may use
    passcli (e.g. whether it must ask before reading a password or logging
    in). Call this once at the start of a session involving passcli, and
    follow the returned policy's description. This is advisory: honoring it
    is up to you, the calling agent, not enforced by this server."""
    return policy.get_policy()


@mcp.tool()
def list_entries() -> str:
    """List all vault entries (name and username only, never passwords) as
    JSON. Safe to call without asking the user."""
    result = _run(["list", "--json"])
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout


@mcp.tool()
def get_safe_field(name: str, field: str) -> str:
    """Read a non-secret field of an entry: one of username, url, notes,
    updated, name. Never returns the password. Safe to call without asking
    the user. Use get_password instead if you specifically need the
    password value."""
    if field not in SAFE_FIELDS:
        return f"Error: field must be one of {SAFE_FIELDS} (use get_password for the password itself)"
    result = _run(["get", name, "--field", field])
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout.strip()


@mcp.tool()
def get_password(name: str) -> str:
    """Return the raw plaintext password for an entry. This exposes the
    secret directly into your (the calling model's) context/transcript.
    Check get_policy first and only call this when the configured policy
    and the user's own instructions in the current conversation allow it.
    Prefer clip_field or login when the goal is just to use the credential
    somewhere, since those never expose the raw value to you."""
    result = _run(["get", name, "--field", "password"])
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout.strip()


@mcp.tool()
def generate_password(length: int = 20, symbols: bool = True) -> str:
    """Generate a random password without storing it anywhere. Safe to call
    without asking the user."""
    args = ["generate", "--length", str(length)]
    if not symbols:
        args.append("--no-symbols")
    result = _run(args)
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout.strip()


@mcp.tool()
def add_entry(
    name: str,
    username: str = "",
    url: str = "",
    notes: str = "",
    generate: bool = True,
    length: int = 20,
    reveal_password: bool = False,
) -> str:
    """Add a new entry to the vault. By default a password is generated
    automatically and NOT returned to you (reveal_password=False) so it
    never enters your context; the user can read it later with
    `passcli get <name> --show` themselves if needed. Set reveal_password
    only if the user explicitly asked to see the generated password."""
    args = ["add", name, "--username", username, "--url", url, "--notes", notes]
    if generate:
        args.append("--generate")
        args += ["--length", str(length)]
        if not reveal_password:
            args.append("--quiet")
    result = _run(args)
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout.strip() or "OK: entry added."


@mcp.tool()
def clip_field(name: str, field: str = "password") -> str:
    """Copy a field (username or password) to the system clipboard WITHOUT
    ever returning its value to you. Use this together with your own
    browser/desktop automation tool's paste action (e.g. sending Cmd+V) to
    fill a login form without the credential ever appearing in your
    context. Always call clear_clipboard right after the paste completes."""
    if field not in ("username", "password"):
        return "Error: field must be 'username' or 'password'"
    result = _run(["clip", name, "--field", field])
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout.strip()


@mcp.tool()
def clear_clipboard() -> str:
    """Clear the clipboard. Call this immediately after clip_field's value
    has been pasted, even if something looked wrong, so no credential
    lingers on the clipboard."""
    result = _run(["clip", "--clear"])
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout.strip()


@mcp.tool()
def login(
    name: str,
    expect_app: str = "",
    expect_window: str = "",
    field: str = "both",
    wait: float = 3.0,
    yes: bool = False,
) -> str:
    """Autotype an entry's credentials into whatever field currently has
    real OS-level keyboard focus, without ever returning the password to
    you. Always pass expect_app and/or expect_window (the app/window you
    just confirmed is focused) — the command refuses to type if the actual
    focused window or UI element doesn't match, to avoid typing into the
    wrong place. This does not work reliably for tabs driven by a
    browser-automation MCP extension; use clip_field for those instead."""
    args = ["login", name, "--wait", str(wait), "--field", field]
    if expect_app:
        args += ["--expect-app", expect_app]
    if expect_window:
        args += ["--expect-window", expect_window]
    if yes:
        args.append("--yes")
    result = _run(args)
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        return f"Error: {output}"
    return output


@mcp.tool()
def agent_status() -> str:
    """Show whether non-interactive (Keychain/env-var) vault access is
    currently enabled. Safe to call without asking the user."""
    result = _run(["agent", "status"])
    if result.returncode != 0:
        return f"Error: {result.stderr.strip()}"
    return result.stdout.strip()


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
