#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The Python that runs open-tick's profile compiler (tools/profile/otk_profile.py),
# reproducible and without sudo: a venv of its own with PyYAML, every file
# pinned by SHA-256 (requirements.lock, pip --require-hashes, wheels only).
# The system Python, ~/.local and the system packages are never touched.
#
# Usage:
#   tools/profile/install.sh           install what is missing, then print the venv's python
#   tools/profile/install.sh --check   install nothing; exit 1 if the venv is missing or stale
#
# The directory is $OTK_PROFILE_DIR, or ${XDG_CACHE_HOME:-~/.cache}/open-tick/profile:
#   venv/          the venv; venv/.lock.sha256 names the requirements.lock it was built from
#   MANIFEST.txt   what was installed, from which pins
# Messages go to stderr; stdout is only the venv's python, which CMake finds
# by itself in that directory (tools/profile/OtkProfile.cmake), or takes from
# -DOTK_PROFILE_PYTHON=<path>.
#
# Needs python3 3.9 to 3.14 on PATH: the lock has PyYAML's wheels for those.
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DIR=${OTK_PROFILE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/open-tick/profile}
LOCK=$here/requirements.lock
VENV=$DIR/venv

check=0
for arg in "$@"; do
    case $arg in
        --check)   check=1 ;;
        -h|--help) sed -n '4,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)         echo "install.sh: unknown argument '$arg'" >&2; exit 2 ;;
    esac
done

# Every Python call runs isolated from the user's environment: no PYTHONPATH
# (ROS sets one), no user site-packages, no pip configuration files.
py_clean() { env -u PYTHONPATH -u PYTHONHOME PYTHONNOUSERSITE=1 PIP_CONFIG_FILE=/dev/null "$@"; }

sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
lock_sha=$(sha256 "$LOCK")

venv_ok() {
    [[ -f $VENV/.lock.sha256 && $(cat "$VENV/.lock.sha256") == "$lock_sha" && -x $VENV/bin/python ]] &&
        py_clean "$VENV/bin/python" -I -c 'import yaml' 2>/dev/null
}

if venv_ok; then
    echo "  ok       venv $VENV (requirements.lock ${lock_sha:0:12}…)" >&2
elif [[ $check == 1 ]]; then
    echo "  MISSING  venv $VENV, or it was built from another requirements.lock: run tools/profile/install.sh" >&2
    exit 1
else
    command -v python3 >/dev/null || { echo "install.sh: python3 is needed (3.9 to 3.14)" >&2; exit 2; }
    pyv=$(py_clean python3 -I -c 'import sys; print("%d.%d" % sys.version_info[:2])')
    case $pyv in
        3.9|3.10|3.11|3.12|3.13|3.14) ;;
        *) echo "install.sh: python3 is $pyv; the lock has wheels for CPython 3.9 to 3.14 (put one first on PATH)" >&2; exit 2 ;;
    esac
    echo "install.sh: creating $VENV from requirements.lock (Python $pyv)" >&2
    mkdir -p "$DIR"
    # Built in place (a venv's scripts hard-code its path). The marker is
    # written last: an interrupted install has none and is rebuilt.
    rm -rf "$VENV"
    py_clean python3 -I -m venv "$VENV"
    py_clean "$VENV/bin/python" -I -m pip install --isolated --disable-pip-version-check --no-input \
        --require-hashes --only-binary :all: -r "$LOCK" >&2
    {
        echo "date=$(date '+%Y-%m-%d %H:%M:%S %z')"
        echo "python=$("$VENV/bin/python" -c 'import sys; print(sys.version.split()[0])')"
        echo "requirements.lock_sha256=$lock_sha"
        py_clean "$VENV/bin/python" -I -m pip freeze --isolated --disable-pip-version-check | sed 's/^/pip: /'
    } > "$DIR/MANIFEST.txt"
    echo "$lock_sha" > "$VENV/.lock.sha256"
    echo "  ok       venv $VENV" >&2
fi
echo "$VENV/bin/python"
