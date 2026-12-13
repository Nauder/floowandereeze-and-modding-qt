#!/usr/bin/env bash
# Stores your Nexus Mods API key as the NEXUSMODS_API_KEY GitHub Actions secret
# used by .github/workflows/nexus.yml.
#
# Safety:
#   - The key is read with a hidden prompt, never as a command-line argument,
#     so it doesn't end up in shell history or the process list.
#   - It is checked against the Nexus Mods API (read-only request), then piped
#     to `gh secret set` via stdin. GitHub encrypts it client-side before upload.
#   - Nothing is written to disk.
#
# Requirements: gh (logged in with admin access to the repo), curl.
# Usage: tools/set_nexus_api_key.sh

set -euo pipefail

REPO="Nauder/floowandereeze-and-modding-qt"
SECRET_NAME="NEXUSMODS_API_KEY"
API="https://api.nexusmods.com/v3"
MOD_ID="18348100288884"   # Unique Mod ID
FILE_ID="839134"          # File ID of the main file (must match nexus.yml)

for cmd in gh curl; do
    command -v "$cmd" >/dev/null || { echo "Error: '$cmd' is not installed." >&2; exit 1; }
done
gh auth status >/dev/null 2>&1 || { echo "Error: run 'gh auth login' first." >&2; exit 1; }

read -rsp "Nexus Mods API key (input hidden): " NEXUS_KEY
echo
trap 'unset NEXUS_KEY' EXIT
[[ -n "$NEXUS_KEY" ]] || { echo "Error: no key entered." >&2; exit 1; }

# Sends a GET with the key in a header read from stdin (keeps it out of argv).
nexus_get() {
    printf 'apikey: %s\n' "$NEXUS_KEY" |
        curl -sS -m 20 -o /dev/null -w '%{http_code}' -H @- \
            -H "User-Agent: floowandereeze-release-setup" "$API/$1"
}

echo "Checking key against Nexus Mods..."
status=$(nexus_get "mod-files/$FILE_ID")
case "$status" in
    200) echo "OK: key is valid and file $FILE_ID is accessible." ;;
    401|403)
        echo "Error: Nexus Mods rejected the key (HTTP $status). Nothing was saved." >&2
        exit 1 ;;
    404)
        # Key worked, but this file ID isn't the one the API expects.
        echo "Warning: key accepted, but file '$FILE_ID' was not found (HTTP 404)." >&2
        echo "         FILE_ID in nexus.yml may need to change. Mod files for this mod:" >&2
        printf 'apikey: %s\n' "$NEXUS_KEY" |
            curl -sS -m 20 -H @- -H "User-Agent: floowandereeze-release-setup" \
                "$API/mods/$MOD_ID/files" >&2 || true
        echo >&2
        read -rp "Save the key anyway? [y/N] " ans
        [[ "$ans" =~ ^[Yy]$ ]] || exit 1 ;;
    *)
        echo "Warning: unexpected response from Nexus Mods (HTTP $status)." >&2
        read -rp "Save the key anyway? [y/N] " ans
        [[ "$ans" =~ ^[Yy]$ ]] || exit 1 ;;
esac

printf '%s' "$NEXUS_KEY" | gh secret set "$SECRET_NAME" --repo "$REPO" --app actions
echo "Saved as Actions secret '$SECRET_NAME' on $REPO."
