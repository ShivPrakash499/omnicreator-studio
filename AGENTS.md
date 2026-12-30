# OmniCreator Studio — Permanent Production Rules

## 1. Mandatory Sample-First Approval Gate
Whenever the user requests **any change to audio (BGM, intro music, SFX, voice style), video visuals, channel intro/outro clips, thumbnail templates, or a new creative format**:
1. **NEVER run full-length or batch video generation first.**
2. **ALWAYS create a lightweight sample/example first** (3s muxed intro MP4, 15s BGM MP3, SFX demo clip, thumbnail preview PNG, or 2–3 scene proof) and present clickable `file://` links to the user.
3. **Wait for the user's explicit approval** before running full-fledged video production.

## 2. Global Accessibility & Visual Quality Rules (All Channels)
- **Zero Raw Math Formulas & Zero Technical Jargon Popups:** Never use `drawFormulaCard`, `drawCodeCard`, algebraic/Greek equations, code snippets, or insider jargon popups on explainer videos. Target Grade 6–8 clear global English (US/Europe/Asia) with everyday analogies first.
- **0-Credit 2K Realistic Flow MCP Backdrops (`scrim: 0.20–0.24`, Concise Positive-Only Prompts, Header-Free Frames & Batch Agent Speed):**
  - **Concise 30–45 Word Positive-Only Flow Prompts (`Gemini Neon (XHigh)` Locked — Zero Fallback + Physical Gravity & Scale Lock):** Route ALL storyboard, Character Bible, continuity outlining, scripting, Motion JS, translation, and scene visual prompt authoring strictly through **`Gemini Neon (XHigh)`** (`gemini-4-neon` with `thinking_level="xhigh"` on both Antigravity and App — **zero fallback** to any lower model; throw and show a clear user error if unavailable). Describe ONLY what is positively in the frame (subject + authentic natural setting + lens + lighting in 30–45 words, omitting `"STRICTLY ZERO ..."` walls) while enforcing **100% physical gravity and true anatomical scale**:
    - **Zero Floating Props/Weapons:** Every diya, lamp, thali, kalash, or weapon must physically rest on a solid surface (stone temple floor, wooden chauki, brass stand/thali) or be explicitly gripped in a character's hand (never `"floating diyas"`, `"hovering"`, or vague `"carrying"`/`"beside him"`).
    - **Zero Disembodied Giant Hands in Wide Shots:** Never write bodiless passive actions (`"water pours from a copper lota"`, `"devotee hands raise a diya"`) inside wide/medium courtyard or temple shots; always either show the full/waist-up human devotee standing naturally on the floor holding a small palm-sized copper lota/diya at true scale relative to the Tulsi pedestal/altar, or frame a tight macro close-up of hands + object alone without wide background architecture.
    - Route multi-image batches through Flow MCP's Batch Agent (`/api/agent`, instant `insertText` paste, zero inter-scene pause) and guarantee every scene inherits a real 2K Flow backdrop (never falling back to a flat dark dot-grid, blue blueprint mat, or gray tabletop).
  - **Header-Free US Documentary Frames (No Per-Scene `drawCinemaStat` Slide Headers):** Do **not** stamp a top-left `| TITLE / SUBTITLE` (`drawCinemaStat`) slide header on every US scene. Keep action, diagram, map, and cutaway frames header-free with 2–3 physically anchored labels (`drawNaturalText`, `drawLabeledArrow`, targeting rings, or translucent frosted HUD pills `alpha <= 0.56`); reserve `drawCinemaStat` strictly for at most 1–2 genuine numeric-shock moments per video.
- **Mobile-First Curiosity-Line Thumbnails (No Default `→` Arrows):** Stack one bold **3–5 word curiosity-invoking complete line** (`<= 24 chars`, giant `148–168px` high-contrast white + gold words, e.g. `WHERE DID $5 GO?`, `FIRST $100K IS HARDEST`, `जब काल खुद भस्म हुआ!`) cleanly in the left `16:9` scrim column (or upper `9:16` dark zone) that complements — never repeats — the YouTube title. Do **not** default to `A → B` arrows on every thumbnail (reserve `A → B` strictly for `<15%` literal before/after transformations), and shape Hindi Devanagari headlines via native CoreText (`Kohinoor Devanagari`) so conjuncts render crisply.
- **US Channel Retention, Voice & Bridge-Short Standard (`CoreArc System`, `MacroCurve Finance`, `VectorLab 3D`, `Meridian Brief`):**
  - **Zero `00:08` Logo Commercial Interruption on Cold-Traffic US Channels:** Skip the 4s mid-hook brand bumper on the 4 US explainer channels (`--channel-intro off` / `auto`, replaced by a subtle top-right channel watermark pill) so Scene 1 hooks flow straight into Scene 2's visual proof; keep `DharmaGatha`'s brand-synced musical intro enabled.
  - **5-Tier Per-Language Voiceover Fallback Chain (ZERO Edge-TTS Anywhere) & Continuous `1.07x` US Flow:** Synthesize ALL narration AND ALL regional dubs through `render_engine/tts_fallback_chain.py` (`Algenib` / `Charon` / `Orus` / `Alnilam`, `1.07x` US / `1.10x` DharmaGatha `Orus`, zero `<break>` sentence-chopping): **1) `gemini-3.8-flash-tts` (Chunk-Batched · all 14 langs) → 2) Google Cloud TTS `Chirp 3: HD` (all 14 langs · 1M free chars/mo) → 3) `Kokoro-82M` Local CPU (English only) → 4) `Kyutai Pocket TTS` Local CPU ONNX (EN, FR, ES, PT, IT, DE) → 5) `Supertonic 3` Local CPU ONNX (31 langs incl. EN, EU, Hindi)**. If a tier does not support a specific language (or is unavailable), ONLY that specific language falls back to the next eligible tier. **Edge-TTS, macOS `say`, and synthetic PCM fallbacks remain permanently removed** — if all eligible tiers fail for a language, raise `VoiceModelUnavailableError`.
  - **45s Native `9:16` "80%-Payoff" Bridge Shorts & Dub-Gated Titles:** Generate 38–52s native `1080×1920` Bridge Shorts over vertical 2K Flow backdrops delivering one complete mini-answer + `TAP FULL VIDEO ABOVE TITLE ↑`, and only expose translated foreign titles on YouTube after their `.m4a` dubbed audio tracks are confirmed `done` in YouTube Studio.

## 3. Reverent Deity & Sacred Honorifics Rule (DharmaGatha & Devotional Content)
- **Narrator, Titles, Descriptions, Thumbnails, Metadata & Narrator Subtitles:** ALWAYS use respectful honorifics — **never** call deities casually by a bare first name alone in narrator or outer packaging:
  - `Shri Krishna` / `Bhagwan Shri Krishna` / `Bal Shri Krishna` / `श्रीकृष्ण` / `बाल श्रीकृष्ण` / `कान्हा जी`
  - `Shri Ram` / `प्रभु श्रीराम`
  - `Shri Hanuman` / `हनुमान जी`
  - `Bhagwan Shiv` / `महादेव` / `भगवान शिव`
  - `Shri Balarama` / `बलराम जी`
  - `Radha Rani` / `राधा रानी`
  - `Maa Yashoda` / `माँ यशोदा`
  - `Lord Brahma` / `ब्रह्मा जी`
  - `Indra Dev` / `देवराज इंद्र`
  - `Bhagwan Vishnu` / `भगवान विष्णु`
  - `Maa Durga` / `माँ दुर्गा`
  - `Shri Ganesh` / `गणेश जी`
- **In-Story Character Dialogue (Keep Interpersonal Relationships Natural!):** Inside character dialogue and character subtitles/bubbles, keep family, age, and social relationships culturally natural — **do NOT force over-honorifics onto elders or peers**:
  - Parents, elders, older siblings, and childhood friends addressing little Krishna (e.g., `Maa Yashoda`, `Nand Baba`, elder brother `Shri Balarama`, Gopikas, boyhood friends) naturally call him **`कान्हा`**, **`लल्ला`**, **`मोहन`**, or **`कृष्ण`** (`Kanha` / `Lalla`) — **never** `"कान्हा जी"` from his own mother or older brother!
  - Younger characters still address elders affectionately with respect (`मैया`, `दाऊ भैया`, `बाबा`).
- **DharmaGatha Lip-Sync, Pace & Audio Balance Standard:**
  - Lock DharmaGatha Hindi Narrator voice to **`Orus`** (`gemini-3.8-flash-tts` via Free-Tier `~/.flow-mcp/gemini-key` under `ZERO_GCP_MODE=true`, with clean `highpass=f=60` + soft broadcast compressor and zero Edge-TTS EQ muddying) at **`1.10x`** pitch-preserved tempo.
  - Separate **Narrator scenes** (closed-mouth expressions, smiles, giggles, and action; native character giggles/ambient sounds ducked cleanly at **`-10 dB`** without vocal-notch muffling) from **Character Dialogue scenes** (real Flow `Omni 1.2 Flash` lip-sync speaking the exact Hindi line at `1.0x` native speed and full volume, with zero duplicate TTS or overlapping Narrator speech).

## 4. Mandatory Port, Browser & Resource Cleanup Post-Job Completion
- **Always Release Ports & Child Processes:** Every script, test, ad-hoc probe, or Studio/Chrome CDP job (e.g. port `9334` external Chrome, local HTTP servers, temporary files) **must explicitly close its browser/server processes (`Browser.close` + port cleanup) and release all TCP ports in `finally` / teardown upon job completion or error** — never leave background processes holding ports after a task finishes.
