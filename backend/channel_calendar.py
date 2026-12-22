"""
OMNI STUDIO — Per-Channel Monthly YouTube Strategy Calendar (`backend/channel_calendar.py`)
===========================================================================================
Builds and tracks high-consistency monthly publishing schedules for each YouTube channel
(default strategy: 1 Long-Form video per week + 10 Shorts per week across all 7 days),
tracking `planned`, `published`, and `skipped` slots with automatic consistency metrics.
"""

from __future__ import annotations

import calendar
import datetime
import json
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from backend.channel_blueprints import match_blueprint_for_channel
from backend.config import (
    FAST_AGENT_MODEL,
    REASONING_FALLBACK_MODEL,
    SCRIPT_FRONTIER_MODEL,
    SUPPORTED_NICHES,
    OmniStudioConfig,
    call_interaction_with_fallback,
    get_genai_client,
    resolve_current_model,
)
from storage.db import OmniDatabase

logger = logging.getLogger("omni_studio.channel_calendar")

IST_TZ = ZoneInfo("Asia/Kolkata")
US_EASTERN_TZ = ZoneInfo("America/New_York")


def resolve_channel_publish_region(
    channel_id: str = "",
    channel_title: str = "",
    *,
    country: str = "",
    language_tone: str = "",
    niche: str = "",
) -> str:
    """
    Determines the target audience region (`'US'` or `'IN'`) for peak YouTube/Meta publish timing.
    Priority: explicit channel profile country -> channel blueprint -> language/title/niche heuristics.
    """
    c_norm = (country or "").strip().upper()
    if c_norm in ("US", "USA", "UNITED STATES", "CA", "UK", "GB"):
        return "US"
    if c_norm in ("IN", "IND", "INDIA"):
        return "IN"

    bp = match_blueprint_for_channel(channel_id, channel_title) or {}
    bp_key = str(bp.get("blueprint_key") or "").strip().lower()
    bp_country = str(bp.get("country") or "").strip().upper()
    if bp_country in ("US", "USA"):
        return "US"
    if bp_country in ("IN", "IND"):
        return "IN"
    if bp_key in ("core_arc", "macrocurve", "vectorlab", "meridian"):
        return "US"
    if bp_key == "dharmagatha":
        return "IN"

    blob = f"{channel_title} {language_tone} {niche}".lower()
    if any(
        tok in blob
        for tok in (
            "dharmagatha",
            "धर्मगाथा",
            "hindi",
            "hinglish",
            "tamil",
            "telugu",
            "bengali",
            "marathi",
            "india",
            "devotional",
            "mytholog",
        )
    ):
        return "IN"
    return "US"


def get_recommended_publish_schedule(
    channel_id: str = "",
    channel_title: str = "",
    *,
    country: str = "",
    language_tone: str = "",
    niche: str = "",
    is_short: bool = False,
    short_slot_index: int = 0,
    now_utc: Optional[datetime.datetime] = None,
    min_lead_minutes: int = 45,
) -> Dict[str, Any]:
    """
    Computes the highest-engagement default publish Date & Time (converted accurately to IST
    with automatic US EDT/EST Daylight Saving handling!) tailored to the channel's target region:

    - **US Channels (`America/New_York`):**
      - Long Video (16:9): **11:30 AM ET** (East Coast lunch + West Coast 8:30 AM + UK/EU 4:30 PM overlap)
      - Short #1 (Hook):   **1:30 PM ET** (+2h after Long Video to funnel lunch/afternoon scroll)
      - Short #2 (Detail 1): **Next day 12:00 PM ET** (US lunch peak)
      - Short #3 (Detail 2): **Day +2 at 5:00 PM ET** (US after-work evening commute peak)
    - **India Channels (`Asia/Kolkata`):**
      - Long Video (16:9): **7:00 PM IST** (India prime evening devotional & family watch peak)
      - Short #1 (Hook):   **8:30 PM IST** (Prime dinner/post-dinner Shorts & Reels surge, +90m after Long)
      - Short #2 (Detail 1): **Next day 7:30 AM IST** (Morning devotional / Suprabhat commute peak)
      - Short #3 (Detail 2): **Next day 8:30 PM IST** (Second prime evening Shorts peak)
    """
    region = resolve_channel_publish_region(
        channel_id=channel_id,
        channel_title=channel_title,
        country=country,
        language_tone=language_tone,
        niche=niche,
    )
    ref_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=datetime.timezone.utc)

    slot_idx = max(0, int(short_slot_index or 0))

    if region == "US":
        target_tz = US_EASTERN_TZ
        flag = "🇺🇸"
        region_name = "US Eastern"
        if not is_short:
            target_h, target_m, day_offset = 11, 30, 0
            reason = "US East Coast lunch + West Coast 8:30 AM + EU evening 3-continent peak"
        elif slot_idx == 0:
            target_h, target_m, day_offset = 13, 30, 0
            reason = "US lunch/afternoon Reels & Shorts surge (+2h after Long Video funnel)"
        elif slot_idx == 1:
            target_h, target_m, day_offset = 12, 0, 1
            reason = "Day +1 US lunch break peak (Detail Short #1)"
        else:
            target_h, target_m, day_offset = 17, 0, min(slot_idx, 3)
            reason = f"Day +{min(slot_idx, 3)} US after-work evening scroll peak (Detail Short #{slot_idx})"
    else:
        target_tz = IST_TZ
        flag = "🇮🇳"
        region_name = "India IST"
        if not is_short:
            target_h, target_m, day_offset = 19, 0, 0
            reason = "India prime evening family & devotional watch-time peak"
        elif slot_idx == 0:
            target_h, target_m, day_offset = 20, 30, 0
            reason = "India prime dinner/post-dinner Shorts & Reels peak (+90m after Long Video)"
        elif slot_idx == 1:
            target_h, target_m, day_offset = 7, 30, 1
            reason = "Day +1 India morning devotional / commute Shorts peak (Detail Short #1)"
        else:
            target_h, target_m, day_offset = 20, 30, min(slot_idx, 3)
            reason = f"Day +{min(slot_idx, 3)} India prime evening Shorts peak (Detail Short #{slot_idx})"

    now_target = ref_utc.astimezone(target_tz)
    base_date = now_target.date() + datetime.timedelta(days=day_offset)
    cand_target = datetime.datetime(
        base_date.year,
        base_date.month,
        base_date.day,
        target_h,
        target_m,
        tzinfo=target_tz,
    )
    min_allowed_utc = ref_utc + datetime.timedelta(minutes=max(10, int(min_lead_minutes)))
    while cand_target.astimezone(datetime.timezone.utc) < min_allowed_utc:
        cand_target = cand_target + datetime.timedelta(days=1)

    cand_ist = cand_target.astimezone(IST_TZ)
    cand_utc = cand_target.astimezone(datetime.timezone.utc)
    tz_abbr = cand_target.tzname() or ("ET" if region == "US" else "IST")
    local_time_label = cand_target.strftime("%I:%M %p").lstrip("0") + f" {tz_abbr}"
    ist_time_label = cand_ist.strftime("%H:%M IST")
    if region == "US":
        summary_badge = f"{flag} US Peak Strategy: **{local_time_label}** = **{ist_time_label}** ({reason})"
    else:
        summary_badge = f"{flag} India Peak Strategy: **{local_time_label}** ({reason})"

    return {
        "region": region,
        "region_name": region_name,
        "flag": flag,
        "date_ist": cand_ist.date(),
        "time_ist": datetime.time(cand_ist.hour, cand_ist.minute),
        "time_ist_str": cand_ist.strftime("%H:%M"),
        "local_time_label": local_time_label,
        "utc_iso": cand_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reason": reason,
        "summary_badge": summary_badge,
    }


def get_channel_calendar_default_times(
    channel_id: str = "",
    channel_title: str = "",
    *,
    country: str = "",
    language_tone: str = "",
    niche: str = "",
    now_utc: Optional[datetime.datetime] = None,
) -> Tuple[str, Tuple[str, str], str]:
    """Returns `(long_time_ist, (short1_time_ist, short2_time_ist), region)` for Monthly Strategy Calendar."""
    long_rec = get_recommended_publish_schedule(
        channel_id, channel_title, country=country, language_tone=language_tone, niche=niche, is_short=False, now_utc=now_utc
    )
    s1_rec = get_recommended_publish_schedule(
        channel_id, channel_title, country=country, language_tone=language_tone, niche=niche, is_short=True, short_slot_index=1, now_utc=now_utc
    )
    s2_rec = get_recommended_publish_schedule(
        channel_id, channel_title, country=country, language_tone=language_tone, niche=niche, is_short=True, short_slot_index=0, now_utc=now_utc
    )
    return long_rec["time_ist_str"], (s1_rec["time_ist_str"], s2_rec["time_ist_str"]), long_rec["region"]


def generate_monthly_youtube_schedule(
    db: OmniDatabase,
    channel_id: str,
    year: int,
    month: int,
    *,
    weekly_long_count: int = 1,
    weekly_shorts_count: int = 10,
    long_day_of_week: int = 6,  # 0=Mon ... 6=Sun (Sunday peak evening)
    long_time_ist: str = "18:30",
    shorts_times_ist: Sequence[str] = ("12:30", "19:30"),
    default_niche: str = "",
    overwrite_planned: bool = False,
) -> List[Dict[str, Any]]:
    """
    Creates a realistic monthly YouTube consistency calendar for `channel_id`:
    - Default strategy: `1` Long-Form video/week (e.g., Sunday 18:30 IST)
      + `10` Shorts/week distributed cleanly across the week's days (1-2 Shorts/day).
    - Never deletes already `published` or `skipped` history.
    """
    cid = (channel_id or "").strip()
    if not cid:
        raise ValueError("channel_id is required to generate a schedule")
    year_i = int(year)
    month_i = max(1, min(12, int(month)))
    month_key = f"{year_i:04d}-{month_i:02d}"

    if overwrite_planned:
        db.delete_planned_calendar_slots(cid, month_key)

    existing = db.list_channel_calendar_slots(cid, month_key)
    existing_keys = {
        (s["scheduled_date"], s["scheduled_time_ist"], s["content_type"])
        for s in existing
    }

    cal = calendar.Calendar(firstweekday=0)  # Monday start weeks
    month_weeks = [
        [d for d in wk if d.month == month_i]
        for wk in cal.monthdatescalendar(year_i, month_i)
    ]
    month_weeks = [wk for wk in month_weeks if wk]

    niche_hint = f"[{default_niche}] " if default_niche else ""
    t_s1 = shorts_times_ist[0] if shorts_times_ist else "12:30"
    t_s2 = shorts_times_ist[1] if len(shorts_times_ist) > 1 else "19:30"

    long_counter = 1
    short_counter = 1
    w_long = max(0, min(7, int(weekly_long_count)))
    w_shorts = max(0, min(21, int(weekly_shorts_count)))

    for wk_idx, days in enumerate(month_weeks, start=1):
        # Scale targets proportionally for partial edge weeks (e.g., 2-3 days in week 1 or 5)
        scale = len(days) / 7.0
        target_longs = w_long if len(days) >= 5 else (1 if (w_long >= 1 and any(d.weekday() == long_day_of_week for d in days)) else 0)
        target_shorts = int(round(w_shorts * scale)) if len(days) < 7 else w_shorts

        # 1. Place Long-Form video slot(s) on preferred day first, then spread if >1/wk
        long_days: List[datetime.date] = []
        pref_day = next((d for d in days if d.weekday() == long_day_of_week), None)
        if pref_day and target_longs >= 1:
            long_days.append(pref_day)
        step = max(1, len(days) // max(1, target_longs))
        for d in days[::step]:
            if len(long_days) >= target_longs:
                break
            if d not in long_days:
                long_days.append(d)

        for d in sorted(long_days):
            ds = d.isoformat()
            k = (ds, long_time_ist, "long")
            if k not in existing_keys:
                db.upsert_channel_calendar_slot(
                    channel_id=cid,
                    month_key=month_key,
                    scheduled_date=ds,
                    scheduled_time_ist=long_time_ist,
                    content_type="long",
                    title_idea=f"{niche_hint}Week {wk_idx} Tentpole Long Video #{long_counter}",
                    status="planned",
                    notes="Weekly tentpole deep-dive (5–8 min) + pinned Short funnel",
                )
                existing_keys.add(k)
            long_counter += 1

        # 2. Distribute Shorts across the week (first 1/day round-robin, then evening slot #2)
        placed_s = 0
        pass_num = 0
        while placed_s < target_shorts and pass_num < 3:
            slot_time = t_s1 if pass_num == 0 else (t_s2 if pass_num == 1 else "21:15")
            for d in days:
                if placed_s >= target_shorts:
                    break
                ds = d.isoformat()
                k = (ds, slot_time, "short")
                if k not in existing_keys:
                    db.upsert_channel_calendar_slot(
                        channel_id=cid,
                        month_key=month_key,
                        scheduled_date=ds,
                        scheduled_time_ist=slot_time,
                        content_type="short",
                        title_idea=f"{niche_hint}Viral Short #{short_counter}",
                        status="planned",
                        notes="Linked Hook Short / OpenShorts / Reel Miner 9:16",
                    )
                    existing_keys.add(k)
                placed_s += 1
                short_counter += 1
            pass_num += 1

    return db.list_channel_calendar_slots(cid, month_key)


def compute_calendar_consistency_stats(
    slots: Sequence[Dict[str, Any]],
    *,
    today_iso: Optional[str] = None,
) -> Dict[str, Any]:
    """Computes published/skipped/planned & consistency % metrics for a channel's monthly calendar."""
    today_s = (today_iso or datetime.date.today().isoformat()).strip()[:10]
    longs = [s for s in slots if s.get("content_type") == "long"]
    shorts = [s for s in slots if s.get("content_type") == "short"]

    long_pub = sum(1 for s in longs if s.get("status") == "published")
    long_skip = sum(1 for s in longs if s.get("status") == "skipped")
    long_plan = sum(1 for s in longs if s.get("status") == "planned")

    short_pub = sum(1 for s in shorts if s.get("status") == "published")
    short_skip = sum(1 for s in shorts if s.get("status") == "skipped")
    short_plan = sum(1 for s in shorts if s.get("status") == "planned")

    total_slots = len(slots)
    total_pub = long_pub + short_pub
    total_skip = long_skip + short_skip
    due_slots = [s for s in slots if str(s.get("scheduled_date") or "") <= today_s]
    due_pub = sum(1 for s in due_slots if s.get("status") == "published")
    overdue_planned = sum(1 for s in due_slots if s.get("status") == "planned")

    denom = len(due_slots) if due_slots else total_slots
    consistency_pct = int(round(((due_pub if due_slots else total_pub) / float(max(1, denom))) * 100)) if denom > 0 else 0

    return {
        "total_slots": total_slots,
        "total_published": total_pub,
        "total_skipped": total_skip,
        "total_planned": long_plan + short_plan,
        "long_total": len(longs),
        "long_published": long_pub,
        "long_skipped": long_skip,
        "long_planned": long_plan,
        "shorts_total": len(shorts),
        "shorts_published": short_pub,
        "shorts_skipped": short_skip,
        "shorts_planned": short_plan,
        "due_count": len(due_slots),
        "overdue_planned": overdue_planned,
        "consistency_pct": min(100, consistency_pct),
    }


def _heuristic_channel_niche(channel_title: str, hint_text: str = "") -> str:
    blob = f"{channel_title or ''} {hint_text or ''}".lower()
    if any(k in blob for k in ("topper", "study", "exam", "ncert", "cbse", "neet", "jee", "math", "physics", "chemistry", "bio", "learn", "academy", "lab", "3d", "education")):
        return "Education" if "Education" in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    if any(k in blob for k in ("dharma", "bhakti", "hanuman", "krishna", "ram", "shiv", "katha", "sanatan", "devotion", "spirit", "temple", "gatha")):
        return "Religious & Devotional" if "Religious & Devotional" in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    if any(k in blob for k in ("history", "empire", "dynasty", "war", "ancient", "king", "geopolitic", "civilization")):
        return "History & Geopolitics" if "History & Geopolitics" in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    if any(k in blob for k in ("finance", "invest", "stock", "money", "wealth", "trading", "crypto", "tax")):
        return "Finance & Investing" if "Finance & Investing" in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    if any(k in blob for k in ("tech", "ai", "coding", "software", "robot", "future", "gadget")):
        return "AI & Future Tech" if "AI & Future Tech" in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    if any(k in blob for k in ("space", "cosmos", "planet", "quantum", "science")):
        return "Science & Space" if "Science & Space" in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    if any(k in blob for k in ("crime", "prison", "heist", "thriller", "mystery", "story")):
        return "Stories & Mysteries" if "Stories & Mysteries" in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    return SUPPORTED_NICHES[0]


def generate_channel_branding_copy(
    channel_title: str,
    *,
    niche: str = "",
    current_description: str = "",
    current_keywords: str = "",
    country: str = "IN",
    weekly_long_goal: int = 1,
    weekly_shorts_goal: int = 10,
    section: str = "all",
    include_creator_avatar: bool = False,
    avatar_style: str = "photoreal",
    custom_tweak: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """
    Uses the highest frontier text models under the user's subscription
    (`gemini-4-carbon -> gemini-4-argon -> gemini-3.8-flash`) to generate high-CTR
    YouTube Channel Branding assets: Niche, Bio/Description, SEO Keywords, and
    bespoke Nano Banana Pro prompts for 800x800 Profile Pic & 2560x1440 Banner
    (with optional creator avatar likeness & user refinements).
    """
    ctitle = (channel_title or "My YouTube Channel").strip()
    inferred_niche = (niche or "").strip()
    if inferred_niche not in SUPPORTED_NICHES or (section == "niche" and not inferred_niche):
        inferred_niche = _heuristic_channel_niche(ctitle, f"{current_description} {current_keywords}")
    if section == "niche":
        inferred_niche = _heuristic_channel_niche(ctitle, f"{current_description} {current_keywords}")

    w_long = max(0, int(weekly_long_goal or 1))
    w_shorts = max(0, int(weekly_shorts_goal or 10))
    clean_slug = re.sub(r"[^a-zA-Z0-9\s]", " ", ctitle).strip() or ctitle
    niche_kw_part = re.sub(r"[^a-zA-Z0-9\s]", " ", inferred_niche).strip().lower()
    tweak_clean = (custom_tweak or "").strip()
    tweak_suffix = f" User creative direction: {tweak_clean}." if tweak_clean else ""
    av_style_desc = (
        "stylized 3D Pixar/Unreal character avatar preserving exact facial likeness from the reference photo(s)"
        if (avatar_style or "").strip().lower() == "3d_stylized"
        else "ultra-sharp photorealistic cinema portrait preserving the exact face, expression, and likeness of the creator in the reference photo(s)"
    )

    fallback_desc = (
        f"Welcome to {ctitle} — your destination for high-clarity, visually immersive {inferred_niche} videos & 3D explainers!\n\n"
        f"Every week we break down complex ideas into unforgettable visual stories:\n"
        f"- {w_long} deep-dive Long Video every week\n"
        f"- {w_shorts} fast-paced visual Shorts per week\n\n"
        f"Subscribe and hit the bell icon so you never miss our next release!"
    )
    fallback_kw = (
        f'"{clean_slug}" "{niche_kw_part}" "{clean_slug} 3d" "youtube shorts" '
        f'"visual explainer" "hindi english" "topperslab" "documentary"'
        if "topper" in ctitle.lower()
        else f'"{clean_slug}" "{niche_kw_part}" "{clean_slug} videos" "youtube shorts" '
        f'"3d explainer" "storytelling" "deep dive"'
    )
    if include_creator_avatar:
        fallback_pic_prompt = (
            f"Create a 1:1 circular-safe 800x800 YouTube channel profile avatar featuring a {av_style_desc}, "
            f"centered inside the circular crop as the charismatic host of '{ctitle}' ({inferred_niche}). "
            f"Dramatic studio rim lighting matching the '{inferred_niche}' theme, deep obsidian backdrop with subtle glowing thematic accents, "
            f"zero cluttered small text.{tweak_suffix}"
        )
        fallback_ban_prompt = (
            f"Widescreen 2560x1440 theatrical YouTube Channel Banner for '{ctitle}' ({inferred_niche}) featuring a {av_style_desc} "
            f"framed heroically on the right side of the center horizontal desktop/mobile safe zone, seamlessly color-matched "
            f"to a dramatic glowing thematic scene on the left and atmospheric edges, zero cameras, zero garbled text.{tweak_suffix}"
        )
    else:
        fallback_pic_prompt = (
            f"Ultra-clean minimalist 1:1 circular-safe 3D emblem logo icon for YouTube channel '{ctitle}' "
            f"in the '{inferred_niche}' niche. Dramatic studio rim lighting on deep obsidian backdrop, "
            f"iconic sculptural 3D symbol centered inside circular safe area, vibrant emerald & gold accents, "
            f"crystal-sharp octane render, zero small cluttered text.{tweak_suffix}"
        )
        fallback_ban_prompt = (
            f"Widescreen 2560x1440 theatrical YouTube Channel Banner art for '{ctitle}' ({inferred_niche}). "
            f"Bold atmospheric lighting along left and right edges, rich dramatic centerpiece framed inside the "
            f"center horizontal TV/desktop/mobile safe zone, deep obsidian & vibrant cyan/gold gradient mood, "
            f"no cameras, zero garbled text.{tweak_suffix}"
        )

    out: Dict[str, Any] = {
        "recommended_niche": inferred_niche,
        "description": fallback_desc,
        "keywords": fallback_kw[:460],
        "profile_pic_prompt": fallback_pic_prompt,
        "banner_prompt": fallback_ban_prompt,
        "model_used": "heuristic_offline",
    }

    cfg = config or OmniStudioConfig()
    if not getattr(cfg, "has_valid_gemini_key", False):
        return out

    model_chain = [
        resolve_current_model(SCRIPT_FRONTIER_MODEL, "gemini-4-hydrogen"),
        resolve_current_model(REASONING_FALLBACK_MODEL, "gemini-4-argon"),
        resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash"),
        "gemini-3.5-flash-lite",
    ]
    niche_list_str = ", ".join(SUPPORTED_NICHES)
    avatar_directive = (
        f"- Creator Avatar Requirement: YES — BOTH `profile_pic_prompt` and `banner_prompt` MUST feature a {av_style_desc}.\n"
        if include_creator_avatar
        else "- Creator Avatar Requirement: No creator face; use bold iconic channel artwork/emblems.\n"
    )
    tweak_directive = f"- Custom Creative Tweak from Creator: {tweak_clean}\n" if tweak_clean else ""
    prompt = (
        f"You are an Elite YouTube Channel Strategist & Brand Art Director.\n"
        f"Generate cohesive, high-converting branding for this YouTube channel:\n"
        f"- Channel Name: {ctitle}\n"
        f"- Current Niche Hint: {niche or '(auto-detect best fit)'}\n"
        f"- Target Country: {country or 'IN'}\n"
        f"- Publishing Cadence: {w_long} Long-Form video(s)/week + {w_shorts} Shorts/week\n"
        f"- Existing Bio Hint: {current_description[:240] or '(none)'}\n"
        f"- Existing Keywords Hint: {current_keywords[:200] or '(none)'}\n"
        f"{avatar_directive}{tweak_directive}\n"
        f"Return STRICT JSON ONLY (no markdown code fences) with these exact 5 keys:\n"
        f"1. \"recommended_niche\": MUST match ONE exact string from: [{niche_list_str}]\n"
        f"2. \"description\": Engaging 3-paragraph YouTube About/Bio (<850 chars) clearly stating viewer benefit, topics covered, weekly upload schedule ({w_long} Long + {w_shorts} Shorts/week), and Subscribe CTA.\n"
        f"3. \"keywords\": YouTube channel SEO tags formatted with double-quoted multi-word phrases separated by spaces (strictly under 450 characters total).\n"
        f"4. \"profile_pic_prompt\": Crisp 1:1 square icon/avatar visual prompt tailored to Nano Banana Pro (bold central composition fitting cleanly in a circle crop, zero tiny unreadable text).\n"
        f"5. \"banner_prompt\": Crisp 16:9 widescreen 2560x1440 channel banner background prompt for Nano Banana Pro (rich thematic atmosphere with center horizontal safe-zone composition, zero garbled text).\n"
    )
    try:
        client = get_genai_client(cfg.gemini_api_key, location="global")
        inter = call_interaction_with_fallback(
            client,
            models=model_chain,
            max_retries=2,
            input=prompt,
        )
        raw_txt = (getattr(inter, "output_text", None) or "").strip()
        m_json = re.search(r"\{[\s\S]*\}", raw_txt)
        if m_json:
            parsed = json.loads(m_json.group(0))
            if isinstance(parsed, dict):
                rec_niche = str(parsed.get("recommended_niche") or "").strip()
                if rec_niche in SUPPORTED_NICHES:
                    out["recommended_niche"] = rec_niche
                desc_v = str(parsed.get("description") or "").strip()
                if len(desc_v) >= 24:
                    out["description"] = desc_v[:1000]
                kw_v = str(parsed.get("keywords") or "").strip()
                if len(kw_v) >= 8:
                    out["keywords"] = kw_v[:480]
                pic_p = str(parsed.get("profile_pic_prompt") or "").strip()
                if len(pic_p) >= 20:
                    out["profile_pic_prompt"] = f"{pic_p}{tweak_suffix}" if (tweak_clean and tweak_clean.lower() not in pic_p.lower()) else pic_p
                ban_p = str(parsed.get("banner_prompt") or "").strip()
                if len(ban_p) >= 20:
                    out["banner_prompt"] = f"{ban_p}{tweak_suffix}" if (tweak_clean and tweak_clean.lower() not in ban_p.lower()) else ban_p
                used_m = getattr(inter, "model", None) or getattr(inter, "model_name", None) or model_chain[0]
                out["model_used"] = str(used_m)
    except Exception as exc:
        logger.info("Channel branding copy generation fell back to heuristic: %s", exc)

    return out
