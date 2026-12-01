#desktop.py

"""The desktop tool: the wallpaper, and tidying the Desktop folder, on Windows, macOS and Linux.

The wallpaper can be set from a file or a web address and read back. The Desktop can be listed,
sorted into folders, archived and summarised. `desktop_control` is the entry point, with an
`action`. Programs and shortcuts (`_SKIP_EXTENSIONS`) are left where they are when sorting or
archiving. Mutating actions (`organize`, `clean`, and `wallpaper` when the previous wallpaper is
known) register an undo with `core.undo`.
"""

import os
import sys
import json
import shutil
import subprocess
import tempfile
import platform
from pathlib import Path
from datetime import datetime
from urllib.parse import urlsplit

from core import applescript, failures, outcome
from core.undo import push_undo

# pyautogui is gone from this file along with the generated-code sandbox that
# was the only thing using it — see the note below. Nothing here drives the
# mouse or the keyboard any more; that is computer_control's job.

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"


def _get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

def _get_api_key() -> str:
    path = _get_base_dir() / "config" / "api_keys.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]
    
def _get_desktop() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_DESKTOP_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Desktop"

# ─────────────────────────────────────────────────────────────────────────────
#  REMOVED IN MARK LVI: the generated-code path
# ─────────────────────────────────────────────────────────────────────────────
# This file used to carry three functions the rest of the project has no
# equivalent of: `_ask_gemini_for_desktop_action` asked Gemini to write Python
# for whatever the user described, `_build_sandbox` assembled a namespace, and
# `_execute_generated_code` ran the result with exec().
#
# WHY IT WENT
#     The sandbox was not one. Its rules — "NO subprocess", "NO file deletion",
#     "NO import statements" — were sentences in a PROMPT, with nothing in the
#     code enforcing any of them, and the namespace handed the generated code
#     `getattr`, the real `pathlib.Path`, `pyautogui` and, on Windows, `ctypes`.
#     Verified rather than assumed: from inside that namespace,
#     `getattr(getattr(().__class__, "__bases__")[0], "__subclasses__")()`
#     reaches `subprocess.Popen` in one line, and `Path.unlink` was never
#     hidden at all. The only thing standing between a stray instruction and
#     arbitrary code on the user's machine was the model choosing to behave.
#
#     It was also the one tool in this project that broke its own architecture.
#     Every other one of the thirty-eight declares typed parameters and lets the
#     model FILL THEM IN; this one asked the model to emit a program. The rest
#     of the file — wallpaper, organize, clean, list, stats — was already doing
#     it the right way, and those are what remain.
#
# WHAT REPLACED IT
#     Nothing new, because nothing was missing. Typing, clicking, hotkeys,
#     scrolling, screenshots and find-on-screen are `computer_control`; a
#     multi-step job on the screen is the `screen_agent` plugin; files are
#     `file_controller`. All of them are typed, checked and reversible in a way
#     generated code never was.
#
#     An action this file does not recognise is now a failure that names the
#     ones it does — the shape computer_settings has used since Mark LII —
#     rather than a prompt asking a model to invent something.


_ACTIONS = ("wallpaper", "wallpaper_url", "current_wallpaper",
            "organize", "clean", "list", "stats")


def _unknown(said: str) -> str:
    """An action this file does not have, answered with the ones it does.

    Spelling tolerance rather than a second model call: `difflib` matches
    "organise" to "organize" and "wallpapers" to "wallpaper" in microseconds,
    which is the same trick computer_settings uses for its fifty-six actions.
    Where the old code sent an unrecognised string to Gemini to have Python
    written for it, this says what is available and stops.
    """
    import difflib
    guess = difflib.get_close_matches(said.lower().strip(), _ACTIONS, n=1, cutoff=0.6)
    if guess:
        return outcome.ask(
            "desktop_control",
            f"'{said}' is not a desktop action - did you mean '{guess[0]}'?",
            said=said,
        )
    return outcome.failed(
        "desktop_control",
        f"'{said}' is not something this tool does. It handles only: "
        f"{', '.join(_ACTIONS)}. For typing, clicking or keyboard shortcuts "
        f"use computer_control; for files use file_controller",
        said=said,
    ) if said else outcome.failed(
        "desktop_control",
        f"no action was given - choose one of: {', '.join(_ACTIONS)}",
    )


def _new_temp_file(suffix: str) -> Path:
    """An empty temporary file that this call created, so no one else can have.

    `tempfile.mktemp` only invents a name — between that and the first write another
    process can create the same name (or a link with it), and the write then goes
    wherever that file points. `mkstemp` creates the file, exclusively, and hands it back.
    """
    descriptor, name = tempfile.mkstemp(suffix=suffix)
    os.close(descriptor)
    return Path(name)


def _apply_wallpaper(image_path: str) -> str:
    """Set an image as the wallpaper. Accepts jpg, png, bmp and webp. On Windows png and webp are
    converted to a temporary bmp when Pillow is available, macOS uses System Events, and Linux uses
    the desktop's own setting. Says what is wrong when the file is missing or the format is not
    supported.
    """
    path = Path(image_path).expanduser().resolve()
    if not path.exists():
        return f"Image not found: {image_path}"
    if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
        return f"Unsupported format: {path.suffix}. Use jpg, png, bmp or webp."

    try:
        if _OS == "Windows":
            import ctypes
            if path.suffix.lower() in {".webp", ".png"}:
                try:
                    from PIL import Image
                    bmp_path = _new_temp_file(".bmp")
                    Image.open(path).convert("RGB").save(bmp_path, "BMP")
                    path = bmp_path
                except ImportError:
                    pass 
            ctypes.windll.user32.SystemParametersInfoW(20, 0, str(path), 3)
            return f"Wallpaper set: {path.name}"

        elif _OS == "Darwin":
            script = (
                f'tell application "System Events" to tell every desktop to '
                f'set picture to POSIX file {applescript.literal(path)}'
            )
            subprocess.run(["osascript", "-e", script], capture_output=True)
            return f"Wallpaper set: {path.name}"

        else:
            desktop_env = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
            uri = f"file://{path}"

            if "gnome" in desktop_env or "unity" in desktop_env:
                subprocess.run([
                    "gsettings", "set", "org.gnome.desktop.background",
                    "picture-uri", uri
                ], capture_output=True)
                subprocess.run([
                    "gsettings", "set", "org.gnome.desktop.background",
                    "picture-uri-dark", uri
                ], capture_output=True)

            elif "kde" in desktop_env:
                # KDE Plasma
                script = f"""
var allDesktops = desktops();
for (var i = 0; i < allDesktops.length; i++) {{
    d = allDesktops[i];
    d.wallpaperPlugin = "org.kde.image";
    d.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    d.writeConfig("Image", "file://{path}");
}}
"""
                subprocess.run(
                    ["qdbus", "org.kde.plasmashell", "/PlasmaShell",
                     "org.kde.PlasmaShell.evaluateScript", script],
                    capture_output=True
                )

            elif "xfce" in desktop_env:
                subprocess.run([
                    "xfconf-query", "-c", "xfce4-desktop",
                    "-p", "/backdrop/screen0/monitor0/workspace0/last-image",
                    "-s", str(path)
                ], capture_output=True)

            else:
                result = subprocess.run(
                    ["feh", "--bg-scale", str(path)],
                    capture_output=True
                )
                if result.returncode != 0:
                    return (
                        f"Could not set wallpaper automatically on {desktop_env}. "
                        f"Try manually or install 'feh'."
                    )

            return f"Wallpaper set: {path.name}"

    except Exception as e:
        return f"Could not set wallpaper: {e}"


def set_wallpaper(image_path: str) -> str:
    """Set the wallpaper, then READ IT BACK before saying it worked.

    Every platform call underneath reports only that it accepted the request:
    Windows' SystemParametersInfoW returns a bool nobody checked, osascript
    exits 0 whether or not the picture changed, and `feh` succeeds on a file
    the compositor then ignores. The old code returned "Wallpaper set: x.jpg"
    off the back of that — and a wallpaper that did not change is the one
    failure the user can see from across the room.

    `get_current_wallpaper()` already existed for the user to ask with. Using
    it here costs one registry read and turns a claim into a check.

    Where the desktop environment will not report its wallpaper — several
    Linux setups — this says `unverified` rather than guessing, because
    "I set it and cannot confirm" is true and "Wallpaper set" would not be.
    """
    before_reading = get_current_wallpaper()
    before_path = (
        before_reading.split(":", 1)[1].strip()
        if before_reading.startswith("Current wallpaper:")
        else ""
    )
    applied = _apply_wallpaper(image_path)
    name = Path(image_path).name

    # The inner function returns its own prose on the paths that never reached
    # the operating system at all — a missing file, an unsupported format.
    if not applied.startswith("Wallpaper set"):
        return outcome.failed("set_wallpaper", applied, image=name)

    if before_path:
        old_file = Path(before_path)
        try:
            changed = old_file.exists() and old_file.resolve() != Path(image_path).expanduser().resolve()
        except OSError:
            changed = False
        if changed:
            push_undo(
                f"wallpaper → {name}",
                lambda old=str(old_file): (_apply_wallpaper(old), f"Wallpaper restored to {Path(old).name}.")[1],
            )

    reading = get_current_wallpaper()
    if not reading.startswith("Current wallpaper:"):
        return outcome.unverified(
            "set_wallpaper",
            "this desktop environment does not report its wallpaper, so the "
            "change could not be read back",
            image=name,
        )

    current = reading.split(":", 1)[1].strip()
    if Path(current).name.lower() == Path(applied.split(":", 1)[1].strip()).name.lower():
        return outcome.done("set_wallpaper", image=name, verified=True)

    return outcome.unverified(
        "set_wallpaper",
        f"the desktop still reports '{Path(current).name}' - the change may "
        f"need a moment, or this environment may not have accepted it",
        image=name,
    )


MAX_WALLPAPER_BYTES = 25_000_000      # a 4K photograph is a few MB; this is not a place to store a film

_IMAGE_SUFFIX = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
                 "image/bmp": ".bmp", "image/gif": ".gif", "image/webp": ".webp",
                 "image/tiff": ".tif"}
_IMAGE_SUFFIXES = frozenset(_IMAGE_SUFFIX.values()) | {".jpeg", ".tiff"}


def _image_suffix(content_type: str, final_url: str) -> str | None:
    """The file suffix to save under, or None when what came back is not an image.

    The server's `Content-Type` decides. A server that says only `application/octet-stream`
    (some download hosts do) is believed if the address itself ends in an image suffix.
    """
    kind = content_type.split(";", 1)[0].strip().lower()
    if kind in _IMAGE_SUFFIX:
        return _IMAGE_SUFFIX[kind]
    ending = Path(urlsplit(final_url).path).suffix.lower()
    if kind in ("", "application/octet-stream", "binary/octet-stream") and ending in _IMAGE_SUFFIXES:
        return ending
    if kind.startswith("image/") and ending in _IMAGE_SUFFIXES:
        return ending                       # an image type this table has not heard of, named as one
    return None


def set_wallpaper_from_url(url: str) -> str:
    """Download one picture from a PUBLIC web address and make it the wallpaper.

    It used to hand the address to `urllib.request.urlretrieve`, which opens whatever it is
    given: a `file:///` path (a copy of any file the owner can read), `ftp:`, `localhost`, a
    printer or router on the home network, a cloud metadata address. The model chooses the
    address, and the model reads web pages and files that anyone can write. Now the download goes
    through `actions/web_read.fetch_public_bytes`: http and https only, no credentials, standard
    ports, public addresses only (checked again at every redirect), at most
    `MAX_WALLPAPER_BYTES`, and it has to be an image. The temporary file is removed on every path,
    including the failed ones the old code left behind.
    """
    tmp = None
    try:
        from actions import web_read
        final, headers, body = web_read.fetch_public_bytes(
            str(url or "").strip(), MAX_WALLPAPER_BYTES, accept="image/*")
        suffix = _image_suffix(headers.get("content-type", ""), final)
        if suffix is None:
            kind = headers.get("content-type", "").split(";", 1)[0].strip() or "an unknown type"
            raise ValueError(f"that address gave {kind}, which is not a picture format a wallpaper can use")
        tmp = _new_temp_file(suffix)
        tmp.write_bytes(body)
        return set_wallpaper(str(tmp))
    except Exception as e:
        return outcome.failed("set_wallpaper",
                              f"the image could not be downloaded: {e}", url=url)
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError as error:           # Windows can hold a just-used wallpaper file for a moment
                failures.note("desktop.wallpaper_temp", error)


def get_current_wallpaper() -> str:
    """The current wallpaper's path: from the registry on Windows, System Events on macOS, `gsettings`
    on GNOME. Other desktops are reported as not supported.
    """
    try:
        if _OS == "Windows":
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop"
            )
            val, _ = winreg.QueryValueEx(key, "Wallpaper")
            winreg.CloseKey(key)
            return f"Current wallpaper: {val}"

        elif _OS == "Darwin":
            script = (
                'tell application "System Events" to get picture of desktop 1'
            )
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
            return f"Current wallpaper: {result.stdout.strip()}"

        else:
            desktop_env = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
            if "gnome" in desktop_env or "unity" in desktop_env:
                result = subprocess.run(
                    ["gsettings", "get", "org.gnome.desktop.background", "picture-uri"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace"
                )
                return f"Current wallpaper: {result.stdout.strip()}"
            return "Wallpaper path retrieval not supported for this desktop environment."

    except Exception as e:
        return f"Could not get wallpaper: {e}"

FILE_TYPE_MAP = {
    "Images":      {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico", ".heic"},
    "Documents":   {".pdf", ".doc", ".docx", ".txt", ".xls", ".xlsx",
                    ".ppt", ".pptx", ".csv", ".odt", ".ods", ".odp"},
    "Videos":      {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v"},
    "Music":       {".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a"},
    "Archives":    {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
    "Code":        {".py", ".js", ".ts", ".html", ".css", ".json", ".xml",
                    ".cpp", ".java", ".cs", ".go", ".rs", ".sh", ".php"},
    "Executables": {".exe", ".msi", ".bat", ".cmd", ".sh", ".appimage", ".deb", ".rpm"},
}

_SKIP_EXTENSIONS = {
    "Windows": {".lnk", ".url"},
    "Darwin":  {".webloc"},
    "Linux":   {".desktop"},
}


def _register_move_undo(label: str, journal: list[tuple[Path, Path]], cleanup_dirs: set[Path]) -> None:
    entries = tuple(journal)
    dirs = tuple(cleanup_dirs)

    def _undo_moves() -> str:
        restored = 0
        for origin, moved_to in entries:
            try:
                if moved_to.exists() and not origin.exists():
                    origin.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(moved_to), str(origin))
                    restored += 1
            except Exception as e:
                print(f"[Desktop] undo move: {moved_to.name}: {e}")
        for folder in dirs:
            try:
                if folder.exists() and folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            except Exception:
                pass
        return f"{restored} file(s) put back on the desktop."

    push_undo(label, _undo_moves)


def organize_desktop(mode: str = "by_type") -> str:
    """Sort the loose Desktop files into folders by type or, with `mode="by_date"`, by month
    (`YYYY-MM`).

    Folders, hidden files and the programs and shortcuts in `_SKIP_EXTENSIONS` are skipped, and so
    is a file whose name already exists in the target folder. Reports how many moved, listing the
    first eight, and registers an undo to move them back.
    """
    desktop       = _get_desktop()
    skip_exts     = _SKIP_EXTENSIONS.get(_OS, set())
    moved, skipped = [], []
    journal: list[tuple[Path, Path]] = []
    created_dirs: set[Path] = set()

    for item in desktop.iterdir():
        if item.is_dir() or item.name.startswith("."):
            continue
        if item.suffix.lower() in skip_exts:
            continue

        if mode == "by_date":
            mtime       = datetime.fromtimestamp(item.stat().st_mtime)
            folder_name = mtime.strftime("%Y-%m")
        else:
            ext         = item.suffix.lower()
            folder_name = "Others"
            for folder, exts in FILE_TYPE_MAP.items():
                if ext in exts:
                    folder_name = folder
                    break

        target_dir = desktop / folder_name
        existed_dir = target_dir.exists()
        target_dir.mkdir(exist_ok=True)
        new_path = target_dir / item.name

        if new_path.exists():
            if not existed_dir and not any(target_dir.iterdir()):
                target_dir.rmdir()
            skipped.append(item.name)
            continue

        origin = item.resolve()
        shutil.move(str(item), str(new_path))
        journal.append((origin, new_path.resolve()))
        if not existed_dir:
            created_dirs.add(target_dir.resolve())
        moved.append(f"{item.name} → {folder_name}/")

    if journal:
        _register_move_undo(f"organized the desktop ({len(journal)} files)", journal, created_dirs)

    result = f"Desktop organized ({mode}): {len(moved)} files moved."
    if moved:
        result += "\n" + "\n".join(moved[:8])
        if len(moved) > 8:
            result += f"\n... and {len(moved) - 8} more."
    if skipped:
        result += f"\n{len(skipped)} file(s) skipped (name conflict)."
    return result


def list_desktop() -> str:
    """List the Desktop's visible items: folders with their item counts, and files with their sizes.
    """
    desktop = _get_desktop()
    items   = []
    for item in sorted(desktop.iterdir()):
        if item.name.startswith("."):
            continue
        if item.is_dir():
            try:
                count = len(list(item.iterdir()))
            except PermissionError:
                count = "?"
            items.append(f"📁 {item.name}/ ({count} items)")
        else:
            size     = item.stat().st_size
            size_str = (
                f"{size / 1024:.1f} KB" if size < 1024 * 1024
                else f"{size / 1024 / 1024:.1f} MB"
            )
            items.append(f"📄 {item.name} ({size_str})")

    if not items:
        return "Desktop is empty."
    return f"Desktop ({len(items)} items):\n" + "\n".join(items)


def clean_desktop() -> str:
    """Move all loose Desktop files into a dated folder, `Desktop Archive <date>`, skipping programs
    and shortcuts and names that already exist there. Returns how many were moved and registers an
    undo to move them back.
    """
    desktop     = _get_desktop()
    skip_exts   = _SKIP_EXTENSIONS.get(_OS, set())
    today       = datetime.now().strftime("%Y-%m-%d")
    archive_dir = desktop / f"Desktop Archive {today}"
    archive_existed = archive_dir.exists()
    archive_dir.mkdir(exist_ok=True)

    moved = 0
    journal: list[tuple[Path, Path]] = []
    for item in desktop.iterdir():
        if item.is_dir() or item.name.startswith("."):
            continue
        if item.suffix.lower() in skip_exts:
            continue
        new_path = archive_dir / item.name
        if not new_path.exists():
            origin = item.resolve()
            shutil.move(str(item), str(new_path))
            journal.append((origin, new_path.resolve()))
            moved += 1

    if journal:
        cleanup = set() if archive_existed else {archive_dir.resolve()}
        _register_move_undo(f"cleaned the desktop ({len(journal)} files)", journal, cleanup)
    elif not archive_existed and not any(archive_dir.iterdir()):
        archive_dir.rmdir()

    return f"Desktop cleaned: {moved} files archived to '{archive_dir.name}'."


def get_desktop_stats() -> str:
    """Report the number of files and folders on the Desktop, the total size of the files, and the
    path.
    """
    desktop    = _get_desktop()
    files      = [i for i in desktop.iterdir() if i.is_file()]
    folders    = [i for i in desktop.iterdir() if i.is_dir()]
    total_size = sum(f.stat().st_size for f in files if f.exists())
    size_str   = (
        f"{total_size / 1024:.1f} KB" if total_size < 1024 * 1024
        else f"{total_size / 1024 / 1024:.1f} MB"
    )
    return (
        f"Desktop stats ({_OS}):\n"
        f"  Files   : {len(files)}\n"
        f"  Folders : {len(folders)}\n"
        f"  Size    : {size_str}\n"
        f"  Path    : {desktop}"
    )

def desktop_control(
    parameters: dict = None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    """
    parameters:
        action : wallpaper | wallpaper_url | current_wallpaper |
                 organize  | clean | list | stats |
                 task (AI-powered)
        path   : image path for 'wallpaper'
        url    : image URL for 'wallpaper_url'
        mode   : 'by_type' or 'by_date' for 'organize'
        task   : natural language description for AI-powered actions
    """
    params = parameters or {}
    action = str(params.get("action") or "").lower().strip()

    if player:
        print(f"[Desktop] {action}")             # terminal, not the HUD

    try:
        if action == "wallpaper":
            path = params.get("path", "")
            if not path:
                return outcome.failed("desktop_control",
                                      "no image path was given", wanted=action)
            return set_wallpaper(path)

        elif action == "wallpaper_url":
            url = params.get("url", "")
            if not url:
                return outcome.failed("desktop_control",
                                      "no image URL was given", wanted=action)
            return set_wallpaper_from_url(url)

        elif action == "current_wallpaper":
            return get_current_wallpaper()

        elif action == "organize":
            return organize_desktop(params.get("mode", "by_type"))

        elif action == "clean":
            return clean_desktop()

        elif action == "list":
            return list_desktop()

        elif action == "stats":
            return get_desktop_stats()

        return _unknown(action or params.get("task", ""))

    except Exception as e:
        print(f"[Desktop] Error: {e}")
        return f"Desktop control error: {e}"


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "desktop_control",
    "description": (
        "Controls the DESKTOP itself: the wallpaper, and tidying the files on "
        "it. Use when the user asks about the wallpaper, asks to tidy, clean or "
        "sort the desktop, or asks what is on it. "
        "it. Actions: wallpaper (needs 'path') | wallpaper_url (needs 'url') | "
        "current_wallpaper | organize (needs 'mode': by_type or by_date) | "
        "clean | list | stats. "
        "It does ONLY those. For typing, clicking, hotkeys, screenshots or "
        "closing an application use computer_control; for opening one use "
        "open_app; for reading, moving or deleting files use file_controller. "
        "Read the status it returns: 'done' was confirmed, 'unverified' means "
        "it was requested and could not be checked - say that rather than "
        "claiming success - and 'ask' means nothing happened and the question "
        "goes to the user first."
    ),
    # Used in place of `description` only when a small model is on a tool
    # budget - Gemini still gets the full text. See providers/schema.py.
    "brief": (
        "Desktop wallpaper and desktop-file tidying. Actions: wallpaper "
        "(path) | wallpaper_url (url) | current_wallpaper | organize (mode) | "
        "clean | list | stats. Nothing else - typing and clicking are "
        "computer_control."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "wallpaper | wallpaper_url | current_wallpaper | organize | clean | list | stats",
                "enum": ["wallpaper", "wallpaper_url", "current_wallpaper",
                         "organize", "clean", "list", "stats"]
            },
            "path": {
                "type": "STRING",
                "description": "Image file path, for action='wallpaper'"
            },
            "url": {
                "type": "STRING",
                "description": "Public http(s) address of a picture (never a local file), for action='wallpaper_url'"
            },
            "mode": {
                "type": "STRING",
                "description": "by_type or by_date, for action='organize'"
            }
        },
        "required": [
            "action"
        ]
    },
    "handler": desktop_control,
}
