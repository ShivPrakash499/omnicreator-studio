# OmniCreator Studio v2 — Complete User Guide & Control Manual

Welcome to **OmniCreator Studio v2**—rebuilt to run **Antigravity-First** on your iMac so you get **zero-compromise broadcast audio and video quality** while maximizing **100% of your Google AI Ultra subscription** (`Antigravity Frontier Models + Google Flow MCP + Local 1080p Studio Engine`).

---

## 1. Quick-Start: The Two Modes (How to Use This Most Efficiently)

OmniCreator Studio v2 has **one shared SQLite database** (`storage/omni_studio.db`) driven by two synced interfaces:

| Mode | Best Used For | Why It's Best |
| :--- | :--- | :--- |
| **1. Antigravity Producer Chat (`omni-studio-producer`)** | **Producing your highest-quality videos, channel batches, and 12-language dubs** | Uses your **Google AI Ultra frontier models** (`Gemini Neon` / `Claude Opus`) in parallel at **\$0 extra Vertex LLM cost** for scripting, multi-speaker Hindi dialogue, 1920×1080 Motion Canvas + Real Natural Earth Map JS coding, Flow Character Lock + 1080p Hero AI Video, and 12-language native dub translations—then runs automated visual/audio QA and saves straight into your Studio sidebar with a `✨` badge! |
| **2. Local Browser Dashboard (`http://localhost:8501`)** | **Channel Analytics, Branding, Calendar, Visual Frame Review, Quick Edits & 1-Click YouTube Publishing** | Visual control center to preview rendered videos & thumbnails, inspect/tweak any individual scene, upload to YouTube with playlists & schedules, push localized metadata/captions, or run standalone renders anytime. |

> [!TIP]
> **Golden Daily Workflow (Fastest + Highest Quality):**
> 1. Ask Antigravity: *"Research this week's trending topics for all 5 channels"* (or click **Step 0 → 🔥 Trends**).
> 2. Tell Antigravity: *"Produce `<topic>` for `<channel>`"* (runs our parallel Frontier workflow + Flow + 1080p mastering + QA).
> 3. Open `http://localhost:8501`, click **`🔄`** in the sidebar, click your new **`✨` project**, preview video/thumbnails, and hit **Step 4 → 🚀 Publish** (and optionally generate your **12-Language Dub Pack**!).

---

## 2. One-Time Setup Checklist (Unlock 100% of Google AI Ultra)

1. **Unlock 0-Credit Flow 2K Images, Character Lock & 1080p Hero Video (`Omni 1.2 Flash`):**
   - Open your **Flow Chrome window** (running on `http://127.0.0.1:8787`).
   - If it is sitting on the `flow.google.com` landing page, click **Create with Flow / Sign in** and open or create **one project** once.
   - Once inside a Flow project, OmniCreator Studio v2 automatically manages everything (`flow_character`, 0-credit 2K Nano Banana stills & thumbnails, and 1080p upscaled `Omni 1.2 Flash` Hero Hook/Climax video clips).
2. **Claim Ultra Monthly Developer Credits (for Gemini 3.8 Expressive TTS & Lyria 2 Score at \$0 out-of-pocket):**
   - Visit `aistudio.google.com` → **Billing** → claim your included **Google AI Ultra monthly developer credits** onto Cloud project `gen-lang-client-0777980903` (or paste your AI Studio `GEMINI_API_KEY` into `.env` with `PREFER_AI_STUDIO_KEY=true`).
3. **YouTube Channel Verification (One-Time per Channel):**
   - For **THE CORE ARC** (`@corearcsystems`), open **YouTube Studio → Settings → Channel → Feature eligibility** and complete **2. Intermediate features** (phone verification) to unlock custom thumbnails and videos >15 min, and **3. Advanced features** to unlock Multi-Language Audio tracks.
   - Reconnect `Meridian Brief`, `VectorLab 3D`, and `DharmaGatha` once in **Step 4 → ➕ Connect or Manage YouTube Channels** if you want direct `.srt` caption push (`youtube.force-ssl` scope).

---

## 3. Channel-by-Channel Optimal Recipes (Already Set as Defaults!)

| Channel | Format & Visual Engine | Audio & Music Stack | Best Way to Produce |
| :--- | :--- | :--- | :--- |
| **THE CORE ARC** (`CoreArc Systems`) | **1920×1080 2D/3D Code Motion Studio** (ByteByteGo / Fireship bright whiteboard `#F8FAFC`, animated arrows, code traces, formulas, NO backdrops needed) | Gemini 3.8 US (`Fenrir`) + Lyria 2 Crisp Tech Lo-Fi + `tech_ui` SFX (`-11.5 dB`) | Antigravity: *"Produce next queued video for CoreArc Systems"* |
| **MacroCurve Finance** | **1920×1080 2D/3D Code Motion Studio** (Plain Bagel / Money & Macro midnight-navy `#091423`, compound curves, tax waterfalls, formulas + 2K backdrops) | Gemini 3.8 US (`Charon`) + Lyria 2 Executive Piano/Strings + `finance_editorial` SFX (`-11.5 dB`) | Antigravity: *"Produce next queued video for MacroCurve Finance"* |
| **VectorLab 3D** | **1920×1080 2D/3D Code Motion Studio** (3Blue1Brown / Veritasium physics blackboard `#070f20`, circuits, waves, vectors, equations + 2K backdrops) | Gemini 3.8 US (`Orus`) + Lyria 2 Curious Piano/Wonder + `science_lab` SFX (`-11.5 dB`) | Antigravity: *"Produce next queued video for VectorLab 3D"* |
| **Meridian Brief** | **1920×1080 Code Motion + Real Natural Earth 110m Maps** (Wendover / Vox full-bleed vector maps, borderless `drawCinemaStat` typography, **ZERO boxed `KEY FACTS` cards**, + 2K Nano Banana backdrops) | Gemini 3.8 US (`Charon`) + Lyria 2 Wendover Editorial Pulse + `geo_documentary` SFX (`-11.5 dB`) | Antigravity: *"Produce next queued video for Meridian Brief"* |
| **DharmaGatha (धर्मगाथा)** | **Flow Hybrid Cinema + Amar Chitra Katha Comic Studio** (0-credit Flow Character Lock + 1080p `Omni 1.2 Flash` AI Video on Hook & Climax + 2K Nano Banana comic panels + Motion-Comic Panel FX) | Gemini 3.8 **Multi-Speaker Hindi Voices** (`Narrator` + cast) + Lyria 2 **Bold `-7.0 dB` War/Devotional Score** + `mythic_comic` Foley SFX | Antigravity: *"Produce next queued video for DharmaGatha with Flow Hybrid Cinema"* |

---

## 4. Complete Control-by-Control Reference (`http://localhost:8501`)

### A. Left Sidebar (Always Visible)
- **`➕ New Video Project`**: Clears the active workspace and jumps to Step 0/1 to start a fresh project.
- **`🔄` (Refresh Button)**: Immediately reloads `storage/omni_studio.db` so any project just created by Antigravity v2 pops to the top of your list.
- **Saved Project List (`✨🎬` / `✨📱` / `🎬` / `📱`)**: Shows only **active / unpublished** projects so your sidebar stays clutter-free! *(All Published videos automatically move into their individual channel's **📚 Published Studio Projects** archive inside **Step 0 → Channels** so you can reopen any published video for dubs, remaining Detail Shorts, or Facebook/Instagram publishing anytime.)*
  - `✨🎬` / `✨📱` = Produced by **Antigravity v2 Ultra** (Long / Short).
  - `🎬` / `📱` = Created in local browser Studio.
- **`☁️ Refresh Cloud Projects`**: Syncs project snapshots from Google Cloud Storage if cloud backup is configured.
- **`🔒 Lock Studio`**: Re-locks the workspace behind your Studio PIN.

---

### B. Step 0 — Channel Hub (`0. Channels & Queue`)

#### Top Channel Selector Bar
- **`📺 Target YouTube Channel`**: Switches active channel and automatically loads that channel's exact defaults (niche, language, reference voice, BGM, SFX profile, visual style, and To-Do queue).
- **`📂 Target Playlist`**: Selects which YouTube playlist (or planned blueprint playlist) new videos will target.
- **`🔄 Sync YouTube`**: Fetches live channel name, avatar, banner, subscriber stats, and playlists fresh from YouTube Data API v3.
- **`➕ Create a New Playlist` (Expander)**: Enter `New Playlist Name`, choose `Privacy` (`public` / `unlisted` / `private`), and click **`➕ Create Playlist`** directly on YouTube.
- **`Continue to Topic & Plan ➡️`**: Advances to Step 1 with the chosen channel and playlist locked in.

#### Tab 1: `🔥 AI Trend Researcher`
- **`Optional Focus / Angle`**: Leave blank for top live breaking US/India trends today, or type an angle (e.g., *"AI data center power"* or *"Upcoming Ekadashi"*).
- **`🔍 Research <Channel>`**: Runs Google Search-grounded trend research tailored to the active channel, automatically deduplicating against existing channel videos and To-Do items.
- **`🌍 Research All 5 Channels`**: Researches fresh high-RPM topics across all 5 channels in parallel!
- **`📡 Live Trend Signals Scanned` (Expander)**: Shows the exact real-world news headlines/dates discovered.
- **Per-Topic Card Controls**:
  - **`🎬 Opening Hook, Engine Visual Plan & Thumbnail Concept` (Expander)**: Previews the recommended hook, visual strategy, and thumbnail text before you commit.
  - **`🎬 Create Video → Step 1`**: Loads the topic, hook, and channel defaults directly into Step 1.
  - **`➕ Add to To-Do Queue`**: Appends the topic to the channel's To-Do queue.
  - **`➕ Queue All N Topics`**: Pushes every researched pick straight into the To-Do queue in 1 click.
  - **`🌍 All-Channel Trend Slate` (Expander)**: Side-by-side summary across all 5 channels with 1-click switch & create.

#### Tab 2: `📋 Channel To-Do Queue & Autopilot`
- **`➕ Create Missing Playlists on YouTube`**: One-click creates every planned blueprint playlist that doesn't exist on YouTube yet.
- **`Filter by Playlist` / `Filter by Status`**: Narrow the queue to a specific playlist or status (`All`, `todo`, `in_progress`, `done`).
- **Channel Queue Autopilot Bar**:
  - **`Queue Scope`**: Choose `All To-Do Videos`, `Long Videos Only`, `Shorts Only`, or `To-Do + In-Progress (Resume)`.
  - **`After Each Video Finishes`**: Choose `Save Ready in Studio` (Recommended—review before publishing), `Upload as Private`, `Upload as Unlisted`, or `Publish Public`.
  - **`Narration Voice`**: Choose `✨ Gemini 3.8 Expressive` (Highest quality) or `⚡ Edge-TTS ($0 Fast)`.
  - **`🚀 Generate All N Queued Video(s)`**: Runs Agent 1 → Agent 2 → Agent 3 (→ optional Agent 4) automatically for every queued item using the channel's default engine.
  - **`⏹️ Stop After Current`**: Cleanly stops the batch after the current video finishes without corrupting in-flight files.
- **Per-Item Row Controls**:
  - **`Status` dropdown**: Manually switch `todo` / `in_progress` / `done`.
  - **`📂 Open Ready Video`**: Opens an already-rendered project straight into Step 3/4.
  - **`🎬 Create → Step 1`**: Opens a queued item into Step 1 to customize before rendering.
- **`➕ Add Custom Video Title` (Expander)**: Add any custom topic with `Video Title / Topic`, `Playlist`, `Format` (`Long 7m` or `Short 45s`), and `Visual / Hook Notes`, then click **`➕ Add to Channel To-Do Queue`**.

#### Tab 3: `📊 Channel Analytics & Videos`
- **`🔄 Load / Refresh All-Channel Comparison`**: Compares subscribers, total views, and video counts across all 5 connected channels in one table.
- **`Metric`**: Switch performance chart between Views, Likes, Comments, and Engagement Rate.
- **`Format` / `Visibility` / `Sort By` / `Display`**: Filter your live YouTube uploads by Long vs. Shorts, Public/Unlisted/Private, sort by Newest/Most Viewed/Top Liked, and switch between Card Grid and Table view.
- **`🔍 Search channel videos by title`**: Instant filter across your published catalog.

#### Tab 4: `🎨 Branding & Channel Defaults`
- **Creator Avatar Settings**:
  - **`🧍 Use My Avatar / Photo`**: Includes your likeness in AI-generated profile pics & banners.
  - **`Avatar Render Style`**: Photorealistic, Stylized 3D, or Comic Ink.
  - **`Upload Creator Reference Photo`** (Expander): Upload your studio portrait (`.png`/`.jpg`).
- **Brand Kit Actions**:
  - **`✨ Auto-Generate Full Brand Kit`**: Generates bio, SEO keywords, 800×800 profile pic, and 16:9 banner matched to your reference channels.
  - **`🔄 Load from YouTube`**: Pulls current live branding from YouTube.
  - **Profile Pic & Banner Cards**: Upload your own image OR enter an optional `Creative Tweak`, click **`🍌 Generate 800×800 Pic`** / **`🍌 Generate 16:9 Banner`**, and save locally or push directly to YouTube (**`🚀 Update Banner on YouTube`**).
- **Default Production Stack (Saved per Channel)**:
  - **`🎯 Default Channel Niche`**, **`🗣️ Default Language & Reference Voiceover`**, **`🌍 Country`**, **`Long/Wk`**.
  - **`🎼 Default Background Music (BGM) Preset`** & **`🔊 Default Audio & SFX Profile`**.
  - **`🌐 Default Multi-Language Dubbing Targets`**: Pre-selects your preferred MrBeast-style dubbing regions.
  - **`✨ Auto-Detect Niche`** & **`🚀 Save Channel Defaults`**: Persists all defaults to SQLite so every future video on this channel auto-configures.
- **Channel Bio & Keywords**: **`✨ Generate Bio`**, **`🚀 Update Bio on YouTube`**, **`✨ Generate Keywords`**, **`🚀 Update Keywords on YouTube`**, **`💾 Save Branding Locally`**, and **`🚀 Push Banner, Description & Keywords to YouTube`**.

#### Tab 5: `🗓️ Monthly Strategy Calendar`
- **`📅 Strategy Month`**, **`Long Videos / Week`**, **`Shorts / Week`**, **`Weekly Long Video Day`**.
- **`🔄 Replace un-published (planned) slots cleanly`**: Overwrites only unstarted slots when regenerating.
- **`🗓️ Generate Monthly Strategy Schedule`**: Builds a full month of scheduled Long + Short slots.
- **`➕ Add Custom Calendar Slot` (Expander)**: Manually schedule a slot with `Type`, `Time (IST)`, and `Topic / Hook Idea`.
- **Slot Controls**: Filter by `Status` or `Format`, edit any `Title / Topic Idea` inline, or click **`✅`** (Mark Published), **`⏭️`** (Skip), **`↩️`** (Reset Planned), or **`🎬`** (Create This Video Now).

---

### C. Step 1 — Topic, Storyboard, Series Engine & Reel Miner

- **`🎬 Studio Mode` Radio**:
  1. **Single Video (Standard)**: Build one Long+Short or Short-Only video.
  2. **Episodic Series**: Maintain locked characters & continuity across Episodes 1–10+ (ideal for Mahabharata / Ramayana / Crime Sagas!).
  3. **⛏️ YouTube Viral Reel Miner (`\$0`)**: Paste any YouTube URL to mine its highest-retention heatmap moments into captioned vertical Shorts (`# of Reels`, `Clip Sec`, `💬 Burn synced word-highlight captions`, optional `🍪 cookies.txt`).
- **Studio Template Cards (`Use ... Template →`)**: 1-click preset starters (Mythology Comic, Horror Comic, 2D Anime, 3D Cartoon, Tech Explainer, Finance, Documentary).
- **Quick-Load Bars**:
  - **`🔥 Live Trending Topics`** (`⚡ Use Trending Topic` / `🔄 Refresh` / `🔍 Find Trending Topics`).
  - **`📋 Pick Next Video from To-Do Queue`** (`⚡ Load Topic & Channel Defaults`).
- **Core Brief Controls**:
  - **`🎬 Video Format`**: `Long + Companion Short (16:9 + 9:16)` vs. `Short-Only (9:16 Vertical)`.
  - **`🎯 Video Topic`**: Your video title or topic prompt.
  - **`🧭 Category`** & **`🗣️ Language & Voice Style`**: Auto-filled from Channel Defaults; override anytime.
  - **`⏱️ Target Length (min)`** (or **`⏱️ Short Length (sec)`** in Short-Only mode).
  - **`🎼 Background Music Style`**: Selects orchestral/editorial BGM preset.
  - **`✨ Create Video Plan, Titles & Storyboard`**: Generates Agent 1 output (3 titles, SEO description, 20+ tags, hooks, climax, thumbnail brief, character bible, and timestamped story beats).
- **Episodic Series Controls (when Series Mode is active)**:
  - **`✨ Generate Series Bible & Cast On-the-Fly`**: Designs recurring world rules and 3–4 locked cast members.
  - **`🎭 On-the-Fly Cast Lock Studio`**: Edit each character's `Name` and `Role`, generate their reference portrait via **`🍌 Flow Portrait (0 cr)`** or **`☁️ Vertex Portrait`**, and click **`🔒 Save & Lock Cast & World Rules`** (every future episode reuses these exact faces at \$0!).
  - **`📚 Previously Created Episodes`**: Click **`Load ➡️`** on any past episode, or click **`✨ Generate Episode Plan & Storyboard`** for the next episode.
- **Plan Review & Edit Controls (after Agent 1 runs)**:
  - **`📊 Audience Insights & Trending Inspiration`**: View competitor hooks & audience questions.
  - **`📝 Video Title, Description & Thumbnail Concept`**: Pick among 3 titles (`Pick Your Favorite Title`), edit `Refine Selected Title`, `YouTube Description`, `Search Tags`, `Thumbnail Headline (2–4 punchy words)`, `Thumbnail Corner Badge`, `Thumbnail Visual Scene Idea`, `🎼 Background Music Mood`, and `🎭 Main Character Look Lock`.
  - **`🎬 Storyboard & Key Moments`**: Edit `⚡ Opening Hook`, `💡 Big Reveal / Climax`, `📣 Closing Call-to-Action`, `🎞️ Next Episode Cliffhanger`, `📱 Shorts Cliffhanger Hook`, and each individual Chapter's title, length, summary, and retention hook.
  - **`🎥 Visual Style`**: Choose Hollywood IMAX, Indian Mythic Comic (DharmaGatha), Dark Horror Comic, 2D Action Anime, 3D Stylized Cartoon, etc.
  - **`🎭 Multi-Character Spoken Voices (Narrator + Cast)`**: Check this for dramatic multi-voice Hindi/story dialogue (enabled by default on DharmaGatha!).
  - **`Build Scene-by-Scene Script ➡️`**: Runs Agent 2 to break your storyboard into 8–12 second scenes.

---

### D. Step 2 — Scene Script, Cast Voices & Visual Assets

- **Top Toolbar**:
  - **`⬅️ Go to Topic & Plan`**: Return to Step 1.
  - **`🎥 Visual Style`**: Switch visual art direction across all scenes.
  - **`✨ Enhance All Scene Visuals`**: Re-runs our PG-13 cinematography & anti-camera sanitizer across every scene prompt.
  - **`Page` selector**: Browse scenes cleanly in pages without browser lag.
  - **`🔄 Regenerate Scenes`**: Re-scripts all scenes fresh from Step 1.
- **Visual Generation Tabs (`s2_vis_tabs`)**:
  - **1. Local Google Flow MCP Auto-Runner**:
    - **`Local flow-mcp URL`** (default `http://127.0.0.1:8787`) & **`🔄 Check Login & Credits`**.
    - **`⚡ Generation Engine`**: Choose Bulk Flow Agent (6 clips/prompt) or Direct Queue (`concurrency` 1–4).
    - **`🔊 Flow Memory Audio Lock`** (`foley_only` recommended so Omni Studio layers clean voice + BGM!) & **`🎧 Optional Custom Soundscape Lock`**.
    - **`Flow Model`** (`Omni 1.2 Flash` or `Veo 3.1 - Lite`), **`Clip Sec`** (3–15s), **`Resolution`** (`720p` for best quality, `360p` for cheap drafts), **`Max Credits/Clip`** (safety cap; set `30` for 8s `Omni 1.2 Flash` 720p), **`Download Quality`** (pick **`upscaled`** for FREE 1080p video / 2K images!).
    - **`Start Scene #` / `End Scene #`**, **`📦 Clips / Bulk Prompt`**, **`⚡ Parallel Clips`**.
    - **Phase Checkboxes**: `🧠 Auto-Sync Flow Memory`, `🎭 Phase 1: Sync locked Characters`, `🎬 Phase 2: Generate 16:9 Scene Clips`, `⏭️ Skip scenes already attached`, `🆕 Create fresh Flow project first`, `🧵 Phase 3A: Auto-Sew 16:9 Clips → Step 3`, `📱 Phase 3B: Generate 2 Native 9:16 Hook Shorts`, `🖼️ Phase 4: Generate 16:9 + 9:16 Thumbnails`, `✨ Remove corner sparkle watermark on sew`.
    - **`Launch Flow Pipeline`** & **`🧵 Sew Attached Clips → Step 3`**.
  - **2. 0-Credit Flow Nano Banana Stills (`🍌 0 Flow Credits`)**:
    - **`🔄 Re-check Local Flow MCP`**, **`🎭 Sync Characters (0 cr)`**, **`⏭️ Skip attached scenes`**, **`🖼️ Also make 0-cr Thumbnails`** → generates 2K scene plates at **0 Flow credits**.
  - **3. Manual Flow Prompt Pack & Bulk Drop**:
    - Copy 1-click batch prompts (`b_tabs`) for manual Flow Chrome pasting, then drop finished files into **`📁 Bulk Drop Google Flow Clips`**, set **`Assign sequential uploads starting at Scene #`**, and click **`✅ Attach Clip(s) to Scenes`**.
  - **4. Optional Free Stock Fallback**: Add optional `Pexels API Key` / `Pixabay API Key` (`💾 Save Stock Keys`) and toggle `⏭️ Skip scenes that already have visuals`.
- **Multi-Speaker Cast Voice Picker** (shown when multi-speaker dialogue is active):
  - Assign a distinct Gemini 3.8 Expressive voice (`Charon`, `Algenib`, `Fenrir`, `Orus`, `Puck`, `Kore`, `Aoede`, `Zephyr`) to each speaker and click **`💾 Save Character Voice Cast`**.
- **Per-Scene Editor Expanders**:
  - **`🎙️ Voiceover Script`**: Edit spoken narration or multi-speaker lines (`Narrator: ...`, `Bheem: ...`).
  - **`🎥 Visual Scene Description`**: Edit the exact visual prompt sent to Flow / Nano Banana / Three.js.
  - **`🔊 Sound Effects`** & **`Length (sec)`**.
  - **`📁 Optional: Upload Your Own Clip or Image`**: Override any single scene with your own `.mp4`/`.png` file.
  - **`⚙️ Advanced Scene Options` (Expander)**: `🎭 Lock Main Character Face in This Scene`, `Visual Source`, `Graphic Overlay`, `Vocal Pacing Notes` (SSML pauses), and `Scene Title Tag`.
- **`Continue to Video Studio ➡️`**: Moves to Step 3.

---

### E. Step 3 — Video Studio, Audio Mastering & Shorts Extractor

#### Global Mastering Panel (Applies Across All Studio Tabs)
- **`🎥 Visual Style`**: Final visual style preset for rendering & thumbnail styling.
- **`🎼 Background Music Style`**: Choose orchestral war/devotional/tech/finance/science/editorial score preset.
- **`🎵 Background Music Volume`**: Controls BGM loudness under speech (`-7.0 dB` bold epic for DharmaGatha war/mythic; `-11.5 dB` crisp documentary for US channels; `-14.5 dB` subtle).
- **`🔊 Real Recorded Environmental & Combat SFX`**: Layers real CC0/procedural foley (howling Kurukshetra wind, mace clashes, thunder, UI packet clicks, radar sweeps).
- **`🔥 Burn-In Subtitles onto Video`**:
  - **Checked**: Burns active word-highlighted captions straight onto the MP4 (great for single-language Shorts/DharmaGatha).
  - **Unchecked**: Keeps the video textless so YouTube's **Multi-Language Audio (MrBeast MLA)** & `.srt` captions work cleanly for European/LATAM/Indian viewers!
- **`⚡ Parallel Render Workers`**: Sets CPU/FFmpeg/Chrome concurrency (recommended `3–4` on your iMac).
- **`📱 Detail Shorts (+ 1 Hook Short)` + `⏱️ Length` + `🖼️ Framing`**: Defaults to **2 Detail Shorts + 1 Viral Hook Short (3 Shorts total per video)** extracted automatically from distinct chapters of your main video—every Short receives a guaranteed non-empty `#Shorts` title!
- **`🎵 Upload Custom / ACE-Step Music Track`**: Drop any custom `.mp3`/`.wav`/`.m4a` score to replace AI music.
- **Host Avatar Controls**: `Show my photo on Thumbnail`, `Show presenter badge on Intro & Outro`, `Photo Style`, `Photo Position`, `Upload New Studio Photo`.

#### Studio Mode Tabs (Pick One Path)
1. **Tab 1 — `⚡ 0-Cost / Flow Hybrid Assembly` (Best when Flow scenes or 0-credit stills are already attached)**:
   - **`🗣️ Voiceover Engine`**: `Gemini 3.8 Expressive` (Highest quality), `Edge-TTS ($0)`, or `Kokoro ($0 CPU)`.
   - **`🎞️ Image Animation Effect`**: `Motion-Comic Panel FX` (punchy DharmaGatha comic framing + zooms) vs. `Cinematic Ken Burns FX`.
   - **`🍌 Nano Banana Version`**: `Highest (NB3 → Pro → 2.1 → Lite)` recommended.
   - **`🖼️ Generate High-CTR Thumbnail via Nano Banana`**: Generates crisp 16:9 & 9:16 posters.
   - **`🎬 Auto-fetch free stock fallback`**: Only check if you want Pexels/Pixabay fill for empty scenes.
   - **`🎼 Google Lyria 2 AI Orchestral Score`**: Check for custom AI-composed film score (uncheck for `\$0` procedural/bundled score).
2. **Tab 2 — `🧊 2D/3D Code Motion Studio` (Best for your 4 US Flagship Channels)**:
   - **`🎭 2D/3D Motion Style Preset`**: Auto-matched (`bytebytego_tech`, `plain_bagel_finance`, `blue3brown_science`, `wendover_geo`).
   - **`📐 Render Resolution`**: Pick **`1920×1080 (Full HD)`** for highest quality.
   - **`Start Scene #` / `End Scene #`** & **`🎞️ Frame Rate`** (`24 fps` cinema standard).
   - **`🍌 Nano Banana Images + Three.js Animations`**: Adds 0-credit Flow 2K / Nano Banana scenic backdrops behind Three.js parallax (best ON for Meridian Brief, VectorLab 3D, MacroCurve; OFF for CoreArc bright whiteboard).
   - **`⏭️ Skip already attached scenes`**: Safely resumes partial renders.
   - **`🏷️ Show Scene Title Boxes`**: **Keep UNCHECKED** for clean cinema/documentary look (prevents artificial slide headers!).
   - **`⚡ Render Speed · Nano Banana Artwork Variety`**: `pairs` (1 plate per 2 scenes, fastest balanced), `chapter` (1 per chapter), or `unique` (unique plate per scene).
   - **`🧠 AI Scene Choreographer`** & **`✨ AI Custom Motion Code per Scene`**: Generates custom verified Canvas 2D / Natural Earth JS per scene (automatically skipped with zero cloud cost if Antigravity v2 already wrote Frontier JS!).
   - **`🎼 Google Lyria AI Score`** & **`🎙️ Narration Voice Engine`**.
   - **`⚡ Render 1-Scene Motion Demo`**: Fast 10-second visual test on Scene 1 before rendering all scenes.
   - **`✨ Render Scenes X–Y in 2D/3D Code Motion`** → then **`Assemble Full Video`**.
3. **Tab 3 — `🌊 Upload Sewn Flow Master` (If you sewed clips in Flow SceneBuilder)**:
   - **`🔄 Check Flow Credits`** & **`🎬 Go to Step 2 Flow Runner`**.
   - **`🎥 1. Sewn 16:9 Flow Master Video`** (file upload up to 1 GB OR paste **`Public Google Drive share link`** + **`⬇️ Stream Video from Link`**).
   - **`📱 2. Native 9:16 Flow Short Clips`**, **`🖼️ 3. Flow 16:9 Thumbnail`**, **`🖼️ 4. Flow 9:16 Thumbnail`**.
   - **`🔊 Audio & Thumbnail Enrichment Cost Mode`** → **`Enrich Sewn Video`**.
4. **Tab 4 — `☁️ Google Cloud AI Cinema Studio` (Human-in-the-Loop Keyframe Review)**:
   - **`Daily Cap ($ USD)`**: Hard daily Vertex spend safety guard (pauses cleanly before exceeding your cap).
   - **`🎞️ Video Quality`**: `AI Keyframes + Motion FX` (fast, ultra-crisp), `Hybrid Cinema` (AI video on Hook+Climax + stills on middle), or `Full Omni Video`.
   - **`🎬 Full Cinema Visuals on All Scenes`** & **`⚡ Quick Voice Mode (Faster Draft)`**.
   - **Step 1 (Preview Frames)**: Click **`Generate 2D Frame Previews`** (or **`🔄 Regenerate All Frames`**), browse **`Gallery Page`** (9 frames/page), check **`🎬 Animate with I2V`** on hero scenes, edit any `Scene Prompt` and click **`🔄 Regenerate This Frame`**, then check **`✅ I visually inspected all real AI frames`**.
   - **Step 2 (Assemble)**: Click **`⚡ Finish Video from Saved Clips`** (resumes cleanly reusing every cached scene!), **`Render Final Video`**, **`🖼️ Regenerate Thumbnail`**, or **`🚀 Render Directly Without Previewing Frames`**.

#### Post-Render Controls
- **Preview Players**: Watch your finished 16:9 1080p Master, 9:16 Hook Short, and Extra Shorts directly in browser, plus inspect 16:9 & 9:16 thumbnails.
- **On-Demand Extra Shorts Extractor**: Set **`# Extra Shorts`**, **`Duration`**, **`Framing`**, and click **`⚡ Extract N Extra Short(s) Now ($0)`**.
- **`Continue to Publish ➡️`**: Advances to Step 4.

---

### F. Step 4 — Direct YouTube Publisher & 12-Language Global Dubbing

- **`📺 Target YouTube Channel`** & **`➕ Connect or Manage YouTube Channels`** (OAuth sign-in, reconnect scopes, or disconnect).
- **Step 1 of 2 — Full-Length Video (16:9)**:
  - Edit **`Full Video Title`** and **`Full Video Description (includes Chapters)`** (auto-populated with exact frame-locked `00:00` chapters!).
  - Set **`🔒 Visibility`** (`private` / `unlisted` / `public`), optional **`📅 Schedule Publish Time`**, and **`📂 Add to Playlist`**.
  - Click **`🚀 Step 1: Publish Full-Length Video`**.
  - **Already Published?** Use **`🖼️ Attach / Update 16:9 Thumbnail on Published Full Video`** or expand **Link Existing Video** (`Pick Your Published Full-Length Video` / `Or Paste URL / Video ID` + **`🖼️ Link Full Video & Attach 16:9 Thumbnail`**).
- **Step 2 of 2 — Vertical Short (9:16) Funnel**:
  - **`🎬 Choose Which 9:16 Short to Publish`**: Switch between your Hook Short and any Extra Shorts—or upload a custom clip via **`📁 Upload 9:16 Short`**.
  - **`🔗 Full Video URL`**: Automatically embeds your Step 1 Long Video link at the top of the Short's description to drive viewers to the full video!
  - Edit **`Short Title`**, **`Short Description`**, **`🔒 Short Visibility`**, **`📅 Schedule Short`**, **`📂 Short Playlist`**, and click **`🚀 Publish Short`** (plus **`🖼️ Attach / Update 9:16 Thumbnail`**).
- **🌍 Global Multi-Language Dubbing & Localization Studio (MrBeast MLA · `\$0` Neural Voices)**:
  - **`⚡ Quick Region Preset Pack` + `Apply Region Preset`**: 1-click select Europe (High RPM: DE/FR/ES/IT/PT), LATAM (ES-MX/PT-BR), India (HI/TA/TE/BN/MR), or All 12 Global Languages.
  - **`🗣️ Select Target Dub Languages`**: Fine-tune your language list.
  - **`🇮🇳 Indian Languages Style`**: Choose **`English-Mix (Hinglish / Tanglish / Tenglish / Bengali+Eng / Marathi+Eng)`** (Recommended for India!) or Pure Native.
  - **`⏭️ Skip already-generated languages`**: Resumes instantly if adding new languages later.
  - **`🎞️ Also Remux Regional MP4s`**: Creates standalone regional `.mp4` files (only needed if uploading to separate language channels).
  - **`🎙️ Generate N Global Dub Pack(s)`**: Translates scripts, synthesizes parallel neural voices, sidechain-mixes with your BGM & Foley, generates `.srt` captions, and bundles one ready-to-upload **YouTube Dub Pack ZIP**!
  - **Push Metadata & Localized Thumbnails to YouTube**:
    - Pick your video via **`🎬 Select Video on Channel`** or paste **`Target YouTube Video ID`**.
    - Click **`🖼️ Generate / Refresh N Localized Thumbnails ($0)`** to build translated thumbnail posters (preview in **`🖼️ Localized YouTube Thumbnails Gallery`**).
    - Click **`🚀 Push Localized Titles, Descriptions & .SRT Captions`** to push every language's SEO title, description, and `.srt` captions directly via YouTube API!
    - Expand **`🎧 Preview & Download Individual Language Dubs`** to play back or download any individual `.m4a` track (upload `.m4a` audio tracks under **YouTube Studio → Subtitles / Languages → Add Language → Audio** once Advanced Features is enabled).
- **`📋 Recent Uploads`** & **`➕ Start a New Video Project`**.

---

### G. Step 4 — Direct Facebook & Instagram Publisher (`16:9` Long · `9:16` Reels)

Inside Step 4, the **`📘📸 Publish to Facebook & Instagram`** panel lets you cross-post directly from your iMac to **Facebook Pages** and **Instagram Business** accounts mapped 1-to-1 to your 5 YouTube channels using Meta's official **Graph API v22.0 Resumable Upload (`rupload.facebook.com`)**—no public media hosting server required.

#### 1. One-Time Connection (`🔗 Connect & Map Meta`)
- **Tab 1 — `✨ Auto-Discover All Pages & IG Accounts` (Recommended):**
  1. Ensure each Instagram account is switched to a **Professional (Business/Creator)** account and linked to its matching Facebook Page inside **Meta Business Suite (`business.facebook.com`)**. *(For your existing monetized `@jwalababu` account: open Meta Business Suite → Settings → Accounts → Instagram Accounts → Add `@jwalababu`, and link it to your chosen Page so monetization stays unified under your Business Portfolio.)*
  2. Open **Meta Graph API Explorer** (`developers.facebook.com/tools/explorer/`), select your Meta App, add permissions `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic`, `instagram_content_publish`, and generate a **User Access Token**.
  3. Paste the token (plus optional **Meta App ID** & **App Secret** to auto-upgrade to **never-expiring Page Access Tokens**) and click **`🔍 Auto-Discover All FB Pages & Instagram Accounts`**. All 5 Pages + linked IG accounts are saved and auto-mapped to matching YouTube channels!
- **Tab 2 — `🔑 Manual Page / System User Token`:** Paste a permanent **Meta Business Suite System User Token** (or single Page Token + Page ID + IG Business Account ID) and pick its YouTube Channel mapping.
- **Tab 3 — `🗺️ Channel Mappings`:** Reassign any Facebook Page + Instagram pair to any YouTube channel, click **`🩺 Test`** to live-verify token health on both FB and IG, or click **`🗑️`** to remove.

#### 2. Publishing Controls
- **`🎯 Target Facebook Page & Instagram Account`**: Automatically pre-selects the Meta destination mapped to the active YouTube channel.
- **Tab A — `🎬 Publish Reels (Facebook + Instagram 9:16)`:**
  - **`📱 Choose 9:16 Vertical Short / Reel`**: Pick your Hook Short, any Extra Short, or a custom uploaded clip.
  - **`📝 Reels Caption & Hashtags`**: Auto-populated with hook copy, `#hashtags`, and your YouTube Full Video link.
  - Toggle **`📘 Publish Facebook Reel`** (`Publish Now` / `Schedule` / `Draft`) and/or **`📸 Publish Instagram Reel`** (`Show IG Reel on Profile Grid`), then click **`🚀 Publish 9:16 Reel`**.
- **Tab B — `📺 Publish Long Video (Facebook Page 16:9)`:**
  - Edit **`Facebook Long Video Title`** and **`Facebook Video Description & Chapters`**.
  - Choose **`📘 Facebook Visibility`** (`Publish Now` / `Schedule` / `Draft`), check **`🖼️ Attach 16:9 Cover Thumbnail`**, and click **`🚀 Publish 16:9 Long Video`** (streams reliably in chunks to `graph-video.facebook.com`).
- **`📋 Facebook & Instagram Publish History`**: Tracks every upload status, format, and direct post permalink in SQLite.
- **CLI Support:** Automate Meta discovery & publishing via `.venv/bin/python backend/omni_cli.py meta-list`, `meta-discover`, and `meta-publish`.

---

## 5. Power Commands Inside Antigravity Chat (Fastest Way to Produce!)

Just type natural requests in Antigravity—our installed **`omni-studio-producer`** and **`omni-trend-researcher`** plugins automatically run the full parallel Frontier Ultra workflow and sync directly into `http://localhost:8501`:

- **Produce top queued video (Highest Quality 1080p):**
  > *"Produce the next queued video for Meridian Brief"*
- **Produce a specific DharmaGatha comic episode with Flow Character Lock + 1080p AI Hero Video Hook & Climax:**
  > *"Produce 'Karna's Kavach Kundal' for DharmaGatha with Flow Hybrid Cinema (Omni 1.2 Flash Hook & Climax)"*
- **Produce a standalone viral Short:**
  > *"Produce a 45-second Short for CoreArc Systems on 'How Redis Handles 1 Million Requests/Sec'"*
- **Generate 12-Language Global Dubs using Frontier Ultra native translators:**
  > *"Generate 12-language global dubs for project `<project_id>`"*
- **Research fresh weekly high-RPM topics across all 5 channels:**
  > *"Research this week's trending video topics for all 5 OmniCreator channels and push the best picks to their To-Do queues"*

---

## 6. Quick Troubleshooting Cheat Sheet

| Symptom | Cause | 10-Second Fix |
| :--- | :--- | :--- |
| Flow MCP says *"no project is open"* | Flow Chrome is sitting on `flow.google.com` landing page | Click **Create with Flow / New project** once inside your Flow Chrome window; after that, auto-project works continuously |
| Custom Thumbnail blocked (`HTTP 403`) on YouTube | Channel hasn't completed Intermediate Phone Verification | Visit `youtube.com/verify` for that channel (takes 30 seconds), then click **`🖼️ Attach Thumbnail`** in Step 4 |
| Multi-Language Audio disabled in YouTube Studio | Channel needs **Advanced Features** enabled | YouTube Studio → Settings → Channel → Feature eligibility → enable **3. Advanced features** |
| Newly created Antigravity video not yet visible in sidebar | Browser tab hasn't refreshed | Click **`🔄`** next to `➕ New Video Project` in the left sidebar |
| Vertex image call slows down mid-batch | Temporary Vertex RPM burst | Engine now automatically runs **3 backoff waves + 3-worker cap + PG-13 soft-rewrite** (and uses **0-credit Flow 2K** first whenever Flow has an open project!) |
| Facebook/Instagram Reels upload says missing IG Business ID | Instagram account is Personal or not linked to the Facebook Page | Switch IG to **Professional (Business/Creator)**, link it to your Facebook Page in **Meta Business Suite**, then re-run **`🔍 Auto-Discover`** in Step 4 |
| Facebook Page creation asks to wait / security checkpoint | Meta new-browser cooldown or rapid Page creation | Wait for the Meta cooldown (~1 hour), create the Page on your regular signed-in Chrome or Facebook mobile app (space 5 new brand Pages 1–2 per day), then connect via Step 4 |
