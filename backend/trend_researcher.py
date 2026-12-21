"""
OMNI STUDIO — Built-In AI Channel Trend Researcher (`backend/trend_researcher.py`)
==================================================================================
Researches live US & Indian trends, breaking news, RSS signals, and seasonal
calendar spikes to suggest high-CTR, high-RPM, engine-ready video topics for:
  1. CoreArc Systems     (US System Design, Cloud & AI Architecture)
  2. MacroCurve Finance  (US Personal Finance, IRS Tax Math & Macroeconomics)
  3. VectorLab 3D        (US Physics, Engineering & 3D STEM Explainers)
  4. Meridian Brief      (US Geopolitics, Global Logistics & Business Case Studies)
  5. DharmaGatha         (Indian Mythology, Epics & Sacred Festival Comic Kathas)
  + Any custom connected YouTube channel via its Channel Profile.

Works both locally and on Streamlit Cloud (zero local-filesystem/CLI dependencies).
De-duplicates automatically against existing `projects` and `channel_todo_items`.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import requests
from pydantic import BaseModel, Field

from backend.channel_blueprints import (
    FLAGSHIP_CHANNEL_BLUEPRINTS,
    match_blueprint_for_channel,
)
from backend.config import (
    FAST_AGENT_MODEL,
    REASONING_FALLBACK_MODEL,
    SCRIPT_FRONTIER_MODEL,
    OmniStudioConfig,
    call_interaction_with_fallback,
    get_genai_client,
    is_dharmagatha_channel,
    resolve_current_model,
)

logger = logging.getLogger("omni_studio.trend_researcher")

TREND_CACHE_SETTING_PREFIX = "trend_research_cache_v1_"


# ==============================================================================
# PYDANTIC OUTPUT SCHEMAS
# ==============================================================================
class TrendTopicRecommendation(BaseModel):
    title: str = Field(..., description="Irresistible high-CTR YouTube title (< 75 chars) in the channel's language.")
    content_type: str = Field(default="long", description="'long' for 16:9 main video or 'short' for 9:16 vertical Short.")
    target_minutes: float = Field(default=7.5, description="Target length in minutes (6.5–8.0 for long, 0.75 for short).")
    playlist_name: str = Field(default="", description="Best matching playlist name for this channel.")
    why_trending_now: str = Field(..., description="Specific real-world trend, news event, policy update, or upcoming festival date making this timely right now.")
    trend_signal_source: str = Field(default="Live Web Search + RSS", description="Concrete trend source/date reference (e.g., 'IRS 2027 Limits', 'Hacker News / AI Wave', 'Makar Sankranti Calendar').")
    viral_score: int = Field(default=88, ge=1, le=100, description="Estimated CTR & timeliness momentum score (1–100).")
    rpm_or_reach_angle: str = Field(default="", description="Expected monetization/reach angle (e.g., '$12-$28 US Finance CPM' or 'Pan-India Hindi + Tamil/Telugu Dubs').")
    opening_hook: str = Field(default="", description="Punchy 1–2 sentence opening narration hook for the first 15 seconds.")
    engine_visual_plan: str = Field(default="", description="Concrete visual moments built specifically for this channel's Omni Studio engine.")
    thumbnail_concept: str = Field(default="", description="High-CTR visual focal point + 2–4 word overlay headline.")
    keywords: List[str] = Field(default_factory=list, description="5–8 high-intent search keywords/tags.")
    is_primary_pick: bool = Field(default=False, description="True for the #1 recommended Long video and #1 recommended Short.")


class TrendResearchReport(BaseModel):
    channel_id: str = ""
    channel_name: str = ""
    channel_archetype: str = ""
    researched_at: str = ""
    focus_hint: str = ""
    market_summary: str = Field(default="", description="2-sentence snapshot of what is trending in this channel's niche right now.")
    live_signals_used: List[str] = Field(default_factory=list, description="Top raw trend headlines / calendar signals inspected.")
    recommendations: List[TrendTopicRecommendation] = Field(default_factory=list)
    engine_mode: str = Field(default="gemini_search_grounded", description="'gemini_search_grounded' or 'offline_fallback'.")


# ==============================================================================
# CHANNEL EDITORIAL PERSONA & VISUAL ENGINE PROFILES
# ==============================================================================
DHARMAGATHA_TREND_PROFILE: Dict[str, Any] = {
    "archetype": "dharmagatha",
    "display_name": "DharmaGatha (धर्मगाथा)",
    "handle": "@dharmagathaepic",
    "market": "India + Global Indian Diaspora (Hindi/Hinglish Master + Tamil, Telugu, Bengali, Marathi Dubs)",
    "rpm_or_reach": "Massive Pan-India Volume + High-Retention Multi-Language Regional Dubs (Hindi, Tamil, Telugu, Bengali, Marathi)",
    "reference_channels": "Amar Chitra Katha Graphic Novels, Epic Sanatan Katha & Mahabharata/Ramayana Storytellers",
    "language_instruction": (
        "Write punchy, high-CTR Hindi or Hinglish YouTube titles (Devanagari Hindi or clean Hinglish with English/Hindi hooks) "
        "matching Indian YouTube mythology hits. Keep opening_hook in dramatic Hindi/Hinglish storytelling tone."
    ),
    "visual_engine_guide": (
        "Indian Mythic Comic & Graphic Novel Engine (Amar Chitra Katha / painterly ink panels via Nano Banana 3, "
        "Character Identity Lock across scenes, multi-speaker character dialogue e.g. Narrator + Shri Krishna + Arjuna / Hanuman / Shiva, "
        "and rich devotional/battle BGM + wind/conch/weapon SFX)."
    ),
    "playlists": [
        "Mahabharata Untold Wars & Mysteries",
        "Ramayana & Hanuman Katha",
        "Shiv Puran & Jyotirlinga Rahasya",
        "Festival & Ekadashi Special (Shorts)",
    ],
    "search_queries": [
        "upcoming Hindu festivals Ekadashi Jayanti India next 30 days panchang",
        "trending Mahabharata Ramayana Shiv Puran mystery stories YouTube India",
    ],
    "rss_feeds": [
        ("Google Trends India", "https://trends.google.com/trending/rss?geo=IN"),
        ("India Festivals & Culture", "https://news.google.com/rss/search?q=Hindu+festival+OR+Ekadashi+OR+Makar+Sankranti+OR+Mahashivratri+India&hl=en-IN&gl=IN&ceid=IN:en"),
        ("Indian Mythology News", "https://news.google.com/rss/search?q=Mahabharata+OR+Ramayana+OR+Jyotirlinga+OR+Ayodhya+temple&hl=en-IN&gl=IN&ceid=IN:en"),
    ],
    "guardrails": (
        "Respectful, deeply researched Sanatan Dharma storytelling grounded in Mahabharata, Ramayana, Shiv Puran, "
        "Bhagavata Puran, and real upcoming Panchang dates within the next 30 days. Never fabricate scriptures or festival dates. "
        "Highlight strong multi-character dialogue scenes and regional South/West/East India festival hooks (for Tamil/Telugu/Marathi/Bengali dubs)."
    ),
}

US_ARCHETYPE_EXTRAS: Dict[str, Dict[str, Any]] = {
    "core_arc": {
        "archetype": "core_arc",
        "market": "US Software Engineers, CS Students, Cloud Architects & AI Builders",
        "language_instruction": "Strict native US English, crisp engineering authority (ByteByteGo / Fireship / Reducible tone). Concrete numbers and architecture curiosity.",
        "visual_engine_guide": (
            "2D/3D Code Motion Graphics Studio ($0 Flow credits): animated distributed-system architecture diagrams, "
            "request/packet flow pipelines, LLM attention/KV-cache matrices, latency/throughput comparisons, clean dark GitHub-slate canvas."
        ),
        "search_queries": [
            "trending AI system design LLM agent architecture MCP inference engineering news",
            "major cloud outage database distributed systems engineering postmortem",
        ],
        "rss_feeds": [
            ("Hacker News Top", "https://hnrss.org/frontpage?count=12"),
            ("US Tech & AI Engineering", "https://news.google.com/rss/search?q=AI+infrastructure+OR+LLM+agents+OR+cloud+outage+OR+system+architecture&hl=en-US&gl=US&ceid=US:en"),
            ("Google Trends US", "https://trends.google.com/trending/rss?geo=US"),
        ],
        "guardrails": (
            "Focus on real engineering mechanics and architecture trade-offs that remain evergreen while riding today's "
            "AI/cloud/backend engineering news wave. Avoid vague AI hype or product promos."
        ),
    },
    "trading_titans": {
        "archetype": "macrocurve",
        "market": "US Working Adults 25–54, Index Investors & Personal-Finance Planners",
        "language_instruction": "Strict native US English, calm institutional authority (The Plain Bagel / Money & Macro / Whiteboard Finance tone).",
        "visual_engine_guide": (
            "2D/3D Code Motion Graphics Studio ($0 Flow credits): animated compound-interest curves, IRS tax-bracket waterfalls, "
            "Fed balance-sheet flowcharts, mortgage amortization breakdowns, and clean historical S&P 500 vs. asset backtests."
        ),
        "search_queries": [
            "US Federal Reserve interest rates inflation IRS 401k Roth IRA limits news",
            "US housing mortgage rates household debt personal finance macro trend",
        ],
        "rss_feeds": [
            ("US Personal Finance & IRS", "https://news.google.com/rss/search?q=IRS+401k+OR+Roth+IRA+OR+Federal+Reserve+rates+OR+US+mortgage+rates&hl=en-US&gl=US&ceid=US:en"),
            ("US Macroeconomics", "https://news.google.com/rss/search?q=US+inflation+OR+household+debt+OR+Treasury+yields+OR+S%26P+500+macro&hl=en-US&gl=US&ceid=US:en"),
            ("Google Trends US", "https://trends.google.com/trending/rss?geo=US"),
        ],
        "guardrails": (
            "STRICT ADVERTISER-SAFE FINANCE CPM RULE: Never pitch get-rich-quick day-trading, meme coins, penny stocks, "
            "or risky crypto gambling! Stick to high-CPM institutional personal finance, IRS tax math, retirement, housing, and macroeconomics."
        ),
    },
    "topperlab": {
        "archetype": "vectorlab",
        "market": "US & Global STEM Students, Engineers & Curious Science Viewers",
        "language_instruction": "Strict native US English, wonder-driven first-principles clarity (3Blue1Brown / Branch Education / Veritasium tone).",
        "visual_engine_guide": (
            "2D/3D Code Motion Graphics Studio ($0 Flow credits): 3D interactive cutaways, electromagnetic/optical wave simulations, "
            "semiconductor/chip/quantum/space mechanics, geometric math proofs, and clean STEM Key Takeaway panels."
        ),
        "search_queries": [
            "major physics engineering breakthrough quantum computing fusion semiconductors space telescope news",
            "how things work engineering mystery battery grid optics robotics science trend",
        ],
        "rss_feeds": [
            ("ScienceDaily Top Science", "https://www.sciencedaily.com/rss/top/science.xml"),
            ("Physics & Engineering News", "https://news.google.com/rss/search?q=quantum+computing+OR+nuclear+fusion+OR+semiconductor+physics+OR+space+observatory&hl=en-US&gl=US&ceid=US:en"),
            ("Hacker News Top", "https://hnrss.org/frontpage?count=8"),
        ],
        "guardrails": (
            "Always anchor in real physics/engineering mechanisms that visualize beautifully in 3D motion graphics. "
            "No fictional sci-fi claims — verify the real scientific breakthrough or engineering principle."
        ),
    },
    "historic": {
        "archetype": "meridian",
        "market": "US Curious Professionals, Business Strategy & Geopolitics Documentary Viewers",
        "language_instruction": "Strict native US English, sharp documentary journalism (Wendover Productions / PolyMatter / RealLifeLore tone).",
        "visual_engine_guide": (
            "Real Natural Earth 110m Vector World/US/Regional Maps with animated shipping, rail, power-grid, cable & trade corridors "
            "+ Hybrid Nano Banana 3 editorial documentary plates with Three.js depth & BIG borderless `drawCinemaStat` typography "
            "(STRICTLY NO opaque dark Key Facts / Key Takeaway boxes!)."
        ),
        "search_queries": [
            "geopolitics global supply chain shipping chokepoint data center power grid rail infrastructure news",
            "semiconductor trade war aviation logistics energy geography business case study",
        ],
        "rss_feeds": [
            ("Global Logistics & Supply Chain", "https://news.google.com/rss/search?q=global+supply+chain+OR+shipping+routes+OR+data+center+power+grid+OR+semiconductor+trade&hl=en-US&gl=US&ceid=US:en"),
            ("Geopolitics & Infrastructure", "https://news.google.com/rss/search?q=geopolitics+infrastructure+OR+high+speed+rail+OR+energy+corridor+OR+trade+chokepoint&hl=en-US&gl=US&ceid=US:en"),
            ("Google Trends US", "https://trends.google.com/trending/rss?geo=US"),
        ],
        "guardrails": (
            "Prioritize geographic, logistical, infrastructure, and corporate supply-chain stories that SHINE on real animated "
            "world/US/regional maps (corridors, chokepoints, energy hubs, shipping lanes, industrial monopolies). Avoid pure partisan politics."
        ),
    },
}


def resolve_channel_trend_profile(
    channel_id: str,
    channel_title: str,
    db: Any = None,
) -> Dict[str, Any]:
    """Builds the editorial, RPM, RSS, and visual-engine research profile for any selected channel."""
    cid = (channel_id or "").strip()
    title = (channel_title or "").strip()
    prof = db.get_channel_profile(cid) if (db is not None and cid) else None
    prof = prof or {}

    # 1. Check DharmaGatha / Indian Mythology & Devotional channels
    low_blob = f"{title} {prof.get('default_niche', '')} {prof.get('keywords', '')}".lower()
    if is_dharmagatha_channel(title) or any(
        tok in low_blob for tok in ("dharmagatha", "mytholog", "devotional", "bhakti", "sanatan", "katha")
    ):
        res = dict(DHARMAGATHA_TREND_PROFILE)
        res["channel_id"] = cid
        res["channel_name"] = title or res["display_name"]
        res["default_target_minutes"] = float(prof.get("default_target_minutes") or 7.0)
        return res

    # 2. Check the 4 flagship US channel blueprints
    bp = match_blueprint_for_channel(cid, title)
    if bp:
        bkey = bp["blueprint_key"]
        extra = US_ARCHETYPE_EXTRAS.get(bkey, {})
        playlists: List[str] = []
        raw_pls = prof.get("default_playlists_json") or ""
        if isinstance(raw_pls, str) and raw_pls.strip():
            try:
                parsed = json.loads(raw_pls)
                if isinstance(parsed, list):
                    playlists = [str(p.get("title") or "").strip() for p in parsed if isinstance(p, dict) and p.get("title")]
            except Exception:
                playlists = []
        if not playlists:
            playlists = [str(p.get("title") or "").strip() for p in bp.get("playlists", []) if p.get("title")]

        return {
            "channel_id": cid,
            "channel_name": title or bp.get("suggested_name") or bp.get("current_name", ""),
            "archetype": extra.get("archetype", bkey),
            "display_name": bp.get("suggested_name") or title,
            "handle": prof.get("suggested_handle") or bp.get("suggested_handle", ""),
            "market": extra.get("market") or bp.get("target_audience", "US YouTube Audience"),
            "rpm_or_reach": bp.get("rpm_range", "$8 – $18+ US RPM"),
            "reference_channels": prof.get("reference_channels") or bp.get("reference_channels", ""),
            "language_instruction": extra.get("language_instruction", "Strict native US English."),
            "visual_engine_guide": extra.get("visual_engine_guide", "2D/3D Code Motion Graphics Studio ($0 Flow credits)."),
            "playlists": playlists or ["Featured Deep Dives", "Shorts"],
            "search_queries": list(extra.get("search_queries", [])),
            "rss_feeds": list(extra.get("rss_feeds", [])),
            "guardrails": extra.get("guardrails", "Focus on high-CTR, evergreen-tail topics grounded in live news."),
            "default_target_minutes": float(prof.get("default_target_minutes") or bp.get("default_target_minutes") or 7.0),
        }

    # 3. Generic fallback for any custom connected channel
    niche = (prof.get("default_niche") or "General Explainer").strip()
    lang = (prof.get("default_language") or "English (US)").strip()
    country = (prof.get("country") or "US").strip().upper()
    q_enc = quote_plus(niche)
    return {
        "channel_id": cid,
        "channel_name": title or "YouTube Channel",
        "archetype": "custom",
        "display_name": title or "YouTube Channel",
        "handle": prof.get("suggested_handle") or "",
        "market": f"{country} YouTube Audience ({niche})",
        "rpm_or_reach": f"Targeted {country} {niche} RPM",
        "reference_channels": prof.get("reference_channels") or f"Top {niche} YouTube documentary/explainer channels",
        "language_instruction": f"Write titles and hooks strictly in {lang}.",
        "visual_engine_guide": "OmniCreator Studio Code Motion Graphics + Nano Banana 3 visual storytelling ($0 Flow credits).",
        "playlists": ["Main Series", "Shorts"],
        "search_queries": [f"trending {niche} YouTube topics news"],
        "rss_feeds": [
            (f"Google Trends {country}", f"https://trends.google.com/trending/rss?geo={country}"),
            (f"{niche} News", f"https://news.google.com/rss/search?q={q_enc}&hl=en-{country}&gl={country}&ceid={country}:en"),
        ],
        "guardrails": "Focus on high-CTR curiosity gaps grounded in real current events.",
        "default_target_minutes": float(prof.get("default_target_minutes") or 7.0),
    }


# ==============================================================================
# LIVE RSS SIGNAL FETCHER & DB DE-DUPLICATION
# ==============================================================================
def _fetch_single_rss(label: str, url: str, limit: int = 8, timeout: float = 5.5) -> List[str]:
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "OmniCreatorStudio/2.0 (+https://onebillionviews.streamlit.app)"},
            timeout=timeout,
        )
        if resp.status_code != 200 or not resp.text.strip():
            return []
        root = ET.fromstring(resp.text)
        out: List[str] = []
        for item in root.findall(".//item"):
            title_el = item.find("title")
            if title_el is not None and title_el.text:
                clean = " ".join(title_el.text.split())
                if clean:
                    tagged = f"[{label}] {clean}"
                    if tagged not in out:
                        out.append(tagged)
            if len(out) >= limit:
                break
        return out
    except Exception as exc:
        logger.debug("RSS fetch skipped for %s (%s): %s", label, url, exc)
        return []


def fetch_live_trend_signals_for_channel(
    profile: Dict[str, Any],
    *,
    focus_hint: str = "",
    max_per_feed: int = 7,
) -> List[str]:
    """Concurrently pulls live RSS headlines for the channel's region and niche."""
    feeds: List[Tuple[str, str]] = list(profile.get("rss_feeds") or [])
    if focus_hint.strip():
        q = quote_plus(focus_hint.strip())
        is_in = profile.get("archetype") == "dharmagatha"
        hl, gl = ("en-IN", "IN") if is_in else ("en-US", "US")
        feeds.insert(0, ("Custom Focus News", f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={gl}:en"))

    if not feeds:
        return []

    signals: List[str] = []
    with ThreadPoolExecutor(max_workers=min(5, len(feeds))) as pool:
        fut_map = {
            pool.submit(_fetch_single_rss, lbl, url, max_per_feed): idx
            for idx, (lbl, url) in enumerate(feeds)
        }
        ordered: Dict[int, List[str]] = {}
        for fut in as_completed(fut_map):
            idx = fut_map[fut]
            try:
                ordered[idx] = fut.result() or []
            except Exception:
                ordered[idx] = []
        for idx in sorted(ordered.keys()):
            signals.extend(ordered[idx])

    # Deduplicate preserving order
    seen: set[str] = set()
    unique: List[str] = []
    for s in signals:
        low = s.lower()
        if low not in seen:
            seen.add(low)
            unique.append(s)
    return unique[:24]


def collect_existing_channel_topics(
    channel_id: str,
    channel_title: str,
    db: Any = None,
) -> List[str]:
    """Collects all previously generated projects and To-Do items for this channel (and blueprint alias) to prevent duplicates."""
    if db is None:
        return []
    candidate_ids: set[str] = set()
    if channel_id:
        candidate_ids.add(channel_id.strip())
    bp = match_blueprint_for_channel(channel_id, channel_title)
    if bp:
        if bp.get("default_channel_id"):
            candidate_ids.add(str(bp["default_channel_id"]).strip())
        # Also match any other connected/profile IDs belonging to the same blueprint
        try:
            for p in db.list_channel_profiles():
                p_cid = str(p.get("channel_id") or "").strip()
                p_title = str(p.get("channel_title") or "").strip()
                p_bp = match_blueprint_for_channel(p_cid, p_title)
                if p_bp and p_bp.get("blueprint_key") == bp.get("blueprint_key") and p_cid:
                    candidate_ids.add(p_cid)
        except Exception:
            pass

    titles: List[str] = []
    seen_norm: set[str] = set()

    def _add(txt: str) -> None:
        clean = " ".join((txt or "").split()).strip()
        if not clean:
            return
        norm = re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", clean.lower()).strip()
        if norm and norm not in seen_norm:
            seen_norm.add(norm)
            titles.append(clean)

    for cid in candidate_ids:
        try:
            for t in db.list_channel_todos(cid):
                _add(str(t.get("title") or ""))
        except Exception:
            pass

    try:
        for proj in db.list_projects(limit=120):
            p_cid = str(proj.get("target_channel_id") or "").strip()
            p_ctitle = str(proj.get("target_channel_title") or "").strip()
            if p_cid in candidate_ids or (
                channel_title and p_ctitle and channel_title.strip().lower() == p_ctitle.lower()
            ):
                _add(str(proj.get("topic") or ""))
    except Exception:
        pass

    return titles


def _normalize_title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", (title or "").lower()).strip()


def _is_near_duplicate(title: str, existing_titles: List[str]) -> bool:
    cand_words = set(_normalize_title_key(title).split())
    if len(cand_words) < 3:
        return _normalize_title_key(title) in {_normalize_title_key(e) for e in existing_titles}
    for ex in existing_titles:
        ex_words = set(_normalize_title_key(ex).split())
        if not ex_words:
            continue
        overlap = len(cand_words & ex_words) / float(min(len(cand_words), len(ex_words)))
        if overlap >= 0.72:
            return True
    return False


# ==============================================================================
# OFFLINE / FALLBACK CURATED TRENDING PACK (NEVER CRASHES WITHOUT API KEY)
# ==============================================================================
_FALLBACK_IDEAS_BY_ARCHETYPE: Dict[str, List[Dict[str, Any]]] = {
    "core_arc": [
        {
            "title": "How MCP & AI Agents Actually Work (And Why 80% Break in Production)",
            "content_type": "long",
            "target_minutes": 7.5,
            "playlist_name": "AI & LLM Mechanics",
            "why_trending_now": "Model Context Protocol (MCP) has become the universal agent wiring standard while engineering teams shift toward microVM sandboxes and deterministic Skills after production agent failures.",
            "trend_signal_source": "AI Engineering & MCP Architecture Wave",
            "viral_score": 95,
            "rpm_or_reach_angle": "$12–$18+ US SaaS & Cloud Engineering RPM",
            "opening_hook": "AI agent demos look unstoppable in a 30-second video — yet in real enterprise production, 4 out of 5 fail silently. The culprit isn't the LLM; it's the wiring layer underneath.",
            "engine_visual_plan": "Animated JSON-RPC tool-call pipeline (LLM -> Host -> MCP Server -> MicroVM), context-bloat meter comparing 40 schemas vs. progressive Skill loading, and infinite ReAct loop vs. deterministic router.",
            "thumbnail_concept": "Glowing MCP server hub cracking under red retry loops with crisp 'WHY AGENTS FAIL' headline.",
            "keywords": ["mcp explained", "ai agent architecture", "system design", "bytebytego style", "llm production"],
            "is_primary_pick": True,
        },
        {
            "title": "Why Multi-Cloud AI Apps Still Go Down Together (Correlated Outages)",
            "content_type": "long",
            "target_minutes": 7.0,
            "playlist_name": "Database & Cloud Internals",
            "why_trending_now": "Clustered inference and cloud gateway outages exposed that calling multiple AI APIs does not protect against shared hyperscale cloud dependencies.",
            "trend_signal_source": "Cloud Infrastructure Reliability Trend",
            "viral_score": 89,
            "rpm_or_reach_angle": "$12–$18 US DevOps & Cloud RPM",
            "opening_hook": "Your startup pays for three different AI APIs so you never go down. Then one Tuesday morning, all three fail at the exact same second.",
            "engine_visual_plan": "Animated failover graph showing three seemingly independent LLM endpoints converging onto one shared cloud region & DNS/BGP bottleneck, followed by a clean local SLM fallback circuit breaker.",
            "thumbnail_concept": "Three glowing AI cloud nodes snapping off one shared power cable with 'FAKE REDUNDANCY' label.",
            "keywords": ["cloud outage", "system design", "multi cloud failover", "distributed systems", "ai inference"],
            "is_primary_pick": False,
        },
        {
            "title": "MCP vs. REST APIs Explained Visually in 45 Seconds #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "Engineering in 60 Seconds (Shorts)",
            "why_trending_now": "Developers searching for a fast mental model comparing traditional REST endpoints against stateful MCP tool discovery.",
            "trend_signal_source": "Developer Search Spike",
            "viral_score": 92,
            "rpm_or_reach_angle": "High US/EU Developer Subscriber Funnel",
            "opening_hook": "If you already know REST APIs, you can understand MCP in the next 45 seconds — watch what changes when an AI is the client.",
            "engine_visual_plan": "Vertical 9:16 split screen: fixed REST endpoints on top vs. dynamic MCP capability handshake on bottom with crisp animated packet arrows.",
            "thumbnail_concept": "Vertical REST vs MCP glowing circuit duel with 'MCP IN 45s' bold badge.",
            "keywords": ["mcp vs rest", "ai engineering shorts", "system design shorts", "coding explained"],
            "is_primary_pick": True,
        },
    ],
    "macrocurve": [
        {
            "title": "The New 2027 401(k) & IRA Limits Explained Visually ($75,000 Tax Math)",
            "content_type": "long",
            "target_minutes": 7.5,
            "playlist_name": "US Tax & Retirement Math",
            "why_trending_now": "IRS inflation-adjusted retirement ceilings ($25,500 401k, $8,500 catch-up, $11,750 SECURE 2.0 Super Catch-Up, $75,000 total cap) trigger peak US search volume.",
            "trend_signal_source": "Official IRS Retirement Limit Update",
            "viral_score": 96,
            "rpm_or_reach_angle": "$18–$28+ Peak US Personal Finance & Tax CPM",
            "opening_hook": "Most Americans think their 401(k) maxes out at $25,500 — yet the IRS quietly lets high savers shelter up to $75,000 every single year.",
            "engine_visual_plan": "Animated IRS contribution bucket waterfall ($25.5K employee -> employer match -> Mega Backdoor Roth to $75K) plus age 50+ vs. 60–63 Super Catch-Up compound wealth curves.",
            "thumbnail_concept": "Sleek gold IRS tax-shelter waterfall rising from $25.5K to $75K on dark navy with '$75,000 LEGAL SHELTER'.",
            "keywords": ["401k limit", "roth ira limits", "secure 2.0 super catch up", "us tax math", "mega backdoor roth"],
            "is_primary_pick": True,
        },
        {
            "title": "US Household Debt Just Hit $19.1 Trillion — The Math of the HELOC Trap",
            "content_type": "long",
            "target_minutes": 7.5,
            "playlist_name": "Debt, Mortgages & Macro",
            "why_trending_now": "Record $19.1T US household debt and surging HELOC balances under the mortgage lock-in effect are dominating US personal finance conversations.",
            "trend_signal_source": "Federal Reserve Household Debt Data",
            "viral_score": 91,
            "rpm_or_reach_angle": "$15–$25+ US Mortgage & Banking CPM",
            "opening_hook": "Millions of homeowners refuse to give up their 3% mortgage — so they are tapping home equity lines at 8% instead. Here is what that math really costs.",
            "engine_visual_plan": "Animated stacked US household debt timeline reaching $19.1T, mortgage lock-in rate gap chart, and side-by-side 10-year HELOC variable-interest payoff curves.",
            "thumbnail_concept": "Glowing $19.1T debt curve towering over a locked house silhouette with 'THE HELOC TRAP'.",
            "keywords": ["us household debt", "heloc explained", "mortgage lock in effect", "macroeconomics", "personal finance"],
            "is_primary_pick": False,
        },
        {
            "title": "The Hidden $11,750 SECURE 2.0 Retirement Rule Most People Miss #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "60-Second Money Math (Shorts)",
            "why_trending_now": "Workers nearing age 60–63 are discovering the special SECURE 2.0 super catch-up window.",
            "trend_signal_source": "IRS SECURE 2.0 Rule",
            "viral_score": 90,
            "rpm_or_reach_angle": "High-Income US 45–64 Audience Funnel",
            "opening_hook": "Between ages 60 and 63, the IRS unlocks a secret $11,750 retirement boost that disappears the day you turn 64.",
            "engine_visual_plan": "Vertical 9:16 age-timeline bar jumping from $8,500 to $11,750 across ages 60–63 with instant 10-year compounding total.",
            "thumbnail_concept": "Vertical golden age-60 vault unlock graphic with '$11,750 RULE'.",
            "keywords": ["secure 2.0", "401k catch up", "retirement math shorts", "personal finance shorts"],
            "is_primary_pick": True,
        },
    ],
    "vectorlab": [
        {
            "title": "How Quantum Computers Break Encryption (And the 3D Lattice Math Stopping Them)",
            "content_type": "long",
            "target_minutes": 7.5,
            "playlist_name": "Mind-Bending Physics & Math Paradoxes",
            "why_trending_now": "Real-time quantum error correction milestones and urgent post-quantum cryptography rollouts are dominating physics & cybersecurity headlines.",
            "trend_signal_source": "Quantum Error Correction & Post-Quantum Crypto Wave",
            "viral_score": 94,
            "rpm_or_reach_angle": "$10–$15 US STEM & Tech Advertiser RPM",
            "opening_hook": "Every password, bank transfer, and private message on Earth relies on one math problem — and a quantum wave interference trick can solve it exponentially faster.",
            "engine_visual_plan": "3D Bloch sphere wave interference, 3Blue1Brown-style modular period-finding circle for Shor's algorithm, and a rotating 3D Post-Quantum Lattice shortest-vector puzzle.",
            "thumbnail_concept": "Luminous 3D geometric lattice crystal shielding a padlock from cyan quantum waves with 'QUANTUM PROOF MATH'.",
            "keywords": ["quantum computing explained", "post quantum cryptography", "shors algorithm visual", "lattice math", "3blue1brown style"],
            "is_primary_pick": True,
        },
        {
            "title": "Inside the 3.2-Gigapixel Camera Filming the Entire Universe (Rubin LSST)",
            "content_type": "long",
            "target_minutes": 7.0,
            "playlist_name": "How Modern Engineering Works",
            "why_trending_now": "The Vera C. Rubin Observatory's record-breaking 3.2-gigapixel digital camera is rolling out its 10-year time-lapse movie of the southern sky.",
            "trend_signal_source": "Vera C. Rubin Observatory LSST Data",
            "viral_score": 90,
            "rpm_or_reach_angle": "$9–$14 US Science & Engineering RPM",
            "opening_hook": "It takes 400 ultra-HD 4K TVs just to display a single photo from this camera — and it snaps a fresh picture of the night sky every 40 seconds.",
            "engine_visual_plan": "3D optical mirror cutaway tracing light rays through 3 curved mirrors onto a 189-CCD focal plane, plus dark-matter gravitational lensing wave visualization.",
            "thumbnail_concept": "3D cutaway glowing telescope lens projecting a starfield grid with '3.2 GIGAPIXEL EYE'.",
            "keywords": ["rubin observatory", "largest camera ever built", "optics explained 3d", "space engineering", "branch education style"],
            "is_primary_pick": False,
        },
        {
            "title": "Why Physicists Just Put 10,000 Atoms in Two Places at Once #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "60-Second Physics Visuals (Shorts)",
            "why_trending_now": "University of Vienna set a record macroscopic Schrödinger's cat milestone using 10,000-atom metallic nanoclusters.",
            "trend_signal_source": "Physics World / Univ. of Vienna Breakthrough",
            "viral_score": 91,
            "rpm_or_reach_angle": "High Viral STEM Discovery Short",
            "opening_hook": "Schrödinger's cat isn't just for single electrons anymore — physicists just sent a 10,000-atom metal nanoparticle through two paths at the exact same time.",
            "engine_visual_plan": "Vertical 9:16 double-slit matter-wave interference pattern building bright fringes from glowing sodium nanoclusters.",
            "thumbnail_concept": "Glowing twin quantum interference rings splitting a metallic cluster with '10,000 ATOMS SPLIT'.",
            "keywords": ["quantum superposition", "schrodingers cat", "physics shorts", "double slit experiment"],
            "is_primary_pick": True,
        },
    ],
    "meridian": [
        {
            "title": "Why the World Is Running Out of Power for AI (The Next Grid Crisis)",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "Global Infrastructure & Logistics",
            "why_trending_now": "High-density 50–100 kW AI racks have triggered a 20–128 week global transformer bottleneck, driving sovereign data-center geography shifts across US, Nordic, Middle East, and India corridors.",
            "trend_signal_source": "Global AI Data Center Energy & Supply Chain Crunch",
            "viral_score": 96,
            "rpm_or_reach_angle": "$10–$15+ US Geopolitics, Energy & B2B RPM",
            "opening_hook": "Big Tech can manufacture millions of AI chips — the hard part is plugging them in. Today, waiting for a single high-voltage grid transformer can take over two years.",
            "engine_visual_plan": "Full-bleed Real Natural Earth US & World vector maps lighting up Northern Virginia, Texas, Ireland, Nordic hydro, Middle East desert & India AI hubs with animated transformer supply-chain routes + Hybrid Nano Banana 3 substation plates & borderless stats.",
            "thumbnail_concept": "Dark cartographic US/World map glowing amber at power-grid bottlenecks with 'AI'S POWER WALL'.",
            "keywords": ["ai data center power crisis", "energy geopolitics", "wendover style", "global supply chain", "transformer shortage"],
            "is_primary_pick": True,
        },
        {
            "title": "How Border Closures Are Rewiring Eurasian Rail & Global Freight Maps",
            "content_type": "long",
            "target_minutes": 7.5,
            "playlist_name": "Geopolitical Chokepoints & Maps",
            "why_trending_now": "Geopolitical rail bottlenecks at Poland-Belarus crossings are forcing cargo onto the Trans-Caspian Middle Corridor and ASEAN maritime detours.",
            "trend_signal_source": "Global Logistics & Eurasian Transit Shifts",
            "viral_score": 89,
            "rpm_or_reach_angle": "$9–$14 US Documentary & Logistics RPM",
            "opening_hook": "When a single rail border crossing shuts down in Eastern Europe, container schedules from Shenzhen to Rotterdam unravel within 72 hours.",
            "engine_visual_plan": "Full-bleed Real Natural Earth Eurasia map comparing the Northern Rail Corridor, Middle Corridor (Kazakhstan -> Caspian -> Turkey), and Suez/Cape sea detours with borderless day-count & cost stats.",
            "thumbnail_concept": "Dark editorial Eurasia map with glowing amber detours around a glowing red border lock: 'THE RAIL DETOUR'.",
            "keywords": ["middle corridor", "eurasian rail logistics", "geopolitics map", "supply chain documentary", "polymatter style"],
            "is_primary_pick": False,
        },
        {
            "title": "Why One County in Virginia Carries 70% of Global Internet Traffic #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "60-Second Map & Business Facts (Shorts)",
            "why_trending_now": "Companion geographic hook tied directly to the US AI data-center power grid surge in Loudoun County, Virginia.",
            "trend_signal_source": "US Digital Infrastructure Geography",
            "viral_score": 93,
            "rpm_or_reach_angle": "High-CTR US Browse & Shorts Hook",
            "opening_hook": "Right outside Washington D.C., one suburban county handles up to 70% of the world's internet traffic — and its power grid is nearly maxed out.",
            "engine_visual_plan": "Vertical 9:16 Natural Earth US East Coast zoom into Northern Virginia with animated fiber-optic cables converging from Europe & US metros.",
            "thumbnail_concept": "Zoomed glowing Virginia map with converging fiber arcs and '70% OF THE INTERNET'.",
            "keywords": ["data center alley", "loudoun county virginia", "internet geography shorts", "wendover shorts"],
            "is_primary_pick": True,
        },
    ],
    "dharmagatha": [
        {
            "title": "जब श्रीकृष्ण ने समय रोक दिया: महाभारत का 45 मिनट का रहस्य! (Gita Jayanti Special)",
            "content_type": "long",
            "target_minutes": 7.5,
            "playlist_name": "Mahabharata Untold Wars & Mysteries",
            "why_trending_now": "Gita Jayanti & Mokshada/Vaikuntha Ekadashi drive one of December's largest devotional search surges across North & South India.",
            "trend_signal_source": "Gita Jayanti & Vaikuntha Ekadashi Calendar Wave",
            "viral_score": 97,
            "rpm_or_reach_angle": "Pan-India Hindi/Hinglish + Massive Tamil & Telugu Regional Dub Surge",
            "opening_hook": "कुरुक्षेत्र के मैदान में लाखों योद्धा शस्त्र उठाए खड़े थे — लेकिन जब श्रीकृष्ण ने गीता सुनाना शुरू किया, तो क्या सच में समय रुक गया था?",
            "engine_visual_plan": "Indian Mythic Comic panels (Amar Chitra Katha style) with locked Krishna & Arjuna on the golden chariot, frozen mid-air arrows, alternating multi-voice character dialogue (Narrator + Krishna + Arjuna), climaxing in Vishwaroop Darshan with Shankhnaad SFX.",
            "thumbnail_concept": "Comic-style cosmic Vishwaroop Shri Krishna towering behind Arjuna's chariot with bold Hindi text 'जब समय रुक गया!'.",
            "keywords": ["gita jayanti", "bhagavad gita rahasya", "vishwaroop darshan", "mahabharata hindi story", "dharmagatha"],
            "is_primary_pick": True,
        },
        {
            "title": "भीष्म पितामह 58 दिन तक बाणों की शय्या पर क्यों रहे? (Makar Sankranti & Uttarayan Rahasya)",
            "content_type": "long",
            "target_minutes": 7.5,
            "playlist_name": "Mahabharata Untold Wars & Mysteries",
            "why_trending_now": "Makar Sankranti / Uttarayan (mid-January) triggers massive Indian searches on Bhishma Pitamah's Ichha Mrityu boon and waiting on the bed of arrows.",
            "trend_signal_source": "Upcoming Makar Sankranti / Uttarayan Festival Wave",
            "viral_score": 95,
            "rpm_or_reach_angle": "Massive Pan-India Festival Traffic (Hindi, Marathi, Telugu, Tamil, Bengali)",
            "opening_hook": "इच्छा मृत्यु का वरदान होने के बाद भी भीष्म पितामह 58 दिनों तक तीरों की शय्या पर क्यों लेटे रहे? इसका रहस्य मकर संक्रांति और उत्तरायण से जुड़ा है।",
            "engine_visual_plan": "Dramatic Mahabharata comic panels with locked Bhishma, Arjuna & Shikhandi, intense bow-twang & howling battlefield wind SFX, multi-voice dialogue between Bhishma & Shri Krishna, ending with golden sunrise Uttarayan liberation.",
            "thumbnail_concept": "Painterly graphic-novel Bhishma on arrow-bed facing golden rising sun with '58 दिन का रहस्य!'.",
            "keywords": ["bhishma pitamah", "makar sankranti story", "uttarayan rahasya", "mahabharata comic hindi", "ichha mrityu"],
            "is_primary_pick": False,
        },
        {
            "title": "कौन हैं भगवान दत्तात्रेय जिनमें समाए हैं ब्रह्मा, विष्णु और महेश? (Dattatreya Jayanti) #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "Festival & Ekadashi Special (Shorts)",
            "why_trending_now": "Dattatreya Jayanti on Margashirsha Purnima creates a sharp devotional surge across Maharashtra, Gujarat, Karnataka, and Hindi-belt YouTube Shorts.",
            "trend_signal_source": "Margashirsha Purnima / Dattatreya Jayanti Calendar",
            "viral_score": 93,
            "rpm_or_reach_angle": "High Hindi + Marathi + Kannada Devotional Shorts Reach",
            "opening_hook": "क्या आप जानते हैं एक ऐसे अवतार के बारे में, जिनके भीतर ब्रह्मा, विष्णु और महादेव तीनों की शक्ति एक साथ विराजमान है?",
            "engine_visual_plan": "Vertical 9:16 mythic comic panels revealing Trimurti aura merging into Lord Dattatreya with temple bells, tanpura drone, and crisp Devanagari kinetic captions.",
            "thumbnail_concept": "Radiant Trimurti halo behind Lord Dattatreya in classic Indian comic art with 'त्रिदेव का अवतार!'.",
            "keywords": ["dattatreya jayanti", "trimurti avatar", "sanatan dharma shorts", "hindu mythology shorts"],
            "is_primary_pick": True,
        },
    ],
}


def _build_offline_fallback_report(
    profile: Dict[str, Any],
    existing_titles: List[str],
    live_signals: List[str],
    focus_hint: str = "",
) -> TrendResearchReport:
    archetype = str(profile.get("archetype") or "core_arc")
    raw_pool = list(_FALLBACK_IDEAS_BY_ARCHETYPE.get(archetype, _FALLBACK_IDEAS_BY_ARCHETYPE["core_arc"]))
    recs: List[TrendTopicRecommendation] = []
    for item in raw_pool:
        if not _is_near_duplicate(item["title"], existing_titles):
            recs.append(TrendTopicRecommendation(**item))
    if not recs and raw_pool:
        recs = [TrendTopicRecommendation(**item) for item in raw_pool]

    return TrendResearchReport(
        channel_id=str(profile.get("channel_id") or ""),
        channel_name=str(profile.get("channel_name") or ""),
        channel_archetype=archetype,
        researched_at=dt.datetime.now(dt.timezone.utc).isoformat(),
        focus_hint=focus_hint.strip(),
        market_summary=(
            f"Curated high-CTR trend slate for {profile.get('channel_name')} ({profile.get('rpm_or_reach')}) "
            f"tailored to {profile.get('reference_channels')}."
        ),
        live_signals_used=live_signals[:10],
        recommendations=recs,
        engine_mode="offline_fallback",
    )


# ==============================================================================
# CORE AI TREND RESEARCHER (LIVE GOOGLE SEARCH + RSS + DB DE-DUPLICATION)
# ==============================================================================
def research_trending_topics_for_channel(
    channel_id: str,
    channel_title: str,
    *,
    db: Any = None,
    config: Optional[OmniStudioConfig] = None,
    focus_hint: str = "",
    num_long: int = 3,
    num_short: int = 2,
    save_to_cache: bool = True,
) -> TrendResearchReport:
    """
    Runs real-time trend research for a single selected channel:
      1. Resolves channel editorial persona, RPM profile, playlists, and visual-engine strengths.
      2. Audits `omni_studio.db` (`projects` + `channel_todo_items`) to guarantee zero duplicate suggestions.
      3. Fetches live RSS headlines (Google Trends US/IN, Hacker News, ScienceDaily, Google News niche feeds).
      4. Calls Gemini Interactions API with `google_search` grounding + strict JSON schema output.
      5. Persists report to SQLite settings cache for instant reload.
    """
    cfg = config or OmniStudioConfig()
    profile = resolve_channel_trend_profile(channel_id, channel_title, db=db)
    existing_titles = collect_existing_channel_topics(channel_id, channel_title, db=db)
    live_signals = fetch_live_trend_signals_for_channel(profile, focus_hint=focus_hint)

    today_str = dt.datetime.now(dt.timezone.utc).strftime("%B %d, %Y")
    playlists = profile.get("playlists") or ["Featured Videos", "Shorts"]
    total_count = max(2, int(num_long) + int(num_short))

    existing_block = (
        "\n".join(f"  - {t}" for t in existing_titles[:45])
        if existing_titles
        else "  (No previous videos yet)"
    )
    signals_block = (
        "\n".join(f"  - {s}" for s in live_signals[:18])
        if live_signals
        else "  (Use Google Search tool directly to gather live current trends)"
    )
    focus_block = (
        f"\nUSER SPECIFIC FOCUS / ANGLE REQUESTED: {focus_hint.strip()}\n"
        if focus_hint.strip()
        else ""
    )

    prompt = (
        f"You are OmniCreator Studio's Senior YouTube Trend Researcher & Packaging Director.\n"
        f"TODAY'S DATE: {today_str}\n\n"
        f"TARGET CHANNEL PROFILE:\n"
        f"- Channel Name: {profile['channel_name']} ({profile.get('handle') or ''})\n"
        f"- Target Market & Audience: {profile['market']}\n"
        f"- Monetization / Reach Goal: {profile['rpm_or_reach']}\n"
        f"- Reference Channels to Emulate: {profile['reference_channels']}\n"
        f"- Language & Tone Rule: {profile['language_instruction']}\n"
        f"- Visual Engine Strengths (MANDATORY FIT): {profile['visual_engine_guide']}\n"
        f"- Available Playlists (pick exact playlist names): {json.dumps(playlists, ensure_ascii=False)}\n"
        f"- Guardrails: {profile['guardrails']}\n"
        f"{focus_block}\n"
        f"LIVE RSS / TREND SIGNALS JUST FETCHED:\n{signals_block}\n\n"
        f"ALREADY PRODUCED OR QUEUED TOPICS (STRICTLY DO NOT REPEAT OR PARAPHRASE THESE):\n{existing_block}\n\n"
        f"YOUR MISSION:\n"
        f"1. Use the `google_search` tool to verify what is actively trending RIGHT NOW around {today_str} in this channel's niche "
        f"(breaking industry news, policy/IRS/Fed updates, viral science/tech breakthroughs, global logistics/energy events, "
        f"or upcoming Indian Hindu festivals/Ekadashis within the next 30 days if this is DharmaGatha).\n"
        f"2. Recommend EXACTLY {total_count} fresh, non-duplicate, high-CTR video ideas:\n"
        f"   - {int(num_long)} Long-Form 16:9 Videos (`content_type='long'`, `target_minutes` around {profile['default_target_minutes']:.1f})\n"
        f"   - {int(num_short)} Standalone 9:16 Shorts (`content_type='short'`, `target_minutes=0.75`)\n"
        f"3. Mark the single strongest Long-Form pick (`is_primary_pick=true`) and the single strongest Short pick (`is_primary_pick=true`).\n"
        f"4. Every idea MUST combine a timely hook happening right now with strong 12-month evergreen search appeal AND look phenomenal "
        f"in this channel's visual engine.\n"
        f"5. Cite the real current event, policy figure, scientific milestone, or calendar date inside `why_trending_now` and `trend_signal_source`. "
        f"NEVER invent fake numbers or wrong festival dates.\n"
        f"Return STRICT JSON matching the TrendResearchReport schema."
    )

    report: Optional[TrendResearchReport] = None
    if cfg.has_valid_gemini_key:
        try:
            client = get_genai_client(cfg.gemini_api_key)
            models_chain = [
                resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash"),
                resolve_current_model(REASONING_FALLBACK_MODEL, "gemini-4-argon"),
                resolve_current_model(SCRIPT_FRONTIER_MODEL, "gemini-4-hydrogen"),
                "gemini-3.5-flash-lite",
            ]
            # De-duplicate model list preserving order
            models_chain = list(dict.fromkeys([m for m in models_chain if m]))
            interaction = call_interaction_with_fallback(
                client,
                models=models_chain,
                max_retries=2,
                input=prompt,
                tools=[{"type": "google_search"}],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": TrendResearchReport.model_json_schema(),
                },
            )
            raw_text = (getattr(interaction, "output_text", None) or "").strip()
            if not raw_text:
                # Fallback extraction from interaction.outputs if output_text is empty
                for _o in (getattr(interaction, "outputs", None) or []):
                    _t = getattr(_o, "text", None)
                    if isinstance(_t, str) and _t.strip():
                        raw_text = _t.strip()
                        break
            if raw_text.startswith("```"):
                raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
                raw_text = re.sub(r"\s*```$", "", raw_text).strip()
            if raw_text:
                parsed = json.loads(raw_text)
                parsed["channel_id"] = str(profile.get("channel_id") or channel_id)
                parsed["channel_name"] = str(profile.get("channel_name") or channel_title)
                parsed["channel_archetype"] = str(profile.get("archetype") or "")
                parsed["researched_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
                parsed["focus_hint"] = focus_hint.strip()
                parsed["engine_mode"] = "gemini_search_grounded"
                if live_signals and not parsed.get("live_signals_used"):
                    parsed["live_signals_used"] = live_signals[:10]

                # Filter any accidental near-duplicates & normalize content_type/minutes
                cleaned_recs: List[Dict[str, Any]] = []
                seen_local: List[str] = list(existing_titles)
                for rec in (parsed.get("recommendations") or []):
                    if not isinstance(rec, dict) or not (rec.get("title") or "").strip():
                        continue
                    r_title = str(rec["title"]).strip()
                    if _is_near_duplicate(r_title, seen_local):
                        continue
                    seen_local.append(r_title)
                    ctype = "short" if str(rec.get("content_type") or "").strip().lower() == "short" else "long"
                    rec["content_type"] = ctype
                    if ctype == "short":
                        rec["target_minutes"] = 0.75
                    else:
                        rec["target_minutes"] = max(4.0, min(10.0, float(rec.get("target_minutes") or profile["default_target_minutes"])))
                    if not (rec.get("playlist_name") or "").strip():
                        rec["playlist_name"] = playlists[-1] if ctype == "short" else playlists[0]
                    cleaned_recs.append(rec)

                if cleaned_recs:
                    parsed["recommendations"] = cleaned_recs
                    report = TrendResearchReport.model_validate(parsed)
        except Exception as exc:
            logger.warning("Gemini live trend research failed for %s (%s); using fallback slate.", channel_title, exc)

    if report is None:
        report = _build_offline_fallback_report(
            profile=profile,
            existing_titles=existing_titles,
            live_signals=live_signals,
            focus_hint=focus_hint,
        )

    if save_to_cache and db is not None and channel_id:
        save_channel_trend_report(db, channel_id, report)

    return report


def research_all_channels_parallel(
    channels: List[Dict[str, Any]],
    *,
    db: Any = None,
    config: Optional[OmniStudioConfig] = None,
    num_long: int = 2,
    num_short: int = 1,
) -> Dict[str, TrendResearchReport]:
    """Runs live trend research concurrently across all selected studio channels (4 US + DharmaGatha)."""
    # Deduplicate channels by channel_id
    unique_chs: List[Tuple[str, str]] = []
    seen_ids: set[str] = set()
    for ch in channels:
        cid = str(ch.get("channel_id") or "").strip()
        ctitle = str(ch.get("channel_title") or "").strip()
        if cid and cid not in seen_ids:
            seen_ids.add(cid)
            unique_chs.append((cid, ctitle))

    if not unique_chs:
        return {}

    results: Dict[str, TrendResearchReport] = {}
    with ThreadPoolExecutor(max_workers=min(5, len(unique_chs))) as pool:
        fut_map = {
            pool.submit(
                research_trending_topics_for_channel,
                cid,
                ctitle,
                db=db,
                config=config,
                num_long=num_long,
                num_short=num_short,
                save_to_cache=True,
            ): cid
            for cid, ctitle in unique_chs
        }
        for fut in as_completed(fut_map):
            cid = fut_map[fut]
            try:
                results[cid] = fut.result()
            except Exception as exc:
                logger.warning("Parallel trend research failed for %s: %s", cid, exc)
    return results


# ==============================================================================
# PERSISTENT SQLITE CACHE & QUEUE INTEGRATION
# ==============================================================================
def save_channel_trend_report(db: Any, channel_id: str, report: TrendResearchReport) -> None:
    if db is None or not (channel_id or "").strip():
        return
    try:
        key = f"{TREND_CACHE_SETTING_PREFIX}{channel_id.strip()}"
        db.set_setting(key, report.model_dump_json())
    except Exception as exc:
        logger.debug("Could not cache trend report for %s: %s", channel_id, exc)


def load_channel_trend_report(db: Any, channel_id: str) -> Optional[TrendResearchReport]:
    if db is None or not (channel_id or "").strip():
        return None
    try:
        key = f"{TREND_CACHE_SETTING_PREFIX}{channel_id.strip()}"
        raw = db.get_setting(key, "")
        if not raw:
            return None
        return TrendResearchReport.model_validate_json(raw)
    except Exception:
        return None


def queue_trend_recommendation_to_todo(
    db: Any,
    channel_id: str,
    rec: TrendTopicRecommendation,
    *,
    status: str = "todo",
) -> Tuple[str, bool]:
    """
    Inserts a TrendTopicRecommendation at the top of `channel_todo_items` for `channel_id`.
    Returns `(todo_id, created_new)` — if an identical title is already in the queue, returns existing ID.
    """
    existing = db.list_channel_todos(channel_id)
    target_norm = _normalize_title_key(rec.title)
    for row in existing:
        if _normalize_title_key(str(row.get("title") or "")) == target_norm:
            return str(row["id"]), False

    min_prio = min((int(r.get("priority_order") or 0) for r in existing), default=1)
    notes_parts: List[str] = []
    if rec.why_trending_now:
        notes_parts.append(f"Trend: {rec.why_trending_now}")
    if rec.engine_visual_plan:
        notes_parts.append(f"Visuals: {rec.engine_visual_plan}")
    notes_txt = " | ".join(notes_parts)[:360]

    tid = db.upsert_channel_todo(
        channel_id=channel_id,
        playlist_name=rec.playlist_name or "General",
        title=rec.title.strip(),
        content_type=rec.content_type,
        target_minutes=0.75 if rec.content_type == "short" else float(rec.target_minutes or 7.5),
        priority_order=min_prio - 1,
        status=status,
        notes=notes_txt,
    )
    return tid, True
