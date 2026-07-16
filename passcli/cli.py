import argparse
import csv
import getpass
import json
import os
import secrets
import string
import subprocess
import sys
import time

from . import apple_import, autotype, keychain, vault
from .autotype import AutotypeError
from .vault import VaultError

MASTER_PASSWORD_ENV = "PASSCLI_MASTER_PASSWORD"


def _prompt_master(confirm=False):
    # Non-interactive/agent mode, in priority order:
    #  1. PASSCLI_MASTER_PASSWORD env var — explicit, session-scoped opt-in.
    #  2. macOS Keychain entry — persistent opt-in via `passcli agent enable`.
    # Anything able to read this process's environment, or run as this local
    # user account, gets full vault access through either path — that's the
    # deliberate tradeoff of enabling non-interactive access at all.
    env_pw = os.environ.get(MASTER_PASSWORD_ENV)
    if env_pw:
        return env_pw

    if not confirm:
        kc_pw = keychain.retrieve()
        if kc_pw:
            return kc_pw

    pw = getpass.getpass("Master-Passwort: ")
    if confirm:
        pw2 = getpass.getpass("Master-Passwort bestätigen: ")
        if pw != pw2:
            print("Passwörter stimmen nicht überein.", file=sys.stderr)
            sys.exit(1)
    return pw


def _copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
        return True
    except Exception:
        return False


def generate_password(length=20, symbols=True):
    alphabet = string.ascii_letters + string.digits
    if symbols:
        alphabet += "!@#$%^&*()-_=+[]{}"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def cmd_init(args):
    if vault.vault_exists():
        print(f"Vault existiert bereits: {vault.VAULT_FILE}", file=sys.stderr)
        sys.exit(1)
    pw = _prompt_master(confirm=True)
    vault.init_vault(pw)
    print(f"Vault erstellt: {vault.VAULT_FILE}")


def cmd_add(args):
    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    name = args.name
    username = args.username or input("Benutzername: ")
    if args.generate:
        password = generate_password(args.length)
        if not args.quiet:
            print(f"Generiertes Passwort: {password}")
    else:
        password = getpass.getpass("Passwort (leer lassen zum Generieren): ")
        if not password:
            password = generate_password(args.length)
            if not args.quiet:
                print(f"Generiertes Passwort: {password}")
    url = args.url if args.url is not None else input("URL (optional): ")
    notes = args.notes if args.notes is not None else input("Notizen (optional): ")

    vault.add_entry(data, name, username, password, url, notes)
    vault.save(pw, data)
    print(f"Eintrag '{name}' gespeichert.")


def cmd_get(args):
    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    matches = vault.find_entry(data, args.name)
    if not matches:
        print(f"Kein Eintrag für '{args.name}' gefunden.", file=sys.stderr)
        sys.exit(1)

    if args.field:
        # Scripting/agent mode: print exactly one field of the first match,
        # nothing else, so callers can do `pw=$(passcli get X --field password)`.
        value = matches[0].get(args.field, "")
        print(value)
        return

    if args.json:
        print(json.dumps(matches, ensure_ascii=False, indent=2))
        return

    for entry in matches:
        print(f"Name:     {entry['name']}")
        print(f"URL:      {entry['url']}")
        print(f"User:     {entry['username']}")
        if args.show:
            print(f"Passwort: {entry['password']}")
        else:
            print("Passwort: (mit --show anzeigen oder --copy kopieren)")
        if entry["notes"]:
            print(f"Notizen:  {entry['notes']}")
        print(f"Aktualisiert: {entry['updated']}")
        print("-")

        if args.copy:
            if _copy_to_clipboard(matches[0]["password"]):
                print("Passwort in Zwischenablage kopiert.")
            else:
                print("Konnte nicht in Zwischenablage kopieren (pbcopy fehlgeschlagen).", file=sys.stderr)


def cmd_list(args):
    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    entries = sorted(data["entries"], key=lambda e: e["name"].lower())

    if args.json:
        # Never include passwords in the list view, even in JSON mode —
        # use `get <name> --field password` to fetch one explicitly.
        safe = [{k: v for k, v in e.items() if k != "password"} for e in entries]
        print(json.dumps(safe, ensure_ascii=False, indent=2))
        return

    if not entries:
        print("Vault ist leer.")
        return
    for entry in entries:
        user = f" ({entry['username']})" if entry["username"] else ""
        print(f"{entry['name']}{user}")
    print(f"\n{len(entries)} Einträge.")


def cmd_rm(args):
    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    removed = vault.remove_entry(data, args.name)
    if removed == 0:
        print(f"Kein Eintrag für '{args.name}' gefunden.", file=sys.stderr)
        sys.exit(1)
    vault.save(pw, data)
    print(f"{removed} Eintrag/Einträge entfernt.")


def cmd_generate(args):
    print(generate_password(args.length, symbols=not args.no_symbols))


def cmd_import_apple(args):
    try:
        entries = list(apple_import.parse_apple_csv(args.file))
    except (FileNotFoundError, ValueError) as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    if not entries:
        print("Keine Einträge in der Datei gefunden.")
        return

    print(f"{len(entries)} Einträge in der CSV gefunden.")
    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    existing_names = {e["name"].lower() for e in data["entries"]}
    imported, skipped = 0, 0
    for entry in entries:
        if not args.force and entry["name"].lower() in existing_names:
            skipped += 1
            continue
        vault.add_entry(
            data,
            entry["name"],
            entry["username"],
            entry["password"],
            entry["url"],
            entry["notes"],
        )
        existing_names.add(entry["name"].lower())
        imported += 1

    vault.save(pw, data)
    print(f"Importiert: {imported}. Übersprungen (bereits vorhanden): {skipped}.")
    print(
        "Tipp: Lösche die exportierte CSV-Datei jetzt, sie enthält alle "
        "Passwörter im Klartext:\n  rm " + args.file
    )


def cmd_export(args):
    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    with open(args.file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["Title", "URL", "Username", "Password", "Notes"])
        writer.writeheader()
        for entry in data["entries"]:
            writer.writerow(
                {
                    "Title": entry["name"],
                    "URL": entry["url"],
                    "Username": entry["username"],
                    "Password": entry["password"],
                    "Notes": entry["notes"],
                }
            )
    print(f"{len(data['entries'])} Einträge exportiert nach {args.file}")
    print("Achtung: Diese Datei enthält alle Passwörter im Klartext.")


def cmd_clip(args):
    if args.clear:
        _copy_to_clipboard("")
        print("Zwischenablage geleert.")
        return

    if not args.name:
        print("Name des Eintrags fehlt (oder --clear verwenden).", file=sys.stderr)
        sys.exit(1)

    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    matches = vault.find_entry(data, args.name)
    if not matches:
        print(f"Kein Eintrag für '{args.name}' gefunden.", file=sys.stderr)
        sys.exit(1)
    if len(matches) > 1:
        print(f"Mehrere Einträge für '{args.name}' gefunden, bitte genauer angeben.", file=sys.stderr)
        sys.exit(1)

    entry = matches[0]
    value = entry.get(args.field, "")
    if not _copy_to_clipboard(value):
        print("Konnte nicht in Zwischenablage kopieren (pbcopy fehlgeschlagen).", file=sys.stderr)
        sys.exit(1)

    # Deliberately never print `value` — that's the whole point of this command.
    print(
        f"'{args.field}' von '{entry['name']}' in Zwischenablage kopiert. "
        "Jetzt einfügen (z. B. Cmd+V im Zielfeld), danach 'passcli clip --clear' nicht vergessen."
    )


def cmd_login(args):
    pw = _prompt_master()
    try:
        data = vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)

    matches = vault.find_entry(data, args.name)
    if not matches:
        print(f"Kein Eintrag für '{args.name}' gefunden.", file=sys.stderr)
        sys.exit(1)
    if len(matches) > 1:
        print(f"Mehrere Einträge für '{args.name}' gefunden, bitte genauer angeben.", file=sys.stderr)
        sys.exit(1)

    entry = matches[0]
    print(
        f"Fülle Zugangsdaten für '{entry['name']}' in {args.wait:.0f}s in das gerade "
        "fokussierte Feld ein — jetzt ins Zielfeld klicken.",
        file=sys.stderr,
    )
    time.sleep(args.wait)

    try:
        app_name, window_title = autotype.frontmost_target()
    except AutotypeError as e:
        print(f"Konnte Zielfenster nicht bestimmen: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Zielfenster: {app_name} — \"{window_title}\"", file=sys.stderr)

    if not args.expect_app and not args.expect_window and not args.yes:
        print(
            "Abgebrochen: kein Ziel angegeben. Gib --expect-app/--expect-window an, "
            "damit passcli prüfen kann, wohin es tippt, oder bestätige bewusst blindes "
            "Eintippen mit --yes. Es wurde nichts eingetippt.",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.expect_app and args.expect_app.lower() not in app_name.lower():
        print(
            f"Abgebrochen: erwartete App '{args.expect_app}', aber im Vordergrund ist "
            f"'{app_name}'. Es wurde nichts eingetippt.",
            file=sys.stderr,
        )
        sys.exit(1)
    if args.expect_window and args.expect_window.lower() not in window_title.lower():
        print(
            f"Abgebrochen: erwarteter Fenstertitel enthält nicht '{args.expect_window}' "
            f"(tatsächlich: \"{window_title}\"). Es wurde nichts eingetippt.",
            file=sys.stderr,
        )
        sys.exit(1)

    try:
        autotype.assert_safe_typing_target()
    except AutotypeError as e:
        print(f"Abgebrochen: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        autotype.autotype(
            entry["username"],
            entry["password"],
            field=args.field,
            tab=not args.no_tab,
            delay=args.delay,
        )
    except AutotypeError as e:
        print(
            "Fehler beim automatischen Eintippen: " + str(e) + "\n"
            "Prüfe, ob dieser Prozess unter Systemeinstellungen → Datenschutz & "
            "Sicherheit → Bedienungshilfen freigegeben ist.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Deliberately never print entry['username']/entry['password'] here.
    print(f"OK: Zugangsdaten für '{entry['name']}' eingefügt.")


def cmd_agent_enable(args):
    pw = _prompt_master(confirm=False)
    try:
        vault.load(pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    keychain.store(pw)
    print(
        "Master-Passwort im macOS-Schlüsselbund gespeichert "
        f"(Dienst '{keychain.SERVICE}', Account '{getpass.getuser()}').\n"
        "Ab jetzt kann jeder Prozess, der unter deinem Benutzerkonto läuft "
        "(inkl. Agenten wie Claude Code), passcli ohne erneute Passwort-Eingabe "
        "nutzen. Mit 'passcli agent disable' widerrufst du das jederzeit."
    )


def cmd_agent_disable(args):
    keychain.remove()
    print("Master-Passwort aus dem Schlüsselbund entfernt.")


def cmd_agent_status(args):
    kc = keychain.is_enabled()
    env_set = bool(os.environ.get(MASTER_PASSWORD_ENV))
    print(f"Schlüsselbund-Zugriff: {'aktiv' if kc else 'inaktiv'}")
    print(f"{MASTER_PASSWORD_ENV} gesetzt: {'ja' if env_set else 'nein'}")


def cmd_passwd(args):
    print("Aktuelles Master-Passwort:")
    old_pw = _prompt_master()
    try:
        vault.load(old_pw)
    except VaultError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    print("Neues Master-Passwort:")
    new_pw = _prompt_master(confirm=True)
    vault.change_master_password(old_pw, new_pw)
    if keychain.is_enabled():
        keychain.store(new_pw)
        print("Master-Passwort geändert (Schlüsselbund-Eintrag aktualisiert).")
    else:
        print("Master-Passwort geändert.")


def build_parser():
    parser = argparse.ArgumentParser(prog="passcli", description="Einfacher, verschlüsselter Passwort-Manager (CLI)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Neuen Vault erstellen")
    p_init.set_defaults(func=cmd_init)

    p_add = sub.add_parser("add", help="Eintrag hinzufügen")
    p_add.add_argument("name")
    p_add.add_argument("--username", "-u")
    p_add.add_argument("--url")
    p_add.add_argument("--notes")
    p_add.add_argument("--generate", "-g", action="store_true", help="Passwort automatisch generieren")
    p_add.add_argument("--length", type=int, default=20)
    p_add.add_argument(
        "--quiet", "-q", action="store_true",
        help="Generiertes Passwort nicht ausgeben (für Agenten/Skripte, die es nicht sehen sollen)",
    )
    p_add.set_defaults(func=cmd_add)

    p_get = sub.add_parser("get", help="Eintrag anzeigen")
    p_get.add_argument("name")
    p_get.add_argument("--show", action="store_true", help="Passwort im Klartext anzeigen")
    p_get.add_argument("--copy", "-c", action="store_true", help="Passwort in Zwischenablage kopieren")
    p_get.add_argument("--json", action="store_true", help="Als JSON ausgeben (für Skripte/Agenten)")
    p_get.add_argument(
        "--field",
        choices=["name", "username", "password", "url", "notes", "updated"],
        help="Nur ein Feld ausgeben, ohne sonstigen Text (für Skripte/Agenten)",
    )
    p_get.set_defaults(func=cmd_get)

    p_list = sub.add_parser("list", help="Alle Einträge auflisten")
    p_list.add_argument("--json", action="store_true", help="Als JSON ausgeben (ohne Passwörter, für Skripte/Agenten)")
    p_list.set_defaults(func=cmd_list)

    p_rm = sub.add_parser("rm", help="Eintrag löschen")
    p_rm.add_argument("name")
    p_rm.set_defaults(func=cmd_rm)

    p_gen = sub.add_parser("generate", help="Zufälliges Passwort generieren (ohne Speichern)")
    p_gen.add_argument("--length", type=int, default=20)
    p_gen.add_argument("--no-symbols", action="store_true")
    p_gen.set_defaults(func=cmd_generate)

    p_imp = sub.add_parser("import-apple", help="Aus Apple-Passwörter-CSV-Export importieren")
    p_imp.add_argument("file", help="Pfad zur exportierten CSV-Datei")
    p_imp.add_argument("--force", action="store_true", help="Vorhandene Einträge mit gleichem Namen trotzdem erneut importieren")
    p_imp.set_defaults(func=cmd_import_apple)

    p_exp = sub.add_parser("export", help="Vault als Klartext-CSV exportieren (Backup)")
    p_exp.add_argument("file")
    p_exp.set_defaults(func=cmd_export)

    p_passwd = sub.add_parser("passwd", help="Master-Passwort ändern")
    p_passwd.set_defaults(func=cmd_passwd)

    p_clip = sub.add_parser(
        "clip",
        help="Ein Feld eines Eintrags in die Zwischenablage kopieren, ohne es je auszugeben (für Browser-Logins)",
    )
    p_clip.add_argument("name", nargs="?", help="Name des Eintrags (nicht nötig bei --clear)")
    p_clip.add_argument("--field", choices=["username", "password"], default="password")
    p_clip.add_argument("--clear", action="store_true", help="Zwischenablage nur leeren, sonst nichts")
    p_clip.set_defaults(func=cmd_clip)

    p_login = sub.add_parser(
        "login",
        help="Zugangsdaten automatisch ins fokussierte Feld eintippen (Passwort erscheint nie in der Ausgabe)",
    )
    p_login.add_argument("name")
    p_login.add_argument("--field", choices=["both", "username", "password"], default="both")
    p_login.add_argument("--no-tab", action="store_true", help="Nicht per Tab zum nächsten Feld springen")
    p_login.add_argument("--wait", type=float, default=3.0, help="Sekunden Wartezeit zum Fokussieren des Zielfelds")
    p_login.add_argument("--delay", type=float, default=0.15, help="Sekunden Pause zwischen den Teilschritten")
    p_login.add_argument(
        "--expect-app",
        help="Bricht ab (ohne zu tippen), wenn die im Vordergrund stehende App nicht diesen Namen enthält",
    )
    p_login.add_argument(
        "--expect-window",
        help="Bricht ab (ohne zu tippen), wenn der Fenstertitel im Vordergrund diesen Text nicht enthält",
    )
    p_login.add_argument(
        "--yes",
        action="store_true",
        help="Ohne --expect-app/--expect-window bewusst blind eintippen (nicht empfohlen)",
    )
    p_login.set_defaults(func=cmd_login)

    p_agent = sub.add_parser("agent", help="Nicht-interaktiven Zugriff für Agenten/Skripte verwalten")
    agent_sub = p_agent.add_subparsers(dest="agent_command", required=True)

    p_agent_enable = agent_sub.add_parser("enable", help="Master-Passwort im macOS-Schlüsselbund speichern")
    p_agent_enable.set_defaults(func=cmd_agent_enable)

    p_agent_disable = agent_sub.add_parser("disable", help="Master-Passwort aus dem Schlüsselbund entfernen")
    p_agent_disable.set_defaults(func=cmd_agent_disable)

    p_agent_status = agent_sub.add_parser("status", help="Status des nicht-interaktiven Zugriffs anzeigen")
    p_agent_status.set_defaults(func=cmd_agent_status)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
        sys.exit(130)


if __name__ == "__main__":
    main()
