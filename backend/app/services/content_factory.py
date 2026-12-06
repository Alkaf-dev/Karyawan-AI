from __future__ import annotations

import difflib
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError,
    NotFoundError,
    ProviderBusyError,
    ProviderNotConfiguredError,
    ValidationError,
)
from app.models.agent import AgentExecutionLog, AIAgent
from app.models.business import Business, BusinessBrand
from app.models.content import (
    ContentAsset,
    ContentCalendar,
    ContentCalendarItem,
    ContentIdea,
    ContentProject,
    ContentReview,
    ContentScript,
    ContentVersion,
    MediaFile,
)
from app.models.social import SocialPost
from app.services.agent_registry import resolve_agent
from app.services.ai import LLMService
from app.services.budget import BudgetService
from app.services.media import MediaService, ffmpeg_available, probe_duration_seconds
from app.services.storage import LocalStorage, get_storage

PLATFORM_LIMITS = {
    "youtube": {"title_max": 100, "description_max": 5000, "caption_max": 5000},
    "tiktok": {"title_max": 150, "caption_max": 2200},
    "instagram": {"caption_max": 2200, "requires_media": True},
    "facebook": {"caption_max": 63206},
    "x": {"caption_max": 280},
    "pinterest": {"title_max": 100, "description_max": 500, "requires_media": True},
}

BANNED_CLAIM_PATTERNS = [
    r"guaranteed (income|profit|results|earnings)",
    r"risk[- ]free (investment|profit)",
    r"get rich quick",
    r"100% (profit|guaranteed)",
    r"double your (money|income) guaranteed",
]

PLACEHOLDER_PATTERNS = [r"lorem ipsum", r"\[insert[^\]]*\]", r"\bTODO\b", r"\bTBD\b", r"as an ai language model"]

# Production notes that belong to the editor, never to the narrator.
_DIRECTION_LINE = re.compile(r"^\s*(\[(VISUAL|B-?ROLL|SFX|MUSIC|MUSIK|SCENE|ADEGAN)[^\]]*\]|#{1,6}\s)", re.IGNORECASE)
_INLINE_MARKERS = re.compile(r"\[(SOURCE NEEDED|DIPERDEBATKAN|VISUAL[^\]]*)\]", re.IGNORECASE)


def narration_text(hook: str, body: str, cta: str) -> str:
    """Spoken narration only: drop headings and [VISUAL]-style direction lines and markdown emphasis."""
    kept: list[str] = []
    for line in f"{hook}\n\n{body}\n\n{cta}".splitlines():
        if _DIRECTION_LINE.match(line):
            continue
        line = _INLINE_MARKERS.sub("", line)
        line = re.sub(r"[*_`>]+", "", line).strip()
        kept.append(line)
    text = "\n".join(kept)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


_HEADING_LINE = re.compile(r"^\s*#{1,6}\s+(.*)$")
_VISUAL_LINE = re.compile(r"^\s*\[(?:VISUAL|B-?ROLL|SCENE|ADEGAN)[^\]]*\]\s*(.*)$", re.IGNORECASE)

IMAGE_SAFETY_SUFFIX = "No text, no letters, no captions, no watermark, no logos."


def script_sections(hook: str, body: str, cta: str) -> list[dict[str, str]]:
    """Split a script into narrated sections, keeping each section's visual direction.

    The hook joins the first section and the call to action joins the last, so the
    sections' narration together is exactly what the voice-over reads.
    """
    raw: list[dict[str, Any]] = [{"title": "", "lines": [], "visual": []}]
    for line in body.splitlines():
        heading = _HEADING_LINE.match(line)
        if heading:
            raw.append({"title": re.sub(r"[*_`#]+", "", heading.group(1)).strip(), "lines": [], "visual": []})
            continue
        visual = _VISUAL_LINE.match(line)
        if visual:
            raw[-1]["visual"].append(visual.group(1).strip())
            continue
        raw[-1]["lines"].append(line)
    sections: list[dict[str, str]] = []
    pending_visual: list[str] = []
    for item in raw:
        text = narration_text("", "\n".join(item["lines"]), "")
        visual = pending_visual + item["visual"]
        if not text:  # a heading without narration lends its visual note to the next section
            pending_visual = visual
            continue
        pending_visual = []
        sections.append({"title": item["title"], "visual": " ".join(visual), "narration": text})
    hook_text = narration_text(hook, "", "")
    cta_text = narration_text("", "", cta)
    if not sections:
        sections = [{"title": "", "visual": " ".join(pending_visual), "narration": ""}]
    elif pending_visual:
        sections[-1]["visual"] = f"{sections[-1]['visual']} {' '.join(pending_visual)}".strip()
    if hook_text:
        if sections[0]["title"]:  # the hook plays over its own opening scene
            sections.insert(0, {"title": "Pembuka", "visual": "", "narration": hook_text})
        else:
            sections[0]["narration"] = f"{hook_text}\n\n{sections[0]['narration']}".strip()
    if cta_text:
        sections[-1]["narration"] = f"{sections[-1]['narration']}\n\n{cta_text}".strip()
    return [s for s in sections if s["narration"]]


def allocate_scene_seconds(sections: list[dict[str, str]], total_seconds: float, counts: list[int]) -> list[list[float]]:
    """Give each section screen time proportional to its narration length, split evenly over its images."""
    total_chars = sum(len(s["narration"]) for s in sections) or 1
    timings: list[list[float]] = []
    for section, count in zip(sections, counts):
        section_seconds = total_seconds * len(section["narration"]) / total_chars
        timings.append([section_seconds / count] * count)
    if timings:
        timings[-1][-1] += 1.0  # cover rounding so the picture never ends before the narration
    return timings


def images_for_seconds(seconds: float, seconds_per_image: float, max_images: int = 3) -> int:
    return max(1, min(max_images, round(seconds / seconds_per_image)))


class ContentFactory:
    def __init__(self, db: Session):
        self.db = db

    # ----------------------------------------------------------------- helpers
    def _require_project(self, project_id: uuid.UUID, business_id: uuid.UUID) -> ContentProject:
        project = self.db.get(ContentProject, project_id)
        if not project or project.business_id != business_id:
            raise NotFoundError("Content project not found")
        return project

    def _agent(self, business_id: uuid.UUID, role_key: str) -> AIAgent | None:
        return resolve_agent(self.db, business_id, role_key)

    def _run_llm(
        self,
        *,
        business: Business,
        role_key: str,
        system: str,
        prompt: str,
        task_type: str,
        max_tokens: int = 3000,
        provider: str | None = None,
        model: str | None = None,
    ):
        agent = self._agent(business.id, role_key)
        estimate = Decimal("0.02") if task_type not in {"strategy"} else Decimal("0.05")
        budget = BudgetService(self.db)
        budget.check_can_spend(business.id, estimate)
        llm = LLMService(self.db)
        result = llm.complete(
            [{"role": "user", "content": prompt}],
            system=system,
            provider=provider or (agent.provider if agent and agent.provider else None),
            model=model or (agent.model if agent and agent.model else None),
            json_mode=True,
            max_tokens=max_tokens,
            business_id=business.id,
            agent_id=agent.id if agent else None,
            request_type=task_type,
        )
        budget.record_ai_spend(business.id, result.cost_usd, reason=task_type)
        if agent:
            self.db.add(
                AgentExecutionLog(
                    agent_id=agent.id,
                    business_id=business.id,
                    step=task_type,
                    status="success",
                    input_summary=prompt[:2000],
                    output_summary=result.text[:4000],
                    tokens_in=result.input_tokens,
                    tokens_out=result.output_tokens,
                    cost_usd=result.cost_usd,
                    duration_ms=result.latency_ms,
                    meta={"provider": result.provider, "model": result.model},
                )
            )
            self.db.commit()
        return result, agent

    # --------------------------------------------------------------- ideation
    def generate_ideas(
        self,
        business: Business,
        *,
        project_id: uuid.UUID | None,
        topic: str,
        platform: str,
        count: int,
        objective: str = "",
    ) -> list[ContentIdea]:
        brand = self.db.scalar(select(BusinessBrand).where(BusinessBrand.business_id == business.id))
        prompt = (
            f"Business: {business.name}. Niche: {business.niche or 'unspecified'}.\n"
            f"Brand voice: {brand.tone_of_voice if brand else 'not set'}.\n"
            f"Platform: {platform}. Topic: {topic}. Objective: {objective or 'audience growth'}.\n"
            f"Generate {count} distinct content ideas tailored to the platform.\n"
            "Return JSON: {\"ideas\": [{\"title\", \"hook\", \"angle\", \"target_audience\", "
            "\"search_intent\", \"outline\" (array of 3-6 strings), \"effort_estimate\", "
            "\"strategic_objective\", \"monetization_relevance\"}]}. "
            "No fabricated trends or metrics. Ideas must be original and specific."
        )
        result, _agent = self._run_llm(
            business=business,
            role_key="content_strategist",
            system="You are an expert content strategist. Return valid JSON only.",
            prompt=prompt,
            task_type="ideation",
        )
        data = result.try_json()
        raw_ideas = []
        if isinstance(data, dict):
            raw_ideas = data.get("ideas", [])
        elif isinstance(data, list):
            raw_ideas = data
        if not raw_ideas:
            raise ProviderNotConfiguredError(
                "The content provider returned an unusable ideation payload. No ideas were created.",
                details={"status": "invalid_provider_output"},
            )
        ideas: list[ContentIdea] = []
        for item in raw_ideas[:count]:
            if not isinstance(item, dict) or not item.get("title"):
                continue
            idea = ContentIdea(
                business_id=business.id,
                project_id=project_id,
                title=str(item["title"])[:300],
                hook=str(item.get("hook") or "")[:1000],
                angle=str(item.get("angle") or "")[:2000],
                target_audience=str(item.get("target_audience") or "")[:1000],
                search_intent=str(item.get("search_intent") or "informational")[:100],
                outline=item.get("outline") or [],
                effort_estimate=str(item.get("effort_estimate") or "medium")[:40],
                strategic_objective=str(item.get("strategic_objective") or objective)[:500],
                monetization_relevance=str(item.get("monetization_relevance") or "")[:500],
                status="proposed",
            )
            self.db.add(idea)
            ideas.append(idea)
        if not ideas:
            raise ProviderNotConfiguredError("No valid ideas parsed from provider output.")
        self.db.commit()
        for idea in ideas:
            self.db.refresh(idea)
        return ideas

    # ----------------------------------------------------------------- script
    def generate_script(
        self,
        business: Business,
        project: ContentProject,
        *,
        language: str = "en",
        duration_minutes: int = 8,
        tone: str = "",
    ) -> ContentScript:
        brand = self.db.scalar(select(BusinessBrand).where(BusinessBrand.business_id == business.id))
        version = (
            self.db.scalar(
                select(func.coalesce(func.max(ContentScript.version), 0)).where(
                    ContentScript.project_id == project.id
                )
            )
            or 0
        ) + 1
        prompt = (
            f"Business: {business.name}. Project: {project.title}. Audience: {project.target_audience or 'general'}.\n"
            f"Objective: {project.objective or 'audience value'}.\n"
            f"Language: {language}. Target length: {duration_minutes} minutes. Tone: {tone or (brand.tone_of_voice if brand else 'clear, credible, engaging')}.\n"
            "Write a complete video script. Return JSON with keys: title, hook, body (markdown with sections), cta.\n"
            "The hook must be truthful. Include [SOURCE NEEDED] markers where factual claims require citation. "
            "Do not fabricate studies, numbers, quotes or news."
        )
        result, _ = self._run_llm(
            business=business,
            role_key="scriptwriter",
            system="You are a meticulous scriptwriter. Return valid JSON only.",
            prompt=prompt,
            task_type="script",
            max_tokens=6000,
        )
        data = result.try_json()
        if not isinstance(data, dict):
            raise ProviderNotConfiguredError("Script provider returned an unusable payload; no script saved.")
        body = str(data.get("body") or "")
        script = ContentScript(
            project_id=project.id,
            business_id=business.id,
            version=version,
            language=language,
            title=str(data.get("title") or project.title)[:300],
            hook=str(data.get("hook") or "")[:5000],
            body=body,
            cta=str(data.get("cta") or "")[:3000],
            word_count=len(re.findall(r"\b\w+\b", f"{data.get('hook','')} {body} {data.get('cta','')}")),
            fact_check_status="unchecked",
        )
        self.db.add(script)
        project.status = "script_ready"
        self.db.add(project)
        self.db.add(
            ContentVersion(project_id=project.id, version=version, snapshot={"script": data})
        )
        self.db.commit()
        self.db.refresh(script)
        return script

    # -------------------------------------------------------------------- seo
    def video_chapters(self, project: ContentProject) -> list[dict[str, str]]:
        """Real chapter marks from the script sections and the narration length (empty if unknown)."""
        script = self.db.scalar(
            select(ContentScript).where(ContentScript.project_id == project.id).order_by(ContentScript.version.desc())
        )
        audio = self.db.scalar(
            select(ContentAsset)
            .where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "audio")
            .order_by(ContentAsset.created_at.desc())
        )
        if not script or not audio:
            return []
        duration = float((audio.meta or {}).get("duration_seconds") or 0)
        if not duration:
            path = _local_path_from_url(get_storage(), audio.storage_url)
            duration = (probe_duration_seconds(path) if path.exists() else None) or 0
        sections = script_sections(script.hook, script.body, script.cta)
        if not duration or len(sections) < 3:
            return []
        timings = allocate_scene_seconds(sections, duration, [1] * len(sections))
        chapters, cursor = [], 0.0
        for section, (seconds,) in zip(sections, timings):
            if not chapters or seconds >= 10:  # YouTube needs chapters of at least 10 seconds
                title = re.sub(r"^\d+[.)]\s*", "", section["title"] or "Pembuka")
                chapters.append({"timestamp": f"{int(cursor // 60):02d}:{int(cursor % 60):02d}", "title": title})
            cursor += seconds
        return chapters if len(chapters) >= 3 else []

    def generate_seo(self, business: Business, project: ContentProject, keyword_notes: str = "") -> dict:
        script = self.db.scalar(
            select(ContentScript).where(ContentScript.project_id == project.id).order_by(ContentScript.version.desc())
        )
        outline = ""
        if script:
            sections = script_sections(script.hook, script.body, script.cta)
            outline = "\n".join(f"- {s['title'] or 'Pembuka'}: {s['narration'][:220]}" for s in sections)
        prompt = (
            f"Create YouTube SEO metadata for the video: {project.title}. Platform(s): {project.platforms}. "
            f"Audience: {project.target_audience or 'general'}. Keyword notes: {keyword_notes or 'none'}.\n"
            f"Script outline:\n{outline or '(no script)'}\n\n"
            "Write everything in the same language as the script outline. Titles max 90 characters, "
            "honest (no clickbait or claims the script does not make). Description: 2 short paragraphs "
            "summarising what viewers learn plus a call to subscribe; do NOT include timestamps or chapters. "
            "Tags: lowercase search phrases.\n"
            "Return JSON: {\"titles\": [5 options], \"description\": \"...\", \"tags\": [15], "
            "\"hashtags\": [3], \"thumbnail_text\": [3 options]}."
        )
        result, _ = self._run_llm(
            business=business,
            role_key="seo_specialist",
            system="You are a YouTube SEO specialist. Return valid JSON only.",
            prompt=prompt,
            task_type="seo",
        )
        data = result.try_json()
        if not isinstance(data, dict):
            raise ProviderNotConfiguredError("SEO provider returned an unusable payload.")
        chapters = self.video_chapters(project)
        data["chapters"] = chapters
        description = str(data.get("description") or "").strip()
        if chapters:
            description += "\n\n" + "\n".join(f"{c['timestamp']} {c['title']}" for c in chapters)
        hashtags = [h if str(h).startswith("#") else f"#{h}" for h in data.get("hashtags") or []]
        if hashtags:
            description += "\n\n" + " ".join(str(h).replace(" ", "") for h in hashtags[:3])
        data["youtube_description"] = description.strip()
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="seo_metadata",
            name=f"SEO metadata v{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}",
            storage_url="",
            mime_type="application/json",
            meta=data,
        )
        self.db.add(asset)
        self.db.commit()
        return data

    # ---------------------------------------------------------------- calendar
    def generate_calendar(
        self,
        business: Business,
        *,
        name: str,
        month: str,
        platform: str,
        posts_per_week: int = 3,
        topics: list[str] | None = None,
    ) -> ContentCalendar:
        prompt = (
            f"Build a {month} content calendar for {business.name} (niche: {business.niche or 'general'}) "
            f"for platform {platform} with about {posts_per_week} items per week. Topics: {topics or 'choose relevant pillars'}.\n"
            f"Return JSON: {{\"items\": [{{\"date\": \"{month}-DD\", \"title\": \"...\", \"content_type\": \"...\", "
            "\"notes\": \"...\"}}]}}. Dates must be valid for {month}. Stay truthful; no invented trends."
        )
        result, _ = self._run_llm(
            business=business,
            role_key="content_strategist",
            system="You are a content planning specialist. Return valid JSON only.",
            prompt=prompt,
            task_type="content_plan",
            max_tokens=5000,
        )
        data = result.try_json()
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ProviderNotConfiguredError("Calendar provider returned an unusable payload.")
        calendar = ContentCalendar(business_id=business.id, name=name, month=month, status="planned")
        self.db.add(calendar)
        self.db.flush()
        created = 0
        for item in data["items"]:
            if not isinstance(item, dict):
                continue
            try:
                scheduled = date.fromisoformat(str(item.get("date")))
            except ValueError:
                continue
            if scheduled.strftime("%Y-%m") != month:
                continue
            self.db.add(
                ContentCalendarItem(
                    calendar_id=calendar.id,
                    business_id=business.id,
                    platform=platform,
                    scheduled_date=scheduled,
                    title=str(item.get("title") or "Untitled")[:300],
                    notes=str(item.get("notes") or "")[:1000],
                )
            )
            created += 1
        if created == 0:
            self.db.rollback()
            raise ProviderNotConfiguredError("No valid calendar dates were produced by the provider.")
        self.db.commit()
        self.db.refresh(calendar)
        return calendar

    # -------------------------------------------------------------- fact check
    def fact_check(self, business: Business, script: ContentScript, sources: list[str]) -> ContentReview:
        if not sources:
            script.fact_check_status = "sources_required"
            self.db.add(script)
            review = ContentReview(
                project_id=script.project_id,
                business_id=business.id,
                review_type="fact_check",
                status="needs_sources",
                score=None,
                findings=["No sources supplied. Claims cannot be verified; publishing should treat claims as unverified."],
                notes="Fact checking requires owner-provided sources or a configured research retrieval provider.",
            )
            self.db.add(review)
            self.db.commit()
            self.db.refresh(review)
            return review
        agent = self._agent(business.id, "fact_checker")
        result, _ = self._run_llm(
            business=business,
            role_key="fact_checker",
            system=(
                "You are a strict fact checker. Only validate claims that are explicitly supported by the supplied "
                "sources. Return JSON: {\"verdict\":\"pass|fail|partial\", \"findings\":[...], \"score\":0-100}."
            ),
            prompt=(
                f"SOURCES:\n" + "\n".join(f"- {s}" for s in sources[:20]) + f"\n\nSCRIPT:\n{script.body[:12000]}"
            ),
            task_type="fact_check",
        )
        data = result.try_json() or {}
        verdict = str(data.get("verdict") or "partial").lower()
        if verdict not in {"pass", "fail", "partial"}:
            verdict = "partial"
        review = ContentReview(
            project_id=script.project_id,
            business_id=business.id,
            reviewer_agent_id=agent.id if agent else None,
            review_type="fact_check",
            status="passed" if verdict == "pass" else "failed",
            score=Decimal(str(data.get("score"))) if data.get("score") is not None else None,
            findings=data.get("findings") or [],
            notes=f"Verdict: {verdict}. Checked against {len(sources)} supplied source(s).",
        )
        script.fact_check_status = "verified" if verdict == "pass" else verdict
        self.db.add_all([review, script])
        self.db.commit()
        self.db.refresh(review)
        return review

    # -------------------------------------------------------------------- qa
    def run_qa(
        self,
        business: Business,
        project: ContentProject,
        review_types: list[str] | None = None,
    ) -> list[ContentReview]:
        review_types = review_types or ["quality", "duplication", "compliance", "platform_policy"]
        scripts = self.db.scalars(
            select(ContentScript)
            .where(ContentScript.project_id == project.id)
            .order_by(ContentScript.version.desc())
        ).all()
        latest = scripts[0] if scripts else None
        body = (latest.body if latest else "") or project.description
        full_text = f"{latest.hook if latest else ''} {body} {latest.cta if latest else ''}".strip()
        findings: dict[str, list[str]] = {key: [] for key in review_types}
        scores: dict[str, Decimal] = {}

        if "quality" in review_types:
            if not full_text:
                findings["quality"].append("No script or descriptive content exists for review.")
            else:
                words = len(re.findall(r"\b\w+\b", full_text))
                if words < 80:
                    findings["quality"].append(f"Content is very short ({words} words); insufficient depth for publishing.")
                for pattern in PLACEHOLDER_PATTERNS:
                    if re.search(pattern, full_text, re.IGNORECASE):
                        findings["quality"].append(f"Placeholder or meta text detected: {pattern}")
                for pattern in BANNED_CLAIM_PATTERNS:
                    if re.search(pattern, full_text, re.IGNORECASE):
                        findings["quality"].append(f"Misleading claim pattern detected: {pattern}")
                if "[SOURCE NEEDED]" in full_text:
                    findings["quality"].append("Unresolved [SOURCE NEEDED] markers remain.")
            scores["quality"] = Decimal("55") if findings["quality"] else Decimal("88")

        if "duplication" in review_types:
            others = self.db.scalars(
                select(ContentScript).where(
                    ContentScript.business_id == business.id,
                    ContentScript.project_id != project.id,
                )
            ).all()
            worst = 0.0
            for other in others:
                ratio = difflib.SequenceMatcher(None, full_text[:6000], other.body[:6000]).ratio()
                worst = max(worst, ratio)
            if worst >= 0.92:
                findings["duplication"].append(f"High similarity ({worst:.2f}) to existing content; possible duplicate.")
            scores["duplication"] = Decimal("50") if findings["duplication"] else Decimal("90")

        if "compliance" in review_types:
            if not full_text:
                findings["compliance"].append("Nothing to review.")
            synthetic_terms = ["ai-generated", "ai generated", "synthetic voice", "generated with ai"]
            if any(term in full_text.lower() for term in synthetic_terms):
                findings["compliance"].append(
                    "Synthetic media mentioned — ensure the required AI disclosure is visible on the platform."
                )
            if re.search(r"(medical|legal|financial) advice", full_text, re.IGNORECASE):
                findings["compliance"].append("Potential regulated-advice claim; add disclaimer and review platform rules.")
            scores["compliance"] = Decimal("70") if findings["compliance"] else Decimal("90")

        if "platform_policy" in review_types:
            for platform in project.platforms or []:
                limits = PLATFORM_LIMITS.get(platform)
                if not limits:
                    findings["platform_policy"].append(f"Unknown platform '{platform}'; no policy limits loaded.")
                    continue
                title = latest.title if latest else project.title
                if limits.get("title_max") and len(title) > limits["title_max"]:
                    findings["platform_policy"].append(
                        f"{platform}: title exceeds {limits['title_max']} characters."
                    )
                if limits.get("caption_max") and len(full_text) > limits["caption_max"] * 10:
                    findings["platform_policy"].append(
                        f"{platform}: script content far exceeds caption guidance ({limits['caption_max']}) — adapt before publishing."
                    )
                if limits.get("requires_media") and not (
                    self.db.scalar(
                        select(func.count(ContentAsset.id)).where(
                            ContentAsset.project_id == project.id,
                            ContentAsset.asset_type.in_(["image", "thumbnail", "video"]),
                        )
                    )
                ):
                    findings["platform_policy"].append(f"{platform}: media is required but no image/video asset exists.")
            scores["platform_policy"] = Decimal("60") if findings["platform_policy"] else Decimal("92")

        agent = self._agent(business.id, "content_quality_reviewer")
        reviews: list[ContentReview] = []
        for review_type in review_types:
            status = "failed" if findings[review_type] else "passed"
            review = ContentReview(
                project_id=project.id,
                business_id=business.id,
                reviewer_agent_id=agent.id if agent else None,
                review_type=review_type,
                status=status,
                score=scores.get(review_type),
                findings=findings[review_type],
                notes="Deterministic QA gate (no fabricated judgments).",
            )
            self.db.add(review)
            reviews.append(review)

        project.status = "qa_failed" if any(r.status == "failed" for r in reviews) else "qa_passed"
        self.db.add(project)
        if agent:
            self.db.add(
                AgentExecutionLog(
                    agent_id=agent.id,
                    business_id=business.id,
                    step="qa_review",
                    status="success",
                    input_summary=f"QA {project.title}",
                    output_summary="; ".join(
                        f"{r.review_type}:{r.status}" for r in reviews
                    )[:4000],
                    meta={"reviews": len(reviews)},
                )
            )
        self.db.commit()
        for review in reviews:
            self.db.refresh(review)
        return reviews

    def assert_publishable(self, project: ContentProject, platform: str) -> None:
        latest_by_type: dict[str, ContentReview] = {}
        reviews = self.db.scalars(
            select(ContentReview)
            .where(ContentReview.project_id == project.id)
            .order_by(ContentReview.created_at.asc())
        ).all()
        for review in reviews:
            latest_by_type[review.review_type] = review
        blockers = [
            f"{rtype}: {review.status} {review.findings or ''}".strip()
            for rtype, review in latest_by_type.items()
            if review.status not in {"passed"}
        ]
        if not latest_by_type:
            blockers.append("No QA reviews exist. Run QA before publishing.")
        if "quality" not in latest_by_type:
            blockers.append("Quality review is required.")
        if "platform_policy" not in latest_by_type:
            blockers.append("Platform policy review is required.")
        if blockers:
            raise ValidationError(
                "Content QA gate blocked publishing.",
                details={"blockers": blockers, "status": "qa_blocked"},
            )

    # ----------------------------------------------------------- media helpers
    def generate_thumbnail(
        self,
        business: Business,
        project: ContentProject,
        prompt: str | None = None,
        title_text: str | None = None,
    ) -> ContentAsset:
        media = MediaService(self.db)
        used_prompt = prompt or (
            f"Dramatic, high-clarity YouTube thumbnail illustration for a video titled '{project.title}'. "
            "One bold focal subject in the upper half, strong contrast and rim lighting, cinematic colors, "
            "the lower third kept simple and darker. Truthful, no misleading clickbait. "
            f"Audience: {project.target_audience or 'general'}."
        )
        url, path = media.generate_image(
            f"{used_prompt} {IMAGE_SAFETY_SUFFIX}",
            business_id=business.id,
            aspect_ratio="16:9",
            filename_prefix="thumbnail-base",
        )
        base_url = url
        overlay = (title_text if title_text is not None else project.title.split(":")[0]).strip()
        if overlay:
            composed = media.compose_thumbnail(path, overlay)
            if composed != path:
                url, path = self.storage_save(composed, "thumbnail.png")
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="thumbnail",
            name=f"Thumbnail for {project.title}"[:300],
            storage_url=url,
            mime_type="image/png",
            meta={
                "prompt": used_prompt,
                "provider": "openai",
                "model": "image",
                "license": "generated",
                "base_image": base_url,
                "title_text": overlay,
                "ai_generated": True,
            },
        )
        self.db.add(asset)
        self.db.add(
            MediaFile(
                business_id=business.id,
                project_id=project.id,
                filename=path.name,
                path=str(path),
                mime_type="image/png",
                size_bytes=path.stat().st_size,
                source="generated",
                license_note="Generated by configured provider; commercial use subject to provider terms.",
            )
        )
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def generate_voiceover(
        self, business: Business, project: ContentProject, text: str | None = None
    ) -> ContentAsset:
        if not text:
            script = self.db.scalar(
                select(ContentScript)
                .where(ContentScript.project_id == project.id)
                .order_by(ContentScript.version.desc())
            )
            if not script:
                raise ValidationError("No script exists. Generate a script before voice-over.")
            text = narration_text(script.hook, script.body, script.cta)
        media = MediaService(self.db)
        url, path = media.synthesize_speech(text, business_id=business.id, filename_prefix="narration")
        duration = probe_duration_seconds(path)
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="audio",
            name=f"Narration for {project.title}"[:300],
            storage_url=url,
            mime_type="audio/mpeg",
            meta={
                "duration_seconds": duration,
                "duration_source": "ffprobe" if duration else "unavailable",
                "provider": "openai",
            },
        )
        self.db.add(asset)
        self.db.add(
            MediaFile(
                business_id=business.id,
                project_id=project.id,
                filename=path.name,
                path=str(path),
                mime_type="audio/mpeg",
                size_bytes=path.stat().st_size,
                source="generated",
                license_note="Generated narration.",
            )
        )
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def storage_save(self, source, filename: str, subdir: str = "images"):
        """Move a temporary file into media storage and return (url, path)."""
        data = source.read_bytes()
        try:
            source.unlink(missing_ok=True)
        except OSError:
            pass
        return get_storage().save_bytes(data, filename, subdir=subdir)

    def render_video(self, business: Business, project: ContentProject, aspect_ratio: str = "16:9") -> ContentAsset:
        """Render the narrated video: one AI illustration per scene when a script exists, else a single still."""
        has_script = self.db.scalar(select(ContentScript.id).where(ContentScript.project_id == project.id).limit(1))
        if has_script:
            return self.render_story_video(business, project, aspect_ratio=aspect_ratio)
        return self.render_still_video(business, project, aspect_ratio)

    def plan_scene_prompts(
        self,
        business: Business,
        project: ContentProject,
        sections: list[dict[str, str]],
        counts: list[int],
        *,
        anime: bool = False,
        motions: int = 0,
        strict: bool = False,
    ) -> dict[str, Any]:
        """Ask the graphic designer for one concrete English image prompt per scene (cheap model, one call).

        `anime`: the pictures are drawn by a local anime model (Animagine XL), which reads Danbooru-style
        tags. `motions`: also pick that many scenes to animate, with what moves in each.
        """
        listing = "\n\n".join(
            f"SECTION {index} — {section['title'] or 'Intro'} — needs {count} image(s)\n"
            f"Editor's visual note: {section['visual'] or '(none)'}\n"
            f"Narration excerpt: {section['narration'][:600]}"
            for index, (section, count) in enumerate(zip(sections, counts))
        )
        prompt = (
            f"Video title: {project.title}\nChannel niche: {business.niche or 'general'}\n"
            f"Audience: {project.target_audience or 'general'}\n\n{listing}\n\n"
            "Write image-generation prompts in English for these scenes. Rules: each prompt shows ONE concrete "
            "moment that matches what the narrator says at that point (not a sequence); historically plausible "
            "setting, clothing, architecture and landscape for the place and era; people are anonymous "
            "illustrative figures, never photo-real portraits of real people; no gore; maps must be stylized "
            "and have no labels; never ask for text, letters, captions or logos. Keep one consistent art style "
            "for the whole video. Also write a thumbnail prompt: one dramatic focal subject, upper half, simple "
            "darker lower third.\n"
            + (
                "The pictures are drawn by an ANIME illustration model that reads Danbooru-style tags: write every "
                "scene prompt as comma-separated English tags (at most 35), starting with the subject count "
                "(1boy, 2girls, multiple boys, no humans), then appearance, clothing, action, setting, era "
                "details, lighting and camera angle, e.g. '1boy, javanese warrior, gold armlet, batik sarong, "
                "raising spear, palace gate, sunset, low angle'. Name local architecture and dress concretely (for "
                "Java: 'candi, red brick split gate, meru tiered roof, joglo pavilion, kemben, blangkon'), because "
                "the model otherwise draws Chinese or Japanese buildings. The style must be anime tags too "
                "(e.g. 'anime screencap, cel shading, detailed background'). Prefer scenes whose drama does not "
                "rest on small objects or hands.\n"
                if anime
                else ""
            )
            + (
                f"Pick the {motions} most dramatic or atmospheric scenes to animate as 5-second clips (spread "
                "across the video, the first scene included) and for each describe in one plain English sentence "
                "what moves: the character's action, wind, smoke or water, and one slow camera move.\n"
                if motions
                else ""
            )
            + 'Return JSON: {"style": "...", "thumbnail": "...", '
            '"sections": [{"section": 0, "prompts": ["...", "..."]}]'
            + (', "motions": [{"section": 0, "index": 0, "motion": "..."}]' if motions else "")
            + "} with exactly the requested number of prompts per section."
        )
        fallback_style = (
            "anime screencap, cel shading, vibrant colors, detailed background"
            if anime
            else "detailed painterly digital illustration, cinematic lighting, muted earthy palette"
        )
        plan: dict[str, Any] = {"style": fallback_style, "thumbnail": None, "prompts": [], "motions": []}
        parsed: dict | None = None
        # The configured planner (e.g. Gemini's free tier) only: no silent switch to a paid model.
        # When it is busy or out of quota, `strict` callers get an error saying until when.
        busy: ProviderBusyError | None = None
        for planner in self._visual_planners():
            try:
                result, _ = self._run_llm(
                    business=business,
                    role_key="graphic_designer",
                    system="You are the art director of a faceless documentary YouTube channel. Reply with JSON only.",
                    prompt=prompt,
                    task_type="visual_planning",
                    max_tokens=3000,
                    **planner,
                )
                data = result.try_json()
                parsed = data if isinstance(data, dict) and data.get("sections") else None
                busy = None
                break
            except ProviderBusyError as exc:  # full or out of quota: try the next free backup
                busy = busy or exc
                parsed = None
            except (ProviderNotConfiguredError, AppError):
                parsed = None
                busy = None
                break
        if busy is not None and strict:
            raise busy  # every model was busy: the main model's message says until when
        if strict and not parsed:
            raise ValidationError("The image prompts could not be written (unreadable reply). Try again.")
        by_section: dict[int, list[str]] = {}
        if parsed:
            plan["style"] = str(parsed.get("style") or fallback_style)[:400]
            plan["thumbnail"] = str(parsed["thumbnail"])[:1500] if parsed.get("thumbnail") else None
            for entry in parsed.get("sections") or []:
                if isinstance(entry, dict) and isinstance(entry.get("prompts"), list):
                    try:
                        by_section[int(entry.get("section"))] = [str(p)[:1200] for p in entry["prompts"] if p]
                    except (TypeError, ValueError):
                        continue
        for index, (section, count) in enumerate(zip(sections, counts)):
            prompts = by_section.get(index, [])[:count]
            while len(prompts) < count:  # fall back to the editor's own note for missing prompts
                base = section["visual"] or section["title"] or project.title
                prompts.append(f"Scene for a documentary about {project.title}: {base} (part {len(prompts) + 1})")
            plan["prompts"].append(prompts)
        if motions:
            plan["motions"] = self._pick_motions(parsed, counts, motions)
        return plan

    def _visual_planner(self) -> dict[str, str]:
        """The configured model for image prompts, when its provider has a key (else the agent's own)."""
        from app.core.config import settings
        from app.services.ai import provider_is_configured

        provider = settings.visual_planning_provider.strip().lower()
        if provider and settings.visual_planning_model and provider_is_configured(self.db, provider):
            return {"provider": provider, "model": settings.visual_planning_model}
        return {}

    def _visual_planners(self) -> list[dict[str, str]]:
        """The planner, then its same-provider backups (VISUAL_PLANNING_FALLBACK_MODELS) for busy spells."""
        from app.core.config import settings

        main = self._visual_planner()
        if not main:
            return [main]
        planners = [main]
        for model in settings.visual_planning_fallback_models.split(","):
            model = model.strip()
            if model and all(model != p["model"] for p in planners):
                planners.append({"provider": main["provider"], "model": model})
        return planners

    @staticmethod
    def _pick_motions(parsed: dict | None, counts: list[int], wanted: int) -> list[tuple[int, int, str]]:
        """Scenes to animate as (section, index, motion): the planner's picks, topped up evenly."""
        picked: list[tuple[int, int, str]] = []
        seen: set[tuple[int, int]] = set()
        for entry in (parsed or {}).get("motions") or []:
            if not isinstance(entry, dict):
                continue
            try:
                section, index = int(entry.get("section")), int(entry.get("index") or 0)
            except (TypeError, ValueError):
                continue
            motion = str(entry.get("motion") or "").strip()[:600]
            if 0 <= section < len(counts) and 0 <= index < counts[section] and (section, index) not in seen and motion:
                picked.append((section, index, motion))
                seen.add((section, index))
        scenes = [(i, j) for i, count in enumerate(counts) for j in range(count)]
        wanted = min(wanted, len(scenes))
        if len(picked) < wanted:
            step = len(scenes) / wanted
            for n in range(wanted):
                spot = scenes[int(n * step)]
                if len(picked) >= wanted:
                    break
                if spot not in seen:
                    picked.append((*spot, "subtle natural movement, cloth and hair sway in the wind, slow camera push in"))
                    seen.add(spot)
        return picked[:wanted]

    def render_story_video(
        self,
        business: Business,
        project: ContentProject,
        aspect_ratio: str = "16:9",
        seconds_per_image: float = 35.0,
        with_thumbnail: bool = True,
    ) -> ContentAsset:
        """Illustrate every script section with AI images and assemble them over the narration.

        Pictures and clips the owner's computer already drew (local render) are used first; scenes
        still without a picture get one from the image provider.
        """
        layout = self.scene_layout(project, seconds_per_image)
        script, audio_path, duration = layout["script"], layout["audio_path"], layout["duration"]
        sections, counts, keys = layout["sections"], layout["counts"], layout["keys"]
        storage = get_storage()
        existing = self._scene_assets(project, "image")
        clips = self._scene_assets(project, "clip")
        missing = sum(1 for row in keys for key in row if key not in existing)
        needs_thumbnail = with_thumbnail and not self.db.scalar(
            select(ContentAsset.id).where(
                ContentAsset.project_id == project.id, ContentAsset.asset_type == "thumbnail"
            ).limit(1)
        )
        return self._render_story(
            business, project, aspect_ratio, script, audio_path, duration, sections, counts, keys,
            existing, clips, missing, bool(needs_thumbnail), storage,
        )

    def scene_layout(self, project: ContentProject, seconds_per_image: float = 35.0) -> dict[str, Any]:
        """The script's scenes: sections, pictures per section, stable scene keys and the narration."""
        script = self.db.scalar(
            select(ContentScript).where(ContentScript.project_id == project.id).order_by(ContentScript.version.desc())
        )
        audio_asset = self.db.scalar(
            select(ContentAsset)
            .where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "audio")
            .order_by(ContentAsset.created_at.desc())
        )
        if not script or not audio_asset:
            raise ValidationError("A story video needs a script and a narration (voice-over) for this project.")
        if not ffmpeg_available():
            from app.core.errors import MediaToolNotConfiguredError

            raise MediaToolNotConfiguredError(
                "FFmpeg is not installed. Video assembly is unavailable on this host.",
                details={"status": "media_tool_missing"},
            )
        storage = get_storage()
        audio_path = _local_path_from_url(storage, audio_asset.storage_url)
        if not audio_path.exists():
            raise ValidationError("The narration file is missing from local storage.")
        duration = probe_duration_seconds(audio_path) or float(audio_asset.meta.get("duration_seconds") or 0)
        if not duration:
            raise ValidationError("Could not read the narration length; FFprobe is required.")

        sections = script_sections(script.hook, script.body, script.cta)
        total_chars = sum(len(s["narration"]) for s in sections) or 1
        counts = [
            images_for_seconds(duration * len(s["narration"]) / total_chars, seconds_per_image) for s in sections
        ]
        keys = [[f"{script.id}:{i}:{j}" for j in range(count)] for i, count in enumerate(counts)]
        return {
            "script": script, "audio_path": audio_path, "duration": duration,
            "sections": sections, "counts": counts, "keys": keys,
        }

    def _scene_assets(self, project: ContentProject, asset_type: str) -> dict[str, ContentAsset]:
        """Scene pictures (or clips) on disk by scene key; ones drawn locally win over provider ones."""
        storage = get_storage()
        found: dict[str, ContentAsset] = {}
        rows = self.db.scalars(
            select(ContentAsset)
            .where(ContentAsset.project_id == project.id, ContentAsset.asset_type == asset_type)
            .order_by(ContentAsset.created_at)
        )
        for asset in rows:
            meta = asset.meta or {}
            key = meta.get("scene_key")
            if not key or not _local_path_from_url(storage, asset.storage_url).exists():
                continue
            if key in found and (found[key].meta or {}).get("local_render") and not meta.get("local_render"):
                continue
            found[key] = asset
        return found

    def _render_story(
        self,
        business: Business,
        project: ContentProject,
        aspect_ratio: str,
        script: ContentScript,
        audio_path,
        duration: float,
        sections: list[dict[str, str]],
        counts: list[int],
        keys: list[list[str]],
        existing: dict[str, ContentAsset],
        clips: dict[str, ContentAsset],
        missing: int,
        needs_thumbnail: bool,
        storage,
    ) -> ContentAsset:
        from app.core.config import settings
        from app.services.media import image_cost

        per_image = image_cost(settings.image_model, settings.image_quality)
        estimate = per_image * (missing + (1 if needs_thumbnail else 0)) + Decimal("0.01")
        budget = BudgetService(self.db)
        budget.check_can_spend(business.id, estimate)  # fail before any spend if the whole video is unaffordable
        before = budget.get_budget(business.id)
        spent_before = before.ai_spent if before else Decimal("0")

        plan = (
            self.plan_scene_prompts(business, project, sections, counts)
            if missing or needs_thumbnail
            else {"style": "", "thumbnail": None, "prompts": [[""] * c for c in counts]}
        )
        media = MediaService(self.db)
        size = {"9:16": "9:16", "1:1": "1:1"}.get(aspect_ratio, "16:9")
        scene_paths: list[list] = []
        for i, row in enumerate(keys):
            paths = []
            for j, key in enumerate(row):
                if key in existing:
                    paths.append(_local_path_from_url(storage, existing[key].storage_url))
                    continue
                scene_prompt = f"{plan['prompts'][i][j]} Style: {plan['style']}. {IMAGE_SAFETY_SUFFIX}"
                url, path = media.generate_image(
                    scene_prompt, business_id=business.id, aspect_ratio=size, filename_prefix=f"scene-{i:02d}-{j}"
                )
                self.db.add(
                    ContentAsset(
                        project_id=project.id,
                        business_id=business.id,
                        asset_type="image",
                        name=f"Scene {i + 1}.{j + 1}: {sections[i]['title'] or 'Intro'}"[:300],
                        storage_url=url,
                        mime_type="image/png",
                        meta={"scene_key": key, "prompt": scene_prompt, "license": "generated", "ai_generated": True},
                    )
                )
                self.db.add(
                    MediaFile(
                        business_id=business.id,
                        project_id=project.id,
                        filename=path.name,
                        path=str(path),
                        mime_type="image/png",
                        size_bytes=path.stat().st_size,
                        source="generated",
                        license_note="Generated by configured provider; commercial use subject to provider terms.",
                    )
                )
                self.db.commit()  # keep each paid image even if a later step fails
                paths.append(path)
            scene_paths.append(paths)

        if needs_thumbnail:
            self.generate_thumbnail(
                business,
                project,
                f"{plan['thumbnail']} Style: {plan['style']}." if plan.get("thumbnail") else None,
            )

        timings = allocate_scene_seconds(sections, duration, counts)
        clip_paths = {key: _local_path_from_url(storage, asset.storage_url) for key, asset in clips.items()}
        scenes = [
            (path, seconds, clip_paths.get(key))
            for paths, row, key_row in zip(scene_paths, timings, keys)
            for path, seconds, key in zip(paths, row, key_row)
        ]
        render_path = media.render_slideshow(scenes, audio_path, aspect_ratio=aspect_ratio)
        url, path = media.persist_render(render_path)
        current = budget.get_budget(business.id)
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="video",
            name=f"Video: {project.title}"[:300],
            storage_url=url,
            mime_type="video/mp4",
            meta={
                "aspect_ratio": aspect_ratio,
                "duration_seconds": duration,
                "duration_source": "ffprobe",
                "scenes": len(scenes),
                "new_images": missing,
                "animated_scenes": sum(1 for scene in scenes if scene[2]),
                "local_pictures": sum(1 for asset in existing.values() if (asset.meta or {}).get("local_render")),
                "style": plan.get("style"),
                "ai_spend_usd": str((current.ai_spent if current else Decimal("0")) - spent_before),
                "ai_generated_visuals": True,
            },
        )
        self.db.add(asset)
        self.db.add(
            MediaFile(
                business_id=business.id,
                project_id=project.id,
                filename=path.name,
                path=str(path),
                mime_type="video/mp4",
                size_bytes=path.stat().st_size,
                source="generated",
                license_note="AI-generated illustrations and narration assembled with FFmpeg.",
            )
        )
        project.status = "media_ready"
        self.db.add(project)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def render_still_video(self, business: Business, project: ContentProject, aspect_ratio: str = "16:9") -> ContentAsset:
        image_asset = self.db.scalar(
            select(ContentAsset)
            .where(
                ContentAsset.project_id == project.id,
                ContentAsset.asset_type.in_(["thumbnail", "image"]),
            )
            .order_by(ContentAsset.created_at.desc())
        )
        audio_asset = self.db.scalar(
            select(ContentAsset)
            .where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "audio")
            .order_by(ContentAsset.created_at.desc())
        )
        if not image_asset or not audio_asset:
            raise ValidationError(
                "Video rendering requires an image asset and a narration asset for this project."
            )
        if not ffmpeg_available():
            from app.core.errors import MediaToolNotConfiguredError

            raise MediaToolNotConfiguredError(
                "FFmpeg is not installed. Video assembly is unavailable on this host.",
                details={"status": "media_tool_missing"},
            )
        storage = get_storage()
        image_path = _local_path_from_url(storage, image_asset.storage_url)
        audio_path = _local_path_from_url(storage, audio_asset.storage_url)
        if not image_path.exists() or not audio_path.exists():
            raise ValidationError("Stored media files are missing from local storage.")
        duration = probe_duration_seconds(audio_path)
        subtitle_asset = None
        if duration:
            script = self.db.scalar(
                select(ContentScript)
                .where(ContentScript.project_id == project.id)
                .order_by(ContentScript.version.desc())
            )
            if script:
                srt_path = storage.root / "subtitles" / f"{project.id}-{uuid.uuid4().hex[:6]}.srt"
                MediaService.build_srt(
                    f"{script.hook} {script.body} {script.cta}", duration, srt_path
                )
                subtitle_asset = ContentAsset(
                    project_id=project.id,
                    business_id=business.id,
                    asset_type="subtitle",
                    name="Generated subtitles (estimated linear timing)",
                    storage_url=f"/media/subtitles/{srt_path.name}",
                    mime_type="application/x-subrip",
                    meta={"timing": "estimated_linear_from_ffprobe_duration", "duration_seconds": duration},
                )
                self.db.add(subtitle_asset)
        media = MediaService(self.db)
        render_path = media.assemble_video(
            image_path=image_path,
            audio_path=audio_path,
            aspect_ratio=aspect_ratio,
            subtitle_path=_local_path_from_url(storage, subtitle_asset.storage_url) if subtitle_asset else None,
        )
        url, path = media.persist_render(render_path)
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="video",
            name=f"Render for {project.title}"[:300],
            storage_url=url,
            mime_type="video/mp4",
            meta={
                "aspect_ratio": aspect_ratio,
                "duration_seconds": duration,
                "duration_source": "ffprobe" if duration else "unavailable",
                "subtitles": subtitle_asset.storage_url if subtitle_asset else None,
            },
        )
        self.db.add(asset)
        self.db.add(
            MediaFile(
                business_id=business.id,
                project_id=project.id,
                filename=path.name,
                path=str(path),
                mime_type="video/mp4",
                size_bytes=path.stat().st_size,
                source="generated",
                license_note="Assembled from project assets with FFmpeg.",
            )
        )
        project.status = "media_ready"
        self.db.add(project)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    # ---------------------------------------------------------------- repurpose
    def repurpose(self, business: Business, project: ContentProject, platforms: list[str]) -> list[SocialPost]:
        return [post for _, post in self.repurpose_by_platform(business, project, platforms)]

    def repurpose_by_platform(
        self, business: Business, project: ContentProject, platforms: list[str]
    ) -> list[tuple[str, SocialPost]]:
        script = self.db.scalar(
            select(ContentScript)
            .where(ContentScript.project_id == project.id)
            .order_by(ContentScript.version.desc())
        )
        if not script:
            raise ValidationError("Generate a script before repurposing content.")
        prompt = (
            f"Adapt this master script for platforms {platforms}. Each version must be native to its platform, "
            "not a blind copy. Return JSON: {\"variants\": [{\"platform\", \"caption\" (platform-appropriate), "
            "\"hashtags\" (array), \"hook\", \"format_notes\", \"disclosure\"}]}.\n"
            f"MASTER SCRIPT:\n{script.body[:9000]}"
        )
        result, _ = self._run_llm(
            business=business,
            role_key="copywriter",
            system="You are a platform-native copywriter. Return valid JSON only. No misleading claims.",
            prompt=prompt,
            task_type="copy",
            max_tokens=4000,
        )
        data = result.try_json() or {}
        variants = data.get("variants") if isinstance(data, dict) else None
        if not isinstance(variants, list):
            raise ProviderNotConfiguredError("Repurposing provider returned an unusable payload.")
        created: list[tuple[str, SocialPost]] = []
        seen: set[str] = set()
        for variant in variants:
            if not isinstance(variant, dict):
                continue
            platform = str(variant.get("platform") or "").lower()
            if platform not in platforms or platform in seen:
                continue
            post = SocialPost(
                business_id=business.id,
                content_project_id=project.id,
                title=project.title,
                caption=str(variant.get("caption") or "")[:10000],
                hashtags=variant.get("hashtags") or [],
                status="draft",
            )
            self.db.add(post)
            created.append((platform, post))
            seen.add(platform)
        self.db.commit()
        for _, post in created:
            self.db.refresh(post)
        return created


def _local_path_from_url(storage: LocalStorage, url: str):
    from pathlib import Path

    if url.startswith("/media/"):
        return storage.root / Path(url[len("/media/") :])
    return storage.root / Path(url).name


def get_content_factory(db: Session) -> ContentFactory:
    return ContentFactory(db)
