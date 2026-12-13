"""Read-only Zen Browser shortcut discovery from the installed package and profile.

This is a best-effort *installed configuration* view, NOT an in-process
enumeration of all effective browser or website shortcuts. Never guess a
shortcut when the installed key element does not specify one.
"""
from __future__ import annotations

import configparser
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import zipfile


ZEN_CLASSES = frozenset({"zen", "zen-browser", "app.zen_browser.zen"})
MAX_ZIP_MEMBER_BYTES = 2_000_000
MAX_KEYS = 500
_MODIFIERS = {
    "accel": "CTRL",  # Firefox's accel maps to Control on Linux
    "control": "CTRL", "ctrl": "CTRL",
    "meta": "SUPER", "super": "SUPER",
    "shift": "SHIFT", "alt": "ALT",
}
_ORDER = ("SUPER", "SHIFT", "CTRL", "ALT")
_KEYCODES = {
    "RETURN": "ENTER", "ESCAPE": "ESC", "SPACE": "SPACE",
    "PAGE_UP": "PGUP", "PAGE_DOWN": "PGDN", "BACK": "BACKSPACE",
    "BACKSPACE": "BACKSPACE", "DELETE": "DELETE",
    "LEFT": "LEFT", "RIGHT": "RIGHT", "UP": "UP", "DOWN": "DOWN",
}
_VALID_KEY = re.compile(r"[A-Z0-9_./,;=\[\]\\\-\`']{1,32}")


class _KeyParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.keys: dict[str, dict[str, str]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "key":
            return
        data = {k: v for k, v in attrs if k and isinstance(v, str)}
        ident = data.get("id", "")
        # Ignore keyboard-independent key elements and anonymous entries.
        if ident and (data.get("command") or data.get("oncommand")):
            self.keys[ident] = data


def parse_installed_key_markup(source: str) -> dict[str, dict[str, str]]:
    parser = _KeyParser()
    parser.feed(source[:MAX_ZIP_MEMBER_BYTES])
    return parser.keys


def _profile_dir(pid: int, base: Path) -> Path | None:
    """Resolve the focused process's -profile, else a unique default profile."""
    if pid > 0:
        try:
            args = [part.decode("utf-8", "replace")
                    for part in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                    if part]
            for i, arg in enumerate(args[:-1]):
                if arg in ("-profile", "--profile") and args[i + 1]:
                    path = Path(args[i + 1]).expanduser().resolve()
                    return path if path.is_dir() else None
        except OSError:
            pass
    ini = base / "profiles.ini"
    if not ini.is_file():
        return None
    config = configparser.ConfigParser(interpolation=None)
    try:
        config.read(ini, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        return None
    names = set()
    for section in config.sections():
        if section.startswith("Install") and config.has_option(section, "Default"):
            names.add(config.get(section, "Default"))
    if len(names) != 1:
        names = {config.get(section, "Path")
                 for section in config.sections()
                 if section.startswith("Profile")
                 and config.get(section, "Default", fallback="0") == "1"
                 and config.has_option(section, "Path")}
    if len(names) != 1:
        return None
    path_text = next(iter(names))
    if not path_text:
        return None
    path = Path(path_text).expanduser()
    if not path.is_absolute():
        path = base / path
    path = path.resolve()
    # Never follow an unrelated absolute override from profiles.ini.
    return path if path.is_dir() and path.is_relative_to(base.resolve()) else None


def _package_archives(pid: int, roots: tuple[Path, ...]) -> list[Path]:
    folders = []
    if pid > 0:
        try:
            folder = Path(f"/proc/{pid}/exe").resolve().parent
            folders.extend((folder, folder / "browser"))
        except OSError:
            pass
    for root in roots:
        folders.extend((root, root / "browser"))
    found = []
    for folder in dict.fromkeys(folders):
        path = folder / "omni.ja"
        if path.is_file():
            found.append(path)
    return found


def _installed_key_definitions(paths: list[Path]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for path in paths:
        try:
            with zipfile.ZipFile(path) as archive:
                members = [item for item in archive.infolist()
                           if item.filename.endswith(("/browser.xhtml",
                                                      "/zen-keysets.inc.xhtml"))
                           and item.file_size <= MAX_ZIP_MEMBER_BYTES]
                for info in members:
                    result.update(parse_installed_key_markup(
                        archive.read(info).decode("utf-8", "replace")))
        except (OSError, zipfile.BadZipFile, RuntimeError, ValueError):
            continue
    return result


def _load_overrides(profile: Path | None) -> dict:
    if profile is None:
        return {}
    file = profile / "customKeys.json"
    try:
        if file.stat().st_size > 1_000_000:
            return {}
        result = json.loads(file.read_text(encoding="utf-8"))
        if isinstance(result, dict) and isinstance(result.get("data"), dict):
            result = result["data"]
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def _shortcut(data: dict) -> str | None:
    raw = str(data.get("keycode") or "").strip().upper()
    if raw:
        if not raw.startswith("VK_"):
            return None
        raw = raw[3:]
        raw = _KEYCODES.get(raw, raw)
    else:
        raw = str(data.get("key") or "").strip().upper()
    if not raw or not _VALID_KEY.fullmatch(raw):
        return None
    modifiers = set()
    for token in re.split(r"[,\s]+", str(data.get("modifiers") or "").strip().lower()):
        if not token:
            continue
        mod = _MODIFIERS.get(token)
        if mod is None:
            return None
        modifiers.add(mod)
    return "+".join([*(m for m in _ORDER if m in modifiers), raw])


def _label(identifier: str) -> str:
    """Turn a real command identifier into a legible label, not a guessed key."""
    identifier = identifier.rsplit(":", 1)[-1]
    identifier = re.sub(r"^(?:key_|cmd_|zen-|cmd_zen)", "", identifier)
    identifier = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", identifier)
    identifier = identifier.replace("_", " ").replace("-", " ")
    return " ".join(identifier.split()).capitalize()[:120]


def discover_zen_shortcuts(
    pid: int = 0, *,
    base: Path | None = None,
    package_roots: tuple[Path, ...] = (
        Path("/opt/zen-browser-bin"), Path("/opt/zen-browser"),
        Path("/usr/lib/zen-browser"), Path("/opt/zen"), Path("/usr/lib/zen"),
    ),
) -> list[dict]:
    """Read installed key elements and verified active-profile overrides.

    Omits runtime-only keysets, extension commands and site-specific shortcuts;
    these cannot be certified from static files. The returned records explicitly
    report installed configuration provenance, not live binding introspection.
    """
    if base is None:
        base = Path.home() / ".zen"
    profile = _profile_dir(pid, base)
    definitions = _installed_key_definitions(_package_archives(pid, package_roots))
    overrides = _load_overrides(profile)
    output = []
    for identifier, definition in definitions.items():
        if len(output) >= MAX_KEYS:
            break
        data = dict(definition)
        replacement = overrides.get(identifier)
        if isinstance(replacement, dict):
            # A removed binding has no key or keycode, so must not fall back.
            for field in ("modifiers", "key", "keycode"):
                data.pop(field, None)
            data.update({k: v for k, v in replacement.items()
                         if k in ("modifiers", "key", "keycode")})
        if data.get("disabled") == "true":
            continue
        shortcut = _shortcut(data)
        if not shortcut:
            continue
        action_id = definition.get("command") or identifier
        output.append({
            "shortcut": shortcut,
            "action": _label(action_id),
            "category": "Browser shortcuts",
            "kind": "application-installed-configuration",
            "source": ("Zen installed keys + active profile overrides" if profile
                       else "Zen installed key definitions"),
        })
    return output
