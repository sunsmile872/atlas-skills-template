#!/usr/bin/env bash
set -euo pipefail

ORCHESTRATOR_DIR="${ATLAS_ORCHESTRATOR_DIR:-$HOME/Gemini Antigravity/atlas-orchestrator}"
SKILLS_TEMPLATE_DIR="${ATLAS_SKILLS_TEMPLATE_DIR:-$HOME/Gemini Antigravity/atlas-skills-template}"
ATLAS_TEMPLATE_DIR="${ATLAS_TEMPLATE_DIR:-$HOME/Gemini Antigravity/atlas-orchestrator-template}"
SKILLS_SRC_DIR="${ATLAS_SKILLS_SRC_DIR:-$HOME/.gemini/config/skills}"

STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/atlas-public-template-sync"
LAST_ORCH_SHA_FILE="$STATE_DIR/last_orch_blueprint_sha"
BLUEPRINT_PATHS=(AGENTS.md index.html README.md projects/Atlas_Studio/engine projects/Atlas_Studio/server projects/Atlas_Studio/ui projects/Atlas_Studio/package.json projects/Atlas_Studio/taste_memory/slide_taste_profile.json projects/Atlas_Studio/taste_memory/proposal_taste_profile.json)

MODE="all"
DRY_RUN=false
AUTO_YES=false

for arg in "$@"; do
  case "$arg" in
    --check)            MODE="check" ;;
    --skills)           MODE="skills" ;;
    --atlas)            MODE="atlas" ;;
    --all)              MODE="all" ;;
    --mark-atlas-synced) MODE="mark_atlas" ;;
    --dry-run)          DRY_RUN=true ;;
    --yes|-y)           AUTO_YES=true ;;
    -h|--help)
      cat << 'EOF'
Usage: sync_public_templates.sh [--check | --skills | --atlas | --all] [--dry-run] [--yes]
  --check    Read-only drift & status check for both public template repos
  --skills   Sanitize & push ~/.gemini/config/skills -> atlas-skills-template
  --atlas    Run privacy gate & push atlas-orchestrator-template
  --all      Run both --skills and --atlas (default)
  --dry-run  Preview changes & run gates without committing or pushing
  --yes      Skip interactive confirmation prompts
EOF
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 2
      ;;
  esac
done

run_generic_privacy_gate() {
  local target_dir="$1"
  echo "🔍 Running portable secret & local-path gate on $target_dir..."
  if grep -rniE '(gho_[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{20,}|BEGIN (RSA|OPENSSH|EC) PRIVATE KEY|/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/)' "$target_dir" \
    --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.venv \
    --exclude='package-lock.json' --exclude='*.pdf'; then
    echo "❌ Secret or hardcoded local user path detected in $target_dir! Aborting."
    exit 1
  fi
  echo "  ✅ Portable secret & path gate PASSED."

  local custom_gate="$ORCHESTRATOR_DIR/scripts/privacy_gate.sh"
  if [[ -x "$custom_gate" ]]; then
    bash "$custom_gate" "$target_dir"
  fi
}

record_atlas_synced_sha() {
  if [[ -d "$ORCHESTRATOR_DIR/.git" ]]; then
    local cur_sha
    cur_sha="$(git -C "$ORCHESTRATOR_DIR" rev-list -1 HEAD -- "${BLUEPRINT_PATHS[@]}" 2>/dev/null || true)"
    if [[ -n "$cur_sha" ]]; then
      mkdir -p "$STATE_DIR"
      printf '%s\n' "$cur_sha" > "$LAST_ORCH_SHA_FILE"
    fi
  fi
}

cmd_check() {
  local skills_needed="false"
  local atlas_needed="false"
  local skills_reason="up-to-date"
  local atlas_reason="up-to-date"

  # 1. Check atlas-skills-template drift via sync_public_skills.sh --dry-run (or rsync --dry-run)
  local sync_skills_sh="$ORCHESTRATOR_DIR/scripts/sync_public_skills.sh"
  if [[ -x "$sync_skills_sh" ]]; then
    local dry_out
    dry_out="$(bash "$sync_skills_sh" --dry-run 2>&1 || true)"
    if echo "$dry_out" | grep -q "Total changed entries:"; then
      local cnt
      cnt="$(echo "$dry_out" | awk -F': ' '/Total changed entries:/{print $2; exit}')"
      skills_needed="true"
      skills_reason="$cnt changed file(s) pending sync"
    elif echo "$dry_out" | grep -q "Privacy/secret pattern detected"; then
      skills_needed="true"
      skills_reason="privacy gate failure during dry-run"
    fi
  elif [[ -d "$SKILLS_TEMPLATE_DIR" && -d "$SKILLS_SRC_DIR" ]]; then
    local rs_out
    rs_out="$(rsync -rcni --delete --exclude='.git/' --exclude='__pycache__/' --exclude='.DS_Store' --exclude='*.pyc' "$SKILLS_SRC_DIR/" "$SKILLS_TEMPLATE_DIR/" 2>/dev/null || true)"
    if [[ -n "$rs_out" ]]; then
      skills_needed="true"
      skills_reason="local skills differ from template"
    fi
  else
    skills_reason="template repo not found ($SKILLS_TEMPLATE_DIR)"
  fi

  # 2. Check atlas-orchestrator-template uncommitted edits or unported blueprint changes in atlas-orchestrator
  if [[ -d "$ATLAS_TEMPLATE_DIR/.git" ]]; then
    local tpl_status
    tpl_status="$(git -C "$ATLAS_TEMPLATE_DIR" status --short)"
    if [[ -n "$tpl_status" ]]; then
      local tcnt
      tcnt="$(echo "$tpl_status" | wc -l | tr -d ' ')"
      atlas_needed="true"
      atlas_reason="$tcnt uncommitted change(s) ready to push"
    elif [[ -d "$ORCHESTRATOR_DIR/.git" ]]; then
      local orch_dirty cur_sha saved_sha
      orch_dirty="$(git -C "$ORCHESTRATOR_DIR" status --short -- "${BLUEPRINT_PATHS[@]}" 2>/dev/null || true)"
      cur_sha="$(git -C "$ORCHESTRATOR_DIR" rev-list -1 HEAD -- "${BLUEPRINT_PATHS[@]}" 2>/dev/null || true)"
      saved_sha="$(cat "$LAST_ORCH_SHA_FILE" 2>/dev/null || true)"
      if [[ -n "$orch_dirty" ]]; then
        atlas_needed="true"
        atlas_reason="uncommitted orchestrator blueprint edits (AGENTS.md/index.html/README.md)"
      elif [[ -n "$saved_sha" && -n "$cur_sha" ]]; then
        if [[ "$cur_sha" != "$saved_sha" ]]; then
          atlas_needed="true"
          atlas_reason="orchestrator blueprint commit ($cur_sha) differs from last synced ($saved_sha)"
        fi
      else
        local orch_ts tpl_ts
        orch_ts="$(git -C "$ORCHESTRATOR_DIR" log -1 --format=%ct -- "${BLUEPRINT_PATHS[@]}" 2>/dev/null || echo 0)"
        tpl_ts="$(git -C "$ATLAS_TEMPLATE_DIR" log -1 --format=%ct 2>/dev/null || echo 0)"
        if [[ "$orch_ts" -gt "$tpl_ts" ]]; then
          atlas_needed="true"
          atlas_reason="orchestrator blueprint files committed more recently than template (review generic delta)"
        fi
      fi
      # Also detect newer plugin SKILL.md or untracked slide_taste_profile.json edits
      if [[ "$atlas_needed" == "false" ]]; then
        local tpl_ts skill_file taste_file
        tpl_ts="$(git -C "$ATLAS_TEMPLATE_DIR" log -1 --format=%ct 2>/dev/null || echo 0)"
        for skill_file in "$HOME/.gemini/config/plugins/atlas-studio/skills/slide-studio/SKILL.md" "$HOME/.gemini/config/plugins/atlas-studio/skills/proposal-studio/SKILL.md"; do
          if [[ -f "$skill_file" ]]; then
            local s_ts
            s_ts="$(date -r "$skill_file" +%s 2>/dev/null || stat -c %Y "$skill_file" 2>/dev/null || echo 0)"
            if [[ "$s_ts" -gt "$tpl_ts" ]]; then
              atlas_needed="true"
              atlas_reason="plugin SKILL.md updated more recently than template"
              break
            fi
          fi
        done
        for taste_file in \
          "$ORCHESTRATOR_DIR/projects/Atlas_Studio/taste_memory/slide_taste_profile.json" \
          "$ORCHESTRATOR_DIR/projects/Atlas_Studio/taste_memory/proposal_taste_profile.json"; do
          if [[ "$atlas_needed" == "false" && -f "$taste_file" ]]; then
            local tf_ts
            tf_ts="$(date -r "$taste_file" +%s 2>/dev/null || stat -c %Y "$taste_file" 2>/dev/null || echo 0)"
            if [[ "$tf_ts" -gt "$tpl_ts" ]]; then
              atlas_needed="true"
              atlas_reason="$(basename "$taste_file") updated more recently than template"
              break
            fi
          fi
        done
      fi
    fi
  else
    atlas_reason="template repo not found ($ATLAS_TEMPLATE_DIR)"
  fi

  local any_needed="false"
  if [[ "$skills_needed" == "true" || "$atlas_needed" == "true" ]]; then
    any_needed="true"
  fi

  echo "SKILLS_TEMPLATE_SYNC_NEEDED=$skills_needed ($skills_reason)"
  echo "ATLAS_TEMPLATE_SYNC_NEEDED=$atlas_needed ($atlas_reason)"
  echo "ANY_SYNC_NEEDED=$any_needed"
}

cmd_sync_skills() {
  local sync_skills_sh="$ORCHESTRATOR_DIR/scripts/sync_public_skills.sh"
  if [[ ! -f "$sync_skills_sh" ]]; then
    echo "❌ Missing $sync_skills_sh" >&2
    exit 1
  fi
  local flags=()
  [[ "$DRY_RUN" == "true" ]] && flags+=(--dry-run)
  [[ "$AUTO_YES" == "true" ]] && flags+=(--yes)
  bash "$sync_skills_sh" "${flags[@]}"
}

cmd_sync_atlas() {
  if [[ ! -d "$ATLAS_TEMPLATE_DIR/.git" ]]; then
    echo "❌ atlas-orchestrator-template git repo not found: $ATLAS_TEMPLATE_DIR" >&2
    exit 1
  fi

  local sync_studio_sh="$ORCHESTRATOR_DIR/scripts/sync_atlas_studio_to_template.sh"
  if [[ -x "$sync_studio_sh" && "$DRY_RUN" != "true" ]]; then
    bash "$sync_studio_sh"
  elif [[ -x "$sync_studio_sh" && "$DRY_RUN" == "true" ]]; then
    echo "ℹ️  [dry-run] Would run sync_atlas_studio_to_template.sh before pushing."
  fi

  run_generic_privacy_gate "$ATLAS_TEMPLATE_DIR"

  local status
  status="$(git -C "$ATLAS_TEMPLATE_DIR" status --short)"
  if [[ -z "$status" ]]; then
    echo "✅ No uncommitted changes in $ATLAS_TEMPLATE_DIR."
    record_atlas_synced_sha
    return 0
  fi

  echo "--- Changed files in atlas-orchestrator-template ---"
  echo "$status" | head -n 40
  local total_count
  total_count="$(echo "$status" | wc -l | tr -d ' ')"
  echo "Total changed entries: $total_count"

  if [[ "$DRY_RUN" == "true" ]]; then
    echo "ℹ️  Dry-run complete for atlas-orchestrator-template. Nothing committed or pushed."
    return 0
  fi

  if [[ "$AUTO_YES" != "true" ]]; then
    read -r -p "Commit and push changes to atlas-orchestrator-template (PUBLIC)? [y/N] " reply
    if [[ ! "$reply" =~ ^[Yy]$ ]]; then
      echo "⏸️  Skipped commit/push for atlas-orchestrator-template."
      return 0
    fi
  fi

  git -C "$ATLAS_TEMPLATE_DIR" add -A
  git -C "$ATLAS_TEMPLATE_DIR" commit -m "sync(template): sanitized orchestrator template update ($(date '+%Y-%m-%d %H:%M'))"
  if git -C "$ATLAS_TEMPLATE_DIR" remote get-url origin >/dev/null 2>&1; then
    git -C "$ATLAS_TEMPLATE_DIR" push -u origin main
    echo "🚀 Pushed atlas-orchestrator-template to origin/main!"
  else
    echo "⚠️  Committed locally, but no 'origin' remote is configured in $ATLAS_TEMPLATE_DIR."
  fi
  record_atlas_synced_sha
}

case "$MODE" in
  check)      cmd_check ;;
  skills)     cmd_sync_skills ;;
  atlas)      cmd_sync_atlas ;;
  mark_atlas) record_atlas_synced_sha && echo "✅ Recorded current orchestrator blueprint SHA as synced." ;;
  all)
    cmd_sync_skills
    cmd_sync_atlas
    ;;
esac
