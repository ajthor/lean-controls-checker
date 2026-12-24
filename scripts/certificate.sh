#!/bin/sh
# Prints what a certificate is about as `problem=`, `repository=`, `path=` and `commit=` lines.
# Usage: scripts/certificate.sh <registry address> <certificate ID>
set -eu
case $2 in *[!A-Za-z0-9-]*|'') echo "error: bad ID" >&2; exit 1 ;; esac
# These values end up in later commands, so anything but the expected form is refused.
curl -sSfL "$1/api/certificates/$2" | jq -er '
  def valid($form): if type == "string" and test("\\A(?:" + $form + ")\\z") then . else error("unexpected value in the certificate") end;
  "problem=" + (.problem + "/" + .part | valid("[0-9]{4}\\.[0-9]{5}v[0-9]+/[A-Za-z][A-Za-z0-9_]*")),
  "repository=" + (.repository | valid("[A-Za-z0-9-]+/[A-Za-z0-9._-]+")),
  "path=" + (.path // "" | valid("([A-Za-z0-9_][A-Za-z0-9._-]*(/[A-Za-z0-9_][A-Za-z0-9._-]*)*)?")),
  "commit=" + (.commit | valid("[0-9a-f]{40}"))'
