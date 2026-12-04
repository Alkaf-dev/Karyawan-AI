from __future__ import annotations

import httpx

from app.core.config import settings
from app.core.errors import ExternalServiceError


class WebSearchClient:
    """Authorized web search retrieval. Returns [] when not configured; callers
    must then label external facts as unverified assumptions."""

    def __init__(self) -> None:
        self.provider = settings.web_search_provider.lower().strip()
        self.api_key = settings.web_search_api_key.strip()

    @property
    def configured(self) -> bool:
        return bool(self.provider and self.api_key and self.provider in {"tavily", "serper"})

    def search(self, query: str, max_results: int = 5) -> list[dict]:
        if not self.configured:
            return []
        try:
            if self.provider == "tavily":
                return self._tavily(query, max_results)
            return self._serper(query, max_results)
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Web search failed: {exc}") from exc

    def _tavily(self, query: str, max_results: int) -> list[dict]:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": self.api_key,
                    "query": query,
                    "max_results": max_results,
                    "search_depth": "advanced",
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Tavily error {response.status_code}: {response.text[:300]}")
        data = response.json()
        return [
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "snippet": item.get("content", "")[:500],
                "provider": "tavily",
            }
            for item in data.get("results", [])
        ]

    def _serper(self, query: str, max_results: int) -> list[dict]:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
                json={"q": query, "num": max_results},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Serper error {response.status_code}: {response.text[:300]}")
        data = response.json()
        return [
            {
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", "")[:500],
                "provider": "serper",
            }
            for item in data.get("organic", [])[:max_results]
        ]
