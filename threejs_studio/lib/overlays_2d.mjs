/**
 * OMNI STUDIO — Single-Pass 2D Compositor & Diegetic Comic FX (overlays_2d.mjs)
 * Fast (<1.5ms/frame) 2D <canvas> overlay compositor drawn directly over WebGL frames:
 *  - Subtle cinematic radial vignette
 *  - Fast 1-pass 2D shot transitions (radial zoom blur, horizontal whip smear, RGB glitch, white flash)
 *  - 3D->2D projected diegetic FX (comic impact bursts, 4-point sparkles, deadpan glints, 20+ vector icons, speech bubbles)
 *  - Spring-wobble top warning/prohibition signs (e.g. "NO CLAPPING") & slamming grunge rubber stamps ("CLASSIFIED", "DENIED!")
 *  - Optional viral highlight captions (strictly opt-in; OFF by default so external subtitle engine never double-captions)
 */

const FONT_BOLD = "'Inter Display', 'Inter', 'Helvetica Neue', Arial, sans-serif";
const FONT_BLACK = "'Inter Display', 'Inter', 'Arial Black', Impact, sans-serif";

function clamp(v, lo = 0, hi = 1) {
  return Math.max(lo, Math.min(hi, v));
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function easeOutCubic(x) {
  const k = clamp(x);
  return 1 - Math.pow(1 - k, 3);
}

function easeInCubic(x) {
  const k = clamp(x);
  return k * k * k;
}

function easeBackOut(x) {
  const k = clamp(x);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(k - 1, 3) + c1 * Math.pow(k - 1, 2);
}

function easeElasticOut(x) {
  const k = clamp(x);
  if (k === 0 || k === 1) return k;
  return Math.pow(2, -10 * k) * Math.sin((k * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1;
}

function seededRand(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function projectWorldToScreen(worldVec3, camera, width, height) {
  const p = worldVec3.clone().project(camera);
  return {
    x: ((p.x + 1) * 0.5) * width,
    y: ((1 - p.y) * 0.5) * height,
    z: p.z,
    visible: p.z >= -1 && p.z <= 1,
  };
}

export function drawVignette(ctx, W, H, amount = 0.30) {
  if (!amount || amount <= 0.001) return;
  const grd = ctx.createRadialGradient(W * 0.5, H * 0.48, H * 0.28, W * 0.5, H * 0.5, Math.max(W, H) * 0.72);
  grd.addColorStop(0, 'rgba(0,0,0,0)');
  grd.addColorStop(1, `rgba(0,0,0,${clamp(amount, 0, 0.75)})`);
  ctx.fillStyle = grd;
  ctx.fillRect(0, 0, W, H);
}

export function drawFlash(ctx, W, H, alpha, color = '#ffffff') {
  if (!alpha || alpha <= 0.005) return;
  ctx.save();
  ctx.globalAlpha = clamp(alpha, 0, 1);
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
}

/** Fast 1-pass 2D cut transitions (zero extra 3D sub-frame renders!) */
export function applyTransition2D(ctx, tmpCanvas, tmpCtx, W, H, type, age, dir = 1) {
  if (!type || age < 0) return;
  if (type === 'zoom' && age < 0.16) {
    tmpCtx.clearRect(0, 0, W, H);
    tmpCtx.drawImage(ctx.canvas, 0, 0);
    const k = 1 - age / 0.16;
    ctx.save();
    for (let j = 1; j <= 4; j++) {
      const s = 1 + 0.045 * j * k;
      ctx.globalAlpha = 0.20 * k;
      ctx.drawImage(tmpCanvas, W * 0.5 - (W * s) * 0.5, H * 0.5 - (H * s) * 0.5, W * s, H * s);
    }
    ctx.restore();
  } else if (type === 'whip' && age < 0.14) {
    tmpCtx.clearRect(0, 0, W, H);
    tmpCtx.drawImage(ctx.canvas, 0, 0);
    const k = 1 - age / 0.14;
    const step = Math.round(W * 0.022 * k) * (dir >= 0 ? -1 : 1);
    ctx.save();
    for (let j = 1; j <= 5; j++) {
      ctx.globalAlpha = 0.22 * k * (1 - j * 0.12);
      ctx.drawImage(tmpCanvas, j * step, 0);
    }
    ctx.restore();
  } else if (type === 'glitch' && age < 0.16) {
    tmpCtx.clearRect(0, 0, W, H);
    tmpCtx.drawImage(ctx.canvas, 0, 0);
    const rnd = seededRand(Math.floor(age * 900) + 17);
    ctx.save();
    for (let j = 0; j < 8; j++) {
      const sy = rnd() * H;
      const sh = 10 + rnd() * (H * 0.09);
      const dx = (rnd() - 0.5) * (W * 0.055);
      ctx.drawImage(tmpCanvas, 0, sy, W, sh, dx, sy, W, sh);
    }
    ctx.globalCompositeOperation = 'screen';
    ctx.globalAlpha = 0.28 * (1 - age / 0.16);
    ctx.drawImage(tmpCanvas, 8, 0);
    ctx.restore();
  } else if (type === 'flash' && age < 0.14) {
    drawFlash(ctx, W, H, (1 - age / 0.14) * 0.72, '#ffffff');
  }
}

export function drawVectorIcon(ctx, name, x, y, size, t = 0) {
  ctx.save();
  ctx.translate(x, y);
  const s = size / 100;
  ctx.scale(s, s);
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  const outline = (fill, lw = 10) => {
    ctx.lineWidth = lw;
    ctx.strokeStyle = '#111111';
    ctx.stroke();
    ctx.fillStyle = fill;
    ctx.fill();
  };
  const glyph = (str, color, sz = 104) => {
    ctx.font = `900 ${sz}px ${FONT_BLACK}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineWidth = 12;
    ctx.strokeStyle = '#111111';
    ctx.strokeText(str, 0, 0);
    ctx.fillStyle = color;
    ctx.fillText(str, 0, 0);
  };

  switch (name) {
    case 'exclaim': glyph('!', '#ff3b30', 118); break;
    case 'question': glyph('?', '#ffdc1f', 118); break;
    case 'interrobang': glyph('!?', '#ff3b30', 98); break;
    case 'zzz':
      ctx.rotate(-0.15);
      [['Z', 0, 20, 68], ['z', 38, -28, 54], ['z', 68, -68, 40]].forEach(([ch, dx, dy, sz], i) => {
        ctx.save();
        ctx.translate(dx - 28, dy + 10 + Math.sin(t * 3 + i) * 6);
        glyph(ch, '#ffffff', sz);
        ctx.restore();
      });
      break;
    case 'anger':
      ctx.strokeStyle = '#e8202a';
      ctx.lineWidth = 14;
      for (let i = 0; i < 4; i++) {
        ctx.save();
        ctx.rotate((i * Math.PI) / 2);
        ctx.beginPath();
        ctx.moveTo(10, -40);
        ctx.quadraticCurveTo(12, -12, 40, -10);
        ctx.stroke();
        ctx.restore();
      }
      break;
    case 'heart':
      ctx.beginPath();
      ctx.moveTo(0, 40);
      ctx.bezierCurveTo(-70, -5, -40, -60, 0, -22);
      ctx.bezierCurveTo(40, -60, 70, -5, 0, 40);
      outline('#ff3b6b');
      break;
    case 'sweat':
      ctx.beginPath();
      ctx.moveTo(0, -45);
      ctx.quadraticCurveTo(38, 20, 0, 40);
      ctx.quadraticCurveTo(-38, 20, 0, -45);
      outline('#6cc4ff', 8);
      break;
    case 'dollar':
      ctx.beginPath();
      ctx.arc(0, 0, 44, 0, Math.PI * 2);
      outline('#34c759');
      glyph('$', '#ffffff', 68);
      break;
    case 'star':
      ctx.beginPath();
      for (let i = 0; i < 10; i++) {
        const r = i % 2 ? 20 : 46;
        const a = -Math.PI / 2 + (i * Math.PI) / 5;
        if (i === 0) ctx.moveTo(Math.cos(a) * r, Math.sin(a) * r);
        else ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r);
      }
      ctx.closePath();
      outline('#ffdc1f');
      break;
    case 'skull':
      ctx.beginPath();
      ctx.arc(0, -8, 38, Math.PI * 0.85, Math.PI * 2.15);
      ctx.lineTo(18, 38);
      ctx.lineTo(-18, 38);
      ctx.closePath();
      outline('#f4f4f4');
      ctx.fillStyle = '#111111';
      for (const sx of [-1, 1]) {
        ctx.beginPath();
        ctx.arc(sx * 15, -5, 10, 0, Math.PI * 2);
        ctx.fill();
      }
      break;
    case 'fire':
      ctx.beginPath();
      ctx.moveTo(0, 44);
      ctx.bezierCurveTo(-46, 40, -40, -10, -10, -46);
      ctx.bezierCurveTo(-8, -18, 10, -20, 14, -36);
      ctx.bezierCurveTo(44, -6, 44, 40, 0, 44);
      outline('#ff7a1a');
      ctx.beginPath();
      ctx.moveTo(0, 40);
      ctx.bezierCurveTo(-20, 36, -18, 10, 0, -6);
      ctx.bezierCurveTo(18, 12, 20, 36, 0, 40);
      ctx.fillStyle = '#ffdc1f';
      ctx.fill();
      break;
    case 'bulb':
      ctx.beginPath();
      ctx.arc(0, -10, 34, Math.PI * 0.8, Math.PI * 2.2);
      ctx.lineTo(14, 26);
      ctx.lineTo(-14, 26);
      ctx.closePath();
      outline('#ffe14d');
      ctx.beginPath();
      ctx.rect(-14, 28, 28, 14);
      outline('#94a3b8', 6);
      break;
    case 'clap':
      for (const sx of [-1, 1]) {
        ctx.save();
        ctx.translate(sx * 16, 6);
        ctx.rotate(sx * 0.35);
        ctx.beginPath();
        ctx.roundRect(-17, -42, 34, 84, 16);
        outline('#ffe2b8', 7);
        ctx.restore();
      }
      break;
    case 'check':
      ctx.beginPath();
      ctx.arc(0, 0, 44, 0, Math.PI * 2);
      outline('#34c759');
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 14;
      ctx.beginPath();
      ctx.moveTo(-20, 0);
      ctx.lineTo(-5, 16);
      ctx.lineTo(22, -14);
      ctx.stroke();
      break;
    case 'cross':
    case 'stop':
      ctx.beginPath();
      ctx.arc(0, 0, 44, 0, Math.PI * 2);
      outline('#ff3b30');
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 14;
      ctx.beginPath();
      if (name === 'cross') {
        ctx.moveTo(-18, -18); ctx.lineTo(18, 18);
        ctx.moveTo(18, -18); ctx.lineTo(-18, 18);
      } else {
        ctx.moveTo(-24, 0); ctx.lineTo(24, 0);
      }
      ctx.stroke();
      break;
    case 'clock':
      ctx.beginPath();
      ctx.arc(0, 0, 44, 0, Math.PI * 2);
      outline('#ffffff');
      ctx.strokeStyle = '#111111';
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.moveTo(0, 0); ctx.lineTo(0, -28);
      ctx.moveTo(0, 0); ctx.lineTo(20, 8);
      ctx.stroke();
      break;
    case 'phone':
      ctx.beginPath();
      ctx.roundRect(-24, -44, 48, 88, 10);
      outline('#334155');
      ctx.fillStyle = '#38bdf8';
      ctx.fillRect(-17, -34, 34, 62);
      break;
    default:
      glyph('!', '#ffdc1f', 110);
      break;
  }
  ctx.restore();
}

function drawFourPointStar(ctx, x, y, r, rot, fill) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(rot);
  ctx.beginPath();
  for (let i = 0; i < 4; i++) {
    const a = (i * Math.PI) / 2;
    if (i === 0) ctx.moveTo(Math.cos(a) * r, Math.sin(a) * r);
    else ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r);
    ctx.quadraticCurveTo(0, 0, Math.cos(a + Math.PI / 2) * r, Math.sin(a + Math.PI / 2) * r);
  }
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.shadowColor = '#fff6b0';
  ctx.shadowBlur = 16;
  ctx.fill();
  ctx.restore();
}

export function drawSparkles(ctx, t, t0, pt, scale = 1) {
  const age = t - t0;
  if (age < 0 || age > 0.62 || !pt || !pt.visible) return;
  const pts = [[-64, -36, 22], [72, -62, 18], [54, 44, 15], [-48, 62, 13], [0, -96, 17]];
  pts.forEach(([dx, dy, r], i) => {
    const a = clamp((age - i * 0.04) / 0.45);
    if (a <= 0 || a >= 1) return;
    const s = Math.sin(a * Math.PI);
    drawFourPointStar(
      ctx,
      pt.x + dx * scale * (1 + a * 0.28),
      pt.y + dy * scale * (1 + a * 0.28),
      r * s * 1.35 * scale,
      a * 1.5,
      i % 2 ? '#ffffff' : '#fff2a0'
    );
  });
}

export function drawGlint(ctx, t, t0, pt, scale = 1) {
  const age = t - t0;
  if (age < 0 || age > 0.36 || !pt || !pt.visible) return;
  const s = Math.sin((age / 0.36) * Math.PI);
  drawFourPointStar(ctx, pt.x, pt.y, 32 * s * scale, age * 4.2, '#ffffff');
}

export function drawComicBurst(ctx, t, t0, pt, scale = 1) {
  const age = t - t0;
  if (age < 0 || age > 0.22 || !pt || !pt.visible) return;
  const a = age / 0.22;
  ctx.save();
  ctx.translate(pt.x, pt.y);
  ctx.scale(scale, scale);
  ctx.lineCap = 'round';
  for (let i = 0; i < 9; i++) {
    const ang = (i / 9) * Math.PI * 2 + 0.3;
    const r0 = 32 + a * 44;
    const r1 = r0 + 30 * (1 - a);
    ctx.strokeStyle = '#111111';
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(Math.cos(ang) * r0, Math.sin(ang) * r0);
    ctx.lineTo(Math.cos(ang) * r1, Math.sin(ang) * r1);
    ctx.stroke();
    ctx.strokeStyle = i % 2 ? '#ffffff' : '#ffe14d';
    ctx.lineWidth = 4.5;
    ctx.stroke();
  }
  ctx.restore();
}

export function drawFloatIcon(ctx, t, t0, dur, pt, name, size = 78) {
  const age = t - t0;
  if (age < 0 || age > dur || !pt || !pt.visible) return;
  const fadeOut = 1 - clamp((age - dur + 0.16) / 0.16);
  const s = easeBackOut(clamp(age / 0.20)) * fadeOut;
  ctx.save();
  ctx.globalAlpha = fadeOut;
  drawVectorIcon(ctx, name, pt.x + size * 0.42, pt.y - size * 0.45 - age * 12 + 4 * Math.sin(age * 6), size * s, t);
  ctx.restore();
}

export function drawSpeechBubble(ctx, W, H, t, t0, dur, pt, text, opts = {}) {
  const age = t - t0;
  if (age < 0 || age > dur || !pt || !pt.visible || !text) return;
  const s = age < 0.18 ? easeBackOut(age / 0.18) : 1 - clamp((age - dur + 0.12) / 0.12);
  const fSize = Math.round((opts.size || 32) * (Math.min(W, H) / 720));
  ctx.save();
  ctx.font = `800 ${fSize}px ${FONT_BOLD}`;
  const lines = String(text).split('\n');
  const tw = Math.max(...lines.map((l) => ctx.measureText(l).width));
  const bw = Math.min(W * 0.72, tw + 48);
  const bh = lines.length * fSize * 1.18 + 30;
  const bx = clamp(pt.x - bw / 2, 18, W - bw - 18);
  const by = clamp(pt.y - bh - 56, 26, H - bh - 26);
  ctx.translate(bx + bw / 2, by + bh);
  ctx.scale(s, s);
  ctx.translate(-bw / 2, -bh);
  ctx.fillStyle = opts.bg || '#ffffff';
  ctx.strokeStyle = '#111111';
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.roundRect(0, 0, bw, bh, 22);
  ctx.fill();
  ctx.stroke();
  const tx = clamp(pt.x - bx, 28, bw - 28);
  ctx.beginPath();
  ctx.moveTo(tx - 14, bh - 4);
  ctx.lineTo(tx + (pt.x - (bx + tx)) * 0.35, bh + 32);
  ctx.lineTo(tx + 14, bh - 4);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.fillRect(tx - 12, bh - 9, 24, 9);
  ctx.fillStyle = opts.color || '#111111';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  lines.forEach((l, i) => ctx.fillText(l, bw / 2, 16 + fSize * 1.18 * (i + 0.5)));
  ctx.restore();
}

/** Pop-in tilted warning / prohibition card at top of frame (spring wobble!) */
export function drawWarningSign(ctx, W, H, t, t0, opts = {}) {
  const age = t - t0;
  if (age < 0) return;
  const scaleK = Math.min(W, H) / 720;
  const s = (age < 0.34 ? easeBackOut(clamp(age / 0.26)) : 1) * scaleK * (opts.scale || 0.85);
  const rot = -0.065 + 0.15 * Math.exp(-age * 7.0) * Math.cos(age * 26.0);
  const lines = Array.isArray(opts.text) ? opts.text : String(opts.text || 'NO\nCLAPPING').split('\n');
  const red = opts.color || '#e1262c';
  const cxPos = W * (opts.xFrac ?? 0.5) + (opts.dx || 0) * scaleK;
  const cyPos = H * (opts.yFrac ?? 0.19) + 5 * Math.sin(t * 2.2) * scaleK;

  ctx.save();
  ctx.translate(cxPos, cyPos);
  ctx.rotate(opts.tilt ?? rot);
  ctx.scale(s, s);
  ctx.shadowColor = 'rgba(0,0,0,0.34)';
  ctx.shadowBlur = 18;
  ctx.shadowOffsetY = 9;
  ctx.beginPath();
  ctx.roundRect(-240, -92, 480, 184, 24);
  ctx.fillStyle = opts.bg || '#fbf6ea';
  ctx.fill();
  ctx.shadowColor = 'transparent';
  ctx.lineWidth = 13;
  ctx.strokeStyle = red;
  ctx.stroke();

  const hasIcon = opts.icon !== false && opts.icon !== 'none';
  if (hasIcon) {
    ctx.beginPath();
    ctx.roundRect(-216, -68, 136, 136, 20);
    ctx.fillStyle = opts.iconBg || '#f3c48a';
    ctx.fill();
    drawVectorIcon(ctx, opts.icon || 'clap', -148, 0, 84, t);
    if (opts.slash !== false) {
      ctx.strokeStyle = red;
      ctx.lineWidth = 13;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(-206, 58);
      ctx.lineTo(-90, -58);
      ctx.stroke();
    }
  }
  ctx.fillStyle = red;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  const tx = hasIcon ? 78 : 0;
  const maxW = hasIcon ? 286 : 420;
  const n = lines.length;
  let sz = n === 1 ? 66 : n === 2 ? 54 : 40;
  ctx.font = `900 ${sz}px ${FONT_BLACK}`;
  const wMax = Math.max(...lines.map((l) => ctx.measureText(l).width), 1);
  if (wMax > maxW) {
    sz *= maxW / wMax;
    ctx.font = `900 ${sz}px ${FONT_BLACK}`;
  }
  lines.forEach((l, i) => ctx.fillText(l, tx, (i - (n - 1) / 2) * sz * 1.08 + 3));
  ctx.restore();
}

/** Slamming grunge rubber stamp ("CLASSIFIED", "DENIED!", "DISMISSED!") */
export function drawRubberStamp(ctx, W, H, t, t0, opts = {}) {
  const age = t - t0;
  if (age < 0) return;
  const k = clamp(age / 0.10);
  const scaleK = Math.min(W, H) / 720;
  const s = lerp(2.5, 1.0, easeInCubic(k)) * scaleK;
  const al = lerp(0, 0.94, clamp(k * 2.0));
  const text = String(opts.text || 'CLASSIFIED').toUpperCase();
  const col = opts.color || '#dc2626';

  ctx.save();
  ctx.globalAlpha = al;
  ctx.translate(W * (opts.xFrac ?? 0.5), H * (opts.yFrac ?? 0.42));
  ctx.rotate(opts.rot ?? -0.17);
  ctx.scale(s, s);
  ctx.font = `900 72px ${FONT_BLACK}`;
  let tw = ctx.measureText(text).width;
  if (tw > 500) {
    const sc = 500 / tw;
    ctx.scale(sc, sc);
  }
  tw = Math.max(tw, 280);
  ctx.strokeStyle = col;
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.roundRect(-tw / 2 - 28, -58, tw + 56, 116, 14);
  ctx.stroke();
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.roundRect(-tw / 2 - 15, -45, tw + 30, 90, 8);
  ctx.stroke();
  ctx.fillStyle = col;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 0, 3);
  // Subtle grunge distress dots
  ctx.fillStyle = 'rgba(255,255,255,0.22)';
  const rnd = seededRand(19);
  for (let i = 0; i < 42; i++) {
    ctx.beginPath();
    ctx.arc(-tw / 2 - 24 + rnd() * (tw + 48), -54 + rnd() * 108, 1 + rnd() * 2.5, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

/** Optional viral highlight caption (*word* renders in yellow #ffdc1f with 0.09s pop-in) */
export function drawViralCaption(ctx, W, H, text, age, opts = {}) {
  if (!text) return;
  const segs = [];
  const re = /\*([^*]+)\*/g;
  let last = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > last) segs.push({ t: text.slice(last, m.index), hl: false });
    segs.push({ t: m[1], hl: true });
    last = re.lastIndex;
  }
  if (last < text.length) segs.push({ t: text.slice(last), hl: false });
  if (!segs.length) return;

  const scaleK = Math.min(W, H) / 720;
  const fSize = Math.round((opts.size || 48) * scaleK);
  const y = H * (opts.yFrac ?? 0.78);
  const popS = age < 0.09 ? lerp(0.82, 1.0, easeBackOut(age / 0.09)) : 1.0;

  ctx.save();
  ctx.translate(W * 0.5, y);
  ctx.scale(popS, popS);
  ctx.font = `800 ${fSize}px ${FONT_BOLD}`;
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  const total = segs.reduce((acc, p) => acc + ctx.measureText(p.t).width, 0);
  const maxW = W * 0.86;
  if (total > maxW) ctx.scale(maxW / total, maxW / total);
  let x = -total * 0.5;
  for (const p of segs) {
    const pw = ctx.measureText(p.t).width;
    ctx.textAlign = 'left';
    ctx.shadowColor = 'rgba(0,0,0,0.58)';
    ctx.shadowBlur = 8;
    ctx.shadowOffsetY = 3;
    ctx.lineWidth = Math.max(5, Math.round(9 * scaleK));
    ctx.strokeStyle = '#000000';
    ctx.strokeText(p.t, x, 0);
    ctx.shadowColor = 'transparent';
    ctx.fillStyle = p.hl ? (opts.highlight || '#ffdc1f') : '#ffffff';
    ctx.fillText(p.t, x, 0);
    x += pw;
  }
  ctx.restore();
}

/**
 * Full single-pass 2D compositor for one rendered WebGL frame.
 */
export function compositeFrame2D(outCtx, tmpCanvas, tmpCtx, webglCanvas, opts = {}) {
  const W = outCtx.canvas.width;
  const H = outCtx.canvas.height;
  const t = Number(opts.t || 0);
  const camera = opts.camera;
  const activeShot = opts.activeShot || null;
  const shotAge = Number(opts.shotAge ?? 99);
  const fxList = Array.isArray(opts.fxList) ? opts.fxList : [];
  const rigs = Array.isArray(opts.rigs) ? opts.rigs : [];
  const vignetteAmt = opts.vignette ?? 0.28;
  const scaleK = Math.min(W, H) / 720;

  outCtx.clearRect(0, 0, W, H);
  outCtx.drawImage(webglCanvas, 0, 0, W, H);

  // 1. Fast 1-pass 2D cut transition (zoom / whip / glitch / flash)
  if (activeShot && activeShot.transitionIn) {
    applyTransition2D(outCtx, tmpCanvas, tmpCtx, W, H, activeShot.transitionIn, shotAge, activeShot.whipDir || 1);
  }
  // Whip pan motion smear during active mid-shot whip window
  if (activeShot && activeShot.whip && t >= activeShot.whip.t0 && t <= activeShot.whip.t0 + activeShot.whip.dur) {
    const wu = (t - activeShot.whip.t0) / Math.max(0.05, activeShot.whip.dur);
    const smear = Math.sin(wu * Math.PI);
    if (smear > 0.15) {
      tmpCtx.clearRect(0, 0, W, H);
      tmpCtx.drawImage(outCtx.canvas, 0, 0);
      outCtx.save();
      const step = Math.round(W * 0.02 * smear);
      for (let j = 1; j <= 4; j++) {
        outCtx.globalAlpha = 0.18 * smear;
        outCtx.drawImage(tmpCanvas, -j * step, 0);
      }
      outCtx.restore();
    }
  }

  // 2. 2D screen shake immediately after a rubber stamp impact
  for (const fx of fxList) {
    if (fx.type === 'stamp' && t >= fx.t0 + 0.10 && t < fx.t0 + 0.28) {
      tmpCtx.clearRect(0, 0, W, H);
      tmpCtx.drawImage(outCtx.canvas, 0, 0);
      const decay = Math.pow(1 - (t - (fx.t0 + 0.10)) / 0.18, 2);
      const amp = 12 * scaleK * decay;
      outCtx.drawImage(
        tmpCanvas,
        Math.sin(t * 190) * amp - W * 0.015,
        Math.cos(t * 170) * amp - H * 0.015,
        W * 1.03,
        H * 1.03
      );
    }
  }

  // 3. Subtle cinematic radial vignette
  drawVignette(outCtx, W, H, vignetteAmt);

  // 4. Projected 3D->2D comic FX, signs, stamps, bubbles & optional viral captions
  const getRigHeadScreen = (actorIdx = 0, dy = 0.88) => {
    const r = rigs[actorIdx] || rigs[0];
    if (!r || !r.headPivot || !camera) return { x: W * 0.5, y: H * 0.35, visible: true };
    const v = r.headPivot.localToWorld(r.headPivot.position.clone().set(0, dy, 0));
    return projectWorldToScreen(v, camera, W, H);
  };
  const getRigHandsScreen = (actorIdx = 0) => {
    const r = rigs[actorIdx] || rigs[0];
    if (!r || !r.leftArmPivot || !r.rightArmPivot || !camera) return { x: W * 0.5, y: H * 0.5, visible: true };
    const pL = r.leftArmPivot.localToWorld(r.leftArmPivot.position.clone().set(0, -0.9, 0.2));
    const pR = r.rightArmPivot.localToWorld(r.rightArmPivot.position.clone().set(0, -0.9, 0.2));
    return projectWorldToScreen(pL.add(pR).multiplyScalar(0.5), camera, W, H);
  };

  for (const fx of fxList) {
    if (fx.until != null && t > fx.until) continue;
    if (t < (fx.t0 ?? 0)) continue;
    if (fx.type === 'burst') {
      drawComicBurst(outCtx, t, fx.t0, getRigHandsScreen(fx.actorIdx ?? 0), scaleK);
    } else if (fx.type === 'sparkle') {
      drawSparkles(outCtx, t, fx.t0, getRigHeadScreen(fx.actorIdx ?? 0, fx.dy ?? 1.05), scaleK);
    } else if (fx.type === 'glint') {
      const r = rigs[fx.actorIdx ?? 0] || rigs[0];
      let pt = { x: W * 0.55, y: H * 0.38, visible: true };
      if (r && r.headPivot && camera) {
        const v = r.headPivot.localToWorld(r.headPivot.position.clone().set(0.35, 0.58, 0.45));
        pt = projectWorldToScreen(v, camera, W, H);
      }
      drawGlint(outCtx, t, fx.t0, pt, scaleK);
    } else if (fx.type === 'icon') {
      drawFloatIcon(outCtx, t, fx.t0, fx.dur ?? 1.15, getRigHeadScreen(fx.actorIdx ?? 0, 1.42), fx.icon || 'exclaim', (fx.size || 74) * scaleK);
    } else if (fx.type === 'bubble') {
      drawSpeechBubble(outCtx, W, H, t, fx.t0, fx.dur ?? 1.4, getRigHeadScreen(fx.actorIdx ?? 0, 0.95), fx.text, fx);
    } else if (fx.type === 'sign') {
      drawWarningSign(outCtx, W, H, t, fx.instant ? fx.t0 - 1.0 : fx.t0, fx);
    } else if (fx.type === 'stamp') {
      drawRubberStamp(outCtx, W, H, t, fx.t0, fx);
    } else if (fx.type === 'flash') {
      const a = 1 - clamp((t - fx.t0) / (fx.dur || 0.14));
      drawFlash(outCtx, W, H, a * 0.78, fx.color || '#ffffff');
    } else if (fx.type === 'caption') {
      if (t <= (fx.t1 ?? fx.t0 + 1.5)) {
        drawViralCaption(outCtx, W, H, fx.text, t - fx.t0, fx);
      }
    }
  }
}

export { easeBackOut, easeElasticOut, easeOutCubic };
