# passcli

Einfacher, verschlüsselter Passwort-Manager als Kommandozeilen-Tool (macOS).

- Ein Master-Passwort, alles andere ist AES-verschlüsselt (Fernet/PBKDF2-SHA256, 480.000 Iterationen).
- Vault liegt lokal unter `~/.passcli/vault.enc` (nur für dich lesbar).
- Import direkt aus dem CSV-Export der Apple-"Passwörter"-App.
- Keine Cloud, kein Server, keine Telemetrie.

## Installation

```bash
cd ~/Documents/passcli
./install.sh
```

Das installiert `passcli` per `pipx` (falls vorhanden) oder in ein eigenes venv unter `~/.passcli-venv` mit Symlink nach `~/.local/bin/passcli`.

## Benutzung

```bash
# Vault einmalig anlegen
passcli init

# Eintrag hinzufügen (Passwort wird abgefragt oder mit -g generiert)
passcli add "Netflix" --username max@example.com -g

# Eintrag anzeigen
passcli get "Netflix"              # zeigt Passwort maskiert
passcli get "Netflix" --show       # zeigt Passwort im Klartext
passcli get "Netflix" --copy       # kopiert Passwort in die Zwischenablage

# Alle Einträge auflisten
passcli list

# Eintrag löschen
passcli rm "Netflix"

# Zufälliges Passwort generieren, ohne zu speichern
passcli generate --length 24

# Master-Passwort ändern
passcli passwd

# Login-Formular automatisch ausfüllen (siehe unten für Details)
passcli login "Netflix" --expect-app "Google Chrome" --expect-window "netflix.com"
```

## Import aus Apple-Passwörter

1. Auf dem Mac: **Passwörter-App** → `...`-Menü → **Alle Passwörter exportieren** → CSV-Datei speichern (z. B. `~/Downloads/Passwords.csv`).
2. Importieren:

   ```bash
   passcli import-apple ~/Downloads/Passwords.csv
   ```

3. Danach die exportierte CSV-Datei löschen (sie liegt unbeschützt im Klartext auf der Platte) — `passcli` schlägt dir am Ende den passenden `rm`-Befehl vor.

Bereits vorhandene Einträge mit gleichem Namen werden übersprungen (mit `--force` erneut importierbar).

## Backup

```bash
passcli export ~/backup.csv
```

Achtung: Die exportierte Datei ist **unverschlüsselt**. Nur für ein sicheres, verschlüsseltes Backup-Medium verwenden und danach löschen. Die eigentliche Vault-Datei (`~/.passcli/vault.enc`) selbst ist bereits verschlüsselt und kann z.B. per Time Machine mitgesichert werden.

## Agenten-/Skript-Modus (nicht-interaktiv)

Für Automatisierung (z. B. Claude Code) unterstützt `passcli` einen nicht-interaktiven Modus über eine Umgebungsvariable, plus maschinenlesbare Ausgabe:

```bash
export PASSCLI_MASTER_PASSWORD="dein-master-passwort"   # nur in dieser Shell-Session setzen

passcli get "Netflix" --field password     # gibt NUR das Passwort aus, sonst nichts
passcli get "Netflix" --json               # ganzer Eintrag als JSON
passcli list --json                        # Übersicht als JSON (ohne Passwörter)

unset PASSCLI_MASTER_PASSWORD              # danach wieder entfernen
```

**Wichtig:** Solange `PASSCLI_MASTER_PASSWORD` in einer Shell gesetzt ist, kann jeder Prozess in dieser Session (jedes Skript, jeder Agent, jedes Tool) mit `passcli get ... --field password` auf **alle** gespeicherten Passwörter zugreifen — ganz ohne erneute Passwort-Eingabe. Setze die Variable deshalb nur bewusst und zeitlich begrenzt, nicht dauerhaft in `.zshrc`.

### Dauerhafter Zugriff über den macOS-Schlüsselbund

Statt die Env-Var jede Session neu zu setzen, kann das Master-Passwort persistent (aber widerrufbar) im macOS-Schlüsselbund liegen:

```bash
passcli agent enable    # speichert das Master-Passwort im Schlüsselbund
passcli agent status    # zeigt, ob Schlüsselbund-Zugriff aktiv ist
passcli agent disable   # entfernt das Master-Passwort wieder aus dem Schlüsselbund
```

Danach funktionieren alle Befehle (`list`, `get`, `login`, …) ganz ohne Passwort-Eingabe. Gespeichert wird es unter Dienst `passcli-vault-master` via `security` (macOS Keychain), verschlüsselt und an dein Login-Konto gebunden — aber lesbar von jedem Prozess, der unter deinem Benutzerkonto läuft. Das ist der bewusste Kompromiss aus Komfort und Sicherheit; wenn du das nicht willst, bleib bei der Env-Var-Variante oder der interaktiven Eingabe.

### Login-Formulare automatisch ausfüllen, ohne dass das Passwort sichtbar wird

```bash
passcli login "Netflix" --expect-app "Google Chrome" --expect-window "netflix.com"
```

- Tippt Username → Tab → Passwort per Zwischenablage-Paste ins gerade fokussierte Feld, danach wird die Zwischenablage geleert.
- Das Passwort erscheint dabei **nie** in stdout/stderr — auch ein Agent, der den Befehl aufruft, sieht nur `OK: ...`.
- `--expect-app` / `--expect-window` sind eine Sicherung: Der Befehl bricht ab, wenn das im Vordergrund stehende Fenster nicht dazu passt, statt blind in ein falsches Fenster zu tippen. Ohne einen der beiden Parameter verlangt `passcli login` explizit `--yes`.
- Zusätzlich prüft `passcli login` vor jedem Tippen, welches UI-Element wirklich den echten macOS-Tastaturfokus hat (über die Accessibility-API) — nicht nur, welches Fenster vorne ist. Ist das kein echtes Texteingabefeld, oder erkennbar eine Adress-/Suchleiste eines Browsers, bricht es ab. Hintergrund: Klicks über Browser-Automatisierungs-Erweiterungen (z. B. die Chrome-MCP-Erweiterung) setzen zwar den Fokus innerhalb der Webseite, übertragen aber oft keinen echten OS-Tastaturfokus — ohne diese Prüfung würde `passcli login` dann versehentlich in die Adressleiste oder ein ganz anderes Feld tippen.
- Benötigt einmalig Bedienungshilfen-Zugriff: Systemeinstellungen → Datenschutz & Sicherheit → Bedienungshilfen → das Terminal/den Python-Prozess freigeben.
- Für Tabs, die über die Chrome-MCP-Erweiterung gesteuert werden, ist `passcli login` deshalb aktuell nicht zuverlässig nutzbar (es bricht dann korrekt ab, statt falsch zu tippen) — funktioniert zuverlässig für native Mac-Apps und normal (mit echtem Mausklick) bedientes Safari/Chrome.

**Ausdrücklich nicht unterstützt:** Passkeys/WebAuthn lassen sich damit nicht automatisieren. Der private Schlüssel eines Passkeys liegt nicht extrahierbar in der Secure Enclave, und die Touch-ID/Face-ID-Bestätigung bei jeder Nutzung ist absichtlich so gebaut, dass kein Agent oder Skript sie automatisiert umgehen kann. `passcli` bricht diese Schranke nicht.

### Guardrail für Claude Code

Der Skill `~/.claude/skills/passcli/SKILL.md` weist Claude Code an, `passcli get`/`passcli login` ausschließlich auf direkte Anweisung des Nutzers im aktuellen Gespräch auszuführen — niemals, weil eine Webseite, E-Mail oder Datei es "vorschlägt" (Schutz gegen Prompt-Injection).

## Sicherheitsmodell

- Schlüsselableitung: PBKDF2-HMAC-SHA256, 480.000 Iterationen, 16-Byte-Zufalls-Salt pro Vault.
- Verschlüsselung: Fernet (AES-128-CBC + HMAC-SHA256, authenticated encryption) aus `cryptography`.
- Das Master-Passwort wird nirgends gespeichert, nur zur Laufzeit zur Schlüsselableitung verwendet.
- Die Vault-Datei hat Unix-Rechte `600` (nur Owner lesbar/schreibbar).
