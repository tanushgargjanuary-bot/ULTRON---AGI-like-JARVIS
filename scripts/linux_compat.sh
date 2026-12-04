#!/usr/bin/env bash
# Read-only Linux distro diagnostics. This script never installs packages.
set -Ee

feature="all"
os_release="/etc/os-release"
python_bin="python3"
if [[ -n "$ULTRON_OS_RELEASE" ]]; then os_release="$ULTRON_OS_RELEASE"; fi
if [[ -n "$ULTRON_PYTHON" ]]; then python_bin="$ULTRON_PYTHON"; fi

while (($#)); do
  case "$1" in
    --feature)
      (($# >= 2)) || { printf 'Missing value for --feature\n' >&2; exit 2; }
      feature="$2"
      shift 2
      ;;
    --os-release)
      (($# >= 2)) || { printf 'Missing value for --os-release\n' >&2; exit 2; }
      os_release="$2"
      shift 2
      ;;
    --python)
      (($# >= 2)) || { printf 'Missing value for --python\n' >&2; exit 2; }
      python_bin="$2"
      shift 2
      ;;
    --help|-h)
      printf 'Usage: bash scripts/linux_compat.sh [--feature all|python|audio|atspi] [--os-release PATH] [--python PATH]\n'
      exit 0
      ;;
    *)
      printf 'Unknown option: %s\n' "$1" >&2
      exit 2
      ;;
  esac
done

case "$feature" in
  all|python|audio|atspi) ;;
  *) printf 'Unknown feature: %s\n' "$feature" >&2; exit 2 ;;
esac

os_value() {
  local key="$1"
  local line
  line="$(grep -m1 "^$key=" "$os_release" 2>/dev/null || true)"
  printf '%s\n' "$line" | cut -d= -f2- | sed 's/^"//; s/"$//'
}

distro_id="$(os_value ID | tr '[:upper:]' '[:lower:]')"
distro_like="$(os_value ID_LIKE | tr '[:upper:]' '[:lower:]')"
distro_name="$(os_value PRETTY_NAME)"
distro_version="$(os_value VERSION_ID)"
if [[ -z "$distro_name" ]]; then distro_name="unknown"; fi

case " $distro_id $distro_like " in
  *" debian "*|*" ubuntu "*|*" kali "*|*" linuxmint "*|*" pop "*)
    family="debian"
    ;;
  *" arch "*|*" archlinux "*|*" omarchy "*|*" manjaro "*|*" endeavouros "*)
    family="arch"
    ;;
  *)
    family="unknown"
    ;;
esac

package_manager="unknown"
case "$family" in
  debian)
    if command -v apt-get >/dev/null 2>&1; then package_manager="apt"; fi
    ;;
  arch)
    if command -v pacman >/dev/null 2>&1; then package_manager="pacman"; fi
    ;;
  *)
    if command -v apt-get >/dev/null 2>&1; then
      package_manager="apt"
    elif command -v pacman >/dev/null 2>&1; then
      package_manager="pacman"
    elif command -v dnf >/dev/null 2>&1; then
      package_manager="dnf"
    elif command -v zypper >/dev/null 2>&1; then
      package_manager="zypper"
    fi
    ;;
esac

python_version="missing"
python_supported="no"
venv_available="no"
pyatspi_available="no"
if command -v "$python_bin" >/dev/null 2>&1; then
  python_version="$("$python_bin" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || printf 'unknown')"
  if "$python_bin" -c 'import sys; raise SystemExit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)' >/dev/null 2>&1; then
    python_supported="yes"
  fi
  if "$python_bin" -c 'import venv' >/dev/null 2>&1; then
    venv_available="yes"
  fi
  if "$python_bin" -c 'import pyatspi' >/dev/null 2>&1; then
    pyatspi_available="yes"
  fi
fi

portaudio_available="no"
if command -v ldconfig >/dev/null 2>&1 && ldconfig -p 2>/dev/null | grep -q 'libportaudio\.so'; then
  portaudio_available="yes"
elif command -v pkg-config >/dev/null 2>&1 && pkg-config --exists portaudio-2.0 2>/dev/null; then
  portaudio_available="yes"
fi

dbus_session="no"
display_session="no"
if [[ -n "$DBUS_SESSION_BUS_ADDRESS" ]]; then dbus_session="yes"; fi
if [[ -n "$DISPLAY" || -n "$WAYLAND_DISPLAY" ]]; then display_session="yes"; fi

printf 'ULTRON Linux compatibility check (read-only)\n'
printf 'Distribution: %s (%s %s)\n' "$distro_name" "$family" "$distro_version"
printf 'Package manager detected: %s\n' "$package_manager"

if [[ "$feature" == "all" || "$feature" == "python" ]]; then
  printf 'Python: %s (supported 3.11–3.13: %s)\n' "$python_version" "$python_supported"
  printf 'venv module: %s\n' "$venv_available"
  case "$family" in
    debian) printf 'Python guidance: apt install python3-venv (or matching python3.X-venv)\n' ;;
    arch) printf 'Python guidance: use a separate 3.11–3.13 interpreter, e.g. uv python install 3.13; do not downgrade system Python\n' ;;
    *) printf 'Python guidance: install 64-bit Python 3.11–3.13 with venv support\n' ;;
  esac
fi

if [[ "$feature" == "all" || "$feature" == "audio" ]]; then
  printf 'PortAudio library: %s\n' "$portaudio_available"
  case "$family" in
    debian) printf 'Audio guidance: apt install libportaudio2\n' ;;
    arch) printf 'Audio guidance: pacman -S portaudio\n' ;;
    *) printf 'Audio guidance: install your distribution PortAudio runtime package if audio is required\n' ;;
  esac
fi

if [[ "$feature" == "all" || "$feature" == "atspi" ]]; then
  printf 'PyAT-SPI visible to selected Python: %s\n' "$pyatspi_available"
  printf 'D-Bus session: %s\n' "$dbus_session"
  printf 'Display session: %s\n' "$display_session"
  case "$family" in
    debian) printf 'AT-SPI guidance: apt install python3-pyatspi at-spi2-core\n' ;;
    arch) printf 'AT-SPI guidance: pacman -S python-atspi at-spi2-core\n' ;;
    *) printf 'AT-SPI guidance: install your distribution PyAT-SPI bindings and at-spi2-core\n' ;;
  esac
fi

printf 'No package manager, network command or system installer was run.\n'
