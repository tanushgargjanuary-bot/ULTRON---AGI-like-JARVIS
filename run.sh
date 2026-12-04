#!/usr/bin/env bash
# Linux launcher for ULTRON. All Python packages stay inside this repository's .venv.
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

usage() {
  cat <<'USAGE'
Usage: bash run.sh [--skip-browsers] [--force-setup] [--help]

  --skip-browsers  Skip the optional Chromium/Firefox download on first setup.
  --force-setup    Re-run dependency and startup checks.
  --help           Show this message.
USAGE
}

force_setup=0
for arg in "$@"; do
  case "$arg" in
    --skip-browsers) export ULTRON_SKIP_BROWSERS=1 ;;
    --force-setup) force_setup=1 ;;
    --help|-h) usage; exit 0 ;;
    *) printf 'Unknown option: %s\n\n' "$arg" >&2; usage >&2; exit 2 ;;
  esac
done

for required in main.py requirements.txt scripts/bootstrap.py; do
  if [[ ! -f "$required" ]]; then
    printf 'ULTRON files are missing: %s\nRun this script from a complete repository checkout.\n' "$required" >&2
    exit 1
  fi
done

supported_python() {
  "$1" -c 'import sys; raise SystemExit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)' >/dev/null 2>&1
}

venv_python="$ROOT/.venv/bin/python"
if [[ -x "$venv_python" ]] && supported_python "$venv_python"; then
  python_exe="$venv_python"
else
  if [[ -e "$ROOT/.venv" ]]; then
    backup="$ROOT/.venv.old"
    if [[ -e "$backup" ]]; then
      backup="$ROOT/.venv.old.$(date +%Y%m%d%H%M%S)"
    fi
    printf 'Existing .venv is unusable or unsupported. Preserving it as %s\n' "${backup##*/}"
    mv -- "$ROOT/.venv" "$backup"
  fi

  python_exe=""
  for candidate in python3.12 python3.13 python3.11 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 && supported_python "$candidate"; then
      python_exe="$(command -v "$candidate")"
      break
    fi
  done

  # Reuse an already-installed uv-managed interpreter on rolling Arch systems.
  # Never download a runtime or replace the system Python from this launcher.
  if [[ -z "$python_exe" ]] && command -v uv >/dev/null 2>&1; then
    for version in 3.13 3.12 3.11; do
      candidate="$(uv python find "$version" 2>/dev/null || true)"
      if [[ -n "$candidate" ]] && supported_python "$candidate"; then
        python_exe="$candidate"
        break
      fi
    done
  fi

  if [[ -z "$python_exe" ]]; then
    printf 'ULTRON needs Python 3.11, 3.12 or 3.13.\nInstall one, then run bash run.sh again.\n' >&2
    # This helper only reports optional packages; it never installs system dependencies.
    bash "$ROOT/scripts/linux_compat.sh" --feature python || true
    exit 1
  fi

  printf 'Creating the private Python environment with %s\n' "$python_exe"
  if ! "$python_exe" -m venv "$ROOT/.venv"; then
    printf 'Could not create .venv. Check that your Python installation includes venv support.\n' >&2
    bash "$ROOT/scripts/linux_compat.sh" --feature python --python "$python_exe" || true
    exit 1
  fi
  venv_python="$ROOT/.venv/bin/python"
fi

if [[ ! -x "$venv_python" ]]; then
  printf 'The virtual environment was not created correctly: %s\n' "$venv_python" >&2
  exit 1
fi

if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
  printf 'No graphical display session was detected. Start ULTRON from your desktop session.\n' >&2
  exit 1
fi

bootstrap_args=()
if (( force_setup )); then
  bootstrap_args+=(--force)
fi
printf '\nStarting ULTRON setup checks...\n'
"$venv_python" "$ROOT/scripts/bootstrap.py" "${bootstrap_args[@]}"
printf '\nStarting ULTRON...\n'
exec "$venv_python" "$ROOT/main.py"
