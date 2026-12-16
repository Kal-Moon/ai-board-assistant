"""HTTP client for calling the FastAPI board backend from MCP tools."""

import os
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

DEFAULT_BOARD_API_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_SECONDS = 10.0


class BoardApiError(RuntimeError):
    """Base error raised when a FastAPI board API call fails."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class BoardApiConnectionError(BoardApiError):
    """Raised when the FastAPI backend cannot be reached or times out."""


class BoardApiNotFoundError(BoardApiError):
    """Raised when the requested board resource does not exist (HTTP 404)."""


class BoardApiValidationError(BoardApiError):
    """Raised when the FastAPI backend rejects invalid input (HTTP 400/422)."""


class BoardApiServerError(BoardApiError):
    """Raised when the FastAPI backend returns a 5xx or unexpected error."""


def get_board_api_base_url() -> str:
    raw = os.getenv("BOARD_API_BASE_URL", "").strip()
    base_url = raw or DEFAULT_BOARD_API_BASE_URL
    return base_url.rstrip("/")


def _extract_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        text = response.text.strip()
        return text or f"HTTP {response.status_code}"

    if isinstance(payload, dict) and "detail" in payload:
        detail = payload["detail"]
        if isinstance(detail, str):
            return detail
        return str(detail)
    return f"HTTP {response.status_code}"


class BoardApiClient:
    """Thin HTTP client wrapping the FastAPI board endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or get_board_api_base_url()).rstrip("/")
        self.timeout = timeout
        self.transport = transport

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> Any:
        try:
            with httpx.Client(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=self.transport,
            ) as client:
                response = client.request(method, path, json=json)
        except httpx.TimeoutException as exc:
            raise BoardApiConnectionError(
                f"게시판 API 서버({self.base_url}) 응답 시간이 초과되었습니다."
            ) from exc
        except httpx.RequestError as exc:
            raise BoardApiConnectionError(
                f"게시판 API 서버({self.base_url})에 연결할 수 없습니다. "
                "FastAPI 서버가 실행 중인지 확인해 주세요."
            ) from exc

        if response.status_code == 404:
            detail = _extract_error_detail(response)
            raise BoardApiNotFoundError(detail, status_code=404)

        if response.status_code in (400, 422):
            detail = _extract_error_detail(response)
            raise BoardApiValidationError(
                f"게시판 API 입력 검증 오류: {detail}",
                status_code=response.status_code,
            )

        if response.status_code >= 500:
            detail = _extract_error_detail(response)
            raise BoardApiServerError(
                f"게시판 API 서버 오류({response.status_code}): {detail}",
                status_code=response.status_code,
            )

        if response.status_code >= 400:
            detail = _extract_error_detail(response)
            raise BoardApiError(
                f"게시판 API 요청 실패({response.status_code}): {detail}",
                status_code=response.status_code,
            )

        try:
            return response.json()
        except ValueError as exc:
            raise BoardApiServerError(
                "게시판 API 응답을 JSON으로 파싱할 수 없습니다.",
                status_code=response.status_code,
            ) from exc

    def list_posts(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/api/posts")
        if not isinstance(data, list):
            raise BoardApiServerError("게시글 목록 응답 형식이 올바르지 않습니다.")
        return data

    def get_post(self, post_id: int) -> dict[str, Any]:
        data = self._request("GET", f"/api/posts/{post_id}")
        if not isinstance(data, dict):
            raise BoardApiServerError("게시글 상세 응답 형식이 올바르지 않습니다.")
        return data

    def ask_rag(
        self,
        *,
        question: str,
        top_k: int = 3,
        mode: str = "hybrid",
    ) -> dict[str, Any]:
        data = self._request(
            "POST",
            "/api/rag/ask",
            json={"question": question, "top_k": top_k, "mode": mode},
        )
        if not isinstance(data, dict):
            raise BoardApiServerError("RAG 응답 형식이 올바르지 않습니다.")
        return data

    def search_posts(
        self,
        *,
        query: str = "",
        top_k: int = 5,
        mode: str = "hybrid",
        tag: str | None = None,
        days: int | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "query": query,
            "top_k": top_k,
            "mode": mode,
        }
        if tag is not None:
            payload["tag"] = tag
        if days is not None:
            payload["days"] = days
        data = self._request("POST", "/api/posts/search", json=payload)
        if not isinstance(data, dict):
            raise BoardApiServerError("게시글 검색 응답 형식이 올바르지 않습니다.")
        return data

