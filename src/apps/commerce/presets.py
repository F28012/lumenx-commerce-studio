"""Cross-border marketplace specs, suite templates, tool specs, and English-first prompt builders."""

from __future__ import annotations

from typing import Any, Dict, List

from .models import Marketplace, ProductSKU


SUPPORTED_LOCALES: List[Dict[str, str]] = [
    {"code": "en-US", "label": "English (US / Global)", "native": "English"},
    {"code": "en-GB", "label": "English (UK)", "native": "English (UK)"},
    {"code": "zh-CN", "label": "Chinese (Simplified)", "native": "简体中文"},
    {"code": "ja-JP", "label": "Japanese", "native": "日本語"},
    {"code": "de-DE", "label": "German", "native": "Deutsch"},
    {"code": "fr-FR", "label": "French", "native": "Français"},
    {"code": "es-ES", "label": "Spanish", "native": "Español"},
]


MARKETPLACE_PRESETS: Dict[str, Dict[str, Any]] = {
    Marketplace.AMAZON_US.value: {
        "id": Marketplace.AMAZON_US.value,
        "name": "Amazon US",
        "default_locale": "en-US",
        "video_aspect_ratio": "16:9",
        "compliance_notes": "Main image must be pure white (#FFFFFF), product occupying ~85% of frame, no text overlays or watermarks.",
        "slots": [
            {"id": "main_white_bg", "label": "Main White BG", "kind": "main_white_bg", "width": 2000, "height": 2000, "api_size": "1024x1024"},
            {"id": "lifestyle", "label": "Lifestyle Scene", "kind": "scene", "width": 1600, "height": 1600, "api_size": "1024x1024"},
            {"id": "infographic", "label": "Feature Infographic", "kind": "scene", "width": 1600, "height": 1600, "api_size": "1024x1024"},
            {"id": "detail_macro", "label": "Macro Craft Detail", "kind": "scene", "width": 1600, "height": 1600, "api_size": "1024x1024"},
            {"id": "aplus_banner", "label": "A+ Module Banner", "kind": "aplus", "width": 1464, "height": 600, "api_size": "1536x1024"},
        ],
    },
    Marketplace.TIKTOK_SHOP.value: {
        "id": Marketplace.TIKTOK_SHOP.value,
        "name": "TikTok Shop",
        "default_locale": "en-US",
        "video_aspect_ratio": "9:16",
        "compliance_notes": "High-contrast thumb-stopping vertical visuals; keep key text inside center safe zone for mobile overlay UI.",
        "slots": [
            {"id": "hero_square", "label": "Listing Hero 1:1", "kind": "main_white_bg", "width": 1080, "height": 1080, "api_size": "1024x1024"},
            {"id": "ugc_vertical", "label": "Vertical Hook 9:16", "kind": "scene", "width": 1080, "height": 1920, "api_size": "1024x1536"},
            {"id": "in_hand", "label": "In-Hand Demo Shot", "kind": "scene", "width": 1080, "height": 1440, "api_size": "1024x1536"},
            {"id": "compare_card", "label": "Benefit Callout Card", "kind": "aplus", "width": 1080, "height": 1440, "api_size": "1024x1536"},
        ],
    },
    Marketplace.SHOPIFY.value: {
        "id": Marketplace.SHOPIFY.value,
        "name": "Shopify DTC",
        "default_locale": "en-US",
        "video_aspect_ratio": "16:9",
        "compliance_notes": "Brand-cohesive editorial aesthetic across hero banners, collection grids, and PDP gallery.",
        "slots": [
            {"id": "pdp_hero", "label": "PDP Studio Hero", "kind": "main_white_bg", "width": 2048, "height": 2048, "api_size": "1024x1024"},
            {"id": "editorial_scene", "label": "Editorial Lifestyle", "kind": "scene", "width": 2048, "height": 2048, "api_size": "1024x1024"},
            {"id": "banner_wide", "label": "Homepage Banner", "kind": "aplus", "width": 1920, "height": 1080, "api_size": "1536x1024"},
            {"id": "texture_detail", "label": "Texture Close-Up", "kind": "scene", "width": 1600, "height": 1600, "api_size": "1024x1024"},
        ],
    },
}


SUITE_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "amazon_us_listing_pack",
        "name": "Amazon US Listing Pack (5 Shots)",
        "marketplace": Marketplace.AMAZON_US.value,
        "description": "1 pure-white compliant main image + 3 secondary listing visuals + 1 A+ hero banner.",
        "items": [
            {"slot": "main_white_bg", "kind": "main_white_bg", "title": "Main Pure-White Image", "angle": "Centered hero shot on pure white #FFFFFF studio background, crisp soft ground shadow, zero text overlays"},
            {"slot": "lifestyle", "kind": "scene", "title": "Lifestyle Hero", "angle": "Placed in a bright modern American home interior, natural morning sunlight, shallow depth of field"},
            {"slot": "infographic", "kind": "scene", "title": "Key Features Visual", "angle": "Clean editorial studio arrangement leaving balanced negative space for feature callouts"},
            {"slot": "detail_macro", "kind": "scene", "title": "Craftsmanship Macro", "angle": "Dramatic close-up highlighting material texture, precision edges, and premium build quality"},
            {"slot": "aplus_banner", "kind": "aplus", "title": "A+ Story Banner", "angle": "Wide cinematic brand storytelling composition with moody studio rim light"},
        ],
    },
    {
        "id": "tiktok_launch_pack",
        "name": "TikTok Shop Launch Pack (4 Shots)",
        "marketplace": Marketplace.TIKTOK_SHOP.value,
        "description": "Thumb-stopping square hero + vertical scroll-stoppers built for mobile PDP & ads.",
        "items": [
            {"slot": "hero_square", "kind": "main_white_bg", "title": "Shop Card Hero", "angle": "High-contrast studio hero shot with vibrant clarity on clean neutral backdrop"},
            {"slot": "ugc_vertical", "kind": "scene", "title": "9:16 Hook Frame", "angle": "Authentic creator-style vertical product reveal shot, dynamic daylight, clean top safe zone"},
            {"slot": "in_hand", "label": "In-Hand Demo", "kind": "scene", "title": "In-Hand Usage", "angle": "Natural hand holding and demonstrating the product in real lifestyle setting"},
            {"slot": "compare_card", "kind": "aplus", "title": "Benefits Highlight", "angle": "Bright minimalist layout showcasing product silhouette with uncluttered negative space"},
        ],
    },
    {
        "id": "shopify_dtc_pack",
        "name": "Shopify DTC Brand Pack (4 Shots)",
        "marketplace": Marketplace.SHOPIFY.value,
        "description": "Consistent editorial studio visuals for hero banner, PDP, and social retargeting.",
        "items": [
            {"slot": "pdp_hero", "kind": "main_white_bg", "title": "PDP Clean Hero", "angle": "Minimal architectural plinth, diffused gallery softbox lighting, neutral alabaster backdrop"},
            {"slot": "editorial_scene", "kind": "scene", "title": "Editorial Lifestyle", "angle": "Magazine-grade lifestyle scene styled with natural stone, linen, and warm daylight"},
            {"slot": "banner_wide", "kind": "aplus", "title": "Storefront Wide Banner", "angle": "Ultra-wide hero composition with negative space on the left for storefront headline copy"},
            {"slot": "texture_detail", "kind": "scene", "title": "Material Detail", "angle": "Macro studio shot capturing surface finish, reflections, and tactile details"},
        ],
    },
]


TOOL_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "cutout",
        "name": "Background Cutout",
        "description": "Isolate the product on a clean pure-white or transparent studio backdrop.",
        "comfy_slot": "cutout",
        "default_prompt": "Keep the exact product shape, color, and label unchanged. Remove the cluttered background completely and place on a spotless pure white #FFFFFF seamless studio backdrop with a subtle natural contact shadow.",
    },
    {
        "id": "tryon",
        "name": "Virtual Try-On",
        "description": "Place apparel/accessories naturally onto a commercial fashion model.",
        "comfy_slot": "tryon",
        "default_prompt": "Natural commercial fashion photograph of a confident adult model wearing the exact reference item. Preserve fabric texture, stitching, logos, and color accuracy. Soft studio daylight, clean neutral backdrop.",
    },
    {
        "id": "inpaint",
        "name": "Localized Edit / Inpaint",
        "description": "Modify lighting, props, or background details while keeping the SKU intact.",
        "comfy_slot": "inpaint",
        "default_prompt": "Keep the primary product identical and sharply focused while refining the surrounding environment and lighting per instructions.",
    },
    {
        "id": "upscale",
        "name": "HD Upscale",
        "description": "Enhance resolution and micro-texture clarity (local Lanczos fallback or ComfyUI/cloud AI).",
        "comfy_slot": "upscale",
        "default_prompt": "Ultra-sharp high-resolution commercial product photograph preserving authentic textures, edges, and brand markings without artifacts.",
    },
]


def get_slot_spec(marketplace: str, slot_id: str) -> Dict[str, Any]:
    preset = MARKETPLACE_PRESETS.get(marketplace) or MARKETPLACE_PRESETS[Marketplace.AMAZON_US.value]
    for slot in preset["slots"]:
        if slot["id"] == slot_id:
            return slot
    return preset["slots"][0]


def _prompt_explicitly_requests_text(text: str) -> bool:
    """Return True only when the user explicitly asks to render visible text in the image."""
    lower = (text or "").lower()
    # Ignore explicit negations such as "no text", "without text", "zero text".
    for phrase in ("no text", "without text", "zero text", "no words", "no labels", "no caption", "no typography"):
        lower = lower.replace(phrase, "")
    return any(
        kw in lower
        for kw in ("with text", "add text", "headline", "caption:", "banner text", "printed text", "typography", "slogan text", "text reads")
    )


def build_image_prompt(
    sku: ProductSKU,
    *,
    marketplace: str,
    slot_id: str,
    locale: str = "en-US",
    user_prompt: str = "",
    angle: str = "",
) -> str:
    """Compose a concise visual-only commercial photography prompt grounded in the SKU.

    Modern T2I models (such as Z-Image Turbo / Qwen-3-4B) readily render quoted
    product titles, brand names, and feature slogans directly onto the image as
    (often misspelled) graphic overlays. Avoid injecting raw marketing copy into
    the prompt unless the user explicitly asks for in-image text.
    """
    preset = MARKETPLACE_PRESETS.get(marketplace) or MARKETPLACE_PRESETS[Marketplace.AMAZON_US.value]
    slot = get_slot_spec(marketplace, slot_id)
    cleaned_user = user_prompt.strip()
    wants_text = _prompt_explicitly_requests_text(cleaned_user)

    details: List[str] = []
    if cleaned_user:
        # User supplied an explicit visual scene prompt — keep it primary and
        # do not leak quoted SKU title/brand/feature strings that trigger text overlays.
        details.append(cleaned_user)
        details.append(f"Commercial {preset['name']} studio photography.")
    else:
        subject = sku.title.replace('"', "").replace("'", "").strip()
        if sku.category and sku.category != "general":
            details.append(
                f"Commercial {preset['name']} product photograph of a {subject} ({sku.category})."
            )
        else:
            details.append(
                f"Commercial {preset['name']} product photograph of a {subject}."
            )

    if angle:
        details.append(f"Shot direction: {angle}.")
    if slot["id"] == "main_white_bg":
        details.append(
            "Pure white #FFFFFF seamless background, centered product filling ~85% of frame, soft natural contact shadow."
        )
    if wants_text:
        details.append(f"Target market locale: {locale}.")
    else:
        details.append(
            "Pure photographic scene with blank uncluttered background, zero overlaid text, no words, no letters, no typography, no labels, no callout text, no badges, no watermarks."
        )
    details.append("Photorealistic, color-accurate, crisp commercial lighting, preserve original product shape and appearance.")
    return " ".join(details)


def build_storyboard_plan(
    sku: ProductSKU,
    *,
    marketplace: str,
    locale: str = "en-US",
    style: str = "lifestyle",
    num_shots: int = 4,
) -> List[Dict[str, Any]]:
    """Build a structured cross-border ad storyboard without spending LLM tokens."""
    features = sku.key_features or ["Premium build quality", "Everyday convenience", "Thoughtful ergonomic design"]
    brand_prefix = f"{sku.brand} " if sku.brand else ""
    hook_line = f"Meet the {brand_prefix}{sku.title}"
    shot_blueprints = [
        ("Hook Reveal", "Slow push-in close-up", 3.0, f"{style} lighting dramatic hero reveal of {sku.title} emerging in crisp studio focus, {marketplace} ad opener", hook_line),
        ("Feature Proof", "Smooth lateral pan", 3.0, f"Macro detail shot showing {features[0]} on {sku.title}, authentic texture and natural highlights", features[0]),
        ("Lifestyle Action", "Handheld lifestyle tracking", 3.0, f"Real-world {locale} user enjoying {sku.title} effortlessly in modern home setting, highlighting {features[min(1, len(features)-1)]}", features[min(1, len(features)-1)]),
        ("Detail & Trust", "Orbital arc shot", 3.0, f"Clean 360-inspired arc around {sku.title} emphasizing craftsmanship and {features[min(2, len(features)-1)]}", features[min(2, len(features)-1)]),
        ("Packaging & Gift", "Top-down pull-back", 2.5, f"Organized tabletop flat-lay showcasing {sku.title} ready for unboxing", "Ready to unbox"),
        ("Social Proof Feel", "Medium portrait drift", 2.5, f"Bright optimistic setting with {sku.title} neatly styled for daily routine", "Loved for daily use"),
        ("Comparison Frame", "Static crisp focus", 2.5, f"Clean editorial frame highlighting why {sku.title} stands out with minimal clutter", "Designed to stand out"),
        ("End Card CTA", "Gentle zoom-out settle", 2.5, f"Minimal clean hero frame of {sku.title} centered with balanced negative space for brand logo", f"Shop {brand_prefix}{sku.title} today"),
    ]
    selected = shot_blueprints[: max(2, min(num_shots, len(shot_blueprints)))]
    shots: List[Dict[str, Any]] = []
    for idx, (shot_type, motion, dur, prompt, subtitle) in enumerate(selected, start=1):
        shots.append(
            {
                "index": idx,
                "shot_type": shot_type,
                "camera_motion": motion,
                "duration_sec": dur,
                "visual_prompt": f"{prompt}. Preserve exact product appearance and label fidelity.",
                "subtitle_text": subtitle[:64],
                "voiceover_text": f"{subtitle}." if not subtitle.endswith(".") else subtitle,
                "source_asset_id": sku.primary_asset_id,
            }
        )
    return shots


def list_all_presets() -> Dict[str, Any]:
    return {
        "marketplaces": list(MARKETPLACE_PRESETS.values()),
        "suites": SUITE_TEMPLATES,
        "tools": TOOL_PRESETS,
        "locales": SUPPORTED_LOCALES,
        "recommended_models": {
            "newbi_image": ["muse-image"],
            "newbi_video": [
                "doubao-seedance-2-0-fast-260128",
                "doubao-seedance-2-0-260128",
                "doubao-seedance-2-0-mini-260615",
                "minimax-h3-768p",
                "sd-2-6-flash",
                "sd-2-6-flash-480p",
            ],
        },
    }
