"""Shared stateless ComfyUI API workflow builders and preset detection.

Used by both Commerce Studio and Playground without cross-product imports.
Currently supports ComfyUI 0.50+ API-format workflows for:
- **Z-Image Turbo (BF16)** (`z_image_turbo_bf16.safetensors` + `qwen_3_4b.safetensors` + `ae.safetensors`)
  - Pure T2I (`scene_t2i`)
  - Image-conditioned I2I (`scene`, `inpaint`, `upscale`, `cutout`, `tryon`)
- **Wan 2.2 I2V 14B FP8 + optional LightX2V 4-step LoRAs**
  - `wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors`
  - `wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors`
  - `wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors`
  - `wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors`
  - `umt5_xxl_fp8_e4m3fn_scaled.safetensors` (`type="wan"`)
  - `wan_2.1_vae.safetensors`
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple


ZIMAGE_MODEL_TAG = "comfyui:z-image-turbo"
QWEN_IMAGE_EDIT_MODEL_TAG = "comfyui:qwen-image-edit-2511"
WAN22_I2V_MODEL_TAG = "comfyui:wan2.2-i2v-4step"

# Evidence-backed Z-Image Turbo I2I tuning tiers (9-point sweep, RTX 5060 Ti, 4:5).
I2I_STRENGTH_PRESETS: Dict[str, Dict[str, float]] = {
    "faithful": {"denoise": 0.55, "shift": 2.5},
    "balanced": {"denoise": 0.65, "shift": 3.0},
    "creative": {"denoise": 0.72, "shift": 3.0},
}


def apply_i2i_strength_override(workflow: Dict[str, Any], preset: Optional[str]) -> Dict[str, Any]:
    """Return a copy of ``workflow`` with KSampler denoise & AuraFlow shift tuned for ``preset``.

    Pure text-to-image workflows (no ``LoadImage`` / ``VAEEncode``) are returned untouched.
    """
    if not preset or preset not in I2I_STRENGTH_PRESETS:
        return workflow
    has_vae_encode = any(
        isinstance(node, dict) and node.get("class_type") == "VAEEncode"
        for node in workflow.values()
    )
    if not has_vae_encode:
        return workflow
    params = I2I_STRENGTH_PRESETS[preset]
    cloned = copy.deepcopy(workflow)
    for node in cloned.values():
        if not isinstance(node, dict):
            continue
        ctype = node.get("class_type")
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        if ctype == "KSampler" and "denoise" in inputs:
            inputs["denoise"] = params["denoise"]
        elif ctype == "ModelSamplingAuraFlow" and "shift" in inputs:
            inputs["shift"] = params["shift"]
    return cloned


def snap_dim(value: int, *, multiple: int = 16, minimum: int = 256, maximum: int = 1536) -> int:
    """Snap a pixel dimension to a safe multiple of ``multiple``."""
    clamped = max(minimum, min(maximum, int(value)))
    snapped = int(round(clamped / multiple)) * multiple
    return max(minimum, min(maximum, snapped))


def image_dimensions_for_comfy(width: int, height: int, *, max_edge: int = 1280) -> Tuple[int, int]:
    """Preserve aspect ratio while capping max edge and snapping to multiples of 16."""
    w = max(1, int(width))
    h = max(1, int(height))
    scale = min(1.0, max_edge / max(w, h))
    return (snap_dim(int(round(w * scale)), maximum=max_edge), snap_dim(int(round(h * scale)), maximum=max_edge))


def wan_dimensions_for_aspect(aspect_ratio: str, *, resolution: str = "480P") -> Tuple[int, int]:
    """Return Wan 2.2 I2V dimensions (all multiples of 16) for aspect ratio & resolution tier."""
    ratio = (aspect_ratio or "16:9").strip()
    tier = (resolution or "480P").strip().upper()
    table: Dict[str, Dict[str, Tuple[int, int]]] = {
        "480P": {
            "16:9": (832, 480),
            "9:16": (480, 832),
            "4:3": (640, 480),
            "3:4": (480, 640),
            "4:5": (512, 640),
            "1:1": (640, 640),
        },
        "540P": {
            "16:9": (960, 544),
            "9:16": (544, 960),
            "4:3": (720, 544),
            "3:4": (544, 720),
            "4:5": (576, 720),
            "1:1": (720, 720),
        },
        "720P": {
            "16:9": (1280, 720),
            "9:16": (720, 1280),
            "4:3": (960, 720),
            "3:4": (720, 960),
            "4:5": (768, 960),
            "1:1": (960, 960),
        },
    }
    tier_map = table.get(tier, table["480P"])
    return tier_map.get(ratio, tier_map["16:9"])


def wan_frame_count(duration_sec: int, *, fps: int = 24, min_frames: int = 49, max_frames: int = 121) -> int:
    """Compute a valid ``4k + 1`` frame count for ``WanImageToVideo``."""
    raw = max(min_frames, min(max_frames, int(round(int(duration_sec) * fps))))
    # Snap to 4k + 1 (Wan temporal VAE requirement)
    k = max(1, int(round((raw - 1) / 4)))
    frames = k * 4 + 1
    return max(min_frames, min(max_frames, frames))


def _find_first(items: List[str], predicate) -> Optional[str]:
    for item in items:
        if predicate(item.lower()):
            return item
    return None


def build_z_image_turbo_t2i_workflow(
    *,
    unet_name: str,
    clip_name: str,
    vae_name: str,
    steps: int = 8,
    cfg: float = 1.0,
    shift: float = 3.0,
    filename_prefix: str = "lumenx_commerce/img",
) -> Dict[str, Any]:
    """Verified ComfyUI 0.50 API workflow for Z-Image Turbo text-to-image."""
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "lumina2", "device": "default"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
        "4": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {"model": ["1", 0], "shift": shift},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": ["2", 0], "text": "{{PROMPT}}"},
        },
        "6": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["5", 0]},
        },
        "7": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": "{{WIDTH}}", "height": "{{HEIGHT}}", "batch_size": 1},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["4", 0],
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["7", 0],
                "seed": "{{SEED}}",
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "res_multistep",
                "scheduler": "simple",
                "denoise": 1.0,
            },
        },
        "9": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["8", 0], "vae": ["3", 0]},
        },
        "10": {
            "class_type": "SaveImage",
            "inputs": {"images": ["9", 0], "filename_prefix": filename_prefix},
        },
    }


def build_z_image_turbo_i2i_workflow(
    *,
    unet_name: str,
    clip_name: str,
    vae_name: str,
    denoise: float = 0.72,
    steps: int = 8,
    cfg: float = 1.0,
    shift: float = 3.0,
    filename_prefix: str = "lumenx_commerce/img_i2i",
) -> Dict[str, Any]:
    """Z-Image Turbo image-to-image workflow conditioned on an uploaded reference image."""
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "lumina2", "device": "default"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
        "4": {
            "class_type": "ModelSamplingAuraFlow",
            "inputs": {"model": ["1", 0], "shift": shift},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": ["2", 0], "text": "{{PROMPT}}"},
        },
        "6": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["5", 0]},
        },
        "7": {
            "class_type": "LoadImage",
            "inputs": {"image": "{{PRODUCT_IMAGE}}"},
        },
        "11": {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["7", 0],
                "upscale_method": "lanczos",
                "width": "{{WIDTH}}",
                "height": "{{HEIGHT}}",
                "crop": "center",
            },
        },
        "12": {
            "class_type": "VAEEncode",
            "inputs": {"pixels": ["11", 0], "vae": ["3", 0]},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["4", 0],
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["12", 0],
                "seed": "{{SEED}}",
                "steps": steps,
                "cfg": cfg,
                "sampler_name": "res_multistep",
                "scheduler": "simple",
                "denoise": denoise,
            },
        },
        "9": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["8", 0], "vae": ["3", 0]},
        },
        "10": {
            "class_type": "SaveImage",
            "inputs": {"images": ["9", 0], "filename_prefix": filename_prefix},
        },
    }


def build_wan22_i2v_lightx2v_workflow(
    *,
    high_noise_unet: str,
    low_noise_unet: str,
    clip_name: str,
    vae_name: str,
    high_noise_lora: Optional[str] = None,
    low_noise_lora: Optional[str] = None,
    shift: float = 5.0,
    filename_prefix: str = "lumenx_commerce/vid",
) -> Dict[str, Any]:
    """Verified ComfyUI 0.50 API workflow for Wan 2.2 14B I2V (with optional LightX2V 4-step LoRAs)."""
    use_lora = bool(high_noise_lora and low_noise_lora)
    steps = 4 if use_lora else 20
    split_step = 2 if use_lora else 10
    cfg = 1.0 if use_lora else 3.5

    graph: Dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": high_noise_unet, "weight_dtype": "default"},
        },
        "2": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": low_noise_unet, "weight_dtype": "default"},
        },
        "3": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "wan"},
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": ["3", 0], "text": "{{PROMPT}}"},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "inputs": {"clip": ["3", 0], "text": "{{NEGATIVE_PROMPT}}"},
        },
    }

    if use_lora:
        graph["20"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": ["1", 0], "lora_name": high_noise_lora, "strength_model": 1.0},
        }
        graph["21"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": ["2", 0], "lora_name": low_noise_lora, "strength_model": 1.0},
        }
        high_src = ["20", 0]
        low_src = ["21", 0]
    else:
        high_src = ["1", 0]
        low_src = ["2", 0]

    graph.update(
        {
            "7": {
                "class_type": "ModelSamplingSD3",
                "inputs": {"model": high_src, "shift": shift},
            },
            "8": {
                "class_type": "ModelSamplingSD3",
                "inputs": {"model": low_src, "shift": shift},
            },
            "15": {
                "class_type": "LoadImage",
                "inputs": {"image": "{{PRODUCT_IMAGE}}"},
            },
            "9": {
                "class_type": "WanImageToVideo",
                "inputs": {
                    "positive": ["5", 0],
                    "negative": ["6", 0],
                    "vae": ["4", 0],
                    "width": "{{WIDTH}}",
                    "height": "{{HEIGHT}}",
                    "length": "{{FRAME_COUNT}}",
                    "batch_size": 1,
                    "start_image": ["15", 0],
                },
            },
            "10": {
                "class_type": "KSamplerAdvanced",
                "inputs": {
                    "model": ["7", 0],
                    "add_noise": "enable",
                    "noise_seed": "{{SEED}}",
                    "steps": steps,
                    "cfg": cfg,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "positive": ["9", 0],
                    "negative": ["9", 1],
                    "latent_image": ["9", 2],
                    "start_at_step": 0,
                    "end_at_step": split_step,
                    "return_with_leftover_noise": "enable",
                },
            },
            "11": {
                "class_type": "KSamplerAdvanced",
                "inputs": {
                    "model": ["8", 0],
                    "add_noise": "disable",
                    "noise_seed": "{{SEED}}",
                    "steps": steps,
                    "cfg": cfg,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "positive": ["9", 0],
                    "negative": ["9", 1],
                    "latent_image": ["10", 0],
                    "start_at_step": split_step,
                    "end_at_step": 10000,
                    "return_with_leftover_noise": "disable",
                },
            },
            "12": {
                "class_type": "VAEDecode",
                "inputs": {"samples": ["11", 0], "vae": ["4", 0]},
            },
            "13": {
                "class_type": "CreateVideo",
                "inputs": {"images": ["12", 0], "fps": 24.0},
            },
            "14": {
                "class_type": "SaveVideo",
                "inputs": {"video": ["13", 0], "filename_prefix": filename_prefix, "format": "mp4"},
            },
        }
    )
    return graph


def build_qwen_image_edit_2511_workflow(
    *,
    unet_name: str,
    clip_name: str,
    vae_name: str,
    lora_name: Optional[str] = None,
    shift: float = 3.1,
    filename_prefix: str = "lumenx_commerce/qwen_edit",
) -> Dict[str, Any]:
    """Verified ComfyUI 0.50 API workflow for Qwen-Image-Edit 2511 (optional 4-step Lightning LoRA)."""
    use_lora = bool(lora_name)
    steps = 4 if use_lora else 20
    cfg = 1.0 if use_lora else 4.0

    graph: Dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
        },
        "5": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "qwen_image", "device": "default"},
        },
        "6": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
        "7": {
            "class_type": "LoadImage",
            "inputs": {"image": "{{PRODUCT_IMAGE}}"},
        },
        "8": {
            "class_type": "ImageScaleToTotalPixels",
            "inputs": {
                "image": ["7", 0],
                "upscale_method": "lanczos",
                "megapixels": 1.0,
                "resolution_steps": 16,
            },
        },
        "9": {
            "class_type": "TextEncodeQwenImageEditPlus",
            "inputs": {
                "clip": ["5", 0],
                "vae": ["6", 0],
                "image1": ["8", 0],
                "prompt": "{{PROMPT}}",
            },
        },
        "10": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["9", 0]},
        },
        "11": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": "{{WIDTH}}", "height": "{{HEIGHT}}", "batch_size": 1},
        },
    }

    if use_lora:
        graph["2"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": ["1", 0], "lora_name": lora_name, "strength_model": 1.0},
        }
        model_src = ["2", 0]
    else:
        model_src = ["1", 0]

    graph.update(
        {
            "3": {
                "class_type": "ModelSamplingAuraFlow",
                "inputs": {"model": model_src, "shift": shift},
            },
            "4": {
                "class_type": "CFGNorm",
                "inputs": {"model": ["3", 0], "strength": 1.0},
            },
            "12": {
                "class_type": "KSampler",
                "inputs": {
                    "model": ["4", 0],
                    "positive": ["9", 0],
                    "negative": ["10", 0],
                    "latent_image": ["11", 0],
                    "seed": "{{SEED}}",
                    "steps": steps,
                    "cfg": cfg,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "denoise": 1.0,
                },
            },
            "13": {
                "class_type": "VAEDecode",
                "inputs": {"samples": ["12", 0], "vae": ["6", 0]},
            },
            "14": {
                "class_type": "SaveImage",
                "inputs": {"images": ["13", 0], "filename_prefix": filename_prefix},
            },
        }
    )
    return graph


def detect_local_comfyui_presets(
    available_models: Dict[str, List[str]],
    *,
    filename_prefix_root: str = "lumenx_commerce",
) -> Dict[str, Any]:
    """Detect supported local model families from ComfyUI /models/* and build workflows."""
    prefix = (filename_prefix_root or "lumenx_commerce").strip().strip("/")
    diff_models = available_models.get("diffusion_models") or []
    loras = available_models.get("loras") or []
    text_encoders = available_models.get("text_encoders") or []
    vaes = available_models.get("vae") or []

    workflows: Dict[str, Dict[str, Any]] = {}
    detected: List[Dict[str, Any]] = []
    notes: Dict[str, str] = {}

    # 1. Detect Z-Image Turbo family
    z_unet = _find_first(diff_models, lambda s: "z_image_turbo" in s or "z-image-turbo" in s)
    z_clip = _find_first(text_encoders, lambda s: "qwen_3_4b" in s or "qwen3_4b" in s)
    z_vae = _find_first(vaes, lambda s: s == "ae.safetensors" or s.endswith("/ae.safetensors") or ("flux" in s and "vae" in s))
    if z_unet and z_clip and z_vae:
        workflows["scene_t2i"] = build_z_image_turbo_t2i_workflow(
            unet_name=z_unet, clip_name=z_clip, vae_name=z_vae, filename_prefix=f"{prefix}/img"
        )
        workflows["scene"] = build_z_image_turbo_i2i_workflow(
            unet_name=z_unet, clip_name=z_clip, vae_name=z_vae, denoise=0.65, filename_prefix=f"{prefix}/scene"
        )
        workflows["inpaint"] = build_z_image_turbo_i2i_workflow(
            unet_name=z_unet, clip_name=z_clip, vae_name=z_vae, denoise=0.55, filename_prefix=f"{prefix}/inpaint"
        )
        workflows["upscale"] = build_z_image_turbo_i2i_workflow(
            unet_name=z_unet, clip_name=z_clip, vae_name=z_vae, denoise=0.35, filename_prefix=f"{prefix}/upscale"
        )
        workflows["cutout"] = build_z_image_turbo_i2i_workflow(
            unet_name=z_unet, clip_name=z_clip, vae_name=z_vae, denoise=0.68, filename_prefix=f"{prefix}/cutout"
        )
        workflows["tryon"] = build_z_image_turbo_i2i_workflow(
            unet_name=z_unet, clip_name=z_clip, vae_name=z_vae, denoise=0.65, filename_prefix=f"{prefix}/tryon"
        )
        detected.append(
            {
                "id": "z_image_turbo",
                "label": "Z-Image Turbo (BF16)",
                "tag": ZIMAGE_MODEL_TAG,
                "kind": "image",
                "slots": ["scene_t2i", "scene", "inpaint", "upscale", "cutout", "tryon"],
                "files": {"unet": z_unet, "text_encoder": z_clip, "vae": z_vae},
            }
        )
        notes["scene_t2i"] = "Native Z-Image Turbo text-to-image (8 steps, cfg 1.0, shift 3.0)."
        notes["scene"] = "Z-Image Turbo I2I tuned sweet spot (denoise 0.65, shift 3.0, 8 steps)."
        notes["inpaint"] = "Z-Image Turbo guided refine (denoise 0.55, shift 3.0, 8 steps)."
        notes["upscale"] = "Z-Image Turbo detail refine (denoise 0.35, shift 3.0, 8 steps)."
        notes["cutout"] = "Prompt-guided Z-Image Turbo approximation (denoise 0.68; no BiRefNet/RMBG node installed)."
        notes["tryon"] = "Prompt-guided Z-Image Turbo approximation (denoise 0.65; no dedicated try-on node installed)."

    # 1b. Detect Qwen-Image-Edit 2511 family
    qe_unet = _find_first(diff_models, lambda s: "qwen_image_edit" in s or "qwen-image-edit" in s)
    qe_clip = _find_first(text_encoders, lambda s: "qwen_2.5_vl" in s or "qwen2.5_vl" in s)
    qe_vae = _find_first(vaes, lambda s: "qwen_image_vae" in s or ("qwen" in s and "vae" in s))
    qe_lora = _find_first(
        loras,
        lambda s: "qwen-image-edit" in s and "lightning" in s and "4steps" in s,
    ) or _find_first(loras, lambda s: "qwen-image-edit" in s and "lightning" in s)
    if qe_unet and qe_clip and qe_vae:
        workflows["edit"] = build_qwen_image_edit_2511_workflow(
            unet_name=qe_unet,
            clip_name=qe_clip,
            vae_name=qe_vae,
            lora_name=qe_lora,
            filename_prefix=f"{prefix}/qwen_edit",
        )
        has_4step_qe = bool(qe_lora and "4steps" in qe_lora.lower())
        detected.append(
            {
                "id": "qwen_image_edit_2511",
                "label": "Qwen-Image-Edit 2511 (4-Step)" if has_4step_qe else "Qwen-Image-Edit 2511",
                "tag": QWEN_IMAGE_EDIT_MODEL_TAG,
                "kind": "image",
                "slots": ["edit"],
                "files": {
                    "unet": qe_unet,
                    "text_encoder": qe_clip,
                    "vae": qe_vae,
                    "lora": qe_lora,
                },
            }
        )
        notes["edit"] = (
            "Native Qwen-Image-Edit 2511 with Lightning 4-step LoRA (cfg 1.0, shift 3.1, up to 3 reference images)."
            if has_4step_qe
            else "Native Qwen-Image-Edit 2511 instruction editing (20 steps, cfg 4.0, shift 3.1)."
        )

    # 2. Detect Wan 2.2 I2V 14B dual-noise family
    wan_high = _find_first(diff_models, lambda s: "wan2.2" in s and "i2v" in s and "high_noise" in s)
    wan_low = _find_first(diff_models, lambda s: "wan2.2" in s and "i2v" in s and "low_noise" in s)
    wan_clip = _find_first(text_encoders, lambda s: "umt5_xxl" in s)
    wan_vae = _find_first(vaes, lambda s: "wan_2.1_vae" in s or "wan2.1_vae" in s or ("wan" in s and "vae" in s))
    wan_lora_high = _find_first(loras, lambda s: "wan2.2" in s and "i2v" in s and "high_noise" in s)
    wan_lora_low = _find_first(loras, lambda s: "wan2.2" in s and "i2v" in s and "low_noise" in s)
    if wan_high and wan_low and wan_clip and wan_vae:
        workflows["i2v"] = build_wan22_i2v_lightx2v_workflow(
            high_noise_unet=wan_high,
            low_noise_unet=wan_low,
            clip_name=wan_clip,
            vae_name=wan_vae,
            high_noise_lora=wan_lora_high,
            low_noise_lora=wan_lora_low,
            filename_prefix=f"{prefix}/vid",
        )
        has_4step = bool(wan_lora_high and wan_lora_low)
        detected.append(
            {
                "id": "wan22_i2v",
                "label": "Wan 2.2 I2V 14B (LightX2V 4-Step)" if has_4step else "Wan 2.2 I2V 14B",
                "tag": WAN22_I2V_MODEL_TAG if has_4step else "comfyui:wan2.2-i2v",
                "kind": "video",
                "slots": ["i2v"],
                "files": {
                    "high_noise_unet": wan_high,
                    "low_noise_unet": wan_low,
                    "text_encoder": wan_clip,
                    "vae": wan_vae,
                    "high_noise_lora": wan_lora_high,
                    "low_noise_lora": wan_lora_low,
                },
            }
        )
        notes["i2v"] = (
            "Native Wan 2.2 14B FP8 dual-noise I2V with LightX2V 4-step LoRAs (24fps MP4)."
            if has_4step
            else "Native Wan 2.2 14B FP8 dual-noise I2V (20 steps, 24fps MP4)."
        )

    return {
        "detected": detected,
        "workflows": workflows,
        "notes": notes,
        "slots": sorted(workflows.keys()),
    }


def infer_comfyui_model_tag(workflow: Dict[str, Any], slot: str) -> str:
    """Return a friendly model tag for persisted output metadata."""
    blob = str(workflow).lower()
    if "qwen_image_edit" in blob or "qwen-image-edit" in blob:
        return QWEN_IMAGE_EDIT_MODEL_TAG
    if "z_image_turbo" in blob or "z-image-turbo" in blob:
        return ZIMAGE_MODEL_TAG
    if "wan2.2" in blob and "i2v" in blob:
        return WAN22_I2V_MODEL_TAG if "lightx2v" in blob else "comfyui:wan2.2-i2v"
    return f"comfyui:{slot}"
