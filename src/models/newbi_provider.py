"""Cloud API provider adapter for api.new.bi (OpenAI-compatible image/video/LLM gateway).

All credential handling stays server-side and is never logged or echoed in errors.
Zero-cost metadata calls (``probe_models``) are strictly separated from paid
generation methods so tests and health checks never consume quota accidentally.
"""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx


DEFAULT_NEWBI_BASE_URL = "https://api.new.bi"
DEFAULT_NEWBI_IMAGE_MODEL = "muse-image"
DEFAULT_NEWBI_VIDEO_MODEL = "doubao-seedance-2-0-fast-260128"


class NewBiProviderError(RuntimeError):
    """Raised when an api.new.bi request fails or returns an invalid payload."""

    def __init__(self, message: str, *, status_code: Optional[int] = None, code: str = "newbi_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _normalize_base_url(raw: str | None) -> str:
    value = (raw or DEFAULT_NEWBI_BASE_URL).strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise NewBiProviderError("Invalid NEW_BI_BASE_URL; must be an absolute http(s) URL.", code="invalid_base_url")
    if value.endswith("/v1"):
        value = value[:-3]
    return value


def _sanitize_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            err = payload.get("error")
            if isinstance(err, dict):
                msg = str(err.get("message") or err.get("code") or "").strip()
                if msg:
                    return msg[:400]
            if isinstance(err, str) and err.strip():
                return err.strip()[:400]
            detail = payload.get("detail") or payload.get("message")
            if detail:
                return str(detail)[:400]
    except Exception:
        pass
    text = (response.text or "").strip()
    return text[:300] if text else f"HTTP {response.status_code}"


def _classify_model(model_id: str, endpoint_types: List[str]) -> List[str]:
    lower = model_id.lower()
    caps: List[str] = []
    if "openai-video" in endpoint_types or any(k in lower for k in ("seedance", "minimax-h3", "kling", "vidu", "veo", "sora", "video", "sd-2-6")):
        caps.append("video")
    if any(k in lower for k in ("image", "flux", "sdxl", "muse-image", "gpt-image", "imagen", "nano-banana")):
        caps.append("image")
    if not caps:
        caps.append("chat")
    return caps


class NewBiProvider:
    """Adapter for api.new.bi supporting OpenAI-compatible image, video, and chat routes."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 60.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self.base_url = _normalize_base_url(base_url)
        self.timeout = timeout
        self._client = client

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def _headers(self, *, json_body: bool = True) -> Dict[str, str]:
        if not self._api_key:
            raise NewBiProviderError(
                "NEW_BI_API_KEY is not configured. Set it in your environment or .env file.",
                status_code=503,
                code="newbi_not_configured",
            )
        headers = {"Authorization": f"Bearer {self._api_key}"}
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        timeout: Optional[float] = None,
        json_body: bool = True,
        **kwargs: Any,
    ) -> httpx.Response:
        url = f"{self.base_url}{path}"
        headers = self._headers(json_body=json_body)
        if "headers" in kwargs and kwargs["headers"]:
            headers.update(kwargs.pop("headers"))
        req_timeout = timeout if timeout is not None else self.timeout
        try:
            if self._client is not None:
                response = self._client.request(method, url, headers=headers, timeout=req_timeout, **kwargs)
            else:
                with httpx.Client(timeout=req_timeout, follow_redirects=True) as client:
                    response = client.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise NewBiProviderError(f"Network error contacting api.new.bi: {type(exc).__name__}", code="network_error") from exc

        if response.status_code >= 400:
            raise NewBiProviderError(
                f"api.new.bi returned HTTP {response.status_code}: {_sanitize_error_detail(response)}",
                status_code=response.status_code,
                code="http_error",
            )
        return response

    def probe_models(self) -> Dict[str, Any]:
        """Zero-cost model discovery via GET /v1/models."""
        if not self.is_configured:
            return {
                "reachable": False,
                "configured": False,
                "base_url": self.base_url,
                "models": [],
                "image_models": [],
                "video_models": [],
                "error": "NEW_BI_API_KEY is not set in server environment.",
            }
        try:
            response = self._request("GET", "/v1/models", timeout=15.0, json_body=False)
            payload = response.json()
        except NewBiProviderError as exc:
            return {
                "reachable": False,
                "configured": True,
                "base_url": self.base_url,
                "models": [],
                "image_models": [],
                "video_models": [],
                "error": str(exc),
            }
        except ValueError:
            return {
                "reachable": False,
                "configured": True,
                "base_url": self.base_url,
                "models": [],
                "image_models": [],
                "video_models": [],
                "error": "Invalid JSON returned from /v1/models.",
            }

        raw_items = payload.get("data", []) if isinstance(payload, dict) else []
        models: List[Dict[str, Any]] = []
        image_models: List[str] = []
        video_models: List[str] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("id") or "").strip()
            if not model_id:
                continue
            ep_types = [str(x) for x in (item.get("supported_endpoint_types") or [])]
            caps = _classify_model(model_id, ep_types)
            models.append({"id": model_id, "endpoint_types": ep_types, "capabilities": caps})
            if "image" in caps:
                image_models.append(model_id)
            if "video" in caps:
                video_models.append(model_id)

        models.sort(key=lambda m: m["id"])
        return {
            "reachable": True,
            "configured": True,
            "base_url": self.base_url,
            "models": models,
            "image_models": sorted(set(image_models)),
            "video_models": sorted(set(video_models)),
            "error": None,
        }

    def generate_image(
        self,
        *,
        prompt: str,
        output_path: Path,
        model: str = DEFAULT_NEWBI_IMAGE_MODEL,
        size: str = "1024x1024",
        reference_image_path: Optional[Path] = None,
        n: int = 1,
    ) -> Dict[str, Any]:
        """Generate or edit a product image via OpenAI-compatible images endpoints.

        NOTE: This call may consume api.new.bi quota. Only invoke upon explicit user action.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if reference_image_path is not None and Path(reference_image_path).is_file():
            ref_path = Path(reference_image_path)
            mime_type = mimetypes.guess_type(ref_path.name)[0] or "image/png"
            with ref_path.open("rb") as fh:
                response = self._request(
                    "POST",
                    "/v1/images/edits",
                    timeout=180.0,
                    json_body=False,
                    data={"model": model, "prompt": prompt, "size": size, "n": str(n)},
                    files={"image": (ref_path.name, fh, mime_type)},
                )
        else:
            response = self._request(
                "POST",
                "/v1/images/generations",
                timeout=180.0,
                json={
                    "model": model,
                    "prompt": prompt,
                    "size": size,
                    "n": n,
                    "response_format": "b64_json",
                },
            )

        payload = response.json()
        data_list = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data_list, list) or not data_list:
            raise NewBiProviderError("Image generation response did not contain any image data.", code="empty_image_response")

        first = data_list[0]
        if not isinstance(first, dict):
            raise NewBiProviderError("Invalid image entry in response.", code="invalid_image_response")

        if first.get("b64_json"):
            image_bytes = base64.b64decode(first["b64_json"])
        elif first.get("url"):
            img_url = str(first["url"])
            parsed = urlparse(img_url)
            if parsed.scheme not in {"http", "https"}:
                raise NewBiProviderError("Returned image URL is not http(s).", code="invalid_image_url")
            image_bytes = self._download_bytes(img_url, timeout=120.0)
        else:
            raise NewBiProviderError("Image response contained neither b64_json nor url.", code="missing_image_payload")

        output_path.write_bytes(image_bytes)
        return {
            "output_path": str(output_path),
            "model": model,
            "size": size,
            "revised_prompt": first.get("revised_prompt"),
            "bytes": len(image_bytes),
        }

    @staticmethod
    def _aspect_to_video_size(aspect_ratio: str) -> str:
        ratio = (aspect_ratio or "16:9").strip()
        if ratio == "9:16":
            return "720x1280"
        if ratio == "1:1":
            return "960x960"
        return "1280x720"

    def create_video_task(
        self,
        *,
        prompt: str,
        model: str = DEFAULT_NEWBI_VIDEO_MODEL,
        duration_sec: int = 5,
        aspect_ratio: str = "16:9",
        reference_image_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Submit an async video generation job via New API's OpenAI-compatible /v1/videos route.

        Uses ``multipart/form-data`` with ``seconds``, ``size``, and an uploaded
        ``input_reference`` file per the New API specification so image-to-video
        properly conditions on the reference product image.

        NOTE: This call may consume api.new.bi quota. Only invoke upon explicit user action.
        """
        form_data: Dict[str, str] = {
            "model": model,
            "prompt": prompt,
            "seconds": str(int(duration_sec)),
            "size": self._aspect_to_video_size(aspect_ratio),
        }
        if reference_image_path is not None and Path(reference_image_path).is_file():
            ref_path = Path(reference_image_path)
            mime_type = mimetypes.guess_type(ref_path.name)[0] or "image/png"
            with ref_path.open("rb") as fh:
                response = self._request(
                    "POST",
                    "/v1/videos",
                    timeout=60.0,
                    json_body=False,
                    data=form_data,
                    files={"input_reference": (ref_path.name, fh, mime_type)},
                )
        else:
            response = self._request(
                "POST",
                "/v1/videos",
                timeout=60.0,
                json_body=False,
                data=form_data,
            )

        payload = response.json()
        if not isinstance(payload, dict):
            raise NewBiProviderError("Video submit response was not a JSON object.", code="invalid_video_response")
        task_id = str(payload.get("id") or payload.get("task_id") or "").strip()
        if not task_id:
            raise NewBiProviderError("Video submit response did not return a task id.", code="missing_task_id")
        return {
            "task_id": task_id,
            "status": self._normalize_video_status(payload.get("status")),
            "raw": payload,
        }

    def poll_video_task(self, task_id: str) -> Dict[str, Any]:
        """Poll an async video task via GET /v1/videos/{task_id}."""
        clean_id = (task_id or "").strip()
        if not clean_id:
            raise NewBiProviderError("task_id is required.", code="missing_task_id")
        response = self._request("GET", f"/v1/videos/{clean_id}", timeout=30.0, json_body=False)
        payload = response.json()
        if not isinstance(payload, dict):
            raise NewBiProviderError("Video status response was not a JSON object.", code="invalid_video_response")
        status = self._normalize_video_status(payload.get("status"))
        output_obj = payload.get("output") if isinstance(payload.get("output"), dict) else {}
        metadata_obj = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        video_url = (
            payload.get("video_url")
            or payload.get("url")
            or output_obj.get("video_url")
            or output_obj.get("url")
            or metadata_obj.get("video_url")
            or metadata_obj.get("url")
        )
        error_msg = payload.get("error")
        if isinstance(error_msg, dict):
            error_msg = error_msg.get("message") or str(error_msg)
        return {
            "task_id": clean_id,
            "status": status,
            "progress": payload.get("progress"),
            "video_url": str(video_url) if video_url else None,
            "error": str(error_msg) if error_msg else None,
            "raw": payload,
        }

    def download_video(self, *, task_id: str, output_path: Path, video_url: Optional[str] = None) -> Dict[str, Any]:
        """Download a completed video either from its returned URL or /v1/videos/{id}/content."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if video_url:
            data = self._download_bytes(video_url, timeout=240.0)
        else:
            response = self._request("GET", f"/v1/videos/{task_id}/content", timeout=240.0, json_body=False)
            data = response.content
        if not data:
            raise NewBiProviderError("Downloaded video file was empty.", code="empty_video_payload")
        output_path.write_bytes(data)
        return {"output_path": str(output_path), "bytes": len(data)}

    def _download_bytes(self, url: str, *, timeout: float) -> bytes:
        try:
            if self._client is not None:
                response = self._client.get(url, timeout=timeout, follow_redirects=True)
            else:
                with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                    response = client.get(url)
        except httpx.HTTPError as exc:
            raise NewBiProviderError(f"Failed downloading generated asset: {type(exc).__name__}", code="download_error") from exc
        if response.status_code >= 400:
            raise NewBiProviderError(f"Asset download failed with HTTP {response.status_code}.", status_code=response.status_code)
        return response.content

    @staticmethod
    def _normalize_video_status(raw: Any) -> str:
        val = str(raw or "").strip().lower()
        if val in {"completed", "succeeded", "success", "done"}:
            return "succeeded"
        if val in {"failed", "error", "cancelled", "canceled"}:
            return "failed"
        if val in {"queued", "pending", "submitted"}:
            return "queued"
        return "running"
