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
        "target_audience": "US software engineers, CS students, cloud architects & AI builders",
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
        "default_target_minutes": 7.0,
        "weekly_long_goal": 3,
        "weekly_shorts_goal": 7,
        "publish_days": [1, 3, 6],
        "default_dub_languages": ["de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT", "es-MX", "pt-BR", "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN"],
        "description": (
            "System Design, Distributed Architecture & AI Mechanics — visualized from first principles.\n\n"
            "Every week on CoreArc System, we dissect how modern internet-scale "
            "engineering actually works — from Stripe payment pipelines, Kafka event streams, and SQL B-Tree "
            "indexes to LLM Transformer attention matrices and distributed consensus — using crisp animated "
            "architecture diagrams with zero fluff.\n\n"
            "Schedule: 2 Deep-Dive Architecture Explainers + Daily 60-Second Engineering Visuals.\n"
            "Built for software engineers, CS students, and system architects. Subscribe to master how the stack really runs."
        ),
        "keywords": (
            '"system design" "software architecture" "bytebytego style" "distributed systems" '
            '"ai mechanics" "llm attention explained" "coding animated" "backend engineering" '
            '"cloud architecture" "corearc system" "corearc systems" "sql indexing" "kafka explained"'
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
                "title": "System Design Visually",
                "description": "Animated architecture breakdowns of Stripe, Uber, Netflix, Discord & internet-scale backend systems.",
            },
            {
                "title": "AI & LLM Mechanics",
                "description": "Visual deep dives into Transformer attention, KV caches, tokenization, diffusion models & GPU inference.",
            },
            {
                "title": "Database & Cloud Internals",
                "description": "How B-Tree indexes, Kafka logs, Redis memory, Raft consensus & load balancers work under the hood.",
            },
            {
                "title": "Engineering in 60 Seconds (Shorts)",
                "description": "Fast-paced 45-second visual breakdowns of tricky CS, networking & coding concepts.",
            },
        ],
        "todo_videos": [
            {"playlist": "System Design Visually", "title": "How Stripe Processes 10,000 Payments Per Second (Visualized)", "content_type": "long", "target_minutes": 7.0, "notes": "Idempotency keys, ledger locks, webhook retries & zero-double-charge flow."},
            {"playlist": "AI & LLM Mechanics", "title": "How ChatGPT Attention Actually Works (Animated Matrix)", "content_type": "long", "target_minutes": 7.0, "notes": "Q/K/V dot products, softmax heatmaps & multi-head token routing."},
            {"playlist": "Database & Cloud Internals", "title": "SQL B-Tree Indexing Explained Visually (Why Queries Run 1000x Faster)", "content_type": "long", "target_minutes": 6.5, "notes": "Full table scan vs balanced B+Tree leaf lookup & write amplification."},
            {"playlist": "System Design Visually", "title": "How Uber Matches 1 Million Riders in Milliseconds (H3 Hex Grid)", "content_type": "long", "target_minutes": 7.0, "notes": "Geospatial H3 hexagonal indexing, ETA routing & surge zones."},
            {"playlist": "Database & Cloud Internals", "title": "How Apache Kafka Handles Trillions of Events Per Day", "content_type": "long", "target_minutes": 7.0, "notes": "Append-only sequential disk I/O, zero-copy sendfile & consumer partitions."},
            {"playlist": "System Design Visually", "title": "How Netflix Streams 4K to 280M Users Without Buffering (Open Connect)", "content_type": "long", "target_minutes": 7.0, "notes": "ISP edge CDN boxes, adaptive bitrate ladder & midnight cache pre-fill."},
            {"playlist": "AI & LLM Mechanics", "title": "How Diffusion Models Paint Photorealistic Images From Pure Noise", "content_type": "long", "target_minutes": 7.0, "notes": "Forward noise schedule, U-Net/DiT denoising steps & latent space decoding."},
            {"playlist": "AI & LLM Mechanics", "title": "KV Cache & Tokenization Explained Visually (Why LLMs Eat VRAM)", "content_type": "long", "target_minutes": 6.5, "notes": "Prefill vs decode memory bandwidth bottleneck & PagedAttention."},
            {"playlist": "Database & Cloud Internals", "title": "Redis vs. Postgres: Why In-Memory Caching Breaks at Scale", "content_type": "long", "target_minutes": 6.5, "notes": "Cache stampede, thundering herd, single-threaded event loop & eviction."},
            {"playlist": "Engineering in 60 Seconds (Shorts)", "title": "Why 0.1 + 0.2 !== 0.3 in Every Programming Language #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "IEEE 754 binary floating-point visualization."},
            {"playlist": "Engineering in 60 Seconds (Shorts)", "title": "How the HTTPS TLS Handshake Works in 45 Seconds #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Asymmetric key exchange -> symmetric AES tunnel."},
            {"playlist": "Engineering in 60 Seconds (Shorts)", "title": "Consistent Hashing Explained Visually in 45 Seconds #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Hash ring & virtual nodes preventing massive cache reshuffles."},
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
                "title": "US Tax & Retirement Math",
                "description": "Visual breakdowns of Roth IRA, 401(k), HSA triple tax advantage & marginal tax brackets.",
            },
            {
                "title": "Compound Wealth Visualized",
                "description": "Animated math behind reaching $100K, $1M, index investing & long-term asset backtests.",
            },
            {
                "title": "Debt, Mortgages & Macro",
                "description": "How 30-year mortgages, Federal Reserve rate cycles, inflation & housing math really work.",
            },
            {
                "title": "60-Second Money Math (Shorts)",
                "description": "Quick 45-second visual finance truths that save thousands over a lifetime.",
            },
        ],
        "todo_videos": [
            {"playlist": "US Tax & Retirement Math", "title": "Roth IRA vs. 401(k) — Visual Tax Bracket Breakdown (2026 Math)", "content_type": "long", "target_minutes": 7.0, "notes": "Effective vs marginal tax waterfall, employer match order & breakeven curve."},
            {"playlist": "Compound Wealth Visualized", "title": "How $500/Month Becomes $1,000,000 (Animated Compound Math)", "content_type": "long", "target_minutes": 7.0, "notes": "Principal vs compounding inflection year & cost of waiting 5 years."},
            {"playlist": "Debt, Mortgages & Macro", "title": "Why a 30-Year Mortgage Actually Costs Double (Amortization Visualized)", "content_type": "long", "target_minutes": 7.0, "notes": "Front-loaded interest curve vs 15-year vs 1 extra payment/year."},
            {"playlist": "US Tax & Retirement Math", "title": "How US Marginal Tax Brackets Actually Work (Why a Raise NEVER Loses Money)", "content_type": "long", "target_minutes": 6.5, "notes": "Animated tax buckets filling up step-by-step."},
            {"playlist": "Compound Wealth Visualized", "title": "Why Your First $100,000 Is Scientifically the Hardest (Animated Math)", "content_type": "long", "target_minutes": 7.0, "notes": "Charlie Munger rule visualized: years from $0->$100K vs $100K->$1M."},
            {"playlist": "Debt, Mortgages & Macro", "title": "How the Federal Reserve Prints & Destroys Trillions (Balance Sheet Flowchart)", "content_type": "long", "target_minutes": 7.5, "notes": "QE vs QT, Treasury yields, bank reserves & mortgage rate transmission."},
            {"playlist": "US Tax & Retirement Math", "title": "The HSA Triple Tax Loophole Explained Visually", "content_type": "long", "target_minutes": 6.5, "notes": "Tax-free contribution, growth & receipt-stacking retirement strategy."},
            {"playlist": "Compound Wealth Visualized", "title": "S&P 500 vs. Real Estate: 30-Year Animated Wealth Backtest", "content_type": "long", "target_minutes": 7.5, "notes": "Leverage, maintenance, property taxes, dividends & net IRR compared."},
            {"playlist": "Debt, Mortgages & Macro", "title": "Renting vs. Buying a Home in 2026 — The Uncomfortable Visual Math", "content_type": "long", "target_minutes": 7.5, "notes": "5% rule, opportunity cost of down payment & 10-year break-even chart."},
            {"playlist": "60-Second Money Math (Shorts)", "title": "The 4% Retirement Rule Explained Visually in 45 Seconds #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Trinity Study 25x annual expenses formula."},
            {"playlist": "60-Second Money Math (Shorts)", "title": "Why Paying $100 Extra on Your Mortgage Saves $48,000 #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Early principal reduction snowball effect."},
            {"playlist": "60-Second Money Math (Shorts)", "title": "Why 7% Inflation Cuts Your Cash in Half Every 10 Years #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Rule of 72 purchasing-power decay curve."},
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
                "title": "Electricity & Electronics 3D",
                "description": "How electricity, Poynting fields, transistors, semiconductors & wireless power actually work.",
            },
            {
                "title": "How Modern Engineering Works",
                "description": "3D cutaways of GPS satellites, jet engines, fiber optics, touchscreens & everyday marvels.",
            },
            {
                "title": "Mind-Bending Physics & Math Paradoxes",
                "description": "Visual intuition behind Fourier transforms, quantum refraction, wave cancellation & paradoxes.",
            },
            {
                "title": "60-Second Physics Visuals (Shorts)",
                "description": "Instant 45-second 3D science 'aha!' moments you can visualize forever.",
            },
        ],
        "todo_videos": [
            {"playlist": "Electricity & Electronics 3D", "title": "How a Transistor Actually Thinks (3D Semiconductor Visualized)", "content_type": "long", "target_minutes": 7.0, "notes": "Silicon doping, MOSFET gate electric field, logic gates -> CPU."},
            {"playlist": "How Modern Engineering Works", "title": "How GPS Satellites Pinpoint You Using Einstein's Relativity", "content_type": "long", "target_minutes": 7.0, "notes": "Trilateration spheres + 38 microsecond/day gravitational & velocity clock drift."},
            {"playlist": "How Modern Engineering Works", "title": "How a Jet Engine Squeezes Air to 1,000 MPH (3D Cutaway)", "content_type": "long", "target_minutes": 7.0, "notes": "High-bypass turbofan intake, compressor stages, combustor & thrust."},
            {"playlist": "Electricity & Electronics 3D", "title": "How Wireless Charging Works Without Touching (3D EM Fields)", "content_type": "long", "target_minutes": 6.5, "notes": "Alternating magnetic flux, Faraday induction & Qi resonant coils."},
            {"playlist": "How Modern Engineering Works", "title": "How Fiber Optic Cables Carry the Entire Internet at Light Speed", "content_type": "long", "target_minutes": 6.5, "notes": "Total internal reflection, WDM laser wavelengths & erbium amplifiers."},
            {"playlist": "Mind-Bending Physics & Math Paradoxes", "title": "Why Light Actually Slows Down in Glass (Not Bouncing Off Atoms!)", "content_type": "long", "target_minutes": 7.0, "notes": "Superposition of incident light wave + oscillating electron re-radiation."},
            {"playlist": "Mind-Bending Physics & Math Paradoxes", "title": "The Fourier Transform: How Every Sound Becomes Rotating Circles", "content_type": "long", "target_minutes": 7.5, "notes": "3Blue1Brown-style epicycles decomposing audio waveforms into frequencies."},
            {"playlist": "Mind-Bending Physics & Math Paradoxes", "title": "How Noise-Canceling Headphones Erase Sound With Pure Wave Math", "content_type": "long", "target_minutes": 6.5, "notes": "180-degree phase inversion, destructive interference & DSP latency."},
            {"playlist": "Electricity & Electronics 3D", "title": "How AC vs. DC Power Grids Deliver Electricity Across Continents", "content_type": "long", "target_minutes": 7.0, "notes": "Transformers, I^2R line losses, 3-phase sine waves & HVDC undersea links."},
            {"playlist": "60-Second Physics Visuals (Shorts)", "title": "Why Airplane Wings Actually Lift (It's NOT Just Bernoulli!) #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Angle of attack, downwash & pressure gradient visualized."},
            {"playlist": "60-Second Physics Visuals (Shorts)", "title": "How a Smartphone Touchscreen Knows Exactly Where Your Finger Is #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Capacitive diamond ITO grid & local electric field distortion."},
            {"playlist": "60-Second Physics Visuals (Shorts)", "title": "Why Permanent Magnets Never Run Out of Energy #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Aligned electron spin domains & static field vs mechanical work."},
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
                "title": "Global Infrastructure & Logistics",
                "description": "High-speed rail, Panama Canal economics, aviation hubs & overnight shipping networks.",
            },
            {
                "title": "Corporate Monopolies & Supply Chains",
                "description": "How Nvidia, ASML, TSMC, Boeing & global industrial giants rise, dominate, or stumble.",
            },
            {
                "title": "Geopolitical Chokepoints & Maps",
                "description": "Animated maps revealing sea lanes, empty continents, undersea cables & border economics.",
            },
            {
                "title": "60-Second Map & Business Facts (Shorts)",
                "description": "Fast 45-second animated geography & corporate economics hooks.",
            },
        ],
        "todo_videos": [
            {"playlist": "Global Infrastructure & Logistics", "title": "Why US High-Speed Rail Costs 10x More Than Europe & Japan", "content_type": "long", "target_minutes": 8.0, "notes": "Cost-per-mile chart, land acquisition, bespoke stations & consultant overhead."},
            {"playlist": "Corporate Monopolies & Supply Chains", "title": "How Nvidia Built an Unbreakable AI Chip Monopoly (CUDA Moat)", "content_type": "long", "target_minutes": 8.0, "notes": "2006 CUDA bet, TSMC CoWoS packaging bottleneck & software lock-in timeline."},
            {"playlist": "Geopolitical Chokepoints & Maps", "title": "Why 80% of Global Trade Depends on Just 5 Narrow Sea Chokepoints", "content_type": "long", "target_minutes": 8.0, "notes": "Malacca, Hormuz, Suez, Panama & Bab el-Mandeb animated shipping map."},
            {"playlist": "Corporate Monopolies & Supply Chains", "title": "ASML: The Single Dutch Company Controlling Every Microchip on Earth", "content_type": "long", "target_minutes": 8.0, "notes": "EUV tin-droplet laser optics, Zeiss mirrors & 5,000-supplier moat."},
            {"playlist": "Global Infrastructure & Logistics", "title": "How the Panama Canal Drought Reshaped Global Shipping Routes", "content_type": "long", "target_minutes": 7.5, "notes": "Gatun Lake freshwater locks, Cape Horn detours & freight cost spikes."},
            {"playlist": "Global Infrastructure & Logistics", "title": "The Insane Logistics of Overnight Package Delivery (FedEx vs. Amazon)", "content_type": "long", "target_minutes": 7.5, "notes": "Memphis SuperHub midnight aircraft wave vs Amazon regionalization."},
            {"playlist": "Corporate Monopolies & Supply Chains", "title": "Why Boeing Lost Its Engineering Dominance (Animated Timeline)", "content_type": "long", "target_minutes": 7.5, "notes": "1997 McDonnell Douglas merger, outsourcing tier-1 fuselage & Airbus rise."},
            {"playlist": "Geopolitical Chokepoints & Maps", "title": "Why Nobody Lives in 80% of Canada & Australia (Animated Map)", "content_type": "long", "target_minutes": 7.0, "notes": "Canadian Shield bedrock, Great Dividing Range rain shadow & population density."},
            {"playlist": "Geopolitical Chokepoints & Maps", "title": "How Undersea Internet Cables Carry 99% of Global Finance", "content_type": "long", "target_minutes": 7.5, "notes": "Subsea cable map, Egypt corridor vulnerability & cable-repair ships."},
            {"playlist": "60-Second Map & Business Facts (Shorts)", "title": "Why Airlines Actually Make Money as Banks, Not Flying Planes #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Frequent-flyer mileage sales to credit card issuers vs thin flight margins."},
            {"playlist": "60-Second Map & Business Facts (Shorts)", "title": "Why Container Ships Never Sail in a Straight Line #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Great-circle routes on Mercator projections + ocean currents."},
            {"playlist": "60-Second Map & Business Facts (Shorts)", "title": "Why One Tiny Island Makes 90% of the World's Advanced Chips #Shorts", "content_type": "short", "target_minutes": 0.75, "notes": "Taiwan's 'Silicon Shield' & TSMC foundry ecosystem."},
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
