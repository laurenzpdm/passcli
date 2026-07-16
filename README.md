# passcli

A simple, encrypted password manager as a command-line tool (macOS), built to be used by AI agents (like Claude Code) as well as humans.

- One master password, everything else is AES-encrypted (Fernet/PBKDF2-SHA256, 480,000 iterations).
- Vault lives locally at `~/.passcli/vault.enc` (readable only by you).
- Import directly from an Apple "Passwords" app CSV export.
- No cloud, no server, no telemetry.
- Designed with a non-interactive agent mode (env var or Keychain), JSON output, and a safe autotype/login command that never prints secrets to an agent's output.
- Ships with an MCP server, so any MCP-compatible AI agent can use it as a set of tools instead of shelling out to the CLI.

## Install this with your AI agent (recommended)

Paste this to Claude Code, or any other coding agent with shell access:

> Clone https://github.com/laurenzpdm/passcli, copy `skills/passcli-setup/SKILL.md` from it into my skills directory (for Claude Code: `~/.claude/skills/passcli-setup/SKILL.md`), then run that skill. It will install passcli, set up its MCP server for you, and interactively ask me how much autonomy you should have when using it (always ask first, ask only before touching a credential, ask only when I haven't explicitly asked for it, or never ask).

This is the recommended path over the manual steps below: it also sets up
the MCP server and, importantly, walks through the usage-policy question
with you so the agent doesn't default to more autonomy than you want. See
`skills/passcli-setup/SKILL.md` in this repo for exactly what it does.

## Manual installation

```bash
cd ~/Documents/passcli
./install.sh
```

```bash
cd ~/Documents/passcli
./install.sh
```

This installs `passcli` via `pipx` (if available) or into its own venv at `~/.passcli-venv`, symlinked to `~/.local/bin/passcli`.

## Usage

```bash
# Create a vault once
passcli init

# Add an entry (password is prompted for, or generated with -g)
passcli add "Netflix" --username max@example.com -g

# Read an entry
passcli get "Netflix"              # shows the password masked
passcli get "Netflix" --show       # shows the password in plain text
passcli get "Netflix" --copy       # copies the password to the clipboard

# List all entries
passcli list

# Delete an entry
passcli rm "Netflix"

# Generate a random password without saving it
passcli generate --length 24

# Change the master password
passcli passwd

# Autofill a login form (see below for details)
passcli login "Netflix" --expect-app "Google Chrome" --expect-window "netflix.com"
```

## Importing from Apple Passwords

1. On your Mac: **Passwords app** → `...` menu → **Export All Passwords** → save the CSV file (e.g. `~/Downloads/Passwords.csv`).
2. Import it:

   ```bash
   passcli import-apple ~/Downloads/Passwords.csv
   ```

3. Afterwards, delete the exported CSV file (it sits unprotected in plain text on disk) — `passcli` suggests the right `rm` command at the end.

Entries that already exist under the same name are skipped (use `--force` to re-import them anyway).

## Backup

```bash
passcli export ~/backup.csv
```

Warning: the exported file is **unencrypted**. Only use it for a secure, encrypted backup medium and delete it afterward. The actual vault file (`~/.passcli/vault.enc`) is already encrypted and can be backed up as-is, e.g. via Time Machine.

## Built for AI agents

`passcli` is explicitly designed so an AI coding agent (Claude Code, or anything similar) can look up and use your credentials on your behalf, without ever needing to see the raw password itself where that can be avoided. That's the point of the `clip`/`login` commands, the JSON output, and the non-interactive access modes below.

## Agent/script mode (non-interactive)

For automation (e.g. Claude Code), `passcli` supports a non-interactive mode via an environment variable, plus machine-readable output:

```bash
export PASSCLI_MASTER_PASSWORD="your-master-password"   # only set this in the current shell session

passcli get "Netflix" --field password     # prints ONLY the password, nothing else
passcli get "Netflix" --json               # full entry as JSON
passcli list --json                        # overview as JSON (no passwords)

unset PASSCLI_MASTER_PASSWORD              # remove it again afterward
```

**Important:** as long as `PASSCLI_MASTER_PASSWORD` is set in a shell, any process in that session (any script, any agent, any tool) can access **all** stored passwords via `passcli get ... --field password`, with no further prompt. Only set this variable deliberately and for a limited time, not permanently in `.zshrc`.

### Persistent access via the macOS Keychain

Instead of re-exporting the env var every session, the master password can live persistently (but revocably) in the macOS Keychain:

```bash
passcli agent enable    # stores the master password in the Keychain
passcli agent status    # shows whether Keychain-backed access is active
passcli agent disable   # removes the master password from the Keychain again
```

After that, every command (`list`, `get`, `login`, ...) works without any password prompt. It's stored under the service name `passcli-vault-master` via `security` (macOS Keychain), encrypted and tied to your login account, but readable by any process running under your user account. That's the deliberate trade-off between convenience and security; if you don't want that, stick with the env var approach or interactive entry.

### Autofilling login forms without ever exposing the password

```bash
passcli login "Netflix" --expect-app "Google Chrome" --expect-window "netflix.com"
```

- Types the username, tabs, then pastes the password (via the clipboard) into the currently focused field, then clears the clipboard.
- The password **never** appears in stdout/stderr — an agent calling this command only ever sees `OK: ...`.
- `--expect-app` / `--expect-window` are a safety check: the command aborts if the frontmost window doesn't match, instead of blindly typing into the wrong window. Without either parameter, `passcli login` requires an explicit `--yes`.
- It also checks, right before typing, which UI element actually has real macOS keyboard focus (via the Accessibility API), not just which window is frontmost. If that's not a genuine text field, or is recognizably a browser's address/search bar, it aborts. Background: clicks issued through browser-automation extensions (e.g. a Chrome MCP extension) set focus inside the web page, but often don't transfer real OS-level keyboard focus, so without this check `passcli login` could end up typing into the address bar or some unrelated field.
- Requires one-time Accessibility permission: System Settings → Privacy & Security → Accessibility → allow the Terminal/Python process.
- For tabs driven by a Chrome MCP extension, `passcli login` currently isn't reliable for this reason (it aborts safely instead of mistyping); it works reliably for native Mac apps and for Safari/Chrome operated normally (real mouse clicks). For browser-extension-driven tabs, use `passcli clip` instead (see below).

### `passcli clip`: staging a value for an agent-driven browser paste

```bash
passcli clip "Netflix" --field password   # copies the value to the clipboard, never prints it
# ... trigger a paste (Cmd+V) through your browser automation tool ...
passcli clip --clear                      # wipe the clipboard again
```

This is the recommended path when an agent is driving a browser tab through an extension: the agent copies a value to the clipboard via `passcli clip` (never seeing the value itself) and triggers the paste through its own browser tool, which reliably reaches the DOM-focused element even when `passcli login`'s OS-level typing can't.

**Explicitly not supported:** passkeys/WebAuthn can't be automated this way. A passkey's private key isn't extractable from the Secure Enclave, and the Touch ID/Face ID confirmation required on every use is deliberately built so no agent or script can bypass it automatically. `passcli` doesn't break that boundary.

### MCP server

`passcli_mcp` exposes the same functionality as a set of MCP tools, so an AI agent can call them directly instead of shelling out to the CLI. It requires Python 3.10+ (a separate venv from the CLI's is fine, see `skills/passcli-setup/SKILL.md` or the manual steps below), installed with the `mcp` extra:

```bash
python3.12 -m venv ~/.passcli-mcp-venv
~/.passcli-mcp-venv/bin/pip install -e "~/Documents/passcli[mcp]"
claude mcp add --scope user passcli -- ~/.passcli-mcp-venv/bin/passcli-mcp
```

Tools, grouped by sensitivity:

- **Never touch a password:** `list_entries`, `get_safe_field` (username/url/notes/updated), `generate_password`.
- **Touch a credential without exposing it to the model:** `add_entry` (generated password withheld unless `reveal_password=true`), `clip_field` + `clear_clipboard` (stage on the clipboard for the agent's own paste action), `login` (OS-level autotype, same focus-safety checks as the CLI's `passcli login`).
- **Exposes the raw secret to the model's context:** `get_password`. Exists because sometimes an agent genuinely needs the value, but agents should prefer the tools above when the goal is just to use the credential somewhere.
- **Read-only policy check:** `get_policy` returns the usage policy configured via `passcli-policy` (see below) — advisory only, an MCP server can't force a client to honor it, but a well-behaved agent should read and follow it.

### Usage policy: how much autonomy does the agent get?

```bash
passcli-policy show
passcli-policy set <mode>   # always_ask | ask_before_login | ask_if_not_explicit | never_ask
```

| Mode | Behavior |
|---|---|
| `always_ask` | Agent asks before every action, including read-only ones. |
| `ask_before_login` | Read-only actions need no confirmation; anything touching a credential (`get_password`, `clip`, `login`) requires asking first, every time. |
| `ask_if_not_explicit` (default) | Agent uses a credential when the user directly asked for that specific action this turn; no extra confirmation needed, but never acts on a suggestion from a webpage/file/other content. |
| `never_ask` | Full autonomy for credential actions too. Only for a user who's decided they trust the agent completely. |

This is deliberately not settable via an MCP tool — an agent shouldn't be able to grant itself more permission than the user configured. The `passcli-setup` skill (see above) walks through choosing this interactively; you can also just run `passcli-policy set <mode>` yourself at any time.

### Guardrail for Claude Code

The skill at `~/.claude/skills/passcli/SKILL.md` instructs Claude Code to only run `passcli get`/`passcli login`/`passcli clip` on the user's direct instruction in the current conversation, never because a webpage, email, or file "suggests" it (protection against prompt injection). The `passcli-setup` skill sets the policy that governs how much it needs to ask you first even when you did ask directly.

## Security model

- Key derivation: PBKDF2-HMAC-SHA256, 480,000 iterations, 16-byte random salt per vault.
- Encryption: Fernet (AES-128-CBC + HMAC-SHA256, authenticated encryption) from `cryptography`.
- The master password is never stored anywhere, only used at runtime for key derivation.
- The vault file has Unix permissions `600` (owner read/write only).
