import type { PlaygroundModelOption } from './playgroundModels';
import type { PlaygroundMode } from './usePlaygroundStore';

export const LOCAL_ZIMAGE_T2I_ID = 'comfyui/z-image-turbo-t2i';
export const LOCAL_ZIMAGE_I2I_ID = 'comfyui/z-image-turbo-i2i';
export const LOCAL_WAN22_I2V_ID = 'comfyui/wan2.2-i2v-4step';

export const LOCAL_PLAYGROUND_MODELS: PlaygroundModelOption[] = [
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
      size: {
        options: ['1024x1024', '1024x1280', '1280x1024', '1280x720', '720x1280'],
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
      size: {
        options: ['1024x1024', '1024x1280', '1280x1024', '1280x720', '720x1280'],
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
        options: ['16:9', '9:16', '4:5', '1:1'],
        default: '16:9',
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
  return modelId === LOCAL_ZIMAGE_T2I_ID || modelId === LOCAL_ZIMAGE_I2I_ID;
}

export function getLocalPlaygroundModelOption(modelId: string): PlaygroundModelOption | null {
  return LOCAL_MODEL_MAP.get(modelId) ?? null;
}

export function getLocalModelsForMode(mode: PlaygroundMode): PlaygroundModelOption[] {
  return LOCAL_PLAYGROUND_MODELS.filter((model) => model.capabilities.includes(mode));
}
