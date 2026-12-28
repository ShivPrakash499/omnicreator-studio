#!/usr/bin/env node
/**
 * OMNI STUDIO — External Chrome YouTube Studio Multi-Language Dub, SRT & Thumbnail Uploader
 * =========================================================================================
 * Verified against the live 2026 YouTube Studio Polymer DOM (`ytgn-video-translation-row`,
 * `ytgn-language-dialog`, `ytgn-audio-upload-dialog`, `ytve-captions-editor-modal`).
 *
 * Drives real Google Chrome over CDP (`playwright-core`, persistent profile
 * `~/.omni-studio-chrome/chrome-profile`, port 9334) so native CDP file-chooser interception
 * attaches `.m4a` dubbed audio, `.srt` subtitles, and localized `.jpg` thumbnails with ZERO
 * macOS Finder popups and ZERO YouTube Data API quota burn.
 */

import { chromium } from "playwright-core";
import { execSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const DEFAULT_CDP_PORT = Number(process.env.OMNI_STUDIO_CHROME_PORT || 9334);
const DEFAULT_PROFILE_DIR =
  process.env.OMNI_STUDIO_CHROME_PROFILE ||
  path.join(os.homedir(), ".omni-studio-chrome", "chrome-profile");

const LANGUAGE_ALIASES = {
  "ta-IN": ["Tamil"],
  "te-IN": ["Telugu"],
  "bn-IN": ["Bangla", "Bengali"],
  "mr-IN": ["Marathi"],
  "kn-IN": ["Kannada"],
  "hi-IN": ["Hindi"],
  "en-US": ["English (United States)", "English"],
  "de-DE": ["German"],
  "fr-FR": ["French"],
  "es-ES": ["Spanish (Spain)", "Spanish"],
  "es-MX": ["Spanish (Latin America)"],
  "it-IT": ["Italian"],
  "pt-PT": ["Portuguese (Portugal)", "Portuguese"],
  "pt-BR": ["Portuguese (Brazil)"],
};

function emitProgress(obj) {
  process.stderr.write(`OMNI_PROGRESS:${JSON.stringify(obj)}\n`);
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function resolveChromeExecutable() {
  const homeApps = path.join(os.homedir(), "Applications");
  const candidates = [
    process.env.CHROME_PATH,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    path.join(homeApps, "Google Chrome.app/Contents/MacOS/Google Chrome"),
    "/Applications/Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary",
    path.join(homeApps, "Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary"),
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    path.join(homeApps, "Chromium.app/Contents/MacOS/Chromium"),
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium-browser",
    "/usr/bin/chromium",
  ].filter(Boolean);
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  throw new Error("Google Chrome executable not found. Install Google Chrome or set CHROME_PATH.");
}

async function isCdpAlive(port) {
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1500);
    const res = await fetch(`http://127.0.0.1:${port}/json/version`, { signal: ctrl.signal });
    clearTimeout(timer);
    return res.ok;
  } catch {
    return false;
  }
}

async function closeRemoteChromeViaCdp(port, profileDir = "") {
  try {
    const b = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
    const cdp = await b.newBrowserCDPSession();
    await cdp.send("Browser.close").catch(() => {});
    await b.close().catch(() => {});
  } catch {}
  await sleep(600);
  try {
    execSync(`lsof -ti tcp:${Number(port)} | xargs kill -15 2>/dev/null || true`);
  } catch {}
  await sleep(400);
  try {
    execSync(`lsof -ti tcp:${Number(port)} | xargs kill -9 2>/dev/null || true`);
  } catch {}
  if (profileDir) {
    for (const lockName of ["SingletonLock", "SingletonCookie", "SingletonSocket"]) {
      try {
        fs.unlinkSync(path.join(profileDir, lockName));
      } catch {}
    }
  }
}

async function ensureExternalChrome({ port, profileDir, headless, forceFreshVisible = false }) {
  fs.mkdirSync(profileDir, { recursive: true });
  if ((forceFreshVisible || !headless) && (await isCdpAlive(port))) {
    await closeRemoteChromeViaCdp(port);
  }
  if (!(await isCdpAlive(port))) {
    for (const lockName of ["SingletonLock", "SingletonCookie", "SingletonSocket"]) {
      const lp = path.join(profileDir, lockName);
      try {
        const st = fs.lstatSync(lp);
        if (st.isSymbolicLink() || st.isFile()) fs.unlinkSync(lp);
      } catch {}
    }
    const chromeBin = resolveChromeExecutable();
    const args = [
      `--user-data-dir=${profileDir}`,
      `--remote-debugging-port=${port}`,
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-backgrounding-occluded-windows",
      "--lang=en-US",
      "--window-size=1440,920",
      "--user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    ];
    if (headless) args.push("--headless=new");
    args.push("about:blank");
    const proc = spawn(chromeBin, args, { detached: true, stdio: "ignore" });
    proc.unref();

    const deadline = Date.now() + 15000;
    while (Date.now() < deadline) {
      if (await isCdpAlive(port)) break;
      await sleep(300);
    }
    if (!(await isCdpAlive(port))) {
      throw new Error(`Timed out waiting for Google Chrome CDP on port ${port}`);
    }
    if (!headless && process.platform === "darwin") {
      try {
        spawn("osascript", ["-e", 'tell application "Google Chrome" to activate'], {
          detached: true,
          stdio: "ignore",
        }).unref();
      } catch {}
    }
  }

  let browser;
  try {
    browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
  } catch (e) {
    if (!/context management is not supported/i.test(String(e))) throw e;
    await fetch(`http://127.0.0.1:${port}/json/new?https://studio.youtube.com/?hl=en`, {
      method: "PUT",
    }).catch(() => {});
    await sleep(2200);
    browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
  }
  const context = browser.contexts()[0] || (await browser.newContext());
  const pages = context.pages();
  const page =
    pages.find((p) => String(p.url() || "").includes("studio.youtube.com")) ||
    (pages.length > 0 ? pages[0] : await context.newPage());
  page.setDefaultTimeout(20000);
  return { browser, context, page };
}

function isGoogleLoginUrl(url) {
  const u = String(url || "").toLowerCase();
  return u.includes("accounts.google.com") || u.includes("/signin") || u.includes("servicelogin");
}

async function ensureSignedIntoStudio(page, { waitLoginSec = 0, addAccountIfSignedIn = false } = {}) {
  const curUrl = page.url();
  if (!curUrl.startsWith("https://studio.youtube.com/")) {
    await page.goto("https://studio.youtube.com/?hl=en", {
      waitUntil: "domcontentloaded",
      timeout: 45000,
    });
    await sleep(3000);
  }
  if (!isGoogleLoginUrl(page.url())) {
    if (!addAccountIfSignedIn) {
      return { signedIn: true, currentUrl: page.url(), addedAccount: false };
    }
    // Already signed into primary account -> open Google's official Add Account flow so user can add a 2nd Gmail channel!
    await page.goto(
      "https://accounts.google.com/AddSession?service=youtube&continue=https%3A%2F%2Fstudio.youtube.com%2F%3Fhl%3Den",
      { waitUntil: "domcontentloaded", timeout: 45000 }
    );
    await sleep(2000);
    emitProgress({
      event: "awaiting_user_login",
      message:
        "Visible Chrome opened on Google 'Add another account' — sign into your second channel's Gmail (e.g. MacroCurve Finance). Waiting up to 5 min...",
    });
  } else {
    if (waitLoginSec <= 0) {
      return { signedIn: false, currentUrl: page.url(), addedAccount: false };
    }
    emitProgress({
      event: "awaiting_user_login",
      message: "Please complete Google Sign-In in the opened Chrome window. Waiting...",
    });
  }
  const deadline = Date.now() + waitLoginSec * 1000;
  while (Date.now() < deadline) {
    await sleep(2000);
    const cur = page.url();
    if (cur.includes("studio.youtube.com") && !isGoogleLoginUrl(cur)) {
      await sleep(3000);
      return { signedIn: true, currentUrl: page.url(), addedAccount: addAccountIfSignedIn };
    }
  }
  return { signedIn: false, currentUrl: page.url(), addedAccount: false };
}

async function closeOpenLanguageDialogs(page) {
  try {
    await page.evaluate(() => {
      const audCancel = document.querySelector("ytgn-audio-upload-dialog #cancel-button button");
      if (audCancel && audCancel.offsetParent !== null) audCancel.click();
      const capClose = document.querySelector("ytve-captions-editor-modal #close-button button, ytve-captions-editor-modal #close-button");
      if (capClose && capClose.offsetParent !== null) capClose.click();
      const langCancel = document.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel button, ytcp-icon-button.ytgn-language-dialog-cancel");
      if (langCancel && langCancel.offsetParent !== null) langCancel.click();
    });
    await sleep(500);
  } catch {}
}

async function dismissUnsupportedBrowserSplash(page) {
  try {
    const skipBtn = page
      .locator('a:has-text("SKIP TO YOUTUBE STUDIO"), button:has-text("SKIP TO YOUTUBE STUDIO"), :text("SKIP TO YOUTUBE STUDIO")')
      .last();
    if ((await skipBtn.count()) > 0 && (await skipBtn.isVisible().catch(() => false))) {
      await skipBtn.click({ timeout: 5000 });
      await sleep(3200);
    }
  } catch {}
}

async function ensureChannelContextOnUrl(page, targetUrl, { videoId, channelId, channelTitle, channelHandle }) {
  // Pre-switch on current Studio page if active ytcfg CHANNEL_ID belongs to a different Brand Account!
  if (channelId && page.url().startsWith("https://studio.youtube.com/") && !isGoogleLoginUrl(page.url())) {
    const preCid = await page
      .evaluate(() => String(window.ytcfg?.data_?.CHANNEL_ID || window.ytcfg?.get?.("CHANNEL_ID") || "").trim())
      .catch(() => "");
    if (preCid && preCid !== String(channelId).trim()) {
      await switchBrandAccount(page, { channelId, channelTitle, channelHandle });
    }
  }

  await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 35000 });
  await sleep(2600);
  await dismissUnsupportedBrowserSplash(page);

  if (videoId && !page.url().includes(`/video/${videoId}`) && !isGoogleLoginUrl(page.url())) {
    await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 35000 });
    await sleep(2600);
    await dismissUnsupportedBrowserSplash(page);
  }

  let needsSwitch = false;
  try {
    needsSwitch = await page.evaluate(
      ({ vid, wantedCid }) => {
        const txt = (document.body?.innerText || "").toLowerCase();
        const activeCid = String(
          window.ytcfg?.data_?.CHANNEL_ID || window.ytcfg?.get?.("CHANNEL_ID") || ""
        ).trim();
        const cidMismatch = Boolean(wantedCid && activeCid && activeCid !== wantedCid);
        return (
          cidMismatch ||
          txt.includes("don't have permission") ||
          txt.includes("do not have permission") ||
          txt.includes("oops, you don't have permission") ||
          (vid && !location.href.includes(`/video/${vid}`) && txt.includes("switch account"))
        );
      },
      { vid: videoId || "", wantedCid: String(channelId || "").trim() }
    );
  } catch {
    await sleep(1500);
  }

  if (needsSwitch && (channelId || channelTitle || channelHandle)) {
    await switchBrandAccount(page, { channelId, channelTitle, channelHandle });
    await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 35000 });
    await sleep(2800);
    await dismissUnsupportedBrowserSplash(page);
  }
}

async function gotoTranslationsEnsureChannel(page, { videoId, channelId, channelTitle, channelHandle }) {
  const translationsUrl = `https://studio.youtube.com/video/${videoId}/translations?hl=en`;
  await ensureChannelContextOnUrl(page, translationsUrl, {
    videoId,
    channelId,
    channelTitle,
    channelHandle,
  });

  await page
    .locator("ytcp-table-header .cell-header, ytgn-video-translation-row")
    .first()
    .waitFor({ state: "visible", timeout: 25000 })
    .catch(() => {});
  await sleep(1400);
}

async function attachRelatedVideoOnShort(page, videoJob, { force = false } = {}) {
  const {
    video_id,
    channel_id,
    channel_title,
    channel_handle,
    related_video_id,
    related_video_title = "",
  } = videoJob;

  const targetVid = String(related_video_id || "").trim();
  if (!targetVid) {
    return { status: "unavailable", note: "No target Long video ID supplied" };
  }

  const editUrl = `https://studio.youtube.com/video/${video_id}/edit?hl=en`;
  await ensureChannelContextOnUrl(page, editUrl, {
    videoId: video_id,
    channelId: channel_id,
    channelTitle: channel_title,
    channelHandle: channel_handle,
  });

  const trigger = page.locator("ytcp-shorts-content-links-picker #linked-video-editor-link").first();
  const visible = await trigger
    .waitFor({ state: "visible", timeout: 20000 })
    .then(() => true)
    .catch(() => false);
  if (!visible) {
    return {
      status: "unavailable",
      note: "ytcp-shorts-content-links-picker not present (video is not a Short or Studio UI unavailable)",
    };
  }

  const currentTxt = (
    await page
      .locator("ytcp-shorts-content-links-picker")
      .first()
      .innerText()
      .catch(() => "")
  ).trim();
  const currentValue = currentTxt.replace(/^related video\s*/i, "").trim();
  if (!force && currentValue && !/^none$/i.test(currentValue)) {
    return {
      status: "done",
      note: `Already linked in Studio (${currentValue.slice(0, 90)})`,
    };
  }

  await trigger.scrollIntoViewIfNeeded().catch(() => {});
  await trigger.click({ timeout: 8000 });
  await page
    .locator("ytcp-video-pick-dialog")
    .first()
    .waitFor({ state: "visible", timeout: 12000 })
    .catch(() => {});

  // Wait up to 5s for initial video cards to render
  await page
    .locator("ytcp-video-pick-dialog ytcp-entity-card")
    .first()
    .waitFor({ state: "visible", timeout: 5000 })
    .catch(() => {});

  const findTargetCardIdx = async (vid, fallbackTitle) => {
    return await page.evaluate(
      ({ wantedVid, wantedTitle }) => {
        const cards = Array.from(document.querySelectorAll("ytcp-video-pick-dialog ytcp-entity-card"));
        // 1. Exact YouTube video ID match via thumbnail background URL (/vi/<VIDEO_ID>/)
        const byId = cards.findIndex((c) => (c.innerHTML || "").includes(`/vi/${wantedVid}/`));
        if (byId >= 0) return byId;
        // 2. Exact title match (excluding #Shorts siblings) if thumbnail URL is lazy-loaded
        const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
        const tNorm = norm(wantedTitle);
        if (tNorm && tNorm.length >= 6) {
          const byTitle = cards.findIndex((c) => {
            const ct = norm(c.querySelector(".title")?.innerText || c.innerText || "");
            return ct === tNorm && !ct.includes("#shorts");
          });
          if (byTitle >= 0) return byTitle;
        }
        return -1;
      },
      { wantedVid: vid, wantedTitle: fallbackTitle }
    );
  };

  let cardIdx = await findTargetCardIdx(targetVid, related_video_title);

  // If not in the top 30 grid, search via input#search-yours
  if (cardIdx < 0 && related_video_title) {
    const searchYours = page.locator("ytcp-video-pick-dialog input#search-yours").first();
    if ((await searchYours.count()) > 0 && (await searchYours.isVisible().catch(() => false))) {
      const cleanQuery = String(related_video_title)
        .replace(/#shorts/gi, "")
        .replace(/[^\p{L}\p{N}\s$-]/gu, " ")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, 36);
      if (cleanQuery.length >= 3) {
        await searchYours.click({ timeout: 5000 }).catch(() => {});
        await searchYours.fill(cleanQuery).catch(() => {});
        await sleep(2400);
        cardIdx = await findTargetCardIdx(targetVid, related_video_title);
      }
    }
  }

  if (cardIdx < 0) {
    await page.keyboard.press("Escape").catch(() => {});
    await sleep(500);
    return {
      status: "pending_long_public",
      note: `Target Long video ${targetVid} not visible in picker yet (still private/scheduled); will link once public/unlisted`,
    };
  }

  const cardContent = page
    .locator("ytcp-video-pick-dialog ytcp-entity-card")
    .nth(cardIdx)
    .locator("#content")
    .first();
  await cardContent.scrollIntoViewIfNeeded().catch(() => {});
  await cardContent.click({ timeout: 8000 });
  await sleep(1400);

  const enabledSave = page.locator(
    'ytcp-video-details-section ytcp-button#save button:not([disabled]):not([aria-disabled="true"]), ytcp-button#save button:not([disabled]):not([aria-disabled="true"])'
  );
  if ((await enabledSave.count()) > 0) {
    await enabledSave.first().click({ timeout: 8000 });
    for (let i = 0; i < 24; i++) {
      await sleep(500);
      if ((await enabledSave.count()) === 0) break;
    }
  }

  const afterTxt = (
    await page
      .locator("ytcp-shorts-content-links-picker")
      .first()
      .innerText()
      .catch(() => "")
  )
    .replace(/^related video\s*/i, "")
    .trim();

  if (afterTxt && !/^none$/i.test(afterTxt)) {
    return {
      status: "done",
      note: `Linked Related video -> ${targetVid} (${afterTxt.slice(0, 80)})`,
    };
  }
  return {
    status: "failed",
    note: `Clicked card for ${targetVid} (${related_video_title.slice(0, 48)}), but Studio picker remained None`,
  };
}

async function switchBrandAccount(page, { channelId, channelTitle, channelHandle }) {
  emitProgress({ event: "switching_channel", channelId, channelTitle, channelHandle });

  const directSwitchBtn = page
    .locator('ytcp-button:has-text("Switch account") button, button:has-text("Switch account")')
    .first();
  const avatarBtn = page.locator("button#avatar-btn, #avatar-btn").first();
  if ((await directSwitchBtn.count()) > 0 && (await directSwitchBtn.isVisible().catch(() => false))) {
    await directSwitchBtn.click({ timeout: 5000 });
  } else {
    if ((await avatarBtn.count()) === 0 || !(await avatarBtn.isVisible().catch(() => false))) {
      await page.goto("https://studio.youtube.com/?hl=en", {
        waitUntil: "domcontentloaded",
        timeout: 30000,
      });
      await sleep(2800);
      await dismissUnsupportedBrowserSplash(page);
    }
    await avatarBtn.click({ timeout: 12000 });
    await sleep(1200);
    await page
      .locator(
        'tp-yt-paper-item:has-text("Switch account"), ytd-compact-link-renderer:has-text("Switch account"), [role="menuitem"]:has-text("Switch account")'
      )
      .first()
      .click({ timeout: 8000 });
  }

  await sleep(2400);
  const handleNeedle = String(channelHandle || "").trim().toLowerCase();
  const titleNeedle = String(channelTitle || "").trim().toLowerCase();
  const titleAscii = titleNeedle.replace(/\([^)]*\)/g, "").trim();

  const clicked = await page.evaluate(
    ({ handleNeedle, titleNeedle, titleAscii }) => {
      const items = Array.from(
        document.querySelectorAll(
          "ytd-account-item-renderer, tp-yt-paper-icon-item, [role='menuitem'], tp-yt-paper-item"
        )
      );
      for (const el of items) {
        const txt = (el.innerText || el.textContent || "").toLowerCase();
        if (!txt.trim()) continue;
        if (
          (handleNeedle && txt.includes(handleNeedle)) ||
          (titleNeedle && txt.includes(titleNeedle)) ||
          (titleAscii && titleAscii.length >= 4 && txt.includes(titleAscii))
        ) {
          el.click();
          return true;
        }
      }
      return false;
    },
    { handleNeedle, titleNeedle, titleAscii }
  );

  if (clicked) {
    await sleep(4500);
  }
  return clicked;
}

function getAliasesForLang(langCode, studioLanguage) {
  const list = [];
  for (const a of LANGUAGE_ALIASES[langCode] || []) {
    if (!list.includes(a)) list.push(a);
  }
  if (studioLanguage && !list.includes(String(studioLanguage).trim())) {
    list.push(String(studioLanguage).trim());
  }
  return list;
}

async function inspectTranslationsTable(page) {
  return await page.evaluate(() => {
    const hasAudioCol = Boolean(document.querySelector("ytcp-table-header .tablecell-audio, td.tablecell-audio"));
    const hasSubtitlesCol = Boolean(document.querySelector("ytcp-table-header .tablecell-captions, td.tablecell-captions"));
    const hasThumbnailCol = Boolean(document.querySelector("ytcp-table-header .tablecell-thumbnail, td.tablecell-thumbnail"));
    const headers = Array.from(document.querySelectorAll("ytcp-table-header .cell-header")).map((h) =>
      (h.innerText || "").trim()
    );
    return { headers, hasAudioCol, hasSubtitlesCol, hasThumbnailCol };
  });
}

async function inspectRowStatus(page, aliases) {
  return await page.evaluate((aliasList) => {
    const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
    const targets = aliasList.map((a) => norm(a).toLowerCase()).filter(Boolean);
    const rows = Array.from(document.querySelectorAll("ytgn-video-translation-row")).filter(
      (r) => r.offsetParent !== null
    );
    for (let idx = 0; idx < rows.length; idx++) {
      const r = rows[idx];
      const langCell = r.querySelector("td.tablecell-language, button.language-display-name");
      const langName = norm(langCell?.innerText || "").split("\n")[0]?.trim() || "";
      const langLow = langName.toLowerCase();
      if (targets.some((t) => langLow === t || langLow.startsWith(t + " "))) {
        const audioTxt = norm(r.querySelector("td.tablecell-audio")?.innerText || "");
        const subTxt = norm(r.querySelector("td.tablecell-captions")?.innerText || "");
        const thumbTd = r.querySelector("td.tablecell-thumbnail");
        const thumbTxt = norm(thumbTd?.innerText || "");
        const hasThumbImg = Boolean(thumbTd?.querySelector("img"));
        return {
          exists: true,
          rowIndex: idx,
          matchedName: langName,
          audioTxt,
          subTxt,
          thumbTxt,
          audioDone: Boolean(audioTxt && audioTxt !== "–" && audioTxt !== "-" && /published|processing|%/i.test(audioTxt)),
          subDone: Boolean(subTxt && subTxt !== "–" && subTxt !== "-" && /published|draft/i.test(subTxt)),
          thumbDone: Boolean(hasThumbImg || (thumbTxt && thumbTxt !== "–" && thumbTxt !== "-" && /published/i.test(thumbTxt))),
        };
      }
    }
    return { exists: false };
  }, aliases);
}

async function ensureLanguageRowAndOpenModal(page, aliases) {
  // Wait briefly if YouTube Studio is re-rendering translation rows right after closing captions/language modals
  for (let w = 0; w < 8; w++) {
    const rowCount = await page.evaluate(
      () => Array.from(document.querySelectorAll("ytgn-video-translation-row")).filter((r) => r.offsetParent !== null).length
    );
    if (rowCount > 0) break;
    await sleep(500);
  }
  let st = await inspectRowStatus(page, aliases);
  if (!st.exists) {
    await closeOpenLanguageDialogs(page);
    await sleep(500);
    st = await inspectRowStatus(page, aliases);
  }
  if (!st.exists) {
    await closeOpenLanguageDialogs(page);
    const addLangBtn = page
      .locator('ytcp-button:has-text("Add language") button, button:has-text("Add language")')
      .first();
    await addLangBtn.waitFor({ state: "visible", timeout: 15000 });
    await addLangBtn.click({ force: true });
    await sleep(1200);

    const picked = await page.evaluate((aliasList) => {
      const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
      const targets = aliasList.map(norm).filter(Boolean);
      const opts = Array.from(
        document.querySelectorAll("tp-yt-paper-item, [role='option'], [role='menuitem'], ytcp-text-menu-item")
      ).filter((el) => el.offsetParent !== null);
      for (const t of targets) {
        const exact = opts.find((el) => norm(el.innerText || el.textContent) === t);
        if (exact) {
          exact.scrollIntoView({ block: "nearest" });
          exact.click();
          return true;
        }
      }
      for (const t of targets) {
        const partial = opts.find((el) => norm(el.innerText || el.textContent).startsWith(t));
        if (partial) {
          partial.scrollIntoView({ block: "nearest" });
          partial.click();
          return true;
        }
      }
      return false;
    }, aliases);

    if (!picked) {
      await page.keyboard.press("Escape").catch(() => {});
      await sleep(700);
      st = await inspectRowStatus(page, aliases);
      if (!st.exists) {
        return { ok: false, error: `Language option not found in Add language menu (${aliases.join(" / ")})` };
      }
    } else {
      await sleep(1600);
    }
  }

  // Check if ytgn-language-dialog's inner modal is actually open for this language; if not, click button.language-display-name
  const dialogAlreadyOpen = await page.evaluate((aliasList) => {
    const cancelBtn = document.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel");
    const dlg = document.querySelector("ytgn-language-dialog");
    if (!dlg || !cancelBtn || cancelBtn.offsetParent === null) return false;
    const head = (dlg.innerText || "").trim().split("\n")[0]?.trim().toLowerCase() || "";
    return aliasList.some((a) => head === a.toLowerCase() || head.startsWith(a.toLowerCase()));
  }, aliases);

  if (!dialogAlreadyOpen) {
    await closeOpenLanguageDialogs(page);
    const clickedRow = await page.evaluate((aliasList) => {
      const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
      const targets = aliasList.map(norm).filter(Boolean);
      const rows = Array.from(document.querySelectorAll("ytgn-video-translation-row")).filter(
        (r) => r.offsetParent !== null
      );
      for (const r of rows) {
        const btn = r.querySelector("button.language-display-name");
        const txt = norm(btn?.innerText || "");
        if (btn && targets.some((t) => txt === t || txt.startsWith(t + " "))) {
          r.scrollIntoView({ block: "center" });
          btn.click();
          return true;
        }
      }
      return false;
    }, aliases);
    if (!clickedRow) {
      return { ok: false, error: `Could not open translation modal for ${aliases[0]}` };
    }
    await sleep(1500);
  }

  return { ok: true };
}

async function attachThumbnailInModal(page, thumbPath, { force = false } = {}) {
  const btnState = await page.evaluate(() => {
    const btn = document.querySelector("#language-details-text-button-localized-thumbnail");
    const hasFileInput = Boolean(document.querySelector("ytgn-language-dialog input#file-loader"));
    return {
      present: Boolean(btn),
      text: (btn?.innerText || "").trim(),
      hasFileInput,
    };
  });
  if (!btnState.present && !btnState.hasFileInput) {
    return { status: "unavailable", note: "Localized Thumbnail control not shown in modal" };
  }
  if (!force && /delete|change|replace/i.test(btnState.text)) {
    return { status: "done", note: "Thumbnail already attached in Studio" };
  }

  try {
    if (btnState.hasFileInput) {
      await page.locator("ytgn-language-dialog input#file-loader").setInputFiles(thumbPath);
    } else {
      const [fc] = await Promise.all([
        page.waitForEvent("filechooser", { timeout: 8000 }),
        page.evaluate(() =>
          (
            document.querySelector("#language-details-text-button-localized-thumbnail button") ||
            document.querySelector("#language-details-text-button-localized-thumbnail")
          )?.click()
        ),
      ]);
      await fc.setFiles(thumbPath);
    }
    await sleep(1500);
    return { status: "done", note: `Attached ${path.basename(thumbPath)}` };
  } catch (err) {
    return { status: "failed", note: `Thumbnail attach error: ${String(err?.message || err).slice(0, 160)}` };
  }
}

async function attachSubtitleInModal(page, srtPath, { force = false } = {}) {
  const subState = await page.evaluate(() => {
    const addBtn = document.querySelector("#language-details-text-button-subtitles");
    const moreBtn = document.querySelector("#language-details-more-options-button-subtitles");
    return {
      hasAdd: Boolean(addBtn && addBtn.offsetParent !== null),
      addText: (addBtn?.innerText || "").trim(),
      hasExisting: Boolean(moreBtn && moreBtn.offsetParent !== null),
    };
  });

  if (subState.hasExisting && !force) {
    return { status: "done", note: "Subtitles already published in Studio" };
  }
  if (!subState.hasAdd) {
    return { status: "done", note: "Subtitles slot already populated" };
  }

  try {
    await page.evaluate(() =>
      (
        document.querySelector("#language-details-text-button-subtitles button") ||
        document.querySelector("#language-details-text-button-subtitles")
      )?.click()
    );
    await sleep(1600);

    const chooseUploadBtn = page.locator("ytve-captions-editor-modal button#choose-upload-file");
    await chooseUploadBtn.waitFor({ state: "visible", timeout: 12000 });
    await chooseUploadBtn.click({ force: true });
    await sleep(900);

    const contBtn = page
      .locator('ytcp-button:has-text("Continue") button, button:has-text("Continue")')
      .last();
    const [fc] = await Promise.all([
      page.waitForEvent("filechooser", { timeout: 8000 }),
      contBtn.click({ force: true }),
    ]);
    await fc.setFiles(srtPath);
    await sleep(1800);

    const pubBtn = page.locator("ytve-captions-editor-modal ytcp-button#publish-button button").first();
    await pubBtn.click({ force: true });
    await sleep(2400);
    return { status: "done", note: `Published ${path.basename(srtPath)} via Studio Chrome` };
  } catch (err) {
    await page
      .evaluate(() =>
        document
          .querySelector("ytve-captions-editor-modal #close-button button, ytve-captions-editor-modal #close-button")
          ?.click()
      )
      .catch(() => {});
    await sleep(700);
    return { status: "failed", note: `Subtitle upload error: ${String(err?.message || err).slice(0, 160)}` };
  }
}

async function attachAudioInModal(page, audioPath, { force = false } = {}) {
  const audState = await page.evaluate(() => {
    const btn = document.querySelector("#language-details-text-button-audio");
    const dlgTxt = document.querySelector("ytgn-language-dialog")?.innerText || "";
    return {
      present: Boolean(btn && btn.offsetParent !== null),
      text: (btn?.innerText || "").trim(),
      alreadyProcessingOrPublished: /processing|audio track published/i.test(dlgTxt),
    };
  });

  if (!audState.present) {
    if (audState.alreadyProcessingOrPublished) {
      return { status: "done", note: "Audio already processing/published in Studio" };
    }
    return { status: "unavailable", note: "Audio upload control not available in modal" };
  }
  if (!force && audState.text && !/^add$/i.test(audState.text)) {
    return { status: "done", note: `Audio already present (${audState.text})` };
  }

  try {
    await page.evaluate(() =>
      (
        document.querySelector("#language-details-text-button-audio button") ||
        document.querySelector("#language-details-text-button-audio")
      )?.click()
    );
    await sleep(1300);

    const selFileBtn = page.locator("ytgn-audio-upload-dialog #upload-button button").first();
    await selFileBtn.waitFor({ state: "visible", timeout: 12000 });
    const [fc] = await Promise.all([
      page.waitForEvent("filechooser", { timeout: 10000 }),
      selFileBtn.click({ force: true }),
    ]);
    await fc.setFiles(audioPath);

    // Wait until file attaches and enables `ytgn-audio-upload-dialog #publish-button` (~1.5s)
    const deadline = Date.now() + 25000;
    let published = false;
    while (Date.now() < deadline) {
      await sleep(700);
      const st = await page.evaluate(() => {
        const dlg = document.querySelector("ytgn-audio-upload-dialog");
        const yBtn = dlg?.querySelector("ytcp-button#publish-button");
        const iBtn = dlg?.querySelector("ytcp-button#publish-button button") || yBtn;
        if (!dlg || !iBtn || iBtn.offsetParent === null) return { closed: true };
        const disabled =
          Boolean(iBtn.disabled) ||
          yBtn?.hasAttribute("disabled") ||
          yBtn?.getAttribute("aria-disabled") === "true" ||
          iBtn.getAttribute("aria-disabled") === "true" ||
          String(iBtn.className || "").includes("--disabled");
        return { closed: false, disabled };
      });
      if (st.closed) {
        published = true;
        break;
      }
      if (!st.disabled) {
        await page.evaluate(() => {
          const btn =
            document.querySelector("ytgn-audio-upload-dialog ytcp-button#publish-button button") ||
            document.querySelector("ytgn-audio-upload-dialog ytcp-button#publish-button");
          btn?.click();
        });
        published = true;
        break;
      }
    }

    if (!published) {
      await page
        .evaluate(() => document.querySelector("ytgn-audio-upload-dialog #cancel-button button")?.click())
        .catch(() => {});
      return { status: "failed", note: "Timed out waiting for Audio Publish button to enable" };
    }

    // Wait for `ytgn-audio-upload-dialog`'s inner modal (`#publish-button`) to close (~2-5s)
    const closeDeadline = Date.now() + 30000;
    while (Date.now() < closeDeadline) {
      const stillOpen = await page.evaluate(() => {
        const btn = document.querySelector("ytgn-audio-upload-dialog #publish-button");
        return Boolean(btn && btn.offsetParent !== null);
      });
      if (!stillOpen) break;
      await sleep(500);
    }
    await sleep(600);
    return { status: "done", note: `Published ${path.basename(audioPath)} via Studio Chrome` };
  } catch (err) {
    await page
      .evaluate(() => document.querySelector("ytgn-audio-upload-dialog #cancel-button button")?.click())
      .catch(() => {});
    await sleep(700);
    return { status: "failed", note: `Audio upload error: ${String(err?.message || err).slice(0, 160)}` };
  }
}

async function saveAndCloseLanguageModal(page) {
  const clickedUpdate = await page.evaluate(() => {
    const yBtn = document.querySelector("ytcp-button.ytgn-language-dialog-update");
    const iBtn = document.querySelector("ytcp-button.ytgn-language-dialog-update button") || yBtn;
    if (!iBtn || iBtn.offsetParent === null) return false;
    const disabled =
      Boolean(iBtn.disabled) ||
      yBtn?.hasAttribute("disabled") ||
      yBtn?.getAttribute("aria-disabled") === "true" ||
      iBtn.getAttribute("aria-disabled") === "true" ||
      String(iBtn.className || "").includes("--disabled");
    if (!disabled) {
      iBtn.click();
      return true;
    }
    return false;
  });

  if (clickedUpdate) {
    // Wait up to 75s for YouTube Studio to finish uploading the .m4a/.jpg and close `ytgn-language-dialog` naturally!
    // NEVER click Cancel while Update is actively uploading, or YouTube aborts the upload!
    const closeDeadline = Date.now() + 75000;
    while (Date.now() < closeDeadline) {
      await sleep(600);
      const stillOpen = await page.evaluate(() => {
        const cancelBtn = document.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel");
        return Boolean(cancelBtn && cancelBtn.offsetParent !== null);
      });
      if (!stillOpen) {
        await sleep(500);
        return true;
      }
    }
  }
  await closeOpenLanguageDialogs(page);
  return false;
}

async function processVideoJob(page, videoJob, { force = false } = {}) {
  const {
    project_id,
    role,
    video_id,
    channel_id,
    channel_title,
    channel_handle,
    languages = [],
    link_related_video = false,
    related_video_id = "",
  } = videoJob;

  emitProgress({
    event: "video_start",
    project_id,
    role,
    video_id,
    channel_title,
    language_count: languages.length,
    link_related_video: Boolean(link_related_video && related_video_id),
  });

  const results = [];

  if (link_related_video && related_video_id) {
    emitProgress({
      event: "item_upload",
      video_id,
      role,
      lang_code: "_video",
      item: "related_video",
    });
    const relRes = await attachRelatedVideoOnShort(page, videoJob, { force });
    results.push({
      project_id,
      role,
      video_id,
      lang_code: "_video",
      item: "related_video",
      ...relRes,
    });
  }

  if (!languages || languages.length === 0) {
    return {
      project_id,
      role,
      video_id,
      table_columns: null,
      items: results,
    };
  }

  await gotoTranslationsEnsureChannel(page, {
    videoId: video_id,
    channelId: channel_id,
    channelTitle: channel_title,
    channelHandle: channel_handle,
  });
  await closeOpenLanguageDialogs(page);

  const tableInfo = await inspectTranslationsTable(page);

  for (const langTask of languages) {
    if (langTask.is_primary) continue;
    const langCode = langTask.lang_code;
    const aliases = getAliasesForLang(langCode, langTask.studio_language);

    let wantAudio = Boolean(langTask.upload_audio && langTask.audio_path && fs.existsSync(langTask.audio_path));
    let wantSub = Boolean(langTask.upload_subtitle && langTask.srt_path && fs.existsSync(langTask.srt_path));
    let wantThumb = Boolean(langTask.upload_thumbnail && langTask.thumb_path && fs.existsSync(langTask.thumb_path));

    if (!wantAudio && !wantSub && !wantThumb) continue;

    // Immediately report unavailable columns (e.g. Thumbnail column on Shorts!)
    if (wantAudio && !tableInfo.hasAudioCol) {
      results.push({
        project_id,
        role,
        video_id,
        lang_code: langCode,
        item: "audio",
        status: "unavailable",
        note: "Audio column not enabled on this video/channel in YouTube Studio",
      });
      wantAudio = false;
    }
    if (wantSub && !tableInfo.hasSubtitlesCol) {
      results.push({
        project_id,
        role,
        video_id,
        lang_code: langCode,
        item: "subtitle",
        status: "unavailable",
        note: "Subtitles column not shown on this video",
      });
      wantSub = false;
    }
    if (wantThumb && !tableInfo.hasThumbnailCol) {
      results.push({
        project_id,
        role,
        video_id,
        lang_code: langCode,
        item: "thumbnail",
        status: "unavailable",
        note: "Localized Thumbnail column not available on Shorts / this video format",
      });
      wantThumb = false;
    }

    if (!wantAudio && !wantSub && !wantThumb) continue;

    // Fast pre-check on row cells before opening modal
    const rowPre = await inspectRowStatus(page, aliases);
    if (rowPre.exists && !force) {
      if (wantAudio && rowPre.audioDone) {
        results.push({
          project_id,
          role,
          video_id,
          lang_code: langCode,
          item: "audio",
          status: "done",
          note: `Already in Studio (${rowPre.audioTxt})`,
        });
        wantAudio = false;
      }
      if (wantSub && rowPre.subDone) {
        results.push({
          project_id,
          role,
          video_id,
          lang_code: langCode,
          item: "subtitle",
          status: "done",
          note: `Already in Studio (${rowPre.subTxt})`,
        });
        wantSub = false;
      }
      if (wantThumb && rowPre.thumbDone) {
        results.push({
          project_id,
          role,
          video_id,
          lang_code: langCode,
          item: "thumbnail",
          status: "done",
          note: "Already in Studio",
        });
        wantThumb = false;
      }
    }

    if (!wantAudio && !wantSub && !wantThumb) continue;

    // Step 1: Upload Subtitles first (since publishing captions in `ytve-captions-editor-modal` closes `ytgn-language-dialog`)
    if (wantSub) {
      const openSubRes = await ensureLanguageRowAndOpenModal(page, aliases);
      if (!openSubRes.ok) {
        results.push({ project_id, role, video_id, lang_code: langCode, item: "subtitle", status: "failed", note: openSubRes.error });
      } else {
        emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "subtitle" });
        const r = await attachSubtitleInModal(page, langTask.srt_path, { force });
        results.push({ project_id, role, video_id, lang_code: langCode, item: "subtitle", ...r });
        await closeOpenLanguageDialogs(page);
      }
    }

    // Step 2: Re-open `ytgn-language-dialog` for Thumbnail + Audio, then click Update and wait for upload to complete!
    if (wantThumb || wantAudio) {
      const openMediaRes = await ensureLanguageRowAndOpenModal(page, aliases);
      if (!openMediaRes.ok) {
        if (wantThumb) {
          results.push({ project_id, role, video_id, lang_code: langCode, item: "thumbnail", status: "failed", note: openMediaRes.error });
        }
        if (wantAudio) {
          results.push({ project_id, role, video_id, lang_code: langCode, item: "audio", status: "failed", note: openMediaRes.error });
        }
        continue;
      }

      let stagedThumb = null;
      let stagedAudio = null;

      if (wantThumb) {
        emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "thumbnail" });
        stagedThumb = await attachThumbnailInModal(page, langTask.thumb_path, { force });
      }

      if (wantAudio) {
        emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "audio" });
        stagedAudio = await attachAudioInModal(page, langTask.audio_path, { force });
      }

      const closedCleanly = await saveAndCloseLanguageModal(page);
      if (!closedCleanly) {
        await page
          .goto(`https://studio.youtube.com/video/${video_id}/translations`, {
            waitUntil: "domcontentloaded",
            timeout: 45000,
          })
          .catch(() => {});
        await sleep(3500);
      }

      if (stagedThumb) {
        results.push({ project_id, role, video_id, lang_code: langCode, item: "thumbnail", ...stagedThumb });
      }
      if (stagedAudio) {
        results.push({ project_id, role, video_id, lang_code: langCode, item: "audio", ...stagedAudio });
      }
    }
  }

  return {
    project_id,
    role,
    video_id,
    table_columns: tableInfo,
    items: results,
  };
}

function parseCliArgs(argv) {
  const out = {
    login: false,
    manifest: "",
    headless: false,
    force: false,
    port: DEFAULT_CDP_PORT,
    profileDir: DEFAULT_PROFILE_DIR,
    timeoutSec: 300,
    interactiveLoginSec: 120,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--login") out.login = true;
    else if (a === "--headless") out.headless = true;
    else if (a === "--force") out.force = true;
    else if (a === "--manifest" && argv[i + 1]) out.manifest = argv[++i];
    else if (a === "--port" && argv[i + 1]) out.port = Number(argv[++i]);
    else if (a === "--profile-dir" && argv[i + 1]) out.profileDir = argv[++i];
    else if (a === "--timeout-sec" && argv[i + 1]) out.timeoutSec = Number(argv[++i]);
    else if (a === "--interactive-login-sec" && argv[i + 1]) out.interactiveLoginSec = Number(argv[++i]);
  }
  return out;
}

async function main() {
  const opts = parseCliArgs(process.argv);
  let browserRef = null;
  try {
    const { browser, page } = await ensureExternalChrome({
      port: opts.port,
      profileDir: opts.profileDir,
      headless: opts.login ? false : opts.headless,
      forceFreshVisible: Boolean(opts.login),
    });
    browserRef = browser;

    if (opts.login) {
      const auth = await ensureSignedIntoStudio(page, {
        waitLoginSec: opts.timeoutSec,
        addAccountIfSignedIn: true,
      });
      await closeRemoteChromeViaCdp(opts.port);
      process.stdout.write(
        JSON.stringify({
          ok: auth.signedIn,
          needs_login: !auth.signedIn,
          added_account: Boolean(auth.addedAccount),
          profile_dir: opts.profileDir,
          cdp_port: opts.port,
          url: auth.currentUrl,
          message: auth.signedIn
            ? auth.addedAccount
              ? "Additional Google account signed into YouTube Studio and saved to Chrome profile!"
              : "External Chrome is signed into YouTube Studio and ready for automated dub uploads."
            : "Sign-in did not complete before timeout. Run studio-login again when ready.",
        }) + "\n"
      );
      process.exit(auth.signedIn ? 0 : 1);
    }

    if (!opts.manifest || !fs.existsSync(opts.manifest)) {
      throw new Error("Pass --login or --manifest <path-to-job.json>");
    }
    const manifest = JSON.parse(fs.readFileSync(opts.manifest, "utf-8"));
    const auth = await ensureSignedIntoStudio(page, {
      waitLoginSec: opts.headless ? 0 : opts.interactiveLoginSec,
    });
    if (!auth.signedIn) {
      await closeRemoteChromeViaCdp(opts.port, opts.profileDir);
      process.stdout.write(
        JSON.stringify({
          ok: false,
          needs_login: true,
          profile_dir: opts.profileDir,
          error:
            "External Chrome profile is not signed into YouTube Studio yet. Click 'Sign In Chrome' once.",
        }) + "\n"
      );
      process.exit(2);
    }

    const videos = Array.isArray(manifest.videos) ? manifest.videos : [];
    const videoResults = [];
    for (const vJob of videos) {
      try {
        const vr = await processVideoJob(page, vJob, { force: Boolean(opts.force || manifest.force) });
        videoResults.push(vr);
      } catch (vErr) {
        videoResults.push({
          project_id: vJob.project_id,
          role: vJob.role,
          video_id: vJob.video_id,
          error: String(vErr?.message || vErr),
          items: [],
        });
      }
    }

    await closeRemoteChromeViaCdp(opts.port, opts.profileDir);
    process.stdout.write(
      JSON.stringify({
        ok: true,
        profile_dir: opts.profileDir,
        videos: videoResults,
      }) + "\n"
    );
  } catch (err) {
    await closeRemoteChromeViaCdp(opts.port, opts.profileDir);
    process.stdout.write(
      JSON.stringify({
        ok: false,
        error: String(err?.message || err),
      }) + "\n"
    );
    process.exit(1);
  }
}

main();
