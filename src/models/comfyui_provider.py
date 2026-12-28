"""Local ComfyUI / GPU backend adapter for dual-mode commerce generation.

Supports health probing, image upload, API-format workflow submission, history
polling, and output retrieval. Users can supply custom ComfyUI workflow JSON
templates per task slot (cutout, scene, tryon, inpaint, upscale, i2v) using
simple string placeholders:
  - ``{{PRODUCT_IMAGE}}`` — uploaded filename inside ComfyUI's input directory
  - ``{{PROMPT}}`` — positive prompt text
  - ``{{NEGATIVE_PROMPT}}`` — negative prompt text
  - ``{{WIDTH}}`` / ``{{HEIGHT}}`` — integer pixel dimensions
  - ``{{SEED}}`` — integer seed
  - ``{{DURATION}}`` — video duration in seconds
"""

from __future__ import annotations

import copy
import json
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode, urlparse

import httpx


DEFAULT_COMFYUI_BASE_URL = "http://127.0.0.1:8188"
WORKFLOW_SLOTS = ("cutout", "scene", "tryon", "inpaint", "upscale", "i2v")


class ComfyUIProviderError(RuntimeError):
    """Raised when a local ComfyUI request fails or workflow configuration is invalid."""

    def __init__(self, message: str, *, status_code: Optional[int] = None, code: str = "comfyui_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _normalize_comfy_url(raw: Optional[str]) -> str:
    value = (raw or DEFAULT_COMFYUI_BASE_URL).strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ComfyUIProviderError("Invalid COMFYUI_BASE_URL; must be an absolute http(s) URL.", code="invalid_base_url")
    return value


def render_workflow_template(template: Dict[str, Any], variables: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively substitute ``{{KEY}}`` placeholders in a ComfyUI API workflow dict."""

    def _replace(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: _replace(v) for k, v in node.items()}
        if isinstance(node, list):
            return [_replace(item) for item in node]
        if isinstance(node, str):
            # Exact full-token replacement preserves numeric types for WIDTH/HEIGHT/SEED/DURATION.
            for key, val in variables.items():
                token = f"{{{{{key}}}}}"
                if node == token:
                    return val
            rendered = node
            for key, val in variables.items():
                rendered = rendered.replace(f"{{{{{key}}}}}", str(val))
            return rendered
        return node

    return _replace(copy.deepcopy(template))


class ComfyUIProvider:
    """Adapter for a self-hosted ComfyUI server (default http://127.0.0.1:8188)."""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        timeout: float = 30.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        self.base_url = _normalize_comfy_url(base_url)
        self.timeout = timeout
        self._client = client

    def _request(self, method: str, path: str, *, timeout: Optional[float] = None, **kwargs: Any) -> httpx.Response:
        url = f"{self.base_url}{path}"
        req_timeout = timeout if timeout is not None else self.timeout
        try:
            if self._client is not None:
                response = self._client.request(method, url, timeout=req_timeout, **kwargs)
            else:
                with httpx.Client(timeout=req_timeout, follow_redirects=True) as client:
                    response = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise ComfyUIProviderError(
                f"Cannot reach ComfyUI at {self.base_url} ({type(exc).__name__}).",
                code="unreachable",
            ) from exc

        if response.status_code >= 400:
            raise ComfyUIProviderError(
                f"ComfyUI returned HTTP {response.status_code} on {path}.",
                status_code=response.status_code,
                code="http_error",
            )
        return response

    def health_check(self) -> Dict[str, Any]:
        """Probe ComfyUI /system_stats to verify GPU server readiness."""
        try:
            resp = self._request("GET", "/system_stats", timeout=5.0)
            stats = resp.json()
        except ComfyUIProviderError as exc:
            return {
                "reachable": False,
                "base_url": self.base_url,
                "devices": [],
                "system": None,
                "error": str(exc),
            }
        except ValueError:
            return {
                "reachable": False,
                "base_url": self.base_url,
                "devices": [],
                "system": None,
                "error": "ComfyUI /system_stats did not return valid JSON.",
            }

        devices = stats.get("devices", []) if isinstance(stats, dict) else []
        compact_devices = [
            {
                "name": d.get("name"),
                "type": d.get("type"),
                "vram_total_mb": round(d.get("vram_total", 0) / (1024 * 1024)) if d.get("vram_total") else None,
                "vram_free_mb": round(d.get("vram_free", 0) / (1024 * 1024)) if d.get("vram_free") else None,
            }
            for d in devices
            if isinstance(d, dict)
        ]
        return {
            "reachable": True,
            "base_url": self.base_url,
            "devices": compact_devices,
            "system": stats.get("system") if isinstance(stats, dict) else None,
            "error": None,
        }

    def upload_image(self, image_path: Path, *, overwrite: bool = True) -> str:
        """Upload a source product image to ComfyUI's /upload/image endpoint."""
        path = Path(image_path)
        if not path.is_file():
            raise ComfyUIProviderError(f"Source image does not exist: {path}", code="missing_input")
        mime_type = mimetypes.guess_type(path.name)[0] or "image/png"
        with path.open("rb") as fh:
            resp = self._request(
                "POST",
                "/upload/image",
                timeout=60.0,
                files={"image": (path.name, fh, mime_type)},
                data={"overwrite": "true" if overwrite else "false"},
            )
        payload = resp.json()
        name = str(payload.get("name") or "").strip() if isinstance(payload, dict) else ""
        if not name:
            raise ComfyUIProviderError("ComfyUI /upload/image response omitted filename.", code="invalid_upload_response")
        return name

    def submit_workflow(
        self,
        workflow: Dict[str, Any],
        *,
        variables: Optional[Dict[str, Any]] = None,
        client_id: str = "lumenx-commerce",
    ) -> str:
        """Submit an API-format workflow dict to ComfyUI /prompt and return prompt_id."""
        if not isinstance(workflow, dict) or not workflow:
            raise ComfyUIProviderError(
                "ComfyUI workflow JSON is empty. Upload or paste an API-format workflow in Providers settings.",
                status_code=422,
                code="workflow_not_configured",
            )
        rendered = render_workflow_template(workflow, variables or {})
        resp = self._request(
            "POST",
            "/prompt",
            timeout=60.0,
            json={"prompt": rendered, "client_id": client_id},
        )
        payload = resp.json()
        prompt_id = str(payload.get("prompt_id") or "").strip() if isinstance(payload, dict) else ""
        if not prompt_id:
            raise ComfyUIProviderError("ComfyUI /prompt response omitted prompt_id.", code="missing_prompt_id")
        return prompt_id

    def poll_history(self, prompt_id: str) -> Dict[str, Any]:
        """Inspect /history/{prompt_id} and extract any generated image/video artifacts."""
        clean_id = (prompt_id or "").strip()
        resp = self._request("GET", f"/history/{clean_id}", timeout=30.0)
        payload = resp.json()
        entry = payload.get(clean_id) if isinstance(payload, dict) else None
        if not isinstance(entry, dict):
            return {"prompt_id": clean_id, "status": "running", "outputs": []}

        status_info = entry.get("status") if isinstance(entry.get("status"), dict) else {}
        if status_info.get("status_str") == "error":
            return {
                "prompt_id": clean_id,
                "status": "failed",
                "outputs": [],
                "error": json.dumps(status_info.get("messages") or "ComfyUI execution failed")[:400],
            }

        artifacts: List[Dict[str, Any]] = []
        outputs = entry.get("outputs") if isinstance(entry.get("outputs"), dict) else {}
        for node_out in outputs.values():
            if not isinstance(node_out, dict):
                continue
            for key in ("images", "gifs", "videos"):
                items = node_out.get(key)
                if not isinstance(items, list):
                    continue
                for item in items:
                    if isinstance(item, dict) and item.get("filename"):
                        artifacts.append(
                            {
                                "kind": "video" if key in ("gifs", "videos") else "image",
                                "filename": item["filename"],
                                "subfolder": item.get("subfolder", ""),
                                "type": item.get("type", "output"),
                            }
                        )

        done = bool(status_info.get("completed")) or bool(artifacts)
        return {
            "prompt_id": clean_id,
            "status": "succeeded" if done else "running",
            "outputs": artifacts,
            "error": None,
        }

    def download_output(self, artifact: Dict[str, Any], output_path: Path) -> Path:
        """Download a ComfyUI output artifact from /view to local disk."""
        query = urlencode(
            {
                "filename": artifact["filename"],
                "subfolder": artifact.get("subfolder", ""),
                "type": artifact.get("type", "output"),
            }
        )
        resp = self._request("GET", f"/view?{query}", timeout=180.0)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(resp.content)
        return output_path
