#!/bin/bash
set -eu
if ! command -v bwrap >/dev/null; then
  sudo apt-get update -q
  sudo apt-get install -yq bubblewrap
fi
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
