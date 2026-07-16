import subprocess
import time


class AutotypeError(Exception):
    pass


def _run_osascript(script: str) -> str:
    # Script goes over stdin ("osascript -"), never as a CLI argument —
    # arguments are visible to other local processes via `ps`, stdin isn't.
    result = subprocess.run(
        ["osascript", "-"],
        input=script.encode("utf-8"),
        capture_output=True,
    )
    if result.returncode != 0:
        raise AutotypeError(result.stderr.decode("utf-8", errors="replace").strip())
    return result.stdout.decode("utf-8", errors="replace").strip()


def frontmost_target() -> tuple:
    """Return (app_name, window_title) of whatever currently has keyboard
    focus. Used to sanity-check the typing target before any keystrokes go
    out — typing blind into whatever happens to be focused is exactly how
    autotype can land in the wrong place."""
    app_name = _run_osascript(
        'tell application "System Events" to get name of first application process whose frontmost is true'
    )
    try:
        window_title = _run_osascript(
            'tell application "System Events" to tell (first application process whose frontmost is true) '
            "to get name of front window"
        )
    except AutotypeError:
        window_title = ""
    return app_name, window_title


# Roles that can actually receive typed/pasted text. If the OS-focused
# element isn't one of these, something other than a real input field has
# focus and typing into it is meaningless or dangerous.
TYPEABLE_ROLES = {"AXTextField", "AXTextArea", "AXComboBox", "AXSecureTextField"}

# Substrings (checked case-insensitively) that identify a browser's own
# address/search bar rather than page content — typing a password there
# would send it to whatever URL is entered, or to a search engine.
ADDRESS_BAR_MARKERS = (
    "address", "adresse", "location", "suchleiste", "omnibox", "search bar",
)


def focused_element_info() -> tuple:
    """Return (role, subrole, description) of the element that actually has
    OS-level keyboard focus right now, via the Accessibility API. This is
    independent of which app/window is frontmost: a browser window can be
    frontmost while keyboard focus sits in its address bar, a toolbar, or
    nothing typeable at all — which is exactly what caused a real incident
    (a click issued through a browser-automation extension moved the DOM
    focus inside the page, but never transferred real OS accessibility
    focus, which stayed on the address bar)."""
    script = """
    tell application "System Events"
        set frontApp to first application process whose frontmost is true
        set feRole to "unknown"
        set feSubrole to ""
        set feDesc to ""
        try
            set fe to (value of attribute "AXFocusedUIElement" of frontApp)
            try
                set feRole to (value of attribute "AXRole" of fe)
            end try
            try
                set feSubrole to (value of attribute "AXSubrole" of fe)
            end try
            try
                set feDesc to (value of attribute "AXDescription" of fe)
            end try
        end try
        return feRole & "||" & feSubrole & "||" & feDesc
    end tell
    """
    raw = _run_osascript(script)
    parts = raw.split("||")
    while len(parts) < 3:
        parts.append("")
    return tuple(parts[:3])


def assert_safe_typing_target() -> None:
    """Raise AutotypeError if the OS-focused element is not a genuine,
    page-content text field. Call this right before typing anything."""
    role, subrole, description = focused_element_info()

    if role not in TYPEABLE_ROLES:
        raise AutotypeError(
            f"Fokussiertes Element ist kein Texteingabefeld (Rolle: '{role}'). "
            "Klicke wirklich ins Zielfeld, bevor du 'passcli login' aufrufst."
        )

    haystack = f"{description} {subrole}".lower()
    if any(marker in haystack for marker in ADDRESS_BAR_MARKERS):
        raise AutotypeError(
            f"Fokus liegt in einer Adress-/Suchleiste (erkannt: '{description}'), "
            "nicht in einem Seiteninhalt-Feld. Ein Klick über eine "
            "Browser-Automatisierungs-Erweiterung setzt oft keinen echten "
            "OS-Fokus — klicke das Zielfeld mit einem echten Klick an, oder "
            "tippe/paste den Wert stattdessen über das Browser-Tool selbst."
        )


def _pbcopy(text: str) -> None:
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)


def _paste() -> None:
    _run_osascript('tell application "System Events" to keystroke "v" using command down')


def _tab() -> None:
    _run_osascript('tell application "System Events" to keystroke tab')


def autotype(username: str, password: str, field: str = "both", tab: bool = True, delay: float = 0.15) -> None:
    """Type username/password into the currently focused UI field via
    clipboard-paste. The values never pass through stdout/stderr/argv, so a
    caller reading this process's output (e.g. an LLM agent) never sees them.

    Requires the calling process to have Accessibility permission (System
    Settings -> Privacy & Security -> Accessibility), since it drives
    keystrokes through macOS System Events.
    """
    try:
        if field in ("both", "username") and username:
            _pbcopy(username)
            time.sleep(delay)
            _paste()
            time.sleep(delay)
            if field == "both" and tab:
                _tab()
                time.sleep(delay)

        if field in ("both", "password") and password:
            _pbcopy(password)
            time.sleep(delay)
            _paste()
            time.sleep(delay)
    finally:
        # Don't leave the secret sitting in the clipboard afterwards.
        _pbcopy("")
