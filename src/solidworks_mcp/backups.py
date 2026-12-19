"""Timestamped backups of native SolidWorks documents.

A backup is a plain copy plus a small JSON sidecar that records the original
path. Nothing is overwritten unless restore_backup is called with confirm=True.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid

from .errors import SolidWorksError

BACKUP_SUFFIX = ".solidworks-mcp-backup.json"


def _safe_label(label: str | None) -> str:
    text = "".join(c if c.isalnum() or c in "-_" else "_" for c in (label or "")).strip("_")
    return text[:40]


def create_backup(source_path: str, label: str | None = None) -> dict:
    source = os.path.abspath(source_path)
    if not os.path.isfile(source):
        raise SolidWorksError(f"Cannot back up '{source}': the file does not exist.")
    folder = os.path.join(os.path.dirname(source), ".solidworks-mcp-backups")
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    stem, ext = os.path.splitext(os.path.basename(source))
    name = f"{stem}_{stamp}_{_safe_label(label) or 'backup'}_{uuid.uuid4().hex[:6]}{ext}"
    target = os.path.join(folder, name)
    shutil.copy2(source, target)
    metadata = {
        "source": source,
        "backup": target,
        "created": time.time(),
        "label": label,
        "bytes": os.path.getsize(target),
    }
    with open(target + BACKUP_SUFFIX, "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    return {"ok": True, **metadata}


def read_backup(backup_path: str) -> dict:
    path = os.path.abspath(backup_path)
    sidecar = path + BACKUP_SUFFIX
    if not os.path.isfile(path) or not os.path.isfile(sidecar):
        raise SolidWorksError(f"Not a SolidWorks MCP backup (missing file or metadata): {path}")
    with open(sidecar, encoding="utf-8") as f:
        metadata = json.load(f)
    if not metadata.get("source") or not metadata.get("backup"):
        raise SolidWorksError(f"Backup metadata is incomplete: {sidecar}")
    return metadata


def restore_backup(backup_path: str, confirm: bool = False) -> dict:
    if not confirm:
        raise SolidWorksError("Restoring a backup overwrites the original file. Call again with confirm=true.")
    metadata = read_backup(backup_path)
    source = os.path.abspath(metadata["source"])
    backup = os.path.abspath(metadata["backup"])
    if not os.path.isfile(backup):
        raise SolidWorksError(f"Backup file is missing: {backup}")
    os.makedirs(os.path.dirname(source), exist_ok=True)
    shutil.copy2(backup, source)
    return {"ok": True, "restored": source, "from": backup, "bytes": os.path.getsize(source)}


def list_backups(source_path: str | None = None) -> dict:
    if source_path:
        folders = [os.path.join(os.path.dirname(os.path.abspath(source_path)), ".solidworks-mcp-backups")]
    else:
        folders = []
    items = []
    for folder in folders:
        if not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            if not name.endswith(BACKUP_SUFFIX):
                continue
            try:
                metadata = read_backup(os.path.join(folder, name[:-len(BACKUP_SUFFIX)]))
            except (OSError, ValueError, SolidWorksError):
                continue
            items.append(metadata)
    items.sort(key=lambda item: item.get("created", 0), reverse=True)
    return {"ok": True, "count": len(items), "backups": items}
