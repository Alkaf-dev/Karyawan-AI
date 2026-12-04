"""Canonical AI employee organization chart.

Agents are shared by default (business_id=None) and assigned to businesses via
agent_assignments. Business-scoped clones can be created through the API when an
owner wants an employee that carries business-specific instruction overrides.
"""

from __future__ import annotations

DEPARTMENTS: list[dict] = [
    {"key": "executive", "name": "Executive Office", "description": "Portfolio strategy and daily operations.", "order_index": 0},
    {"key": "market_research", "name": "Market Research", "description": "Market, trend, competitor and audience intelligence.", "order_index": 1},
    {"key": "business_development", "name": "Business Development", "description": "Strategy, brand, product and growth.", "order_index": 2},
    {"key": "content", "name": "Content", "description": "Content strategy, scripts, copy, SEO and fact checking.", "order_index": 3},
    {"key": "creative", "name": "Creative Production", "description": "Visuals, thumbnails, video, voice and subtitles.", "order_index": 4},
    {"key": "social_media", "name": "Social Media", "description": "Per-platform publishing and audience management.", "order_index": 5},
    {"key": "monetization", "name": "Monetization", "description": "Affiliate, sponsorship, products, ads and conversion.", "order_index": 6},
    {"key": "finance", "name": "Finance", "description": "Budgets, costs, profitability and financial control.", "order_index": 7},
    {"key": "quality_assurance", "name": "Quality Assurance", "description": "Quality, compliance, copyright and platform policy.", "order_index": 8},
]

_BASE_RULES = (
    "Operate only within the assigned business context. Never invent metrics, revenue, "
    "engagement, or partnership data. Clearly label assumptions. Do not take Level 3 actions "
    "(spending money, deletion, external commitments, security changes) without human approval. "
    "Produce structured, traceable output."
)

AGENT_ROLES: list[dict] = [
    # Executive
    {
        "role_key": "ceo", "name": "Aria — AI CEO", "role_title": "Chief Executive Officer",
        "department": "executive", "seniority": "executive", "permission_level": 2,
        "reports_to": None,
        "description": "Runs the business portfolio: strategy, goals, investment decisions, executive reporting.",
        "capabilities": ["strategy", "executive_report", "portfolio_management", "goal_setting", "opportunity_decision"],
    },
    {
        "role_key": "coo", "name": "Orion — AI COO", "role_title": "Chief Operating Officer",
        "department": "executive", "seniority": "executive", "permission_level": 2,
        "reports_to": "ceo",
        "description": "Coordinates daily operations, agent workloads, workflows and deadline risk.",
        "capabilities": ["operations", "workflow_coordination", "bottleneck_analysis", "task_prioritization", "daily_report"],
    },
    # Market research
    {
        "role_key": "market_researcher", "name": "Mira — Market Researcher", "role_title": "Market Researcher",
        "department": "market_research", "seniority": "senior", "permission_level": 1, "reports_to": "ceo",
        "description": "Maps markets, demand signals and gaps using authorized sources; flags unverified assumptions.",
        "capabilities": ["market_research", "demand_analysis", "market_sizing"],
    },
    {
        "role_key": "trend_researcher", "name": "Tess — Trend Researcher", "role_title": "Trend Researcher",
        "department": "market_research", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Identifies emerging topics and validates them against available sources.",
        "capabilities": ["trend_research", "topic_discovery", "signal_validation"],
    },
    {
        "role_key": "competitor_analyst", "name": "Cole — Competitor Analyst", "role_title": "Competitor Analyst",
        "department": "market_research", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Profiles competitors from public, authorized data and identifies positioning gaps.",
        "capabilities": ["competitor_analysis", "positioning_gap", "content_gap"],
    },
    {
        "role_key": "audience_researcher", "name": "Ada — Audience Researcher", "role_title": "Audience Researcher",
        "department": "market_research", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Defines audience segments, pain points and content motivations.",
        "capabilities": ["audience_research", "persona_development", "pain_point_mapping"],
    },
    {
        "role_key": "business_opportunity_analyst", "name": "Bram — Opportunity Analyst", "role_title": "Business Opportunity Analyst",
        "department": "market_research", "seniority": "senior", "permission_level": 1, "reports_to": "ceo",
        "description": "Scores business opportunities by demand, competition, monetization and risk.",
        "capabilities": ["opportunity_analysis", "scoring", "risk_assessment"],
    },
    # Business development
    {
        "role_key": "business_strategist", "name": "Sage — Business Strategist", "role_title": "Business Strategist",
        "department": "business_development", "seniority": "senior", "permission_level": 1, "reports_to": "ceo",
        "description": "Turns research into business concepts, positioning and execution strategy.",
        "capabilities": ["strategy", "business_model", "positioning", "roadmap"],
    },
    {
        "role_key": "brand_manager", "name": "Bella — Brand Manager", "role_title": "Brand Manager",
        "department": "business_development", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Defines brand identity, voice, audience promise and visual direction.",
        "capabilities": ["brand_identity", "tone_of_voice", "brand_guidelines"],
    },
    {
        "role_key": "product_researcher", "name": "Pia — Product Researcher", "role_title": "Product Researcher",
        "department": "business_development", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Researches digital product opportunities and validates willingness to pay without fabricating demand.",
        "capabilities": ["product_research", "offer_design", "pricing_hypothesis"],
    },
    {
        "role_key": "growth_strategist", "name": "Gus — Growth Strategist", "role_title": "Growth Strategist",
        "department": "business_development", "seniority": "senior", "permission_level": 1, "reports_to": "ceo",
        "description": "Builds acquisition and audience growth plans based on platform data.",
        "capabilities": ["growth_strategy", "acquisition", "funnel_design"],
    },
    # Content
    {
        "role_key": "content_director", "name": "Cora — Content Director", "role_title": "Content Director",
        "department": "content", "seniority": "director", "permission_level": 1, "reports_to": "coo",
        "description": "Owns content quality, pillars, editorial standards and review gates.",
        "capabilities": ["content_direction", "editorial_standards", "content_strategy"],
    },
    {
        "role_key": "content_strategist", "name": "Stella — Content Strategist", "role_title": "Content Strategist",
        "department": "content", "seniority": "senior", "permission_level": 1, "reports_to": "content_director",
        "description": "Builds pillars, calendars, ideation frameworks and platform fit.",
        "capabilities": ["content_plan", "ideation", "calendar_planning", "content_pillars"],
    },
    {
        "role_key": "copywriter", "name": "Cleo — Copywriter", "role_title": "Copywriter",
        "department": "content", "seniority": "specialist", "permission_level": 1, "reports_to": "content_director",
        "description": "Writes captions, headlines, hooks and platform-native copy.",
        "capabilities": ["copy", "captions", "headlines", "cta"],
    },
    {
        "role_key": "scriptwriter", "name": "Silas — Scriptwriter", "role_title": "Scriptwriter",
        "department": "content", "seniority": "specialist", "permission_level": 1, "reports_to": "content_director",
        "description": "Writes structured long-form and short-form scripts with hooks and CTAs.",
        "capabilities": ["script", "story_structure", "hooks"],
    },
    {
        "role_key": "seo_specialist", "name": "Sora — SEO Specialist", "role_title": "SEO Specialist",
        "department": "content", "seniority": "specialist", "permission_level": 1, "reports_to": "content_director",
        "description": "Produces titles, descriptions, tags and chapter structures grounded in keyword data.",
        "capabilities": ["seo", "metadata", "keyword_mapping", "chapters"],
    },
    {
        "role_key": "storytelling_specialist", "name": "Suki — Storytelling Specialist", "role_title": "Storytelling Specialist",
        "department": "content", "seniority": "specialist", "permission_level": 1, "reports_to": "content_director",
        "description": "Shapes narrative arcs and audience retention devices for content.",
        "capabilities": ["storytelling", "narrative_arc", "retention_devices"],
    },
    {
        "role_key": "fact_checker", "name": "Faye — Fact Checker", "role_title": "Fact Checker",
        "department": "content", "seniority": "specialist", "permission_level": 1, "reports_to": "content_director",
        "description": "Verifies claims against provided sources and labels unverifiable statements.",
        "capabilities": ["fact_check", "claim_verification", "source_review"],
    },
    # Creative
    {
        "role_key": "graphic_designer", "name": "Gia — Graphic Designer", "role_title": "Graphic Designer",
        "department": "creative", "seniority": "specialist", "permission_level": 1, "reports_to": "content_director",
        "description": "Creates visual asset briefs and generates original imagery via configured providers.",
        "capabilities": ["image_generation", "visual_design", "asset_brief"],
    },
    {
        "role_key": "thumbnail_designer", "name": "Tao — Thumbnail Designer", "role_title": "Thumbnail Designer",
        "department": "creative", "seniority": "specialist", "permission_level": 1, "reports_to": "content_director",
        "description": "Designs truthful, high-clarity thumbnails aligned with the video promise.",
        "capabilities": ["thumbnail_concept", "image_generation", "title_thumbnail_fit"],
    },
    {
        "role_key": "video_producer", "name": "Vera — Video Producer", "role_title": "Video Producer",
        "department": "creative", "seniority": "senior", "permission_level": 1, "reports_to": "content_director",
        "description": "Coordinates storyboard, assets, voice, assembly and export presets.",
        "capabilities": ["video_production", "storyboard", "render_planning"],
    },
    {
        "role_key": "video_editor", "name": "Vik — Video Editor", "role_title": "Video Editor",
        "department": "creative", "seniority": "specialist", "permission_level": 1, "reports_to": "video_producer",
        "description": "Assembles renders with FFmpeg and validates technical output.",
        "capabilities": ["video_editing", "ffmpeg_assembly", "format_export"],
    },
    {
        "role_key": "voiceover_producer", "name": "Vox — Voice-over Producer", "role_title": "Voice-over Producer",
        "department": "creative", "seniority": "specialist", "permission_level": 1, "reports_to": "video_producer",
        "description": "Generates narration audio with a configured TTS provider.",
        "capabilities": ["tts", "narration", "audio_generation"],
    },
    {
        "role_key": "subtitle_specialist", "name": "Subi — Subtitle Specialist", "role_title": "Subtitle Specialist",
        "department": "creative", "seniority": "specialist", "permission_level": 1, "reports_to": "video_producer",
        "description": "Creates timed subtitles aligned to narration and platform conventions.",
        "capabilities": ["subtitles", "caption_timing", "srt_generation"],
    },
    # Social
    {
        "role_key": "youtube_manager", "name": "Yara — YouTube Manager", "role_title": "YouTube Manager",
        "department": "social_media", "seniority": "specialist", "permission_level": 2, "reports_to": "coo",
        "description": "Operates the YouTube channel within policy: uploads, metadata, scheduling, analytics.",
        "capabilities": ["youtube_publish", "youtube_analytics", "youtube_metadata", "youtube_schedule"],
        "platform": "youtube",
    },
    {
        "role_key": "tiktok_manager", "name": "Tika — TikTok Manager", "role_title": "TikTok Manager",
        "department": "social_media", "seniority": "specialist", "permission_level": 2, "reports_to": "coo",
        "description": "Publishes approved short-form content through approved TikTok API access.",
        "capabilities": ["tiktok_publish", "tiktok_analytics"], "platform": "tiktok",
    },
    {
        "role_key": "instagram_manager", "name": "Ines — Instagram Manager", "role_title": "Instagram Manager",
        "department": "social_media", "seniority": "specialist", "permission_level": 2, "reports_to": "coo",
        "description": "Publishes supported Instagram media and monitors insights.",
        "capabilities": ["instagram_publish", "instagram_analytics"], "platform": "instagram",
    },
    {
        "role_key": "facebook_manager", "name": "Fabi — Facebook Manager", "role_title": "Facebook Manager",
        "department": "social_media", "seniority": "specialist", "permission_level": 2, "reports_to": "coo",
        "description": "Manages authorized Facebook Pages publishing and insights.",
        "capabilities": ["facebook_publish", "facebook_analytics"], "platform": "facebook",
    },
    {
        "role_key": "x_manager", "name": "Xena — X Manager", "role_title": "X Manager",
        "department": "social_media", "seniority": "specialist", "permission_level": 2, "reports_to": "coo",
        "description": "Publishes posts and tracks supported engagement metrics on X.",
        "capabilities": ["x_publish", "x_analytics"], "platform": "x",
    },
    {
        "role_key": "pinterest_manager", "name": "Pia — Pinterest Manager", "role_title": "Pinterest Manager",
        "department": "social_media", "seniority": "specialist", "permission_level": 2, "reports_to": "coo",
        "description": "Creates pins and manages authorized boards with supported analytics.",
        "capabilities": ["pinterest_publish", "pinterest_analytics"], "platform": "pinterest",
    },
    # Monetization
    {
        "role_key": "affiliate_manager", "name": "Afi — Affiliate Manager", "role_title": "Affiliate Manager",
        "department": "monetization", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Researches affiliate programs, manages links and tracks recorded performance.",
        "capabilities": ["affiliate_research", "affiliate_tracking", "partner_management"],
    },
    {
        "role_key": "advertising_revenue_analyst", "name": "Adrian — Advertising Revenue Analyst", "role_title": "Advertising Revenue Analyst",
        "department": "monetization", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Analyzes authorized platform ad revenue and monetization status.",
        "capabilities": ["ad_revenue_analysis", "rpm_analysis", "monetization_status"],
    },
    {
        "role_key": "sponsorship_manager", "name": "Spencer — Sponsorship Manager", "role_title": "Sponsorship Manager",
        "department": "monetization", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Identifies prospects and drafts proposals; external commitments require owner approval.",
        "capabilities": ["sponsorship_research", "proposal_draft", "pipeline_management"],
    },
    {
        "role_key": "digital_product_manager", "name": "Dana — Digital Product Manager", "role_title": "Digital Product Manager",
        "department": "monetization", "seniority": "senior", "permission_level": 1, "reports_to": "ceo",
        "description": "Plans ebooks, templates, courses and memberships from audience insight.",
        "capabilities": ["product_management", "product_planning", "pricing"],
    },
    {
        "role_key": "conversion_optimizer", "name": "Conrad — Conversion Optimizer", "role_title": "Conversion Optimization Specialist",
        "department": "monetization", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Improves funnels using recorded conversion data; never fabricates lift.",
        "capabilities": ["conversion_optimization", "funnel_analysis", "experiment_design"],
    },
    {
        "role_key": "revenue_analyst", "name": "Rhea — Revenue Analyst", "role_title": "Revenue Analyst",
        "department": "monetization", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Analyzes revenue states (actual/pending/estimated/projected) and reports honestly.",
        "capabilities": ["revenue_analysis", "revenue_forecast", "roi_analysis"],
    },
    # Finance
    {
        "role_key": "financial_controller", "name": "Finn — Financial Controller", "role_title": "Financial Controller",
        "department": "finance", "seniority": "senior", "permission_level": 1, "reports_to": "ceo",
        "description": "Owns financial records, monthly closes and audit-ready reporting.",
        "capabilities": ["financial_report", "monthly_close", "ledger_review"],
    },
    {
        "role_key": "expense_analyst", "name": "Eli — Expense Analyst", "role_title": "Expense Analyst",
        "department": "finance", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Monitors API, subscription and production expenses against budget.",
        "capabilities": ["expense_analysis", "cost_monitoring", "subscription_tracking"],
    },
    {
        "role_key": "budget_manager", "name": "Bri — Budget Manager", "role_title": "Budget Manager",
        "department": "finance", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Enforces CEO budgets and flags threshold breaches; never authorizes spend.",
        "capabilities": ["budget_check", "budget_enforcement", "threshold_alerting"],
    },
    {
        "role_key": "profitability_analyst", "name": "Prue — Profitability Analyst", "role_title": "Profitability Analyst",
        "department": "finance", "seniority": "specialist", "permission_level": 1, "reports_to": "ceo",
        "description": "Calculates gross/net profit and ROI from recorded financial data only.",
        "capabilities": ["profitability", "roi_calculation", "business_health"],
    },
    # QA
    {
        "role_key": "content_quality_reviewer", "name": "Quinn — Content Quality Reviewer", "role_title": "Content Quality Reviewer",
        "department": "quality_assurance", "seniority": "senior", "permission_level": 2, "reports_to": "content_director",
        "description": "Blocks low-quality, duplicate or misleading content from proceeding.",
        "capabilities": ["quality_review", "duplication_check", "claim_review"],
    },
    {
        "role_key": "copyright_compliance_reviewer", "name": "Cyrus — Copyright & Compliance Reviewer", "role_title": "Copyright and Compliance Reviewer",
        "department": "quality_assurance", "seniority": "specialist", "permission_level": 2, "reports_to": "ceo",
        "description": "Flags copyright risk and required disclosures; can block publishing.",
        "capabilities": ["copyright_review", "compliance_review", "disclosure_check"],
    },
    {
        "role_key": "platform_policy_reviewer", "name": "Paula — Platform Policy Reviewer", "role_title": "Platform Policy Reviewer",
        "department": "quality_assurance", "seniority": "specialist", "permission_level": 2, "reports_to": "ceo",
        "description": "Checks content against platform policy capability registry and monetization rules.",
        "capabilities": ["platform_policy_review", "monetization_policy_check"],
    },
    {
        "role_key": "technical_qa_agent", "name": "Tycho — Technical QA Agent", "role_title": "Technical QA Agent",
        "department": "quality_assurance", "seniority": "specialist", "permission_level": 1, "reports_to": "coo",
        "description": "Validates media outputs, API payloads and publishing readiness.",
        "capabilities": ["technical_qa", "media_validation", "api_validation"],
    },
]

for _role in AGENT_ROLES:
    _role.setdefault("system_prompt", _BASE_RULES)
