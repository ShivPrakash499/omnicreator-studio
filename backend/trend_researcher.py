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
        "market": "Broad US Everyday Tech & AI Curiosity Viewers (Grade 6–8 Plain-English Clarity, Zero B2B DevOps Jargon)",
        "language_instruction": "Strict native US English, crisp Cleo Abram / Fireship / Veritasium everyday-curiosity tone. NEVER pitch niche B2B DevOps/DBA internals (no Kafka, B-Tree, KV-cache, S3, Redis, TLS, or MCP protocol internals).",
        "visual_engine_guide": (
            "0-credit 2K realistic dark-cinema Flow MCP backdrops (`scrim: 0.20–0.24`) + clean borderless/translucent HUD overlays "
            "showing everyday tech mechanisms (tap-to-pay journeys, streaming boxes, phone battery cells, AI image pixels) with ZERO code cards or formulas."
        ),
        "search_queries": [
            "everyday technology mystery how apps AI smartphones actually work viral explainer news",
            "consumer AI mistake smartphone battery streaming payments Wi-Fi everyday curiosity trend",
        ],
        "rss_feeds": [
            ("Google Trends US", "https://trends.google.com/trending/rss?geo=US"),
            ("US Consumer Tech & AI", "https://news.google.com/rss/search?q=smartphone+battery+OR+ChatGPT+mistake+OR+Netflix+streaming+OR+Apple+Pay+tech&hl=en-US&gl=US&ceid=US:en"),
            ("Hacker News Popular", "https://hnrss.org/frontpage?count=8"),
        ],
        "guardrails": (
            "STRICT CONSUMER-FIRST RULE: Pitch mass-appeal everyday tech & AI mysteries that 100M+ ordinary smartphone/internet users care about "
            "(e.g. why AI struggles with hands, how tap-to-pay works in 0.2s, why phone batteries degrade after 80%). "
            "NEVER pitch enterprise B2B software engineering internals (no SQL B-Trees, Kafka, Redis, S3 buckets, CVEs, RSA/PQC, or KV-cache)."
        ),
    },
    "trading_titans": {
        "archetype": "macrocurve",
        "market": "Everyday US Working Adults 22–55 (Paychecks, First $100K, Rent vs. Buy, Mortgages & Simple Wealth Math)",
        "language_instruction": "Strict native US English, warm Plain Bagel everyday clarity. Zero dense IRS Section numbers, FICA/IRMAA acronyms, or central-bank QE/QT balance-sheet jargon.",
        "visual_engine_guide": (
            "0-credit 2K realistic dark-cinema Flow MCP photography + clean borderless animated compound snowball curves, "
            "Rent-vs-Buy comparisons, simple paycheck tax buckets, and mortgage principal-vs-interest visuals."
        ),
        "search_queries": [
            "US cost of living rent vs buy home mortgage payment first 100k savings math news",
            "everyday personal finance paycheck tax brackets credit card debt compound interest trend",
        ],
        "rss_feeds": [
            ("US Everyday Money & Housing", "https://news.google.com/rss/search?q=US+mortgage+rates+OR+rent+vs+buy+OR+credit+card+debt+OR+retirement+savings&hl=en-US&gl=US&ceid=US:en"),
            ("US Cost of Living & Paychecks", "https://news.google.com/rss/search?q=US+cost+of+living+OR+inflation+groceries+OR+401k+savings+average&hl=en-US&gl=US&ceid=US:en"),
            ("Google Trends US", "https://trends.google.com/trending/rss?geo=US"),
        ],
        "guardrails": (
            "STRICT EVERYDAY MONEY & YMYL RULE: Focus on relatable household money decisions ($100 extra on mortgage, first $100K snowball, "
            "rent vs buy a $400K home, tax-bracket myths). NEVER pitch obscure high-earner tax code cliffs (Section 603, FICA/IRMAA, Mega Backdoor, HSA loopholes), "
            "central-bank QE/QT flowcharts, or get-rich-quick trading/crypto."
        ),
    },
    "topperlab": {
        "archetype": "vectorlab",
        "market": "Broad US & Global Everyday Science & 'How Things Work' Curiosity Viewers (Zero Raw Equations!)",
        "language_instruction": "Strict native US English, wonder-driven Veritasium / Branch Education everyday-machine clarity. ZERO raw equations, Greek letters, or college math titles.",
        "visual_engine_guide": (
            "0-credit 2K realistic dark-cinema Flow MCP close-up photography + clean 3D cutaway pointers and borderless HUD callouts "
            "(airplane windows, noise-canceling headphones, microwave mesh, induction stoves, wireless chargers) — ZERO formula cards!"
        ),
        "search_queries": [
            "how everyday machines work physics mystery airplane window noise canceling microwave explained",
            "surprising engineering secret everyday objects space science breakthrough plain english",
        ],
        "rss_feeds": [
            ("ScienceDaily Top Science", "https://www.sciencedaily.com/rss/top/science.xml"),
            ("Everyday Science & Space News", "https://news.google.com/rss/search?q=how+things+work+science+OR+NASA+discovery+OR+battery+breakthrough+OR+aviation+engineering&hl=en-US&gl=US&ceid=US:en"),
            ("Google Trends US", "https://trends.google.com/trending/rss?geo=US"),
        ],
        "guardrails": (
            "STRICT EVERYDAY CURIOSITY & ZERO-MATH RULE: Prioritize physical everyday marvels viewers touch or see in real life "
            "(airplane window hole, microwave door mesh, headphones erasing sound, wireless charging). NEVER pitch abstract college math "
            "(Fourier epicycles, Shor's lattice math, Bond numbers) or school exam topics."
        ),
    },
    "historic": {
        "archetype": "meridian",
        "market": "Broad US Map, Travel, Geography & Everyday Global Economics Viewers",
        "language_instruction": "Strict native US English, gripping RealLifeLore / Johnny Harris map-mystery storytelling. Avoid B2B corporate M&A or semiconductor lithography equipment jargon.",
        "visual_engine_guide": (
            "Real Natural Earth 110m Vector World/US/Regional Maps with glowing corridors + 0-credit 2K realistic dark-cinema Flow MCP "
            "documentary plates (`scrim: 0.20–0.24`) & BIG borderless `drawCinemaStat` typography (STRICTLY NO opaque boxes!)."
        ),
        "search_queries": [
            "geography map mystery missing bridge invisible population line canal flight route explained",
            "global shipping canal drought megaproject tunnel border anomaly everyday prices news",
        ],
        "rss_feeds": [
            ("Geography, Travel & Infrastructure", "https://news.google.com/rss/search?q=Panama+Canal+OR+undersea+tunnel+bridge+OR+airline+flight+routes+OR+power+grid+geography&hl=en-US&gl=US&ceid=US:en"),
            ("Global Trade & Everyday Prices", "https://news.google.com/rss/search?q=shipping+chokepoint+grocery+prices+OR+overnight+delivery+logistics+OR+undersea+internet+cable&hl=en-US&gl=US&ceid=US:en"),
            ("Google Trends US", "https://trends.google.com/trending/rss?geo=US"),
        ],
        "guardrails": (
            "Prioritize counter-intuitive map mysteries and tangible real-world geography (why no bridge crosses Gibraltar, why 80% of Americans live east of one line, "
            "how one Panama lake affects grocery prices). Avoid B2B semiconductor lithography/CUDA jargon or exact repeats of #1 Wendover titles."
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
            "title": "Why AI Still Can't Draw Hands or Text Perfectly",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "Everyday AI & Tech Mysteries",
            "why_trending_now": "Millions of everyday users test AI image and video generators weekly and instantly notice extra fingers and garbled storefront text.",
            "trend_signal_source": "Viral Consumer AI Curiosity",
            "viral_score": 96,
            "rpm_or_reach_angle": "$10–$18+ Broad US Consumer Tech & AI RPM",
            "opening_hook": "AI can paint a photorealistic astronaut riding a horse in two seconds — yet ask it to hold a coffee mug or spell 'OPEN' on a diner sign, and things get weird fast.",
            "engine_visual_plan": "2K realistic dark-cinema Flow MCP photography with translucent reticle pointers showing flat pixel-neighbor guessing vs real 3D finger-bone occlusion.",
            "thumbnail_concept": "Hyper-real glowing AI hand holding a coffee mug with 6 fingers + stacked 'WHY AI' / 'FAILS HANDS'.",
            "keywords": ["why ai cant draw hands", "how ai images work", "ai mistakes explained", "everyday tech explained", "corearc system"],
            "is_primary_pick": True,
        },
        {
            "title": "What Happens in the 0.2 Seconds After You Tap \"Pay\"",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "How Everyday Apps Actually Work",
            "why_trending_now": "Contactless tap-to-pay now dominates US checkout counters, sparking massive everyday curiosity about how 200ms prevents card cloning.",
            "trend_signal_source": "Everyday Digital Payments Search Wave",
            "viral_score": 93,
            "rpm_or_reach_angle": "$12–$18 US Fintech & Consumer Tech RPM",
            "opening_hook": "From the moment your phone touches the coffee-shop reader to the green checkmark beep, only two-tenths of a second pass — yet your real card number never leaves your pocket.",
            "engine_visual_plan": "2K realistic coffee-shop tap-to-pay photography + borderless millisecond counter tracing the disposable disguise token across bank fraud checks.",
            "thumbnail_concept": "Close-up glowing phone tap on payment terminal with stacked '0.2 SECONDS' / 'HIDDEN PATH'.",
            "keywords": ["tap to pay explained", "how apple pay works", "contactless payment security", "how tech works"],
            "is_primary_pick": False,
        },
        {
            "title": "Why Charging Your Phone From 80% to 100% Takes So Long #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "Tech Secrets in 45 Seconds (Shorts)",
            "why_trending_now": "Smartphone 80%-charge-limit toggles in iOS and Android have everyone asking why the last 20% crawls.",
            "trend_signal_source": "Smartphone Battery Search Spike",
            "viral_score": 94,
            "rpm_or_reach_angle": "High-Retention 45s US Bridge Short -> Phone Battery Long Video",
            "opening_hook": "Your phone rockets from dead to 80% in half an hour — so why does that final 20% suddenly crawl like rush-hour traffic?",
            "engine_visual_plan": "Vertical 9:16 2K realistic glowing battery cutaway + stadium parking-lot analogy + TAP FULL VIDEO ABOVE TITLE CTA.",
            "thumbnail_concept": "Glowing smartphone battery stuck at 80% with 'THE 80% WALL'.",
            "keywords": ["phone battery 80 percent", "fast charging explained", "tech shorts", "smartphone tips"],
            "is_primary_pick": True,
        },
    ],
    "macrocurve": [
        {
            "title": "Why Your First $100,000 Takes 7.8 Years (And the Next $100K Takes 3)",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "Compound Wealth Visualized",
            "why_trending_now": "Everyday US savers searching for realistic milestone timelines as compound growth outpaces paycheck deposits.",
            "trend_signal_source": "Evergreen #1 US Personal Finance Search Query",
            "viral_score": 96,
            "rpm_or_reach_angle": "$16–$28+ US Personal Finance & Brokerage CPM",
            "opening_hook": "Saving your first $100,000 feels painfully slow — yet mathematically, going from $0 to $100K takes almost as much effort as going from $100K to $400K.",
            "engine_visual_plan": "2K realistic dark-cinema banking/desk photography + clean borderless snowball crossover curve at $750/month showing when growth beats deposits.",
            "thumbnail_concept": "Stacked '$0 → $100K' / '7.8 YEARS' in giant white + gold left-column type over dark wealth curve.",
            "keywords": ["first 100k", "compound interest explained", "how to save 100k", "personal finance math", "macrocurve finance"],
            "is_primary_pick": True,
        },
        {
            "title": "Rent vs. Buy a $400,000 Home: The Honest 10-Year Math",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "Everyday Housing & Debt Math",
            "why_trending_now": "High US home prices and ~6.5–7% mortgage rates make Rent-vs-Buy the #1 dinner-table money debate in America.",
            "trend_signal_source": "US Housing Affordability Debate",
            "viral_score": 94,
            "rpm_or_reach_angle": "$15–$26+ US Mortgage & Banking CPM",
            "opening_hook": "Everyone tells you renting is 'throwing money away' — until you add up how much a $400,000 mortgage actually sends to the bank, county taxes, and roof repairs in decade one.",
            "engine_visual_plan": "2K realistic American suburban home twilight backdrop + honest side-by-side 10-year net-worth scoreboard with zero jargon.",
            "thumbnail_concept": "Illuminated suburban house split cleanly with stacked 'RENT VS BUY' / '$400K MATH'.",
            "keywords": ["rent vs buy", "400k house mortgage", "is buying a house worth it", "housing math", "personal finance"],
            "is_primary_pick": False,
        },
        {
            "title": "Why Paying $100 Extra on Your Mortgage Saves $48,000 #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "60-Second Money Math (Shorts)",
            "why_trending_now": "Homeowners looking for painless ways to shave years off 6–7% mortgages without refinancing.",
            "trend_signal_source": "US Homeowner Search Trend",
            "viral_score": 93,
            "rpm_or_reach_angle": "High-Retention 45s Bridge Short -> Mortgage Math Long Video",
            "opening_hook": "On a brand-new 30-year mortgage, nearly 80 cents of every dollar you pay goes straight to bank interest — here's why adding just $100 breaks that math.",
            "engine_visual_plan": "Vertical 9:16 2K realistic home backdrop + principal-vs-interest bar shrinking by 4.5 years + TAP FULL VIDEO ABOVE TITLE CTA.",
            "thumbnail_concept": "Bold '$100 EXTRA' / 'SAVES $48K' over dark home silhouette.",
            "keywords": ["pay off mortgage early", "extra mortgage payment", "money math shorts", "personal finance shorts"],
            "is_primary_pick": True,
        },
    ],
    "vectorlab": [
        {
            "title": "Why Airplane Windows Have That Tiny Hole at the Bottom",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "How Everyday Machines Work",
            "why_trending_now": "High-curiosity travel & engineering mystery that every airline passenger has stared at from 35,000 feet.",
            "trend_signal_source": "Evergreen High-CTR Everyday Engineering Search",
            "viral_score": 96,
            "rpm_or_reach_angle": "$9–$15 US STEM & Aviation Curiosity RPM",
            "opening_hook": "Next time you sit in a window seat at 35,000 feet, look closely at the bottom of the glass — there's a tiny hole punched right into the window separating you from minus-60-degree air.",
            "engine_visual_plan": "2K realistic dark-cinema airplane cabin window macro photography + clean 3-pane pressure cutaway pointers (zero equations!).",
            "thumbnail_concept": "Macro glowing airplane window at twilight pointing to the tiny breather hole with stacked 'TINY HOLE' / 'SAVES PLANES'.",
            "keywords": ["airplane window hole", "how airplanes work", "everyday engineering explained", "vectorlab 3d"],
            "is_primary_pick": True,
        },
        {
            "title": "How Noise-Canceling Headphones Erase Sound Before You Hear It",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "How Everyday Machines Work",
            "why_trending_now": "AirPods and over-ear ANC headphones are worn daily by tens of millions who wonder how playing MORE sound creates silence.",
            "trend_signal_source": "Consumer Audio & Physics Curiosity",
            "viral_score": 93,
            "rpm_or_reach_angle": "$10–$15 US Consumer Electronics & STEM RPM",
            "opening_hook": "Noise-canceling headphones don't block jet-engine roar with thick foam — they actually play a secret second sound straight into your ear that makes both sounds vanish.",
            "engine_visual_plan": "2K realistic headphone cutaway photography + water-ripple mirror-wave cancellation visual with zero equations.",
            "thumbnail_concept": "Glowing cutaway over-ear headphone colliding red & cyan sound ripples with stacked 'ANTI-SOUND' / 'EXPLAINED'.",
            "keywords": ["how noise canceling works", "active noise cancellation explained", "everyday physics", "how headphones work"],
            "is_primary_pick": False,
        },
        {
            "title": "Why Microwaves Can't Escape That Tiny Door Mesh #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "60-Second Science Secrets (Shorts)",
            "why_trending_now": "Universal kitchen curiosity question with an instant visual 'aha!' payoff in 45 seconds.",
            "trend_signal_source": "Everyday Physics Shorts Viral Pattern",
            "viral_score": 94,
            "rpm_or_reach_angle": "High-Retention 45s Bridge Short -> Microwave Door Long Video",
            "opening_hook": "Ever wonder why your microwave door has that black metal honeycomb sheet instead of plain clear glass?",
            "engine_visual_plan": "Vertical 9:16 2K realistic glowing microwave door close-up comparing 5-inch heating waves to 2mm metal holes + TAP FULL VIDEO ABOVE TITLE CTA.",
            "thumbnail_concept": "Macro glowing microwave door mesh bouncing golden waves with '5-INCH WAVES'.",
            "keywords": ["microwave door mesh", "everyday physics shorts", "how microwaves work", "science shorts"],
            "is_primary_pick": True,
        },
    ],
    "meridian": [
        {
            "title": "Why the World Is Running Out of Power for AI (The Next Grid Crisis)",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "Hidden Megaprojects & Chokepoints",
            "why_trending_now": "Massive new data centers are hitting multi-year power-grid waiting lists across Virginia, Texas, and Europe, reshaping electricity bills.",
            "trend_signal_source": "US Power Grid & AI Energy Bottleneck",
            "viral_score": 95,
            "rpm_or_reach_angle": "$10–$15+ US Energy & Geography RPM",
            "opening_hook": "Tech companies can buy millions of AI chips — the hard part is finding enough electricity to plug them in without overloading local town power grids.",
            "engine_visual_plan": "Natural Earth US & World maps lighting up Virginia, Texas, and Nordic hydro corridors + 2K realistic substation photography & borderless stats.",
            "thumbnail_concept": "Dark US map glowing amber at power bottlenecks with stacked 'OUT OF' / 'POWER'.",
            "keywords": ["ai power grid", "us electricity demand", "energy geography", "meridian brief"],
            "is_primary_pick": True,
        },
        {
            "title": "Why No Bridge Crosses the 9-Mile Strait of Gibraltar (Yet)",
            "content_type": "long",
            "target_minutes": 8.0,
            "playlist_name": "Everyday Map Mysteries",
            "why_trending_now": "Spain and Morocco's 2030 World Cup co-hosting revived global fascination with why a 9-mile gap still has zero bridge.",
            "trend_signal_source": "2030 Gibraltar Undersea Tunnel Engineering Assessment",
            "viral_score": 96,
            "rpm_or_reach_angle": "$9–$14 US Travel, Megaprojects & Geography RPM",
            "opening_hook": "On a clear afternoon in southern Spain, you can literally see the mountains of Africa just nine miles away — yet we've built 100-mile bridges elsewhere and still zero across this gap.",
            "engine_visual_plan": "Natural Earth Strait of Gibraltar zoom + 2K realistic aerial strait photography showing the 3,000-foot underwater canyon and two-way currents.",
            "thumbnail_concept": "Dark-cinema aerial map of Spain & Morocco 9-mile gap with stacked 'ONLY 9 MILES' / 'NO BRIDGE?'.",
            "keywords": ["strait of gibraltar bridge", "europe to africa tunnel", "map mysteries", "geography explained"],
            "is_primary_pick": True,
        },
        {
            "title": "Why 80% of Americans Live on One Side of This Invisible Map Line #Shorts",
            "content_type": "short",
            "target_minutes": 0.75,
            "playlist_name": "60-Second Map Mysteries (Shorts)",
            "why_trending_now": "Classic high-retention US map anomaly that hooks American viewers within 2 seconds.",
            "trend_signal_source": "US Night-Lights & 100th Meridian Geography",
            "viral_score": 94,
            "rpm_or_reach_angle": "High-Retention 45s US Bridge Short -> 100th Meridian Long Video",
            "opening_hook": "Draw one straight line right down the middle of the United States, and nearly four out of five Americans live on the eastern half — here's the invisible weather wall behind it.",
            "engine_visual_plan": "Vertical 9:16 Natural Earth US night-lights split down the 100th Meridian + Rocky Mountain rain-shadow visual + TAP FULL VIDEO ABOVE TITLE CTA.",
            "thumbnail_concept": "Glowing US night-lights map split by a bright gold line with '80% LIVE HERE'.",
            "keywords": ["us population map", "100th meridian", "geography shorts", "us map mysteries"],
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
