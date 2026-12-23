#!/bin/sh
# Creates the folder `workspace` with Lean and just the parts of compiled Mathlib that some files
# need. Usage: scripts/workspace.sh <Lean version> <Mathlib version> <module>...
# The modules come from `checker.py imports`.
set -eu
lean=$1 mathlib=$2
shift 2
export PATH="$HOME/.elan/bin:$PATH"

if ! command -v elan >/dev/null; then
  version=v4.5.0
  sum=797beeb1244d07a6887942f85b32b5c03339c5a69adbb24ffa6ca747eb6bd5e4
  file=elan-x86_64-unknown-linux-gnu.tar.gz
  tmp=$(mktemp -d)
  curl -sSfL -o "$tmp/$file" "https://github.com/leanprover/elan/releases/download/$version/$file"
  echo "$sum  $tmp/$file" | sha256sum -c -
  tar -xzf "$tmp/$file" -C "$tmp"
  "$tmp/elan-init" -y --default-toolchain none
  rm -r "$tmp"
fi

mkdir -p workspace
cd workspace
echo "leanprover/lean4:$lean" > lean-toolchain
cat > lakefile.toml <<END
name = "workspace"

[[require]]
name = "mathlib"
scope = "leanprover-community"
rev = "$mathlib"
END
MATHLIB_NO_CACHE_ON_UPDATE=1 lake update
# Without a list this would fetch all of Mathlib.
[ $# -gt 0 ] || { echo "error: no Mathlib modules given" >&2; exit 1; }
lake exe cache get "$@"
rm -rf "$HOME/.cache/mathlib"   # the compressed download is no longer needed
df -h .
