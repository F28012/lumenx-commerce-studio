"""Pydantic data models for the cross-border e-commerce workbench."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Marketplace(str, Enum):
    AMAZON_US = "amazon_us"
    TIKTOK_SHOP = "tiktok_shop"
    SHOPIFY = "shopify"


class ProviderId(str, Enum):
    NEWBI = "newbi"
    COMFYUI = "comfyui"
    LOCAL_FFMPEG = "local_ffmpeg"
    LOCAL_PILLOW = "local_pillow"


class AssetKind(str, Enum):
    SOURCE = "source"
    CUTOUT = "cutout"
    MAIN_WHITE_BG = "main_white_bg"
    SCENE = "scene"
    APLUS = "aplus"
    TRYON = "tryon"
    INPAINT = "inpaint"
    UPSCALE = "upscale"
    VIDEO_CLIP = "video_clip"
    VIDEO_FINAL = "video_final"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    AWAITING_CONFIG = "awaiting_config"


class JobType(str, Enum):
    IMAGE = "image"
    SUITE = "suite"
    TOOL = "tool"
    VIDEO = "video"
    STORYBOARD_VIDEO = "storyboard_video"


class ProductSKU(BaseModel):
    id: str
    title: str
    brand: str = ""
    category: str = "general"
    marketplace: Marketplace = Marketplace.AMAZON_US
    locale: str = "en-US"
    key_features: List[str] = Field(default_factory=list)
    notes: str = ""
    primary_asset_id: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class CreateSKURequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    brand: str = Field(default="", max_length=100)
    category: str = Field(default="general", max_length=80)
    marketplace: Marketplace = Marketplace.AMAZON_US
    locale: str = Field(default="en-US", max_length=20)
    key_features: List[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=2000)


class UpdateSKURequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    brand: Optional[str] = Field(default=None, max_length=100)
    category: Optional[str] = Field(default=None, max_length=80)
    marketplace: Optional[Marketplace] = None
    locale: Optional[str] = Field(default=None, max_length=20)
    key_features: Optional[List[str]] = None
    notes: Optional[str] = Field(default=None, max_length=2000)
    primary_asset_id: Optional[str] = None


class CommerceAsset(BaseModel):
    id: str
    sku_id: str
    parent_asset_id: Optional[str] = None
    kind: AssetKind
    marketplace: Marketplace = Marketplace.AMAZON_US
    slot: str = ""
    title: str = ""
    prompt: str = ""
    locale: str = "en-US"
    provider: str = "upload"
    model: str = ""
    file_rel_path: str
    file_url: str
    mime_type: str = "image/png"
    width: Optional[int] = None
    height: Optional[int] = None
    duration_sec: Optional[float] = None
    size_bytes: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)


class CommerceJob(BaseModel):
    id: str
    sku_id: str
    job_type: JobType
    status: JobStatus = JobStatus.QUEUED
    provider: ProviderId = ProviderId.NEWBI
    model: str = ""
    progress: int = 0
    stage: str = "queued"
    error: Optional[str] = None
    external_task_id: Optional[str] = None
    params: Dict[str, Any] = Field(default_factory=dict)
    result_asset_ids: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class ImageJobRequest(BaseModel):
    sku_id: str
    parent_asset_id: Optional[str] = None
    kind: AssetKind = AssetKind.SCENE
    marketplace: Optional[Marketplace] = None
    slot: str = "lifestyle"
    locale: Optional[str] = None
    prompt: str = ""
    provider: ProviderId = ProviderId.NEWBI
    model: str = "muse-image"
    width: Optional[int] = None
    height: Optional[int] = None
    strength_preset: Optional[str] = Field(default=None, pattern="^(faithful|balanced|creative)$")


class SuiteJobRequest(BaseModel):
    sku_id: str
    parent_asset_id: Optional[str] = None
    suite_id: str = "amazon_us_listing_pack"
    marketplace: Optional[Marketplace] = None
    locale: Optional[str] = None
    provider: ProviderId = ProviderId.NEWBI
    model: str = "muse-image"
    include_white_bg_compliance: bool = True
    main_width: Optional[int] = Field(default=None, ge=256, le=3000)
    main_height: Optional[int] = Field(default=None, ge=256, le=3000)
    secondary_width: Optional[int] = Field(default=None, ge=256, le=3000)
    secondary_height: Optional[int] = Field(default=None, ge=256, le=3000)
    strength_preset: Optional[str] = Field(default=None, pattern="^(faithful|balanced|creative)$")


class ToolJobRequest(BaseModel):
    sku_id: str
    parent_asset_id: str
    tool: str = Field(pattern="^(cutout|tryon|inpaint|upscale)$")
    prompt: str = ""
    provider: ProviderId = ProviderId.NEWBI
    model: str = "muse-image"
    scale_factor: int = Field(default=2, ge=1, le=4)


class VideoJobRequest(BaseModel):
    sku_id: str
    parent_asset_id: Optional[str] = None
    marketplace: Optional[Marketplace] = None
    prompt: str = ""
    duration_sec: int = Field(default=5, ge=3, le=12)
    aspect_ratio: Optional[str] = None
    provider: ProviderId = ProviderId.NEWBI
    model: str = "doubao-seedance-2-0-fast-260128"


class StoryboardShot(BaseModel):
    index: int
    shot_type: str
    camera_motion: str
    duration_sec: float = Field(default=3.0, ge=1.0, le=10.0)
    visual_prompt: str
    subtitle_text: str = ""
    voiceover_text: str = ""
    source_asset_id: Optional[str] = None


class StoryboardPlanRequest(BaseModel):
    sku_id: str
    marketplace: Optional[Marketplace] = None
    locale: Optional[str] = None
    style: str = "lifestyle"
    num_shots: int = Field(default=4, ge=2, le=8)


class StoryboardRenderRequest(BaseModel):
    sku_id: str
    marketplace: Optional[Marketplace] = None
    aspect_ratio: Optional[str] = None
    shots: List[StoryboardShot] = Field(min_length=1, max_length=10)
    crossfade_sec: float = Field(default=0.4, ge=0.0, le=1.5)
    burn_subtitles: bool = True


class CommerceSettings(BaseModel):
    newbi_base_url: str = "https://api.new.bi"
    comfyui_base_url: str = "http://127.0.0.1:8188"
    default_image_provider: ProviderId = ProviderId.NEWBI
    default_image_model: str = "muse-image"
    default_video_provider: ProviderId = ProviderId.NEWBI
    default_video_model: str = "doubao-seedance-2-0-fast-260128"
    default_locale: str = "en-US"
    comfyui_workflows: Dict[str, Dict[str, Any]] = Field(default_factory=dict)


class UpdateCommerceSettingsRequest(BaseModel):
    newbi_base_url: Optional[str] = None
    comfyui_base_url: Optional[str] = None
    default_image_provider: Optional[ProviderId] = None
    default_image_model: Optional[str] = None
    default_video_provider: Optional[ProviderId] = None
    default_video_model: Optional[str] = None
    default_locale: Optional[str] = None
    comfyui_workflows: Optional[Dict[str, Dict[str, Any]]] = None
