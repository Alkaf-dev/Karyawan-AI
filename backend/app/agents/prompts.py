from __future__ import annotations

from app.models.agent import AIAgent
from app.models.business import Business, BusinessBrand

STRUCTURED_RULES = """
Return ONLY valid JSON matching this shape:
{
  "summary": "concise result summary",
  "deliverable": "the main work product in markdown",
  "key_points": ["..."],
  "recommendations": ["actionable next steps"],
  "assumptions": ["every unverified assumption explicitly listed"],
  "sources": [{"title": "...", "url": "..."}],
  "confidence": "low|medium|high"
}
Rules:
- NEVER invent analytics, audience numbers, revenue, conversions, partner offers or API results.
- If data is unavailable, say so in assumptions; do not estimate silently.
- Do not claim to have performed external actions you cannot perform.
- Output must be original, specific and useful to the stated audience.
"""

TASK_INSTRUCTIONS = {
    "strategy": "Produce a pragmatic business strategy: positioning, target segment, content pillars, 30/60/90-day roadmap, monetization hypotheses to validate.",
    "business_plan": "Produce a business plan: concept, audience, differentiation, operating plan, budget implications and validation experiments.",
    "market_research": "Produce market research: demand signals, segments, gaps, risks. Cite only provided sources; list unavailable data as assumptions.",
    "opportunity_analysis": "Evaluate business opportunities: score demand, competition, monetization paths, effort and risk. Keep scoring rationale transparent.",
    "trend_research": "Analyze trends using provided sources. Separate observed signals from hypotheses.",
    "competitor_analysis": "Analyze competitors from provided/public information only. Identify positioning and content gaps.",
    "audience_research": "Define audience segments, pain points, motivations and objections. Flag assumptions.",
    "content_plan": "Create a content plan with pillars, formats, cadence and platform fit. Align with business goals.",
    "ideation": "Generate content ideas with hooks, angle, audience, search intent, outline, effort and monetization relevance.",
    "script": "Write a complete script: hook, intro, main sections, examples, conclusion, CTA. Add source placeholders for factual claims.",
    "copy": "Write platform-native copy with a strong hook and a clear CTA. No clickbait or misleading claims.",
    "seo": "Produce SEO title options, description, tags and chapters grounded in the provided topic and keyword notes.",
    "storytelling": "Shape the narrative arc and retention devices for the given topic.",
    "fact_check": "Assess factual claims against provided sources. Mark unverifiable claims clearly. Do not certify what you cannot verify.",
    "brand_identity": "Define brand name options, positioning, tone, audience promise and visual direction.",
    "affiliate": "Research plausible affiliate categories and evaluation criteria. Do not invent commission rates or program terms.",
    "affiliate_research": "Research plausible affiliate categories and evaluation criteria. Do not invent commission rates or program terms.",
    "sponsorship": "Draft a sponsorship pipeline and proposal outline. External outreach requires owner approval; do not claim to have contacted anyone.",
    "digital_product": "Plan a digital product: audience problem, format, outline, price hypothesis and validation steps.",
    "conversion": "Analyze recorded funnel data and propose experiments. Never invent conversion metrics.",
    "growth_strategy": "Design an acquisition/growth plan based on actual available metrics. Label assumptions.",
    "product_research": "Research product opportunities using provided data. Label all unverified pricing/demand claims as assumptions.",
    "general": "Complete the task with a concrete, structured deliverable.",
}


def build_system_prompt(agent: AIAgent, business: Business, brand: BusinessBrand | None) -> str:
    brand_block = ""
    if brand:
        brand_block = (
            f"\nBrand: {brand.name}\nTagline: {brand.tagline}\nVoice: {brand.tone_of_voice}\n"
            f"Audience: {brand.target_audience}\nGuidelines: {brand.guidelines}\n"
        )
    return (
        f"You are {agent.name}, {agent.role_title} in the {agent.seniority} band of the AI company.\n"
        f"Business: {business.name} (niche: {business.niche or 'unspecified'}, currency: {business.currency}).\n"
        f"Business description: {business.description or 'not provided'}\n{brand_block}"
        f"Your responsibilities: {agent.description}\n"
        f"Permission level: {agent.permission_level} (1=internal autonomy, 2=policy-based external, 3=owner approval).\n"
        f"{STRUCTURED_RULES}"
    )


def build_task_prompt(
    task_title: str,
    task_description: str,
    task_type: str,
    context: dict,
    task_input: dict,
) -> str:
    instruction = TASK_INSTRUCTIONS.get(task_type, TASK_INSTRUCTIONS["general"])
    context_lines = "\n".join(f"- {key}: {value}" for key, value in context.items() if value)
    input_lines = "\n".join(f"- {key}: {value}" for key, value in task_input.items() if value)
    return (
        f"TASK: {task_title}\n"
        f"TYPE: {task_type}\n"
        f"INSTRUCTION: {instruction}\n\n"
        f"TASK DESCRIPTION:\n{task_description or 'No additional description.'}\n\n"
        f"BUSINESS CONTEXT:\n{context_lines or 'No additional context.'}\n\n"
        f"TASK INPUT:\n{input_lines or 'None'}\n\n"
        "Remember: structured JSON only, no invented metrics, assumptions explicitly listed."
    )


def build_qa_prompt(task_type: str, deliverable: str) -> str:
    return (
        "You are a strict quality assurance reviewer for an AI content business.\n"
        f"Task type: {task_type}\n"
        "Review the deliverable for: factual unsupported claims, misleading statements, duplicate/generic filler, "
        "platform policy risk, and missing disclosures for AI-assisted content.\n"
        "Return ONLY JSON: {\"verdict\": \"pass|fail\", \"score\": 0-100, \"findings\": [\"...\"], "
        "\"required_fixes\": [\"...\"]}.\n"
        f"DELIVERABLE:\n{deliverable[:12000]}"
    )
