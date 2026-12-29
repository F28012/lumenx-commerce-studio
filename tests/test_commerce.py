"""End-to-end tests for the cross-border e-commerce workbench sub-app.

All cloud provider tests use ``httpx.MockTransport`` so zero api.new.bi quota
is consumed. Local Pillow and FFmpeg tests execute real image/video rendering.
"""

from __future__ import annotations

import base64
import io
import json
import time
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from src.apps.comic_gen.api import create_app
from src.apps.commerce.comfyui_presets import (
    apply_i2i_strength_override,
    build_z_image_turbo_i2i_workflow,
    build_z_image_turbo_t2i_workflow,
    detect_local_comfyui_presets,
    image_dimensions_for_comfy,
    wan_dimensions_for_aspect,
    wan_frame_count,
)
from src.apps.commerce.models import Marketplace, ProductSKU
from src.apps.commerce.presets import build_image_prompt
from src.models.comfyui_provider import ComfyUIProvider, render_workflow_template, workflow_uses_placeholder
from src.models.newbi_provider import NewBiProvider


def _make_png_bytes(color=(30, 120, 200), size=(320, 240)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def _wait_for_job(client: TestClient, job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = client.get(f"/commerce/jobs/{job_id}")
        assert res.status_code == 200
        job = res.json()
        if job["status"] in {"succeeded", "failed", "awaiting_config"}:
            return job
        time.sleep(0.15)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s")


def test_newbi_provider_mocked_contracts(tmp_path: Path):
    png_bytes = _make_png_bytes()
    b64_png = base64.b64encode(png_bytes).decode("ascii")
    mp4_bytes = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/v1/models":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "muse-image", "supported_endpoint_types": ["openai"]},
                        {"id": "doubao-seedance-2-0-fast-260128", "supported_endpoint_types": ["openai-video"]},
                    ]
                },
            )
        if request.method == "POST" and request.url.path == "/v1/images/generations":
            return httpx.Response(200, json={"data": [{"b64_json": b64_png}]})
        if request.method == "POST" and request.url.path == "/v1/images/edits":
            return httpx.Response(200, json={"data": [{"b64_json": b64_png}]})
        if request.method == "POST" and request.url.path == "/v1/videos":
            ctype = request.headers.get("content-type", "")
            assert "multipart/form-data" in ctype, f"Expected multipart/form-data, got {ctype}"
            assert b"input_reference" in request.content
            return httpx.Response(200, json={"id": "vid_task_1", "status": "queued"})
        if request.method == "GET" and request.url.path == "/v1/videos/vid_task_1":
            return httpx.Response(200, json={"id": "vid_task_1", "status": "completed", "metadata": {"url": "https://cdn.example.com/vid.mp4"}})
        if request.method == "GET" and request.url.path == "/v1/videos/vid_task_1/content":
            return httpx.Response(200, content=mp4_bytes)
        if request.method == "GET" and str(request.url) == "https://cdn.example.com/vid.mp4":
            return httpx.Response(200, content=mp4_bytes)
        return httpx.Response(404, json={"error": {"message": f"Unhandled {request.method} {request.url}"}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = NewBiProvider(api_key="test-key-never-real", base_url="https://api.new.bi", client=client)

    probe = provider.probe_models()
    assert probe["reachable"] is True
    assert probe["image_models"] == ["muse-image"]
    assert probe["video_models"] == ["doubao-seedance-2-0-fast-260128"]

    t2i_out = tmp_path / "t2i.png"
    res = provider.generate_image(prompt="white mug", output_path=t2i_out)
    assert res["bytes"] == len(png_bytes)
    assert t2i_out.is_file()

    i2i_out = tmp_path / "i2i.png"
    res_edit = provider.generate_image(prompt="marble table", output_path=i2i_out, reference_image_path=t2i_out)
    assert res_edit["bytes"] == len(png_bytes)

    submit = provider.create_video_task(prompt="smooth orbit", reference_image_path=t2i_out)
    assert submit["task_id"] == "vid_task_1"
    poll = provider.poll_video_task("vid_task_1")
    assert poll["status"] == "succeeded"
    assert poll["video_url"] == "https://cdn.example.com/vid.mp4"
    dl = provider.download_video(task_id="vid_task_1", output_path=tmp_path / "out.mp4", video_url=poll["video_url"])
    assert dl["bytes"] == len(mp4_bytes)


def test_comfyui_provider_placeholder_and_mocked_flow(tmp_path: Path):
    rendered = render_workflow_template(
        {"1": {"inputs": {"image": "{{PRODUCT_IMAGE}}", "width": "{{WIDTH}}", "text": "Photo: {{PROMPT}}"}}},
        {"PRODUCT_IMAGE": "sku.png", "WIDTH": 1024, "PROMPT": "clean studio"},
    )
    assert rendered["1"]["inputs"]["width"] == 1024  # int preserved
    assert rendered["1"]["inputs"]["text"] == "Photo: clean studio"

    png_bytes = _make_png_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"devices": [{"name": "RTX 4090", "type": "cuda", "vram_total": 24 * 1024**3, "vram_free": 20 * 1024**3}]})
        if request.url.path == "/upload/image":
            return httpx.Response(200, json={"name": "sku.png"})
        if request.url.path == "/prompt":
            return httpx.Response(200, json={"prompt_id": "p_123"})
        if request.url.path == "/history/p_123":
            return httpx.Response(
                200,
                json={
                    "p_123": {
                        "status": {"completed": True, "status_str": "success"},
                        "outputs": {"9": {"images": [{"filename": "res.png", "subfolder": "", "type": "output"}]}},
                    }
                },
            )
        if request.url.path == "/view":
            return httpx.Response(200, content=png_bytes)
        return httpx.Response(404)

    comfy = ComfyUIProvider(base_url="http://127.0.0.1:8188", client=httpx.Client(transport=httpx.MockTransport(handler)))
    health = comfy.health_check()
    assert health["reachable"] is True
    assert health["devices"][0]["name"] == "RTX 4090"

    src = tmp_path / "src.png"
    src.write_bytes(png_bytes)
    assert comfy.upload_image(src) == "sku.png"
    pid = comfy.submit_workflow({"1": {"inputs": {"image": "{{PRODUCT_IMAGE}}"}}}, variables={"PRODUCT_IMAGE": "sku.png"})
    assert pid == "p_123"
    hist = comfy.poll_history(pid)
    assert hist["status"] == "succeeded"
    out = comfy.download_output(hist["outputs"][0], tmp_path / "res.png")
    assert out.read_bytes() == png_bytes


def test_comfyui_local_presets_and_video_output_classification(tmp_path: Path):
    # Verify SaveVideo (ComfyUI 0.50+) outputs stored under "images" with animated/mp4 are classified as video.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"devices": [{"name": "RTX 5060 Ti", "type": "cuda"}]})
        if request.url.path == "/models/diffusion_models":
            return httpx.Response(
                200,
                json=[
                    "z_image_turbo_bf16.safetensors",
                    "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors",
                    "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors",
                ],
            )
        if request.url.path == "/models/loras":
            return httpx.Response(
                200,
                json=[
                    "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors",
                    "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors",
                ],
            )
        if request.url.path == "/models/text_encoders":
            return httpx.Response(200, json=["qwen_3_4b.safetensors", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"])
        if request.url.path == "/models/vae":
            return httpx.Response(200, json=["ae.safetensors", "wan_2.1_vae.safetensors"])
        if request.url.path.startswith("/models/"):
            return httpx.Response(200, json=[])
        if request.url.path == "/history/vid_1":
            return httpx.Response(
                200,
                json={
                    "vid_1": {
                        "status": {"completed": True, "status_str": "success"},
                        "outputs": {
                            "14": {
                                "images": [
                                    {
                                        "filename": "clip_00001_.mp4",
                                        "subfolder": "lumenx_commerce",
                                        "type": "output",
                                        "metadata": {"kind": "video", "width": 832, "height": 480},
                                    }
                                ],
                                "animated": [True],
                            }
                        },
                    }
                },
            )
        return httpx.Response(404)

    comfy = ComfyUIProvider(base_url="http://127.0.0.1:8188", client=httpx.Client(transport=httpx.MockTransport(handler)))

    hist = comfy.poll_history("vid_1")
    assert hist["status"] == "succeeded"
    assert hist["outputs"][0]["kind"] == "video"

    models = comfy.list_available_models()
    preset_info = detect_local_comfyui_presets(models)
    assert set(preset_info["slots"]) == {"cutout", "i2v", "inpaint", "scene", "scene_t2i", "tryon", "upscale"}
    assert workflow_uses_placeholder(preset_info["workflows"]["scene"], "PRODUCT_IMAGE") is True
    assert workflow_uses_placeholder(preset_info["workflows"]["scene_t2i"], "PRODUCT_IMAGE") is False
    assert workflow_uses_placeholder(preset_info["workflows"]["i2v"], "FRAME_COUNT") is True

    # Dimension & frame-count invariants
    for ar in ("16:9", "9:16", "4:5", "1:1"):
        w, h = wan_dimensions_for_aspect(ar)
        assert w % 16 == 0 and h % 16 == 0
    assert wan_dimensions_for_aspect("4:5") == (512, 640)
    for sec in (3, 5, 8, 10):
        frames = wan_frame_count(sec, fps=24)
        assert (frames - 1) % 4 == 0 and 49 <= frames <= 121
    iw, ih = image_dimensions_for_comfy(2000, 1464, max_edge=1280)
    assert iw % 16 == 0 and ih % 16 == 0 and max(iw, ih) <= 1280

    # End-to-end auto-configure API endpoint
    app = create_app(data_dir=tmp_path / "data", load_config=False)
    with TestClient(app) as client:
        app.state.commerce_service._injected_comfyui = comfy
        res = client.post("/commerce/providers/comfyui/apply-local-presets")
        assert res.status_code == 200
        body = res.json()
        assert "i2v" in body["applied_slots"]
        assert "scene_t2i" in body["applied_slots"]
        st = client.get("/commerce/providers/status?probe=true").json()
        assert len(st["comfyui"]["detected_presets"]) == 2
        assert "i2v" in st["comfyui"]["configured_workflows"]


def test_build_image_prompt_avoids_text_overlay_leakage():
    sku = ProductSKU(
        id="sku_1",
        title="Matte Ceramic Travel Mug 16oz",
        brand="LumenBrew",
        category="kitchenware",
        marketplace=Marketplace.AMAZON_US,
        locale="en-US",
        key_features=["Spill-proof lid", "Insulated double wall"],
    )
    prompt = build_image_prompt(
        sku,
        marketplace="amazon_us",
        slot_id="lifestyle",
        user_prompt="Minimalist white travel mug on oak countertop, no text overlay",
    )
    assert "Matte Ceramic Travel Mug 16oz" not in prompt
    assert "LumenBrew" not in prompt
    assert "Spill-proof lid" not in prompt
    assert "zero overlaid text" in prompt.lower()

    empty_prompt = build_image_prompt(sku, marketplace="amazon_us", slot_id="main_white_bg")
    assert '"Matte Ceramic Travel Mug 16oz"' not in empty_prompt
    assert "LumenBrew" not in empty_prompt
    assert "Spill-proof lid" not in empty_prompt
    assert "pure white #ffffff" in empty_prompt.lower()

    text_prompt = build_image_prompt(
        sku,
        marketplace="amazon_us",
        slot_id="aplus_banner",
        user_prompt="Hero banner with text headline SUMMER SALE",
    )
    assert "zero overlaid text" not in text_prompt.lower()
    assert "SUMMER SALE" in text_prompt


def test_apply_i2i_strength_override():
    i2i = build_z_image_turbo_i2i_workflow(unet_name="z", clip_name="c", vae_name="v", denoise=0.65, shift=3.0)
    t2i = build_z_image_turbo_t2i_workflow(unet_name="z", clip_name="c", vae_name="v", shift=3.0)

    faithful = apply_i2i_strength_override(i2i, "faithful")
    assert faithful["8"]["inputs"]["denoise"] == 0.55
    assert faithful["4"]["inputs"]["shift"] == 2.5
    # Original workflow must not be mutated
    assert i2i["8"]["inputs"]["denoise"] == 0.65

    creative = apply_i2i_strength_override(i2i, "creative")
    assert creative["8"]["inputs"]["denoise"] == 0.72
    assert creative["4"]["inputs"]["shift"] == 3.0

    # Pure T2I workflows must stay untouched
    untouched = apply_i2i_strength_override(t2i, "faithful")
    assert untouched["8"]["inputs"]["denoise"] == 1.0
    assert untouched["4"]["inputs"]["shift"] == 3.0


def test_commerce_api_end_to_end_local_pipeline(tmp_path: Path):
    app = create_app(data_dir=tmp_path / "data", load_config=False)
    with TestClient(app) as client:
        # 1. Health & Presets
        health = client.get("/commerce/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True
        assert health.json()["ffmpeg"]["available"] is True

        presets = client.get("/commerce/presets")
        assert presets.status_code == 200
        assert any(m["id"] == "amazon_us" for m in presets.json()["marketplaces"])

        # 2. Create SKU & upload real image
        sku_res = client.post(
            "/commerce/skus",
            json={
                "title": "Insulated Travel Mug 20oz",
                "brand": "NorthPeak",
                "category": "kitchenware",
                "marketplace": "amazon_us",
                "locale": "en-US",
                "key_features": ["24h cold retention", "Leakproof lid", "Dishwasher safe"],
            },
        )
        assert sku_res.status_code == 200
        sku_id = sku_res.json()["id"]

        upload = client.post(
            f"/commerce/skus/{sku_id}/upload",
            files={"file": ("mug.png", _make_png_bytes((40, 110, 180), (400, 300)), "image/png")},
        )
        assert upload.status_code == 200
        source_asset = upload.json()

        # Verify static serving works
        static_res = client.get(source_asset["file_url"])
        assert static_res.status_code == 200

        # 3. Local Pillow 2000x2000 Amazon white-bg compliance image
        white = client.post(f"/commerce/skus/{sku_id}/format-amazon-white-bg?size=1000")
        assert white.status_code == 200
        white_asset = white.json()
        assert white_asset["width"] == 1000 and white_asset["height"] == 1000
        white_img = Image.open(io.BytesIO(client.get(white_asset["file_url"]).content))
        assert white_img.getpixel((5, 5)) == (255, 255, 255)

        # 4. Local Lanczos upscale tool job
        upscale_job = client.post(
            "/commerce/jobs/tool",
            json={
                "sku_id": sku_id,
                "parent_asset_id": source_asset["id"],
                "tool": "upscale",
                "provider": "local_pillow",
                "scale_factor": 2,
            },
        )
        assert upscale_job.status_code == 200
        finished_upscale = _wait_for_job(client, upscale_job.json()["id"])
        assert finished_upscale["status"] == "succeeded"

        # 5. ComfyUI without workflow returns awaiting_config honestly
        comfy_job = client.post(
            "/commerce/jobs/image",
            json={
                "sku_id": sku_id,
                "parent_asset_id": source_asset["id"],
                "marketplace": "amazon_us",
                "slot": "lifestyle",
                "provider": "comfyui",
            },
        )
        assert comfy_job.status_code == 200
        finished_comfy = _wait_for_job(client, comfy_job.json()["id"])
        assert finished_comfy["status"] == "awaiting_config"

        # 6. Storyboard plan + real FFmpeg xfade MP4 assembly
        plan_res = client.post(
            "/commerce/jobs/storyboard-plan",
            json={"sku_id": sku_id, "marketplace": "amazon_us", "locale": "en-US", "style": "lifestyle", "num_shots": 3},
        )
        assert plan_res.status_code == 200
        shots = plan_res.json()["shots"]
        assert len(shots) == 3

        render_job = client.post(
            "/commerce/jobs/storyboard-render",
            json={
                "sku_id": sku_id,
                "marketplace": "amazon_us",
                "aspect_ratio": "16:9",
                "shots": shots,
                "crossfade_sec": 0.3,
                "burn_subtitles": False,
            },
        )
        assert render_job.status_code == 200
        finished_render = _wait_for_job(client, render_job.json()["id"], timeout=45.0)
        assert finished_render["status"] == "succeeded", finished_render.get("error")
        video_asset_id = finished_render["result_asset_ids"][0]

        # 7. Lineage graph links source -> white_bg, upscale, video_final
        lineage = client.get(f"/commerce/skus/{sku_id}/lineage").json()
        assert len(lineage["nodes"]) == 4
        assert len(lineage["edges"]) == 3
        assert any(e["target"] == video_asset_id for e in lineage["edges"])

        # 8. ZIP listing pack export contains manifest.json and MP4
        zip_res = client.get(f"/commerce/skus/{sku_id}/export-zip")
        assert zip_res.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zip_res.content)) as zf:
            names = zf.namelist()
            assert "manifest.json" in names
            assert any(n.endswith(".mp4") for n in names)
            manifest = json.loads(zf.read("manifest.json"))
            assert manifest["sku"]["id"] == sku_id


def test_delete_uploaded_asset_cleans_primary_cover_and_lineage(tmp_path: Path):
    data_dir = tmp_path / "data"
    app = create_app(data_dir=data_dir, load_config=False)
    with TestClient(app) as client:
        sku = client.post(
            "/commerce/skus",
            json={"title": "Delete Test Mug", "marketplace": "amazon_us", "locale": "en-US"},
        ).json()
        sku_id = sku["id"]

        up = client.post(
            f"/commerce/skus/{sku_id}/upload",
            files={"file": ("mug.png", _make_png_bytes((40, 120, 200), (200, 200)), "image/png")},
        )
        assert up.status_code == 200
        source = up.json()
        source_file = data_dir / "commerce" / source["file_rel_path"]
        assert source_file.is_file()

        white = client.post(f"/commerce/skus/{sku_id}/format-amazon-white-bg?parent_asset_id={source['id']}&size=600")
        assert white.status_code == 200
        derived = white.json()

        # Delete the primary uploaded source asset
        deleted = client.delete(f"/commerce/assets/{source['id']}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True
        assert not source_file.exists()

        # SKU primary_asset_id is cleared, asset_count drops, and cover_url falls back to remaining image
        skus = client.get("/commerce/skus").json()["items"]
        sku_row = next(s for s in skus if s["id"] == sku_id)
        assert sku_row["primary_asset_id"] is None
        assert sku_row["asset_count"] == 1
        assert sku_row["cover_url"] == derived["file_url"]

        # Lineage no longer emits dangling edge from deleted parent
        lineage = client.get(f"/commerce/skus/{sku_id}/lineage").json()
        assert [n["id"] for n in lineage["nodes"]] == [derived["id"]]
        assert lineage["edges"] == []

        # Deleting a missing asset returns 404
        assert client.delete(f"/commerce/assets/{source['id']}").status_code == 404
