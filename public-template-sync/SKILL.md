---
name: public-template-sync
description: >-
  Check drift, sanitize personal data, and push updates to both public Atlas templates
  (atlas-skills-template and atlas-orchestrator-template). Use when updating skill or
  orchestrator templates, checking template sync status, or after git checkpoint,
  agent edits, or skill upgrades.
---

# Public Template Sync (`public-template-sync`)

Synchronizes local upgrades safely to the two public template repositories without leaking personal paths, credentials, clinical institution details, or private finance data:
1. **`atlas-skills-template`** — automated sanitized mirror of `~/.gemini/config/skills/` (via `sync_public_skills.sh`).
2. **`atlas-orchestrator-template`** — domain-agnostic blueprint (`AGENTS.md`, `index.html`, `README.md`, `BOOTSTRAP.md`, `scripts/`).

---

## Core Guardrail: Never Blind-Copy Personal `AGENTS.md`
Personal orchestrator files (`atlas-orchestrator/AGENTS.md`) contain local clinical, clinic, and financial specifics, whereas `atlas-orchestrator-template/AGENTS.md` is a generic public blueprint. Always port **universal architectural changes only** into `atlas-orchestrator-template` in generic English form, then let the Privacy & Secret Gate verify zero leaks before committing.

---

## Workflows

### 1. Drift & Sync Status Check (`--check`, Read-Only)
Run after `git checkpoint` or whenever checking whether public templates are behind:
```bash
bash ~/.gemini/config/skills/public-template-sync/scripts/sync_public_templates.sh --check
```
Outputs `SKILLS_TEMPLATE_SYNC_NEEDED`, `ATLAS_TEMPLATE_SYNC_NEEDED`, and `ANY_SYNC_NEEDED`.

### 2. Sync Skills Template Only (`--skills`)
Sanitizes `~/.gemini/config/skills/`, runs the Privacy & Secret Gate, commits, and pushes `atlas-skills-template`:
```bash
bash ~/.gemini/config/skills/public-template-sync/scripts/sync_public_templates.sh --skills --yes
```

### 3. Sync Orchestrator Template Only (`--atlas`)
1. Inspect recent commits/diffs in `atlas-orchestrator` (`AGENTS.md`, `index.html`, `README.md`, `scripts/`).
2. Port universal rules, guardrails, recipes, or UI updates into `atlas-orchestrator-template` in clean, domain-agnostic wording (never copying personal names, institutions, finance figures, or private repo links).
3. Review `git -C "$HOME/Gemini Antigravity/atlas-orchestrator-template" diff`, then run:
```bash
bash ~/.gemini/config/skills/public-template-sync/scripts/sync_public_templates.sh --atlas --yes
```

### 4. Sync Both Public Templates (`--all`)
```bash
# Preview & privacy check first:
bash ~/.gemini/config/skills/public-template-sync/scripts/sync_public_templates.sh --all --dry-run

# Commit & push both templates after user confirmation:
bash ~/.gemini/config/skills/public-template-sync/scripts/sync_public_templates.sh --all --yes
```
