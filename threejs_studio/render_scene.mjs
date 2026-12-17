#!/usr/bin/env node
/**
 * Headless Chromium + Three.js WebGL Frame Streamer -> FFmpeg H.264 MP4
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    if (k.startsWith('--') && i + 1 < argv.length) {
      out[k.slice(2)] = argv[i + 1];
      i++;
    }
  }
  return out;
}

function findChromeExecutable() {
  const candidates = [
    process.env.PLAYWRIGHT_CHROME_PATH,
    path.join(process.env.HOME || '', 'Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ].filter(Boolean);
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  return null;
}

const MIME_MAP = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
};

function startStaticServer(rootDir, backdropPath = '') {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const cleanUrl = (req.url || '/').split('?')[0];
      if (cleanUrl === '/__backdrop__' && backdropPath && fs.existsSync(backdropPath)) {
        fs.readFile(backdropPath, (err, data) => {
          if (err) { res.writeHead(404); res.end('Not found'); return; }
          const ext = path.extname(backdropPath).toLowerCase();
          res.writeHead(200, { 'Content-Type': MIME_MAP[ext] || 'image/png' });
          res.end(data);
        });
        return;
      }
      const relPath = cleanUrl === '/' ? 'scene_stage.html' : cleanUrl.replace(/^\/+/, '');
      const fullPath = path.resolve(rootDir, relPath);
      if (!fullPath.startsWith(path.resolve(rootDir))) {
        res.writeHead(403); res.end('Forbidden'); return;
      }
      fs.readFile(fullPath, (err, data) => {
        if (err) {
          res.writeHead(404); res.end('Not found'); return;
        }
        const ext = path.extname(fullPath).toLowerCase();
        res.writeHead(200, { 'Content-Type': MIME_MAP[ext] || 'application/octet-stream' });
        res.end(data);
      });
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, port: addr.port });
    });
  });
}

async function launchBrowserWithWebGL(chromePath, useSwiftShader) {
  const args = [
    '--no-sandbox',
    '--disable-setuid-sandbox',
    '--disable-dev-shm-usage',
    '--enable-webgl',
    '--ignore-gpu-blocklist',
    '--use-gl=angle',
  ];
  if (useSwiftShader) {
    args.push('--use-angle=swiftshader', '--enable-unsafe-swiftshader');
  }
  return chromium.launch({
    executablePath: chromePath,
    headless: true,
    args,
  });
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const specPath = args.spec;
  const outMp4 = args.out || '';
  const previewPng = args.preview || '';
  const previewSheet = args['preview-sheet'] || '';
  const ffmpegExe = args.ffmpeg || 'ffmpeg';

  if (!specPath || (!outMp4 && !previewSheet)) {
    throw new Error('Usage: render_scene.mjs --spec <json> --out <mp4> [--preview <png>] [--preview-sheet <jpg>] [--ffmpeg <exe>]');
  }

  const rawSpec = JSON.parse(fs.readFileSync(specPath, 'utf-8'));
  const width = Number(args.width || rawSpec.width || 1280);
  const height = Number(args.height || rawSpec.height || 720);
  const fps = Number(args.fps || rawSpec.fps || 24);
  const durationSec = Math.max(1.0, Number(args.duration || rawSpec.duration_sec || 8.0));
  const totalFrames = Math.max(2, Math.round(durationSec * fps));

  rawSpec.width = width;
  rawSpec.height = height;
  rawSpec.fps = fps;
  rawSpec.duration_sec = durationSec;

  const chromePath = findChromeExecutable();
  if (!chromePath) {
    throw new Error('No Chrome/Chromium executable found for headless Three.js WebGL rendering.');
  }

  if (outMp4) fs.mkdirSync(path.dirname(path.resolve(outMp4)), { recursive: true });
  if (previewSheet) fs.mkdirSync(path.dirname(path.resolve(previewSheet)), { recursive: true });
  const backdropPath = String(rawSpec.backdrop_image_path || '').trim();
  const hasBackdropFile = Boolean(backdropPath && fs.existsSync(backdropPath));
  const { server, port } = await startStaticServer(__dirname, hasBackdropFile ? backdropPath : '');
  if (hasBackdropFile) {
    rawSpec.backdrop_url = `http://127.0.0.1:${port}/__backdrop__`;
  }

  let browser = null;
  try {
    // Try default hardware/ANGLE first, fallback to SwiftShader if Linux headless lacks GPU
    const preferSwift = process.platform === 'linux';
    try {
      browser = await launchBrowserWithWebGL(chromePath, preferSwift);
    } catch (_) {
      browser = await launchBrowserWithWebGL(chromePath, !preferSwift);
    }

    const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
    await page.goto(`http://127.0.0.1:${port}/scene_stage.html`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => typeof window.__initScene === 'function', { timeout: 15000 });
    const initMeta = await page.evaluate(async (s) => await window.__initScene(s), rawSpec);

    // Optional fast Pre-Render QA Proof Contact Sheet (<1.5s, 8–12 sampled frames across all shots!)
    if (previewSheet) {
      const sheetDataUrl = await page.evaluate(async ([tot, rate, durSec]) => {
        const bounds = typeof window.__getShotBounds === 'function' ? window.__getShotBounds() : [[0, durSec]];
        const samples = [];
        for (let si = 0; si < bounds.length; si++) {
          const [t0, t1] = bounds[si];
          const midT = (t0 + t1) * 0.5;
          samples.push({ t: Math.min(durSec - 0.04, t0 + 0.08), shot: si + 1, isCut: si > 0 });
          if (bounds.length <= 4) {
            samples.push({ t: Math.min(durSec - 0.04, midT), shot: si + 1, isCut: false });
          }
        }
        const capped = samples.slice(0, 12);
        const cols = capped.length <= 4 ? 2 : (capped.length <= 8 ? 4 : 4);
        const rows = Math.ceil(capped.length / cols);
        const srcC = document.querySelectorAll('canvas')[1] || document.querySelector('canvas');
        const tw = Math.min(480, Math.round(srcC.width * 0.5));
        const th = Math.round((tw / Math.max(1, srcC.width)) * srcC.height);
        const sheet = document.createElement('canvas');
        sheet.width = cols * tw;
        sheet.height = rows * th;
        const sctx = sheet.getContext('2d');
        sctx.fillStyle = '#090d16';
        sctx.fillRect(0, 0, sheet.width, sheet.height);
        for (let i = 0; i < capped.length; i++) {
          const sp = capped[i];
          const fIdx = Math.max(0, Math.min(tot - 1, Math.round(sp.t * rate)));
          window.__renderFrame(fIdx, tot, rate);
          const col = i % cols;
          const row = Math.floor(i / cols);
          const x = col * tw;
          const y = row * th;
          sctx.drawImage(srcC, 0, 0, srcC.width, srcC.height, x, y, tw, th);
          // Crisp red cut bar on left edge when shot changes
          if (sp.isCut) {
            sctx.fillStyle = '#ef4444';
            sctx.fillRect(x, y, 4, th);
          }
          sctx.fillStyle = 'rgba(0,0,0,0.62)';
          sctx.fillRect(x + 8, y + 6, 122, 22);
          sctx.fillStyle = '#facc15';
          sctx.font = 'bold 13px monospace';
          sctx.fillText(`S${sp.shot} t=${sp.t.toFixed(2)}s`, x + 14, y + 21);
        }
        return sheet.toDataURL('image/jpeg', 0.90);
      }, [totalFrames, fps, durationSec]);
      const sheetBuf = Buffer.from(sheetDataUrl.split(',', 2)[1], 'base64');
      fs.writeFileSync(previewSheet, sheetBuf);
    }

    if (outMp4) {
      // Emit deterministic frame-accurate SFX event manifest sidecar (.events.json)
      try {
        const sfxEvents = (initMeta && Array.isArray(initMeta.sfxEvents))
          ? initMeta.sfxEvents
          : await page.evaluate(() => (typeof window.__getSfxEvents === 'function' ? window.__getSfxEvents() : []));
        const eventsPath = outMp4.replace(/\.mp4$/i, '.events.json');
        fs.writeFileSync(
          eventsPath,
          JSON.stringify(
            {
              duration_sec: durationSec,
              fps,
              shots: Number((initMeta && initMeta.shots) || 0),
              used_motion_canvas: Boolean(initMeta && initMeta.usedMotionCanvas),
              used_custom_canvas: Boolean(initMeta && initMeta.usedCustomCanvas),
              custom_fallback_reason: String((initMeta && initMeta.customFallbackReason) || ''),
              motion_metrics: (initMeta && initMeta.motionMetrics) || null,
              sfx_events: sfxEvents,
            },
            null,
            2
          ),
          'utf-8'
        );
      } catch (_) {}

      const ff = spawn(
        ffmpegExe,
        [
          '-y',
          '-f', 'image2pipe',
          '-vcodec', 'mjpeg',
          '-framerate', String(fps),
          '-i', 'pipe:0',
          '-c:v', 'libx264',
          '-pix_fmt', 'yuv420p',
          '-preset', 'veryfast',
          '-crf', '19',
          '-movflags', '+faststart',
          outMp4,
        ],
        { stdio: ['pipe', 'ignore', 'pipe'] }
      );

      let ffStderr = '';
      ff.stderr.on('data', (chunk) => {
        ffStderr += chunk.toString();
        if (ffStderr.length > 4000) ffStderr = ffStderr.slice(-4000);
      });

      const ffDone = new Promise((resolve, reject) => {
        ff.on('error', reject);
        ff.on('close', (code) => {
          if (code === 0) resolve();
          else reject(new Error(`FFmpeg exited ${code}: ${ffStderr}`));
        });
      });

      const midFrame = Math.floor(totalFrames / 2);
      for (let f = 0; f < totalFrames; f++) {
        const dataUrl = await page.evaluate(
          ([idx, tot, rate]) => window.__renderFrame(idx, tot, rate),
          [f, totalFrames, fps]
        );
        const b64 = dataUrl.split(',', 2)[1];
        const buf = Buffer.from(b64, 'base64');
        if (previewPng && f === midFrame) {
          fs.mkdirSync(path.dirname(path.resolve(previewPng)), { recursive: true });
          await page.screenshot({ path: previewPng });
        }
        if (!ff.stdin.write(buf)) {
          await new Promise((r) => ff.stdin.once('drain', r));
        }
      }
      ff.stdin.end();
      await ffDone;
    }
  } finally {
    if (browser) await browser.close().catch(() => {});
    server.close();
  }
}

main().catch((err) => {
  console.error(err?.stack || String(err));
  process.exit(1);
});
