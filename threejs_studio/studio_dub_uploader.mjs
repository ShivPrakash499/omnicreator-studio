#!/usr/bin/env node
/**
 * OMNI STUDIO — External Chrome YouTube Studio Multi-Language Dub, SRT & Thumbnail Uploader
 * =========================================================================================
 * Drives a real Google Chrome instance over CDP (`playwright-core`) with a dedicated persistent
 * profile (`~/.omni-studio-chrome/chrome-profile`, port 9334) so native CDP file-chooser
 * interception attaches `.m4a` dubbed audio, `.srt` subtitles, and localized `.jpg` thumbnails
 * directly on `https://studio.youtube.com/video/<VIDEO_ID>/translations?hl=en` with ZERO
 * macOS Finder popups and ZERO YouTube Data API quota burn.
 *
 * Security & Compliance:
 *   - NEVER bypasses Google authentication, 2FA, or CAPTCHAs.
 *   - `--login` opens a visible Chrome window and waits for the user to sign in normally once.
 *   - If a run encounters an unauthenticated session, it stops cleanly and reports `needs_login: true`.
 */

import { chromium } from "playwright-core";
import { spawn } from "node:child_process";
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
  throw new Error(
    "Google Chrome executable not found. Install Google Chrome or set CHROME_PATH."
  );
}

async function isCdpAlive(port) {
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1500);
    const res = await fetch(`http://127.0.0.1:${port}/json/version`, {
      signal: ctrl.signal,
    });
    clearTimeout(timer);
    return res.ok;
  } catch {
    return false;
  }
}

async function ensureExternalChrome({ port, profileDir, headless }) {
  fs.mkdirSync(profileDir, { recursive: true });
  let spawnedNow = false;
  if (!(await isCdpAlive(port))) {
    // Remove stale SingletonLock left by any force-closed Chrome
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
    ];
    if (headless) {
      args.push("--headless=new");
    }
    args.push("about:blank");
    const proc = spawn(chromeBin, args, {
      detached: true,
      stdio: "ignore",
    });
    proc.unref();
    spawnedNow = true;

    const deadline = Date.now() + 15000;
    while (Date.now() < deadline) {
      if (await isCdpAlive(port)) break;
      await sleep(300);
    }
    if (!(await isCdpAlive(port))) {
      throw new Error(`Timed out waiting for Google Chrome CDP on port ${port}`);
    }
  }
  let browser;
  try {
    browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
  } catch (e) {
    // On macOS, Chrome stays alive after its last window closes and CDP rejects until a tab is opened
    if (!/context management is not supported/i.test(String(e))) throw e;
    await fetch(`http://127.0.0.1:${port}/json/new?https://studio.youtube.com/?hl=en`, {
      method: "PUT",
    }).catch(() => {});
    await sleep(2200);
    browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
  }
  const context = browser.contexts()[0] || (await browser.newContext());
  const pages = context.pages();
  const page = pages.length > 0 ? pages[0] : await context.newPage();
  page.setDefaultTimeout(20000);
  return { browser, context, page, spawnedNow };
}

function isGoogleLoginUrl(url) {
  const u = String(url || "").toLowerCase();
  return (
    u.includes("accounts.google.com") ||
    u.includes("/signin") ||
    u.includes("servicelogin")
  );
}

async function ensureSignedIntoStudio(page, { waitLoginSec = 0 } = {}) {
  await page.goto("https://studio.youtube.com/?hl=en", {
    waitUntil: "domcontentloaded",
    timeout: 45000,
  });
  await sleep(2500);
  if (!isGoogleLoginUrl(page.url())) {
    return { signedIn: true, currentUrl: page.url() };
  }
  if (waitLoginSec <= 0) {
    return { signedIn: false, currentUrl: page.url() };
  }
  emitProgress({
    event: "awaiting_user_login",
    message:
      "Please complete Google Sign-In in the opened Chrome window (never automated). Waiting...",
  });
  const deadline = Date.now() + waitLoginSec * 1000;
  while (Date.now() < deadline) {
    await sleep(2000);
    const cur = page.url();
    if (cur.includes("studio.youtube.com") && !isGoogleLoginUrl(cur)) {
      await sleep(2500);
      return { signedIn: true, currentUrl: page.url() };
    }
  }
  return { signedIn: false, currentUrl: page.url() };
}

async function dismissStudioPopups(page) {
  const dismissSelectors = [
    'ytcp-button#dismiss-button',
    'ytcp-button:has-text("Dismiss")',
    'ytcp-button:has-text("Got it")',
    'ytcp-button:has-text("Close")',
    'button[aria-label="Close"]',
  ];
  for (const sel of dismissSelectors) {
    try {
      const loc = page.locator(sel).first();
      if ((await loc.count()) > 0 && (await loc.isVisible({ timeout: 400 }))) {
        // Avoid closing active upload dialogs!
        const inUploadDialog = await loc.evaluate((el) =>
          Boolean(
            el.closest(
              "ytgn-audio-upload-dialog, ytve-captions-editor-upload-dialog, ytcp-uploads-dialog, ytcp-dialog[opened]"
            )
          )
        );
        if (!inUploadDialog) {
          await loc.click({ timeout: 1000 }).catch(() => {});
        }
      }
    } catch {}
  }
}

async function ensureActiveChannel(page, { channelId, channelTitle, channelHandle }) {
  if (!channelId && !channelTitle && !channelHandle) return true;
  if (channelId) {
    await page.goto(`https://studio.youtube.com/channel/${channelId}?hl=en`, {
      waitUntil: "domcontentloaded",
      timeout: 45000,
    });
    await sleep(3000);
    if (isGoogleLoginUrl(page.url())) return false;
    const hasPermError = await page.evaluate(() => {
      const txt = (document.body?.innerText || "").toLowerCase();
      return (
        txt.includes("don't have permission") ||
        txt.includes("do not have permission") ||
        txt.includes("oops, you don't have permission")
      );
    });
    if (!hasPermError && page.url().includes(`/channel/${channelId}`)) {
      await dismissStudioPopups(page);
      return true;
    }
  }

  emitProgress({
    event: "switching_channel",
    channelId,
    channelTitle,
    channelHandle,
  });

  // Open Switch Account menu (either from permission page button or top-right avatar)
  const directSwitchBtn = page
    .locator('ytcp-button:has-text("Switch account"), button:has-text("Switch account")')
    .first();
  if ((await directSwitchBtn.count()) > 0 && (await directSwitchBtn.isVisible().catch(() => false))) {
    await directSwitchBtn.click({ timeout: 5000 });
  } else {
    const avatarBtn = page
      .locator('#avatar-btn, button#avatar-btn, ytcp-button#avatar-btn, img#img[alt*="Avatar"], button[aria-label*="Account"]')
      .first();
    await avatarBtn.click({ timeout: 8000 });
    await sleep(1000);
    const switchItem = page
      .locator(
        'tp-yt-paper-item:has-text("Switch account"), ytd-compact-link-renderer:has-text("Switch account"), [role="menuitem"]:has-text("Switch account")'
      )
      .first();
    await switchItem.click({ timeout: 8000 });
  }

  await sleep(2200);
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
    await sleep(3500);
    if (channelId && !page.url().includes(`/channel/${channelId}`)) {
      await page
        .goto(`https://studio.youtube.com/channel/${channelId}?hl=en`, {
          waitUntil: "domcontentloaded",
          timeout: 35000,
        })
        .catch(() => {});
      await sleep(2000);
    }
  }
  await dismissStudioPopups(page);
  return clicked || (channelId ? page.url().includes(channelId) : true);
}

function getAliasesForLang(langCode, studioLanguage) {
  const list = [];
  if (studioLanguage) list.push(String(studioLanguage).trim());
  for (const a of LANGUAGE_ALIASES[langCode] || []) {
    if (!list.includes(a)) list.push(a);
  }
  return list;
}

/**
 * Inspects the Studio `/video/<id>/translations` table and returns column map + existing rows.
 */
async function inspectTranslationsTable(page) {
  return await page.evaluate(() => {
    const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
    // Detect column headers across both `ytgn-video-translations-section` (new Languages UI) and legacy `ytgn-video-translation-row`
    const headerTexts = [];
    const headerCandidates = Array.from(
      document.querySelectorAll(
        "th, [role='columnheader'], .table-header .cell, ytgn-video-translations-section .header-cell, ytcp-table-header .cell"
      )
    );
    for (const h of headerCandidates) {
      const t = norm(h.innerText || h.textContent);
      if (t && !headerTexts.includes(t)) headerTexts.push(t);
    }
    const bodyText = norm(document.body?.innerText || "");
    const hasAudioCol =
      headerTexts.some((h) => /^audio$/i.test(h)) ||
      /\bLanguage\s+Audio\s+Subtitles\b/i.test(bodyText);
    const hasSubtitlesCol =
      headerTexts.some((h) => /^subtitles$/i.test(h)) ||
      /\bSubtitles\b/i.test(bodyText);
    const hasThumbnailCol =
      headerTexts.some((h) => /^thumbnail$/i.test(h)) ||
      /\bThumbnail\b/i.test(bodyText);

    return {
      headerTexts,
      hasAudioCol,
      hasSubtitlesCol,
      hasThumbnailCol,
      needsDefaultLangConfirm:
        bodyText.includes("Set language") &&
        bodyText.includes("Confirm") &&
        !bodyText.includes("Add language"),
    };
  });
}

async function ensureLanguageRowPresent(page, aliases) {
  const findRowIndex = async () => {
    return await page.evaluate((aliasList) => {
      const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
      const targets = aliasList.map(norm).filter(Boolean);
      const rows = Array.from(
        document.querySelectorAll(
          "ytgn-video-translation-row, tr, [role='row']"
        )
      ).filter((r) => r.offsetParent !== null);
      for (let i = 0; i < rows.length; i++) {
        const firstCell =
          rows[i].querySelector("td, [role='cell'], [role='gridcell'], .language-cell, .cell") ||
          rows[i];
        const txt = norm(firstCell.innerText || firstCell.textContent)
          .replace(/\s*\(original.*?\)/i, "")
          .replace(/\s*video language/i, "")
          .trim();
        for (const t of targets) {
          if (txt === t || txt.startsWith(t + " ") || txt.split("\n")[0]?.trim() === t) {
            return i;
          }
        }
      }
      return -1;
    }, aliases);
  };

  let idx = await findRowIndex();
  if (idx >= 0) return true;

  const addLangBtn = page
    .locator(
      'ytcp-button:has-text("Add language"), button:has-text("Add language"), [aria-label="Add language"]'
    )
    .first();
  await addLangBtn.waitFor({ state: "visible", timeout: 15000 });
  await addLangBtn.click();
  await sleep(900);

  const picked = await page.evaluate((aliasList) => {
    const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
    const targets = aliasList.map(norm).filter(Boolean);
    const opts = Array.from(
      document.querySelectorAll(
        "tp-yt-paper-item, [role='option'], [role='menuitem'], ytcp-text-menu-item"
      )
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
    return false;
  }
  await sleep(1400);
  idx = await findRowIndex();
  return idx >= 0;
}

/**
 * Finds the target language row and resolves column index (`audio` | `subtitle` | `thumbnail`)
 * from header positions so layout variations never click the wrong column.
 */
async function getCellStateAndClickAdd(page, aliases, columnKind, { doClick = false, force = false } = {}) {
  return await page.evaluate(
    ({ aliasList, columnKind, doClick, force }) => {
      const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
      const normLow = (s) => norm(s).toLowerCase();
      const targets = aliasList.map(normLow).filter(Boolean);

      // Map column headers -> index
      const colNames = {
        audio: ["audio"],
        subtitle: ["subtitles", "captions"],
        thumbnail: ["thumbnail"],
      }[columnKind] || [columnKind];

      let colIdx = -1;
      const headerRows = Array.from(
        document.querySelectorAll("thead tr, [role='row'], .table-header, ytcp-table-header")
      ).filter((el) => el.offsetParent !== null);
      for (const hr of headerRows) {
        const hCells = Array.from(
          hr.querySelectorAll("th, [role='columnheader'], .header-cell, .cell")
        );
        if (hCells.length >= 2) {
          for (let ci = 0; ci < hCells.length; ci++) {
            const ht = normLow(hCells[ci].innerText || hCells[ci].textContent);
            if (colNames.some((cn) => ht === cn || ht.startsWith(cn))) {
              colIdx = ci;
              break;
            }
          }
          if (colIdx >= 0) break;
        }
      }

      // Find matching language row
      const allRows = Array.from(
        document.querySelectorAll("ytgn-video-translation-row, tbody tr, [role='row']")
      ).filter((r) => r.offsetParent !== null);

      let matchedRow = null;
      for (const r of allRows) {
        const cells = Array.from(
          r.querySelectorAll("td, [role='cell'], [role='gridcell'], .cell")
        );
        if (cells.length < 2) continue;
        const langTxt = normLow(cells[0].innerText || cells[0].textContent).split("\n")[0]?.trim() || "";
        if (targets.some((t) => langTxt === t || langTxt.startsWith(t + " "))) {
          matchedRow = { row: r, cells };
          break;
        }
      }
      if (!matchedRow) {
        return { foundRow: false, colIdx };
      }
      if (colIdx < 0 || colIdx >= matchedRow.cells.length) {
        return {
          foundRow: true,
          colMissing: true,
          colIdx,
          cellCount: matchedRow.cells.length,
        };
      }

      const cell = matchedRow.cells[colIdx];
      matchedRow.row.scrollIntoView({ block: "center", inline: "nearest" });
      cell.scrollIntoView({ block: "center", inline: "center" });
      matchedRow.row.dispatchEvent(new MouseEvent("mouseenter", { bubbles: true }));
      matchedRow.row.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
      cell.dispatchEvent(new MouseEvent("mouseenter", { bubbles: true }));
      cell.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));

      const cellText = norm(cell.innerText || cell.textContent);
      const cellLow = cellText.toLowerCase();
      const alreadyDone =
        !force &&
        (cellLow.includes("published") ||
          cellLow.includes("processing") ||
          cellLow.includes("uploaded") ||
          (columnKind === "thumbnail" && Boolean(cell.querySelector("img"))));

      if (alreadyDone || !doClick) {
        return {
          foundRow: true,
          colMissing: false,
          alreadyDone,
          cellText,
        };
      }

      const addBtn =
        Array.from(cell.querySelectorAll("ytcp-button, ytcp-icon-button, button, a, [role='button']")).find(
          (b) => {
            const bt = normLow(b.innerText || b.textContent || b.getAttribute("aria-label") || "");
            return (
              bt.includes("add") ||
              bt.includes("upload") ||
              (force && (bt.includes("edit") || bt.includes("change") || bt.includes("replace")))
            );
          }
        ) || cell.querySelector("ytcp-button, ytcp-icon-button, button, [role='button']");

      if (addBtn) {
        addBtn.click();
        return { foundRow: true, colMissing: false, alreadyDone: false, clickedAdd: true, cellText };
      }
      return { foundRow: true, colMissing: false, alreadyDone: false, clickedAdd: false, cellText };
    },
    { aliasList: aliases, columnKind, doClick, force }
  );
}

async function attachFileToActiveDialogOrChooser(page, filePath, clickTriggerFn) {
  // Strategy 1: Intercept filechooser if clicking trigger immediately opens file dialog
  let attached = false;
  const chooserPromise = page
    .waitForEvent("filechooser", { timeout: 4500 })
    .then(async (fc) => {
      await fc.setFiles(filePath);
      attached = true;
    })
    .catch(() => {});

  if (clickTriggerFn) {
    await clickTriggerFn();
  }
  await sleep(900);
  if (attached) {
    await chooserPromise;
    return true;
  }

  // Strategy 2: Look for visible "Select file" / "Upload file" button or `<input type="file">` inside active dialog
  const fileInputs = page.locator(
    'ytgn-audio-upload-dialog input[type="file"], ytve-captions-editor-upload-dialog input[type="file"], ytcp-dialog[opened] input[type="file"], tp-yt-paper-dialog:visible input[type="file"], input[type="file"]'
  );
  const inputCount = await fileInputs.count();
  if (inputCount > 0) {
    // Prefer the last (topmost dialog) file input
    for (let i = inputCount - 1; i >= 0; i--) {
      try {
        await fileInputs.nth(i).setInputFiles(filePath);
        return true;
      } catch {}
    }
  }

  const selectBtn = page
    .locator(
      'ytcp-button:has-text("Select file"), button:has-text("Select file"), ytcp-button:has-text("Upload file"), button:has-text("Upload file")'
    )
    .last();
  if ((await selectBtn.count()) > 0 && (await selectBtn.isVisible().catch(() => false))) {
    const [fc] = await Promise.all([
      page.waitForEvent("filechooser", { timeout: 8000 }),
      selectBtn.click(),
    ]);
    await fc.setFiles(filePath);
    return true;
  }
  return false;
}

async function clickDialogPublishOrSave(page, timeoutMs = 45000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const clicked = await page.evaluate(() => {
      const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
      const dialogs = Array.from(
        document.querySelectorAll(
          "ytgn-audio-upload-dialog, ytve-captions-editor-modal, ytcp-dialog[opened], tp-yt-paper-dialog"
        )
      ).filter((d) => d.offsetParent !== null);
      const scope = dialogs.length > 0 ? dialogs[dialogs.length - 1] : document;
      const btns = Array.from(scope.querySelectorAll("ytcp-button, button")).filter(
        (b) => b.offsetParent !== null
      );
      for (const label of ["publish", "save", "done"]) {
        const match = btns.find((b) => {
          const t = norm(b.innerText || b.textContent || b.getAttribute("aria-label"));
          const disabled =
            b.hasAttribute("disabled") ||
            b.getAttribute("aria-disabled") === "true" ||
            b.querySelector("button[disabled]") !== null;
          return !disabled && (t === label || t.startsWith(label + " "));
        });
        if (match) {
          match.click();
          return label;
        }
      }
      return "";
    });
    if (clicked) {
      await sleep(2200);
      return { ok: true, button: clicked };
    }
    await sleep(900);
  }
  return { ok: false, error: "Timed out waiting for Publish/Save button to become enabled" };
}

async function closeAnyStuckDialog(page) {
  await page.keyboard.press("Escape").catch(() => {});
  await sleep(500);
  const discardBtn = page
    .locator('ytcp-button:has-text("Discard"), button:has-text("Discard"), ytcp-button:has-text("Cancel")')
    .last();
  if ((await discardBtn.count()) > 0 && (await discardBtn.isVisible().catch(() => false))) {
    await discardBtn.click().catch(() => {});
    await sleep(500);
  }
}

async function uploadAudioForRow(page, aliases, audioPath, { force = false } = {}) {
  const pre = await getCellStateAndClickAdd(page, aliases, "audio", { doClick: false, force });
  if (!pre.foundRow) return { status: "failed", note: "Language row not found in Studio" };
  if (pre.colMissing) return { status: "unavailable", note: "Audio column not available on this video in YouTube Studio" };
  if (pre.alreadyDone) return { status: "done", note: `Already present (${pre.cellText})` };

  const attached = await attachFileToActiveDialogOrChooser(page, audioPath, async () => {
    await getCellStateAndClickAdd(page, aliases, "audio", { doClick: true, force });
  });
  if (!attached) {
    await closeAnyStuckDialog(page);
    return { status: "failed", note: "Could not attach .m4a file in Audio upload dialog" };
  }
  const pub = await clickDialogPublishOrSave(page, 60000);
  if (!pub.ok) {
    await closeAnyStuckDialog(page);
    return { status: "failed", note: pub.error };
  }
  return { status: "done", note: `Uploaded ${path.basename(audioPath)} via Studio Chrome` };
}

async function uploadSubtitleForRow(page, aliases, srtPath, { force = false } = {}) {
  const pre = await getCellStateAndClickAdd(page, aliases, "subtitle", { doClick: false, force });
  if (!pre.foundRow) return { status: "failed", note: "Language row not found in Studio" };
  if (pre.colMissing) return { status: "unavailable", note: "Subtitles column not available on this video" };
  if (pre.alreadyDone) return { status: "done", note: `Already present (${pre.cellText})` };

  const clickRes = await getCellStateAndClickAdd(page, aliases, "subtitle", { doClick: true, force });
  if (!clickRes.clickedAdd) {
    return { status: "failed", note: `Could not click Add in Subtitles cell (${clickRes.cellText || ""})` };
  }
  await sleep(1200);

  // Studio Captions dialog flow: click "Upload file" -> ("With timing" selected by default) -> "Continue" triggers filechooser
  const uploadFileOpt = page
    .locator(
      'tp-yt-paper-item:has-text("Upload file"), ytcp-button:has-text("Upload file"), button:has-text("Upload file"), [role="button"]:has-text("Upload file"), #upload-file'
    )
    .first();
  if ((await uploadFileOpt.count()) > 0 && (await uploadFileOpt.isVisible().catch(() => false))) {
    await uploadFileOpt.click();
    await sleep(700);
  }

  const continueBtn = page
    .locator('ytcp-button:has-text("Continue"), button:has-text("Continue")')
    .last();
  let attached = false;
  if ((await continueBtn.count()) > 0 && (await continueBtn.isVisible().catch(() => false))) {
    attached = await attachFileToActiveDialogOrChooser(page, srtPath, async () => {
      await continueBtn.click();
    });
  } else {
    attached = await attachFileToActiveDialogOrChooser(page, srtPath, null);
  }

  if (!attached) {
    await closeAnyStuckDialog(page);
    return { status: "failed", note: "Could not attach .srt file in Subtitles dialog" };
  }
  await sleep(1500);
  const pub = await clickDialogPublishOrSave(page, 30000);
  if (!pub.ok) {
    await closeAnyStuckDialog(page);
    return { status: "failed", note: pub.error };
  }
  return { status: "done", note: `Uploaded ${path.basename(srtPath)} via Studio Chrome` };
}

async function uploadThumbnailForRow(page, aliases, thumbPath, { force = false } = {}) {
  const pre = await getCellStateAndClickAdd(page, aliases, "thumbnail", { doClick: false, force });
  if (!pre.foundRow) return { status: "failed", note: "Language row not found in Studio" };
  if (pre.colMissing) return { status: "unavailable", note: "Localized Thumbnail column not available on this video/format" };
  if (pre.alreadyDone) return { status: "done", note: "Already present in Studio" };

  const attached = await attachFileToActiveDialogOrChooser(page, thumbPath, async () => {
    await getCellStateAndClickAdd(page, aliases, "thumbnail", { doClick: true, force });
  });
  if (!attached) {
    await closeAnyStuckDialog(page);
    return { status: "failed", note: "Could not attach localized thumbnail in Studio" };
  }
  await sleep(1800);
  // Some Studio versions auto-save row thumbnail immediately; others open a Publish/Save modal or top-right Publish button
  await clickDialogPublishOrSave(page, 6000).catch(() => {});
  return { status: "done", note: `Uploaded ${path.basename(thumbPath)} via Studio Chrome` };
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
  } = videoJob;

  emitProgress({
    event: "video_start",
    project_id,
    role,
    video_id,
    channel_title,
    language_count: languages.length,
  });

  await ensureActiveChannel(page, {
    channelId: channel_id,
    channelTitle: channel_title,
    channelHandle: channel_handle,
  });

  const translationsUrl = `https://studio.youtube.com/video/${video_id}/translations?hl=en`;
  await page.goto(translationsUrl, {
    waitUntil: "domcontentloaded",
    timeout: 45000,
  });
  await sleep(3200);
  await dismissStudioPopups(page);

  // Wait for Add language button or Translations table
  await page
    .locator(
      'ytcp-button:has-text("Add language"), button:has-text("Add language"), ytgn-video-translations-section, ytgn-video-translation-row'
    )
    .first()
    .waitFor({ state: "visible", timeout: 20000 })
    .catch(() => {});

  const tableInfo = await inspectTranslationsTable(page);
  const results = [];

  for (const langTask of languages) {
    if (langTask.is_primary) continue; // Primary language subtitles auto-generated by YouTube
    const langCode = langTask.lang_code;
    const aliases = getAliasesForLang(langCode, langTask.studio_language);

    const wantAudio = Boolean(langTask.upload_audio && langTask.audio_path && fs.existsSync(langTask.audio_path));
    const wantSub = Boolean(langTask.upload_subtitle && langTask.srt_path && fs.existsSync(langTask.srt_path));
    const wantThumb = Boolean(langTask.upload_thumbnail && langTask.thumb_path && fs.existsSync(langTask.thumb_path));

    if (!wantAudio && !wantSub && !wantThumb) continue;

    // Fast column capability short-circuit before adding unneeded rows on Shorts
    if (!tableInfo.hasAudioCol && !tableInfo.hasSubtitlesCol && !tableInfo.hasThumbnailCol) {
      for (const item of ["audio", "subtitle", "thumbnail"]) {
        if (langTask[`upload_${item}`]) {
          results.push({
            project_id,
            role,
            video_id,
            lang_code: langCode,
            item,
            status: "unavailable",
            note: "Translations table not editable on this video",
          });
        }
      }
      continue;
    }

    const rowOk = await ensureLanguageRowPresent(page, aliases);
    if (!rowOk) {
      for (const [item, want] of [
        ["audio", wantAudio],
        ["subtitle", wantSub],
        ["thumbnail", wantThumb],
      ]) {
        if (want) {
          results.push({
            project_id,
            role,
            video_id,
            lang_code: langCode,
            item,
            status: "failed",
            note: `Could not add language row (${aliases.join(" / ")})`,
          });
        }
      }
      continue;
    }

    if (wantAudio) {
      emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "audio" });
      const r = tableInfo.hasAudioCol
        ? await uploadAudioForRow(page, aliases, langTask.audio_path, { force })
        : { status: "unavailable", note: "Audio column not shown in Studio for this video/format" };
      results.push({ project_id, role, video_id, lang_code: langCode, item: "audio", ...r });
    }

    if (wantSub) {
      emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "subtitle" });
      const r = tableInfo.hasSubtitlesCol
        ? await uploadSubtitleForRow(page, aliases, langTask.srt_path, { force })
        : { status: "unavailable", note: "Subtitles column not shown in Studio for this video" };
      results.push({ project_id, role, video_id, lang_code: langCode, item: "subtitle", ...r });
    }

    if (wantThumb) {
      emitProgress({ event: "item_upload", video_id, role, lang_code: langCode, item: "thumbnail" });
      const r = tableInfo.hasThumbnailCol
        ? await uploadThumbnailForRow(page, aliases, langTask.thumb_path, { force })
        : { status: "unavailable", note: "Thumbnail column not shown in Studio for this video/format" };
      results.push({ project_id, role, video_id, lang_code: langCode, item: "thumbnail", ...r });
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
    });
    browserRef = browser;

    if (opts.login) {
      const auth = await ensureSignedIntoStudio(page, { waitLoginSec: opts.timeoutSec });
      await browser.close().catch(() => {});
      process.stdout.write(
        JSON.stringify({
          ok: auth.signedIn,
          needs_login: !auth.signedIn,
          profile_dir: opts.profileDir,
          cdp_port: opts.port,
          url: auth.currentUrl,
          message: auth.signedIn
            ? "External Chrome is signed into YouTube Studio and ready for automated dub uploads."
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
      await browser.close().catch(() => {});
      process.stdout.write(
        JSON.stringify({
          ok: false,
          needs_login: true,
          profile_dir: opts.profileDir,
          error:
            "External Chrome profile is not signed into YouTube Studio yet. Run `omni_cli.py studio-login` (or click 'Sign In Studio Chrome' in the app) once.",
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

    // Disconnect Playwright CDP client cleanly while leaving persistent Chrome profile intact
    await browser.close().catch(() => {});
    process.stdout.write(
      JSON.stringify({
        ok: true,
        profile_dir: opts.profileDir,
        videos: videoResults,
      }) + "\n"
    );
  } catch (err) {
    if (browserRef) await browserRef.close().catch(() => {});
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
