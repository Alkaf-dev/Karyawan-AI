"""Provider-agnostic LLM access.

Every request is logged with token usage and an estimated cost. Costs are labelled
as estimates because provider billing is authoritative. No provider key means a
hard `ProviderNotConfiguredError` — never a fabricated completion.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import token_cipher
from app.core.errors import ExternalServiceError, ProviderBusyError, ProviderNotConfiguredError
from app.models.ai import AIModel, AIProvider, AIUsageLog

# Published list prices (USD per 1K tokens) as a *reference snapshot*. These are
# estimates used only for internal budgeting; provider invoices remain authoritative.
_REFERENCE_PRICING: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("openai", "gpt-4o"): (Decimal("0.0025"), Decimal("0.01")),
    ("openai", "gpt-4o-mini"): (Decimal("0.00015"), Decimal("0.0006")),
    ("openai", "gpt-4.1"): (Decimal("0.002"), Decimal("0.008")),
    ("openai", "gpt-4.1-mini"): (Decimal("0.0004"), Decimal("0.0016")),
    ("anthropic", "claude-sonnet-4-5"): (Decimal("0.003"), Decimal("0.015")),
    ("anthropic", "claude-3-5-haiku-latest"): (Decimal("0.0008"), Decimal("0.004")),
    ("anthropic", "claude-haiku-5-5"): (Decimal("0.0001"), Decimal("0.0005")),
    ("anthropic", "claude-sonnet-5-5"): (Decimal("0.002"), Decimal("0.01")),
    ("gemini", "gemini-2.0-flash"): (Decimal("0.0001"), Decimal("0.0004")),
    ("gemini", "gemini-1.5-pro"): (Decimal("0.00125"), Decimal("0.005")),
}


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    raw_usage: dict = field(default_factory=dict)

    def try_json(self) -> dict | list | None:
        text = self.text.strip()
        if text.startswith("```"):
            text = text.split("```", 2)[1] if text.count("```") >= 2 else text
            if text.startswith("json"):
                text = text[4:]
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end > start:
                try:
                    return json.loads(text[start : end + 1])
                except json.JSONDecodeError:
                    return None
            return None


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def reference_cost(provider: str, model: str, input_tokens: int, output_tokens: int) -> Decimal:
    key = (provider.lower(), model)
    in_rate, out_rate = _REFERENCE_PRICING.get(key, (Decimal("0"), Decimal("0")))
    cost = (Decimal(input_tokens) / Decimal(1000)) * in_rate + (
        Decimal(output_tokens) / Decimal(1000)
    ) * out_rate
    return cost.quantize(Decimal("0.000001"))


def _db_provider_key(db: Session, provider_key: str) -> str:
    provider = db.query(AIProvider).filter(AIProvider.key == provider_key).first()
    if provider and provider.api_key_encrypted:
        try:
            return token_cipher.decrypt(provider.api_key_encrypted)
        except ValueError:
            return ""
    return ""


def resolve_api_key(db: Session, provider: str) -> str:
    key = settings.provider_credentials(provider)
    if key:
        return key
    return _db_provider_key(db, provider)


def provider_is_configured(db: Session, provider: str) -> bool:
    return bool(resolve_api_key(db, provider))


def gemini_busy_error(model: str, response, now: datetime | None = None) -> ProviderBusyError:
    """A readable 'busy until' error from a Gemini 429 (quota) or 503 (overloaded) reply."""
    now = now or datetime.now(timezone.utc)
    try:
        error = response.json().get("error", {})
    except ValueError:
        error = {}
    details = error.get("details") or []
    quota_ids = [
        str(violation.get("quotaId", ""))
        for item in details
        for violation in (item.get("violations") or [])
    ]
    delay = next((str(item.get("retryDelay", "")) for item in details if item.get("retryDelay")), "")
    try:
        seconds = float(delay.rstrip("s")) if delay else None
    except ValueError:
        seconds = None
    if response.status_code == 503:
        reason, retry_at = "overloaded", now + timedelta(minutes=10)
        message = f"Gemini ({model}) sedang penuh karena banyak pemakai. Biasanya pulih dalam beberapa menit"
    elif any("PerDay" in quota_id for quota_id in quota_ids):
        # free daily quotas reset at midnight Pacific time
        pacific = ZoneInfo("America/Los_Angeles")
        local = now.astimezone(pacific)
        retry_at = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), pacific)
        reason = "daily_quota"
        message = f"Jatah harian gratis Gemini ({model}) sudah habis. Jatahnya pulih tengah malam waktu Pasifik"
    else:
        reason, retry_at = "rate_limit", now + timedelta(seconds=seconds or 60)
        message = f"Batas per menit Gemini ({model}) tercapai"
    jakarta = retry_at.astimezone(ZoneInfo("Asia/Jakarta"))
    day = "" if jakarta.date() == now.astimezone(ZoneInfo("Asia/Jakarta")).date() else " besok"
    return ProviderBusyError(
        f"{message}. Coba lagi sekitar pukul {jakarta:%H:%M} WIB{day}.",
        details={"provider": "gemini", "model": model, "reason": reason, "retry_at": retry_at.isoformat()},
    )


def _claude_generation(model: str) -> int:
    """Major version of a Claude model id (claude-haiku-5-5 -> 5, claude-3-5-haiku-latest -> 3)."""
    match = re.search(r"claude-(?:[a-z]+-)?(\d+)", model)
    return int(match.group(1)) if match else 0


class LLMService:
    def __init__(self, db: Session):
        self.db = db

    def complete(
        self,
        messages: list[dict],
        *,
        system: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        temperature: float = 0.4,
        max_tokens: int = 2000,
        json_mode: bool = False,
        business_id: uuid.UUID | None = None,
        agent_id: uuid.UUID | None = None,
        task_id: uuid.UUID | None = None,
        request_type: str = "text",
    ) -> LLMResult:
        provider = (provider or settings.default_llm_provider).lower()
        model = model or settings.default_llm_model
        api_key = resolve_api_key(self.db, provider)
        if not api_key:
            raise ProviderNotConfiguredError(
                f"AI provider '{provider}' is not configured. Add an API key in Settings / environment.",
                details={"provider": provider, "status": "awaiting_credentials"},
            )

        started = time.monotonic()
        try:
            if provider == "openai":
                result = self._openai(api_key, model, messages, system, temperature, max_tokens, json_mode)
            elif provider == "anthropic":
                result = self._anthropic(api_key, model, messages, system, temperature, max_tokens)
            elif provider in {"gemini", "google"}:
                provider = "gemini"
                result = self._gemini(api_key, model, messages, system, temperature, max_tokens, json_mode)
            else:
                raise ProviderNotConfiguredError(f"Unsupported AI provider '{provider}'")
        except (ProviderNotConfiguredError, ExternalServiceError):
            raise
        except httpx.HTTPError as exc:
            latency = int((time.monotonic() - started) * 1000)
            self._log_usage(
                business_id, agent_id, task_id, provider, model, request_type,
                0, 0, Decimal("0"), latency, "error", str(exc)[:2000],
            )
            raise ExternalServiceError(f"AI provider request failed: {exc}") from exc

        self._log_usage(
            business_id, agent_id, task_id, provider, model, request_type,
            result.input_tokens, result.output_tokens, result.cost_usd,
            result.latency_ms, "success", "",
        )
        return result

    def _openai(self, api_key, model, messages, system, temperature, max_tokens, json_mode) -> LLMResult:
        started = time.monotonic()
        payload_messages = ([{"role": "system", "content": system}] if system else []) + messages
        body: dict = {
            "model": model,
            "messages": payload_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        with httpx.Client(timeout=120) as client:
            response = client.post(
                f"{settings.openai_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=body,
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"OpenAI error {response.status_code}: {response.text[:500]}")
        data = response.json()
        text = data["choices"][0]["message"]["content"] or ""
        usage = data.get("usage", {})
        input_tokens = int(usage.get("prompt_tokens") or _estimate_tokens(str(payload_messages)))
        output_tokens = int(usage.get("completion_tokens") or _estimate_tokens(text))
        return LLMResult(
            text=text,
            provider="openai",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=reference_cost("openai", model, input_tokens, output_tokens),
            latency_ms=int((time.monotonic() - started) * 1000),
            raw_usage=usage,
        )

    def _anthropic(self, api_key, model, messages, system, temperature, max_tokens) -> LLMResult:
        started = time.monotonic()
        body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens}
        if _claude_generation(model) >= 5:
            # Claude 5.x rejects sampling parameters and thinks by default; thinking tokens count
            # against max_tokens, so keep it light and leave room for the answer.
            body["output_config"] = {"effort": "low"}
            body["max_tokens"] = max_tokens + 4000
        else:
            body["temperature"] = temperature
        if system:
            body["system"] = system
        with httpx.Client(timeout=120) as client:
            response = client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=body,
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Anthropic error {response.status_code}: {response.text[:500]}")
        data = response.json()
        if data.get("stop_reason") == "refusal":
            raise ExternalServiceError("Anthropic declined this request.")
        text = "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")
        usage = data.get("usage", {})
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        return LLMResult(
            text=text,
            provider="anthropic",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=reference_cost("anthropic", model, input_tokens, output_tokens),
            latency_ms=int((time.monotonic() - started) * 1000),
            raw_usage=usage,
        )

    def _gemini(self, api_key, model, messages, system, temperature, max_tokens, json_mode) -> LLMResult:
        started = time.monotonic()
        contents = []
        for message in messages:
            role = "model" if message.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": message.get("content", "")}]})
        # Newer Gemini models think before answering and that counts against the output limit:
        # leave room so the JSON answer is not cut off.
        thinking = bool(re.match(r"gemini-(2\.5|[3-9])", model))
        body: dict = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens + (6000 if thinking else 0)},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={api_key}"
        )
        with httpx.Client(timeout=120) as client:
            response = client.post(url, json=body)
        if response.status_code in (429, 503):
            raise gemini_busy_error(model, response)
        if response.status_code >= 400:
            raise ExternalServiceError(f"Gemini error {response.status_code}: {response.text[:500]}")
        data = response.json()
        candidates = data.get("candidates", [])
        text = ""
        if candidates:
            content = candidates[0].get("content") or {}
            text = "".join(part.get("text", "") for part in content.get("parts", []) if not part.get("thought"))
        usage = data.get("usageMetadata", {})
        input_tokens = int(usage.get("promptTokenCount") or 0)
        output_tokens = int(usage.get("candidatesTokenCount") or 0)
        return LLMResult(
            text=text,
            provider="gemini",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=reference_cost("gemini", model, input_tokens, output_tokens),
            latency_ms=int((time.monotonic() - started) * 1000),
            raw_usage=usage,
        )

    def _log_usage(
        self,
        business_id: uuid.UUID | None,
        agent_id: uuid.UUID | None,
        task_id: uuid.UUID | None,
        provider: str,
        model: str,
        request_type: str,
        input_tokens: int,
        output_tokens: int,
        cost: Decimal,
        latency_ms: int,
        status: str,
        error: str,
    ) -> None:
        self.db.add(
            AIUsageLog(
                business_id=business_id,
                agent_id=agent_id,
                task_id=task_id,
                provider=provider,
                model=model,
                request_type=request_type,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
                latency_ms=latency_ms,
                status=status,
                error=error,
                created_at=datetime.now(timezone.utc),
            )
        )
        self.db.commit()


class ModelRouter:
    """Maps task classes to provider/model policies configured by the CEO."""

    CHEAP_TASKS = {"classification", "tagging", "summarization_short"}
    STRATEGY_TASKS = {"strategy", "research", "business_plan", "executive_report"}
    CREATIVE_TASKS = {"script", "copy", "seo", "storytelling"}

    def select(self, task_type: str) -> tuple[str, str]:
        provider = settings.default_llm_provider
        if task_type in self.STRATEGY_TASKS:
            return provider, settings.strategy_llm_model
        if task_type in self.CHEAP_TASKS:
            return provider, settings.cheap_llm_model
        return provider, settings.default_llm_model

    def resolve_agent_model(self, agent_provider: str, agent_model: str, task_type: str) -> tuple[str, str]:
        if agent_provider and agent_model:
            return agent_provider, agent_model
        return self.select(task_type)


def list_db_models(db: Session) -> list[AIModel]:
    return db.query(AIModel).filter(AIModel.enabled.is_(True)).all()


def configured_providers(db: Session) -> list[dict]:
    providers = []
    for key, name in (("openai", "OpenAI"), ("anthropic", "Anthropic"), ("gemini", "Google Gemini")):
        providers.append(
            {
                "key": key,
                "name": name,
                "configured": provider_is_configured(db, key),
                "status": "operational" if provider_is_configured(db, key) else "awaiting_credentials",
            }
        )
    return providers
