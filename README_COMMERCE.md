# LumenX Commerce Studio

A cross-border e-commerce AI visual workbench (image & video generation) built on top of [`alibaba/lumenx`](https://github.com/alibaba/lumenx) (MIT License).

> **Target Marketplaces:** Amazon US · TikTok Shop · Shopify DTC (English-first `en-US` listing visuals, A+ banners, and product videos, with bilingual EN/ZH UI).

## What Works Out of the Box (End-to-End)

- **Dual-Mode Provider Architecture**
  - **Cloud API (`api.new.bi`)**: Server-side OpenAI-compatible gateway adapter (`src/models/newbi_provider.py`) supporting:
    - Zero-cost model discovery (`GET /v1/models`)
    - Image generation / editing (`POST /v1/images/generations` & `/v1/images/edits`, e.g., `muse-image`)
    - Async video generation & polling (`POST /v1/videos`, `GET /v1/videos/{id}`, e.g., `doubao-seedance-2-0-fast-260128`, `minimax-h3-768p`)
  - **Local ComfyUI / GPU Backend**: Adapter (`src/models/comfyui_provider.py`) with `/system_stats` health probe, image upload, API-format workflow JSON templates per slot (`cutout`, `scene`, `tryon`, `inpaint`, `upscale`, `i2v`), history polling, and artifact download.
- **Cross-Border Commerce Workbench (`#/commerce`, backend `/commerce`)**
  - **SKUs & Listing Pack**: Manage product SKUs, selling points, target marketplace & locale; upload source product photos; one-click **Amazon 2000×2000 pure-white `#FFFFFF` canvas compliance** (local Pillow, free); download full **ZIP listing pack** with `manifest.json`.
  - **Image Studio**: Marketplace-specific slots (Amazon Main/Lifestyle/Infographic/A+, TikTok 9:16 Hook/In-Hand, Shopify Editorial/Wide Banner) with English-first prompt assembly and async task queue.
  - **Suite & Tools**: One-click batch suite packs + product tools (`cutout`, `tryon`, `inpaint`, `upscale` with local Lanczos free mode or cloud/ComfyUI routing).
  - **Video & Storyboard**: Single product I2V (cloud Seedance / MiniMax / ComfyUI / **free local FFmpeg motion preview**) + multi-shot **Storyboard Planner & FFmpeg `xfade` MP4 Assembler** with SRT subtitle generation and inline playback.
  - **Lineage Canvas**: Track parent → derivative → video asset lineage and branch directly from any image; integrates with LumenX's full `#/atelier` node canvas.
  - **Providers & ComfyUI Settings**: Zero-cost connectivity probing and editable ComfyUI workflow JSON slots.

## Quick Start

### Prerequisites
- Python 3.12+ (with `uv` recommended)
- Node.js 20+
- `ffmpeg` (for video probing & storyboard MP4 assembly)

### Environment Variables (`.env`)
```bash
# Cloud gateway (server-side only; never exposed to browser)
NEW_BI_API_KEY=your_key_here
NEW_BI_BASE_URL=https://api.new.bi

# Optional local GPU backend
COMFYUI_BASE_URL=http://127.0.0.1:8188
```

### Run Backend & Frontend
```bash
# Backend (FastAPI on :17177)
.venv/bin/python -m uvicorn src.apps.comic_gen.api:app --host 127.0.0.1 --port 17177

# Frontend (Next.js on :3008)
cd frontend && npm run dev
```

Open `http://127.0.0.1:3008/#/commerce` to access the Cross-Border E-Commerce Workbench.

## Verification
```bash
# Run commerce backend & FFmpeg end-to-end tests (uses mocked HTTP for cloud APIs; zero quota spent)
.venv/bin/pytest tests/test_commerce.py -v

# Frontend typecheck
cd frontend && npm run typecheck
```

## Roadmap
- **Phase 1 (Done)**: Base LumenX setup, dual-mode `NewBiProvider` + `ComfyUIProvider`, `/commerce` backend & `#/commerce` workbench UI, local Pillow compliance + FFmpeg storyboard MP4 + ZIP pack export.
- **Phase 2**: Live `api.new.bi` generation verification (once approved), bundled ready-to-import ComfyUI workflow JSON presets, and deeper Atelier node templates.
- **Phase 3**: Multi-shot AI I2V clip chaining + multilingual TTS voiceover + automated caption burn-in & QC checks.

## Attribution
Built on [`alibaba/lumenx`](https://github.com/alibaba/lumenx) under the MIT License (`LICENSE`).
