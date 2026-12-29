#!/usr/bin/env node
/**
 * OMNI STUDIO — Hardened External Chrome YouTube Studio Multi-Language Dub, SRT & Thumbnail Uploader
 * ===================================================================================================
 * Rewritten for 100% accuracy and zero wrong-language / wrong-file contamination:
 *   1. Exact canonical language matching with explicit exclusion guards (`es-ES` NEVER matches
 *      `Spanish (Latin America)`; `pt-PT` NEVER matches `Portuguese (Brazil)`).
 *   2. Hard modal-close barrier between every language & item (polls until DOM dialogs are gone).
 *   3. Mandatory active-modal language header assertion BEFORE attaching ANY `.srt`, `.jpg`, or `.m4a`.
 *   4. Isolated per-item upload + post-upload Studio table row verification:
 *        - Subtitles (`.srt`): explicitly selects "With timing", verifies parsed cues & Publish
 *          enabled, waits for captions modal close, and verifies row `td.tablecell-captions`.
 *        - Thumbnail (`.jpg`): strictly scoped to the verified open language modal, waits for preview
 *          commit + `Update`, and verifies row `td.tablecell-thumbnail` has `<img>`.
 *        - Audio (`.m4a`): uploads via `ytgn-audio-upload-dialog`, waits for Publish + modal Update,
 *          and verifies row `td.tablecell-audio` shows Published / Processing.
 *   5. Always closes Chrome CDP (`Browser.close`) and releases TCP port 9334 in `finally`.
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

/**
 * Exact canonical Studio language matcher table.
 * Every language specifies exact allowed normalized names AND explicit exclusion tokens
 * so regional variants (`es-ES` vs `es-MX`, `pt-PT` vs `pt-BR`, `en-US` vs `en-GB`) NEVER collide!
 */
const LANGUAGE_SPECS = {
  "ta-IN": { exact: ["tamil", "tamil (india)"], exclude: [] },
  "te-IN": { exact: ["telugu", "telugu (india)"], exclude: [] },
  "bn-IN": { exact: ["bangla", "bengali", "bangla (india)", "bengali (india)"], exclude: [] },
  "mr-IN": { exact: ["marathi", "marathi (india)"], exclude: [] },
  "kn-IN": { exact: ["kannada", "kannada (india)"], exclude: [] },
  "hi-IN": { exact: ["hindi", "hindi (india)"], exclude: [] },
  "en-US": {
    exact: ["english (united states)", "english"],
    exclude: ["united kingdom", "india", "canada", "australia", "ireland", "new zealand"],
  },
  "de-DE": {
    exact: ["german", "german (germany)"],
    exclude: ["austria", "switzerland"],
  },
  "fr-FR": {
    exact: ["french", "french (france)"],
    exclude: ["canada", "belgium", "switzerland"],
  },
  "es-ES": {
    exact: ["spanish (spain)", "spanish"],
    exclude: ["latin america", "mexico", "united states", "us"],
  },
  "es-MX": {
    exact: ["spanish (latin america)", "spanish (mexico)"],
    exclude: ["spain"],
  },
  "it-IT": { exact: ["italian", "italian (italy)"], exclude: [] },
  "pt-PT": {
    exact: ["portuguese (portugal)", "portuguese"],
    exclude: ["brazil"],
  },
  "pt-BR": {
    exact: ["portuguese (brazil)"],
    exclude: ["portugal"],
  },
};

function normalizeStudioLangLabel(raw) {
  const firstLine = String(raw || "")
    .split(/\r?\n/)[0]
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
  // Strip Studio's "(video language)" or "video language" suffix cleanly without touching regional parentheses like "(Brazil)"
  return firstLine
    .replace(/\s*\(video language\)\s*$/i, "")
    .replace(/\s*[-–—]\s*video language\s*$/i, "")
    .trim();
}

function getLangSpec(langCode, studioLanguage = "") {
  const base = LANGUAGE_SPECS[langCode];
  if (base) {
    const exact = [...base.exact];
    const sl = normalizeStudioLangLabel(studioLanguage);
    if (sl && !exact.includes(sl) && !base.exclude.some((ex) => sl.includes(ex))) {
      exact.push(sl);
    }
    return { exact, exclude: [...base.exclude] };
  }
  const sl = normalizeStudioLangLabel(studioLanguage || langCode);
  return { exact: sl ? [sl] : [], exclude: [] };
}

function matchesLanguageLabel(rawLabel, langCode, studioLanguage = "") {
  const norm = normalizeStudioLangLabel(rawLabel);
  if (!norm) return false;
  const spec = getLangSpec(langCode, studioLanguage);
  if (spec.exclude.some((ex) => norm.includes(ex))) return false;
  return spec.exact.includes(norm);
}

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

function discoverChromeSubProfiles(profileDir) {
  const found = new Set();
  try {
    const lsPath = path.join(profileDir, "Local State");
    if (fs.existsSync(lsPath)) {
      const ls = JSON.parse(fs.readFileSync(lsPath, "utf-8"));
      const cache = ls?.profile?.info_cache || {};
      for (const k of Object.keys(cache)) {
        if (k && fs.existsSync(path.join(profileDir, k))) found.add(k);
      }
    }
  } catch {}
  try {
    for (const ent of fs.readdirSync(profileDir, { withFileTypes: true })) {
      if (ent.isDirectory() && (ent.name === "Default" || /^Profile \d+$/.test(ent.name))) {
        found.add(ent.name);
      }
    }
  } catch {}
  if (found.size === 0) found.add("Default");
  const arr = Array.from(found);
  arr.sort((a, b) => (a === "Default" ? -1 : b === "Default" ? 1 : a.localeCompare(b)));
  return arr;
}

function channelProfileMapPath(profileDir) {
  return path.join(path.dirname(profileDir), "channel_profile_map.json");
}

function loadChannelProfileMap(profileDir) {
  try {
    const p = channelProfileMapPath(profileDir);
    if (fs.existsSync(p)) return JSON.parse(fs.readFileSync(p, "utf-8")) || {};
  } catch {}
  return {};
}

function saveChannelProfileMap(profileDir, mapObj) {
  try {
    const p = channelProfileMapPath(profileDir);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, JSON.stringify(mapObj, null, 2), "utf-8");
  } catch {}
}

async function closeRemoteChromeViaCdp(port, profileDir = "", existingBrowser = null) {
  if (existingBrowser) {
    try {
      const cdp = await existingBrowser.newBrowserCDPSession();
      await cdp.send("Browser.close").catch(() => {});
    } catch {}
    await existingBrowser.close().catch(() => {});
  } else {
    try {
      const b = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
      const cdp = await b.newBrowserCDPSession();
      await cdp.send("Browser.close").catch(() => {});
      await b.close().catch(() => {});
    } catch {}
  }
  await sleep(700);
  const myPid = String(process.pid);
  const listOtherPidsOnPort = () => {
    try {
      const out = execSync(`lsof -ti tcp:${Number(port)} 2>/dev/null || true`, { encoding: "utf-8" });
      return Array.from(
        new Set(
          out
            .split(/\s+/)
            .map((s) => s.trim())
            .filter((s) => s && /^\d+$/.test(s) && s !== myPid)
        )
      );
    } catch {
      return [];
    }
  };
  const pids15 = listOtherPidsOnPort();
  if (pids15.length > 0) {
    try {
      execSync(`kill -15 ${pids15.join(" ")} 2>/dev/null || true`);
    } catch {}
    await sleep(450);
  }
  const pids9 = listOtherPidsOnPort();
  if (pids9.length > 0) {
    try {
      execSync(`kill -9 ${pids9.join(" ")} 2>/dev/null || true`);
    } catch {}
  }
  if (profileDir) {
    for (const lockName of ["SingletonLock", "SingletonCookie", "SingletonSocket"]) {
      try {
        fs.unlinkSync(path.join(profileDir, lockName));
      } catch {}
    }
  }
}

async function ensureExternalChrome({
  port,
  profileDir,
  profileSubDir = "",
  headless,
  forceFreshVisible = false,
  forceRestart = false,
}) {
  fs.mkdirSync(profileDir, { recursive: true });
  if ((forceFreshVisible || forceRestart || !headless) && (await isCdpAlive(port))) {
    await closeRemoteChromeViaCdp(port, profileDir);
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
    if (profileSubDir) args.push(`--profile-directory=${profileSubDir}`);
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
    await page.goto(
      "https://accounts.google.com/AddSession?service=youtube&continue=https%3A%2F%2Fstudio.youtube.com%2F%3Fhl%3Den",
      { waitUntil: "domcontentloaded", timeout: 45000 }
    );
    await sleep(2000);
    emitProgress({
      event: "awaiting_user_login",
      message:
        "Visible Chrome opened on Google 'Add another account' — sign into your second channel's Gmail. Waiting up to 5 min...",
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

/**
 * Closes any open Studio modals and POLLS until every dialog is genuinely closed from visible DOM.
 * Prevents stale modals from bleeding into the next language!
 */
async function closeAllStudioModalsAndWait(page, timeoutMs = 8000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const anyOpen = await page
      .evaluate(() => {
        const isVis = (el) => {
          if (!el) return false;
          const r = el.getBoundingClientRect();
          return el.offsetParent !== null && r.width > 8 && r.height > 8;
        };
        const clicks = [
          "ytcp-confirmation-dialog ytcp-button#cancel-button button",
          "ytcp-confirmation-dialog #cancel-button",
          "ytgn-audio-upload-dialog #cancel-button button",
          "ytve-captions-editor-modal #close-button button",
          "ytve-captions-editor-modal #close-button",
          "ytcp-icon-button.ytgn-language-dialog-cancel button",
          "ytcp-icon-button.ytgn-language-dialog-cancel",
        ];
        let foundOpen = false;
        for (const sel of clicks) {
          const el = document.querySelector(sel);
          if (isVis(el)) {
            foundOpen = true;
            try {
              el.click();
            } catch {}
          }
        }
        // Check if any discard-changes confirmation appeared after clicking close
        const discardBtn = Array.from(
          document.querySelectorAll("ytcp-confirmation-dialog ytcp-button button, ytcp-dialog button")
        ).find((b) => isVis(b) && /discard|leave|close without saving/i.test((b.innerText || "").trim()));
        if (discardBtn) {
          foundOpen = true;
          try {
            discardBtn.click();
          } catch {}
        }
        return foundOpen;
      })
      .catch(() => false);

    if (!anyOpen) {
      await sleep(300);
      return true;
    }
    await sleep(450);
  }
  await page.keyboard.press("Escape").catch(() => {});
  await sleep(400);
  return false;
}

async function switchBrandAccount(page, { channelId, channelTitle, channelHandle }) {
  emitProgress({ event: "switching_channel", channelId, channelTitle, channelHandle });

  const directSwitchBtn = page
    .locator('ytcp-button:has-text("Switch account") button, button:has-text("Switch account")')
    .first();
  const avatarBtn = page.locator('button#avatar-btn, #avatar-btn, button[aria-label="Account"]').first();
  if ((await directSwitchBtn.count()) > 0 && (await directSwitchBtn.isVisible().catch(() => false))) {
    await directSwitchBtn.click({ timeout: 6000 });
  } else {
    if ((await avatarBtn.count()) === 0 || !(await avatarBtn.isVisible().catch(() => false))) {
      await page.goto("https://studio.youtube.com/?hl=en", {
        waitUntil: "domcontentloaded",
        timeout: 30000,
      });
      await sleep(2000);
      await dismissUnsupportedBrowserSplash(page);
      await avatarBtn.waitFor({ state: "visible", timeout: 20000 }).catch(() => {});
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

  await page
    .locator("ytd-account-item-renderer")
    .first()
    .waitFor({ state: "visible", timeout: 10000 })
    .catch(() => {});
  await sleep(1200);
  const handleNeedle = String(channelHandle || "").trim().toLowerCase();
  const titleNeedle = String(channelTitle || "").trim().toLowerCase();
  const titleAscii = titleNeedle.replace(/\([^)]*\)/g, "").trim();

  const clicked = await page.evaluate(
    ({ handleNeedle, titleNeedle, titleAscii }) => {
      const items = Array.from(document.querySelectorAll("ytd-account-item-renderer"));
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
  } else {
    await page.keyboard.press("Escape").catch(() => {});
  }
  return clicked;
}

async function ensureChannelContextOnUrl(page, targetUrl, { videoId, channelId, channelTitle, channelHandle }) {
  if (channelId && page.url().startsWith("https://studio.youtube.com/") && !isGoogleLoginUrl(page.url())) {
    const preCid = await page
      .evaluate(() => String(window.ytcfg?.data_?.CHANNEL_ID || window.ytcfg?.get?.("CHANNEL_ID") || "").trim())
      .catch(() => "");
    if (preCid && preCid !== String(channelId).trim()) {
      const preSwitched = await switchBrandAccount(page, { channelId, channelTitle, channelHandle });
      if (!preSwitched) {
        const err = new Error(
          `Channel '${channelTitle || channelHandle || channelId}' not found in current Chrome profile Switch Account menu`
        );
        err.code = "CHANNEL_NOT_IN_PROFILE";
        throw err;
      }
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
    const switched = await switchBrandAccount(page, { channelId, channelTitle, channelHandle });
    if (!switched) {
      const err = new Error(
        `Channel '${channelTitle || channelHandle || channelId}' not found in current Chrome profile Switch Account menu`
      );
      err.code = "CHANNEL_NOT_IN_PROFILE";
      throw err;
    }
    await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 35000 });
    await sleep(2800);
    await dismissUnsupportedBrowserSplash(page);
  }

  // Final guard: verify we actually landed on the target video URL
  if (videoId && !page.url().includes(`/video/${videoId}`)) {
    throw new Error(`Failed to open Studio page for video ${videoId} (landed on ${page.url()})`);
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
    .locator("ytcp-table-header .tablecell-captions, td.tablecell-captions, ytgn-video-translation-row")
    .first()
    .waitFor({ state: "visible", timeout: 25000 })
    .catch(() => {});
  await sleep(1500);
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
  await page
    .locator("ytcp-video-pick-dialog ytcp-entity-card")
    .first()
    .waitFor({ state: "visible", timeout: 5000 })
    .catch(() => {});

  const findTargetCardIdx = async (vid, fallbackTitle) => {
    return await page.evaluate(
      ({ wantedVid, wantedTitle }) => {
        const cards = Array.from(document.querySelectorAll("ytcp-video-pick-dialog ytcp-entity-card"));
        const byId = cards.findIndex((c) => (c.innerHTML || "").includes(`/vi/${wantedVid}/`));
        if (byId >= 0) return byId;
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

async function inspectRowStatus(page, langCode, studioLanguage) {
  const spec = getLangSpec(langCode, studioLanguage);
  return await page.evaluate(({ exact, exclude }) => {
    const norm = (s) =>
      String(s || "")
        .split(/\r?\n/)[0]
        .replace(/\s+/g, " ")
        .trim()
        .toLowerCase()
        .replace(/\s*\(video language\)\s*$/i, "")
        .replace(/\s*[-–—]\s*video language\s*$/i, "")
        .trim();

    const rows = Array.from(document.querySelectorAll("ytgn-video-translation-row")).filter(
      (r) => r.offsetParent !== null
    );
    for (let idx = 0; idx < rows.length; idx++) {
      const r = rows[idx];
      const langCell = r.querySelector("button.language-display-name, td.tablecell-language");
      const rawName = (langCell?.innerText || "").split("\n")[0]?.trim() || "";
      const normName = norm(rawName);
      if (!normName) continue;
      if (exclude.some((ex) => normName.includes(ex))) continue;
      if (!exact.includes(normName)) continue;

      const audioTxt = String(r.querySelector("td.tablecell-audio")?.innerText || "").replace(/\s+/g, " ").trim();
      const subTxt = String(r.querySelector("td.tablecell-captions")?.innerText || "").replace(/\s+/g, " ").trim();
      const thumbTd = r.querySelector("td.tablecell-thumbnail");
      const thumbTxt = String(thumbTd?.innerText || "").replace(/\s+/g, " ").trim();
      const thumbImg = thumbTd?.querySelector("img");
      const hasThumbImg = Boolean(thumbImg && thumbImg.getAttribute("src"));
      return {
        exists: true,
        rowIndex: idx,
        matchedName: rawName,
        audioTxt,
        subTxt,
        thumbTxt,
        audioDone: Boolean(audioTxt && audioTxt !== "–" && audioTxt !== "-" && /published|processing|%/i.test(audioTxt)),
        subDone: Boolean(subTxt && subTxt !== "–" && subTxt !== "-" && /published|draft/i.test(subTxt)),
        thumbDone: Boolean(hasThumbImg || (thumbTxt && thumbTxt !== "–" && thumbTxt !== "-" && /published/i.test(thumbTxt))),
      };
    }
    return { exists: false };
  }, spec);
}

/**
 * Reads the currently visible `ytgn-language-dialog` header/title and strictly checks whether it
 * belongs to `langCode` using exact match + exclusion guards.
 */
async function readOpenLanguageDialogHeader(page) {
  return await page.evaluate(() => {
    const isVis = (el) => {
      if (!el) return false;
      const r = el.getBoundingClientRect();
      return el.offsetParent !== null && r.width > 8 && r.height > 8;
    };
    const dlgs = Array.from(document.querySelectorAll("ytgn-language-dialog")).filter((d) => {
      const cancelBtn = d.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel");
      return isVis(cancelBtn) || isVis(d);
    });
    const dlg = dlgs[dlgs.length - 1];
    if (!dlg) return { open: false, header: "" };

    const candidates = [
      dlg.querySelector("#dialog-title"),
      dlg.querySelector(".dialog-title"),
      dlg.querySelector(".header-title"),
      dlg.querySelector("h1"),
      dlg.querySelector("h2"),
      dlg.querySelector("h3"),
    ];
    for (const el of candidates) {
      if (el && isVis(el)) {
        const t = (el.innerText || "").trim();
        if (t) return { open: true, header: t.split(/\r?\n/)[0].trim() };
      }
    }
    const firstLine = (dlg.innerText || "")
      .split(/\r?\n/)
      .map((s) => s.trim())
      .find((s) => s.length >= 2 && !/^close$/i.test(s));
    return { open: true, header: firstLine || "" };
  });
}

async function openVerifiedLanguageModal(page, langCode, studioLanguage) {
  const spec = getLangSpec(langCode, studioLanguage);

  // Always start from a 100% clean closed state so stale dialogs NEVER leak across languages!
  await closeAllStudioModalsAndWait(page, 8000);

  // Wait for translation rows table to finish rendering
  for (let w = 0; w < 10; w++) {
    const cnt = await page.evaluate(
      () => Array.from(document.querySelectorAll("ytgn-video-translation-row")).filter((r) => r.offsetParent !== null).length
    );
    if (cnt > 0) break;
    await sleep(450);
  }

  let rowSt = await inspectRowStatus(page, langCode, studioLanguage);

  // Add the language row if it does not exist yet
  if (!rowSt.exists) {
    const addLangBtn = page
      .locator('ytcp-button:has-text("Add language") button, button:has-text("Add language")')
      .first();
    await addLangBtn.waitFor({ state: "visible", timeout: 15000 });
    await addLangBtn.click({ force: true });
    await sleep(1100);

    const picked = await page.evaluate(({ exact, exclude }) => {
      const norm = (s) =>
        String(s || "")
          .split(/\r?\n/)[0]
          .replace(/\s+/g, " ")
          .trim()
          .toLowerCase();
      const opts = Array.from(
        document.querySelectorAll("tp-yt-paper-item, [role='option'], [role='menuitem'], ytcp-text-menu-item")
      ).filter((el) => el.offsetParent !== null);

      // Strict exact match ONLY (respecting exclusions!) — NEVER partial-prefix match!
      for (const wanted of exact) {
        const match = opts.find((el) => {
          const t = norm(el.innerText || el.textContent);
          if (!t || exclude.some((ex) => t.includes(ex))) return false;
          return t === wanted;
        });
        if (match) {
          match.scrollIntoView({ block: "nearest" });
          match.click();
          return { ok: true, pickedText: (match.innerText || "").trim() };
        }
      }
      return { ok: false, pickedText: "" };
    }, spec);

    if (!picked.ok) {
      await page.keyboard.press("Escape").catch(() => {});
      await sleep(600);
      rowSt = await inspectRowStatus(page, langCode, studioLanguage);
      if (!rowSt.exists) {
        return {
          ok: false,
          error: `Exact language option not found in Add language menu for ${langCode} (${spec.exact.join(" / ")})`,
        };
      }
    } else {
      await sleep(1600);
    }
  }

  // Check if adding the language automatically opened its modal — if another modal opened, close it!
  let dlgCheck = await readOpenLanguageDialogHeader(page);
  if (dlgCheck.open && !matchesLanguageLabel(dlgCheck.header, langCode, studioLanguage)) {
    await closeAllStudioModalsAndWait(page, 6000);
    dlgCheck = { open: false, header: "" };
  }

  if (!dlgCheck.open) {
    const clickedRow = await page.evaluate(({ exact, exclude }) => {
      const norm = (s) =>
        String(s || "")
          .split(/\r?\n/)[0]
          .replace(/\s+/g, " ")
          .trim()
          .toLowerCase()
          .replace(/\s*\(video language\)\s*$/i, "")
          .trim();
      const rows = Array.from(document.querySelectorAll("ytgn-video-translation-row")).filter(
        (r) => r.offsetParent !== null
      );
      for (const r of rows) {
        const btn = r.querySelector("button.language-display-name");
        const txt = norm(btn?.innerText || "");
        if (!btn || !txt) continue;
        if (exclude.some((ex) => txt.includes(ex))) continue;
        if (exact.includes(txt)) {
          r.scrollIntoView({ block: "center" });
          btn.click();
          return true;
        }
      }
      return false;
    }, spec);

    if (!clickedRow) {
      return { ok: false, error: `Could not locate exact translation row for ${langCode} (${spec.exact[0]})` };
    }

    // Poll up to 8s for the modal to open AND display the matching language header
    const openDeadline = Date.now() + 8000;
    while (Date.now() < openDeadline) {
      await sleep(350);
      dlgCheck = await readOpenLanguageDialogHeader(page);
      if (dlgCheck.open && dlgCheck.header) break;
    }
  }

  // HARD LANGUAGE OWNERSHIP ASSERTION: NEVER upload if header does NOT strictly match `langCode`!
  if (!dlgCheck.open || !matchesLanguageLabel(dlgCheck.header, langCode, studioLanguage)) {
    const got = dlgCheck.header || "(closed/empty)";
    await closeAllStudioModalsAndWait(page, 6000);
    return {
      ok: false,
      error: `Refused upload due to modal language mismatch: expected ${langCode} (${spec.exact.join(" / ")}), got '${got}'`,
    };
  }

  return { ok: true, header: dlgCheck.header };
}

async function saveAndCloseVerifiedLanguageModal(page) {
  let clickedUpdate = false;
  const enableDeadline = Date.now() + 14000;
  while (Date.now() < enableDeadline) {
    clickedUpdate = await page.evaluate(() => {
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
    if (clickedUpdate) break;
    await sleep(450);
  }

  if (clickedUpdate) {
    const closeDeadline = Date.now() + 75000;
    while (Date.now() < closeDeadline) {
      await sleep(500);
      const state = await page.evaluate(() => {
        const confirmBtn =
          document.querySelector("ytcp-confirmation-dialog ytcp-button#confirm-button button") ||
          document.querySelector("ytcp-confirmation-dialog #confirm-button");
        if (confirmBtn && confirmBtn.offsetParent !== null) {
          confirmBtn.click();
          return { stillOpen: true, clickedConfirm: true };
        }
        const cancelBtn = document.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel");
        return {
          stillOpen: Boolean(cancelBtn && cancelBtn.offsetParent !== null),
          clickedConfirm: false,
        };
      });
      if (!state.stillOpen) {
        await sleep(600);
        return true;
      }
    }
  }
  await closeAllStudioModalsAndWait(page, 6000);
  return false;
}

/**
 * Isolated, strictly verified `.srt` subtitle uploader:
 *  - Verifies active language modal matches `langCode`.
 *  - Explicitly selects "With timing" before choosing `.srt`.
 *  - Verifies captions actually populated & Publish button enabled.
 *  - Waits for captions editor to close AND verifies the translations table row reflects Published!
 */
async function uploadSubtitleVerified(page, langCode, studioLanguage, srtPath, { force = false } = {}) {
  const openRes = await openVerifiedLanguageModal(page, langCode, studioLanguage);
  if (!openRes.ok) {
    return { status: "failed", note: openRes.error };
  }

  const subState = await page.evaluate(() => {
    const isVis = (el) => Boolean(el && el.offsetParent !== null);
    const addBtn = document.querySelector("#language-details-text-button-subtitles");
    const moreBtn = document.querySelector("#language-details-more-options-button-subtitles");
    return {
      hasAdd: isVis(addBtn),
      addText: (addBtn?.innerText || "").trim(),
      hasExisting: isVis(moreBtn),
    };
  });

  if (subState.hasExisting && !force) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "done", note: "Subtitles already published in Studio" };
  }

  if (!subState.hasAdd && !subState.hasExisting) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "failed", note: "Subtitle Add control not visible in verified language modal" };
  }

  try {
    if (subState.hasExisting && force && !subState.hasAdd) {
      // Open existing subtitle options -> Delete or Edit cleanly
      await page.evaluate(() => {
        const m =
          document.querySelector("#language-details-more-options-button-subtitles button") ||
          document.querySelector("#language-details-more-options-button-subtitles");
        m?.click();
      });
      await sleep(700);
      const delOpt = page
        .locator('tp-yt-paper-item:has-text("Delete"), [role="menuitem"]:has-text("Delete")')
        .first();
      if ((await delOpt.count()) > 0 && (await delOpt.isVisible().catch(() => false))) {
        await delOpt.click({ timeout: 5000 });
        await sleep(800);
        const confDel = page
          .locator('ytcp-confirmation-dialog ytcp-button#confirm-button button, ytcp-confirmation-dialog #confirm-button')
          .first();
        if ((await confDel.count()) > 0 && (await confDel.isVisible().catch(() => false))) {
          await confDel.click({ timeout: 5000 });
          await sleep(1600);
        }
      }
    }

    const addVisNow = await page
      .locator("#language-details-text-button-subtitles")
      .first()
      .isVisible()
      .catch(() => false);
    if (!addVisNow) {
      await closeAllStudioModalsAndWait(page, 6000);
      return { status: "failed", note: "Subtitle Add button unavailable after force-delete check" };
    }

    await page.evaluate(() =>
      (
        document.querySelector("#language-details-text-button-subtitles button") ||
        document.querySelector("#language-details-text-button-subtitles")
      )?.click()
    );

    const chooseUploadBtn = page.locator("ytve-captions-editor-modal button#choose-upload-file").first();
    await chooseUploadBtn.waitFor({ state: "visible", timeout: 15000 });
    await chooseUploadBtn.click({ force: true });
    await sleep(900);

    // Explicitly select "With timing" radio option (NEVER assume default!)
    const withTimingRadio = page
      .locator(
        'tp-yt-paper-radio-button:has-text("With timing"), [role="radio"]:has-text("With timing"), label:has-text("With timing")'
      )
      .first();
    if ((await withTimingRadio.count()) > 0 && (await withTimingRadio.isVisible().catch(() => false))) {
      await withTimingRadio.click({ force: true }).catch(() => {});
      await sleep(350);
    }

    // Scope Continue button to the active upload-type dialog!
    const contBtn = page
      .locator(
        'ytve-captions-upload-dialog ytcp-button:has-text("Continue") button, ytcp-dialog:has-text("With timing") ytcp-button:has-text("Continue") button, ytcp-button:has-text("Continue") button'
      )
      .last();
    await contBtn.waitFor({ state: "visible", timeout: 10000 });

    const [fc] = await Promise.all([
      page.waitForEvent("filechooser", { timeout: 10000 }),
      contBtn.click({ force: true }),
    ]);
    await fc.setFiles(srtPath);

    // WAIT & VERIFY captions loaded and Publish button enabled (up to 20s)
    const pubDeadline = Date.now() + 20000;
    let readyToPublish = false;
    let studioRejectErr = "";
    while (Date.now() < pubDeadline) {
      await sleep(600);
      const st = await page.evaluate(() => {
        const modal = document.querySelector("ytve-captions-editor-modal");
        if (!modal || modal.offsetParent === null) return { open: false };
        const txt = (modal.innerText || "").toLowerCase();
        if (txt.includes("invalid file") || txt.includes("couldn't upload") || txt.includes("failed to upload")) {
          return { open: true, err: "YouTube Studio reported invalid/failed SRT upload" };
        }
        const cueAreas = Array.from(modal.querySelectorAll("textarea")).filter(
          (ta) => (ta.value || "").trim().length > 0
        );
        const yPub = modal.querySelector("ytcp-button#publish-button");
        const iPub = modal.querySelector("ytcp-button#publish-button button") || yPub;
        const pubDisabled =
          !iPub ||
          Boolean(iPub.disabled) ||
          yPub?.hasAttribute("disabled") ||
          yPub?.getAttribute("aria-disabled") === "true" ||
          iPub.getAttribute("aria-disabled") === "true" ||
          String(iPub.className || "").includes("--disabled");
        return { open: true, err: "", cueCount: cueAreas.length, pubEnabled: !pubDisabled };
      });
      if (!st.open) break;
      if (st.err) {
        studioRejectErr = st.err;
        break;
      }
      if (st.pubEnabled && st.cueCount > 0) {
        readyToPublish = true;
        break;
      }
    }

    if (studioRejectErr) {
      await closeAllStudioModalsAndWait(page, 6000);
      return { status: "failed", note: studioRejectErr };
    }
    if (!readyToPublish) {
      await closeAllStudioModalsAndWait(page, 6000);
      return { status: "failed", note: `SRT cues did not load or Publish never enabled for ${path.basename(srtPath)}` };
    }

    const pubBtn = page.locator("ytve-captions-editor-modal ytcp-button#publish-button button").first();
    await pubBtn.click({ force: true });

    // Wait up to 25s for `ytve-captions-editor-modal` to close after publish
    const closeDeadline = Date.now() + 25000;
    while (Date.now() < closeDeadline) {
      const stillOpen = await page.evaluate(() => {
        const m = document.querySelector("ytve-captions-editor-modal");
        return Boolean(m && m.offsetParent !== null);
      });
      if (!stillOpen) break;
      await sleep(500);
    }
    await closeAllStudioModalsAndWait(page, 6000);
    await sleep(1000);

    // POST-UPLOAD TABLE VERIFICATION
    const rowAfter = await inspectRowStatus(page, langCode, studioLanguage);
    if (rowAfter.exists && rowAfter.subDone) {
      return { status: "done", note: `Verified published ${path.basename(srtPath)} (${rowAfter.subTxt})` };
    }
    return {
      status: "failed",
      note: `Published ${path.basename(srtPath)} clicked, but Studio table row for ${langCode} still shows '${rowAfter.subTxt || "empty"}'`,
    };
  } catch (err) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "failed", note: `Subtitle upload error: ${String(err?.message || err).slice(0, 180)}` };
  }
}

/**
 * Isolated, strictly verified localized thumbnail uploader:
 *  - Verifies active language modal matches `langCode`.
 *  - Triggers file upload scoped STRICTLY inside the verified visible `ytgn-language-dialog`.
 *  - Waits for preview/Update enable, commits Update, and verifies row `td.tablecell-thumbnail`!
 */
async function uploadThumbnailVerified(page, langCode, studioLanguage, thumbPath, { force = false } = {}) {
  const openRes = await openVerifiedLanguageModal(page, langCode, studioLanguage);
  if (!openRes.ok) {
    return { status: "failed", note: openRes.error };
  }

  const preState = await page.evaluate(() => {
    const isVis = (el) => Boolean(el && el.offsetParent !== null);
    const dlg = Array.from(document.querySelectorAll("ytgn-language-dialog")).find((d) =>
      isVis(d.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel"))
    );
    if (!dlg) return { dlgFound: false };
    const btn = dlg.querySelector("#language-details-text-button-localized-thumbnail");
    const fileIn = dlg.querySelector("input#file-loader");
    const img = dlg.querySelector("img.thumbnail, .localized-thumbnail img, ytcp-still-cell img, img");
    return {
      dlgFound: true,
      hasBtn: isVis(btn),
      btnText: (btn?.innerText || "").trim(),
      hasFileInput: Boolean(fileIn),
      prevImgSrc: img?.getAttribute("src") || "",
    };
  });

  if (!preState.dlgFound) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "failed", note: "Verified language dialog disappeared before thumbnail upload" };
  }
  if (!preState.hasBtn && !preState.hasFileInput) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "unavailable", note: "Localized Thumbnail control not shown in modal" };
  }
  if (!force && /delete|change|replace/i.test(preState.btnText)) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "done", note: "Thumbnail already attached in Studio" };
  }

  try {
    // Prefer clicking the visible button via native filechooser so Polymer fires all internal change handlers;
    // fall back to scoped visible dialog's `input#file-loader` only if needed.
    let attached = false;
    if (preState.hasBtn) {
      try {
        const [fc] = await Promise.all([
          page.waitForEvent("filechooser", { timeout: 6000 }),
          page.evaluate(() => {
            const isVis = (el) => Boolean(el && el.offsetParent !== null);
            const dlg = Array.from(document.querySelectorAll("ytgn-language-dialog")).find((d) =>
              isVis(d.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel"))
            );
            const b =
              dlg?.querySelector("#language-details-text-button-localized-thumbnail button") ||
              dlg?.querySelector("#language-details-text-button-localized-thumbnail");
            b?.click();
          }),
        ]);
        await fc.setFiles(thumbPath);
        attached = true;
      } catch {
        attached = false;
      }
    }
    if (!attached && preState.hasFileInput) {
      await page.locator("ytgn-language-dialog input#file-loader").last().setInputFiles(thumbPath);
      attached = true;
    }
    if (!attached) {
      await closeAllStudioModalsAndWait(page, 6000);
      return { status: "failed", note: "Could not trigger thumbnail file chooser inside language modal" };
    }

    // Wait up to 12s for thumbnail preview change or Update button enabling
    const waitDeadline = Date.now() + 12000;
    let previewReady = false;
    while (Date.now() < waitDeadline) {
      await sleep(500);
      const st = await page.evaluate((prevSrc) => {
        const isVis = (el) => Boolean(el && el.offsetParent !== null);
        const dlg = Array.from(document.querySelectorAll("ytgn-language-dialog")).find((d) =>
          isVis(d.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel"))
        );
        if (!dlg) return { ok: false };
        const yUpd = dlg.querySelector("ytcp-button.ytgn-language-dialog-update");
        const iUpd = dlg.querySelector("ytcp-button.ytgn-language-dialog-update button") || yUpd;
        const updEnabled =
          Boolean(iUpd && isVis(iUpd)) &&
          !iUpd.disabled &&
          !yUpd?.hasAttribute("disabled") &&
          yUpd?.getAttribute("aria-disabled") !== "true" &&
          iUpd.getAttribute("aria-disabled") !== "true" &&
          !String(iUpd.className || "").includes("--disabled");
        const img = dlg.querySelector("img.thumbnail, .localized-thumbnail img, ytcp-still-cell img, img");
        const curSrc = img?.getAttribute("src") || "";
        return { ok: Boolean(updEnabled || (curSrc && curSrc !== prevSrc)) };
      }, preState.prevImgSrc);
      if (st.ok) {
        previewReady = true;
        break;
      }
    }

    if (!previewReady) {
      await closeAllStudioModalsAndWait(page, 6000);
      return { status: "failed", note: `Thumbnail ${path.basename(thumbPath)} did not register in language modal` };
    }

    const committed = await saveAndCloseVerifiedLanguageModal(page);
    await sleep(1000);

    // POST-UPLOAD TABLE VERIFICATION
    const rowAfter = await inspectRowStatus(page, langCode, studioLanguage);
    if (committed && rowAfter.exists && rowAfter.thumbDone) {
      return { status: "done", note: `Verified attached ${path.basename(thumbPath)}` };
    }
    return {
      status: "failed",
      note: `Thumbnail Update did not commit for ${langCode} (${path.basename(thumbPath)})`,
    };
  } catch (err) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "failed", note: `Thumbnail upload error: ${String(err?.message || err).slice(0, 180)}` };
  }
}

/**
 * Isolated, strictly verified `.m4a` audio dub uploader:
 *  - Verifies active language modal matches `langCode`.
 *  - Uploads via `ytgn-audio-upload-dialog`, waits for Publish + modal Update, and verifies table row!
 */
async function uploadAudioVerified(page, langCode, studioLanguage, audioPath, { force = false } = {}) {
  const openRes = await openVerifiedLanguageModal(page, langCode, studioLanguage);
  if (!openRes.ok) {
    return { status: "failed", note: openRes.error };
  }

  const audState = await page.evaluate(() => {
    const isVis = (el) => Boolean(el && el.offsetParent !== null);
    const dlg = Array.from(document.querySelectorAll("ytgn-language-dialog")).find((d) =>
      isVis(d.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel"))
    );
    const btn = dlg?.querySelector("#language-details-text-button-audio");
    const dlgTxt = dlg?.innerText || "";
    return {
      present: isVis(btn),
      text: (btn?.innerText || "").trim(),
      alreadyProcessingOrPublished: /processing|audio track published/i.test(dlgTxt),
    };
  });

  if (!audState.present) {
    await closeAllStudioModalsAndWait(page, 6000);
    if (audState.alreadyProcessingOrPublished) {
      return { status: "done", note: "Audio already processing/published in Studio" };
    }
    return { status: "unavailable", note: "Audio upload control not available in modal" };
  }
  if (!force && audState.text && !/^add$/i.test(audState.text)) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "done", note: `Audio already present (${audState.text})` };
  }

  try {
    await page.evaluate(() => {
      const isVis = (el) => Boolean(el && el.offsetParent !== null);
      const dlg = Array.from(document.querySelectorAll("ytgn-language-dialog")).find((d) =>
        isVis(d.querySelector("ytcp-icon-button.ytgn-language-dialog-cancel"))
      );
      const b =
        dlg?.querySelector("#language-details-text-button-audio button") ||
        dlg?.querySelector("#language-details-text-button-audio");
      b?.click();
    });

    const selFileBtn = page.locator("ytgn-audio-upload-dialog #upload-button button").first();
    await selFileBtn.waitFor({ state: "visible", timeout: 14000 });
    const [fc] = await Promise.all([
      page.waitForEvent("filechooser", { timeout: 10000 }),
      selFileBtn.click({ force: true }),
    ]);
    await fc.setFiles(audioPath);

    const deadline = Date.now() + 35000;
    let published = false;
    let audRejectErr = "";
    while (Date.now() < deadline) {
      await sleep(700);
      const st = await page.evaluate(() => {
        const dlg = document.querySelector("ytgn-audio-upload-dialog");
        const yBtn = dlg?.querySelector("ytcp-button#publish-button");
        const iBtn = dlg?.querySelector("ytcp-button#publish-button button") || yBtn;
        if (!dlg || !iBtn || iBtn.offsetParent === null) return { closed: true };
        const txt = (dlg.innerText || "").toLowerCase();
        if (txt.includes("unsupported file") || txt.includes("invalid audio") || txt.includes("upload failed")) {
          return { closed: false, err: "YouTube Studio rejected audio file" };
        }
        const disabled =
          Boolean(iBtn.disabled) ||
          yBtn?.hasAttribute("disabled") ||
          yBtn?.getAttribute("aria-disabled") === "true" ||
          iBtn.getAttribute("aria-disabled") === "true" ||
          String(iBtn.className || "").includes("--disabled");
        return { closed: false, disabled, err: "" };
      });
      if (st.err) {
        audRejectErr = st.err;
        break;
      }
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

    if (audRejectErr || !published) {
      await closeAllStudioModalsAndWait(page, 6000);
      return { status: "failed", note: audRejectErr || "Timed out waiting for Audio Publish button to enable" };
    }

    const closeAudDeadline = Date.now() + 40000;
    while (Date.now() < closeAudDeadline) {
      const stillOpen = await page.evaluate(() => {
        const btn = document.querySelector("ytgn-audio-upload-dialog #publish-button");
        return Boolean(btn && btn.offsetParent !== null);
      });
      if (!stillOpen) break;
      await sleep(500);
    }

    await saveAndCloseVerifiedLanguageModal(page);
    await sleep(1000);

    // POST-UPLOAD TABLE VERIFICATION
    const rowAfter = await inspectRowStatus(page, langCode, studioLanguage);
    if (rowAfter.exists && rowAfter.audioDone) {
      return { status: "done", note: `Verified published ${path.basename(audioPath)} (${rowAfter.audioTxt})` };
    }
    return {
      status: "failed",
      note: `Audio publish finished for ${path.basename(audioPath)}, but Studio row for ${langCode} still shows '${rowAfter.audioTxt || "empty"}'`,
    };
  } catch (err) {
    await closeAllStudioModalsAndWait(page, 6000);
    return { status: "failed", note: `Audio upload error: ${String(err?.message || err).slice(0, 180)}` };
  }
}

async function processVideoJob(page, videoJob, { force = false } = {}) {
  const {
    project_id,
    role,
    is_short = false,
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
    return { project_id, role, video_id, table_columns: null, items: results };
  }

  await gotoTranslationsEnsureChannel(page, {
    videoId: video_id,
    channelId: channel_id,
    channelTitle: channel_title,
    channelHandle: channel_handle,
  });
  await closeAllStudioModalsAndWait(page, 6000);

  const tableInfo = await inspectTranslationsTable(page);

  for (const langTask of languages) {
    if (langTask.is_primary) continue;
    const langCode = langTask.lang_code;
    const studioLang = langTask.studio_language || "";

    let wantAudio = Boolean(langTask.upload_audio && langTask.audio_path && fs.existsSync(langTask.audio_path));
    let wantSub = Boolean(langTask.upload_subtitle && langTask.srt_path && fs.existsSync(langTask.srt_path));
    let wantThumb = Boolean(!is_short && langTask.upload_thumbnail && langTask.thumb_path && fs.existsSync(langTask.thumb_path));

    if (!wantAudio && !wantSub && !wantThumb) continue;

    if (wantAudio && !tableInfo.hasAudioCol) {
      results.push({
        project_id, role, video_id, lang_code: langCode, item: "audio",
        status: "unavailable",
        note: "Audio column not enabled on this video/channel in YouTube Studio",
      });
      wantAudio = false;
    }
    if (wantSub && !tableInfo.hasSubtitlesCol) {
      results.push({
        project_id, role, video_id, lang_code: langCode, item: "subtitle",
        status: "unavailable",
        note: "Subtitles column not shown on this video",
      });
      wantSub = false;
    }
    if (wantThumb && !tableInfo.hasThumbnailCol) {
      results.push({
        project_id, role, video_id, lang_code: langCode, item: "thumbnail",
        status: "unavailable",
        note: "Localized Thumbnail column not available on Shorts / this video format",
      });
      wantThumb = false;
    }

    if (!wantAudio && !wantSub && !wantThumb) continue;

    // Exact row pre-check before opening modal
    const rowPre = await inspectRowStatus(page, langCode, studioLang);
    if (rowPre.exists && !force) {
      if (wantAudio && rowPre.audioDone) {
        results.push({
          project_id, role, video_id, lang_code: langCode, item: "audio",
          status: "done", note: `Already in Studio (${rowPre.audioTxt})`,
        });
        wantAudio = false;
      }
      if (wantSub && rowPre.subDone) {
        results.push({
          project_id, role, video_id, lang_code: langCode, item: "subtitle",
          status: "done", note: `Already in Studio (${rowPre.subTxt})`,
        });
        wantSub = false;
      }
      if (wantThumb && rowPre.thumbDone) {
        results.push({
          project_id, role, video_id, lang_code: langCode, item: "thumbnail",
          status: "done", note: "Already in Studio",
        });
        wantThumb = false;
      }
    }

    if (!wantAudio && !wantSub && !wantThumb) continue;

    // Isolated Step A: Subtitles (.srt) — verified modal + verified row
    if (wantSub) {
      emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "subtitle" });
      const rSub = await uploadSubtitleVerified(page, langCode, studioLang, langTask.srt_path, { force });
      results.push({ project_id, role, video_id, lang_code: langCode, item: "subtitle", ...rSub });
    }

    // Isolated Step B: Localized Thumbnail (.jpg) — verified modal + verified row
    if (wantThumb) {
      emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "thumbnail" });
      const rThumb = await uploadThumbnailVerified(page, langCode, studioLang, langTask.thumb_path, { force });
      results.push({ project_id, role, video_id, lang_code: langCode, item: "thumbnail", ...rThumb });
    }

    // Isolated Step C: Dubbed Audio (.m4a) — verified modal + verified row
    if (wantAudio) {
      emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "audio" });
      const rAud = await uploadAudioVerified(page, langCode, studioLang, langTask.audio_path, { force });
      results.push({ project_id, role, video_id, lang_code: langCode, item: "audio", ...rAud });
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

function runSelfTest() {
  const assertions = [
    [matchesLanguageLabel("Spanish (Spain)", "es-ES", "Spanish (Spain)"), true, "es-ES matches Spanish (Spain)"],
    [matchesLanguageLabel("Spanish", "es-ES", "Spanish (Spain)"), true, "es-ES matches Spanish"],
    [matchesLanguageLabel("Spanish (Latin America)", "es-ES", "Spanish (Spain)"), false, "es-ES MUST NOT match Latin America"],
    [matchesLanguageLabel("Spanish (Mexico)", "es-ES", "Spanish (Spain)"), false, "es-ES MUST NOT match Mexico"],
    [matchesLanguageLabel("Spanish (Latin America)", "es-MX", "Spanish (Latin America)"), true, "es-MX matches Latin America"],
    [matchesLanguageLabel("Spanish (Spain)", "es-MX", "Spanish (Latin America)"), false, "es-MX MUST NOT match Spain"],
    [matchesLanguageLabel("Portuguese (Portugal)", "pt-PT", "Portuguese (Portugal)"), true, "pt-PT matches Portugal"],
    [matchesLanguageLabel("Portuguese (Brazil)", "pt-PT", "Portuguese (Portugal)"), false, "pt-PT MUST NOT match Brazil"],
    [matchesLanguageLabel("Portuguese (Brazil)", "pt-BR", "Portuguese (Brazil)"), true, "pt-BR matches Brazil"],
    [matchesLanguageLabel("Portuguese (Portugal)", "pt-BR", "Portuguese (Brazil)"), false, "pt-BR MUST NOT match Portugal"],
    [matchesLanguageLabel("Bangla", "bn-IN", "Bangla"), true, "bn-IN matches Bangla"],
    [matchesLanguageLabel("Bengali (India)", "bn-IN", "Bangla"), true, "bn-IN matches Bengali (India)"],
    [matchesLanguageLabel("Hindi (video language)", "hi-IN", "Hindi"), true, "hi-IN strips video language suffix"],
    [matchesLanguageLabel("Tamil", "te-IN", "Telugu"), false, "te-IN MUST NOT match Tamil"],
  ];
  const failures = assertions.filter(([got, exp]) => got !== exp).map(([got, exp, msg]) => `${msg}: got=${got} expected=${exp}`);
  process.stdout.write(JSON.stringify({ ok: failures.length === 0, passed: assertions.length - failures.length, total: assertions.length, failures }) + "\n");
  process.exit(failures.length === 0 ? 0 : 1);
}

function parseCliArgs(argv) {
  const out = {
    selfTest: false,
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
    if (a === "--self-test") out.selfTest = true;
    else if (a === "--login") out.login = true;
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
  if (opts.selfTest) {
    runSelfTest();
    return;
  }

  let browserRef = null;
  let pageRef = null;
  let activeSubProfile = "";
  const subProfiles = discoverChromeSubProfiles(opts.profileDir);
  const channelProfileMap = loadChannelProfileMap(opts.profileDir);

  async function openSubProfile(subProf, { forceRestart = false } = {}) {
    if (forceRestart && browserRef) {
      await closeRemoteChromeViaCdp(opts.port, opts.profileDir, browserRef);
      browserRef = null;
      pageRef = null;
    }
    const sess = await ensureExternalChrome({
      port: opts.port,
      profileDir: opts.profileDir,
      profileSubDir: subProf,
      headless: opts.login ? false : opts.headless,
      forceFreshVisible: Boolean(opts.login),
      forceRestart,
    });
    browserRef = sess.browser;
    pageRef = sess.page;
    activeSubProfile = subProf;
    return sess;
  }

  try {
    await openSubProfile(subProfiles[0] || "Default", { forceRestart: true });

    if (opts.login) {
      const auth = await ensureSignedIntoStudio(pageRef, {
        waitLoginSec: opts.timeoutSec,
        addAccountIfSignedIn: true,
      });
      await closeRemoteChromeViaCdp(opts.port, opts.profileDir, browserRef);
      browserRef = null;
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
      throw new Error("Pass --login, --self-test, or --manifest <path-to-job.json>");
    }
    const manifest = JSON.parse(fs.readFileSync(opts.manifest, "utf-8"));
    const auth = await ensureSignedIntoStudio(pageRef, {
      waitLoginSec: opts.headless ? 0 : opts.interactiveLoginSec,
    });
    if (!auth.signedIn) {
      await closeRemoteChromeViaCdp(opts.port, opts.profileDir, browserRef);
      browserRef = null;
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
      const cidKey = String(vJob.channel_id || "").trim();
      const preferredProf = (cidKey && channelProfileMap[cidKey]) || activeSubProfile || subProfiles[0] || "Default";
      const candidateProfiles = [preferredProf, ...subProfiles.filter((sp) => sp !== preferredProf)];

      let lastErr = null;
      let succeededResult = null;
      for (let pi = 0; pi < candidateProfiles.length; pi++) {
        const tryProf = candidateProfiles[pi];
        try {
          const deadPage = !pageRef || pageRef.isClosed() || !(await isCdpAlive(opts.port));
          if (deadPage || tryProf !== activeSubProfile) {
            await openSubProfile(tryProf, { forceRestart: true });
            const subAuth = await ensureSignedIntoStudio(pageRef, {
              waitLoginSec: opts.headless ? 0 : opts.interactiveLoginSec,
            });
            if (!subAuth.signedIn) {
              throw new Error(`Chrome sub-profile '${tryProf}' is not signed into YouTube Studio`);
            }
          }
          const vr = await processVideoJob(pageRef, vJob, {
            force: Boolean(opts.force || manifest.force),
          });
          succeededResult = vr;
          if (cidKey) {
            channelProfileMap[cidKey] = activeSubProfile;
            saveChannelProfileMap(opts.profileDir, channelProfileMap);
          }
          break;
        } catch (vErr) {
          lastErr = vErr;
          const errStr = String(vErr?.message || vErr);
          const isWrongProfile =
            vErr?.code === "CHANNEL_NOT_IN_PROFILE" || /not found in current Chrome profile/i.test(errStr);
          if (isWrongProfile && pi + 1 < candidateProfiles.length) {
            continue;
          }
          if (/Target page, context or browser has been closed|Session closed|WebSocket/i.test(errStr)) {
            pageRef = null;
          }
          break;
        }
      }

      if (succeededResult) {
        videoResults.push(succeededResult);
      } else {
        videoResults.push({
          project_id: vJob.project_id,
          role: vJob.role,
          video_id: vJob.video_id,
          error: String(lastErr?.message || lastErr || "Unknown Studio uploader error"),
          items: [],
        });
      }
    }

    process.stdout.write(
      JSON.stringify({
        ok: true,
        profile_dir: opts.profileDir,
        videos: videoResults,
      }) + "\n"
    );
  } catch (err) {
    process.stdout.write(
      JSON.stringify({
        ok: false,
        error: String(err?.message || err),
      }) + "\n"
    );
    process.exitCode = 1;
  } finally {
    await closeRemoteChromeViaCdp(opts.port, opts.profileDir, browserRef);
  }
}

main();
