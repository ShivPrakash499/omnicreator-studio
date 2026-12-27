"""
OMNI STUDIO — High-RPM US Flagship Channel Blueprints (`backend/channel_blueprints.py`)
======================================================================================
Centralized brand kits, reference-channel audio profiles (Voice + BGM + SFX), curated
YouTube Playlists, and Video To-Do Queues for the creator's 4 flagship channels:
  1. The CORE ARC   -> Recommended: CoreArc Systems   (ByteByteGo / Fireship / Reducible)
  2. Trading Titans -> Recommended: MacroCurve Finance (The Plain Bagel / Money & Macro / Whiteboard Finance)
  3. TopperLab 3D   -> Recommended: VectorLab 3D      (3Blue1Brown / Branch Education / Veritasium)
  4. Historic       -> Recommended: Meridian Brief    (PolyMatter / Wendover Productions / RealLifeLore)
"""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.config import (
    DEFAULT_CINEMA_PRESET,
    DHARMAGATHA_COMIC_PRESET,
    OmniStudioConfig,
)
from storage.db import OmniDatabase

logger = logging.getLogger("omni_studio.channel_blueprints")


FLAGSHIP_CHANNEL_BLUEPRINTS: List[Dict[str, Any]] = [
    {
        "blueprint_key": "core_arc",
        "default_channel_id": "studio_core_arc",
        "match_tokens": ("core arc", "corearc", "corestack", "stackarc", "bytearc"),
        "current_name": "CoreArc System",
        "suggested_name": "CoreArc System",
        "suggested_handle": "@CoreArcSystems",
        "alt_names": ["StackArc Visual", "ByteArc Lab"],
        "rename_reason": (
            "Keeps your 'Core Arc' brand equity while adding 'Systems' so US software engineers "
            "and SaaS advertisers instantly recognize System Design, Cloud Architecture & AI Mechanics "
            "(matching ByteByteGo / Fireship authority instead of sounding like sci-fi)."
        ),
        "reference_channels": "ByteByteGo, Fireship, Reducible",
        "rpm_range": "$10 – $18+ US RPM",
        "target_audience": "Curious everyday US viewers, tech users, students & builders who want plain-English answers",
        "country": "US",
        "default_niche": "AI & Future Tech",
        "default_language": "English (US · Tech & System Design — Fireship/ByteByteGo)",
        "default_voice_id": "en-US-AndrewMultilingualNeural",
        "default_voice_rate": "-1%",
        "default_bgm_preset": "💻 Crisp Tech & System Design Lo-Fi Pulse (ByteByteGo / Fireship Style)",
        "default_sfx_profile": "tech_ui",
        "default_video_engine": "code_motion_studio",
        "default_video_format": "long_and_short",
        "default_cinema_preset": DEFAULT_CINEMA_PRESET,
        "default_animation_style": "cinematic_ken_burns_fx",
        "default_target_minutes": 8.0,
        "weekly_long_goal": 2,
        "weekly_shorts_goal": 4,
        "publish_days": [1, 4],
        "default_dub_languages": ["de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT", "es-MX", "pt-BR", "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN"],
        "description": (
            "How AI, Apps & Everyday Technology Actually Work — visualized in plain English.\n\n"
            "Every week on CoreArc System, we reveal what really happens behind the screens you use every day — "
            "from why AI still struggles with hands and text, how Netflix streams movies without buffering, "
            "and what happens in the 0.2 seconds after you tap 'Pay' to why your phone battery slows down after 80% — "
            "with crisp visuals and zero textbook jargon.\n\n"
            "Subscribe to finally see how modern technology really works under the hood."
        ),
        "keywords": (
            '"how technology works" "how ai works explained" "everyday tech explained" "corearc system" '
            '"corearc systems" "why ai cant draw hands" "how netflix streams" "tap to pay explained" '
            '"tech mysteries explained" "plain english tech" "how apps work"'
        ),
        "profile_pic_prompt": (
            "Ultra-clean minimalist 1:1 circular-safe YouTube logo icon for 'CoreArc Systems' software architecture channel. "
            "Sculptural geometric glowing cyan and emerald layered architectural arc symbol formed from sleek luminous "
            "circuit nodes and clean vector rings centered on a deep obsidian GitHub-dark slate background (#0A0F1A). "
            "Fireship and ByteByteGo precision tech brand aesthetic, razor-sharp 3D studio lighting, ZERO text or letters."
        ),
        "banner_prompt": (
            "Widescreen 2560x1440 minimalist dark-mode YouTube channel banner for a System Design & AI Architecture channel "
            "(inspired by ByteByteGo, Fireship, and Vercel). Deep obsidian slate canvas (#0A0F1A) with subtle dark blueprint grid, "
            "luminous electric cyan and emerald distributed-system node graphs, glowing microservices flow arrows, and neural "
            "attention tensor beams symmetrically balanced inside the center horizontal desktop/mobile safe zone, sleek studio glow, ZERO text."
        ),
        "playlists": [
            {
                "title": "Everyday AI & Tech Mysteries",
                "description": "Plain-English visual answers to why AI makes weird mistakes, how Shazam hears songs, and how phone batteries age.",
            },
            {
                "title": "How Everyday Apps Actually Work",
                "description": "What happens behind the screen when you watch Netflix, tap Apple Pay, check Google Maps traffic, or call an Uber.",
            },
            {
                "title": "Hidden Rules Inside Your Devices",
                "description": "Why deleted files aren't really gone, how Wi-Fi passes through walls, and how everyday gadgets protect your data.",
            },
            {
                "title": "Tech Secrets in 45 Seconds (Shorts)",
                "description": "45-second native 9:16 visual tech breakthroughs with one complete everyday 'aha!' answer.",
            },
        ],
        "todo_videos": [
            {"playlist": "Everyday AI & Tech Mysteries", "title": "Why AI Still Can't Draw Hands or Text Perfectly", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 Spearhead #1 | Plain-English pixel-pattern analogy showing why AI predicts flat textures instead of 3D finger bones or spelling rules (zero math/jargon). | Pinned Question: What's the dumbest or funniest mistake ChatGPT or Gemini made for you this week?"},
            {"playlist": "How Everyday Apps Actually Work", "title": "How Netflix Streams Movies Without Buffering (Even on Slow Wi-Fi)", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 Spearhead #2 | Hidden neighborhood hard-drive boxes inside local internet providers pre-loaded at 3 AM + instant quality-switching frames. | Pinned Question: What's the worst buffering moment you've ever had during a live game or season finale?"},
            {"playlist": "How Everyday Apps Actually Work", "title": "What Happens in the 0.2 Seconds After You Tap \"Pay\"", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 Spearhead #3 | Follow a coffee-shop tap from one-time digital disguise token to bank fraud check and green checkmark in 200 milliseconds (zero B2B jargon). | Pinned Question: Do you trust phone tap-to-pay more than physical cards, or do you still carry cash?"},
            {"playlist": "Tech Secrets in 45 Seconds (Shorts)", "title": "What Happens in 0.2 Seconds When You Tap \"Pay\" #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Reveals how your phone invents a disposable card number so thieves can't clone it + CTA to full Tap-to-Pay Long video."},
            {"playlist": "Hidden Rules Inside Your Devices", "title": "Why Your Phone Battery Degrades Faster After 80% (The 20–80 Rule)", "content_type": "long", "target_minutes": 8.0, "notes": "Crowded stadium parking-lot analogy showing lithium ions squeezing into the last 20% of battery spots and generating heat. | Pinned Question: Do you charge your phone to 100% overnight, or cap it at 80%?"},
            {"playlist": "Tech Secrets in 45 Seconds (Shorts)", "title": "Why Charging Your Phone From 80% to 100% Takes So Long #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Parking-lot visual explaining fast 0-80% fill vs slow 80-100% trickle + CTA to full Phone Battery Long video."},
            {"playlist": "How Everyday Apps Actually Work", "title": "How Google Maps Predicts Traffic Jams Before They Even Happen", "content_type": "long", "target_minutes": 8.0, "notes": "Anonymous pocket speed sensors + Tuesday-rain memory patterns + why routing everyone down one side street can accidentally create a brand-new jam. | Pinned Question: Has Google Maps or Waze ever sent you down a 'shortcut' that was way worse?"},
            {"playlist": "How Everyday Apps Actually Work", "title": "How Uber Finds Your Closest Driver in 0.3 Seconds", "content_type": "long", "target_minutes": 8.0, "notes": "Why the nearest car on the map isn't the fastest across rivers or highway dividers, visualized with glowing city honeycomb zones (zero H3/API code jargon). | Pinned Question: What's the weirdest route a rideshare app ever took you on?"},
            {"playlist": "Everyday AI & Tech Mysteries", "title": "How Shazam Identifies Any Song in 3 Seconds Inside a Noisy Cafe", "content_type": "long", "target_minutes": 8.0, "notes": "Star-constellation audio fingerprint analogy showing how 3 loudest musical peaks cut straight through coffee grinders and chatter. | Pinned Question: What's the best song Shazam ever rescued for you right before it ended?"},
            {"playlist": "Hidden Rules Inside Your Devices", "title": "Why Deleting a File Doesn't Actually Erase It From Your Phone or Laptop", "content_type": "long", "target_minutes": 8.0, "notes": "Library index-card analogy showing why tearing out the catalog card leaves your actual photos sitting untouched on the storage chip until overwritten. | Pinned Question: How many gigabytes of old photos are still sitting on your phone right now?"},
            {"playlist": "Tech Secrets in 45 Seconds (Shorts)", "title": "Why AI Still Struggles With Hands and Spelling on Signs #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Shows why AI paints finger-like pixel patterns without counting 3D bones + CTA to full AI Hands Long video."},
            {"playlist": "Tech Secrets in 45 Seconds (Shorts)", "title": "How Shazam Names Any Song in 3 Seconds Inside a Loud Room #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Audio star-constellation match over cafe noise + CTA to full Shazam Long video."},
        ],
    },
    {
        "blueprint_key": "trading_titans",
        "default_channel_id": "studio_trading_titans",
        "match_tokens": ("trading titans", "macrocurve", "clearwealth", "wealthledger", "clearmath"),
        "current_name": "MacroCurve Finance",
        "suggested_name": "MacroCurve Finance",
        "suggested_handle": "@MacroCurveFinance",
        "alt_names": ["WealthLedger Visual", "ClearMath Finance"],
        "rename_reason": (
            "'Trading' puts a channel in YouTube's risky day-trading/hype advertiser bucket (lower CPM). "
            "'MacroCurve Finance' signals institutional personal finance, US tax math & macroeconomics "
            "(matching The Plain Bagel & Money & Macro to unlock $15–$28+ US finance RPM)."
        ),
        "reference_channels": "The Plain Bagel, Money & Macro, Whiteboard Finance",
        "rpm_range": "$12 – $28+ US RPM",
        "target_audience": "US working adults aged 25–54, index investors & personal-finance planners",
        "country": "US",
        "default_niche": "Finance & Investing",
        "default_language": "English (US · Finance & Macro — Plain Bagel/Money & Macro)",
        "default_voice_id": "en-US-BrianMultilingualNeural",
        "default_voice_rate": "-1%",
        "default_bgm_preset": "💼 Executive Finance & Documentary (Sleek Piano, Strings & Modern Pulse)",
        "default_sfx_profile": "finance_editorial",
        "default_video_engine": "code_motion_studio",
        "default_video_format": "long_and_short",
        "default_cinema_preset": DEFAULT_CINEMA_PRESET,
        "default_animation_style": "cinematic_ken_burns_fx",
        "default_target_minutes": 7.0,
        "weekly_long_goal": 2,
        "weekly_shorts_goal": 5,
        "publish_days": [0, 4],
        "default_dub_languages": ["de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT", "es-MX", "pt-BR", "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN"],
        "description": (
            "Personal Finance, US Tax Math & Macroeconomics — visualized with zero hype.\n\n"
            "Welcome to MacroCurve Finance (formerly Trading Titans). We turn complex financial decisions "
            "into crystal-clear visual math: animated compound-interest curves, Roth IRA vs. 401(k) tax-bracket "
            "waterfalls, 30-year mortgage amortization breakdowns, Federal Reserve balance sheets, and real "
            "historical S&P 500 backtests.\n\n"
            "No get-rich-quick noise — just calm, evidence-backed financial literacy built for long-term wealth. "
            "Subscribe for 2 visual deep dives every week."
        ),
        "keywords": (
            '"personal finance" "investing for beginners" "roth ira vs 401k" "compound interest math" '
            '"macroeconomics explained" "us tax brackets" "mortgage amortization" "s&p 500 backtest" '
            '"macrocurve finance" "wealth building" "financial literacy"'
        ),
        "profile_pic_prompt": (
            "Ultra-clean minimalist 1:1 circular-safe institutional YouTube channel icon for 'MacroCurve Finance'. "
            "Sculptural brushed warm gold and emerald exponential wealth curve rising inside a refined circular emblem "
            "on a deep Wall Street midnight-navy background (#08141E). Calm, trustworthy editorial aesthetic inspired by "
            "The Plain Bagel and The Economist, crisp subtle rim light, ZERO text, ZERO crypto coins or dollar-bill clichés."
        ),
        "banner_prompt": (
            "Widescreen 2560x1440 sleek editorial dark-navy YouTube channel banner for a Personal Finance & Macroeconomics "
            "visualizer channel (inspired by The Plain Bagel and Money & Macro). Deep midnight navy-emerald backdrop (#08141E) "
            "with subtle crisp golden compound-growth spline curves, clean translucent vertical financial bar geometry, and "
            "warm ambient architectural lighting framed cleanly inside the center safe zone, institutional authority, ZERO text."
        ),
        "playlists": [
            {
                "title": "Compound Wealth Visualized",
                "description": "Plain-English visual math behind your first $100K, $1M milestones, and long-term index investing.",
            },
            {
                "title": "Everyday Housing & Debt Math",
                "description": "Honest side-by-side numbers on Rent vs. Buy, 30-year mortgages, extra principal payments, and credit cards.",
            },
            {
                "title": "Simple Paycheck & Tax Math",
                "description": "Crystal-clear visual breakdowns of pay raises, tax brackets, Roth IRA vs. 401(k), and retirement rules.",
            },
            {
                "title": "60-Second Money Math (Shorts)",
                "description": "45-second native 9:16 everyday money truths that save thousands over a lifetime.",
            },
        ],
        "todo_videos": [
            {"playlist": "Compound Wealth Visualized", "title": "Why Your First $100,000 Takes 7.8 Years (And the Next $100K Takes 3)", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 #1 | Snowball compounding math at $750/month showing the exact crossover year when your money works harder than your paycheck (zero tax-code jargon). | Pinned Question: Honest poll: If you had $500/month extra today — Roth IRA, S&P 500 index fund, or pay down mortgage?"},
            {"playlist": "Everyday Housing & Debt Math", "title": "Rent vs. Buy a $400,000 Home: The Honest 10-Year Math", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 #2 | Plain-English side-by-side comparison counting hidden property taxes, roof repairs, insurance, closing fees, and investing the down payment. | Pinned Question: In your city right now, is renting actually cheaper than buying a starter home?"},
            {"playlist": "Everyday Housing & Debt Math", "title": "Why Paying $100 Extra on a Mortgage Cuts Years Off Your Loan", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 #3 | Visual month-1 breakdown showing why ~80% of early payments go to bank interest — and how $100 extra hits raw principal directly. | Pinned Question: Would you pay off a 6.5% mortgage early, or invest the extra $100 in the S&P 500?"},
            {"playlist": "60-Second Money Math (Shorts)", "title": "Why Paying $100 Extra on Your Mortgage Saves $48,000 #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Early principal snowball cutting years of bank interest + CTA to full Extra Mortgage Payment Long video."},
            {"playlist": "Compound Wealth Visualized", "title": "How $500 a Month Quietly Grows Into $1,000,000 (And What Waiting 5 Years Costs)", "content_type": "long", "target_minutes": 8.0, "notes": "Twin saver visual (starting at 25 vs 30) showing why 5 early years beat 25 late years of saving. | Pinned Question: What's the one money lesson you wish high school had actually taught in plain English?"},
            {"playlist": "Everyday Housing & Debt Math", "title": "Why a 30-Year Mortgage Actually Costs Double the House Price", "content_type": "long", "target_minutes": 8.0, "notes": "Clean visual timeline on a $350,000 house showing total cash paid vs sticker price — and 15-year vs biweekly payment shortcuts. | Pinned Question: Did the total 30-year interest number surprise you when you saw your first mortgage sheet?"},
            {"playlist": "Simple Paycheck & Tax Math", "title": "Why Getting a Pay Raise Can NEVER Lower Your Take-Home Pay", "content_type": "long", "target_minutes": 7.5, "notes": "Animated overflowing water buckets debunking the #1 workplace myth about 'jumping into a higher tax bracket' (zero IRS Section numbers). | Pinned Question: Have you ever heard a coworker say they turned down overtime because of 'tax brackets'?"},
            {"playlist": "Everyday Housing & Debt Math", "title": "Why Minimum Credit Card Payments Keep You in Debt for 17 Years", "content_type": "long", "target_minutes": 8.0, "notes": "How a $5,000 card balance quietly balloons past $11,400 at 22% interest — and how fixed payments break the trap. | Pinned Question: Do you prefer knocking out the smallest debt first (snowball) or the highest interest rate first?"},
            {"playlist": "Compound Wealth Visualized", "title": "Index Funds vs. Rental Property: Honest 20-Year Math With Zero Hype", "content_type": "long", "target_minutes": 8.0, "notes": "Calm side-by-side comparison of passive S&P 500 growth vs rental leverage, vacancies, property taxes, and 2 AM repairs (zero IRR jargon). | Pinned Question: Would you rather own 100% hands-off index funds or a physical rental house you can see?"},
            {"playlist": "60-Second Money Math (Shorts)", "title": "Why Your First $100K Takes Longer Than $100K to $300K #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Snowball crossover visual + CTA to full First $100,000 Long video."},
            {"playlist": "60-Second Money Math (Shorts)", "title": "Why 4% Inflation Quietly Eats One-Third of Idle Cash in 10 Years #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Grocery-cart purchasing power comparison vs high-yield savings."},
            {"playlist": "60-Second Money Math (Shorts)", "title": "Why a Pay Raise NEVER Costs You More in Taxes Than You Earn #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | 3 tax buckets filling step-by-step + CTA to full Pay Raise Tax Brackets Long video."},
        ],
    },
    {
        "blueprint_key": "topperlab",
        "default_channel_id": "UCuYzy1OoXmzIdjRP8cgUmRw",
        "match_tokens": ("topperlab", "toperslab", "vectorlab", "prismlab", "apexphysics"),
        "current_name": "VectorLab 3D",
        "suggested_name": "VectorLab 3D",
        "suggested_handle": "@VectorLab3D",
        "alt_names": ["PrismLab 3D", "ApexPhysics 3D"],
        "rename_reason": (
            "'Topper' is Indian exam-prep slang unfamiliar to US/EU STEM audiences. "
            "'VectorLab 3D' keeps your 'Lab 3D' identity while instantly positioning the channel "
            "alongside 3Blue1Brown, Branch Education & Veritasium for $8–$14+ US STEM RPM!"
        ),
        "reference_channels": "3Blue1Brown, Branch Education, Practical Engineering, Veritasium",
        "rpm_range": "$8 – $14 US RPM",
        "target_audience": "US college students, engineers & curious STEM minds worldwide",
        "country": "US",
        "default_niche": "Science & Space",
        "default_language": "English (US · Science & Physics — 3Blue1Brown/Veritasium)",
        "default_voice_id": "en-US-BrianMultilingualNeural",
        "default_voice_rate": "-1%",
        "default_bgm_preset": "🔬 Curious Science & Piano Wonder (3Blue1Brown / Veritasium Style)",
        "default_sfx_profile": "science_lab",
        "default_video_engine": "code_motion_studio",
        "default_video_format": "long_and_short",
        "default_cinema_preset": DEFAULT_CINEMA_PRESET,
        "default_animation_style": "cinematic_ken_burns_fx",
        "default_target_minutes": 7.0,
        "weekly_long_goal": 2,
        "weekly_shorts_goal": 5,
        "publish_days": [1, 4],
        "default_dub_languages": ["de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT", "es-MX", "pt-BR", "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN"],
        "description": (
            "Physics, Engineering & How Things Actually Work — visualized in 3D.\n\n"
            "Welcome to VectorLab 3D (formerly TopperLab 3D). We reveal the invisible forces powering modern "
            "technology and nature — from electromagnetic energy fields around wires, transistors, and GPS "
            "relativity to jet engines, fiber optics, and counterintuitive math paradoxes — through clear, "
            "intuitive 3D animated visualizers.\n\n"
            "Made for curious minds, engineers, and lifelong learners. Subscribe for 2 deep visual explainers every week!"
        ),
        "keywords": (
            '"physics explained" "how things work 3d" "3blue1brown style" "branch education" '
            '"engineering animated" "electromagnetism visualized" "transistors explained" '
            '"vectorlab 3d" "topperlab 3d" "stem visual explainer" "veritasium style"'
        ),
        "profile_pic_prompt": (
            "Ultra-clean iconic 1:1 circular-safe YouTube logo emblem for 'VectorLab 3D' physics and engineering channel "
            "(inspired by 3Blue1Brown's unforgettable circular iris icon). Deep blackboard obsidian background (#060B16) "
            "featuring a sculptural luminous sapphire-cyan and warm physics-gold 3D optical vector ring with subtle glowing "
            "electromagnetic wave arcs centered symmetrically, razor-sharp 3D studio render, ZERO text."
        ),
        "banner_prompt": (
            "Widescreen 2560x1440 cinema-grade dark STEM YouTube channel banner for 'VectorLab 3D' (inspired by "
            "3Blue1Brown, Branch Education, and Veritasium). Deep blackboard navy-obsidian backdrop (#060B16) with glowing "
            "3D electromagnetic field rings, a crystal optical prism refracting cyan and golden light vectors, and subtle "
            "precision mathematical wave curves balanced cleanly inside the center safe zone, ZERO text."
        ),
        "playlists": [
            {
                "title": "How Everyday Machines Work",
                "description": "3D cutaways of airplane windows, noise-canceling headphones, jet engines, GPS, and things you use every day.",
            },
            {
                "title": "Everyday Physics Mysteries",
                "description": "Plain-English visual answers to microwave door meshes, highway bridge gaps, magnets, and everyday forces.",
            },
            {
                "title": "Electricity & Everyday Tech 3D",
                "description": "How wireless chargers, induction stoves, touchscreens, and phone sensors work with zero equations.",
            },
            {
                "title": "60-Second Science Secrets (Shorts)",
                "description": "45-second native 9:16 3D science 'aha!' moments anyone can understand instantly.",
            },
        ],
        "todo_videos": [
            {"playlist": "How Everyday Machines Work", "title": "Why Airplane Windows Have That Tiny Hole at the Bottom", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 Spearhead #1 | 3D triple-pane cabin window cutaway showing how that tiny breather hole puts 100% of cabin pressure on the outer pane and stops fogging (zero equations). | Pinned Question: Which everyday machine always felt like black magic to you as a kid?"},
            {"playlist": "How Everyday Machines Work", "title": "How Noise-Canceling Headphones Erase Sound Before You Hear It", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 Spearhead #2 | Water-ripple analogy showing how a tiny outer mic flips airplane engine rumble upside-down in milliseconds (zero wave equations!). | Pinned Question: Do noise-canceling headphones feel peaceful to you, or give you that weird 'eardrum pressure' feeling?"},
            {"playlist": "Everyday Physics Mysteries", "title": "Why Your Microwave Has a Metal Mesh on the Glass Door", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 Spearhead #3 | Basketball-vs-tennis-net visual showing why 5-inch heating waves bounce safely stay inside while tiny light waves let you watch your food. | Pinned Question: What's one kitchen appliance you use every day without knowing how it actually works inside?"},
            {"playlist": "60-Second Science Secrets (Shorts)", "title": "Why Airplane Windows Need That Tiny Breather Hole #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | 3-pane window pressure cutaway + CTA to full Airplane Window Long video."},
            {"playlist": "Electricity & Everyday Tech 3D", "title": "How Wireless Chargers Push Power Through Plastic Without Sparks", "content_type": "long", "target_minutes": 8.0, "notes": "Invisible magnetic-swing analogy showing two flat copper coils passing energy safely right through a rubber phone case and your fingers. | Pinned Question: Do you prefer wireless charging pads or plugging in a fast cable?"},
            {"playlist": "60-Second Science Secrets (Shorts)", "title": "Why Microwaves Can't Escape That Tiny Door Mesh #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | 5-inch heating wave vs 2mm metal holes + CTA to full Microwave Door Long video."},
            {"playlist": "How Everyday Machines Work", "title": "How Your Phone Knows Where You Are in the Middle of the Ocean (GPS)", "content_type": "long", "target_minutes": 8.0, "notes": "Lightning-and-thunder stopwatch analogy showing how 4 orbiting satellites pinpoint your blue dot with zero cell towers or Wi-Fi. | Pinned Question: Could you still navigate across a new city today using only paper maps?"},
            {"playlist": "Electricity & Everyday Tech 3D", "title": "How an Induction Stove Boils Water in 60 Seconds While Staying Cool", "content_type": "long", "target_minutes": 8.0, "notes": "Why an ice cube doesn't melt right next to a boiling steel pot on the exact same glass cooktop — explained with spinning magnets. | Pinned Question: Gas flame, electric coil, or induction cooktop — which one wins in your kitchen?"},
            {"playlist": "How Everyday Machines Work", "title": "How a Jet Engine Squeezes Freezing Thin Air Into 1,000 MPH Thrust", "content_type": "long", "target_minutes": 8.0, "notes": "Clean 3D cutaway of the giant front fan pulling 1.2 tons of air every second — and why 80% of the air actually bypasses the flames. | Pinned Question: Window seat over the wing/engine or aisle seat — where do you always sit?"},
            {"playlist": "Everyday Physics Mysteries", "title": "Why Highway Bridges Roll on Hidden Steel Bearings and Metal Teeth", "content_type": "long", "target_minutes": 8.0, "notes": "What those loud metal 'finger joints' you drive over actually do when summer heat stretches a steel bridge by over a foot. | Pinned Question: What piece of everyday road or building engineering did you never notice until someone pointed it out?"},
            {"playlist": "60-Second Science Secrets (Shorts)", "title": "How a Phone Screen Knows Where Your Bare Finger Is (But Ignores Gloves) #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Visualizes how skin's natural tiny charge tugs an invisible grid under the glass."},
            {"playlist": "60-Second Science Secrets (Shorts)", "title": "How Noise-Canceling Headphones Play 'Anti-Sound' to Create Silence #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Upside-down sound wave canceling cabin roar + CTA to full Headphones Long video."},
        ],
    },
    {
        "blueprint_key": "historic",
        "default_channel_id": "UCnayJjtG-gXpnFKbXw7N03w",
        "match_tokens": ("historic", "meridian brief", "atlasshift", "geoscale", "atlasvector"),
        "current_name": "Meridian Brief",
        "suggested_name": "Meridian Brief",
        "suggested_handle": "@meridianbrief-shift",
        "alt_names": ["AtlasShift", "GeoScale"],
        "rename_reason": (
            "'historic' (lowercase generic dictionary word) is hard to rank in search and boxes the channel "
            "into ancient history only. 'Meridian Brief' instantly evokes Wendover Productions, PolyMatter & "
            "The Economist — opening high-RPM US business, logistics, aviation & geopolitics sponsors ($8–$14+ RPM)!"
        ),
        "reference_channels": "PolyMatter, Wendover Productions, RealLifeLore",
        "rpm_range": "$8 – $14 US RPM",
        "target_audience": "US curious professionals, business/geopolitics fans & documentary viewers",
        "country": "US",
        "default_niche": "History & Geopolitics",
        "default_language": "English (US · Geopolitics & Essays — Wendover/PolyMatter)",
        "default_voice_id": "en-US-AndrewMultilingualNeural",
        "default_voice_rate": "-1%",
        "default_bgm_preset": "🗺️ Geopolitics & Business Essay (Wendover / PolyMatter Editorial Pulse)",
        "default_sfx_profile": "geo_documentary",
        "default_video_engine": "code_motion_studio",
        "default_video_format": "long_and_short",
        "default_cinema_preset": DEFAULT_CINEMA_PRESET,
        "default_animation_style": "cinematic_ken_burns_fx",
        "default_target_minutes": 7.5,
        "weekly_long_goal": 2,
        "weekly_shorts_goal": 5,
        "publish_days": [2, 5],
        "default_dub_languages": ["de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT", "es-MX", "pt-BR", "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN"],
        "description": (
            "Geopolitics, Global Logistics & Business Case Studies — explained through animated maps & data.\n\n"
            "Welcome to Meridian Brief (formerly Historic). Every week we unpack the hidden geography, supply "
            "chains, and economic forces shaping our world — from why US high-speed rail costs 10x more and how "
            "Nvidia & ASML built unbreakable monopolies to the 5 narrow sea chokepoints controlling global trade.\n\n"
            "Crisp visual essays inspired by modern documentary journalism. Subscribe for 2 deep-dive briefings every week."
        ),
        "keywords": (
            '"geopolitics explained" "business case study" "wendover style" "polymatter style" '
            '"global logistics" "animated maps" "supply chain documentary" "nvidia monopoly" '
            '"meridian brief" "reallifelore style" "economic geography" "infrastructure explained"'
        ),
        "profile_pic_prompt": (
            "Ultra-clean minimalist 1:1 circular-safe editorial YouTube channel icon for 'Meridian Brief' geopolitics "
            "and business documentary channel (inspired by Wendover Productions, PolyMatter, and The Economist). "
            "Deep cartographic charcoal-slate background (#0D131D) featuring a sculptural minimalist warm amber-gold "
            "and subtle crimson compass meridian globe arc emblem centered cleanly, sharp geometric precision, ZERO text."
        ),
        "banner_prompt": (
            "Widescreen 2560x1440 sleek editorial dark cartographic YouTube channel banner for 'Meridian Brief' "
            "(inspired by Wendover Productions and PolyMatter). Deep dark slate-navy world map canvas (#0D131D) with "
            "delicate topographic contour lines, glowing amber maritime shipping route arcs, subtle crimson geopolitical "
            "waypoints, and clean grid longitude lines balanced neatly inside the center safe zone, ZERO text."
        ),
        "playlists": [
            {
                "title": "Everyday Map Mysteries",
                "description": "Animated maps explaining missing bridges, invisible population lines, empty continents, and weird borders.",
            },
            {
                "title": "Global Routes & Everyday Prices",
                "description": "How Panama lakes, overnight cargo hubs, undersea cables, and sea lanes shape everyday life.",
            },
            {
                "title": "Hidden Megaprojects & Chokepoints",
                "description": "Real animated world maps unpacking bold tunnels, canals, energy grids, and global shortcuts.",
            },
            {
                "title": "60-Second Map Mysteries (Shorts)",
                "description": "45-second native 9:16 animated geography & real-world logistics hooks.",
            },
        ],
        "todo_videos": [
            {"playlist": "Everyday Map Mysteries", "title": "Why No Bridge Crosses the 9-Mile Strait of Gibraltar (Yet)", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 #1 | Spain and Morocco sit just 9 miles apart — animated seafloor map revealing 3,000-foot underwater canyons, two-layer Atlantic currents, and the 2030 undersea rail tunnel plan. | Pinned Question: Would you take an undersea train from Europe to Africa if the Gibraltar tunnel opens by 2030?"},
            {"playlist": "Everyday Map Mysteries", "title": "Why 80% of Americans Live East of This One Invisible Line", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 #2 | Natural Earth US map splitting right down the 100th Meridian where annual rainfall drops below 20 inches, linking the Rocky Mountain rain shadow to cities, farms, and night lights. | Pinned Question: Do you live East or West of this line — and can you feel the landscape change when you drive across it?"},
            {"playlist": "Global Routes & Everyday Prices", "title": "How One Freshwater Lake in Panama Quietly Controls US Grocery Prices", "content_type": "long", "target_minutes": 8.0, "notes": "Phase 3 #3 | Animated water-elevator lock cutaway showing why every Panama Canal ship flushes 50 million gallons of fresh rainwater from Gatun Lake — and how drought reroutes East Coast cargo. | Pinned Question: Did you realize the Panama Canal runs on fresh rainwater instead of ocean water?"},
            {"playlist": "60-Second Map Mysteries (Shorts)", "title": "Why There's Zero Bridge Across the 9-Mile Gap Between Europe and Africa #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | 3,000-foot Strait of Gibraltar canyon vs Golden Gate Bridge height + CTA to full Gibraltar Long video."},
            {"playlist": "Everyday Map Mysteries", "title": "Why Planes Still Avoid Flying Straight Over the Pacific Ocean (And Tibet)", "content_type": "long", "target_minutes": 8.0, "notes": "3D globe string test showing why 'curved' Alaska routes are thousands of miles shorter — plus 29,000-foot Himalayan cabin-oxygen and emergency-airport rules. | Pinned Question: What's the longest non-stop flight route you've ever tracked on the seatback map?"},
            {"playlist": "60-Second Map Mysteries (Shorts)", "title": "Why 80% of Americans Live on One Side of This Invisible Map Line #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | US night-lights map splitting down the 20-inch rainfall line + CTA to full 100th Meridian Long video."},
            {"playlist": "Global Routes & Everyday Prices", "title": "How Amazon & FedEx Move Your Package 2,000 Miles Overnight While You Sleep", "content_type": "long", "target_minutes": 8.0, "notes": "Animated US midnight flight map converging on Memphis and Louisville where 150 cargo jets swap 1.5 million boxes in 3 hours before dawn. | Pinned Question: What's the fastest an online order has ever shown up at your front door?"},
            {"playlist": "Everyday Map Mysteries", "title": "Why Nobody Lives in 80% of Canada and Australia (Animated Map)", "content_type": "long", "target_minutes": 8.0, "notes": "Why 90% of Canadians live within 100 miles of the US border (bare granite Canadian Shield) while Australians hug one green coastal rim. | Pinned Question: Which massive empty region on the world map fascinates you the most?"},
            {"playlist": "Global Routes & Everyday Prices", "title": "Why 99% of International Internet Still Uses Undersea Cables (Not Satellites)", "content_type": "long", "target_minutes": 8.0, "notes": "Garden-hose-thin glass cables crossing ocean trenches, fishing-anchor cuts, and specialized repair ships splicing hair-thin glass at sea. | Pinned Question: Did you assume your overseas video calls bounced off satellites or traveled under the ocean?"},
            {"playlist": "Everyday Map Mysteries", "title": "Why Time Zones Have Such Weird Zig-Zag Borders Around the World", "content_type": "long", "target_minutes": 8.0, "notes": "Why China uses 1 single clock across 3,000 miles, why crossing one border shifts time by 3 hours 30 minutes, and how train wrecks invented time zones. | Pinned Question: Should the US abolish Daylight Saving Time permanently — yes or no?"},
            {"playlist": "60-Second Map Mysteries (Shorts)", "title": "Why Airlines Make More Profit From Credit Cards Than Flying Planes #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | Frequent-flyer mile sales to big banks vs razor-thin seat profits."},
            {"playlist": "60-Second Map Mysteries (Shorts)", "title": "Why Ships and Planes Follow Curved Lines on Every Flat Map #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "45s 80%-Payoff Native 9:16 Bridge Short | 3D globe shortcut vs flat map illusion + CTA to full Pacific Flight Routes Long video."},
        ],
    },
    {
        "blueprint_key": "dharmagatha",
        "default_channel_id": "UCSgIxfNl4oZa_2lwLAN9FZw",
        "match_tokens": ("dharmagatha", "dharma gatha", "धर्मगाथा", "dharmagathaepic"),
        "current_name": "DharmaGatha (धर्मगाथा)",
        "suggested_name": "DharmaGatha (धर्मगाथा)",
        "suggested_handle": "@dharmagathaepic",
        "alt_names": ["DharmaGatha Epic", "Sanatan Comic Katha"],
        "rename_reason": (
            "DharmaGatha (धर्मगाथा) pairs painterly Amar Chitra Katha Indian mythic graphic-novel visuals "
            "(Multi-Character Lock + Motion-Comic Panel FX + Multi-Voice Character Acting + Bold War/Devotional Score & SFX) "
            "with pan-India regional dubs (Tamil, Telugu, Bengali, Marathi) for massive volume and retention."
        ),
        "reference_channels": "Amar Chitra Katha Graphic Novels, Epic Sanatan Katha & Mahabharata/Ramayana Storytellers",
        "rpm_range": "Massive Pan-India Volume + Multi-Language Regional Dubs (Hindi, Tamil, Telugu, Bengali, Marathi)",
        "target_audience": "Indian families, mythology lovers & global Indian diaspora",
        "country": "IN",
        "default_niche": "Religious & Devotional",
        "default_language": "Hindi (Expressive Storytelling)",
        "default_voice_id": "hi-IN-MadhurNeural",
        "default_voice_rate": "+6%",
        "default_bgm_preset": "🪔 Indian Devotional & Bhakti (Bansuri Flute, Tanpura, Sitar & Strings)",
        "default_sfx_profile": "mythic_comic",
        "default_video_engine": "comic_motion_studio",
        "default_video_format": "long_and_short",
        "default_cinema_preset": DHARMAGATHA_COMIC_PRESET,
        "default_animation_style": "cartoon_2d_full_bleed",
        "default_enable_comic_bubbles": False,
        "default_target_minutes": 5.5,
        "weekly_long_goal": 3,
        "weekly_shorts_goal": 7,
        "publish_days": [0, 3, 5],
        "default_dub_languages": ["ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN"],
        "description": (
            "महाभारत, रामायण, शिव पुराण और सनातन धर्म की अनसुनी गाथाएँ — भारतीय कॉमिक और ग्राफिक नॉवेल शैली में!\n\n"
            "Welcome to DharmaGatha (धर्मगाथा). Every week we bring timeless Indian mythology, epic warrior battles, "
            "and sacred festival mysteries to life through rich Amar Chitra Katha style graphic-novel art, character-voiced "
            "storytelling, and dramatic orchestral soundscapes.\n\n"
            "Subscribe for epic Mahabharata, Ramayana, Hanuman & Mahadev comic episodes + festival Shorts!"
        ),
        "keywords": (
            '"dharmagatha" "mahabharata hindi story" "indian mythology comic" "amar chitra katha style" '
            '"ramayana katha" "shiv puran rahasya" "sanatan dharma" "hanuman katha" "krishna leela" "hindu mythology"'
        ),
        "profile_pic_prompt": (
            "Iconic 1:1 circular-safe painterly Indian mythic graphic-novel YouTube channel emblem for 'DharmaGatha'. "
            "Radiant antique-gold sacred lotus and spinning Sudarshan-inspired solar chakra glowing against deep midnight temple indigo "
            "with bold hand-inked Amar Chitra Katha linework and warm saffron rim glow, ZERO text."
        ),
        "banner_prompt": (
            "Widescreen 2560x1440 epic painterly Indian mythic graphic-novel YouTube channel banner for 'DharmaGatha' "
            "(Amar Chitra Katha deluxe comic art style). Sweeping ancient sandstone temple silhouettes at golden twilight, "
            "volumetric divine sunbeams, glowing saffron embers, and mystical mountain mist framed cleanly inside the center safe zone, ZERO text."
        ),
        "playlists": [
            {
                "title": "Bal Krishna Vrindavan Series",
                "description": "Clean full-bleed 2D Amar Chitra Katha animated episodes of Bal Shri Krishna's playful Gokul & Vrindavan leelas with timeless life morals.",
            },
            {
                "title": "Mahabharata Untold Wars & Mysteries",
                "description": "High-drama graphic-novel episodes of Kurukshetra's fiercest clashes, boons, and untold mysteries.",
            },
            {
                "title": "Ramayana & Hanuman Katha",
                "description": "Epic illustrated tales of Shri Ram, Bajrang Bali, and Lanka's untold battles.",
            },
            {
                "title": "Shiv Puran & Jyotirlinga Rahasya",
                "description": "Sacred stories of Mahadev, Adi Shakti, and the 12 Jyotirlingas in mythic comic art.",
            },
            {
                "title": "Festival & Ekadashi Special (Shorts)",
                "description": "Fast 45-second illustrated comic Shorts for Ekadashi, Jayantis, and sacred Indian festivals.",
            },
        ],
        "todo_videos": [
            {"playlist": "Mahabharata Untold Wars & Mysteries", "title": "भीम vs दुर्योधन: कुरुक्षेत्र का अंतिम प्रलयंकारी गदा-युद्ध! (Mahabharata Climax Comic)", "content_type": "long", "target_minutes": 7.0, "notes": "Multi-voice Bheem, Duryodhana & Shri Krishna dialogue, howling battlefield wind, mace clashes & bold war score."},
            {"playlist": "Mahabharata Untold Wars & Mysteries", "title": "भीष्म पितामह ने प्राण त्यागने के लिए मकर संक्रांति का इंतजार क्यों किया?", "content_type": "long", "target_minutes": 7.5, "notes": "Shikhandi battle, Ichha Mrityu boon & Uttarayan Moksha comic panels."},
            {"playlist": "Mahabharata Untold Wars & Mysteries", "title": "जब श्रीकृष्ण ने समय रोक दिया: महाभारत का 45 मिनट का रहस्य! (Vishwaroop Darshan)", "content_type": "long", "target_minutes": 7.5, "notes": "Frozen battlefield arrows, Shri Krishna & Arjuna dialogue & cosmic Vishwaroop reveal."},
            {"playlist": "Ramayana & Hanuman Katha", "title": "श्रीराम ने अपनी अंगूठी पाताल में क्यों फेंकी? हनुमान जी का सबसे बड़ा इम्तिहान!", "content_type": "long", "target_minutes": 7.0, "notes": "Multi-voice Shri Ram, Shri Hanuman & Naglok Vasuki dialogue in comic panels."},
            {"playlist": "Mahabharata Untold Wars & Mysteries", "title": "कर्ण का कवच-कुंडल दान: जब इंद्र देव भी काँप उठे! (Suryaputra Karna Comic)", "content_type": "long", "target_minutes": 7.0, "notes": "Dawn riverside confrontation between Karna, Surya Dev & disguised Indra Dev."},
            {"playlist": "Shiv Puran & Jyotirlinga Rahasya", "title": "समुद्र मंथन में जब हलाहल विष निकला: महादेव नीलकंठ कैसे बने?", "content_type": "long", "target_minutes": 7.5, "notes": "Devas vs Asuras churning the cosmic ocean, Vasuki venom & Bhagwan Shiv's sacrifice."},
            {"playlist": "Festival & Ekadashi Special (Shorts)", "title": "कौन हैं भगवान दत्तात्रेय जिनमें समाए हैं ब्रह्मा, विष्णु और महेश? #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Trimurti aura comic reveal for Dattatreya Jayanti."},
            {"playlist": "Festival & Ekadashi Special (Shorts)", "title": "हनुमान जी ने सिंदूर क्यों लगाया? रामायण का अद्भुत प्रसंग #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Mata Sita & Shri Hanuman warm devotional comic Short."},
        ],
    },
]


def match_blueprint_for_channel(
    channel_id: str = "",
    channel_title: str = "",
) -> Optional[Dict[str, Any]]:
    """Matches a connected or local channel to one of the 4 flagship channel blueprints."""
    cid = (channel_id or "").strip()
    title_low = (channel_title or "").strip().lower()
    for bp in FLAGSHIP_CHANNEL_BLUEPRINTS:
        if cid and cid == bp["default_channel_id"]:
            return bp
    for bp in FLAGSHIP_CHANNEL_BLUEPRINTS:
        if any(tok in title_low for tok in bp["match_tokens"]):
            return bp
    return None


def infer_sfx_profile_from_context(
    *,
    sfx_profile: str = "",
    language_tone: str = "",
    niche: str = "",
    bgm_preset: str = "",
) -> str:
    """Resolves the active reference-channel SFX profile (`tech_ui`, `finance_editorial`, `science_lab`, `geo_documentary`, or `auto`)."""
    raw = (sfx_profile or "").strip().lower()
    if raw in ("tech_ui", "finance_editorial", "science_lab", "geo_documentary", "mythic_comic"):
        return raw
    blob = f"{language_tone or ''} {niche or ''} {bgm_preset or ''}".lower()
    if any(k in blob for k in ("dharmagatha", "mahabharata", "mytholog", "religious", "devotional", "bhakti", "shankh", "pakhawaj", "comic")):
        return "mythic_comic"
    if any(k in blob for k in ("fireship", "bytebytego", "system design", "ai & future tech", "coding", "lo-fi pulse")):
        return "tech_ui"
    if any(k in blob for k in ("plain bagel", "money & macro", "finance & macro", "finance & investing", "executive finance")):
        return "finance_editorial"
    if any(k in blob for k in ("3blue1brown", "veritasium", "science & physics", "science & space", "piano wonder")):
        return "science_lab"
    if any(k in blob for k in ("wendover", "polymatter", "geopolitics & essays", "history & geopolitics", "editorial pulse")):
        return "geo_documentary"
    return "auto"


def _resolve_target_channel_id(db: OmniDatabase, bp: Dict[str, Any]) -> Tuple[str, str]:
    """Finds an OAuth-connected matching channel_id if available, else uses the blueprint's local studio ID."""
    try:
        connected = db.list_youtube_channels()
    except Exception:
        connected = []
    for ch in connected:
        cid = str(ch.get("channel_id") or "").strip()
        ctitle = str(ch.get("channel_title") or "").strip()
        if cid == bp["default_channel_id"]:
            return cid, ctitle or bp["current_name"]
        if any(tok in ctitle.lower() for tok in bp["match_tokens"]):
            return cid, ctitle
    return bp["default_channel_id"], bp["current_name"]


def seed_flagship_channel_blueprints(
    db: OmniDatabase,
    *,
    force_update_metadata: bool = False,
    generate_art: bool = False,
    config: Optional[OmniStudioConfig] = None,
) -> List[Dict[str, Any]]:
    """
    Idempotently seeds all 4 flagship channel profiles (branding, suggested name/handle,
    default Voice/BGM/SFX/Niche/Language/Dubs, 16 playlists & 48 To-Do video titles) into SQLite.
    When `generate_art=True`, also generates missing 800x800 Avatars & 2560x1440 Banners via Nano Banana 3!
    """
    from PIL import Image as PILImage, ImageOps as PILImageOps
    from render_engine.thumbnail_studio import _call_ai_image_generation

    cfg = config or OmniStudioConfig()
    brand_root = Path(getattr(db, "db_path", Path("storage/omni_studio.db"))).parent / "channel_branding"
    results: List[Dict[str, Any]] = []

    for bp in FLAGSHIP_CHANNEL_BLUEPRINTS:
        cid, ctitle = _resolve_target_channel_id(db, bp)
        existing = db.get_channel_profile(cid) or {}
        # If an earlier local studio_ profile existed and the user later connected OAuth, inherit any generated art!
        studio_fallback_prof = (
            db.get_channel_profile(bp["default_channel_id"])
            if cid != bp["default_channel_id"]
            else None
        ) or {}

        brand_dir = brand_root / cid.replace("/", "_")
        brand_dir.mkdir(parents=True, exist_ok=True)
        pic_p = Path(existing.get("profile_pic_path") or studio_fallback_prof.get("profile_pic_path") or (brand_dir / "profile_pic.png"))
        ban_p = Path(existing.get("banner_path") or studio_fallback_prof.get("banner_path") or (brand_dir / "banner_2560x1440.png"))

        pic_engine = "existing"
        ban_engine = "existing"
        if generate_art and getattr(cfg, "has_valid_gemini_key", False):
            if force_update_metadata or not (pic_p.is_file() and pic_p.stat().st_size > 4096):
                raw_pic, pic_engine = _call_ai_image_generation(
                    prompt=bp["profile_pic_prompt"],
                    reference_paths=[],
                    config=cfg,
                    nano_banana_tier="highest",
                    prefer_flow_local=False,
                    aspect_ratio="1:1",
                )
                if raw_pic:
                    pic_p = brand_dir / "profile_pic.png"
                    with PILImage.open(io.BytesIO(raw_pic)) as im_p:
                        PILImageOps.fit(im_p.convert("RGB"), (800, 800), method=PILImage.Resampling.LANCZOS).save(pic_p, format="PNG")
            if force_update_metadata or not (ban_p.is_file() and ban_p.stat().st_size > 8192):
                raw_ban, ban_engine = _call_ai_image_generation(
                    prompt=bp["banner_prompt"],
                    reference_paths=[],
                    config=cfg,
                    nano_banana_tier="highest",
                    prefer_flow_local=False,
                    aspect_ratio="16:9",
                )
                if raw_ban:
                    ban_p = brand_dir / "banner_2560x1440.png"
                    with PILImage.open(io.BytesIO(raw_ban)) as im_b:
                        PILImageOps.fit(im_b.convert("RGB"), (2560, 1440), method=PILImage.Resampling.LANCZOS).save(ban_p, format="PNG")

        should_write_meta = force_update_metadata or not existing or not (existing.get("default_bgm_preset") or "").strip()
        if should_write_meta:
            profile_rec = db.upsert_channel_profile(
                cid,
                channel_title=ctitle,
                suggested_name=bp["suggested_name"],
                suggested_handle=bp["suggested_handle"],
                reference_channels=bp["reference_channels"],
                description=bp["description"],
                keywords=bp["keywords"],
                country=bp["country"],
                default_niche=bp["default_niche"],
                default_language=bp["default_language"],
                default_dub_languages=bp["default_dub_languages"],
                default_bgm_preset=bp["default_bgm_preset"],
                default_voice_id=bp["default_voice_id"],
                default_voice_rate=bp["default_voice_rate"],
                default_sfx_profile=bp["default_sfx_profile"],
                default_video_engine=bp["default_video_engine"],
                default_target_minutes=bp["default_target_minutes"],
                default_playlists_json=bp["playlists"],
                profile_pic_path=str(pic_p) if pic_p.is_file() else "",
                banner_path=str(ban_p) if ban_p.is_file() else "",
                weekly_long_goal=bp["weekly_long_goal"],
                weekly_shorts_goal=bp["weekly_shorts_goal"],
            )
        else:
            profile_rec = existing

        # Seed To-Do items cleanly without duplicating existing titles or clobbering user progress
        existing_todos = db.list_channel_todos(cid)
        existing_titles_low = {str(t.get("title") or "").strip().lower() for t in existing_todos}
        added_todos = 0
        for idx, item in enumerate(bp["todo_videos"], start=1):
            t_low = item["title"].strip().lower()
            if t_low in existing_titles_low:
                continue
            db.upsert_channel_todo(
                channel_id=cid,
                playlist_name=item["playlist"],
                title=item["title"],
                content_type=item["content_type"],
                target_minutes=float(item["target_minutes"]),
                priority_order=idx,
                status="todo",
                notes=item.get("notes", ""),
            )
            existing_titles_low.add(t_low)
            added_todos += 1

        results.append(
            {
                "blueprint_key": bp["blueprint_key"],
                "channel_id": cid,
                "channel_title": ctitle,
                "suggested_name": bp["suggested_name"],
                "suggested_handle": bp["suggested_handle"],
                "pic_path": str(pic_p) if pic_p.is_file() else "",
                "ban_path": str(ban_p) if ban_p.is_file() else "",
                "pic_engine": pic_engine,
                "ban_engine": ban_engine,
                "todos_total": len(db.list_channel_todos(cid)),
                "todos_added": added_todos,
                "playlists_count": len(bp["playlists"]),
            }
        )
    return results
