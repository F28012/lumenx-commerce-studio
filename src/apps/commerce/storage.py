"""Thread-safe local JSON storage and safe file helpers for the commerce sub-app."""

from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import CommerceAsset, CommerceJob, CommerceSettings, ProductSKU, utc_now_iso


class CommerceStorage:
    """Zero-config local JSON database + structured media directory tree."""

    def __init__(self, data_dir: Path | str) -> None:
        self.root = Path(data_dir).expanduser().resolve() / "commerce"
        self.uploads_dir = self.root / "uploads"
        self.images_dir = self.root / "images"
        self.videos_dir = self.root / "videos"
        self.exports_dir = self.root / "exports"
        self.db_path = self.root / "db.json"
        self._lock = threading.RLock()
        self.ensure_dirs()
        self._ensure_db()

    def ensure_dirs(self) -> None:
        for d in (self.root, self.uploads_dir, self.images_dir, self.videos_dir, self.exports_dir):
            d.mkdir(parents=True, exist_ok=True)

    def _default_db(self) -> Dict[str, Any]:
        return {
            "version": 1,
            "skus": {},
            "assets": {},
            "jobs": {},
            "settings": CommerceSettings().model_dump(),
        }

    def _ensure_db(self) -> None:
        with self._lock:
            if not self.db_path.exists():
                self._write_db_unlocked(self._default_db())

    def _read_db_unlocked(self) -> Dict[str, Any]:
        if not self.db_path.exists():
            return self._default_db()
        try:
            data = json.loads(self.db_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("skus", {})
                data.setdefault("assets", {})
                data.setdefault("jobs", {})
                data.setdefault("settings", CommerceSettings().model_dump())
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return self._default_db()

    def _write_db_unlocked(self, data: Dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f".db.{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.db_path)

    def resolve_media_path(self, rel_path: str) -> Path:
        """Resolve a commerce-relative path safely preventing path traversal."""
        cleaned = rel_path.lstrip("/").replace("\\", "/")
        candidate = (self.root / cleaned).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("Invalid media path outside commerce directory")
        return candidate

    def media_url(self, rel_path: str) -> str:
        cleaned = rel_path.lstrip("/").replace("\\", "/")
        return f"/files/commerce/{cleaned}"

    # ── Settings ──
    def get_settings(self) -> CommerceSettings:
        with self._lock:
            db = self._read_db_unlocked()
            return CommerceSettings(**(db.get("settings") or {}))

    def save_settings(self, settings: CommerceSettings) -> CommerceSettings:
        with self._lock:
            db = self._read_db_unlocked()
            db["settings"] = settings.model_dump()
            self._write_db_unlocked(db)
            return settings

    # ── SKUs ──
    def list_skus(self) -> List[ProductSKU]:
        with self._lock:
            db = self._read_db_unlocked()
            items = [ProductSKU(**raw) for raw in db["skus"].values()]
            items.sort(key=lambda s: s.updated_at, reverse=True)
            return items

    def get_sku(self, sku_id: str) -> Optional[ProductSKU]:
        with self._lock:
            raw = self._read_db_unlocked()["skus"].get(sku_id)
            return ProductSKU(**raw) if raw else None

    def save_sku(self, sku: ProductSKU) -> ProductSKU:
        with self._lock:
            db = self._read_db_unlocked()
            sku.updated_at = utc_now_iso()
            db["skus"][sku.id] = sku.model_dump()
            self._write_db_unlocked(db)
            return sku

    def delete_sku(self, sku_id: str) -> bool:
        with self._lock:
            db = self._read_db_unlocked()
            if sku_id not in db["skus"]:
                return False
            del db["skus"][sku_id]
            asset_ids = [aid for aid, a in db["assets"].items() if a.get("sku_id") == sku_id]
            for aid in asset_ids:
                asset = db["assets"].pop(aid)
                rel = asset.get("file_rel_path")
                if rel:
                    try:
                        p = self.resolve_media_path(rel)
                        if p.is_file():
                            p.unlink()
                    except Exception:
                        pass
            job_ids = [jid for jid, j in db["jobs"].items() if j.get("sku_id") == sku_id]
            for jid in job_ids:
                db["jobs"].pop(jid, None)
            self._write_db_unlocked(db)
            return True

    # ── Assets ──
    def list_assets(self, sku_id: Optional[str] = None) -> List[CommerceAsset]:
        with self._lock:
            db = self._read_db_unlocked()
            items = [
                CommerceAsset(**raw)
                for raw in db["assets"].values()
                if sku_id is None or raw.get("sku_id") == sku_id
            ]
            items.sort(key=lambda a: a.created_at, reverse=True)
            return items

    def get_asset(self, asset_id: str) -> Optional[CommerceAsset]:
        with self._lock:
            raw = self._read_db_unlocked()["assets"].get(asset_id)
            return CommerceAsset(**raw) if raw else None

    def save_asset(self, asset: CommerceAsset) -> CommerceAsset:
        with self._lock:
            db = self._read_db_unlocked()
            db["assets"][asset.id] = asset.model_dump()
            self._write_db_unlocked(db)
            return asset

    def delete_asset(self, asset_id: str) -> bool:
        with self._lock:
            db = self._read_db_unlocked()
            raw = db["assets"].pop(asset_id, None)
            if raw is None:
                return False
            rel = raw.get("file_rel_path")
            if rel:
                try:
                    p = self.resolve_media_path(rel)
                    if p.is_file():
                        p.unlink()
                except Exception:
                    pass
            sku_raw = db["skus"].get(raw.get("sku_id"))
            if sku_raw and sku_raw.get("primary_asset_id") == asset_id:
                sku_raw["primary_asset_id"] = None
            self._write_db_unlocked(db)
            return True

    # ── Jobs ──
    def list_jobs(self, sku_id: Optional[str] = None, limit: int = 100) -> List[CommerceJob]:
        with self._lock:
            db = self._read_db_unlocked()
            items = [
                CommerceJob(**raw)
                for raw in db["jobs"].values()
                if sku_id is None or raw.get("sku_id") == sku_id
            ]
            items.sort(key=lambda j: j.created_at, reverse=True)
            return items[:limit]

    def get_job(self, job_id: str) -> Optional[CommerceJob]:
        with self._lock:
            raw = self._read_db_unlocked()["jobs"].get(job_id)
            return CommerceJob(**raw) if raw else None

    def save_job(self, job: CommerceJob) -> CommerceJob:
        with self._lock:
            db = self._read_db_unlocked()
            job.updated_at = utc_now_iso()
            db["jobs"][job.id] = job.model_dump()
            self._write_db_unlocked(db)
            return job
