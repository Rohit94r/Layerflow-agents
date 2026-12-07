#!/usr/bin/env bash
# One-time setup for "push to main = live in minutes". Run it on YOUR computer (needs ssh access to the VPS and the
# GitHub CLI logged in:  gh auth login).
#
#   bash scripts/vps/setup-auto-deploy.sh deploy@YOUR_VPS_IP /home/deploy/projects/layerflow-agents [~/.ssh/your_admin_key]
#
# It creates a dedicated deploy key, authorises it on the VPS, and stores the four GitHub Actions secrets that
# .github/workflows/deploy.yml uses. The private key never lands in the repository.
set -euo pipefail

TARGET="${1:?usage: $0 user@host /path/on/server [admin-ssh-key]}"
DEST="${2:?usage: $0 user@host /path/on/server [admin-ssh-key]}"
ADMIN_KEY="${3:-}"
REPO="${GITHUB_REPO:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"
USER_="${TARGET%@*}"; HOST="${TARGET#*@}"
SSH_ADMIN=(ssh -o BatchMode=yes)
[[ -n "$ADMIN_KEY" ]] && SSH_ADMIN+=(-o IdentitiesOnly=yes -i "$ADMIN_KEY")

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
ssh-keygen -t ed25519 -N "" -C "github-actions-deploy@$REPO" -f "$TMP/key" -q

echo "==> authorising the deploy key on $TARGET"
"${SSH_ADMIN[@]}" "$TARGET" "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys" < "$TMP/key.pub"
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i "$TMP/key" "$TARGET" "test -d '$DEST'" && echo "   key works, $DEST exists"

echo "==> storing GitHub secrets on $REPO"
gh secret set VPS_HOST --repo "$REPO" --body "$HOST"
gh secret set VPS_USER --repo "$REPO" --body "$USER_"
gh secret set VPS_PATH --repo "$REPO" --body "$DEST"
gh secret set VPS_SSH_KEY --repo "$REPO" < "$TMP/key"
echo "Done. Push to main, or run the 'CI and deploy' workflow from the Actions tab, to deploy."
