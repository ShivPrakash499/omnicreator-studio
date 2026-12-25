/**
 * OmniCreator Studio — Batched Native-Devanagari Comic Speech Bubble Overlay Renderer
 * Uses headless Google Chrome (CoreText/HarfBuzz) so Hindi Devanagari conjuncts & matras
 * render 100% accurately inside authentic Indian graphic-novel speech bubbles with curved tails.
 *
 * Usage:
 *   node threejs_studio/render_comic_bubble.mjs /path/to/specs.json
 *
 * specs.json can be a single spec object or an array of spec objects:
 * {
 *   out_png: "/abs/path/bubble.png",
 *   width: 1920,
 *   height: 1080,
 *   speaker_label: "श्रीकृष्ण",
 *   dialogue_text: "युधिष्ठिर! तुमने फिर द्यूत सभा जैसी भारी भूल कर दी!",
 *   accent_color: "#1D4ED8",
 *   target_x: 0.72,   // normalized 0..1 character face/mouth X
 *   target_y: 0.28,   // normalized 0..1 character face/mouth Y
 *   placement: "top_left" | "top_right" | "top_center"
 * }
 */

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright-core");

function findChrome() {
  const candidates = [
    process.env.PLAYWRIGHT_CHROME_PATH || "",
    path.join(process.env.HOME || "", "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
  ];
  for (const c of candidates) {
    if (c && fs.existsSync(c)) return c;
  }
  return undefined;
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function computeTailSvg(boxRect, tx, ty, width, height) {
  // Aim toward (tx, ty) while stopping ~58px clear of the speaker's face/mouth so eyes are never poked.
  const cx = boxRect.x + boxRect.w / 2;
  const cy = boxRect.y + boxRect.h / 2;
  const rawDx = tx - cx;
  const rawDy = ty - cy;
  const rawLen = Math.hypot(rawDx, rawDy) || 1;
  const stopGap = Math.min(82, Math.max(46, rawLen * 0.20));
  const tipX = Math.max(24, Math.min(width - 24, tx - (rawDx / rawLen) * stopGap));
  const tipY = Math.max(24, Math.min(height - 24, ty - (rawDy / rawLen) * stopGap));

  // Decide which edge of the bubble faces the target
  const below = tipY > boxRect.y + boxRect.h - 10;
  const above = tipY < boxRect.y + 10;
  const rightOf = tipX > boxRect.x + boxRect.w - 10;
  const leftOf = tipX < boxRect.x + 10;

  let b1x, b1y, b2x, b2y, c1x, c1y, c2x, c2y;
  if (above && Math.abs(tipX - cx) < boxRect.w * 0.85) {
    // Top edge tail (for bottom-placed speech bubbles)
    const anchorX = Math.max(boxRect.x + 56, Math.min(boxRect.x + boxRect.w - 56, tipX * 0.55 + cx * 0.45));
    const halfBase = 24;
    b1x = anchorX - halfBase;
    b2x = anchorX + halfBase;
    b1y = boxRect.y + 6;
    b2y = boxRect.y + 6;
    c1x = anchorX - 6 + (tipX - anchorX) * 0.35;
    c1y = b1y + (tipY - b1y) * 0.55;
    c2x = anchorX + 10 + (tipX - anchorX) * 0.48;
    c2y = b2y + (tipY - b2y) * 0.45;
  } else if (below && Math.abs(tipX - cx) < boxRect.w * 0.85) {
    // Bottom edge tail
    const anchorX = Math.max(boxRect.x + 56, Math.min(boxRect.x + boxRect.w - 56, tipX * 0.55 + cx * 0.45));
    const halfBase = 24;
    b1x = anchorX - halfBase;
    b2x = anchorX + halfBase;
    b1y = boxRect.y + boxRect.h - 6;
    b2y = boxRect.y + boxRect.h - 6;
    c1x = anchorX - 6 + (tipX - anchorX) * 0.35;
    c1y = b1y + (tipY - b1y) * 0.55;
    c2x = anchorX + 10 + (tipX - anchorX) * 0.48;
    c2y = b2y + (tipY - b2y) * 0.45;
  } else if (rightOf) {
    // Right edge tail
    const anchorY = Math.max(boxRect.y + 44, Math.min(boxRect.y + boxRect.h - 40, tipY * 0.55 + cy * 0.45));
    const halfBase = 22;
    b1x = boxRect.x + boxRect.w - 6;
    b2x = boxRect.x + boxRect.w - 6;
    b1y = anchorY - halfBase;
    b2y = anchorY + halfBase;
    c1x = b1x + (tipX - b1x) * 0.52;
    c1y = anchorY - 12 + (tipY - anchorY) * 0.30;
    c2x = b2x + (tipX - b2x) * 0.46;
    c2y = anchorY + 18 + (tipY - anchorY) * 0.42;
  } else if (leftOf) {
    // Left edge tail
    const anchorY = Math.max(boxRect.y + 44, Math.min(boxRect.y + boxRect.h - 40, tipY * 0.55 + cy * 0.45));
    const halfBase = 22;
    b1x = boxRect.x + 6;
    b2x = boxRect.x + 6;
    b1y = anchorY - halfBase;
    b2y = anchorY + halfBase;
    c1x = b1x + (tipX - b1x) * 0.52;
    c1y = anchorY - 12 + (tipY - anchorY) * 0.30;
    c2x = b2x + (tipX - b2x) * 0.46;
    c2y = anchorY + 18 + (tipY - anchorY) * 0.42;
  } else {
    // Fallback bottom edge tail
    const anchorX = Math.max(boxRect.x + 56, Math.min(boxRect.x + boxRect.w - 56, tipX));
    b1x = anchorX - 24;
    b2x = anchorX + 24;
    b1y = boxRect.y + boxRect.h - 6;
    b2y = boxRect.y + boxRect.h - 6;
    c1x = anchorX;
    c1y = b1y + (tipY - b1y) * 0.5;
    c2x = anchorX + 10;
    c2y = b2y + (tipY - b2y) * 0.5;
  }

  // Slight comic curve shadow + outlined parchment wedge
  const d = `M ${b1x.toFixed(1)} ${b1y.toFixed(1)} Q ${c1x.toFixed(1)} ${c1y.toFixed(1)} ${tipX.toFixed(1)} ${tipY.toFixed(1)} Q ${c2x.toFixed(1)} ${c2y.toFixed(1)} ${b2x.toFixed(1)} ${b2y.toFixed(1)} Z`;
  const dShadow = `M ${(b1x + 7).toFixed(1)} ${(b1y + 8).toFixed(1)} Q ${(c1x + 7).toFixed(1)} ${(c1y + 8).toFixed(1)} ${(tipX + 7).toFixed(1)} ${(tipY + 8).toFixed(1)} Q ${(c2x + 7).toFixed(1)} ${(c2y + 8).toFixed(1)} ${(b2x + 7).toFixed(1)} ${(b2y + 8).toFixed(1)} Z`;
  // Tiny mask line covering the box outline seam where the tail connects
  const seam = `<line x1="${b1x.toFixed(1)}" y1="${b1y.toFixed(1)}" x2="${b2x.toFixed(1)}" y2="${b2y.toFixed(1)}" stroke="#FFF4D8" stroke-width="11" stroke-linecap="round"/>`;

  return {
    shadowSvg: `<path d="${dShadow}" fill="rgba(14,9,5,0.82)"/>`,
    tailOutlineSvg: `<path d="${d}" fill="#FFF4D8" stroke="#1A120B" stroke-width="5.5" stroke-linejoin="round"/>`,
    seamSvg: seam,
  };
}

function buildHtml(spec) {
  const width = Number(spec.width || 1920);
  const height = Number(spec.height || 1080);
  const placement = spec.placement || "top_left";
  const accent = spec.accent_color || "#D97706";
  const speaker = escapeHtml(spec.speaker_label || "");
  const text = escapeHtml(spec.dialogue_text || "");
  const maxW = Math.min(640, Math.max(400, Number(spec.max_width || 560)));

  let posStyle = "left: 64px; top: 68px;";
  if (placement === "top_right") {
    posStyle = "right: 64px; top: 68px;";
  } else if (placement === "top_center") {
    posStyle = "left: 50%; transform: translateX(-50%); top: 52px;";
  } else if (placement === "bottom_right") {
    posStyle = "right: 64px; bottom: 72px;";
  } else if (placement === "bottom_left") {
    posStyle = "left: 64px; bottom: 72px;";
  } else if (placement === "custom" && spec.box_x !== undefined && spec.box_y !== undefined) {
    posStyle = `left: ${Number(spec.box_x)}px; top: ${Number(spec.box_y)}px;`;
  }

  return `<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: ${width}px;
    height: ${height}px;
    background: transparent !important;
    overflow: hidden;
    font-family: 'Kohinoor Devanagari', 'Noto Sans Devanagari', 'Devanagari Sangam MN', sans-serif;
  }
  #tail-layer {
    position: absolute;
    inset: 0;
    width: ${width}px;
    height: ${height}px;
    pointer-events: none;
    z-index: 1;
  }
  #seam-layer {
    position: absolute;
    inset: 0;
    width: ${width}px;
    height: ${height}px;
    pointer-events: none;
    z-index: 4;
  }
  #bubble {
    position: absolute;
    ${posStyle}
    max-width: ${maxW}px;
    min-width: 280px;
    padding: 36px 34px 28px 34px;
    background: linear-gradient(180deg, #FFFDF5 0%, #FFF2D2 100%);
    border: 5px solid #1A120B;
    border-radius: 28px;
    box-shadow: 8px 9px 0 rgba(14, 9, 5, 0.85), inset 0 0 0 3px rgba(224, 161, 40, 0.55);
    z-index: 2;
  }
  #speaker-pill {
    position: absolute;
    top: -24px;
    left: 26px;
    background: ${accent};
    color: #FFFFFF;
    font-size: 26px;
    font-weight: 800;
    letter-spacing: 0.4px;
    padding: 4px 22px 2px 22px;
    border-radius: 999px;
    border: 4px solid #1A120B;
    box-shadow: 3px 4px 0 rgba(14, 9, 5, 0.78), inset 0 0 0 2px rgba(252, 211, 77, 0.72);
    line-height: 1.25;
    white-space: nowrap;
  }
  #dialogue {
    color: #1A120B;
    font-size: 36px;
    font-weight: 700;
    line-height: 1.36;
    text-align: left;
    word-break: keep-all;
    overflow-wrap: break-word;
  }
</style>
</head>
<body>
  <svg id="tail-layer" viewBox="0 0 ${width} ${height}" xmlns="http://www.w3.org/2000/svg"></svg>
  <div id="bubble">
    ${speaker ? `<div id="speaker-pill">${speaker}</div>` : ""}
    <div id="dialogue">${text}</div>
  </div>
  <svg id="seam-layer" viewBox="0 0 ${width} ${height}" xmlns="http://www.w3.org/2000/svg"></svg>
</body>
</html>`;
}

async function main() {
  const specPath = process.argv[2];
  if (!specPath || !fs.existsSync(specPath)) {
    throw new Error(`Missing spec JSON path: ${specPath}`);
  }
  const parsed = JSON.parse(fs.readFileSync(specPath, "utf-8"));
  const specs = Array.isArray(parsed) ? parsed : [parsed];

  const chromeExe = findChrome();
  const browser = await chromium.launch({
    executablePath: chromeExe,
    headless: true,
    args: ["--no-sandbox", "--disable-gpu-sandbox", "--disable-dev-shm-usage"],
  });

  const outputs = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
    for (const spec of specs) {
      const w = Number(spec.width || 1920);
      const h = Number(spec.height || 1080);
      await page.setViewportSize({ width: w, height: h });
      await page.setContent(buildHtml(spec), { waitUntil: "networkidle" });
      await page.evaluate(() => document.fonts.ready);

      const boxRect = await page.evaluate(() => {
        const el = document.getElementById("bubble");
        const r = el.getBoundingClientRect();
        return { x: r.left, y: r.top, w: r.width, h: r.height };
      });
      const tx = Number(spec.target_x ?? 0.5) * w;
      const ty = Number(spec.target_y ?? 0.35) * h;
      const tail = computeTailSvg(boxRect, tx, ty, w, h);

      await page.evaluate(
        ({ shadowSvg, tailOutlineSvg, seamSvg }) => {
          document.getElementById("tail-layer").innerHTML = shadowSvg + tailOutlineSvg;
          document.getElementById("seam-layer").innerHTML = seamSvg;
        },
        tail
      );

      const outPng = path.resolve(spec.out_png);
      fs.mkdirSync(path.dirname(outPng), { recursive: true });
      await page.screenshot({ path: outPng, omitBackground: true, type: "png" });
      outputs.push({ out_png: outPng, box: boxRect, target: { x: tx, y: ty } });
    }
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify({ ok: true, rendered: outputs }));
}

main().catch((err) => {
  console.error(JSON.stringify({ ok: false, error: String(err) }));
  process.exit(1);
});
