#!/usr/bin/env bash
# ==============================================================================
# git_checkpoint.sh — Hybrid Git + Google Drive Checkpoint & Lifecycle Engine
# Capabilities:
#   - Cross-platform GitHub auth (gh CLI -> GITHUB_TOKEN -> macOS Keychain)
#   - Private-by-default repo creation & Template Private Setup (`setup-private`)
#   - Hybrid Google Drive 2-Zone Sync (`latest/` + `_snapshots/`) via `.hybridsync`
#   - Safe Non-Destructive Time Travel Rollback (syncs code + Drive binaries)
#   - New-Machine Drive Hydration (`restore`)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HYBRID_PY="$SCRIPT_DIR/hybrid_drive_sync.py"

# ------------------------------------------------------------------------------
# Auth & Identity Helpers (Zero Hardcoded Personal Credentials)
# ------------------------------------------------------------------------------
get_github_token() {
  local token=""
  if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    token=$(gh auth token 2>/dev/null || true)
  fi
  if [ -z "$token" ] && [ -n "${GITHUB_TOKEN:-}" ]; then
    token="$GITHUB_TOKEN"
  fi
  if [ -z "$token" ] && command -v git-credential-osxkeychain >/dev/null 2>&1; then
    token=$(printf "protocol=https\nhost=github.com\n\n" | git credential-osxkeychain get 2>/dev/null | awk -F= '$1=="password"{print $2}' || true)
  fi
  echo "$token"
}

get_github_user() {
  local token="${1:-}"
  local user=""
  if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    user=$(gh api user --jq '.login' 2>/dev/null || true)
  fi
  if [ -z "$user" ] && [ -n "$token" ]; then
    user=$(curl -s -H "Authorization: token $token" https://api.github.com/user | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('login',''))" 2>/dev/null || true)
  fi
  if [ -z "$user" ] && command -v git-credential-osxkeychain >/dev/null 2>&1; then
    user=$(printf "protocol=https\nhost=github.com\n\n" | git credential-osxkeychain get 2>/dev/null | awk -F= '$1=="username"{print $2}' || true)
  fi
  if [ -z "$user" ] && [ -n "${GITHUB_USER:-}" ]; then
    user="$GITHUB_USER"
  fi
  echo "$user"
}

ensure_git_identity() {
  local cur_name cur_email
  cur_name=$(git config --get user.name 2>/dev/null || true)
  cur_email=$(git config --get user.email 2>/dev/null || true)

  if [ -z "$cur_name" ]; then
    if [ -n "${GIT_USER_NAME:-}" ]; then
      git config user.name "$GIT_USER_NAME"
    elif [ -t 0 ]; then
      read -r -p "Enter your Git user.name: " input_name
      [ -n "$input_name" ] && git config user.name "$input_name"
    else
      echo "❌ Git user.name is not set. Run: git config --global user.name \"Your Name\""
      exit 1
    fi
  fi

  if [ -z "$cur_email" ]; then
    if [ -n "${GIT_USER_EMAIL:-}" ]; then
      git config user.email "$GIT_USER_EMAIL"
    elif [ -t 0 ]; then
      read -r -p "Enter your Git user.email: " input_email
      [ -n "$input_email" ] && git config user.email "$input_email"
    else
      echo "❌ Git user.email is not set. Run: git config --global user.email \"you@example.com\""
      exit 1
    fi
  fi
}

ensure_gitignore_hygiene() {
  if [ ! -f ".gitignore" ]; then
    cat <<'EOF' > .gitignore
.DS_Store
*.log
.env
.env.*
*.pem
*.key
node_modules/
__pycache__/
*.pyc
.venv/
backups/
.hybrid-rollback-stash/
EOF
    echo "✅ Created clean .gitignore"
  else
    if ! grep -qxF ".hybrid-rollback-stash/" .gitignore 2>/dev/null; then
      printf "\n# Hybrid Checkpoint local rollback safety stash\n.hybrid-rollback-stash/\n" >> .gitignore
    fi
  fi
}

create_or_link_github_repo() {
  local repo_name="$1"
  local repo_desc="$2"
  local is_private="$3" # "true" or "false"

  local token user
  token=$(get_github_token)
  user=$(get_github_user "$token")

  if [ -z "$token" ] || [ -z "$user" ]; then
    echo "⚠️  GitHub credentials not detected (tried gh CLI, GITHUB_TOKEN, and macOS Keychain)."
    echo "   → Install & login with GitHub CLI: 'gh auth login', or set GITHUB_TOKEN, then re-run."
    return 2
  fi

  echo "🔑 Authenticated with GitHub as: $user"

  local check_status
  check_status=$(curl -s -o /dev/null -w "%{http_code}" -H "Authorization: token $token" "https://api.github.com/repos/$user/$repo_name")

  if [ "$check_status" = "200" ]; then
    echo "ℹ️  Repository $user/$repo_name already exists on GitHub"
  else
    local vis_label="PRIVATE"
    [ "$is_private" = "false" ] && vis_label="PUBLIC"
    echo "🌐 Creating new $vis_label repository on GitHub: $user/$repo_name ..."
    local payload
    payload=$(python3 -c "import json,sys; print(json.dumps({'name':sys.argv[1],'description':sys.argv[2],'private':sys.argv[3]=='true','has_issues':True,'has_projects':True}))" "$repo_name" "$repo_desc" "$is_private")
    local http_code
    http_code=$(curl -s -o /tmp/git_cp_create_repo.json -w "%{http_code}" -X POST \
      -H "Authorization: token $token" \
      -H "Accept: application/vnd.github.v3+json" \
      https://api.github.com/user/repos \
      -d "$payload")
    if [ "$http_code" -lt 200 ] || [ "$http_code" -ge 300 ]; then
      echo "❌ Failed to create GitHub repo (HTTP $http_code):"
      cat /tmp/git_cp_create_repo.json
      rm -f /tmp/git_cp_create_repo.json
      return 1
    fi
    rm -f /tmp/git_cp_create_repo.json
    echo "✅ Created $vis_label repository: https://github.com/$user/$repo_name"
  fi

  local remote_url="https://github.com/$user/$repo_name.git"
  if git remote | grep -q "^origin$"; then
    git remote set-url origin "$remote_url"
  else
    git remote add origin "$remote_url"
  fi
  echo "🔗 Remote 'origin' linked to $remote_url"

  # Only auto-enable GitHub Pages on PUBLIC repos containing index.html
  if [ "$is_private" = "false" ] && [ -f "index.html" ]; then
    echo "📄 Public repo with index.html: Configuring GitHub Pages..."
    curl -s -o /dev/null -X POST -H "Authorization: token $token" \
      -H "Accept: application/vnd.github.v3+json" \
      "https://api.github.com/repos/$user/$repo_name/pages" \
      -d '{"source":{"branch":"main","path":"/"}}' 2>/dev/null || true
    echo "🌐 GitHub Pages Live Preview: https://$user.github.io/$repo_name/"
  fi
  return 0
}

has_hybrid_enabled() {
  [ -f ".hybridsync" ] && python3 -c "import json; d=json.load(open('.hybridsync')); exit(0 if d.get('enabled', True) else 1)" 2>/dev/null
}

print_drive_folder_link() {
  if [ -f ".hybridsync" ]; then
    local fid
    fid=$(python3 -c "import json; print(json.load(open('.hybridsync')).get('drive_project_folder_id',''))" 2>/dev/null || true)
    if [ -n "$fid" ]; then
      echo "☁️  Google Drive: https://drive.google.com/drive/folders/$fid"
    fi
  fi
}

# ------------------------------------------------------------------------------
# Mode 1: Init New Project (`init`) — Private by default
# ------------------------------------------------------------------------------
cmd_init() {
  local target_dir="."
  local repo_name=""
  local repo_desc=""
  local is_private="true"

  local positional=()
  for arg in "$@"; do
    case "$arg" in
      --public)  is_private="false" ;;
      --private) is_private="true" ;;
      *) positional+=("$arg") ;;
    esac
  done
  [ "${#positional[@]}" -ge 1 ] && target_dir="${positional[0]}"
  [ "${#positional[@]}" -ge 2 ] && repo_name="${positional[1]}"
  [ "${#positional[@]}" -ge 3 ] && repo_desc="${positional[2]}"

  cd "$target_dir"
  local current_folder
  current_folder=$(basename "$(pwd)")

  if [ -z "$repo_name" ]; then
    repo_name=$(echo "$current_folder" | tr '[:upper:]' '[:lower:]' | tr ' ' '-' | sed 's/[^a-z0-9_-]//g')
  fi
  if [ -z "$repo_desc" ]; then
    repo_desc="Project $repo_name managed by Antigravity Git Checkpoint"
  fi

  echo "=========================================================="
  echo "🚀 Initializing Git Project & GitHub Repository"
  echo "📁 Directory:  $(pwd)"
  echo "📦 Repo Name:  $repo_name (private=$is_private)"
  echo "=========================================================="

  if [ ! -d ".git" ]; then
    git init -b main
    echo "✅ Initialized Git repository (branch: main)"
  else
    echo "ℹ️  Existing .git directory found"
  fi

  ensure_git_identity
  ensure_gitignore_hygiene

  if create_or_link_github_repo "$repo_name" "$repo_desc" "$is_private"; then
    if has_hybrid_enabled; then
      python3 "$HYBRID_PY" init-drive "$(pwd)" --project-name "$repo_name" || true
      python3 "$HYBRID_PY" sync "$(pwd)" || true
    fi
    if [ -n "$(git status --porcelain)" ]; then
      git add -A
      git commit -m "feat: initial commit of $repo_name" || true
    fi
    local branch
    branch=$(git branch --show-current 2>/dev/null || echo "main")
    git push -u origin "$branch" || true
    echo "⬆️  Pushed initial branch '$branch' to GitHub"
  fi

  echo "=========================================================="
  echo "🎉 Project Initialization Complete!"
  echo "=========================================================="
}

# ------------------------------------------------------------------------------
# Mode 1B: Template Private Onboarding (`setup-private`)
# Converts a cloned public template (e.g. atlas-orchestrator-template) into
# the user's own Private GitHub Repo + Personal Google Drive Hybrid Checkpoint.
# ------------------------------------------------------------------------------
cmd_setup_private() {
  local target_dir="${1:-"."}"
  local repo_name="${2:-""}"
  local repo_desc="${3:-"My private Atlas Personal OS workspace"}"

  cd "$target_dir"
  local current_folder
  current_folder=$(basename "$(pwd)")

  if [ -z "$repo_name" ]; then
    repo_name=$(echo "$current_folder" | tr '[:upper:]' '[:lower:]' | tr ' ' '-' | sed 's/[^a-z0-9_-]//g')
    # Avoid naming the user's private repo *-template
    repo_name="${repo_name%-template}"
  fi

  echo "=========================================================="
  echo "🔐 Setting Up Your Private Atlas Git + Google Drive Backup"
  echo "📁 Directory:  $(pwd)"
  echo "📦 Repo Name:  $repo_name (PRIVATE)"
  echo "=========================================================="

  if [ ! -d ".git" ]; then
    git init -b main
    echo "✅ Initialized fresh Git repository (branch: main)"
  else
    # Detach public template origin cleanly → keep as 'upstream' for future template updates
    local cur_origin
    cur_origin=$(git config --get remote.origin.url 2>/dev/null || true)
    if [[ "$cur_origin" == *"atlas-orchestrator-template"* ]]; then
      if git remote | grep -q "^upstream$"; then
        git remote remove origin
      else
        git remote rename origin upstream
        echo "🔁 Renamed public template remote: origin → upstream (you can still 'git fetch upstream')"
      fi
    fi
  fi

  ensure_git_identity
  ensure_gitignore_hygiene

  # Step 1: Create & link user's own PRIVATE GitHub repo
  local gh_ok=0
  create_or_link_github_repo "$repo_name" "$repo_desc" "true" || gh_ok=$?

  # Step 2: Provision .hybridsync from .hybridsync.example (or defaults) & init Drive
  if [ ! -f ".hybridsync" ]; then
    if [ -f ".hybridsync.example" ]; then
      cp ".hybridsync.example" ".hybridsync"
      echo "✅ Created .hybridsync from .hybridsync.example"
    else
      cat <<EOF > .hybridsync
{
  "version": 1,
  "enabled": true,
  "drive_root_name": "Antigravity_Checkpoints",
  "project_folder_name": "$repo_name",
  "drive_project_folder_id": "",
  "drive_latest_folder_id": "",
  "drive_snapshots_folder_id": "",
  "rules": [
    {
      "base": "projects",
      "extensions": [".pdf", ".docx", ".pptx", ".xlsx", ".mp4", ".mov", ".m4a"]
    },
    {
      "base": "outputs",
      "extensions": [".pdf", ".docx", ".pptx", ".xlsx", ".mp4", ".mov", ".m4a", ".png", ".jpg", ".jpeg"]
    }
  ],
  "exclude_dirs": [
    "textbook reference",
    "reference_papers",
    "tmp_downloads",
    "audit_buffer",
    "renders",
    "_archive_legacy_v1",
    "inbox_gemini",
    "exports",
    ".venv",
    "node_modules",
    "dist",
    "__pycache__",
    ".git",
    "backups"
  ],
  "exclude_patterns": [
    ".DS_Store",
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "token.json",
    "client_secret*.json"
  ],
  "max_file_mb": 500
}
EOF
      echo "✅ Created default .hybridsync"
    fi
  fi

  # Ensure project_folder_name matches user's chosen repo_name & IDs aren't stale from another user
  python3 -c "
import json, sys
p = '.hybridsync'
d = json.load(open(p))
d['project_folder_name'] = sys.argv[1]
json.dump(d, open(p, 'w'), indent=2, ensure_ascii=False)
" "$repo_name"

  local drive_rc=0
  python3 "$HYBRID_PY" init-drive "$(pwd)" --project-name "$repo_name" || drive_rc=$?
  if [ "$drive_rc" -ne 0 ]; then
    echo "⚠️  Google Drive is not connected yet (GitHub Private setup will still finish!)."
    echo "   To enable Hybrid Drive Backup later:"
    echo "   1. Enable & sign in to the 'gdrive' plugin in Antigravity Plugins Manager."
    echo "   2. Run: bash \"$SCRIPT_DIR/git_checkpoint.sh\" init-drive \"$(pwd)\""
  fi

  # Step 3: Initial commit & push to user's private GitHub repo
  if [ -n "$(git status --porcelain)" ]; then
    git add -A
    git commit -m "chore: configure private Atlas workspace & hybrid checkpoint" || true
  fi

  if [ "$gh_ok" -eq 0 ] && git remote | grep -q "^origin$"; then
    local branch
    branch=$(git branch --show-current 2>/dev/null || echo "main")
    git push -u origin "$branch"
    echo "⬆️  Pushed private workspace to origin/$branch"
  fi

  echo "=========================================================="
  echo "🎉 Private Atlas Setup Complete!"
  print_drive_folder_link
  echo "=========================================================="
}

# ------------------------------------------------------------------------------
# Mode 2: Cloud Hybrid Auto-Save (`save` / `checkpoint`)
# ------------------------------------------------------------------------------
cmd_save() {
  local target_dir="."
  local commit_msg=""
  local dry_run="false"
  local skip_drive="false"

  local positional=()
  for arg in "$@"; do
    case "$arg" in
      --dry-run)    dry_run="true" ;;
      --skip-drive) skip_drive="true" ;;
      *) positional+=("$arg") ;;
    esac
  done
  [ "${#positional[@]}" -ge 1 ] && target_dir="${positional[0]}"
  [ "${#positional[@]}" -ge 2 ] && commit_msg="${positional[1]}"

  cd "$target_dir"

  if [ ! -d ".git" ]; then
    echo "❌ Error: Not a git repository. Run 'init' or 'setup-private' first."
    exit 1
  fi

  # Optional workspace pre-backup hook (e.g. Atlas Hermes memory sync & secret scan)
  if [ "$dry_run" = "false" ] && [ "${HYBRID_SKIP_BRAIN_SYNC:-0}" != "1" ] && [ -f "scripts/sync_brain_backup.sh" ]; then
    echo "🧠 Running scripts/sync_brain_backup.sh ..."
    bash "scripts/sync_brain_backup.sh"
  fi

  # Step 1 (MUST run BEFORE git status check!): Sync large files to Google Drive & update .hybrid-manifest.json
  if [ "$skip_drive" = "false" ] && has_hybrid_enabled; then
    if [ "$dry_run" = "true" ]; then
      python3 "$HYBRID_PY" sync "$(pwd)" --dry-run
      echo "--- Git Working Tree Preview ---"
      git status --short
      return 0
    else
      python3 "$HYBRID_PY" sync "$(pwd)"
    fi
  elif [ "$dry_run" = "true" ]; then
    echo "ℹ️  No .hybridsync enabled — Git-only dry run:"
    git status --short
    return 0
  fi

  # Step 2: Check Git changes (now includes any updated .hybrid-manifest.json!)
  if [ -z "$(git status --porcelain)" ]; then
    echo "ℹ️  Workspace clean (code + Drive files unchanged since last checkpoint)."
    return 0
  fi

  local timestamp
  timestamp=$(date +"%Y-%m-%d %H:%M:%S")
  if [ -z "$commit_msg" ]; then
    commit_msg="checkpoint: save state ($timestamp)"
  fi

  ensure_git_identity
  git add -A
  git commit -m "$commit_msg"

  local current_branch commit_hash
  current_branch=$(git branch --show-current 2>/dev/null || echo "main")
  commit_hash=$(git rev-parse --short HEAD)

  if git remote | grep -q "^origin$"; then
    git push origin "$current_branch"
    echo "=========================================================="
    echo "✅ Hybrid Checkpoint saved and pushed!"
    echo "📌 Commit Hash:  $commit_hash"
    echo "📝 Message:      $commit_msg"
    echo "🕒 Timestamp:    $timestamp"

    local remote_url
    remote_url=$(git config --get remote.origin.url || "")
    if [[ "$remote_url" =~ github\.com[/:]([^/]+)/([^/.]+)(\.git)? ]]; then
      local user="${BASH_REMATCH[1]}"
      local repo="${BASH_REMATCH[2]}"
      echo "📂 Commits Log:  https://github.com/$user/$repo/commits/$current_branch"
    fi
    print_drive_folder_link
    echo "=========================================================="
  else
    echo "ℹ️  Committed locally as $commit_hash. (No remote origin configured)"
    print_drive_folder_link
  fi
}

# ------------------------------------------------------------------------------
# Mode 3: Checkpoint & Drive Status (`status`)
# ------------------------------------------------------------------------------
cmd_status() {
  local target_dir="${1:-"."}"
  cd "$target_dir"

  if [ ! -d ".git" ]; then
    echo "❌ Error: Not a git repository."
    exit 1
  fi

  echo "=========================================================="
  echo "📊 Hybrid Git Checkpoint Status"
  echo "📁 Directory: $(pwd)"
  echo "🌿 Branch:    $(git branch --show-current)"
  echo "🔗 Remote:    $(git config --get remote.origin.url || echo 'None')"
  echo "----------------------------------------------------------"
  echo "Recent Checkpoints:"
  git log -n 5 --pretty=format:"  • %h (%cd) - %s" --date=short
  echo ""
  echo "----------------------------------------------------------"
  local uncommitted
  uncommitted=$(git status --porcelain | wc -l | tr -d ' ')
  if [ "$uncommitted" -eq 0 ]; then
    echo "✅ Git working tree clean"
  else
    echo "⚠️  $uncommitted uncommitted Git file(s) waiting for checkpoint"
  fi
  if [ -f ".hybridsync" ]; then
    echo "----------------------------------------------------------"
    python3 "$HYBRID_PY" status "$(pwd)"
  fi
  echo "=========================================================="
}

# ------------------------------------------------------------------------------
# Mode 4: Safe Non-Destructive Time Travel Rollback (`rollback`)
# Never destroys history (`no reset --hard`, `no push -f`)!
# Restores BOTH Git code/markdown AND exact matching Drive binary snapshots.
# ------------------------------------------------------------------------------
cmd_rollback() {
  local target_dir="${1:-"."}"
  local target_ref="${2:-"HEAD~1"}"

  cd "$target_dir"
  if [ ! -d ".git" ]; then
    echo "❌ Error: Not a git repository."
    exit 1
  fi

  if ! git rev-parse --verify "$target_ref" >/dev/null 2>&1; then
    echo "❌ Error: Invalid commit reference '$target_ref'."
    exit 1
  fi

  local target_short
  target_short=$(git rev-parse --short "$target_ref")

  echo "=========================================================="
  echo "⏪ Safe Time Capsule Rollback → $target_short ($target_ref)"
  echo "=========================================================="

  # 1. Safety auto-save if there are unsaved local Git or Drive changes
  if has_hybrid_enabled; then
    python3 "$HYBRID_PY" sync "$(pwd)"
  fi
  if [ -n "$(git status --porcelain)" ]; then
    echo "🛡️  Saving unsaved work as a safety checkpoint first..."
    ensure_git_identity
    git add -A
    git commit -m "safety: auto-save before rollback to $target_short"
  fi

  # 2. Restore exact tracked Git tree of target_ref WITHOUT destroying history
  git rm -rf --quiet -- .
  git checkout "$target_ref" -- .

  # 3. Restore exact matching Google Drive binary snapshots from target_ref's manifest
  if has_hybrid_enabled && [ -f ".hybrid-manifest.json" ]; then
    echo "☁️  Restoring matching binary files from Google Drive Time Capsule..."
    python3 "$HYBRID_PY" restore "$(pwd)"
  fi

  # 4. Record rollback as a new forward commit (reversible Time Travel!)
  local current_branch
  current_branch=$(git branch --show-current 2>/dev/null || echo "main")
  if [ -n "$(git status --porcelain)" ]; then
    ensure_git_identity
    git add -A
    git commit -m "revert: restore Time Capsule checkpoint $target_short ($target_ref)"
    if git remote | grep -q "^origin$"; then
      git push origin "$current_branch"
    fi
  else
    echo "ℹ️  Working tree already matches $target_short."
  fi

  echo "=========================================================="
  echo "✅ Time Capsule Restored to $target_short (code + Drive files aligned)!"
  echo "💡 History preserved — you can always roll forward again."
  echo "=========================================================="
}

# ------------------------------------------------------------------------------
# Mode 5: Hydrate / Restore Drive Files (`restore`)
# Downloads missing or mismatched local large files from .hybrid-manifest.json
# ------------------------------------------------------------------------------
cmd_restore() {
  local target_dir="${1:-"."}"
  local target_ref="${2:-""}"
  cd "$target_dir"

  if [ ! -f ".hybridsync" ]; then
    echo "❌ Error: No .hybridsync found in $(pwd)."
    exit 1
  fi

  if [ -n "$target_ref" ]; then
    python3 "$HYBRID_PY" restore "$(pwd)" --ref "$target_ref"
  else
    python3 "$HYBRID_PY" restore "$(pwd)" --no-stash
  fi
}

cmd_init_drive() {
  local target_dir="${1:-"."}"
  local project_name="${2:-""}"
  cd "$target_dir"
  if [ -n "$project_name" ]; then
    python3 "$HYBRID_PY" init-drive "$(pwd)" --project-name "$project_name"
  else
    python3 "$HYBRID_PY" init-drive "$(pwd)"
  fi
}

# ------------------------------------------------------------------------------
# CLI Router
# ------------------------------------------------------------------------------
action="${1:-"help"}"
shift || true

case "$action" in
  init)
    cmd_init "$@"
    ;;
  setup-private)
    cmd_setup_private "$@"
    ;;
  save|checkpoint)
    cmd_save "$@"
    ;;
  status)
    cmd_status "$@"
    ;;
  rollback)
    cmd_rollback "$@"
    ;;
  restore|hydrate)
    cmd_restore "$@"
    ;;
  init-drive)
    cmd_init_drive "$@"
    ;;
  *)
    echo "Usage: git_checkpoint.sh <init|setup-private|init-drive|save|status|rollback|restore> [args...]"
    exit 1
    ;;
esac
