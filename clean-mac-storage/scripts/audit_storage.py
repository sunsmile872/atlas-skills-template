#!/usr/bin/env python3
"""
Storage & Memory Audit Script for macOS
Part of the clean-mac-storage skill.
Scans disk capacity, RAM/swap, heavy apps, caches, VMs, chat apps, Mail attachments, and iCloud sync folders.
Outputs clean structured text or JSON.
"""

import os
import sys
import subprocess
import shutil
import json
import re
import time
from pathlib import Path

HOME = Path.home()

DEEP = "--quick" not in sys.argv   # deep is the default
DU_TIMEOUT = float(os.environ.get("CMS_DU_TIMEOUT", 0)) or (60 if DEEP else 8)
PARTIAL = []                        # paths whose size could not be fully measured

def get_dir_size_fast(path):
    """du -sk with timeout. On timeout, records the path in PARTIAL (never silently 0)."""
    if not os.path.exists(path):
        return 0
    try:
        res = subprocess.run(
            ["du", "-sk", str(path)],
            capture_output=True,
            text=True,
            timeout=DU_TIMEOUT
        )
        if res.returncode == 0:
            lines = res.stdout.strip().split("\n")
            if lines and lines[-1]:
                parts = lines[-1].split("\t")
                if parts and parts[0].isdigit():
                    return int(parts[0]) * 1024
        return 0
    except subprocess.TimeoutExpired:
        PARTIAL.append(str(path))
        return 0
    except Exception:
        return 0

def format_bytes(b):
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if b < 1024.0:
            return f"{b:.1f} {unit}"
        b /= 1024.0
    return f"{b:.1f} PB"

def check_disk_usage():
    data_mount = "/System/Volumes/Data"
    target = data_mount if os.path.exists(data_mount) else "/"
    total, used, free = shutil.disk_usage(target)
    # APFS: shutil reports container-level (all volumes). df on the Data volume gives its own usage.
    data_used = used
    try:
        out = subprocess.run(["df", "-k", target], capture_output=True, text=True, timeout=10).stdout.splitlines()[-1].split()
        data_used = int(out[2]) * 1024
    except Exception:
        pass
    used_pct = (used / total) * 100
    free_pct = (free / total) * 100
    
    status = "HEALTHY"
    if free_pct < 10:
        status = "CRITICAL (< 10% free)"
    elif free_pct < 15:
        status = "WARNING (< 15% free)"
        
    return {
        "mount": target,
        "total": format_bytes(total),
        "used": format_bytes(used),
        "free": format_bytes(free),
        "used_pct": f"{used_pct:.1f}%",
        "free_pct": f"{free_pct:.1f}%",
        "status": status,
        "free_bytes": free,
        "used_bytes": used,
        "data_volume_used": format_bytes(data_used),
        "data_volume_used_bytes": data_used
    }

def check_external_drives():
    volumes_dir = Path("/Volumes")
    drives = []
    if volumes_dir.exists():
        for item in volumes_dir.iterdir():
            if item.is_dir() and not item.is_symlink() and item.name not in ["Macintosh HD", "Recovery"]:
                try:
                    total, used, free = shutil.disk_usage(item)
                    if total > 1024 * 1024 * 1024:  # > 1GB
                        drives.append({
                            "name": item.name,
                            "path": str(item),
                            "free": format_bytes(free),
                            "total": format_bytes(total)
                        })
                except Exception:
                    pass
    return drives

def scan_heavy_apps(min_size_mb=400):
    apps_dir = Path("/Applications")
    heavy_apps = []
    if apps_dir.exists():
        for app in sorted(apps_dir.glob("*.app")):
            size = get_dir_size_fast(app)
            size_mb = size / (1024 * 1024)
            if size_mb >= min_size_mb:
                heavy_apps.append({
                    "name": app.name,
                    "path": str(app),
                    "size": format_bytes(size),
                    "size_mb": size_mb
                })
    heavy_apps.sort(key=lambda x: x["size_mb"], reverse=True)
    return heavy_apps

def scan_parallels_vms():
    parallels_dir = HOME / "Parallels"
    prl_disk_tool = Path("/Applications/Parallels Desktop.app/Contents/MacOS/prl_disk_tool")
    vms = []
    if not parallels_dir.exists():
        return vms
    for pvm in sorted(parallels_dir.glob("*.pvm")):
        pvm_size = get_dir_size_fast(pvm)
        hdd_info = None
        hdds = list(pvm.glob("*.hdd"))
        if hdds and prl_disk_tool.exists():
            try:
                res = subprocess.run(
                    [str(prl_disk_tool), "compact", "--info", "--hdd", str(hdds[0])],
                    capture_output=True, text=True, timeout=8
                )
                alloc_blocks = used_blocks = None
                for line in res.stdout.splitlines():
                    if "Allocated blocks:" in line:
                        alloc_blocks = int(line.split(":")[1].strip())
                    elif "Used blocks:" in line:
                        used_blocks = int(line.split(":")[1].strip())
                if alloc_blocks is not None and used_blocks is not None:
                    reclaim_gb = max(0.0, (alloc_blocks - used_blocks) / 1024.0)
                    hdd_info = f"Allocated: {alloc_blocks/1024:.1f} GB | Used blocks: {used_blocks/1024:.1f} GB | Directly reclaimable: {reclaim_gb:.1f} GB"
            except Exception:
                pass
        vms.append({
            "name": pvm.name,
            "path": str(pvm),
            "size": format_bytes(pvm_size),
            "hdd_info": hdd_info
        })
    return vms

def scan_hotspots():
    targets = [
        {"name": "Parallels VMs (~/Parallels)", "path": HOME / "Parallels", "type": "vm"},
        {"name": "Notability Container", "path": HOME / "Library/Containers/com.gingerlabs.Notability", "type": "notes"},
        {"name": "Notability ImportSessions (Temp Cache)", "path": HOME / "Library/Group Containers/group.notability/ImportSessions", "type": "cache"},
        {"name": "Apple Notes Group Container", "path": HOME / "Library/Group Containers/group.com.apple.notes", "type": "notes"},
        {"name": "iCloud Notability Sync", "path": HOME / "Library/Mobile Documents/ZP9ZJ4EF3S~com~gingerlabs~Notability", "type": "icloud_sync"},
        {"name": "Apple Mail V10 Storage", "path": HOME / "Library/Mail/V10", "type": "mail"},
        {"name": "User App Caches (~/Library/Caches)", "path": HOME / "Library/Caches", "type": "cache"},
        {"name": "Google Chrome On-Device AI Model (OptGuideOnDeviceModel)", "path": HOME / "Library/Application Support/Google/Chrome/OptGuideOnDeviceModel", "type": "cache"},
        {"name": "Google Chrome Headless Cache", "path": HOME / "Library/Application Support/Google/Chrome-headless", "type": "cache"},
        {"name": "Google Updater Cache", "path": HOME / "Library/Application Support/Google/GoogleUpdater", "type": "cache"},
        {"name": "macOS MediaAnalysis Cache (mediaanalysisd)", "path": HOME / "Library/Containers/com.apple.mediaanalysisd/Data/Library/Caches", "type": "cache"},
        {"name": "Safari Container Cache", "path": HOME / "Library/Containers/com.apple.Safari/Data/Library/Caches", "type": "cache"},
        {"name": "NPM Package Cache (~/.npm)", "path": HOME / ".npm", "type": "cache"},
        {"name": "iCloud Books Sync", "path": HOME / "Library/Mobile Documents/iCloud~com~apple~iBooks", "type": "icloud_sync"},
        {"name": "LINE Mac Data", "path": HOME / "Library/Group Containers/VUTU7AKEUR.jp.naver.line.mac", "type": "chat_data"},
        {"name": "Trash (~/.Trash)", "path": HOME / ".Trash", "type": "trash"},
        {"name": "Python / Tool Cache (~/.cache)", "path": HOME / ".cache", "type": "cache"},
    ]
    
    results = []
    for t in targets:
        p = t["path"]
        if p.exists():
            size = get_dir_size_fast(p)
            if size > 50 * 1024 * 1024:  # Only report if > 50 MB
                results.append({
                    "name": t["name"],
                    "path": str(p),
                    "type": t["type"],
                    "size": format_bytes(size),
                    "size_bytes": size
                })
    results.sort(key=lambda x: x["size_bytes"], reverse=True)
    return results

# ---------------------------------------------------------------- deep scanners
PROTECTED_HINTS = ["group.com.apple.notes", "com.gingerlabs.Notability", "Photos Library", "photoslibrary",
                   "VUTU7AKEUR.jp.naver.line.mac", "com.apple.mediaanalysisd", "com.apple.Notes", "Library/Mail"]
IN_USE_RULES = [  # (path substring, process name regex, advice)
    ("code_sign_clone", "Google Chrome", "quit Chrome first"),
    ("Google/Chrome", "Google Chrome", "quit Chrome first"),
    (".cache/uv", "uv run|aesthetic_mcp|resident_mcp|hermes", "Hermes MCP holds this cache; stop Hermes gateway first"),
    (".hermes", "hermes", "Hermes is running; do NOT delete runtime"),
    ("spotify", "Spotify", "quit Spotify first"),
    ("line.mac", "LINE", "quit LINE first"),
    ("Parallels", "prl_|Parallels", "shut down Parallels first"),
]

def run(cmd, timeout=60):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, shell=isinstance(cmd, str)).stdout
    except Exception:
        return ""

def du_children(path, min_mb, timeout=90):
    """du -d1 over a directory; returns children >= min_mb as (bytes, path)."""
    out = []
    if not os.path.exists(path):
        return out
    try:
        res = subprocess.run(["du", "-d1", "-k", str(path)], capture_output=True, text=True, timeout=min(timeout, DU_TIMEOUT) if os.environ.get("CMS_DU_TIMEOUT") else timeout)
        text = res.stdout
    except subprocess.TimeoutExpired as e:
        PARTIAL.append(str(path))
        text = (e.stdout or b"").decode(errors="ignore") if isinstance(e.stdout, bytes) else (e.stdout or "")
    for line in text.splitlines():
        parts = line.split("\t", 1)
        if len(parts) == 2 and parts[0].isdigit() and parts[1] != str(path):
            b = int(parts[0]) * 1024
            if b >= min_mb * 1024 * 1024:
                out.append((b, parts[1]))
    return sorted(out, reverse=True)

def classify(path):
    p = str(path)
    if any(h in p for h in PROTECTED_HINTS):
        return "⛔ PROTECTED"
    if any(k in p for k in ["/Caches", "/.cache", "/.npm", "code_sign_clone", "crx_cache", "ShipIt", "OptGuide", "node-gyp", "__pycache__"]):
        return "🟢 CACHE"
    if any(k in p for k in ["node_modules", ".venv", "/venv", "/installs/", ".local/share/uv"]):
        return "🟡 REGENERABLE"
    if any(k in p for k in ["/.gemini/antigravity/conversations", "/.gemini/antigravity/brain", "/.hermes"]):
        return "🟡 AI DATA"
    return "🔴 REVIEW"

def annotate(path):
    p = str(path)
    notes = []
    procs = run("ps -axo command")
    for sub, rx, advice in IN_USE_RULES:
        if sub.lower() in p.lower() and re.search(rx, procs, re.I):
            notes.append(f"⚠️ IN USE: {advice}")
    if "code_sign_clone" in p or "/var/folders" in p:
        notes.append("du overcounts APFS clones; measure real gain with df")
    try:
        age = (time.time() - os.path.getmtime(p)) / 86400
        if age > 30:
            notes.append(f"stale {int(age)}d")
    except Exception:
        pass
    return "; ".join(notes)

def item(b, path):
    return {"path": str(path), "size": format_bytes(b), "size_bytes": b,
            "risk": classify(path), "note": annotate(path)}

def scan_temp_folders():
    d = run(["getconf", "DARWIN_USER_DIR"]).strip()
    out = []
    for sub in ["X", "C", "T"]:
        for b, p in du_children(os.path.join(d, sub), 100):
            out.append(item(b, p))
    return sorted(out, key=lambda x: -x["size_bytes"])

def scan_library_discovery():
    out = []
    for sub in ["Application Support", "Caches", "Containers", "Group Containers", "Logs", "Developer"]:
        for b, p in du_children(HOME / "Library" / sub, 200):
            out.append(item(b, p))
    for b, p in du_children(Path("/Library"), 200):
        out.append(item(b, p))
    return sorted(out, key=lambda x: -x["size_bytes"])

def scan_ai_dev_data():
    out = {"dirs": [], "regenerable": [], "conversations": 0, "brain_top": []}
    roots = [".gemini/antigravity", ".hermes", ".cache", ".npm", ".local/share", ".ollama", ".lmstudio",
             ".cursor", ".claude", ".codex", ".vscode", ".docker"]
    for r in roots:
        p = HOME / r
        if p.exists():
            for b, c in (du_children(p, 150) or [(get_dir_size_fast(p), str(p))]):
                if b >= 150 * 1024 * 1024:
                    out["dirs"].append(item(b, c))
    conv = HOME / ".gemini/antigravity/conversations"
    if conv.exists():
        out["conversations"] = len(list(conv.iterdir()))
    out["brain_top"] = [item(b, c) for b, c in du_children(HOME / ".gemini/antigravity/brain", 50)[:10]]
    ws = HOME / "Gemini Antigravity"
    if ws.exists():
        names = "node_modules|.venv|venv|dist|build|.next"
        found = run(f"find '{ws}' -maxdepth 5 \\( -name node_modules -o -name .venv -o -name venv \\) -type d -prune 2>/dev/null", 90).split("\n")
        for f in filter(None, found):
            b = get_dir_size_fast(f)
            if b >= 50 * 1024 * 1024:
                proj = os.path.dirname(f)
                newest = run(f"find '{proj}' -type f -not -path '*/node_modules/*' -not -path '*/.venv/*' -not -path '*/venv/*' -not -path '*/.git/*' -exec stat -f '%m' {{}} + 2>/dev/null | sort -rn | head -1", 30).strip()
                days = int((time.time() - int(newest)) / 86400) if newest.isdigit() else None
                it = item(b, f)
                it["project_untouched_days"] = days
                out["regenerable"].append(it)
    out["dirs"].sort(key=lambda x: -x["size_bytes"])
    out["regenerable"].sort(key=lambda x: -x["size_bytes"])
    return out

def scan_apfs_and_system():
    info = {"containers": [], "snapshots": [], "apps_ge_200mb": []}
    cur = None
    for line in run(["diskutil", "apfs", "list"]).splitlines():
        m = re.search(r"Name:\s+(.+?) \(", line)
        if m:
            cur = m.group(1)
        m = re.search(r"Capacity Consumed:\s+(\d+) B", line)
        if m and cur:
            info["containers"].append({"volume": cur, "size": format_bytes(int(m.group(1))), "size_bytes": int(m.group(1))})
            cur = None
    snaps = run(["tmutil", "listlocalsnapshots", "/"]).splitlines()
    info["snapshots"] = [s for s in snaps if s.strip() and not s.startswith("Snapshots")]
    for a in sorted(Path("/Applications").iterdir()):
        if not a.is_dir():
            continue
        b = get_dir_size_fast(a)
        if b >= 200 * 1024 * 1024:
            info["apps_ge_200mb"].append({"name": a.name, "size": format_bytes(b), "size_bytes": b})
    info["apps_ge_200mb"].sort(key=lambda x: -x["size_bytes"])
    return info

def scan_large_files(min_mb=300, limit=20):
    cmd = (f"find '{HOME}' -xdev \\( -path '*/Library' -o -path '*.photoslibrary' -o -path '*/.Trash' \\) -prune "
           f"-o -type f -size +{min_mb}M -print0 2>/dev/null | xargs -0 stat -f '%z|%m|%N' 2>/dev/null")
    rows = []
    for line in run(cmd, 180).splitlines():
        try:
            sz, mt, name = line.split("|", 2)
            rows.append((int(sz), int(mt), name))
        except ValueError:
            pass
    rows.sort(reverse=True)
    return [{"path": n, "size": format_bytes(s), "size_bytes": s,
             "age_days": int((time.time() - m) / 86400), "risk": "🔴 REVIEW"} for s, m, n in rows[:limit]]

def scan_installers():
    out = []
    for d in ["Downloads", "Desktop"]:
        base = HOME / d
        if not base.exists():
            continue
        for f in base.iterdir():
            if f.suffix.lower() in (".dmg", ".pkg", ".zip", ".iso") and f.is_file():
                age = (time.time() - f.stat().st_mtime) / 86400
                if age > 30:
                    out.append({"path": str(f), "size": format_bytes(f.stat().st_size),
                                "size_bytes": f.stat().st_size, "age_days": int(age), "risk": "🟡 STALE INSTALLER"})
    return sorted(out, key=lambda x: -x["size_bytes"])

def reconcile(disk, deep):
    """Explain gap between df 'used' and what the scan found."""
    scanned = 0
    seen = set()
    for key in ("temp_folders", "library_discovery"):
        for i in deep.get(key, []):
            if i["path"] not in seen:
                seen.add(i["path"]); scanned += i["size_bytes"]
    for i in deep.get("ai_dev_data", {}).get("dirs", []):
        if i["path"] not in seen:
            seen.add(i["path"]); scanned += i["size_bytes"]
    for a in deep.get("system", {}).get("apps_ge_200mb", []):
        scanned += a["size_bytes"]
    used = disk["data_volume_used_bytes"]
    return {"df_used": format_bytes(used), "identified_in_scan": format_bytes(scanned),
            "unaccounted": format_bytes(max(0, used - scanned)),
            "hint": "Compared against the Data volume only (df). Unaccounted = Photos/Mail/Notes internals, items under thresholds, APFS clone/purgeable effects. System/Preboot/Recovery are separate volumes (see APFS list)."}

def save_and_diff(data):
    state = HOME / ".cache/clean-mac-storage"
    state.mkdir(parents=True, exist_ok=True)
    f = state / "last_audit.json"
    diff = None
    if f.exists():
        try:
            prev = json.loads(f.read_text())
            diff = {"prev_used_bytes": prev["disk"]["used_bytes"],
                    "delta": format_bytes(abs(data["disk"]["used_bytes"] - prev["disk"]["used_bytes"])),
                    "direction": "grew" if data["disk"]["used_bytes"] > prev["disk"]["used_bytes"] else "shrank",
                    "since": prev.get("timestamp")}
        except Exception:
            pass
    data["timestamp"] = time.strftime("%Y-%m-%d %H:%M")
    f.write_text(json.dumps(data))
    return diff

def main():
    as_json = "--json" in sys.argv
    disk = check_disk_usage()
    data = {
        "mode": "deep" if DEEP else "quick",
        "disk": disk,
        "external_drives": check_external_drives(),
        "heavy_apps": scan_heavy_apps(),
        "hotspots": scan_hotspots(),
        "parallels_vms": scan_parallels_vms(),
    }
    if DEEP:
        data["temp_folders"] = scan_temp_folders()
        data["library_discovery"] = scan_library_discovery()
        data["ai_dev_data"] = scan_ai_dev_data()
        data["system"] = scan_apfs_and_system()
        data["large_files"] = scan_large_files()
        data["installers"] = scan_installers()
        data["reconcile"] = reconcile(disk, data)
    data["partial_scans"] = sorted(set(PARTIAL))
    data["diff_since_last"] = save_and_diff(data)

    if as_json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return

    def show(title, rows, limit=15):
        if rows:
            print(f"\n{title}")
            for r in rows[:limit]:
                note = f"  [{r['note']}]" if r.get("note") else ""
                age = f" ({r['age_days']}d old)" if "age_days" in r else ""
                days = f" (project untouched {r['project_untouched_days']}d)" if r.get("project_untouched_days") is not None else ""
                print(f"   • {r['size']:>9}  {r.get('risk','')}  {r['path']}{age}{days}{note}")

    print("=" * 60)
    print(f"📊 macOS Storage Audit ({data['mode']}): {disk['status']}")
    print(f"   Container: {disk['used']} used / {disk['total']} ({disk['used_pct']} full), {disk['free']} free ({disk['free_pct']})")
    print(f"   Data volume (df): {disk['data_volume_used']}  (System/Preboot/Recovery/VM are separate volumes)")
    if data["diff_since_last"]:
        d = data["diff_since_last"]
        print(f"   Since {d['since']}: used {d['direction']} by {d['delta']}")
    print("=" * 60)
    for d in data["external_drives"]:
        print(f"💾 {d['name']} ({d['path']}): {d['free']} free of {d['total']}")
    print("\n🔥 Known Hotspots:")
    for h in data["hotspots"]:
        print(f"   • {h['size']:>9}  {h['name']}")
    if DEEP:
        show("🗂️  Temp folders (/var/folders):", data["temp_folders"])
        show("📚 ~/Library & /Library discovery (>=200 MB):", data["library_discovery"], 25)
        ai = data["ai_dev_data"]
        print(f"\n🤖 AI / Dev tool data  (Antigravity conversations: {ai['conversations']})")
        show("   Tool folders (>=150 MB):", ai["dirs"], 20)
        show("   Regenerable deps (node_modules/.venv):", ai["regenerable"], 20)
        show("   Biggest Antigravity brain folders:", ai["brain_top"], 10)
        sysd = data["system"]
        print("\n🧱 APFS volumes:")
        for c in sysd["containers"]:
            print(f"   • {c['size']:>9}  {c['volume']}")
        print(f"   Local snapshots: {len(sysd['snapshots'])}")
        print("\n📦 Applications (>=200 MB):")
        for a in sysd["apps_ge_200mb"][:15]:
            print(f"   • {a['size']:>9}  {a['name']}")
        show("🐘 Large files (>=300 MB, excl. Photos/Library):", data["large_files"], 20)
        show("💿 Stale installers (>30d):", data["installers"], 10)
        r = data["reconcile"]
        print(f"\n🧮 Reconcile: df used {r['df_used']} | identified {r['identified_in_scan']} | unaccounted {r['unaccounted']}")
        print(f"   {r['hint']}")
    if data["parallels_vms"]:
        print("\n🖥️  Parallels VMs:")
        for vm in data["parallels_vms"]:
            print(f"   • {vm['name']}: {vm['size']}  {vm.get('hdd_info') or ''}")
    if data["partial_scans"]:
        print("\n⚠️  Incomplete (timeout) – sizes may be understated:")
        for p in data["partial_scans"]:
            print(f"   - {p}")
    print("\n" + "=" * 60)
    print("Read-only audit. Nothing was deleted. Verify real gains with df before/after.")

if __name__ == "__main__":
    main()
