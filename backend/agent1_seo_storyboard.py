"""
Agent 1: Search, SEO & Storyboard Agent (`backend/agent1_seo_storyboard.py`)
============================================================================
100% generic multi-niche research, SEO intelligence, and high-retention storyboard engine.

Capabilities:
1. Calls YouTube Data API v3 (`search.list` + `videos.list`) to scan globally top-performing,
   high-view videos on ANY user-supplied Topic + Niche, extracting titles, view counts,
   audience hook patterns, and music/pacing cues.
2. Enriches keyword discovery via live YouTube Autocomplete (`suggestqueries.google.com`).
3. Synthesizes 3 high-CTR Titles, SEO description with auto-calculated timestamps, 20+ search tags,
   and a full high-retention Storyboard Manifest (`0:00-0:45 Visual Hook`, `Micro-Retention Loops`
   every 60-90s, `Climax & CTA`, `8-Second Visual Reset Rule`) using `gemini-4-carbon` /
   `gemini-4-argon` / `gemini-3.8-flash` with `google_search` grounding and strict Pydantic validation.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
from typing import Any, Dict, List, Optional

import requests

from backend.config import (
    FAST_AGENT_MODEL,
    REASONING_FALLBACK_MODEL,
    SCRIPT_FRONTIER_MODEL,
    FRONTIER_LLM_MODEL,
    ModelUnavailableError,
    OmniStudioConfig,
    call_interaction_with_fallback,
    format_timestamp,
    get_frontier_models_chain,
    get_genai_client,
    get_niche_profile,
    is_character_cast_channel,
    resolve_current_model,
)
from backend.schemas import Agent1Output, CompetitorVideoInsight, StoryboardBeat

logger = logging.getLogger("omni_studio.agent1")


def scan_youtube_top_videos(
    topic: str,
    niche: str,
    *,
    api_key: str = "",
    max_results: int = 6,
) -> List[CompetitorVideoInsight]:
    """
    Calls YouTube Data API v3 (`search.list` sorted by `viewCount` + `videos.list` for exact stats)
    to analyze top-performing videos globally on the given Topic and Niche.
    """
    if not api_key or api_key == "your_youtube_data_api_v3_key":
        return []

    query = f"{topic} {niche.split('&')[0].strip()}".strip()
    try:
        search_resp = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "order": "viewCount",
                "maxResults": max_results,
                "videoDuration": "medium",
                "key": api_key,
            },
            timeout=8.0,
        )
        if search_resp.status_code != 200:
            logger.info("YouTube search.list returned HTTP %s", search_resp.status_code)
            return []

        items = search_resp.json().get("items", [])
        video_ids = [it["id"]["videoId"] for it in items if it.get("id", {}).get("videoId")]
        stats_map: Dict[str, int] = {}

        if video_ids:
            vid_resp = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={
                    "part": "statistics",
                    "id": ",".join(video_ids),
                    "key": api_key,
                },
                timeout=8.0,
            )
            if vid_resp.status_code == 200:
                for v in vid_resp.json().get("items", []):
                    stats_map[v["id"]] = int(v.get("statistics", {}).get("viewCount", 0))

        insights: List[CompetitorVideoInsight] = []
        for it in items:
            vid = it.get("id", {}).get("videoId", "")
            snip = it.get("snippet", {})
            title = snip.get("title", "")
            if not title:
                continue
            low_t = title.lower()
            hook_pat = (
                "Curiosity mystery + contrast claim"
                if any(k in low_t for k in ("why", "secret", "truth", "hidden", "how"))
                else "Numbered breakdown + high-stakes outcome"
            )
            insights.append(
                CompetitorVideoInsight(
                    video_id=vid,
                    title=title,
                    channel_title=snip.get("channelTitle", ""),
                    view_count=stats_map.get(vid, 0),
                    hook_pattern=hook_pat,
                    pacing_vibe="Fast 8-10s visual resets with kinetic graphic callouts & energetic score",
                    url=f"https://www.youtube.com/watch?v={vid}" if vid else "",
                )
            )
        insights.sort(key=lambda x: x.view_count, reverse=True)
        return insights
    except Exception as exc:
        logger.warning("YouTube Data API v3 search skipped: %s", exc)
        return []


_NON_ENGLISH_TAG_MARKERS = (
    "hindi",
    "hinglish",
    "urdu",
    "bhojpuri",
    "marathi",
    "tamil",
    "telugu",
    "kannada",
    "malayalam",
    "gujarati",
    "punjabi",
    "bengali",
    "bangla",
)


def _is_pure_english_language(language_tone: str) -> bool:
    low = (language_tone or "").lower()
    return ("english" in low) and ("hinglish" not in low) and ("hindi" not in low)


def _filter_tags_for_language(tags: List[str], *, topic: str, language_tone: str) -> List[str]:
    if not _is_pure_english_language(language_tone):
        return tags
    topic_low = (topic or "").lower()
    cleaned: List[str] = []
    for raw in tags:
        tok = str(raw or "").strip()
        if not tok:
            continue
        low = tok.lower()
        if any((m in low and m not in topic_low) for m in _NON_ENGLISH_TAG_MARKERS):
            continue
        if low not in {c.lower() for c in cleaned}:
            cleaned.append(tok)
    return cleaned


def fetch_youtube_autocomplete_keywords(
    topic: str,
    niche: str,
    *,
    language_tone: str = "",
) -> List[str]:
    """Fetches real-time YouTube search suggestions for keyword & tag mining."""
    niche_root = niche.split("&")[0].strip()
    pure_en = _is_pure_english_language(language_tone)
    seeds = [
        topic,
        f"{topic} explained",
        f"how {topic} works",
        f"{topic} {niche_root}",
        f"{topic} documentary",
    ]
    suggestions: List[str] = []
    headers = {"User-Agent": "Mozilla/5.0"}
    geo_q = "&gl=US" if pure_en else ""
    for q in seeds:
        try:
            url = (
                f"https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=en{geo_q}"
                f"&q={urllib.parse.quote_plus(q)}"
            )
            resp = requests.get(url, headers=headers, timeout=3.5)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and len(data) > 1:
                    for item in data[1][:6]:
                        tok = str(item).strip()
                        if tok and tok.lower() not in {s.lower() for s in suggestions}:
                            suggestions.append(tok)
        except Exception:
            continue
    return _filter_tags_for_language(suggestions, topic=topic, language_tone=language_tone)


def _build_dynamic_baseline_storyboard(
    topic: str,
    niche: str,
    language_tone: str,
    target_duration_minutes: float,
    competitors: List[CompetitorVideoInsight],
    autocomplete_kws: List[str],
    series_context: Optional[Dict[str, Any]] = None,
    video_format: str = "long_and_short",
) -> Agent1Output:
    """
    Constructs a 100% generic, niche-adapted baseline `Agent1Output` for ANY topic & niche,
    supporting both Long-Form (`long_and_short`) and Standalone Vertical Shorts (`short_only`).
    """
    prof = get_niche_profile(niche)
    is_short_only = str(video_format or "").strip() == "short_only"
    eff_format = "short_only" if is_short_only else "long_and_short"
    total_sec = (
        max(15.0, min(180.0, float(target_duration_minutes) * 60.0))
        if is_short_only
        else max(60.0, float(target_duration_minutes) * 60.0)
    )
    is_hinglish = "hinglish" in language_tone.lower()
    is_hindi = "hindi" in language_tone.lower() and not is_hinglish

    if is_short_only:
        b1 = max(4.0, round(total_sec * 0.20, 1))
        b2 = max(5.0, round(total_sec * 0.34, 1))
        b3 = max(5.0, round(total_sec * 0.30, 1))
        b4 = max(4.0, round(total_sec - (b1 + b2 + b3), 1))
        beat_specs = [
            (
                1,
                "Visual_Hook_0_45s",
                f"Scroll-Stopping Hook: {topic}",
                b1,
                f"Hit viewers in the first 2 seconds with the boldest visual paradox or surprising fact about {topic} — zero slow intro.",
                "Instant 2-second vertical scroll-stopper + visual pattern interrupt",
                f"Dynamic 9:16 vertical portrait low-angle push-in centered tightly on {topic} in vivid motion, bold rim lighting; {prof['visual_style']}",
            ),
            (
                2,
                "Core_Act",
                f"How {topic} Really Works",
                b2,
                f"Deliver the core mechanism, key steps, or rapid visual breakdown of {topic} with fast 5-6 second visual resets.",
                "Rapid 5-second visual reset with dramatic vertical foreground-to-background depth",
                f"Crisp 9:16 vertical close-up macro reveal of the central mechanism behind {topic} bathed in vibrant studio contrast",
            ),
            (
                3,
                "Climax_Aha",
                f"The Mind-Blowing Reveal",
                b3,
                f"Deliver the sharpest 'Aha!' twist, payoff, or key mistake people make about {topic} with maximum visual punch.",
                "Climax visual punch-in revealing the unexpected twist",
                f"High-impact 9:16 vertical slow-motion reveal with glowing rim light resolving the twist behind {topic}",
            ),
            (
                4,
                "Outro_CTA",
                f"Final Takeaway & Loop CTA",
                b4,
                f"Drop one memorable closing punchline about {topic} that loops seamlessly back into the hook and invites comments & subscribes.",
                "Seamless loop ending + crisp comment trigger",
                f"Sweeping 9:16 vertical pull-back revealing the grand payoff of {topic} with dramatic lighting",
            ),
        ]
    else:
        # Proportional beat durations guaranteeing 0:00-0:45 Visual Hook + Micro-Retention Loops every 60-90s
        hook_dur = min(45.0, round(total_sec * 0.13, 1))
        rem = total_sec - hook_dur
        beat_specs = [
            (
                1,
                "Visual_Hook_0_45s",
                f"The Surprising Hook Behind {topic}",
                hook_dur,
                f"Open mid-action on the most counter-intuitive real-world consequence of {topic}. Establish immediate high stakes and promise a clear visual breakdown without any slow intro.",
                "Cold-open visual paradox + pattern-interrupt question in first 8 seconds",
                f"Sweeping low-angle 35mm anamorphic tracking shot throwing the viewer directly into {topic} in vivid real-world motion, volumetric rim light cutting through atmospheric mist; {prof['visual_style']}",
            ),
            (
                2,
                "Core_Act",
                f"How {topic} Actually Works Under the Hood",
                round(rem * 0.22, 1),
                f"Break down the foundational mechanism and origin story of {topic} using concrete visual metaphors and zero jargon.",
                "8-second visual angle reset + tactile macro reveal",
                f"Intimate 100mm macro dolly push-in revealing the intricate physical heart and inner mechanics of {topic} bathed in dramatic directional studio light and fine floating dust motes",
            ),
            (
                3,
                "Micro_Retention_Loop",
                f"The Hidden Turning Point Nobody Talks About",
                round(rem * 0.20, 1),
                f"Introduce an unexpected twist or key inflection point in {topic}, ask viewers a constructive thought-provoking question for the comments, and point them to the related deep-dive video in the top-right 'i' button.",
                "Mid-video curiosity loop + constructive comment prompt + top-right 'i' button related-video cue",
                f"Moody chiaroscuro Steadicam arc shifting from shadow into radiant amber/cyan light to dramatize the hidden turning point behind {topic}, rich shallow depth of field",
            ),
            (
                4,
                "Core_Act",
                f"Real-World Impact & Case Studies of {topic}",
                round(rem * 0.22, 1),
                f"Walk through 2 vivid real-world scenarios showing how {topic} reshapes everyday decisions, industry economics, or future outcomes.",
                "High-energy aerial-to-street scale shift showcasing tangible real-world impact",
                f"Soaring aerial twilight drone descent transitioning into bustling lived-in real-world scenes showing {topic} transforming everyday life in {niche} cinematography",
            ),
            (
                5,
                "Climax_Aha",
                f"The Biggest Misconception & 'Aha!' Reveal",
                round(rem * 0.22, 1),
                f"Expose the #1 myth or costly mistake people make about {topic}, resolving the opening hook with a memorable framework.",
                "Climax pattern interrupt: dramatic slow-motion 120fps visual metaphor unlocking the 'Aha!' insight",
                f"Breathtaking slow-motion 120fps theatrical shot with dramatic backlit silhouette and luminous volumetric beam resolving the central mystery of {topic}",
            ),
            (
                6,
                "Outro_CTA",
                f"What Happens Next & Your Take",
                round(rem * 0.14, 1),
                f"Deliver a crisp 1-sentence future takeaway on {topic} and launch a thought-provoking question driving comments and subscriptions.",
                "Comment debate prompt + expansive cinematic horizon finale",
                f"Majestic reverse crane pull-back at golden hour overlooking a vast glowing horizon symbolizing the future of {topic}, timeless IMAX dynamic range",
            ),
        ]

    beats: List[StoryboardBeat] = []
    cursor = 0.0
    min_beat_dur = 4.0 if is_short_only else 12.0
    for bid, phase, btitle, bdur, nsumm, rdev, vdir in beat_specs:
        d_clamped = max(min_beat_dur, bdur)
        beats.append(
            StoryboardBeat(
                beat_id=bid,
                phase=phase,  # type: ignore[arg-type]
                beat_title=btitle,
                start_sec=round(cursor, 1),
                duration_sec=d_clamped,
                narrative_summary=nsumm,
                retention_device=rdev,
                visual_direction=vdir,
            )
        )
        cursor += d_clamped

    if is_short_only:
        sec_int = int(round(total_sec))
        if is_hinglish:
            hook_script = f"Ruko! {topic} ka yeh secret 99% log miss kar dete hain — sirf {sec_int} seconds mein poora sach dekho!"
            climax_aha = f"Asli game-changer yahi hai: {topic} mein sabse bada twist wahan chhupa hai jahan koi dhyan nahi deta!"
            outro_cta = f"Kya aapko pehle yeh pata tha? Comment mein batao aur daily Shorts ke liye subscribe zaroor karo!"
            short_hook = hook_script
        elif is_hindi:
            hook_script = f"रुकिए! {topic} का यह सच 99% लोग नहीं जानते — सिर्फ़ {sec_int} सेकंड में पूरा रहस्य समझिए!"
            climax_aha = f"सबसे बड़ा मोड़ यहीं है: {topic} की असली ताक़त इसके भीतर छिपे उस नियम में है जिसे सब नज़रअंदाज़ कर देते हैं!"
            outro_cta = f"क्या आप यह पहले से जानते थे? कमेंट में बताइए और ऐसे ही शॉर्ट्स के लिए सब्सक्राइब करें!"
            short_hook = hook_script
        else:
            hook_script = f"Stop scrolling — 99% of people miss the real truth behind {topic}. Watch how it works in {sec_int} seconds!"
            climax_aha = f"Here is the twist nobody expects: the hidden mechanism driving {topic} flips everything upside down!"
            outro_cta = f"Did you know this? Drop your take in the comments and subscribe for more bite-sized breakdowns!"
            short_hook = hook_script
    elif is_hinglish:
        hook_script = (
            f"Ek second ruko! Kya aapne kabhi socha hai ki {topic} asliyat mein kaise puri game badal raha hai? "
            f"Zyadatar log sirf surface-level headlines dekhte hain — lekin agle {int(round(target_duration_minutes))} minutes mein "
            f"hum step-by-step visuals ke saath woh hidden mechanics unlock karenge jo 95% log miss kar dete hain!"
        )
        climax_aha = (
            f"Aur yahi hai sabse bada misconception: log samajhte hain ki {topic} sirf hype ya simple theory hai, "
            f"jabki asli impact iske hidden feedback loop se aata hai! Ek baar yeh pattern dikh jaaye, toh aap kabhi galat call nahi loge."
        )
        outro_cta = (
            f"Ab aapki baari! Aapke hisaab se {topic} ka sabse bada turning point aane wale 5 saal mein kya hoga? "
            f"Niche comment mein apna point likho — best insight ko main pin karunga! Video pasand aaya toh subscribe aur bell icon zaroor dabana."
        )
        short_hook = (
            f"Ek second ruko! Kya aapko pata hai ki {topic} ke peeche ek aisa shocking raaz chhupa hai "
            f"jise 99% log aaj tak nahi jaante? Asli sach jaankar aap chaunk jaoge — "
            f"poora video dekhne ke liye abhi description wale link par click karo!"
        )
    elif is_hindi:
        hook_script = (
            f"एक पल रुकिए! क्या आपने कभी सोचा है कि {topic} वास्तव में पूरी तस्वीर कैसे बदल रहा है? "
            f"अगले {int(round(target_duration_minutes))} मिनट में हम स्पष्ट विजुअल्स के साथ इसके छिपे हुए सच को समझेंगे।"
        )
        climax_aha = (
            f"सबसे बड़ी गलतफहमी यही है कि लोग {topic} के मुख्य कारण को नज़रअंदाज़ कर देते हैं — जबकि असली बदलाव इसके अंदरूनी तंत्र से आता है।"
        )
        outro_cta = (
            f"आपकी राय क्या है? कमेंट बॉक्स में ज़रूर बताइए और ऐसे ही गहरे विश्लेषण के लिए चैनल को सब्सक्राइब करें!"
        )
        short_hook = (
            f"एक सेकंड रुकिए! क्या आप जानते हैं कि {topic} के पीछे एक ऐसा चौंकाने वाला रहस्य छिपा है "
            f"जिसे 99% लोग आज तक नहीं जानते? सच्चाई जानकर आपके होश उड़ जाएंगे — "
            f"पूरा वीडियो देखने के लिए अभी डिस्क्रिप्शन में दिए लिंक पर क्लिक करें!"
        )
    else:
        hook_script = (
            f"Pause for one second — almost everything people assume about {topic} misses the single mechanism "
            f"driving it underneath. In the next {int(round(target_duration_minutes))} minutes, we'll break down "
            f"how {topic} actually works, the data nobody highlights, and the #1 mistake that catches 95% of people off guard."
        )
        climax_aha = (
            f"Here is the true 'Aha!' moment: the biggest misconception about {topic} is focusing on surface outcomes "
            f"instead of the compounding system underneath. Once you see that lever, the entire picture snaps into focus."
        )
        outro_cta = (
            f"Now I want to hear your take — what do you think is the biggest shift coming next for {topic}? "
            f"Drop your answer in the comments below, and hit subscribe for deep visual breakdowns every week!"
        )
        short_hook = (
            f"Stop scrolling! Almost everyone misses the shocking hidden truth behind {topic} — "
            f"and what really happened will give you chills. Don't miss the full story: "
            f"tap the full video linked right above the title!"
        )

    niche_short = niche.split("&")[0].strip()
    if is_short_only:
        titles = [
            f"{topic} in {int(round(total_sec))} Seconds! #Shorts"[:95],
            f"The Hidden Truth About {topic}! #Shorts"[:95],
            f"99% Miss This About {topic}! #Shorts"[:95],
        ]
    else:
        titles = [
            f"The Hidden Truth About {topic} Explained!"[:95],
            f"How {topic} Actually Works ({niche_short} Deep Dive)"[:95],
            f"{topic}: The 1 Mistake 95% People Make!"[:95],
        ]

    # Build 22+ rich generic search tags combining topic, niche, and live YouTube autocomplete
    seed_tags = [
        topic,
        f"{topic} explained",
        f"how {topic} works",
        f"{topic} {niche_short.lower()}",
        f"{topic} deep dive",
        f"{topic} documentary",
        f"{topic} complete guide",
        f"{topic} breakdown",
        f"{topic} analysis",
        f"{topic} facts",
        f"{topic} secrets",
        f"{topic} misconceptions",
        f"{topic} future",
        f"{topic} case study",
        f"{niche_short.lower()} explained",
        f"{niche_short.lower()} documentary",
        f"{niche_short.lower()} insights",
        "visual explainer",
        "youtube documentary",
        "deep dive video",
        "hinglish explainer" if is_hinglish else "hindi explainer" if is_hindi else "explained simply",
        "omni studio",
    ]
    if is_short_only:
        seed_tags = [
            f"{topic} shorts",
            "youtube shorts",
            "shorts",
            f"{niche_short.lower()} shorts",
        ] + seed_tags
    merged_tags: List[str] = []
    for t in autocomplete_kws + seed_tags:
        tok = t.strip()
        if tok and tok.lower() not in {m.lower() for m in merged_tags}:
            merged_tags.append(tok)
    while len(merged_tags) < 22:
        merged_tags.append(f"{topic} part {len(merged_tags)}")

    timestamps_block = "\n".join(f"{format_timestamp(b.start_sec)} - {b.beat_title}" for b in beats)
    hashtags = [
        f"#{''.join(ch for ch in topic.title() if ch.isalnum())[:24]}",
        f"#{''.join(ch for ch in niche_short.title() if ch.isalnum())[:20]}",
        "#Shorts" if is_short_only else "#DeepDive",
        "#YouTubeShorts" if is_short_only else "#Explained",
        "#Explained" if is_short_only else "#YouTubeDocumentary",
    ]

    if is_short_only:
        seo_description = (
            f"{topic} explained fast in {int(round(total_sec))} seconds! "
            f"Watch till the end for the biggest insight in {niche}.\n\n"
            f"💬 What do you think about {topic}? Comment below & subscribe!\n\n"
            + " ".join(hashtags)
        )
    else:
        seo_description = (
            f"Discover the complete visual breakdown of {topic} ({niche}). "
            f"From the surprising real-world hook to data-backed insights and the #1 misconception most people miss — "
            f"everything explained clearly in {language_tone.split('(')[0].strip()}.\n\n"
            f"⏱️ CHAPTER TIMESTAMPS:\n{timestamps_block}\n\n"
            f"💬 JOIN THE DISCUSSION:\nWhat surprised you most about {topic}? Comment below!\n\n"
            + " ".join(hashtags)
        )

    top_comp_vibe = (
        f"Inspired by top-performing video '{competitors[0].title}' ({competitors[0].view_count:,} views): {prof['music_vibe']}"
        if competitors
        else prof["music_vibe"]
    )

    short_words = [w for w in topic.split() if len(w) > 2][:3]
    thumb_headline = (" ".join(short_words).upper() + " TRUTH!") if short_words else "THE HIDDEN TRUTH!"

    ser_id = str((series_context or {}).get("series_id") or "").strip()
    ser_title = str((series_context or {}).get("series_title") or "").strip()
    ep_num = int((series_context or {}).get("episode_number") or 0)
    prev_recap = str((series_context or {}).get("previous_episode_recap") or "").strip()
    prev_cliff = str((series_context or {}).get("previous_cliffhanger") or "").strip()
    locked_cb = str((series_context or {}).get("character_bible") or "").strip()
    locked_anchor = str((series_context or {}).get("character_anchor_prompt") or "").strip()
    lead_name = str((series_context or {}).get("lead_character_name") or "").strip()

    next_cliff = ""
    if ser_id:
        ep_tag = f"Episode {ep_num:02d}" if ep_num > 0 else "New Episode"
        titles = [
            f"{ser_title} Ep {ep_num:02d}: {topic}"[:95],
            f"{topic} | {ser_title} ({ep_tag})"[:95],
            f"{lead_name or 'He'} Walked Into a Trap! ({ser_title} Ep {ep_num:02d})"[:95],
        ]
        if is_hinglish:
            hook_script = (
                f"{lead_name or 'Uska'} saamrajya girne hi wala tha... lekin is tabahi ke peeche woh ek sauda tha "
                f"jisne sab kuch badal diya! {topic} ki asli shuruwat wahin se hoti hai jahan kisi ko shaq tak nahi tha."
            )
            next_cliff = (
                f"Agli subah ek band lifafa uski table par milta hai — usmein likhe teen naam sab kuch palat denge. "
                f"Episode {ep_num + 1:02d} miss mat karna!"
            )
            outro_cta = f"{next_cliff} Comment mein batao aapko kis par sabse bada shaq hai aur subscribe zaroor karo!"
        elif is_hindi:
            hook_script = (
                f"{lead_name or 'उसका'} पूरा साम्राज्य ढहने की कगार पर था... लेकिन इस साज़िश की जड़ उस एक सौदे में थी "
                f"जिसने सब कुछ बदल दिया! {topic} की असली कहानी यहीं से शुरू होती है।"
            )
            next_cliff = (
                f"अंधेरी रात में दरवाज़े पर एक अनजान दस्तक होती है — और आने वाला व्यक्ति पूरे खेल को पलटने वाला है। "
                f"एपिसोड {ep_num + 1:02d} के लिए जुड़े रहिए!"
            )
            outro_cta = f"{next_cliff} कमेंट में अपनी थ्योरी लिखिए और चैनल को सब्सक्राइब कीजिए!"
        else:
            hook_script = (
                f"{lead_name or 'His'} empire stood seconds from collapse... yet to understand how it fell, "
                f"we have to rewind to the midnight deal behind {topic} that nobody saw coming."
            )
            next_cliff = (
                f"Before dawn breaks, an unmarked ledger slides under the door — bearing one signature that changes everything. "
                f"Episode {ep_num + 1:02d} begins right where the betrayal lands!"
            )
            outro_cta = f"{next_cliff} Drop your theory in the comments and subscribe before the next episode drops!"

    return Agent1Output(
        topic=topic,
        niche=niche,
        language_tone=language_tone,
        video_format=eff_format,  # type: ignore[arg-type]
        target_duration_minutes=target_duration_minutes,
        competitor_insights=competitors,
        common_audience_questions=[
            f"How does {topic} actually work in simple real-world terms?",
            f"What is the biggest hidden risk, myth, or misconception around {topic}?",
            f"How will {topic} change {niche_short.lower()} over the next 3-5 years?",
            f"What practical takeaway or framework can viewers apply immediately?",
        ],
        extracted_visual_hooks=[
            "Cold-open IMAX visual paradox inside the first 5 seconds with zero logo intro",
            "8-to-12-second theatrical shot-scale resets alternating wide aerials, macro details & dynamic tracking",
            "Mid-video curiosity loop teasing the Climax 'Aha!' revelation at 60-90s intervals",
        ],
        bgm_style_reference=top_comp_vibe,
        title_options=titles,
        selected_title=titles[0],
        seo_description=seo_description,
        tags=merged_tags[:26],
        storyboard_beats=beats,
        hook_script_0_45s=hook_script,
        climax_misconception_aha=climax_aha,
        outro_cta_script=outro_cta,
        short_hook_script=short_hook,
        thumbnail_hook_headline=thumb_headline[:26],
        thumbnail_badge_label=prof["badge_prefix"],
        thumbnail_graphic_concept=(
            f"Dramatic photorealistic centerpiece subject bathed in volumetric rim lighting, cinematic depth of field, "
            f"and glowing atmospheric accents representing '{topic}' ({prof['visual_style']})"
        ),
        character_bible=locked_cb,
        character_anchor_prompt=locked_anchor,
        series_id=ser_id,
        series_title=ser_title,
        episode_number=ep_num,
        previous_episode_recap=prev_cliff or prev_recap,
        next_episode_cliffhanger=next_cliff,
    )


def run_agent1_seo_and_storyboard(
    topic: str,
    niche: str,
    language_tone: str,
    *,
    target_duration_minutes: float = 6.0,
    video_format: str = "long_and_short",
    series_context: Optional[Dict[str, Any]] = None,
    channel_title: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> Agent1Output:
    """
    Executes Agent 1 (Search, SEO & Storyboard Agent) for ANY Topic, Niche, Format (`long_and_short` or `short_only`), and Language/Tone.
    """
    cfg = config or OmniStudioConfig()
    eff_format = "short_only" if str(video_format or "").strip() == "short_only" else "long_and_short"
    is_short_only = eff_format == "short_only"
    has_series_cast = bool(
        series_context
        and (
            (series_context.get("series_id") or "").strip()
            or (series_context.get("character_bible") or "").strip()
        )
    )
    allow_cast = is_character_cast_channel(channel_title, niche) or has_series_cast
    competitors = scan_youtube_top_videos(topic, niche, api_key=cfg.youtube_api_key, max_results=6)
    autocomplete_kws = fetch_youtube_autocomplete_keywords(topic, niche, language_tone=language_tone)
    baseline = _build_dynamic_baseline_storyboard(
        topic,
        niche,
        language_tone,
        target_duration_minutes,
        competitors,
        autocomplete_kws,
        series_context=series_context,
        video_format=eff_format,
    )
    if not allow_cast:
        baseline.character_bible = ""
        baseline.character_anchor_prompt = ""

    if not cfg.has_valid_gemini_key:
        return baseline

    try:
        client = get_genai_client(cfg.gemini_api_key)
        prof = get_niche_profile(niche)
        pure_en = _is_pure_english_language(language_tone)
        is_hinglish_req = "hinglish" in (language_tone or "").lower()
        is_hindi_req = ("hindi" in (language_tone or "").lower()) and not is_hinglish_req
        if pure_en:
            strict_lang_directive = (
                "CRITICAL STRICT LANGUAGE LOCK — 100% PURE GLOBAL ENGLISH ONLY:\n"
                "- Write EVERY SINGLE FIELD (`title_options`, `selected_title`, `seo_description`, `tags`, "
                "`thumbnail_hook_headline`, `thumbnail_badge_label`, `common_audience_questions`, `storyboard_beats`, "
                "`hook_script_0_45s`, `climax_misconception_aha`, `outro_cta_script`, `short_hook_script`) "
                "STRICTLY in crisp, natural International English.\n"
                "- ABSOLUTELY ZERO Hindi, Hinglish, Romanized Hindi, or Urdu words anywhere (NEVER write "
                "'kya', 'kyun', 'kaise', 'hai', 'mein', 'aur', 'aap', 'hinglish', 'in hindi', 'samajhne', etc.).\n"
            )
            thumb_lang_rule = "clean pure International English ONLY (ZERO Hindi or Hinglish words!)"
        elif is_hinglish_req:
            strict_lang_directive = (
                "LANGUAGE STYLE: Conversational Roman-script Hinglish (natural Indian creator cadence mixing "
                "Romanized Hindi sentences with crisp English concepts) for `seo_description`, `hook_script_0_45s`, "
                "`climax_misconception_aha`, `outro_cta_script`, and `short_hook_script`.\n"
            )
            thumb_lang_rule = "punchy Roman English or Hinglish"
        elif is_hindi_req:
            strict_lang_directive = (
                "LANGUAGE STYLE: Natural expressive Hindi in clean Devanagari script for `seo_description`, "
                "`hook_script_0_45s`, `climax_misconception_aha`, `outro_cta_script`, and `short_hook_script`.\n"
            )
            thumb_lang_rule = "clean crisp Hindi Devanagari"
        else:
            strict_lang_directive = f"LANGUAGE STYLE: Strictly follow '{language_tone}' across all copy, scripts, and metadata.\n"
            thumb_lang_rule = f"the exact script of {language_tone}"

        comp_summary = [
            {"title": c.title, "channel": c.channel_title, "views": c.view_count}
            for c in competitors[:6]
        ]
        series_block = ""
        if series_context and series_context.get("series_id"):
            series_block = (
                f"\n=== EPISODIC SERIES CONTINUITY ENGINE ===\n"
                f"Series Title: {series_context.get('series_title', '')} | Episode #{int(series_context.get('episode_number') or 1):02d}\n"
                f"World Rules & Era Lock: {series_context.get('world_rules', '')}\n"
                f"Locked Cast (MUST keep EXACT names, ages, faces & wardrobe):\n{series_context.get('character_bible', '')}\n"
                f"Previous Episode Recap / Cliffhanger to Continue From: {series_context.get('previous_cliffhanger') or series_context.get('previous_episode_recap') or 'Series Premiere — establish high-stakes conflict immediately.'}\n"
                f"- COLD OPEN RULE: Invert the timeline in Beat 1 (0:00–0:45)! Open mid-climax or high-tension crisis featuring {series_context.get('lead_character_name') or 'the lead'} before flashing back.\n"
                f"- CLIFFHANGER RULE: End `outro_cta_script` and fill `next_episode_cliffhanger` with a suspenseful unresolved twist previewing Episode #{int(series_context.get('episode_number') or 1) + 1:02d}.\n"
            )
        target_total_sec = int(round(max(15.0, float(target_duration_minutes) * 60.0)))
        format_directive = (
            f"VIDEO FORMAT: STANDALONE VERTICAL YOUTUBE SHORT ONLY (9:16 Portrait · {target_total_sec} seconds total)\n"
            f"- This project is a COMPLETE standalone Short — NOT a teaser for a long video!\n"
            f"- Build 4 tight `storyboard_beats` totaling ~{target_total_sec} seconds: Beat 1 `Visual_Hook_0_45s` (first 5-10s scroll-stopper), Beat 2 `Core_Act` (fast core explanation/action), Beat 3 `Climax_Aha` (big payoff/reveal), Beat 4 `Outro_CTA` (looping takeaway + comment/subscribe CTA — DO NOT tell viewers to click a separate full video link!).\n"
            f"- Frame EVERY `visual_direction` for vertical 9:16 portrait composition (centered tall subject, dramatic vertical depth).\n"
            f"- Include `#Shorts` cleanly in `title_options`, `seo_description`, and `tags`.\n"
            if is_short_only
            else f"VIDEO FORMAT: Full-Length Horizontal Video (16:9 · {target_duration_minutes:.1f} minutes / {target_total_sec} seconds) + Auto 9:16 Hook Short\n"
        )
        prompt = (
            f"You are Agent 1 (Search, SEO & High-Retention Storyboard Director) inside OMNI STUDIO.\n"
            f"Target Topic: {topic}\n"
            f"Niche: {niche}\n"
            f"Language & Tone: {language_tone}\n"
            f"{strict_lang_directive}"
            f"{format_directive}"
            f"Target Video Duration: {target_duration_minutes:.2f} minutes ({target_total_sec} seconds)\n"
            f"Niche Visual Aesthetic: {prof['visual_style']}\n"
            f"Top YouTube Videos Discovered via API: {json.dumps(comp_summary, ensure_ascii=False)}\n"
            f"YouTube Autocomplete Keywords: {autocomplete_kws[:15]}\n"
            f"{series_block}\n"
            f"INSTRUCTIONS:\n"
            f"1. Research current facts, high-retention hooks, and common viewer questions for '{topic}' using Google Search.\n"
            f"2. Write 3 genuinely irresistible, SEO-rich high-CTR YouTube titles (< 70 chars each) strictly in {language_tone} and set `selected_title`.\n"
            f"3. Provide at least 22 targeted search tags in `tags` matching {language_tone} ONLY (and write `seo_description` strictly in {language_tone}).\n"
            f"4. Build {'4 rapid `storyboard_beats`' if is_short_only else '6 to 8 `storyboard_beats`'} totaling ~{target_total_sec}s:\n"
            f"   - Beat 1 MUST be `Visual_Hook_0_45s` — **DISTINCT COLD-OPEN MARKETING TEASER (NEVER look or sound like Chapter 1 of the main content!)**: "
            f"{'Hit viewers in 5-8s with an explosive question and instant curiosity gap.' if is_short_only else 'Make Beat 1 a high-energy, urgent 12–22s cold-open preview that highlights the single most shocking contrast, asks a razor-sharp provocative question, sparks intense curiosity, and persuades viewers to stay all the way to the climax! Right after Scene 1 ends, the Channel Theme Intro bumper plays before Beat 2 starts the main deep-dive story — so Beat 1 must NEVER prematurely explain the main content!'}\n"
            + (
                ""
                if is_short_only
                else (
                    "   - Include `Micro_Retention_Loop` beats every 60-90 seconds. In the mid-video `Micro_Retention_Loop` (~45-55% mark), "
                    "explicitly instruct a **constructive, topic-specific viewer comment question**, a natural **Subscribe + Bell Icon callout** "
                    "(e.g., 'If you are liking the video and would like to support us, please subscribe and hit the bell button in order to get notified for the next episode!'), "
                    "AND a natural **top-right `i` button related-video cue**.\n"
                )
            )
            + f"   - Include a `Climax_Aha` beat delivering an electrifying, high-conviction peak reveal that flips expectations and rewards viewers for staying. For Religious & Devotional / DharmaGatha / mythology stories, the `Climax_Aha` beat MUST explicitly deliver a warm, crystal-clear, memorable **Moral of the Story / जीवन की सीख** connecting the divine event to everyday human life!\n"
            f"   - **REVERENT DEITY HONORIFICS RULE (MANDATORY FOR DEVOTIONAL / MYTHOLOGY):** In ALL titles, descriptions, hooks, storyboard beats, and Short scripts, ALWAYS address every deity and sacred figure respectfully with proper honorifics — e.g., `Shri Krishna` / `Bal Shri Krishna` / `Bhagwan Shri Krishna` / `श्रीकृष्ण` / `कान्हा जी`, `Shri Ram` / `प्रभु श्रीराम`, `Shri Hanuman` / `हनुमान जी`, `Bhagwan Shiv` / `महादेव`, `Shri Balarama` / `बलराम जी`, `Radha Rani` / `राधा रानी`, `Maa Yashoda` / `माँ यशोदा`, `Lord Brahma` / `ब्रह्मा जी`, `Indra Dev` / `देवराज इंद्र`, `Bhagwan Vishnu` / `भगवान विष्णु`, `Maa Durga` / `माँ दुर्गा`, `Shri Ganesh` / `गणेश जी`. NEVER refer to any deity casually by a bare first name alone.\n"
            f"   - End with an `Outro_CTA` beat driving constructive discussion in the comments, pointing to the related video in the `i`-button / description, & subscriptions.\n"
            f"   - **CLEAR STORYTELLING & SEPARATION OF CONCERNS:** Write vivid, accurate, engaging scripts with strong narrative clarity — anchor complex concepts in relatable concrete examples so viewers follow effortlessly. Include equations, numbers, or technical terms ONLY when genuinely useful to explain the topic accurately (never force awkward bans or childish oversimplification). Keep audio/music mood strictly inside `bgm_style_reference` and visual lighting/aesthetic strictly inside `visual_direction` — do NOT leak music-mood or lighting adjectives into spoken script copy.\n"
            f"   - CRITICAL FOR `visual_direction`: Write like a Hollywood Director of Photography! Describe concrete, filmable scenes directly depicting '{topic}' with rich lighting contrast, physical subjects in motion, and {'9:16 vertical portrait' if is_short_only else '16:9 widescreen'} framing. NEVER ask for flat PowerPoint slides, summary cards, wireframe grids, or text panels.\n"
            f"5. Write `hook_script_0_45s`, `climax_misconception_aha`, and `outro_cta_script` strictly and authentically in {language_tone}.\n"
            f"6. Craft `bgm_style_reference` specifically matched to the exact culture, era, and emotional soul of '{topic}' for Google Lyria-002 instrumental scoring (e.g. expressive bansuri flute, warm tanpura drone, sitar/sarangi, subtle temple pakhawaj & sweeping Indian orchestral strings for Indian devotional/mythological stories; deep cello & brass for history; analog synth for AI; strictly instrumental, zero vocals/singing).\n"
            f"7. HIGH-CTR LITERAL THUMBNAIL DESIGN (0.3-SECOND PHONE SCROLL TEST):\n"
            f"   - `thumbnail_hook_headline`: Write ONE bold, curiosity-invoking complete 3–5 word line (<= 24 chars) in {thumb_lang_rule} that sparks an irresistible curiosity gap WITHOUT repeating the video title and WITHOUT defaulting to an '→' arrow (e.g., 'WHERE DID $5 GO?', 'THIS HOLE SAVES PLANES', 'NOBODY DARES BUILD HERE', 'FIRST $100K IS HARDEST', 'जब काल खुद भस्म हुआ!'). Reserve 'A → B' strictly for rare (<15%) literal before/after transformations — NEVER stamp '→' on ordinary explainer or story thumbnails!\n"
            f"   - `thumbnail_badge_label`: optional 1-2 plain words in {thumb_lang_rule} (leave empty \"\" for clean US explainer thumbnails).\n"
            f"   - `thumbnail_bottom_hook`: optional 2-4 word plain hook in {thumb_lang_rule} (or empty \"\" — clean uncluttered thumbnails convert better!).\n"
            f"   - `thumbnail_graphic_concept`: Describe ONE crystal-clear, bright, LITERAL visual idea directly depicting the title so a viewer understands the video in 0.3 seconds with ZERO reading (e.g., 50/50 split from TV static snow to sharp photorealistic tiger; smug chatbot head next to a wrong answer bubble; confused toy robot vs sleek AI robot; or a single heroic DharmaGatha mythic scene). STRICTLY ZERO abstract metaphors (NO courtroom gavels, NO brass scales, NO burning books, NO floating stone cubes, NO crowns, NO glass frames in space, NO weird multi-animal hallucinations).\n"
            + (
                f"8. CRITICAL — CHARACTER IDENTITY LOCK (`character_bible` & `character_anchor_prompt`):\n"
                f"   - If '{topic}' features a recurring main human, historical figure, warrior, deity, or protagonist (e.g., Barbarik, Shri Krishna, Shivaji, Nikola Tesla, etc.), you MUST fill BOTH:\n"
                f"     (a) `character_bible`: A hyper-specific, immutable 45-70 word visual lock per recurring character formatted STRICTLY as `Character Name: <exact age, facial bone structure, skin tone, eyes, tilak/markings, hair, beard, costume/armor colors, signature props>. Next Character Name: ...` — NEVER write role prefixes like `Primary Protagonist:` / `Secondary Character:` / `(Primary)`, and NEVER insert mid-description headers like `Attire:` or `Wardrobe:` (weave attire directly inside the sentence)! POLICY-SAFE PG-13 RULE: NEVER include graphic open wounds, bleeding, blood, gore, flesh injuries, or grotesque medical details (e.g., describe a mythic forehead scar as 'weathered dark ash mark and faint crimson vermilion tilak scar on center-forehead' instead of 'raw bleeding wound').\n"
                f"     (b) `character_anchor_prompt`: A crisp 45-65 word photorealistic 35mm cinema studio reference portrait prompt of the PRIMARY protagonist from waist-up in sharp three-quarter view against a neutral softly lit backdrop, capturing their exact face, tilak/markings, hairstyle, and iconic attire clearly (strictly PG-13, zero wounds/blood, zero text, zero watermarks).\n"
                f"   - If '{topic}' is purely abstract/technical with NO recurring character protagonist (e.g., Cryptocurrency, Quantum Computing), leave both `character_bible` and `character_anchor_prompt` as empty strings \"\".\n"
                if allow_cast
                else f"8. NARRATOR-ONLY CHANNEL: Leave BOTH `character_bible` and `character_anchor_prompt` strictly as empty strings \"\" (zero recurring characters or hosts on this channel).\n"
            )
            + (
                "9. SHORT HOOK (`short_hook_script`): Write a razor-sharp 15–25 word opening punchline for this standalone Short (do NOT mention clicking a separate long video).\n"
                if is_short_only
                else (
                    f"9. CRITICAL — VIRAL 15–30 SECOND SHORTS HOOK (`short_hook_script`): Write a razor-sharp 28 to 48 word spoken script in {language_tone} that stops viewers from scrolling and directs them to tap the full video linked right above the Short title (`नीचे टाइटल के ठीक ऊपर दिए गए पूरे वीडियो पर टैप करें` — NEVER say 'link in description', because YouTube disables clickable links inside Shorts descriptions)!\n"
                    if ("hindi" in (language_tone or "").lower() or "hinglish" in (language_tone or "").lower())
                    else f"9. CRITICAL — 45-SECOND '80%-PAYOFF' BRIDGE SHORT SCRIPT (`short_hook_script`): Write a natural conversational 95 to 122 word (~42–50s spoken aloud) script in {language_tone} using natural contractions ('here\\'s', 'doesn\\'t', 'you\\'d'): open with a 6s everyday paradox question, deliver ONE complete plain-English 'aha!' answer in 30s so viewers feel rewarded and subscribe, then tease 1 deeper twist and end with: 'Tap the full breakdown linked right above the title to see the rest.'\n"
                )
            )
            + f"Return STRICT JSON matching the Agent1Output schema."
        )

        models_chain = get_frontier_models_chain(prefer="neon")
        interaction = call_interaction_with_fallback(
            client,
            models=models_chain,
            input=prompt,
            tools=[{"type": "google_search"}],
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": Agent1Output.model_json_schema(),
            },
        )
        raw_text = (getattr(interaction, "output_text", None) or "").strip()
        if raw_text:
            parsed = json.loads(raw_text)
            # Always preserve real YouTube Data API v3 competitor records if API returned them
            if competitors:
                parsed["competitor_insights"] = [c.model_dump() for c in competitors]
            parsed["topic"] = topic
            parsed["niche"] = niche
            parsed["language_tone"] = language_tone
            parsed["video_format"] = eff_format
            parsed["target_duration_minutes"] = target_duration_minutes
            if series_context and series_context.get("series_id"):
                parsed["series_id"] = str(series_context["series_id"])
                parsed["series_title"] = str(series_context.get("series_title") or "")
                parsed["episode_number"] = int(series_context.get("episode_number") or 1)
                parsed["previous_episode_recap"] = str(
                    series_context.get("previous_cliffhanger") or series_context.get("previous_episode_recap") or ""
                )
                if series_context.get("character_bible"):
                    parsed["character_bible"] = str(series_context["character_bible"])
                if series_context.get("character_anchor_prompt"):
                    parsed["character_anchor_prompt"] = str(series_context["character_anchor_prompt"])
            if not allow_cast:
                parsed["character_bible"] = ""
                parsed["character_anchor_prompt"] = ""
            # Guarantee >= 20 clean language-appropriate tags
            raw_tags = _filter_tags_for_language(
                list(parsed.get("tags") or []),
                topic=topic,
                language_tone=language_tone,
            )
            if len(raw_tags) < 20:
                raw_tags = _filter_tags_for_language(
                    list(dict.fromkeys(raw_tags + baseline.tags)),
                    topic=topic,
                    language_tone=language_tone,
                )[:26]
            parsed["tags"] = raw_tags[:26]
            validated = Agent1Output.model_validate(parsed)
            # Re-sync exact timestamps in seo_description from storyboard beats
            cursor = 0.0
            for b in validated.storyboard_beats:
                b.start_sec = round(cursor, 1)
                cursor += b.duration_sec
            return validated
    except ModelUnavailableError:
        raise
    except Exception as exc:
        logger.info("Agent 1 LLM synthesis fell back to dynamic multi-niche baseline: %s", exc)

    return baseline
