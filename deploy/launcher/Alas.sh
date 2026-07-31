#!/usr/bin/env bash
# Alas launcher for Linux (Waydroid / Android-x86 / ADB-over-USB)
#
# Usage:
#   ./deploy/launcher/Alas.sh            # run installer (first time) then webui
#   ./deploy/launcher/Alas.sh install    # run installer only
#   ./deploy/launcher/Alas.sh gui        # run webui only
#   ./deploy/launcher/Alas.sh alas       # run a single alas instance headless
#
# Configuration:
#   Copy config/deploy.template-waydroid-cn.yaml (or -en) to config/deploy.yaml
#   and edit as needed. If config/deploy.yaml does not exist, it is created
#   from config/deploy.template-waydroid.yaml automatically.

set -e

# Switch to project root (parent of deploy/launcher/)
SOURCE="$(dirname "$(realpath "${BASH_SOURCE[0]}")")"
ROOT="$(cd "${SOURCE}/../.." && pwd)"
cd "${ROOT}"

PYTHON="${PYTHON:-python3}"
MODE="${1:-auto}"

log() { echo -e "==> \e[36m${1}\e[39m"; }

# --- Sanity checks ----------------------------------------------------------
if [[ "$(id -u)" -eq 0 ]]; then
    log "Running as root is not recommended; waydroid container start"
    log "still needs root, prefer sudo for that specific command."
fi

command -v git >/dev/null 2>&1 || { log "git not found, please: sudo apt install git"; exit 1; }
command -v "${PYTHON}" >/dev/null 2>&1 || { log "${PYTHON} not found, install python3"; exit 1; }

# --- Waydroid checks ---------------------------------------------------------
if ! command -v adb >/dev/null 2>&1; then
    log "adb not found in PATH. Install with: sudo apt install adb"
    exit 1
fi

if ! command -v waydroid >/dev/null 2>&1; then
    log "waydroid CLI not found; install from https://waydro.id/"
    log "Continuing anyway (you may use ADB-over-USB or another Android backend)."
fi

# --- deploy.yaml bootstrap ---------------------------------------------------
if [[ ! -f "config/deploy.yaml" ]]; then
    log "config/deploy.yaml not found, copying from deploy.template-waydroid.yaml"
    if [[ -f "config/deploy.template-waydroid-cn.yaml" ]]; then
        cp "config/deploy.template-waydroid-cn.yaml" "config/deploy.yaml"
    elif [[ -f "config/deploy.template-waydroid.yaml" ]]; then
        cp "config/deploy.template-waydroid.yaml" "config/deploy.yaml"
    elif [[ -f "config/deploy.template-linux-cn.yaml" ]]; then
        cp "config/deploy.template-linux-cn.yaml" "config/deploy.yaml"
    elif [[ -f "config/deploy.template-linux.yaml" ]]; then
        cp "config/deploy.template-linux.yaml" "config/deploy.yaml"
    else
        log "ERROR: no deploy template found in config/, aborting."
        exit 1
    fi
    log "Created config/deploy.yaml from template, edit it before first run if needed."
fi

run_install() {
    log "Running Alas installer"
    "${PYTHON}" -m deploy.installer
}

run_gui() {
    log "Starting Alas webui"
    exec "${PYTHON}" gui.py
}

run_alas_headless() {
    log "Starting alas headless (single instance)"
    exec "${PYTHON}" alas.py
}

case "${MODE}" in
    auto)
        # If toolkit/ or venv marker is missing, run installer first.
        if [[ ! -f ".installed" && ! -d "toolkit" ]]; then
            run_install
            touch .installed
        fi
        run_gui
        ;;
    install)
        run_install
        touch .installed
        ;;
    gui|webui)
        run_gui
        ;;
    alas)
        run_alas_headless
        ;;
    *)
        echo "Usage: $0 [auto|install|gui|alas]"
        exit 2
        ;;
esac
