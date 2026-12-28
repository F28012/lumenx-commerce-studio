"""FastAPI routes for the cross-border e-commerce workbench (/commerce)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from .models import (
    CreateSKURequest,
    ImageJobRequest,
    StoryboardPlanRequest,
    StoryboardRenderRequest,
    SuiteJobRequest,
    ToolJobRequest,
    UpdateCommerceSettingsRequest,
    UpdateSKURequest,
    VideoJobRequest,
)
from .presets import list_all_presets
from .service import CommerceService

router = APIRouter(tags=["commerce"])


def _service(request: Request) -> CommerceService:
    svc = getattr(request.app.state, "commerce_service", None)
    if svc is None:
        raise HTTPException(status_code=503, detail="Commerce service is not initialized.")
    return svc


@router.get("/health")
def commerce_health(request: Request):
    svc = _service(request)
    status = svc.provider_status(probe_remote=False)
    return {
        "ok": True,
        "service": "lumenx-commerce",
        "ffmpeg": status["ffmpeg"],
        "newbi_configured": status["newbi"]["configured"],
        "comfyui_base_url": status["comfyui"]["base_url"],
    }


@router.get("/presets")
def get_presets():
    return list_all_presets()


@router.get("/providers/status")
def get_provider_status(request: Request, probe: bool = Query(default=False)):
    return _service(request).provider_status(probe_remote=probe)


@router.post("/providers/probe-newbi")
def probe_newbi(request: Request):
    """Zero-cost GET /v1/models check against api.new.bi."""
    return _service(request).get_newbi_provider().probe_models()


@router.post("/providers/probe-comfyui")
def probe_comfyui(request: Request):
    """Zero-cost GET /system_stats check against local ComfyUI."""
    return _service(request).get_comfyui_provider().health_check()


@router.post("/providers/comfyui/apply-local-presets")
def apply_comfyui_local_presets(request: Request, overwrite: bool = Query(default=True)):
    """Discover installed local ComfyUI models and apply matching API workflows."""
    from ...models.comfyui_provider import ComfyUIProviderError

    try:
        return _service(request).apply_local_comfyui_presets(overwrite=overwrite)
    except ComfyUIProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/settings")
def get_settings(request: Request):
    return _service(request).public_settings()


@router.put("/settings")
def update_settings(body: UpdateCommerceSettingsRequest, request: Request):
    return _service(request).update_settings(body)


# ── SKUs ──
@router.get("/skus")
def list_skus(request: Request):
    svc = _service(request)
    skus = svc.storage.list_skus()
    out = []
    for sku in skus:
        assets = svc.storage.list_assets(sku.id)
        primary = next((a for a in assets if a.id == sku.primary_asset_id), None) or (
            next((a for a in assets if a.mime_type.startswith("image/")), None)
        )
        out.append(
            {
                **sku.model_dump(),
                "asset_count": len(assets),
                "cover_url": primary.file_url if primary else None,
            }
        )
    return {"items": out}


@router.post("/skus")
def create_sku(body: CreateSKURequest, request: Request):
    return _service(request).create_sku(body)


@router.get("/skus/{sku_id}")
def get_sku(sku_id: str, request: Request):
    sku = _service(request).storage.get_sku(sku_id)
    if sku is None:
        raise HTTPException(status_code=404, detail="SKU not found")
    return sku


@router.patch("/skus/{sku_id}")
def update_sku(sku_id: str, body: UpdateSKURequest, request: Request):
    sku = _service(request).update_sku(sku_id, body)
    if sku is None:
        raise HTTPException(status_code=404, detail="SKU not found")
    return sku


@router.delete("/skus/{sku_id}")
def delete_sku(sku_id: str, request: Request):
    if not _service(request).storage.delete_sku(sku_id):
        raise HTTPException(status_code=404, detail="SKU not found")
    return {"deleted": True, "sku_id": sku_id}


# ── Uploads, Assets, Lineage & Compliance ──
@router.post("/skus/{sku_id}/upload")
async def upload_product_image(sku_id: str, request: Request, file: UploadFile = File(...)):
    content = await file.read()
    try:
        return _service(request).save_uploaded_product_image(sku_id, file.filename or "product.png", content)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/skus/{sku_id}/assets")
def list_sku_assets(sku_id: str, request: Request):
    return {"items": [a.model_dump() for a in _service(request).storage.list_assets(sku_id)]}


@router.get("/skus/{sku_id}/lineage")
def get_sku_lineage(sku_id: str, request: Request):
    return _service(request).build_lineage_graph(sku_id)


@router.post("/skus/{sku_id}/format-amazon-white-bg")
def format_amazon_white_bg(
    sku_id: str,
    request: Request,
    parent_asset_id: Optional[str] = Query(default=None),
    size: int = Query(default=2000, ge=500, le=3000),
):
    try:
        return _service(request).format_amazon_white_bg(sku_id, parent_asset_id=parent_asset_id, size=size)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/skus/{sku_id}/export-zip")
def export_sku_zip(sku_id: str, request: Request):
    try:
        zip_path = _service(request).build_sku_zip_bundle(sku_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path=str(zip_path), filename=f"{sku_id}_listing_pack.zip", media_type="application/zip")


@router.delete("/assets/{asset_id}")
def delete_asset(asset_id: str, request: Request):
    if not _service(request).storage.delete_asset(asset_id):
        raise HTTPException(status_code=404, detail="Asset not found")
    return {"deleted": True, "asset_id": asset_id}


# ── Generation & Rendering Jobs ──
@router.post("/jobs/image")
def create_image_job(body: ImageJobRequest, request: Request):
    try:
        return _service(request).submit_image_job(body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/jobs/suite")
def create_suite_job(body: SuiteJobRequest, request: Request):
    try:
        return _service(request).submit_suite_job(body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/jobs/tool")
def create_tool_job(body: ToolJobRequest, request: Request):
    try:
        return _service(request).submit_tool_job(body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/jobs/video")
def create_video_job(body: VideoJobRequest, request: Request):
    try:
        return _service(request).submit_video_job(body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/jobs/storyboard-plan")
def create_storyboard_plan(body: StoryboardPlanRequest, request: Request):
    try:
        return _service(request).plan_storyboard(body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/jobs/storyboard-render")
def create_storyboard_render_job(body: StoryboardRenderRequest, request: Request):
    try:
        return _service(request).submit_storyboard_render_job(body)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/jobs")
def list_jobs(request: Request, sku_id: Optional[str] = Query(default=None), limit: int = Query(default=60, ge=1, le=200)):
    return {"items": [j.model_dump() for j in _service(request).storage.list_jobs(sku_id=sku_id, limit=limit)]}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request):
    job = _service(request).storage.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
