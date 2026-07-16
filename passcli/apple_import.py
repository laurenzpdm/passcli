import csv
from pathlib import Path

# Apple's "Passwords" app (macOS 15+) exports CSV with headers like:
# Title,URL,Username,Password,Notes,OTPAuth
# Older iCloud Keychain / Safari exports use: Title,URL,Username,Password,Notes
# We match column names case-insensitively so both work.

FIELD_ALIASES = {
    "name": ["title", "name"],
    "url": ["url", "website"],
    "username": ["username", "user", "email"],
    "password": ["password"],
    "notes": ["notes", "note"],
}


def _find_key(fieldnames, aliases):
    lower_map = {f.lower(): f for f in fieldnames}
    for alias in aliases:
        if alias in lower_map:
            return lower_map[alias]
    return None


def parse_apple_csv(path: str):
    """Parse an Apple Passwords CSV export and yield entry dicts."""
    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"Datei nicht gefunden: {p}")

    with p.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return
        cols = {key: _find_key(reader.fieldnames, aliases) for key, aliases in FIELD_ALIASES.items()}
        if cols["name"] is None or cols["password"] is None:
            raise ValueError(
                "CSV-Format nicht erkannt. Erwartete Spalten: Title/URL/Username/Password/Notes."
            )

        for row in reader:
            name = (row.get(cols["name"]) or "").strip()
            password = (row.get(cols["password"]) or "").strip()
            if not name and not password:
                continue
            yield {
                "name": name or "(ohne Titel)",
                "url": (row.get(cols["url"]) or "").strip() if cols["url"] else "",
                "username": (row.get(cols["username"]) or "").strip() if cols["username"] else "",
                "password": password,
                "notes": (row.get(cols["notes"]) or "").strip() if cols["notes"] else "",
            }
