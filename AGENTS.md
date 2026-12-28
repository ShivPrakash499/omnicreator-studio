# OmniCreator Studio — Permanent Production Rules

## 1. Mandatory Sample-First Approval Gate
Whenever the user requests **any change to audio (BGM, intro music, SFX, voice style), video visuals, channel intro/outro clips, thumbnail templates, or a new creative format**:
1. **NEVER run full-length or batch video generation first.**
2. **ALWAYS create a lightweight sample/example first** (3s muxed intro MP4, 15s BGM MP3, SFX demo clip, thumbnail preview PNG, or 2–3 scene proof) and present clickable `file://` links to the user.
3. **Wait for the user's explicit approval** before running full-fledged video production.

## 2. Global Accessibility & Visual Quality Rules (All Channels)
- **Zero Raw Math Formulas & Zero Technical Jargon Popups:** Never use `drawFormulaCard`, `drawCodeCard`, algebraic/Greek equations, code snippets, or insider jargon popups on explainer videos. Target Grade 6–8 clear global English (US/Europe/Asia) with everyday analogies first.
- **0-Credit 2K Realistic Flow MCP Backdrops (`scrim: 0.20–0.24`, Zero Blue Pads, Zero Fixed Formats, Ultra-Simple Overlays):** Always generate literal topic-synced 2K realistic dark-cinema photographs in their true natural environment via Flow MCP (both `16:9` Longs and `9:16` Shorts — **never** place subjects on a blue blueprint pad/cutting mat, gray tabletop, or fixed 3D wireframe floor grid). Composite **one** ultra-simple, physically anchored visual flow with 2–3 short relatable labels (borderless outlined typography, clean curves/arrows, or translucent frosted HUD pills `alpha <= 0.56` — **never** unanchored dotted/crossed-out lines floating into empty space or repetitive box templates) so the realistic 2K photography shines right through (keep pleasant/upbeat mood in audio BGM unless specified otherwise).
- **Mobile-First Stacked `16:9` Thumbnails:** Stack 2–4 giant (`168px`) high-contrast white + gold words cleanly in the left scrim column (including `A →` / `B` comparisons — never stamp a floating `→` glyph over the center of maps/subjects and avoid tiny unreadable bottom title-repeat bars). Populate `thumbnail_bottom_hook` cleanly for metadata/reference without repeating the formal YouTube title.
- **US Channel Retention, Voice & Bridge-Short Standard (`CoreArc System`, `MacroCurve Finance`, `VectorLab 3D`, `Meridian Brief`):**
  - **Zero `00:08` Logo Commercial Interruption on Cold-Traffic US Channels:** Skip the 4s mid-hook brand bumper on the 4 US explainer channels (`--channel-intro off` / `auto`, replaced by a subtle top-right channel watermark pill) so Scene 1 hooks flow straight into Scene 2's visual proof; keep `DharmaGatha`'s brand-synced musical intro enabled.
  - **Continuous `1.07x` Multilingual HD US Voice Flow:** Synthesize each English scene as one continuous conversational breath stream at `1.07x` tempo (`0Hz` native pitch, `AndrewMultilingualNeural` / `BrianMultilingualNeural` or Gemini TTS) with natural contractions and zero `<break>` sentence-chopping or swallowed colon openers (`"Here's why:"`).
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
  - Lock Hindi Narrator speaking pace at **`1.10x`** pitch-preserved tempo.
  - Separate **Narrator scenes** (closed-mouth expressions, smiles, giggles, and action; native character giggles/ambient sounds ducked cleanly at **`-10 dB`** without vocal-notch muffling) from **Character Dialogue scenes** (real Flow `Omni 1.2 Flash` lip-sync speaking the exact Hindi line at `1.0x` native speed and full volume, with zero duplicate TTS or overlapping Narrator speech).

## 4. Mandatory Port, Browser & Resource Cleanup Post-Job Completion
- **Always Release Ports & Child Processes:** Every script, test, ad-hoc probe, or Studio/Chrome CDP job (e.g. port `9334` external Chrome, local HTTP servers, temporary files) **must explicitly close its browser/server processes (`Browser.close` + port cleanup) and release all TCP ports in `finally` / teardown upon job completion or error** — never leave background processes holding ports after a task finishes.
