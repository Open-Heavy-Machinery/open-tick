#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Doxygen for open-tick's API reference, reproducible and without sudo: the
# release binary from Doxygen's own GitHub releases, pinned by SHA-256, in one
# user cache. The system's doxygen is never used: its version changes between
# distributions and runner images, and so would the warnings that CI fails on.
#
# Usage:
#   tools/doxygen.sh           install it if missing, then print the PATH line
#   tools/doxygen.sh --check   install nothing; exit 1 if it is missing
#
# The directory is $OTK_DOXYGEN_DIR, or ${XDG_CACHE_HOME:-~/.cache}/open-tick/doxygen:
#   doxygen-<version>/bin/doxygen
#   MANIFEST.txt                    what was installed, from which pin
# Messages go to stderr; stdout is only the PATH line, so a script can do
#   eval "$(tools/doxygen.sh)"
#
# The binary is Linux x86_64 only. Elsewhere, install Doxygen DOXYGEN_VERSION
# yourself and put it first on PATH; tools/api_docs.sh checks the version.
set -euo pipefail

DOXYGEN_VERSION=1.18.0
DOXYGEN_URL=https://github.com/doxygen/doxygen/releases/download/Release_1_18_0/doxygen-$DOXYGEN_VERSION.linux.bin.tar.gz
DOXYGEN_SHA256=14fa81bdc34171edb5f1f02b1d60e74802f0439b77fa44e592565d517d72df90

DIR=${OTK_DOXYGEN_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/open-tick/doxygen}
PREFIX=$DIR/doxygen-$DOXYGEN_VERSION

check=0
for arg in "$@"; do
    case $arg in
        --check)   check=1 ;;
        -h|--help) sed -n '4,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)         echo "doxygen.sh: unknown argument '$arg'" >&2; exit 2 ;;
    esac
done

if [[ -x $PREFIX/bin/doxygen ]]; then
    echo "  ok       doxygen $DOXYGEN_VERSION in $PREFIX" >&2
elif [[ $check == 1 ]]; then
    echo "  MISSING  doxygen $DOXYGEN_VERSION in $PREFIX (run tools/doxygen.sh)" >&2
    exit 1
else
    if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
        echo "doxygen.sh: the pinned binary is Linux x86_64 only; install Doxygen $DOXYGEN_VERSION yourself" >&2
        exit 2
    fi
    mkdir -p "$DIR"
    tmp=$(mktemp -d "$DIR/.download.XXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    echo "  fetching doxygen $DOXYGEN_VERSION" >&2
    curl -fsSL --retry 3 -o "$tmp/doxygen.tar.gz" "$DOXYGEN_URL"
    echo "$DOXYGEN_SHA256  $tmp/doxygen.tar.gz" | sha256sum -c --quiet - >&2 || {
        echo "doxygen.sh: SHA-256 mismatch for $DOXYGEN_URL" >&2
        exit 1
    }
    tar -xzf "$tmp/doxygen.tar.gz" -C "$tmp" "doxygen-$DOXYGEN_VERSION/bin/doxygen" "doxygen-$DOXYGEN_VERSION/LICENSE"
    rm -rf "$PREFIX"
    mv "$tmp/doxygen-$DOXYGEN_VERSION" "$PREFIX"
    echo "doxygen=$DOXYGEN_VERSION sha256=$DOXYGEN_SHA256" > "$DIR/MANIFEST.txt"
    echo "  ok       doxygen $DOXYGEN_VERSION installed in $PREFIX" >&2
fi

echo "export PATH=\"$PREFIX/bin:\$PATH\""
