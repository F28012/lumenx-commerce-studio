import { API_URL } from "@/lib/apiUrl";
import { appAccessFetch } from "@/lib/appAccess";

export type MarketplaceId = "amazon_us" | "tiktok_shop" | "shopify";
export type ProviderId = "newbi" | "comfyui" | "local_ffmpeg" | "local_pillow";

export interface CommerceSlotSpec {
  id: string;
  label: string;
  kind: string;
  width: number;
  height: number;
  api_size: string;
}

export interface MarketplacePreset {
  id: MarketplaceId;
  name: string;
  default_locale: string;
  video_aspect_ratio: string;
  compliance_notes: string;
  slots: CommerceSlotSpec[];
}

export interface SuiteTemplate {
  id: string;
  name: string;
  marketplace: MarketplaceId;
  description: string;
  items: { slot: string; kind: string; title: string; angle: string }[];
}

export interface ToolPreset {
  id: "cutout" | "tryon" | "inpaint" | "upscale";
  name: string;
  description: string;
  comfy_slot: string;
  default_prompt: string;
}

export interface CommercePresets {
  marketplaces: MarketplacePreset[];
  suites: SuiteTemplate[];
  tools: ToolPreset[];
  locales: { code: string; label: string; native: string }[];
  recommended_models: {
    newbi_image: string[];
    newbi_video: string[];
  };
}

export interface ProductSKU {
  id: string;
  title: string;
  brand: string;
  category: string;
  marketplace: MarketplaceId;
  locale: string;
  key_features: string[];
  notes: string;
  primary_asset_id: string | null;
  created_at: string;
  updated_at: string;
  asset_count?: number;
  cover_url?: string | null;
}

export interface CommerceAsset {
  id: string;
  sku_id: string;
  parent_asset_id: string | null;
  kind: string;
  marketplace: MarketplaceId;
  slot: string;
  title: string;
  prompt: string;
  locale: string;
  provider: string;
  model: string;
  file_rel_path: string;
  file_url: string;
  mime_type: string;
  width: number | null;
  height: number | null;
  duration_sec: number | null;
  size_bytes: number;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface CommerceJob {
  id: string;
  sku_id: string;
  job_type: string;
  status: "queued" | "running" | "succeeded" | "failed" | "awaiting_config";
  provider: ProviderId;
  model: string;
  progress: number;
  stage: string;
  error: string | null;
  external_task_id: string | null;
  params: Record<string, unknown>;
  result_asset_ids: string[];
  created_at: string;
  updated_at: string;
}

export interface StoryboardShot {
  index: number;
  shot_type: string;
  camera_motion: string;
  duration_sec: number;
  visual_prompt: string;
  subtitle_text: string;
  voiceover_text: string;
  source_asset_id: string | null;
}

export interface LineageGraph {
  sku_id: string;
  nodes: {
    id: string;
    kind: string;
    slot: string;
    title: string;
    provider: string;
    model: string;
    marketplace: string;
    file_url: string;
    mime_type: string;
    width: number | null;
    height: number | null;
    duration_sec: number | null;
    parent_asset_id: string | null;
    created_at: string;
  }[];
  edges: { id: string; source: string; target: string }[];
}

export interface ProviderStatusResponse {
  newbi: {
    id: string;
    label: string;
    configured: boolean;
    base_url: string;
    reachable: boolean | null;
    image_models: string[];
    video_models: string[];
    error: string | null;
  };
  comfyui: {
    id: string;
    label: string;
    base_url: string;
    reachable: boolean | null;
    devices: { name?: string; type?: string; vram_total_mb?: number; vram_free_mb?: number }[];
    configured_workflows: string[];
    installed_models?: Record<string, string[]>;
    detected_presets?: {
      id: string;
      label: string;
      tag: string;
      kind: string;
      slots: string[];
      files: Record<string, string | null>;
    }[];
    preset_notes?: Record<string, string>;
    error: string | null;
  };
  ffmpeg: {
    available: boolean;
    ffmpeg_path: string | null;
    version: string | null;
  };
  storage_root: string;
}

export interface CommerceSettings {
  newbi_base_url: string;
  comfyui_base_url: string;
  default_image_provider: ProviderId;
  default_image_model: string;
  default_video_provider: ProviderId;
  default_video_model: string;
  default_locale: string;
  comfyui_workflows: Record<string, Record<string, unknown>>;
  newbi_configured?: boolean;
  configured_comfy_slots?: string[];
}

export function resolveCommerceMediaUrl(fileUrl: string | null | undefined): string {
  if (!fileUrl) return "";
  if (/^https?:\/\//i.test(fileUrl)) return fileUrl;
  return `${API_URL}${fileUrl.startsWith("/") ? fileUrl : `/${fileUrl}`}`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await appAccessFetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: unknown };
      if (typeof data?.detail === "string") message = data.detail;
      else if (data?.detail) message = JSON.stringify(data.detail);
    } catch {
      /* keep fallback */
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

export const commerceApi = {
  getPresets: () => requestJson<CommercePresets>("/commerce/presets"),
  getProviderStatus: (probe = false) =>
    requestJson<ProviderStatusResponse>(`/commerce/providers/status?probe=${probe ? "true" : "false"}`),
  probeNewBi: () => requestJson<Record<string, unknown>>("/commerce/providers/probe-newbi", { method: "POST" }),
  probeComfyUI: () => requestJson<Record<string, unknown>>("/commerce/providers/probe-comfyui", { method: "POST" }),
  applyComfyUILocalPresets: (overwrite = true) =>
    requestJson<{
      applied_slots: string[];
      detected: { id: string; label: string; tag: string; kind: string; slots: string[] }[];
      notes: Record<string, string>;
      settings: CommerceSettings;
      message?: string;
    }>(`/commerce/providers/comfyui/apply-local-presets?overwrite=${overwrite ? "true" : "false"}`, { method: "POST" }),
  getSettings: () => requestJson<CommerceSettings>("/commerce/settings"),
  updateSettings: (payload: Partial<CommerceSettings>) =>
    requestJson<CommerceSettings>("/commerce/settings", { method: "PUT", body: JSON.stringify(payload) }),

  listSkus: () => requestJson<{ items: ProductSKU[] }>("/commerce/skus"),
  createSku: (payload: {
    title: string;
    brand?: string;
    category?: string;
    marketplace: MarketplaceId;
    locale: string;
    key_features: string[];
    notes?: string;
  }) => requestJson<ProductSKU>("/commerce/skus", { method: "POST", body: JSON.stringify(payload) }),
  deleteSku: (skuId: string) => requestJson<{ deleted: boolean }>(`/commerce/skus/${skuId}`, { method: "DELETE" }),

  uploadProductImage: (skuId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return requestJson<CommerceAsset>(`/commerce/skus/${skuId}/upload`, { method: "POST", body: form });
  },
  listAssets: (skuId: string) => requestJson<{ items: CommerceAsset[] }>(`/commerce/skus/${skuId}/assets`),
  getLineage: (skuId: string) => requestJson<LineageGraph>(`/commerce/skus/${skuId}/lineage`),
  formatWhiteBg: (skuId: string, parentAssetId?: string | null, size = 2000) => {
    const qs = new URLSearchParams({ size: String(size) });
    if (parentAssetId) qs.set("parent_asset_id", parentAssetId);
    return requestJson<CommerceAsset>(`/commerce/skus/${skuId}/format-amazon-white-bg?${qs.toString()}`, {
      method: "POST",
    });
  },
  deleteAsset: (assetId: string) => requestJson<{ deleted: boolean }>(`/commerce/assets/${assetId}`, { method: "DELETE" }),
  exportZipUrl: (skuId: string) => `${API_URL}/commerce/skus/${skuId}/export-zip`,

  listJobs: (skuId?: string) =>
    requestJson<{ items: CommerceJob[] }>(`/commerce/jobs${skuId ? `?sku_id=${encodeURIComponent(skuId)}` : ""}`),
  createImageJob: (payload: {
    sku_id: string;
    parent_asset_id?: string | null;
    kind: string;
    marketplace: MarketplaceId;
    slot: string;
    locale: string;
    prompt: string;
    provider: ProviderId;
    model: string;
    width?: number;
    height?: number;
    strength_preset?: "faithful" | "balanced" | "creative";
  }) => requestJson<CommerceJob>("/commerce/jobs/image", { method: "POST", body: JSON.stringify(payload) }),
  createSuiteJob: (payload: {
    sku_id: string;
    parent_asset_id?: string | null;
    suite_id: string;
    marketplace: MarketplaceId;
    locale: string;
    provider: ProviderId;
    model: string;
    main_width?: number;
    main_height?: number;
    secondary_width?: number;
    secondary_height?: number;
    strength_preset?: "faithful" | "balanced" | "creative";
  }) => requestJson<CommerceJob>("/commerce/jobs/suite", { method: "POST", body: JSON.stringify(payload) }),
  createToolJob: (payload: {
    sku_id: string;
    parent_asset_id: string;
    tool: "cutout" | "tryon" | "inpaint" | "upscale";
    prompt: string;
    provider: ProviderId;
    model: string;
    scale_factor?: number;
  }) => requestJson<CommerceJob>("/commerce/jobs/tool", { method: "POST", body: JSON.stringify(payload) }),
  createVideoJob: (payload: {
    sku_id: string;
    parent_asset_id?: string | null;
    marketplace: MarketplaceId;
    prompt: string;
    duration_sec: number;
    aspect_ratio: string;
    provider: ProviderId;
    model: string;
  }) => requestJson<CommerceJob>("/commerce/jobs/video", { method: "POST", body: JSON.stringify(payload) }),
  planStoryboard: (payload: {
    sku_id: string;
    marketplace: MarketplaceId;
    locale: string;
    style: string;
    num_shots: number;
  }) => requestJson<{ shots: StoryboardShot[] }>("/commerce/jobs/storyboard-plan", { method: "POST", body: JSON.stringify(payload) }),
  renderStoryboard: (payload: {
    sku_id: string;
    marketplace: MarketplaceId;
    aspect_ratio: string;
    shots: StoryboardShot[];
    crossfade_sec: number;
    burn_subtitles: boolean;
  }) => requestJson<CommerceJob>("/commerce/jobs/storyboard-render", { method: "POST", body: JSON.stringify(payload) }),
};
