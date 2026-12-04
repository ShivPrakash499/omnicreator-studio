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
from typing import Any, Dict, List, Optional, Sequence

from storage.db import OmniDatabase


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
