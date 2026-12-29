"""Execution engine for the cross-border e-commerce AI visual workbench."""

from __future__ import annotations

import json
import mimetypes
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from ...models.comfyui_provider import ComfyUIProvider, ComfyUIProviderError, workflow_uses_placeholder
from ...models.newbi_provider import NewBiProvider, NewBiProviderError
from ...utils import get_logger
from .comfyui_presets import (
    apply_i2i_strength_override,
    detect_local_comfyui_presets,
    image_dimensions_for_comfy,
    infer_comfyui_model_tag,
    wan_dimensions_for_aspect,
    wan_frame_count,
)
from .media_ops import (
    ffmpeg_available,
    fit_on_white_canvas,
    inspect_image,
    probe_video,
    render_storyboard_mp4,
    upscale_image_local,
)
from .models import (
    AssetKind,
    CommerceAsset,
    CommerceJob,
    CommerceSettings,
    CreateSKURequest,
    ImageJobRequest,
    JobStatus,
    JobType,
    Marketplace,
    ProductSKU,
    ProviderId,
    StoryboardPlanRequest,
    StoryboardRenderRequest,
    SuiteJobRequest,
    ToolJobRequest,
    UpdateCommerceSettingsRequest,
    UpdateSKURequest,
)
from .presets import (
    MARKETPLACE_PRESETS,
    SUITE_TEMPLATES,
    TOOL_PRESETS,
    build_image_prompt,
    build_storyboard_plan,
    get_slot_spec,
)
from .storage import CommerceStorage

logger = get_logger(__name__)


def _api_size_for_dims(width: int, height: int, fallback: str = "1024x1024") -> str:
    if width <= 0 or height <= 0:
        return fallback
    ratio = width / height
    if ratio > 1.2:
        return "1536x1024"
    if ratio < 0.85:
        return "1024x1536"
    return "1024x1024"


def _short_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class CommerceService:
    """Coordinates SKUs, assets, lineage, dual-mode providers, and async jobs."""

    def __init__(
        self,
        storage: CommerceStorage,
        *,
        runtime_env: Optional[Dict[str, str]] = None,
        newbi_provider: Optional[NewBiProvider] = None,
        comfyui_provider: Optional[ComfyUIProvider] = None,
        max_workers: int = 4,
    ) -> None:
        self.storage = storage
        self._env = dict(runtime_env or {})
        self._injected_newbi = newbi_provider
        self._injected_comfyui = comfyui_provider
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="commerce-job")

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=False)

    # ── Providers ──
    def _newbi_api_key(self) -> str:
        return (self._env.get("NEW_BI_API_KEY") or "").strip()

    def get_newbi_provider(self) -> NewBiProvider:
        if self._injected_newbi is not None:
            return self._injected_newbi
        settings = self.storage.get_settings()
        base_url = self._env.get("NEW_BI_BASE_URL") or settings.newbi_base_url
        return NewBiProvider(api_key=self._newbi_api_key(), base_url=base_url)

    def get_comfyui_provider(self) -> ComfyUIProvider:
        if self._injected_comfyui is not None:
            return self._injected_comfyui
        settings = self.storage.get_settings()
        base_url = self._env.get("COMFYUI_BASE_URL") or settings.comfyui_base_url
        return ComfyUIProvider(base_url=base_url)

    def public_settings(self) -> Dict[str, Any]:
        settings = self.storage.get_settings()
        return {
            **settings.model_dump(),
            "newbi_configured": bool(self._newbi_api_key()) or (
                self._injected_newbi is not None and self._injected_newbi.is_configured
            ),
            "configured_comfy_slots": [
                slot for slot, wf in settings.comfyui_workflows.items() if isinstance(wf, dict) and bool(wf)
            ],
        }

    def update_settings(self, req: UpdateCommerceSettingsRequest) -> Dict[str, Any]:
        current = self.storage.get_settings()
        patch = req.model_dump(exclude_none=True)
        updated = current.model_copy(update=patch)
        self.storage.save_settings(updated)
        return self.public_settings()

    def provider_status(self, *, probe_remote: bool = False) -> Dict[str, Any]:
        settings = self.storage.get_settings()
        newbi = self.get_newbi_provider()
        comfy = self.get_comfyui_provider()
        newbi_info: Dict[str, Any] = {
            "id": "newbi",
            "label": "api.new.bi (Cloud Gateway)",
            "configured": newbi.is_configured,
            "base_url": newbi.base_url,
            "reachable": None,
            "image_models": ["muse-image"],
            "video_models": [
                "doubao-seedance-2-0-fast-260128",
                "doubao-seedance-2-0-260128",
                "doubao-seedance-2-0-mini-260615",
                "minimax-h3-768p",
                "sd-2-6-flash",
                "sd-2-6-flash-480p",
            ],
            "error": None if newbi.is_configured else "NEW_BI_API_KEY is not set in server environment.",
        }
        if probe_remote:
            newbi_info.update(newbi.probe_models())
        comfy_info = comfy.health_check() if probe_remote else {
            "reachable": None,
            "base_url": comfy.base_url,
            "devices": [],
            "error": None,
        }
        detected_presets: List[Dict[str, Any]] = []
        installed_models: Dict[str, List[str]] = {}
        preset_notes: Dict[str, str] = {}
        if probe_remote and comfy_info.get("reachable"):
            installed_models = comfy.list_available_models()
            preset_info = detect_local_comfyui_presets(installed_models)
            detected_presets = preset_info["detected"]
            preset_notes = preset_info["notes"]
        comfy_info.update(
            {
                "id": "comfyui",
                "label": "ComfyUI (Local GPU)",
                "configured_workflows": [
                    slot for slot, wf in settings.comfyui_workflows.items() if isinstance(wf, dict) and bool(wf)
                ],
                "installed_models": installed_models,
                "detected_presets": detected_presets,
                "preset_notes": preset_notes,
            }
        )
        return {
            "newbi": newbi_info,
            "comfyui": comfy_info,
            "ffmpeg": ffmpeg_available(),
            "storage_root": str(self.storage.root),
        }

    def apply_local_comfyui_presets(self, *, overwrite: bool = True) -> Dict[str, Any]:
        """Probe local ComfyUI models (zero-cost) and auto-install matching API workflow JSONs."""
        comfy = self.get_comfyui_provider()
        health = comfy.health_check()
        if not health.get("reachable"):
            raise ComfyUIProviderError(
                health.get("error") or f"Cannot reach ComfyUI at {comfy.base_url}.",
                code="unreachable",
            )
        models = comfy.list_available_models()
        preset_info = detect_local_comfyui_presets(models)
        if not preset_info["workflows"]:
            return {
                "applied_slots": [],
                "detected": [],
                "notes": {},
                "settings": self.public_settings(),
                "message": "No recognized local ComfyUI model packs found (expected Z-Image Turbo and/or Wan 2.2 I2V).",
            }

        settings = self.storage.get_settings()
        merged = dict(settings.comfyui_workflows)
        applied_slots: List[str] = []
        for slot, wf in preset_info["workflows"].items():
            if overwrite or not merged.get(slot):
                merged[slot] = wf
                applied_slots.append(slot)
        updated = settings.model_copy(update={"comfyui_workflows": merged})
        self.storage.save_settings(updated)
        return {
            "applied_slots": applied_slots,
            "detected": preset_info["detected"],
            "notes": preset_info["notes"],
            "settings": self.public_settings(),
        }

    # ── SKUs ──
    def create_sku(self, req: CreateSKURequest) -> ProductSKU:
        sku = ProductSKU(
            id=_short_id("sku"),
            title=req.title.strip(),
            brand=req.brand.strip(),
            category=req.category.strip() or "general",
            marketplace=req.marketplace,
            locale=req.locale.strip() or "en-US",
            key_features=[f.strip() for f in req.key_features if f.strip()],
            notes=req.notes.strip(),
        )
        return self.storage.save_sku(sku)

    def update_sku(self, sku_id: str, req: UpdateSKURequest) -> Optional[ProductSKU]:
        sku = self.storage.get_sku(sku_id)
        if sku is None:
            return None
        patch = req.model_dump(exclude_none=True)
        if "key_features" in patch:
            patch["key_features"] = [f.strip() for f in patch["key_features"] if f.strip()]
        updated = sku.model_copy(update=patch)
        return self.storage.save_sku(updated)

    # ── Uploads & Local Compliance ──
    def save_uploaded_product_image(self, sku_id: str, filename: str, content: bytes) -> CommerceAsset:
        sku = self.storage.get_sku(sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {sku_id}")
        if not content:
            raise ValueError("Uploaded file is empty.")
        suffix = Path(filename or "product.png").suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError("Only PNG, JPG, JPEG, and WEBP images are supported.")

        asset_id = _short_id("ast")
        rel_path = f"uploads/{asset_id}{suffix}"
        dest = self.storage.resolve_media_path(rel_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)

        img_info = inspect_image(dest)
        mime_type = mimetypes.guess_type(dest.name)[0] or "image/png"
        asset = CommerceAsset(
            id=asset_id,
            sku_id=sku_id,
            parent_asset_id=None,
            kind=AssetKind.SOURCE,
            marketplace=sku.marketplace,
            slot="source",
            title=Path(filename or "Source Product").stem[:80],
            locale=sku.locale,
            provider="upload",
            file_rel_path=rel_path,
            file_url=self.storage.media_url(rel_path),
            mime_type=mime_type,
            width=img_info["width"],
            height=img_info["height"],
            size_bytes=len(content),
        )
        self.storage.save_asset(asset)
        if not sku.primary_asset_id:
            sku.primary_asset_id = asset.id
            self.storage.save_sku(sku)
        return asset

    def format_amazon_white_bg(self, sku_id: str, parent_asset_id: Optional[str] = None, size: int = 2000) -> CommerceAsset:
        sku = self.storage.get_sku(sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {sku_id}")
        src_asset = self._resolve_parent_asset(sku, parent_asset_id)
        src_path = self.storage.resolve_media_path(src_asset.file_rel_path)

        asset_id = _short_id("ast")
        rel_path = f"images/{asset_id}_white_bg.png"
        dest = self.storage.resolve_media_path(rel_path)
        result = fit_on_white_canvas(src_path, dest, width=size, height=size, fill_ratio=0.85)
        asset = CommerceAsset(
            id=asset_id,
            sku_id=sku_id,
            parent_asset_id=src_asset.id,
            kind=AssetKind.MAIN_WHITE_BG,
            marketplace=sku.marketplace,
            slot="main_white_bg",
            title=f"White BG {size}x{size}",
            locale=sku.locale,
            provider=ProviderId.LOCAL_PILLOW.value,
            model="lanczos-white-canvas",
            file_rel_path=rel_path,
            file_url=self.storage.media_url(rel_path),
            mime_type="image/png",
            width=result["width"],
            height=result["height"],
            size_bytes=result["size_bytes"],
            metadata={"fill_ratio": 0.85, "background": "#FFFFFF"},
        )
        return self.storage.save_asset(asset)

    # ── Lineage Graph ──
    def build_lineage_graph(self, sku_id: str) -> Dict[str, Any]:
        assets = self.storage.list_assets(sku_id)
        nodes = [
            {
                "id": a.id,
                "kind": a.kind.value,
                "slot": a.slot,
                "title": a.title or a.kind.value,
                "provider": a.provider,
                "model": a.model,
                "marketplace": a.marketplace.value,
                "file_url": a.file_url,
                "mime_type": a.mime_type,
                "width": a.width,
                "height": a.height,
                "duration_sec": a.duration_sec,
                "parent_asset_id": a.parent_asset_id,
                "created_at": a.created_at,
            }
            for a in assets
        ]
        asset_ids = {a.id for a in assets}
        edges = [
            {"id": f"{a.parent_asset_id}->{a.id}", "source": a.parent_asset_id, "target": a.id}
            for a in assets
            if a.parent_asset_id and a.parent_asset_id in asset_ids
        ]
        return {"sku_id": sku_id, "nodes": nodes, "edges": edges}

    # ── Jobs ──
    def submit_image_job(self, req: ImageJobRequest) -> CommerceJob:
        sku = self.storage.get_sku(req.sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {req.sku_id}")
        marketplace = (req.marketplace or sku.marketplace).value
        locale = req.locale or sku.locale
        slot_spec = get_slot_spec(marketplace, req.slot)
        prompt = build_image_prompt(sku, marketplace=marketplace, slot_id=slot_spec["id"], locale=locale, user_prompt=req.prompt)
        eff_w = req.width or slot_spec["width"]
        eff_h = req.height or slot_spec["height"]
        api_size = (
            _api_size_for_dims(eff_w, eff_h, slot_spec.get("api_size", "1024x1024"))
            if (req.width or req.height)
            else slot_spec.get("api_size", "1024x1024")
        )
        job = CommerceJob(
            id=_short_id("job"),
            sku_id=sku.id,
            job_type=JobType.IMAGE,
            status=JobStatus.QUEUED,
            provider=req.provider,
            model=req.model,
            stage="queued",
            params={
                "parent_asset_id": req.parent_asset_id or sku.primary_asset_id,
                "kind": req.kind.value,
                "marketplace": marketplace,
                "slot": slot_spec["id"],
                "locale": locale,
                "prompt": prompt,
                "width": eff_w,
                "height": eff_h,
                "api_size": api_size,
                "strength_preset": req.strength_preset,
            },
        )
        self.storage.save_job(job)
        self._executor.submit(self._run_image_job, job.id)
        return job

    def submit_suite_job(self, req: SuiteJobRequest) -> CommerceJob:
        sku = self.storage.get_sku(req.sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {req.sku_id}")
        suite = next((s for s in SUITE_TEMPLATES if s["id"] == req.suite_id), SUITE_TEMPLATES[0])
        marketplace = (req.marketplace or Marketplace(suite["marketplace"])).value
        locale = req.locale or sku.locale
        job = CommerceJob(
            id=_short_id("job"),
            sku_id=sku.id,
            job_type=JobType.SUITE,
            status=JobStatus.QUEUED,
            provider=req.provider,
            model=req.model,
            stage="queued",
            params={
                "suite_id": suite["id"],
                "suite_name": suite["name"],
                "parent_asset_id": req.parent_asset_id or sku.primary_asset_id,
                "marketplace": marketplace,
                "locale": locale,
                "include_white_bg_compliance": req.include_white_bg_compliance,
                "main_width": req.main_width,
                "main_height": req.main_height,
                "secondary_width": req.secondary_width,
                "secondary_height": req.secondary_height,
                "strength_preset": req.strength_preset,
                "items": suite["items"],
            },
        )
        self.storage.save_job(job)
        self._executor.submit(self._run_suite_job, job.id)
        return job

    def submit_tool_job(self, req: ToolJobRequest) -> CommerceJob:
        sku = self.storage.get_sku(req.sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {req.sku_id}")
        parent = self.storage.get_asset(req.parent_asset_id)
        if parent is None:
            raise KeyError(f"Parent asset not found: {req.parent_asset_id}")
        tool_spec = next((t for t in TOOL_PRESETS if t["id"] == req.tool), TOOL_PRESETS[0])
        prompt = req.prompt.strip() or tool_spec["default_prompt"]
        job = CommerceJob(
            id=_short_id("job"),
            sku_id=sku.id,
            job_type=JobType.TOOL,
            status=JobStatus.QUEUED,
            provider=req.provider,
            model=req.model,
            stage="queued",
            params={
                "parent_asset_id": parent.id,
                "tool": req.tool,
                "comfy_slot": tool_spec["comfy_slot"],
                "prompt": prompt,
                "scale_factor": req.scale_factor,
            },
        )
        self.storage.save_job(job)
        self._executor.submit(self._run_tool_job, job.id)
        return job

    def submit_video_job(self, req: VideoJobRequest) -> CommerceJob:
        sku = self.storage.get_sku(req.sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {req.sku_id}")
        marketplace = (req.marketplace or sku.marketplace).value
        preset = MARKETPLACE_PRESETS.get(marketplace) or MARKETPLACE_PRESETS[Marketplace.AMAZON_US.value]
        aspect_ratio = req.aspect_ratio or preset["video_aspect_ratio"]
        prompt = req.prompt.strip() or (
            f"Smooth commercial product showcase video of {sku.title}. Subtle cinematic camera push-in, "
            f"soft studio lighting, preserve product shape, label, and color fidelity."
        )
        job = CommerceJob(
            id=_short_id("job"),
            sku_id=sku.id,
            job_type=JobType.VIDEO,
            status=JobStatus.QUEUED,
            provider=req.provider,
            model=req.model,
            stage="queued",
            params={
                "parent_asset_id": req.parent_asset_id or sku.primary_asset_id,
                "marketplace": marketplace,
                "aspect_ratio": aspect_ratio,
                "duration_sec": req.duration_sec,
                "prompt": prompt,
            },
        )
        self.storage.save_job(job)
        self._executor.submit(self._run_video_job, job.id)
        return job

    def plan_storyboard(self, req: StoryboardPlanRequest) -> Dict[str, Any]:
        sku = self.storage.get_sku(req.sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {req.sku_id}")
        marketplace = (req.marketplace or sku.marketplace).value
        locale = req.locale or sku.locale
        shots = build_storyboard_plan(sku, marketplace=marketplace, locale=locale, style=req.style, num_shots=req.num_shots)
        return {
            "sku_id": sku.id,
            "marketplace": marketplace,
            "locale": locale,
            "style": req.style,
            "shots": shots,
        }

    def submit_storyboard_render_job(self, req: StoryboardRenderRequest) -> CommerceJob:
        sku = self.storage.get_sku(req.sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {req.sku_id}")
        marketplace = (req.marketplace or sku.marketplace).value
        preset = MARKETPLACE_PRESETS.get(marketplace) or MARKETPLACE_PRESETS[Marketplace.AMAZON_US.value]
        aspect_ratio = req.aspect_ratio or preset["video_aspect_ratio"]
        job = CommerceJob(
            id=_short_id("job"),
            sku_id=sku.id,
            job_type=JobType.STORYBOARD_VIDEO,
            status=JobStatus.QUEUED,
            provider=ProviderId.LOCAL_FFMPEG,
            model="ffmpeg-xfade-kenburns",
            stage="queued",
            params={
                "marketplace": marketplace,
                "aspect_ratio": aspect_ratio,
                "crossfade_sec": req.crossfade_sec,
                "burn_subtitles": req.burn_subtitles,
                "shots": [s.model_dump() for s in req.shots],
            },
        )
        self.storage.save_job(job)
        self._executor.submit(self._run_storyboard_render_job, job.id)
        return job

    # ── Workers ──
    def _resolve_parent_asset(self, sku: ProductSKU, parent_asset_id: Optional[str]) -> CommerceAsset:
        if parent_asset_id:
            asset = self.storage.get_asset(parent_asset_id)
            if asset is not None:
                return asset
        if sku.primary_asset_id:
            asset = self.storage.get_asset(sku.primary_asset_id)
            if asset is not None:
                return asset
        assets = [a for a in self.storage.list_assets(sku.id) if a.mime_type.startswith("image/")]
        if assets:
            return assets[0]
        raise ValueError("Please upload a product image first.")

    def _update_job(self, job: CommerceJob, **updates: Any) -> CommerceJob:
        for k, v in updates.items():
            setattr(job, k, v)
        return self.storage.save_job(job)

    def _generate_single_image(
        self,
        *,
        sku: ProductSKU,
        parent_asset_id: Optional[str],
        kind: AssetKind,
        marketplace: str,
        slot: str,
        title: str,
        locale: str,
        prompt: str,
        provider: ProviderId,
        model: str,
        width: int,
        height: int,
        api_size: str,
        comfy_slot: str = "scene",
        strength_preset: Optional[str] = None,
    ) -> CommerceAsset:
        ref_path: Optional[Path] = None
        if parent_asset_id:
            parent = self.storage.get_asset(parent_asset_id)
            if parent and parent.mime_type.startswith("image/"):
                ref_path = self.storage.resolve_media_path(parent.file_rel_path)

        asset_id = _short_id("ast")
        rel_path = f"images/{asset_id}.png"
        out_path = self.storage.resolve_media_path(rel_path)

        if provider == ProviderId.COMFYUI:
            settings = self.storage.get_settings()
            effective_slot = comfy_slot
            workflow = settings.comfyui_workflows.get(comfy_slot)
            # Fall back to pure text-to-image preset when no SKU reference image is attached.
            if ref_path is None and comfy_slot == "scene":
                t2i_wf = settings.comfyui_workflows.get("scene_t2i")
                if t2i_wf:
                    workflow = t2i_wf
                    effective_slot = "scene_t2i"
            if not workflow:
                raise ComfyUIProviderError(
                    f"No ComfyUI workflow JSON configured for slot '{comfy_slot}'. Click 'Auto-Configure Local Models' or add one in Providers & ComfyUI settings.",
                    code="workflow_not_configured",
                )
            needs_image = workflow_uses_placeholder(workflow, "PRODUCT_IMAGE")
            if needs_image and ref_path is None:
                raise ComfyUIProviderError(
                    f"ComfyUI workflow '{effective_slot}' requires a product image. Upload a SKU photo first.",
                    code="missing_input",
                )
            comfy = self.get_comfyui_provider()
            workflow = apply_i2i_strength_override(workflow, strength_preset)
            uploaded_name = comfy.upload_image(ref_path) if (needs_image and ref_path) else ""
            comfy_w, comfy_h = image_dimensions_for_comfy(width, height, max_edge=1280)
            prompt_id = comfy.submit_workflow(
                workflow,
                variables={
                    "PRODUCT_IMAGE": uploaded_name,
                    "PROMPT": prompt,
                    "NEGATIVE_PROMPT": "blurry, watermark, distorted logo, low quality, extra text",
                    "WIDTH": comfy_w,
                    "HEIGHT": comfy_h,
                    "SEED": int(time.time() * 1000) % 2_147_483_647,
                },
            )
            artifact = self._wait_for_comfy_artifact(comfy, prompt_id, preferred_kind="image", max_wait_s=600.0)
            comfy.download_output(artifact, out_path)
            used_model = infer_comfyui_model_tag(workflow, effective_slot)
        else:
            newbi = self.get_newbi_provider()
            newbi.generate_image(
                prompt=prompt,
                output_path=out_path,
                model=model,
                size=api_size,
                reference_image_path=ref_path,
            )
            used_model = model

        img_info = inspect_image(out_path)
        asset = CommerceAsset(
            id=asset_id,
            sku_id=sku.id,
            parent_asset_id=parent_asset_id,
            kind=kind,
            marketplace=Marketplace(marketplace),
            slot=slot,
            title=title,
            prompt=prompt,
            locale=locale,
            provider=provider.value,
            model=used_model,
            file_rel_path=rel_path,
            file_url=self.storage.media_url(rel_path),
            mime_type="image/png",
            width=img_info["width"],
            height=img_info["height"],
            size_bytes=out_path.stat().st_size,
            metadata={"strength_preset": strength_preset} if strength_preset and provider == ProviderId.COMFYUI else {},
        )
        return self.storage.save_asset(asset)

    def _wait_for_comfy_artifact(self, comfy: ComfyUIProvider, prompt_id: str, *, preferred_kind: str, max_wait_s: float = 300.0) -> Dict[str, Any]:
        deadline = time.monotonic() + max_wait_s
        while time.monotonic() < deadline:
            res = comfy.poll_history(prompt_id)
            if res["status"] == "failed":
                raise ComfyUIProviderError(res.get("error") or "ComfyUI job failed.", code="execution_failed")
            if res["status"] == "succeeded" and res["outputs"]:
                matching = [a for a in res["outputs"] if a["kind"] == preferred_kind]
                return matching[0] if matching else res["outputs"][0]
            time.sleep(2.0)
        raise ComfyUIProviderError("Timed out waiting for ComfyUI output.", code="timeout")

    def _run_image_job(self, job_id: str) -> None:
        job = self.storage.get_job(job_id)
        if job is None:
            return
        sku = self.storage.get_sku(job.sku_id)
        if sku is None:
            self._update_job(job, status=JobStatus.FAILED, error="SKU was deleted.", stage="failed")
            return
        self._update_job(job, status=JobStatus.RUNNING, progress=20, stage="generating")
        try:
            p = job.params
            asset = self._generate_single_image(
                sku=sku,
                parent_asset_id=p.get("parent_asset_id"),
                kind=AssetKind(p.get("kind", AssetKind.SCENE.value)),
                marketplace=p["marketplace"],
                slot=p["slot"],
                title=f"{p['slot']} ({p['locale']})",
                locale=p["locale"],
                prompt=p["prompt"],
                provider=job.provider,
                model=job.model,
                width=int(p["width"]),
                height=int(p["height"]),
                api_size=p.get("api_size", "1024x1024"),
                comfy_slot="scene",
                strength_preset=p.get("strength_preset"),
            )
            self._update_job(job, status=JobStatus.SUCCEEDED, progress=100, stage="completed", result_asset_ids=[asset.id])
        except ComfyUIProviderError as exc:
            status = JobStatus.AWAITING_CONFIG if exc.code == "workflow_not_configured" else JobStatus.FAILED
            self._update_job(job, status=status, error=str(exc), stage=status.value)
        except Exception as exc:
            logger.exception("Commerce image job %s failed", job_id)
            self._update_job(job, status=JobStatus.FAILED, error=str(exc), stage="failed")

    def _run_suite_job(self, job_id: str) -> None:
        job = self.storage.get_job(job_id)
        if job is None:
            return
        sku = self.storage.get_sku(job.sku_id)
        if sku is None:
            self._update_job(job, status=JobStatus.FAILED, error="SKU was deleted.", stage="failed")
            return
        self._update_job(job, status=JobStatus.RUNNING, progress=10, stage="preparing_suite")
        p = job.params
        items: List[Dict[str, Any]] = p.get("items") or []
        created: List[str] = []
        errors: List[str] = []
        try:
            for idx, item in enumerate(items, start=1):
                slot_spec = get_slot_spec(p["marketplace"], item["slot"])
                prompt = build_image_prompt(
                    sku,
                    marketplace=p["marketplace"],
                    slot_id=slot_spec["id"],
                    locale=p["locale"],
                    angle=item.get("angle", ""),
                )
                self._update_job(job, progress=min(95, int(idx / max(1, len(items)) * 90)), stage=f"shot_{idx}_of_{len(items)}")
                is_main_shot = item.get("kind") == AssetKind.MAIN_WHITE_BG.value or item.get("slot") in {
                    "main_white_bg", "hero_square", "pdp_hero",
                }
                override_w = p.get("main_width") if is_main_shot else p.get("secondary_width")
                override_h = p.get("main_height") if is_main_shot else p.get("secondary_height")
                eff_w = int(override_w or slot_spec["width"])
                eff_h = int(override_h or slot_spec["height"])
                api_size = (
                    _api_size_for_dims(eff_w, eff_h, slot_spec.get("api_size", "1024x1024"))
                    if (override_w or override_h)
                    else slot_spec.get("api_size", "1024x1024")
                )
                try:
                    asset = self._generate_single_image(
                        sku=sku,
                        parent_asset_id=p.get("parent_asset_id"),
                        kind=AssetKind(item.get("kind", AssetKind.SCENE.value)),
                        marketplace=p["marketplace"],
                        slot=slot_spec["id"],
                        title=item.get("title") or slot_spec["label"],
                        locale=p["locale"],
                        prompt=prompt,
                        provider=job.provider,
                        model=job.model,
                        width=eff_w,
                        height=eff_h,
                        api_size=api_size,
                        comfy_slot="cutout" if item["slot"] == "main_white_bg" else "scene",
                        strength_preset=p.get("strength_preset"),
                    )
                    created.append(asset.id)
                except ComfyUIProviderError as exc:
                    if exc.code == "workflow_not_configured" and not created:
                        self._update_job(job, status=JobStatus.AWAITING_CONFIG, error=str(exc), stage="awaiting_config")
                        return
                    errors.append(f"{item['slot']}: {exc}")
                except Exception as exc:
                    errors.append(f"{item['slot']}: {exc}")
            if not created:
                self._update_job(job, status=JobStatus.FAILED, error="; ".join(errors) or "Suite generated no assets.", stage="failed")
                return
            self._update_job(
                job,
                status=JobStatus.SUCCEEDED,
                progress=100,
                stage="completed",
                result_asset_ids=created,
                error="; ".join(errors) if errors else None,
            )
        except Exception as exc:
            self._update_job(job, status=JobStatus.FAILED, error=str(exc), stage="failed")

    def _run_tool_job(self, job_id: str) -> None:
        job = self.storage.get_job(job_id)
        if job is None:
            return
        sku = self.storage.get_sku(job.sku_id)
        if sku is None:
            self._update_job(job, status=JobStatus.FAILED, error="SKU was deleted.", stage="failed")
            return
        self._update_job(job, status=JobStatus.RUNNING, progress=20, stage="processing_tool")
        p = job.params
        tool = p["tool"]
        try:
            if tool == "upscale" and job.provider == ProviderId.LOCAL_PILLOW:
                parent = self.storage.get_asset(p["parent_asset_id"])
                if parent is None:
                    raise ValueError("Parent asset missing.")
                src = self.storage.resolve_media_path(parent.file_rel_path)
                asset_id = _short_id("ast")
                rel_path = f"images/{asset_id}_upscaled.png"
                dest = self.storage.resolve_media_path(rel_path)
                res = upscale_image_local(src, dest, scale_factor=int(p.get("scale_factor") or 2))
                asset = CommerceAsset(
                    id=asset_id,
                    sku_id=sku.id,
                    parent_asset_id=parent.id,
                    kind=AssetKind.UPSCALE,
                    marketplace=sku.marketplace,
                    slot="upscale",
                    title=f"Upscaled {p.get('scale_factor', 2)}x",
                    locale=sku.locale,
                    provider=ProviderId.LOCAL_PILLOW.value,
                    model="lanczos",
                    file_rel_path=rel_path,
                    file_url=self.storage.media_url(rel_path),
                    mime_type="image/png",
                    width=res["width"],
                    height=res["height"],
                    size_bytes=res["size_bytes"],
                )
                self.storage.save_asset(asset)
                self._update_job(job, status=JobStatus.SUCCEEDED, progress=100, stage="completed", result_asset_ids=[asset.id])
                return

            kind_map = {
                "cutout": AssetKind.CUTOUT,
                "tryon": AssetKind.TRYON,
                "inpaint": AssetKind.INPAINT,
                "upscale": AssetKind.UPSCALE,
            }
            asset = self._generate_single_image(
                sku=sku,
                parent_asset_id=p["parent_asset_id"],
                kind=kind_map[tool],
                marketplace=sku.marketplace.value,
                slot=tool,
                title=tool.replace("_", " ").title(),
                locale=sku.locale,
                prompt=p["prompt"],
                provider=job.provider,
                model=job.model,
                width=1024,
                height=1024,
                api_size="1024x1024",
                comfy_slot=p.get("comfy_slot", tool),
            )
            self._update_job(job, status=JobStatus.SUCCEEDED, progress=100, stage="completed", result_asset_ids=[asset.id])
        except ComfyUIProviderError as exc:
            status = JobStatus.AWAITING_CONFIG if exc.code == "workflow_not_configured" else JobStatus.FAILED
            self._update_job(job, status=status, error=str(exc), stage=status.value)
        except Exception as exc:
            self._update_job(job, status=JobStatus.FAILED, error=str(exc), stage="failed")

    def _run_video_job(self, job_id: str) -> None:
        job = self.storage.get_job(job_id)
        if job is None:
            return
        sku = self.storage.get_sku(job.sku_id)
        if sku is None:
            self._update_job(job, status=JobStatus.FAILED, error="SKU was deleted.", stage="failed")
            return
        p = job.params
        self._update_job(job, status=JobStatus.RUNNING, progress=15, stage="submitting_video")
        try:
            ref_path: Optional[Path] = None
            parent_id = p.get("parent_asset_id")
            if parent_id:
                parent = self.storage.get_asset(parent_id)
                if parent and parent.mime_type.startswith("image/"):
                    ref_path = self.storage.resolve_media_path(parent.file_rel_path)

            asset_id = _short_id("vid")
            rel_path = f"videos/{asset_id}.mp4"
            out_path = self.storage.resolve_media_path(rel_path)

            if job.provider == ProviderId.LOCAL_FFMPEG:
                if ref_path is None:
                    raise ValueError("Upload a product image to render a local FFmpeg motion preview.")
                render_storyboard_mp4(
                    shot_specs=[{"path": ref_path, "duration_sec": float(p["duration_sec"]), "subtitle_text": sku.title}],
                    output_mp4=out_path,
                    aspect_ratio=p["aspect_ratio"],
                    crossfade_sec=0.0,
                    burn_subtitles=True,
                )
                used_model = "ffmpeg-kenburns"
            elif job.provider == ProviderId.COMFYUI:
                settings = self.storage.get_settings()
                workflow = settings.comfyui_workflows.get("i2v")
                if not workflow:
                    raise ComfyUIProviderError(
                        "No ComfyUI workflow JSON configured for slot 'i2v'. Click 'Auto-Configure Local Models' or add a Wan/LTX workflow in Providers & ComfyUI settings.",
                        code="workflow_not_configured",
                    )
                needs_image = workflow_uses_placeholder(workflow, "PRODUCT_IMAGE")
                if needs_image and ref_path is None:
                    raise ComfyUIProviderError(
                        "Wan 2.2 I2V requires a starting product image. Upload a SKU photo first.",
                        code="missing_input",
                    )
                comfy = self.get_comfyui_provider()
                uploaded_name = comfy.upload_image(ref_path) if (needs_image and ref_path) else ""
                wan_w, wan_h = wan_dimensions_for_aspect(p["aspect_ratio"])
                frames = wan_frame_count(int(p["duration_sec"]), fps=24)
                prompt_id = comfy.submit_workflow(
                    workflow,
                    variables={
                        "PRODUCT_IMAGE": uploaded_name,
                        "PROMPT": p["prompt"],
                        "NEGATIVE_PROMPT": "blurry, flicker, morphing product, distorted logo, watermark, low quality",
                        "DURATION": int(p["duration_sec"]),
                        "FRAME_COUNT": frames,
                        "FPS": 24.0,
                        "WIDTH": wan_w,
                        "HEIGHT": wan_h,
                        "SEED": int(time.time() * 1000) % 2_147_483_647,
                    },
                )
                self._update_job(job, external_task_id=prompt_id, progress=45, stage="polling_comfyui")
                artifact = self._wait_for_comfy_artifact(comfy, prompt_id, preferred_kind="video", max_wait_s=900.0)
                comfy.download_output(artifact, out_path)
                used_model = infer_comfyui_model_tag(workflow, "i2v")
            else:
                newbi = self.get_newbi_provider()
                submit = newbi.create_video_task(
                    prompt=p["prompt"],
                    model=job.model,
                    duration_sec=int(p["duration_sec"]),
                    aspect_ratio=p["aspect_ratio"],
                    reference_image_path=ref_path,
                )
                task_id = submit["task_id"]
                self._update_job(job, external_task_id=task_id, progress=35, stage="polling_provider")
                deadline = time.monotonic() + 480.0
                video_url = None
                while time.monotonic() < deadline:
                    poll = newbi.poll_video_task(task_id)
                    if poll["status"] == "succeeded":
                        video_url = poll.get("video_url")
                        break
                    if poll["status"] == "failed":
                        raise NewBiProviderError(poll.get("error") or "Video generation failed on api.new.bi.")
                    self._update_job(job, progress=min(85, job.progress + 5), stage="rendering")
                    time.sleep(5.0)
                else:
                    raise NewBiProviderError("Timed out polling video task on api.new.bi.")
                self._update_job(job, progress=90, stage="downloading")
                newbi.download_video(task_id=task_id, output_path=out_path, video_url=video_url)
                used_model = job.model

            probed = probe_video(out_path)
            asset = CommerceAsset(
                id=asset_id,
                sku_id=sku.id,
                parent_asset_id=parent_id,
                kind=AssetKind.VIDEO_CLIP,
                marketplace=Marketplace(p["marketplace"]),
                slot="product_video",
                title=f"Product Video ({p['duration_sec']}s)",
                prompt=p["prompt"],
                locale=sku.locale,
                provider=job.provider.value,
                model=used_model,
                file_rel_path=rel_path,
                file_url=self.storage.media_url(rel_path),
                mime_type="video/mp4",
                width=probed["width"],
                height=probed["height"],
                duration_sec=probed["duration_sec"],
                size_bytes=out_path.stat().st_size,
            )
            self.storage.save_asset(asset)
            self._update_job(job, status=JobStatus.SUCCEEDED, progress=100, stage="completed", result_asset_ids=[asset.id])
        except ComfyUIProviderError as exc:
            status = JobStatus.AWAITING_CONFIG if exc.code == "workflow_not_configured" else JobStatus.FAILED
            self._update_job(job, status=status, error=str(exc), stage=status.value)
        except Exception as exc:
            logger.exception("Commerce video job %s failed", job_id)
            self._update_job(job, status=JobStatus.FAILED, error=str(exc), stage="failed")

    def _run_storyboard_render_job(self, job_id: str) -> None:
        job = self.storage.get_job(job_id)
        if job is None:
            return
        sku = self.storage.get_sku(job.sku_id)
        if sku is None:
            self._update_job(job, status=JobStatus.FAILED, error="SKU was deleted.", stage="failed")
            return
        p = job.params
        self._update_job(job, status=JobStatus.RUNNING, progress=20, stage="assembling_ffmpeg")
        try:
            shot_specs: List[Dict[str, Any]] = []
            first_parent_id: Optional[str] = None
            for shot in p["shots"]:
                asset_id = shot.get("source_asset_id") or sku.primary_asset_id
                asset = self.storage.get_asset(asset_id) if asset_id else None
                if asset is None:
                    raise ValueError(f"Shot {shot.get('index')} references a missing asset. Upload a product image first.")
                if first_parent_id is None:
                    first_parent_id = asset.id
                shot_specs.append(
                    {
                        "path": self.storage.resolve_media_path(asset.file_rel_path),
                        "duration_sec": float(shot.get("duration_sec") or 3.0),
                        "subtitle_text": str(shot.get("subtitle_text") or ""),
                    }
                )
            asset_id = _short_id("vid")
            rel_path = f"videos/{asset_id}_storyboard.mp4"
            out_path = self.storage.resolve_media_path(rel_path)
            result = render_storyboard_mp4(
                shot_specs=shot_specs,
                output_mp4=out_path,
                aspect_ratio=p["aspect_ratio"],
                crossfade_sec=float(p.get("crossfade_sec") or 0.4),
                burn_subtitles=bool(p.get("burn_subtitles", True)),
            )
            srt_rel = f"videos/{asset_id}_storyboard.srt"
            asset = CommerceAsset(
                id=asset_id,
                sku_id=sku.id,
                parent_asset_id=first_parent_id,
                kind=AssetKind.VIDEO_FINAL,
                marketplace=Marketplace(p["marketplace"]),
                slot="storyboard_final",
                title=f"Storyboard Ad ({len(shot_specs)} shots)",
                prompt=f"{len(shot_specs)}-shot assembled MP4 with xfade transitions",
                locale=sku.locale,
                provider=ProviderId.LOCAL_FFMPEG.value,
                model="ffmpeg-xfade-kenburns",
                file_rel_path=rel_path,
                file_url=self.storage.media_url(rel_path),
                mime_type="video/mp4",
                width=result["width"],
                height=result["height"],
                duration_sec=result["duration_sec"],
                size_bytes=result["size_bytes"],
                metadata={"srt_url": self.storage.media_url(srt_rel), "shots": len(shot_specs)},
            )
            self.storage.save_asset(asset)
            self._update_job(job, status=JobStatus.SUCCEEDED, progress=100, stage="completed", result_asset_ids=[asset.id])
        except Exception as exc:
            logger.exception("Storyboard render job %s failed", job_id)
            self._update_job(job, status=JobStatus.FAILED, error=str(exc), stage="failed")

    # ── Export Bundle ──
    def build_sku_zip_bundle(self, sku_id: str) -> Path:
        sku = self.storage.get_sku(sku_id)
        if sku is None:
            raise KeyError(f"SKU not found: {sku_id}")
        assets = self.storage.list_assets(sku_id)
        zip_path = self.storage.exports_dir / f"{sku_id}_pack.zip"
        manifest = {
            "sku": sku.model_dump(),
            "assets": [a.model_dump() for a in assets],
        }
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for a in assets:
                fp = self.storage.resolve_media_path(a.file_rel_path)
                if fp.is_file():
                    zf.write(fp, arcname=f"{a.kind.value}/{fp.name}")
        return zip_path
