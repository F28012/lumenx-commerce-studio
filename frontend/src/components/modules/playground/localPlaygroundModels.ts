import type { PlaygroundModelOption } from './playgroundModels';
import type { PlaygroundMode } from './usePlaygroundStore';

export const LOCAL_ZIMAGE_T2I_ID = 'comfyui/z-image-turbo-t2i';
export const LOCAL_ZIMAGE_I2I_ID = 'comfyui/z-image-turbo-i2i';
export const LOCAL_QWEN_IMAGE_EDIT_ID = 'comfyui/qwen-image-edit-2511';
export const LOCAL_WAN22_I2V_ID = 'comfyui/wan2.2-i2v-4step';
export const LOCAL_WAN22_T2V_ID = 'comfyui/wan2.2-t2v-4step';

export const LOCAL_IMAGE_RATIOS = ['1:1', '4:5', '3:4', '4:3', '16:9', '9:16', '3:2', '2:3'] as const;
export const LOCAL_IMAGE_RESOLUTION_TIERS = ['768P', '1K', '1.5K'] as const;
export const LOCAL_VIDEO_RATIOS = ['16:9', '9:16', '4:3', '3:4', '4:5', '1:1'] as const;
export const LOCAL_VIDEO_RESOLUTIONS = ['480P', '540P', '720P'] as const;

const LOCAL_IMAGE_MAX_EDGE: Record<string, number> = {
  '768P': 768,
  '1K': 1024,
  '1.5K': 1536,
};

function snap16(value: number, maxEdge: number): number {
  const clamped = Math.max(256, Math.min(maxEdge, value));
  return Math.max(256, Math.min(maxEdge, Math.round(clamped / 16) * 16));
}

export function resolveLocalImageSize(ratio: string, resolutionTier: string): string {
  const cleanRatio = ratio.trim();
  const maxEdge = LOCAL_IMAGE_MAX_EDGE[resolutionTier] ?? 1024;
  if (cleanRatio === '16:9' && resolutionTier === '1K') return '1280x720';
  if (cleanRatio === '9:16' && resolutionTier === '1K') return '720x1280';
  if (cleanRatio === '4:5' && resolutionTier === '1K') return '1024x1280';
  if (cleanRatio === '5:4' && resolutionTier === '1K') return '1280x1024';
  const parts = cleanRatio.split(':').map((v) => Number.parseFloat(v));
  const rw = parts.length === 2 && Number.isFinite(parts[0]) && parts[0] > 0 ? parts[0] : 1;
  const rh = parts.length === 2 && Number.isFinite(parts[1]) && parts[1] > 0 ? parts[1] : 1;
  const w = rw >= rh ? maxEdge : snap16((maxEdge * rw) / rh, maxEdge);
  const h = rh >= rw ? maxEdge : snap16((maxEdge * rh) / rw, maxEdge);
  return `${snap16(w, maxEdge)}x${snap16(h, maxEdge)}`;
}

export const LOCAL_IMAGE_SIZE_OPTIONS = Array.from(
  new Set(
    LOCAL_IMAGE_RESOLUTION_TIERS.flatMap((tier) =>
      LOCAL_IMAGE_RATIOS.map((ratio) => resolveLocalImageSize(ratio, tier)),
    ),
  ),
);

export const LOCAL_PLAYGROUND_MODELS: PlaygroundModelOption[] = [
  {
    id: LOCAL_QWEN_IMAGE_EDIT_ID,
    displayName: 'Qwen-Image-Edit 2511 (Local GPU)',
    family: 'comfyui',
    description: 'Local ComfyUI Qwen-Image-Edit 2511 with Lightning 4-step LoRA. High product fidelity, instruction editing, accurate text, up to 3 reference images.',
    recommended: false,
    badges: ['LOCAL'],
    capabilities: ['i2i'],
    duration: null,
    params: {
      ratio: {
        options: [...LOCAL_IMAGE_RATIOS],
        default: '4:5',
      },
      resolution: {
        options: [...LOCAL_IMAGE_RESOLUTION_TIERS],
        default: '1K',
      },
      size: {
        options: LOCAL_IMAGE_SIZE_OPTIONS,
        default: '1024x1280',
      },
      seed: { min: 0, max: 2147483647 },
      negativePrompt: false,
      promptExtend: false,
      watermark: false,
    },
    maxReferenceImages: 3,
    referenceImageMimeTypes: ['image/png', 'image/jpeg', 'image/webp'],
  },
  {
    id: LOCAL_ZIMAGE_T2I_ID,
    displayName: 'Z-Image Turbo (Local GPU)',
    family: 'comfyui',
    description: 'Local ComfyUI BF16 text-to-image (8 steps, cfg 1.0). Automatically runs I2I when a reference image is attached.',
    recommended: false,
    badges: ['LOCAL'],
    capabilities: ['t2i', 'i2i'],
    duration: null,
    params: {
      ratio: {
        options: [...LOCAL_IMAGE_RATIOS],
        default: '1:1',
      },
      resolution: {
        options: [...LOCAL_IMAGE_RESOLUTION_TIERS],
        default: '1K',
      },
      size: {
        options: LOCAL_IMAGE_SIZE_OPTIONS,
        default: '1024x1024',
      },
      seed: { min: 0, max: 2147483647 },
      negativePrompt: false,
      promptExtend: false,
      watermark: false,
    },
    maxReferenceImages: 1,
    referenceImageMimeTypes: ['image/png', 'image/jpeg', 'image/webp'],
  },
  {
    id: LOCAL_ZIMAGE_I2I_ID,
    displayName: 'Z-Image Turbo I2I (Local GPU)',
    family: 'comfyui',
    description: 'Local ComfyUI BF16 image-to-image with tuned product-fidelity tiers (faithful / balanced / creative).',
    recommended: false,
    badges: ['LOCAL'],
    capabilities: ['i2i'],
    duration: null,
    params: {
      ratio: {
        options: [...LOCAL_IMAGE_RATIOS],
        default: '1:1',
      },
      resolution: {
        options: [...LOCAL_IMAGE_RESOLUTION_TIERS],
        default: '1K',
      },
      size: {
        options: LOCAL_IMAGE_SIZE_OPTIONS,
        default: '1024x1024',
      },
      seed: { min: 0, max: 2147483647 },
      negativePrompt: false,
      promptExtend: false,
      watermark: false,
    },
    maxReferenceImages: 1,
    referenceImageMimeTypes: ['image/png', 'image/jpeg', 'image/webp'],
  },
  {
    id: LOCAL_WAN22_T2V_ID,
    displayName: 'Wan 2.2 T2V 4-Step (Local GPU)',
    family: 'comfyui',
    description: 'Two-stage local text-to-video: Z-Image Turbo first frame + Wan 2.2 14B 4-step I2V (24fps MP4).',
    recommended: false,
    badges: ['LOCAL'],
    capabilities: ['t2v'],
    duration: {
      type: 'buttons',
      options: [3, 4, 5],
      default: 3,
    },
    params: {
      ratio: {
        options: [...LOCAL_VIDEO_RATIOS],
        default: '16:9',
      },
      resolution: {
        options: [...LOCAL_VIDEO_RESOLUTIONS],
        default: '480P',
      },
      seed: { min: 0, max: 2147483647 },
      negativePrompt: true,
      promptExtend: false,
      watermark: false,
    },
    maxReferenceImages: 0,
  },
  {
    id: LOCAL_WAN22_I2V_ID,
    displayName: 'Wan 2.2 14B 4-Step (Local GPU)',
    family: 'comfyui',
    description: 'Local ComfyUI Wan 2.2 14B FP8 dual-noise image-to-video with LightX2V 4-step LoRAs (24fps MP4).',
    recommended: false,
    badges: ['LOCAL'],
    capabilities: ['i2v'],
    duration: {
      type: 'buttons',
      options: [3, 4, 5],
      default: 3,
    },
    params: {
      ratio: {
        options: [...LOCAL_VIDEO_RATIOS],
        default: '16:9',
      },
      resolution: {
        options: [...LOCAL_VIDEO_RESOLUTIONS],
        default: '480P',
      },
      seed: { min: 0, max: 2147483647 },
      negativePrompt: true,
      promptExtend: false,
      watermark: false,
    },
    maxReferenceImages: 1,
    referenceImageMimeTypes: ['image/png', 'image/jpeg', 'image/webp'],
  },
];

const LOCAL_MODEL_MAP = new Map<string, PlaygroundModelOption>(
  LOCAL_PLAYGROUND_MODELS.map((model) => [model.id, model]),
);

export function isLocalPlaygroundModel(modelId: string | null | undefined): boolean {
  return Boolean(modelId && LOCAL_MODEL_MAP.has(modelId));
}

export function isLocalPlaygroundImageModel(modelId: string | null | undefined): boolean {
  return (
    modelId === LOCAL_ZIMAGE_T2I_ID
    || modelId === LOCAL_ZIMAGE_I2I_ID
    || modelId === LOCAL_QWEN_IMAGE_EDIT_ID
  );
}

export function getLocalPlaygroundModelOption(modelId: string): PlaygroundModelOption | null {
  return LOCAL_MODEL_MAP.get(modelId) ?? null;
}

export function getLocalModelsForMode(mode: PlaygroundMode): PlaygroundModelOption[] {
  return LOCAL_PLAYGROUND_MODELS.filter((model) => model.capabilities.includes(mode));
}
