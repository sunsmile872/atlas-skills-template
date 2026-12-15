---
name: git-checkpoint
description: >-
  Initializes projects into Private GitHub repositories, performs Hybrid Git + Google Drive Checkpoints (code/Markdown in GitHub + versioned Time Capsule binaries in Google Drive), supports new-user Private Template onboarding, and provides safe non-destructive Time Travel rollbacks. Use whenever the user asks to upload a project to GitHub, set up private backup, create a checkpoint, auto-save changes, restore large files from Drive, or roll back to a previous version.
---

# 🚀 Hybrid Git + Google Drive Checkpoint Engine

## 📌 Overview
The **`git-checkpoint`** skill turns **Git/GitHub + Google Drive** into a unified, zero-bloat **Hybrid Time Capsule**:
- **Git / GitHub (Private by default)**: Tracks all lightweight text files (code, Markdown, JSON, configs) plus `.hybrid-manifest.json` linking each commit to exact Google Drive file snapshots.
- **Google Drive (Opt-in via `.hybridsync`)**: Stores heavy deliverables and media (`.pdf`, `.docx`, `.pptx`, `.xlsx`, `.mp4`, `.mov`, `.m4a`, and `outputs/` images) in a 2-zone structure under `Antigravity_Checkpoints/<project>/`:
  - `latest/` — clean mirror matching your local folder tree (updated in-place so links stay stable for iPad/web viewing).
  - `_snapshots/` — immutable content-addressed blobs (`<sha12>__<filename>`) so `rollback` / `restore` can download the **exact** matching version via `gdrive` CLI forever.

```mermaid
flowchart TD
    A[User Request] --> B{Action Type?}
    B -->|New / Template Private Setup| C[Detach Template -> Private GitHub Repo -> Init Drive .hybridsync]
    B -->|Save / Checkpoint| D[1. Sync Changed Binaries to Drive & Update .hybrid-manifest.json]
    D --> E[2. Stage All & Commit Code + Manifest]
    E --> F[3. Push to GitHub origin]
    B -->|Safe Time Travel Rollback| G[Auto-Save Safety Commit -> Checkout Target Tree -> Restore Drive Snapshots -> Commit Revert]
    B -->|Hydrate / Restore| H[Download Missing Local Binaries from Drive Manifest]
```

---

## 🎯 When to Trigger
Activate this skill whenever:
1. **New Project / Private Template Onboarding**:
   * *"อัพลง github ที"*, *"สร้าง repo บน github"*, *"setup private backup"*, *"ตั้งค่า git กับ google drive ส่วนตัว"*.
2. **Hybrid Auto-Save / Cloud Checkpoint**:
   * *"เซฟขึ้น git ที"*, *"checkpoint โค้ด"*, *"autosave"*, *"@atlas checkpoint"*, *"สร้างจุดเซฟ"*.
3. **Inspection, Hydration & Safe Time Travel**:
   * *"ขอดูจุดเซฟล่าสุด"*, *"ย้อนกลับไปจุดเซฟเดิม"*, *"rollback to previous version"*, *"ดึงไฟล์ใหญ่จาก Drive กลับมาลงเครื่อง"*.

---

## 🛠️ Step-by-Step Workflows

### 🔐 Mode 1: Private Template Setup (`setup-private`)
For a new user who cloned a public template (e.g., `atlas-orchestrator-template`):
```bash
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh setup-private "<WORKSPACE_DIR>" "[REPO_NAME]"
```
What it does automatically:
1. Renames public template `origin` → `upstream` (so template updates can still be fetched).
2. Verifies local Git `user.name` and `user.email` (never hardcodes personal credentials).
3. Creates the user's own **Private GitHub Repository** (`private: true`) using `gh` CLI, `GITHUB_TOKEN`, or macOS Keychain.
4. Copies `.hybridsync.example` → `.hybridsync` (if present), creates `Antigravity_Checkpoints/<repo_name>/{latest,_snapshots}` on the user's Google Drive, and writes their folder IDs into `.hybridsync` *(degrades gracefully if `gdrive` isn't connected yet)*.
5. Pushes the initial private commit to `origin`.

### 🌟 Mode 2: New Project Inception (`init`)
```bash
# Private by default (recommended):
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh init "<WORKSPACE_DIR>" "[REPO_NAME]" "[DESCRIPTION]"
# Or Public (enables GitHub Pages if index.html exists):
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh init "<WORKSPACE_DIR>" "[REPO_NAME]" "[DESCRIPTION]" --public
```

### 💾 Mode 3: Hybrid Cloud Checkpoint (`save` / `checkpoint`)
```bash
# Full Hybrid Save (Drive sync first -> update .hybrid-manifest.json -> Git commit & push):
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh save "<WORKSPACE_DIR>" "[COMMIT_MESSAGE]"

# Preview without uploading or committing:
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh save "<WORKSPACE_DIR>" --dry-run

# Git-only fast save (skip Drive scan):
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh save "<WORKSPACE_DIR>" "[COMMIT_MESSAGE]" --skip-drive
```
*If `.hybridsync` is not present in `<WORKSPACE_DIR>`, `save` runs in standard fast Git-only mode.*

**Post-Checkpoint Public Template Smart Check (when `public-template-sync` is installed):**
After `git_checkpoint.sh save` completes, run:
```bash
bash ~/.gemini/config/skills/public-template-sync/scripts/sync_public_templates.sh --check
```
If `ANY_SYNC_NEEDED=true`, ask the user at the end of your reply whether they also want to sanitize and push updates to **`atlas-skills-template`** and **`atlas-orchestrator-template`**. If `ANY_SYNC_NEEDED=false`, add a 1-line note (`Templates: up-to-date`). Never auto-push public template repositories without explicit user confirmation.

### 📊 Mode 4: Status Inspection (`status`)
```bash
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh status "<WORKSPACE_DIR>"
```
Displays branch, remote, last 5 checkpoints, uncommitted Git changes, AND pending Google Drive uploads/updates.

### ⏪ Mode 5: Safe Non-Destructive Time Travel (`rollback`)
```bash
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh rollback "<WORKSPACE_DIR>" "HEAD~1"
# Or by commit hash:
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh rollback "<WORKSPACE_DIR>" "<COMMIT_HASH>"
```
* **Never destroys history** (no `git reset --hard`, no `git push -f`).
* Auto-saves any unsaved work as a safety commit first.
* Restores the exact Git tree AND downloads the matching binary snapshots from Google Drive (`_snapshots/`).
* Any newer local binary files not in the target checkpoint are safely moved into `.hybrid-rollback-stash/<timestamp>/` (gitignored).
* Records the rollback as a new forward commit so you can always travel forward again.

### 📥 Mode 6: Hydrate Local Binaries on a New Machine (`restore`)
```bash
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh restore "<WORKSPACE_DIR>"
```
Downloads all missing or mismatched large files listed in `.hybrid-manifest.json` from Google Drive.

### ☁️ Mode 7: Connect Google Drive Later (`init-drive`)
```bash
~/.gemini/config/skills/git-checkpoint/scripts/git_checkpoint.sh init-drive "<WORKSPACE_DIR>" "[PROJECT_FOLDER_NAME]"
```

---

## 🔒 Security & Portability Guardrails
1. **Zero Hardcoded Identity**: Scripts read `git config user.name` / `user.email` and retrieve GitHub credentials dynamically (`gh auth token` → `GITHUB_TOKEN` → `osxkeychain`).
2. **Allowlist-Only Drive Sync**: `.hybridsync` explicitly specifies allowed folders and extensions while excluding `.env`, `*.key`, `*.pem`, `token.json`, `client_secret*.json`, `.venv`, `node_modules`, `tmp_downloads`, `textbook reference`, and `audit_buffer`.
3. **Incremental Manifest Safety**: During large initial uploads, `.hybrid-manifest.json` is saved every 10 files so interrupted transfers resume cleanly with zero duplicate uploads.

---

## 💬 User Response Format
When completing a checkpoint, present the result cleanly:

```markdown
✅ **บันทึก Hybrid Checkpoint เรียบร้อยแล้วครับ!**
* 📌 **Commit**: `<short-hash>` — `<message>`
* 🕒 **เวลา**: `YYYY-MM-DD HH:MM:SS`
* 📂 **GitHub Commits**: https://github.com/<user>/<repo>/commits/main
* ☁️ **Google Drive**: https://drive.google.com/drive/folders/<folder_id> *(อัปโหลดใหม่ X / อัปเดต Y / ไม่เปลี่ยน Z ไฟล์)*
* 🧩 **Public Templates**: *(ระบุผล `--check` — ถ้ามี drift ให้ถามผู้ใช้ว่าต้องการอัปเดต `atlas-skills-template` และ `atlas-orchestrator-template` ด้วยหรือไม่)*
```
