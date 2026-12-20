/**
 * OMNI STUDIO — 2D/3D Code Motion Graphics Studio (`threejs_studio/lib/motion_canvas_studio.mjs`)
 * ===============================================================================================
 * Renders high-motion, Veritasium / 3Blue1Brown / ByteByteGo / Kurzgesagt-inspired programmatic
 * 2D + 3D-projected animations at $0 video credits across both 16:9 Landscape & 9:16 Vertical Shorts.
 * Every scene emits deterministic frame-accurate SFX event timestamps (.events.json) for sample-exact
 * audio synchronization and passes an automated pixel-motion verification gate.
 */

import { WORLD_COUNTRIES, US_STATES } from './world_geo_data.mjs';

export const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
export const lerp = (a, b, t) => a + (b - a) * t;
export const prog = (u, a, b) => clamp((u - a) / Math.max(0.0001, b - a));
export const easeOutCubic = (t) => 1 - Math.pow(1 - clamp(t), 3);
export const easeInOutCubic = (t) => {
  const x = clamp(t);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};
export const easeOutBack = (t) => {
  const x = clamp(t);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
};
export const easeOutElastic = (t) => {
  const x = clamp(t);
  if (x === 0 || x === 1) return x;
  return Math.pow(2, -10 * x) * Math.sin((x * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1;
};

export function drawRoundedRect(ctx, x, y, w, h, r = 14) {
  ctx.beginPath();
  if (typeof ctx.roundRect === 'function') {
    ctx.roundRect(x, y, w, h, r);
  } else {
    const rad = Array.isArray(r) ? r[0] : r;
    ctx.moveTo(x + rad, y);
    ctx.lineTo(x + w - rad, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
    ctx.lineTo(x + w, y + h - rad);
    ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
    ctx.lineTo(x + rad, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
    ctx.lineTo(x, y + rad);
    ctx.quadraticCurveTo(x, y, x + rad, y);
    ctx.closePath();
  }
}

export function drawGlowCircle(ctx, x, y, r, color, alpha = 1.0, glowR = null) {
  ctx.save();
  ctx.globalAlpha = clamp(alpha);
  const gr = glowR || r * 3.2;
  const g = ctx.createRadialGradient(x, y, 0, x, y, gr);
  g.addColorStop(0, color);
  g.addColorStop(0.35, color + '88');
  g.addColorStop(1, color + '00');
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(x, y, gr, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

export function drawArrowHead(ctx, x, y, angle, size, color) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(size, 0);
  ctx.lineTo(-size * 0.72, -size * 0.58);
  ctx.lineTo(-size * 0.42, 0);
  ctx.lineTo(-size * 0.72, size * 0.58);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

export function evalCubic(p0, p1, p2, p3, t) {
  const mt = 1 - t;
  const x = mt * mt * mt * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t * t * t * p3[0];
  const y = mt * mt * mt * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t * t * t * p3[1];
  const dx = 3 * mt * mt * (p1[0] - p0[0]) + 6 * mt * t * (p2[0] - p1[0]) + 3 * t * t * (p3[0] - p2[0]);
  const dy = 3 * mt * mt * (p1[1] - p0[1]) + 6 * mt * t * (p2[1] - p1[1]) + 3 * t * t * (p3[1] - p2[1]);
  return { x, y, ang: Math.atan2(dy, dx) };
}

export function drawStudioBackdrop(ctx, W, H, t, accent = '#38bdf8') {
  const bg = ctx.createRadialGradient(W * 0.5, H * 0.44, 60, W * 0.5, H * 0.5, Math.max(W, H) * 0.74);
  bg.addColorStop(0, '#0f2247');
  bg.addColorStop(0.55, '#081226');
  bg.addColorStop(1, '#040814');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  ctx.save();
  const spacing = 64;
  const ox = (t * 16) % spacing;
  const oy = (t * 9) % spacing;
  ctx.fillStyle = 'rgba(125, 211, 252, 0.085)';
  for (let x = -spacing + ox; x < W + spacing; x += spacing) {
    for (let y = -spacing + oy; y < H + spacing; y += spacing) {
      ctx.fillRect(x, y, 2.2, 2.2);
    }
  }
  const g1 = ctx.createRadialGradient(W * 0.22 + Math.sin(t * 0.55) * 48, H * 0.28, 10, W * 0.22, H * 0.28, Math.max(W, H) * 0.34);
  g1.addColorStop(0, accent + '26');
  g1.addColorStop(1, accent + '00');
  ctx.fillStyle = g1;
  ctx.fillRect(0, 0, W, H);

  const g2 = ctx.createRadialGradient(W * 0.78 + Math.cos(t * 0.45) * 52, H * 0.72, 10, W * 0.78, H * 0.72, Math.max(W, H) * 0.36);
  g2.addColorStop(0, '#fbbf241c');
  g2.addColorStop(1, '#fbbf2400');
  ctx.fillStyle = g2;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
}

export function drawFlowCurve(ctx, p0, p1, p2, p3, t, drawProgress = 1.0, opts = {}) {
  const col = opts.color || '#fbbf24';
  const lineW = opts.lineWidth || 4.5;
  const arrows = opts.arrows ?? 4;
  const speed = opts.speed ?? 0.62;
  const phase = opts.phase ?? 0;
  const p = clamp(drawProgress);
  if (p <= 0.01) return;

  ctx.save();
  ctx.strokeStyle = opts.strokeColor || (col + '88');
  ctx.lineWidth = lineW;
  ctx.shadowColor = col;
  ctx.shadowBlur = opts.glow ?? 14;
  ctx.beginPath();
  const steps = 36;
  const maxS = Math.floor(steps * p);
  for (let s = 0; s <= maxS; s++) {
    const pt = evalCubic(p0, p1, p2, p3, s / steps);
    if (s === 0) ctx.moveTo(pt.x, pt.y);
    else ctx.lineTo(pt.x, pt.y);
  }
  ctx.stroke();
  ctx.shadowBlur = 0;

  if (p > 0.2 && arrows > 0) {
    for (let k = 0; k < arrows; k++) {
      const tt = (t * speed + phase + k / arrows) % 1.0;
      if (tt <= p) {
        const pt = evalCubic(p0, p1, p2, p3, tt);
        drawGlowCircle(ctx, pt.x, pt.y, 4.5, col, 0.9, 18);
        drawArrowHead(ctx, pt.x, pt.y, pt.ang, opts.arrowSize || 14, col);
      }
    }
  }
  ctx.restore();
}

export function drawParticleBurst(ctx, cx, cy, p, col1 = '#fde047', col2 = '#38bdf8', count = 18) {
  if (p <= 0 || p >= 1) return;
  for (let i = 0; i < count; i++) {
    const ang = (i / count) * Math.PI * 2 + 0.17;
    const dist = 16 + easeOutCubic(p) * (72 + (i % 3) * 36);
    const sx = cx + Math.cos(ang) * dist;
    const sy = cy + Math.sin(ang) * dist;
    drawGlowCircle(ctx, sx, sy, 4.5 * (1 - p), i % 2 === 0 ? col1 : col2, 1 - p, 18);
  }
}

export function drawBattery(ctx, cx, cy, scale = 1.0, glow = 1.0, label = '12V DC') {
  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(scale, scale);

  const aura = ctx.createRadialGradient(0, 0, 20, 0, 0, 145);
  aura.addColorStop(0, `rgba(56, 189, 248, ${0.28 * glow})`);
  aura.addColorStop(1, 'rgba(56, 189, 248, 0)');
  ctx.fillStyle = aura;
  ctx.beginPath(); ctx.arc(0, 0, 145, 0, Math.PI * 2); ctx.fill();

  const capG = ctx.createLinearGradient(-26, -124, 26, -124);
  capG.addColorStop(0, '#f97316'); capG.addColorStop(0.5, '#fde047'); capG.addColorStop(1, '#ea580c');
  ctx.fillStyle = capG;
  drawRoundedRect(ctx, -26, -126, 52, 24, 7);
  ctx.fill();

  const bodyG = ctx.createLinearGradient(-64, 0, 64, 0);
  bodyG.addColorStop(0, '#0f172a'); bodyG.addColorStop(0.32, '#1e293b');
  bodyG.addColorStop(0.58, '#334155'); bodyG.addColorStop(1, '#0b1120');
  ctx.fillStyle = bodyG;
  ctx.strokeStyle = '#38bdf8';
  ctx.lineWidth = 3.5;
  drawRoundedRect(ctx, -64, -104, 128, 208, 18);
  ctx.fill(); ctx.stroke();

  const bandG = ctx.createLinearGradient(-62, -102, 62, -40);
  bandG.addColorStop(0, '#ea580c'); bandG.addColorStop(0.5, '#fbbf24'); bandG.addColorStop(1, '#c2410c');
  ctx.fillStyle = bandG;
  drawRoundedRect(ctx, -62, -102, 124, 58, [16, 16, 0, 0]);
  ctx.fill();

  ctx.fillStyle = '#09111f';
  ctx.font = '900 40px "SF Pro Display", Inter, sans-serif';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText('+', 0, -72);

  ctx.fillStyle = '#38bdf8';
  ctx.font = '800 21px "JetBrains Mono", monospace';
  ctx.fillText(label, 0, 8);

  ctx.fillStyle = '#94a3b8';
  ctx.font = '900 44px "SF Pro Display", Inter, sans-serif';
  ctx.fillText('−', 0, 68);
  ctx.restore();
}

export function drawLightBulb(ctx, cx, cy, lit = 0.0, scale = 1.0, t = 0) {
  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(scale, scale);

  if (lit > 0.01) {
    const pulse = 1.0 + 0.07 * Math.sin(t * 9.0);
    const rad = (220 + 115 * lit) * pulse;
    const g = ctx.createRadialGradient(0, -18, 12, 0, -18, rad);
    g.addColorStop(0, `rgba(255, 250, 210, ${0.95 * lit})`);
    g.addColorStop(0.25, `rgba(251, 191, 36, ${0.65 * lit})`);
    g.addColorStop(0.6, `rgba(245, 158, 11, ${0.22 * lit})`);
    g.addColorStop(1, 'rgba(245, 158, 11, 0)');
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(0, -18, rad, 0, Math.PI * 2); ctx.fill();

    ctx.save();
    ctx.translate(0, -18);
    ctx.rotate(t * 0.45);
    for (let i = 0; i < 12; i++) {
      ctx.rotate((Math.PI * 2) / 12);
      ctx.strokeStyle = `rgba(253, 224, 71, ${0.55 * lit})`;
      ctx.lineWidth = 4;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(86, 0);
      ctx.lineTo(114 + 18 * Math.sin(t * 6 + i), 0);
      ctx.stroke();
    }
    ctx.restore();
  }

  const baseG = ctx.createLinearGradient(-32, 62, 32, 62);
  baseG.addColorStop(0, '#475569'); baseG.addColorStop(0.5, '#cbd5e1'); baseG.addColorStop(1, '#334155');
  ctx.fillStyle = baseG;
  drawRoundedRect(ctx, -30, 56, 60, 48, [4, 4, 14, 14]);
  ctx.fill();
  ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 3;
  for (let ry = 68; ry <= 92; ry += 11) {
    ctx.beginPath(); ctx.moveTo(-28, ry); ctx.lineTo(28, ry); ctx.stroke();
  }

  const glassG = ctx.createRadialGradient(-20, -38, 10, 0, -16, 74);
  if (lit > 0.05) {
    glassG.addColorStop(0, `rgba(255, 255, 240, ${0.45 + 0.55 * lit})`);
    glassG.addColorStop(0.55, `rgba(253, 224, 71, ${0.28 + 0.52 * lit})`);
    glassG.addColorStop(1, `rgba(245, 158, 11, ${0.22 + 0.35 * lit})`);
  } else {
    glassG.addColorStop(0, 'rgba(226, 232, 240, 0.22)');
    glassG.addColorStop(1, 'rgba(100, 116, 139, 0.14)');
  }
  ctx.fillStyle = glassG;
  ctx.strokeStyle = lit > 0.2 ? '#fde047' : '#94a3b8';
  ctx.lineWidth = 3.5;
  ctx.beginPath();
  ctx.arc(0, -18, 66, Math.PI * 0.72, Math.PI * 2.28, false);
  ctx.quadraticCurveTo(34, 42, 30, 58);
  ctx.lineTo(-30, 58);
  ctx.quadraticCurveTo(-34, 42, -50, 26);
  ctx.closePath();
  ctx.fill(); ctx.stroke();

  ctx.strokeStyle = lit > 0.2 ? '#ffffff' : '#64748b';
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(-14, 56); ctx.lineTo(-18, -4);
  ctx.moveTo(14, 56); ctx.lineTo(18, -4);
  ctx.stroke();

  ctx.strokeStyle = lit > 0.1 ? '#ffffff' : '#94a3b8';
  ctx.lineWidth = lit > 0.1 ? 5 : 3;
  ctx.shadowColor = '#fde047';
  ctx.shadowBlur = lit * 28;
  ctx.beginPath();
  ctx.moveTo(-18, -4);
  for (let i = 0; i <= 8; i++) {
    ctx.lineTo(lerp(-18, 18, i / 8), -12 + (i % 2 === 0 ? -12 : 8));
  }
  ctx.lineTo(18, -4);
  ctx.stroke();
  ctx.shadowBlur = 0;

  ctx.strokeStyle = 'rgba(255,255,255,0.45)';
  ctx.lineWidth = 5; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.arc(0, -18, 52, Math.PI * 1.12, Math.PI * 1.38); ctx.stroke();
  ctx.restore();
}

export function drawServerNode(ctx, cx, cy, w, h, title, sub, accent = '#38bdf8', active = 1.0, t = 0) {
  ctx.save();
  ctx.translate(cx, cy);
  const scale = easeOutBack(clamp(active));
  ctx.scale(scale, scale);

  const glow = 0.2 + 0.12 * Math.sin(t * 4.5);
  ctx.fillStyle = 'rgba(11, 21, 44, 0.94)';
  ctx.strokeStyle = accent;
  ctx.lineWidth = 3.5;
  ctx.shadowColor = accent;
  ctx.shadowBlur = 22 * active;
  drawRoundedRect(ctx, -w / 2, -h / 2, w, h, 20);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0;

  // Top glowing header strip
  ctx.fillStyle = accent + '26';
  drawRoundedRect(ctx, -w / 2 + 4, -h / 2 + 4, w - 8, 42, [16, 16, 4, 4]);
  ctx.fill();

  // Animated status LED dots
  for (let i = 0; i < 3; i++) {
    const on = Math.sin(t * 6 + i * 1.8) > -0.2;
    drawGlowCircle(ctx, -w / 2 + 28 + i * 20, -h / 2 + 25, 4.5, on ? accent : '#334155', on ? 1 : 0.4, 12);
  }

  ctx.fillStyle = '#f8fafc';
  ctx.font = '900 28px "SF Pro Display", Inter, sans-serif';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(String(title || '').slice(0, 20), 0, 8);

  if (sub) {
    ctx.fillStyle = '#94a3b8';
    ctx.font = '700 18px "JetBrains Mono", monospace';
    ctx.fillText(String(sub).slice(0, 26), 0, 44);
  }

  // Animated activity shimmer bar at bottom
  const bw = (w - 44) * (0.45 + 0.45 * (0.5 + 0.5 * Math.sin(t * 3.2 + cx * 0.01)));
  ctx.fillStyle = 'rgba(148, 163, 184, 0.18)';
  drawRoundedRect(ctx, -w / 2 + 22, h / 2 - 22, w - 44, 8, 4);
  ctx.fill();
  ctx.fillStyle = accent;
  drawRoundedRect(ctx, -w / 2 + 22, h / 2 - 22, bw, 8, 4);
  ctx.fill();
  ctx.restore();
}

export function drawStampBadge(ctx, cx, cy, text, color = '#ef4444', progress = 1.0, rot = -0.1) {
  if (progress <= 0.01) return;
  const s = lerp(2.2, 1.0, easeOutCubic(progress));
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(rot);
  ctx.scale(s, s);
  ctx.globalAlpha = clamp(progress * 2.2);

  ctx.font = '900 40px "SF Pro Display", Inter, sans-serif';
  const tw = ctx.measureText(text).width;
  const bw = Math.max(360, tw + 96);

  ctx.fillStyle = 'rgba(15, 23, 42, 0.94)';
  ctx.strokeStyle = color;
  ctx.lineWidth = 6;
  ctx.shadowColor = color;
  ctx.shadowBlur = 32;
  drawRoundedRect(ctx, -bw / 2, -52, bw, 104, 18);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0;

  ctx.fillStyle = '#ffffff';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(text, 0, 2);
  ctx.restore();
}

export const CHANNEL_THEMES = {
  bytebytego_tech: {
    id: 'bytebytego_tech',
    isLight: true,
    bgTop: '#f8fafc',
    bgMid: '#f1f5f9',
    bgBot: '#e2e8f0',
    gridDot: 'rgba(100, 116, 139, 0.22)',
    cardBg: '#ffffff',
    cardBorder: '#cbd5e1',
    cardShadow: 'rgba(15, 23, 42, 0.10)',
    textPrimary: '#0f172a',
    textSecondary: '#475569',
    accent: '#2563eb',
    secondary: '#059669',
    amber: '#d97706',
    purple: '#7c3aed',
    danger: '#dc2626',
    pillBg: '#eff6ff',
    codeBg: '#0f172a',
    codeText: '#e2e8f0',
  },
  plain_bagel_finance: {
    id: 'plain_bagel_finance',
    isLight: false,
    bgTop: '#0d1b2e',
    bgMid: '#091423',
    bgBot: '#050c17',
    gridDot: 'rgba(148, 163, 184, 0.14)',
    cardBg: 'rgba(15, 29, 49, 0.94)',
    cardBorder: 'rgba(52, 211, 153, 0.35)',
    cardShadow: 'rgba(0, 0, 0, 0.38)',
    textPrimary: '#f8fafc',
    textSecondary: '#94a3b8',
    accent: '#10b981',
    secondary: '#f59e0b',
    amber: '#fbbf24',
    purple: '#38bdf8',
    danger: '#f43f5e',
    pillBg: 'rgba(16, 185, 129, 0.16)',
    codeBg: '#07101d',
    codeText: '#d1fae5',
  },
  blue3brown_science: {
    id: 'blue3brown_science',
    isLight: false,
    bgTop: '#0b162d',
    bgMid: '#070f20',
    bgBot: '#040812',
    gridDot: 'rgba(56, 189, 248, 0.15)',
    cardBg: 'rgba(11, 22, 46, 0.92)',
    cardBorder: 'rgba(56, 189, 248, 0.42)',
    cardShadow: 'rgba(0, 0, 0, 0.45)',
    textPrimary: '#f8fafc',
    textSecondary: '#cbd5e1',
    accent: '#38bdf8',
    secondary: '#facc15',
    amber: '#fbbf24',
    purple: '#c084fc',
    danger: '#fb7185',
    pillBg: 'rgba(56, 189, 248, 0.16)',
    codeBg: '#050a16',
    codeText: '#e0f2fe',
  },
  wendover_geo: {
    id: 'wendover_geo',
    isLight: false,
    bgTop: '#131d2d',
    bgMid: '#0e1624',
    bgBot: '#080e18',
    gridDot: 'rgba(245, 158, 11, 0.13)',
    cardBg: 'rgba(17, 26, 42, 0.94)',
    cardBorder: 'rgba(245, 158, 11, 0.38)',
    cardShadow: 'rgba(0, 0, 0, 0.42)',
    textPrimary: '#f8fafc',
    textSecondary: '#94a3b8',
    accent: '#f59e0b',
    secondary: '#14b8a6',
    amber: '#fbbf24',
    purple: '#60a5fa',
    danger: '#ef4444',
    pillBg: 'rgba(245, 158, 11, 0.15)',
    codeBg: '#09101c',
    codeText: '#fef3c7',
  },
};

export function getTheme(themeId) {
  if (themeId && typeof themeId === 'object' && themeId.bgTop) return themeId;
  return CHANNEL_THEMES[String(themeId || '')] || CHANNEL_THEMES.blue3brown_science;
}

export function wrapTextLines(ctx, text, maxWidth, maxLines = 3) {
  const words = String(text || '').replace(/\s+/g, ' ').trim().split(' ').filter(Boolean);
  if (!words.length) return [];
  const lines = [];
  let cur = '';
  for (const w of words) {
    const cand = cur ? `${cur} ${w}` : w;
    if (ctx.measureText(cand).width <= maxWidth || !cur) {
      cur = cand;
    } else {
      lines.push(cur);
      cur = w;
      if (lines.length >= maxLines - 1) break;
    }
  }
  if (cur && lines.length < maxLines) lines.push(cur);
  return lines.slice(0, maxLines);
}

export function drawNanoBananaBackdrop(ctx, W, H, t, u = 0, backdropImg = null, opts = {}) {
  if (!backdropImg || !backdropImg.width || !backdropImg.height) return false;
  const z0 = Number(opts.zoomFrom ?? 1.02);
  const z1 = Number(opts.zoomTo ?? 1.11);
  const ease = easeInOutCubic(clamp(u));
  const zoom = lerp(z0, z1, ease);
  const panX = Number(opts.panX ?? 0.03) * Math.sin(u * Math.PI);
  const panY = Number(opts.panY ?? 0.02) * (ease - 0.5);
  const scrimAlpha = clamp(Number(opts.scrim ?? 0.50), 0.0, 0.88);
  const vignette = clamp(Number(opts.vignette ?? 0.42), 0.0, 0.85);

  const imgAspect = backdropImg.width / Math.max(1, backdropImg.height);
  const dstAspect = W / Math.max(1, H);
  let dw, dh;
  if (imgAspect > dstAspect) {
    dh = H * zoom;
    dw = dh * imgAspect;
  } else {
    dw = W * zoom;
    dh = dw / imgAspect;
  }
  const dx = (W - dw) * 0.5 - panX * W;
  const dy = (H - dh) * 0.5 - panY * H;

  ctx.save();
  ctx.drawImage(backdropImg, dx, dy, dw, dh);

  // Subtle editorial darkening scrim so animated Three.js / Canvas charts, routes & typography pop crisply!
  if (scrimAlpha > 0.01) {
    const grad = ctx.createLinearGradient(0, 0, 0, H);
    grad.addColorStop(0, `rgba(6, 12, 24, ${(scrimAlpha * 0.82).toFixed(3)})`);
    grad.addColorStop(0.5, `rgba(6, 12, 24, ${(scrimAlpha * 0.62).toFixed(3)})`);
    grad.addColorStop(1, `rgba(4, 9, 18, ${(Math.min(0.92, scrimAlpha * 1.18)).toFixed(3)})`);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);
  }
  if (vignette > 0.01) {
    const vg = ctx.createRadialGradient(W * 0.5, H * 0.48, Math.min(W, H) * 0.25, W * 0.5, H * 0.5, Math.max(W, H) * 0.72);
    vg.addColorStop(0, 'rgba(0,0,0,0)');
    vg.addColorStop(1, `rgba(3, 7, 16, ${vignette.toFixed(3)})`);
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, W, H);
  }
  ctx.restore();
  return true;
}

export function drawChannelBackdrop(ctx, W, H, t, themeId = 'bytebytego_tech', backdropImg = null, u = 0, threeOverlayFn = null) {
  const th = getTheme(themeId);
  if (backdropImg && !th.isLight) {
    const drew = drawNanoBananaBackdrop(ctx, W, H, t, u, backdropImg, { scrim: 0.44, vignette: 0.40 });
    if (drew) {
      if (typeof threeOverlayFn === 'function') {
        threeOverlayFn(ctx, W, H, t, u);
      }
      return;
    }
  }
  const bg = ctx.createLinearGradient(0, 0, W, H);
  bg.addColorStop(0, th.bgTop);
  bg.addColorStop(0.55, th.bgMid);
  bg.addColorStop(1, th.bgBot);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  ctx.save();
  const spacing = th.isLight ? 44 : 58;
  const ox = th.isLight ? 0 : (t * 10) % spacing;
  const oy = th.isLight ? 0 : (t * 6) % spacing;
  ctx.fillStyle = th.gridDot;
  for (let x = -spacing + ox; x < W + spacing; x += spacing) {
    for (let y = -spacing + oy; y < H + spacing; y += spacing) {
      ctx.beginPath();
      ctx.arc(x, y, th.isLight ? 1.6 : 1.8, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  if (!th.isLight) {
    const g1 = ctx.createRadialGradient(W * 0.24 + Math.sin(t * 0.5) * 40, H * 0.26, 12, W * 0.24, H * 0.26, Math.max(W, H) * 0.36);
    g1.addColorStop(0, th.accent + '22');
    g1.addColorStop(1, th.accent + '00');
    ctx.fillStyle = g1;
    ctx.fillRect(0, 0, W, H);
  }
  ctx.restore();
  if (typeof threeOverlayFn === 'function') {
    threeOverlayFn(ctx, W, H, t, u);
  }
}

export function drawTitleBanner(ctx, W, title, subtitle = '', progress = 1.0, themeId = 'bytebytego_tech', badgeNum = '') {
  const th = getTheme(themeId);
  const p = easeOutCubic(clamp(progress));
  if (p <= 0.01) return;
  const cleanTitle = String(title || '').replace(/^\s*scene\s*\d+\s*[:.\-—|]\s*/i, '').trim();
  const cleanSub = String(subtitle || '').replace(/^\s*scene\s*\d+\s*[:.\-—|]\s*/i, '').trim();
  if (!cleanTitle) return;
  ctx.save();
  ctx.globalAlpha = p;
  const slideY = lerp(-24, 0, p);
  ctx.translate(0, slideY);

  const barH = cleanSub ? 104 : 78;
  ctx.fillStyle = th.isLight ? 'rgba(255, 255, 255, 0.94)' : 'rgba(10, 20, 38, 0.88)';
  ctx.strokeStyle = th.isLight ? '#cbd5e1' : th.accent + '55';
  ctx.lineWidth = 2.5;
  ctx.shadowColor = th.cardShadow;
  ctx.shadowBlur = 18;
  drawRoundedRect(ctx, 64, 34, W - 128, barH, 18);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0;

  ctx.fillStyle = th.accent;
  drawRoundedRect(ctx, 64, 34, 10, barH, [18, 0, 0, 18]);
  ctx.fill();

  const tx = 100;
  ctx.fillStyle = th.textPrimary;
  ctx.font = '900 36px "SF Pro Display", Inter, -apple-system, sans-serif';
  ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.fillText(cleanTitle.slice(0, 50), tx, cleanSub ? 68 : 34 + barH / 2 + 1, W - tx - 104);

  if (cleanSub) {
    ctx.fillStyle = th.textSecondary;
    ctx.font = '700 21px "JetBrains Mono", monospace';
    ctx.fillText(cleanSub.slice(0, 74), tx, 108, W - tx - 104);
  }
  ctx.restore();
}

export function drawDiagramBox(ctx, x, y, w, h, title, lines = [], accentColor = null, progress = 1.0, themeId = 'bytebytego_tech') {
  const th = getTheme(themeId);
  const p = clamp(progress);
  if (p <= 0.01) return;
  const s = easeOutBack(p);
  const col = accentColor || th.accent;
  const cx = x + w / 2;
  const cy = y + h / 2;

  ctx.save();
  ctx.globalAlpha = clamp(p * 1.4);
  ctx.translate(cx, cy);
  ctx.scale(s, s);
  ctx.translate(-cx, -cy);

  ctx.shadowColor = th.cardShadow;
  ctx.shadowBlur = th.isLight ? 24 : 28;
  ctx.shadowOffsetY = 8;
  ctx.fillStyle = th.cardBg;
  ctx.strokeStyle = col;
  ctx.lineWidth = th.isLight ? 3.5 : 3.0;
  drawRoundedRect(ctx, x, y, w, h, 20);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;

  // Crisp colored header strip
  const hdrH = Math.min(54, Math.max(42, h * 0.28));
  ctx.fillStyle = th.isLight ? (col + '18') : (col + '28');
  drawRoundedRect(ctx, x + 2, y + 2, w - 4, hdrH, [18, 18, 4, 4]);
  ctx.fill();

  // Status dot + bold title
  ctx.fillStyle = col;
  ctx.beginPath(); ctx.arc(x + 24, y + hdrH / 2 + 1, 6.5, 0, Math.PI * 2); ctx.fill();

  ctx.fillStyle = th.isLight ? col : '#f8fafc';
  ctx.font = '900 24px "SF Pro Display", Inter, sans-serif';
  ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.fillText(String(title || '').slice(0, 28), x + 42, y + hdrH / 2 + 1, w - 58);

  // Body lines (auto-wrapped cleanly inside box!)
  const arr = Array.isArray(lines) ? lines : (lines ? [String(lines)] : []);
  if (arr.length > 0) {
    ctx.fillStyle = th.textPrimary;
    ctx.font = '600 20px "SF Pro Display", Inter, sans-serif';
    ctx.textAlign = 'left'; ctx.textBaseline = 'top';
    let curY = y + hdrH + 18;
    const maxY = y + h - 22;
    for (const rawLine of arr) {
      if (curY > maxY) break;
      const wrapped = wrapTextLines(ctx, String(rawLine), w - 40, 2);
      for (const wl of wrapped) {
        if (curY > maxY) break;
        ctx.fillText(wl, x + 22, curY, w - 44);
        curY += 28;
      }
      curY += 4;
    }
  }
  ctx.restore();
}

export function drawLabeledArrow(ctx, x1, y1, x2, y2, label = '', color = null, progress = 1.0, t = 0, themeId = 'bytebytego_tech', opts = {}) {
  const th = getTheme(themeId);
  const p = easeOutCubic(clamp(progress));
  if (p <= 0.01) return;
  const col = color || th.accent;
  const curveY = Number(opts.curveOffset || 0);
  const crossed = Boolean(opts.crossedOut);
  const dashed = Boolean(opts.dashed);

  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2 + curveY;
  const p0 = [x1, y1], p1 = [mx, my], p2 = [mx, my], p3 = [x2, y2];

  ctx.save();
  ctx.strokeStyle = crossed ? th.danger : col;
  ctx.lineWidth = Number(opts.lineWidth || 5);
  ctx.lineCap = 'round';
  if (dashed || crossed) ctx.setLineDash([12, 8]);
  ctx.beginPath();
  const steps = 28;
  const maxS = Math.max(1, Math.floor(steps * p));
  for (let s = 0; s <= maxS; s++) {
    const pt = evalCubic(p0, p1, p2, p3, s / steps);
    if (s === 0) ctx.moveTo(pt.x, pt.y); else ctx.lineTo(pt.x, pt.y);
  }
  ctx.stroke();
  ctx.setLineDash([]);

  const endPt = evalCubic(p0, p1, p2, p3, p);
  drawArrowHead(ctx, endPt.x, endPt.y, endPt.ang, 15, crossed ? th.danger : col);

  // Moving data packet dot along active arrow
  if (!crossed && p > 0.35) {
    const dotU = ((t * (opts.speed || 0.72)) % 1.0) * p;
    const dotPt = evalCubic(p0, p1, p2, p3, dotU);
    drawGlowCircle(ctx, dotPt.x, dotPt.y, 6, col, 0.95, 18);
  }

  // Crisp pill label (lifted cleanly above horizontal arrows so it never collides with adjacent boxes!) or red X stamp
  const midPt = evalCubic(p0, p1, p2, p3, 0.5);
  if (crossed && p > 0.5) {
    ctx.fillStyle = th.danger;
    ctx.beginPath(); ctx.arc(midPt.x, midPt.y, 22, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(midPt.x - 9, midPt.y - 9); ctx.lineTo(midPt.x + 9, midPt.y + 9);
    ctx.moveTo(midPt.x + 9, midPt.y - 9); ctx.lineTo(midPt.x - 9, midPt.y + 9);
    ctx.stroke();
  } else if (label && p > 0.35) {
    const isMostlyHoriz = Math.abs(y2 - y1) < 42 && Math.abs(curveY) < 14;
    const lblY = isMostlyHoriz ? midPt.y - 30 : midPt.y;
    const txt = String(label).trim().slice(0, 30);
    ctx.font = '800 16px "JetBrains Mono", monospace';
    const tw = ctx.measureText(txt).width;
    const pw = Math.min(280, tw + 24);
    ctx.fillStyle = th.isLight ? '#ffffff' : '#0f172a';
    ctx.strokeStyle = col;
    ctx.lineWidth = 2.2;
    drawRoundedRect(ctx, midPt.x - pw / 2, lblY - 16, pw, 32, 16);
    ctx.fill(); ctx.stroke();
    ctx.fillStyle = th.isLight ? col : '#f8fafc';
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(txt, midPt.x, lblY + 1, pw - 16);
  }
  ctx.restore();
}

export function drawFormulaCard(ctx, cx, cy, formulaText, caption = '', accentColor = null, progress = 1.0, themeId = 'bytebytego_tech') {
  const th = getTheme(themeId);
  const p = clamp(progress);
  if (p <= 0.01) return;
  const s = easeOutBack(p);
  const col = accentColor || th.amber;

  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(s, s);
  ctx.globalAlpha = clamp(p * 1.5);

  const txt = String(formulaText || '').slice(0, 48);
  let fSize = 34;
  ctx.font = `900 ${fSize}px "JetBrains Mono", monospace`;
  while (fSize > 20 && ctx.measureText(txt).width > 1280) {
    fSize -= 2;
    ctx.font = `900 ${fSize}px "JetBrains Mono", monospace`;
  }
  const tw = ctx.measureText(txt).width;
  const bw = Math.max(520, Math.min(1440, tw + 96));
  const bh = caption ? 104 : 78;

  ctx.shadowColor = th.cardShadow; ctx.shadowBlur = 24;
  ctx.fillStyle = th.isLight ? '#ffffff' : 'rgba(10, 21, 42, 0.96)';
  ctx.strokeStyle = col; ctx.lineWidth = 3.5;
  drawRoundedRect(ctx, -bw / 2, -bh / 2, bw, bh, 20);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0;

  ctx.fillStyle = th.isLight ? '#0f172a' : '#fde047';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(txt, 0, caption ? -12 : 2, bw - 48);

  if (caption) {
    ctx.fillStyle = th.textSecondary;
    ctx.font = '700 18px "SF Pro Display", Inter, sans-serif';
    ctx.fillText(String(caption).slice(0, 66), 0, 28, bw - 48);
  }
  ctx.restore();
}

export function drawCodeCard(ctx, x, y, w, h, title, codeLines = [], activeLineIdx = -1, progress = 1.0, themeId = 'bytebytego_tech') {
  const th = getTheme(themeId);
  const p = clamp(progress);
  if (p <= 0.01) return;
  const s = easeOutCubic(p);

  ctx.save();
  ctx.globalAlpha = s;
  ctx.shadowColor = th.cardShadow; ctx.shadowBlur = 24;
  ctx.fillStyle = th.codeBg;
  ctx.strokeStyle = th.accent + 'aa'; ctx.lineWidth = 2.5;
  drawRoundedRect(ctx, x, y, w, h, 18);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0;

  // Window header + macOS dots
  ctx.fillStyle = 'rgba(255,255,255,0.06)';
  drawRoundedRect(ctx, x + 2, y + 2, w - 4, 42, [16, 16, 0, 0]);
  ctx.fill();
  ['#ef4444', '#f59e0b', '#10b981'].forEach((c, i) => {
    ctx.fillStyle = c;
    ctx.beginPath(); ctx.arc(x + 24 + i * 20, y + 23, 6, 0, Math.PI * 2); ctx.fill();
  });
  ctx.fillStyle = '#94a3b8';
  ctx.font = '700 17px "JetBrains Mono", monospace';
  ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.fillText(String(title || 'API PAYLOAD').slice(0, 34), x + 92, y + 23, w - 110);

  const lines = Array.isArray(codeLines) ? codeLines : [];
  let ly = y + 60;
  const lineH = Math.min(34, Math.max(24, (h - 74) / Math.max(1, lines.length)));
  lines.forEach((ln, idx) => {
    if (ly + 16 > y + h) return;
    if (idx === activeLineIdx) {
      ctx.fillStyle = 'rgba(56, 189, 248, 0.20)';
      drawRoundedRect(ctx, x + 12, ly - 4, w - 24, lineH, 8);
      ctx.fill();
    }
    ctx.fillStyle = '#64748b';
    ctx.font = '700 17px "JetBrains Mono", monospace';
    ctx.textAlign = 'right';
    ctx.fillText(String(idx + 1), x + 40, ly + lineH * 0.42);

    ctx.fillStyle = idx === activeLineIdx ? '#38bdf8' : th.codeText;
    ctx.textAlign = 'left';
    ctx.fillText(String(ln).slice(0, 56), x + 54, ly + lineH * 0.42, w - 70);
    ly += lineH;
  });
  ctx.restore();
}

export function drawBulletPanel(ctx, x, y, w, h, heading, bullets = [], accentColor = null, progress = 1.0, themeId = 'bytebytego_tech') {
  const th = getTheme(themeId);
  const col = accentColor || th.accent;
  const p = clamp(progress);
  if (p <= 0.01) return;

  ctx.save();
  ctx.globalAlpha = easeOutCubic(clamp(p * 2.0));
  ctx.fillStyle = th.cardBg;
  ctx.strokeStyle = th.isLight ? '#cbd5e1' : col + '55';
  ctx.lineWidth = 2.5;
  ctx.shadowColor = th.cardShadow; ctx.shadowBlur = 18;
  drawRoundedRect(ctx, x, y, w, h, 20);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0;

  ctx.fillStyle = col;
  ctx.font = '900 24px "SF Pro Display", Inter, sans-serif';
  ctx.textAlign = 'left'; ctx.textBaseline = 'top';
  ctx.fillText(String(heading || 'KEY POINTS').slice(0, 34), x + 26, y + 22, w - 52);

  const items = Array.isArray(bullets) ? bullets : [];
  let by = y + 64;
  const compact = items.length >= 3 || h < 270;
  const fPx = compact ? 19 : 21;
  const lineH = compact ? 25 : 28;
  const stepSpan = 1.0 / Math.max(1, items.length);
  items.forEach((bTxt, idx) => {
    const bp = easeOutCubic(prog(p, idx * stepSpan * 0.72, idx * stepSpan * 0.72 + 0.25));
    if (bp <= 0.01 || by > y + h - 26) return;
    ctx.save();
    ctx.globalAlpha = bp;
    ctx.translate(lerp(-18, 0, bp), 0);
    ctx.fillStyle = col;
    ctx.beginPath(); ctx.arc(x + 36, by + 12, 11.5, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.font = '900 14px "JetBrains Mono", monospace';
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(String(idx + 1), x + 36, by + 13);

    ctx.fillStyle = th.textPrimary;
    ctx.font = `600 ${fPx}px "SF Pro Display", Inter, sans-serif`;
    ctx.textAlign = 'left'; ctx.textBaseline = 'top';
    const wls = wrapTextLines(ctx, String(bTxt), Math.max(120, w - 92), 4);
    for (const wl of wls) {
      if (by + lineH * 0.7 > y + h - 14) break;
      ctx.fillText(wl, x + 62, by, w - 82);
      by += lineH;
    }
    by += compact ? 10 : 14;
    ctx.restore();
  });
  ctx.restore();
}

export function drawCinemaStat(ctx, x, y, bigText, subText = '', accentColor = '#f59e0b', progress = 1.0, align = 'left') {
  /**
   * Background-free Vox / Wendover / Netflix documentary kinetic typography:
   * BIG bold shadowed headline + clean accent rule + crisp subtitle — ZERO opaque boxes!
   */
  const p = easeOutCubic(clamp(progress));
  if (p <= 0.01) return;
  const cleanBig = String(bigText || '').replace(/^\s*(?:scene|chapter)\s*\d+\s*[:.\-—|]\s*/i, '').trim();
  const cleanSub = String(subText || '').replace(/^\s*(?:scene|chapter)\s*\d+\s*[:.\-—|]\s*/i, '').trim();
  if (!cleanBig) return;

  ctx.save();
  ctx.globalAlpha = p;
  const slideX = align === 'right' ? lerp(28, 0, p) : lerp(-28, 0, p);
  ctx.translate(slideX, 0);

  // Subtle vertical accent bar (no box background!)
  const barH = cleanSub ? 114 : 74;
  ctx.fillStyle = accentColor;
  ctx.shadowColor = accentColor;
  ctx.shadowBlur = 14;
  if (align === 'right') {
    drawRoundedRect(ctx, x + 12, y - 34, 7, barH, 4);
  } else if (align === 'left') {
    drawRoundedRect(ctx, x - 20, y - 34, 7, barH, 4);
  }
  ctx.fill();

  // BIG BOLD shadow-lifted foreground text (zero rectangle fill behind it!)
  ctx.shadowColor = 'rgba(0, 0, 0, 0.92)';
  ctx.shadowBlur = 22;
  ctx.shadowOffsetX = 0;
  ctx.shadowOffsetY = 5;
  ctx.textAlign = align;
  ctx.textBaseline = 'top';

  const bigFontSz = cleanBig.length <= 16 ? 76 : (cleanBig.length <= 26 ? 60 : 48);
  ctx.font = `900 ${bigFontSz}px "SF Pro Display", "Arial Black", Inter, sans-serif`;
  ctx.fillStyle = '#ffffff';
  const maxW = 820;
  ctx.fillText(cleanBig, x, y - 36, maxW);

  if (cleanSub) {
    ctx.shadowBlur = 16;
    ctx.font = '800 30px "SF Pro Display", Inter, sans-serif';
    ctx.fillStyle = accentColor;
    ctx.fillText(cleanSub, x, y + bigFontSz - 24, maxW);
  }
  ctx.restore();
}

export function drawMetricPill(ctx, cx, cy, value, label, accentColor = null, progress = 1.0, themeId = 'bytebytego_tech') {
  const th = getTheme(themeId);
  const col = accentColor || th.accent;
  const p = clamp(progress);
  if (p <= 0.01) return;
  const s = easeOutBack(p);
  const valStr = String(value || '').trim().slice(0, 24);
  const lblStr = String(label || '').trim().slice(0, 38);

  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(s, s);

  let valPx = 36;
  ctx.font = `900 ${valPx}px "JetBrains Mono", monospace`;
  let valW = ctx.measureText(valStr).width;
  while (valPx > 22 && valW > 380) {
    valPx -= 2;
    ctx.font = `900 ${valPx}px "JetBrains Mono", monospace`;
    valW = ctx.measureText(valStr).width;
  }
  ctx.font = '700 16px "SF Pro Display", Inter, sans-serif';
  const lblW = ctx.measureText(lblStr).width;
  const pillW = Math.max(330, Math.min(430, Math.max(valW, lblW) + 52));

  ctx.fillStyle = th.cardBg;
  ctx.strokeStyle = col; ctx.lineWidth = 3;
  ctx.shadowColor = th.cardShadow; ctx.shadowBlur = 18;
  drawRoundedRect(ctx, -pillW / 2, -52, pillW, 104, 18);
  ctx.fill(); ctx.stroke();
  ctx.shadowBlur = 0;

  ctx.fillStyle = col;
  ctx.font = `900 ${valPx}px "JetBrains Mono", monospace`;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(valStr, 0, -12, pillW - 28);

  ctx.fillStyle = th.textSecondary;
  ctx.font = '700 16px "SF Pro Display", Inter, sans-serif';
  ctx.fillText(lblStr, 0, 28, pillW - 28);
  ctx.restore();
}

// Real-World Natural Earth Geographic Camera Regions & City Coordinates (Lat, Lon)
export const GEO_REGIONS = {
  world: { lonMin: -155, lonMax: 165, latMin: -48, latMax: 72 },
  usa: { lonMin: -128, lonMax: -65, latMin: 22, latMax: 52 },
  california: { lonMin: -126.5, lonMax: -112.5, latMin: 31.5, latMax: 42.8 },
  europe: { lonMin: -12, lonMax: 34, latMin: 35, latMax: 61 },
  france: { lonMin: -6.5, lonMax: 10.5, latMin: 41.2, latMax: 51.8 },
  japan: { lonMin: 127, lonMax: 147, latMin: 30, latMax: 46 },
  china: { lonMin: 73, lonMax: 136, latMin: 17, latMax: 54 },
  india: { lonMin: 66, lonMax: 99, latMin: 6, latMax: 37 },
  east_asia: { lonMin: 98, lonMax: 149, latMin: 14, latMax: 50 },
  southeast_asia: { lonMin: 92, lonMax: 128, latMin: -8, latMax: 26 },
  middle_east: { lonMin: 26, lonMax: 66, latMin: 11, latMax: 43 },
  north_atlantic: { lonMin: -98, lonMax: 24, latMin: 22, latMax: 62 },
  indo_pacific: { lonMin: 55, lonMax: 155, latMin: -20, latMax: 50 },
};

export const GEO_CITIES = {
  'san francisco': [37.77, -122.42],
  'los angeles': [34.05, -118.24],
  'fresno': [36.74, -119.79],
  'bakersfield': [35.37, -119.02],
  'sacramento': [38.58, -121.49],
  'san jose': [37.34, -121.89],
  'las vegas': [36.17, -115.14],
  'new york': [40.71, -74.01],
  'washington': [38.91, -77.04],
  'washington dc': [38.91, -77.04],
  'boston': [42.36, -71.06],
  'chicago': [41.88, -87.63],
  'dallas': [32.78, -96.80],
  'houston': [29.76, -95.37],
  'miami': [25.76, -80.19],
  'seattle': [47.61, -122.33],
  'denver': [39.74, -104.99],
  'omaha': [41.26, -95.93],
  'promontory': [41.62, -112.55],
  'paris': [48.86, 2.35],
  'lyon': [45.76, 4.84],
  'marseille': [43.30, 5.37],
  'madrid': [40.42, -3.70],
  'barcelona': [41.39, 2.17],
  'london': [51.51, -0.13],
  'berlin': [52.52, 13.41],
  'munich': [48.14, 11.58],
  'zurich': [47.37, 8.54],
  'milan': [45.46, 9.19],
  'rome': [41.90, 12.50],
  'amsterdam': [52.37, 4.90],
  'eindhoven': [51.44, 5.47],
  'brussels': [50.85, 4.35],
  'vienna': [48.21, 16.37],
  'kyiv': [50.45, 30.52],
  'moscow': [55.76, 37.62],
  'istanbul': [41.01, 28.98],
  'tokyo': [35.68, 139.69],
  'osaka': [34.69, 135.50],
  'kyoto': [35.01, 135.77],
  'nagoya': [35.18, 136.91],
  'beijing': [39.90, 116.41],
  'shanghai': [31.23, 121.47],
  'shenzhen': [22.54, 114.06],
  'hong kong': [22.32, 114.17],
  'taipei': [25.03, 121.57],
  'hsinchu': [24.81, 120.97],
  'seoul': [37.57, 126.98],
  'singapore': [1.35, 103.82],
  'hanoi': [21.03, 105.85],
  'saigon': [10.82, 106.63],
  'ho chi minh': [10.82, 106.63],
  'bangkok': [13.76, 100.50],
  'delhi': [28.61, 77.21],
  'mumbai': [19.08, 72.88],
  'bengaluru': [12.97, 77.59],
  'ahmedabad': [23.02, 72.57],
  'chennai': [13.08, 80.27],
  'kolkata': [22.57, 88.36],
  'patna': [25.59, 85.14],
  'dubai': [25.20, 55.27],
  'riyadh': [24.71, 46.68],
  'cairo': [30.04, 31.24],
  'suez': [29.97, 32.55],
  'panama': [9.08, -79.68],
  'malacca': [2.20, 102.25],
  'hormuz': [26.57, 56.25],
  'sydney': [-33.87, 151.21],
};

function _mercY(latDeg) {
  const rad = clamp(latDeg, -78, 82) * (Math.PI / 180);
  return Math.log(Math.tan(Math.PI / 4 + rad / 2));
}

function _resolveGeoPoint(pt, projFn, x, y, w, h) {
  if (typeof pt === 'string') {
    const key = pt.trim().toLowerCase();
    const hit = GEO_CITIES[key] || Object.entries(GEO_CITIES).find(([k]) => key.includes(k) || k.includes(key))?.[1];
    if (hit) return projFn(hit[1], hit[0]);
    return null;
  }
  if (Array.isArray(pt) && pt.length >= 2) {
    const a = Number(pt[0]);
    const b = Number(pt[1]);
    if (!Number.isFinite(a) || !Number.isFinite(b)) return null;
    // Normalized legacy [0..1, 0..1] vs real [lat, lon]
    if (a >= 0 && a <= 1 && b >= 0 && b <= 1) {
      return [x + a * w, y + b * h];
    }
    // Convention: [lat, lon] where |lat| <= 90
    if (Math.abs(a) <= 90 && Math.abs(b) <= 180) {
      return projFn(b, a);
    }
  }
  if (pt && typeof pt === 'object' && pt.lat != null && pt.lon != null) {
    return projFn(Number(pt.lon), Number(pt.lat));
  }
  return null;
}

export function drawWorldMapStage(ctx, x, y, w, h, routes = [], pins = [], progress = 1.0, t = 0, themeId = 'wendover_geo', opts = {}) {
  const th = getTheme(themeId);
  const p = easeOutCubic(clamp(progress));
  const regionKey = String((opts && opts.region) || 'world').toLowerCase().trim();
  const baseBounds = (opts && opts.bounds) || GEO_REGIONS[regionKey] || GEO_REGIONS.world;

  // Smooth documentary camera zoom into target geographic region!
  const zoomFrom = Number((opts && opts.zoomFrom) ?? 1.0);
  const zoomTo = Number((opts && opts.zoomTo) ?? 1.10);
  const camZoom = lerp(zoomFrom, zoomTo, p);

  const lonC = (baseBounds.lonMin + baseBounds.lonMax) * 0.5;
  const myMin0 = _mercY(baseBounds.latMin);
  const myMax0 = _mercY(baseBounds.latMax);
  const myC = (myMin0 + myMax0) * 0.5;

  const lonSpan = (baseBounds.lonMax - baseBounds.lonMin) / Math.max(0.5, camZoom);
  const mySpan = (myMax0 - myMin0) / Math.max(0.5, camZoom);

  // Preserve true Mercator aspect ratio cleanly inside (w, h)
  const radLonSpan = lonSpan * (Math.PI / 180);
  const scale = Math.min(w / Math.max(0.01, radLonSpan), h / Math.max(0.01, mySpan)) * 0.94;
  const cx = x + w * 0.5;
  const cy = y + h * 0.5;

  const project = (lon, lat) => [
    cx + ((lon - lonC) * (Math.PI / 180)) * scale,
    cy - (_mercY(lat) - myC) * scale,
  ];

  ctx.save();
  // Rich cartographic ocean bathymetry gradient
  const ocean = ctx.createRadialGradient(cx, cy, Math.min(w, h) * 0.1, cx, cy, Math.max(w, h) * 0.75);
  if (th.isLight) {
    ocean.addColorStop(0, '#dbeafe');
    ocean.addColorStop(1, '#bfdbfe');
  } else {
    ocean.addColorStop(0, '#0f213b');
    ocean.addColorStop(0.65, '#091528');
    ocean.addColorStop(1, '#050c19');
  }
  ctx.fillStyle = ocean;
  ctx.strokeStyle = th.accent + '66';
  ctx.lineWidth = 2.5;
  drawRoundedRect(ctx, x, y, w, h, 20);
  ctx.fill();
  ctx.stroke();
  ctx.clip();

  // Real Latitude / Longitude Graticule Lines
  const degStep = lonSpan < 25 ? 2 : (lonSpan < 75 ? 5 : 15);
  ctx.strokeStyle = th.isLight ? 'rgba(71,85,105,0.16)' : 'rgba(148,163,184,0.11)';
  ctx.lineWidth = 1.1;
  for (let lon = Math.floor(baseBounds.lonMin / degStep) * degStep; lon <= baseBounds.lonMax + degStep; lon += degStep) {
    const [px] = project(lon, 0);
    if (px >= x - 2 && px <= x + w + 2) {
      ctx.beginPath(); ctx.moveTo(px, y); ctx.lineTo(px, y + h); ctx.stroke();
    }
  }
  for (let lat = Math.floor(baseBounds.latMin / degStep) * degStep; lat <= baseBounds.latMax + degStep; lat += degStep) {
    const [, py] = project(0, lat);
    if (py >= y - 2 && py <= y + h + 2) {
      ctx.beginPath(); ctx.moveTo(x, py); ctx.lineTo(x + w, py); ctx.stroke();
    }
  }

  // Country highlight lookup
  const hlCountries = new Set(
    (Array.isArray(opts && opts.highlightCountries) ? opts.highlightCountries : []).map((s) => String(s).toLowerCase().trim())
  );
  const hlStates = new Set(
    (Array.isArray(opts && opts.highlightStates) ? opts.highlightStates : []).map((s) => String(s).toLowerCase().trim())
  );

  // Render REAL Natural Earth 110m World Countries (176 accurate coastlines & borders!)
  for (let ci = 0; ci < WORLD_COUNTRIES.length; ci++) {
    const c = WORLD_COUNTRIES[ci];
    const cLow = c.n.toLowerCase();
    const idLow = String(c.id || '').toLowerCase();
    const isHl = hlCountries.has(cLow) || hlCountries.has(idLow) ||
      (cLow.includes('united states') && (hlCountries.has('usa') || hlCountries.has('us') || hlCountries.has('united states')));

    ctx.fillStyle = isHl
      ? (th.isLight ? 'rgba(245, 158, 11, 0.34)' : 'rgba(245, 158, 11, 0.28)')
      : (th.isLight ? '#cbd5e1' : '#1b2c46');
    ctx.strokeStyle = isHl
      ? th.accent
      : (th.isLight ? '#94a3b8' : 'rgba(148, 178, 214, 0.36)');
    ctx.lineWidth = isHl ? 2.2 : 1.15;

    for (let ri = 0; ri < c.p.length; ri++) {
      const ring = c.p[ri];
      ctx.beginPath();
      for (let pi = 0; pi < ring.length; pi++) {
        const [px, py] = project(ring[pi][0], ring[pi][1]);
        if (pi === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
  }

  // Render REAL US State Borders whenever camera views USA / California / North America!
  const showUsStates = Boolean(
    (opts && opts.showUsStates) ||
    regionKey === 'usa' ||
    regionKey === 'california' ||
    hlStates.size > 0 ||
    (baseBounds.lonMin >= -135 && baseBounds.lonMax <= -55 && baseBounds.latMin >= 18)
  );
  if (showUsStates && Array.isArray(US_STATES)) {
    for (let si = 0; si < US_STATES.length; si++) {
      const st = US_STATES[si];
      const isStHl = hlStates.has(st.n.toLowerCase()) || hlStates.has(String(st.id || '').toLowerCase());
      ctx.fillStyle = isStHl ? 'rgba(239, 68, 68, 0.36)' : 'rgba(30, 50, 78, 0.25)';
      ctx.strokeStyle = isStHl ? '#fbbf24' : 'rgba(148, 178, 214, 0.32)';
      ctx.lineWidth = isStHl ? 2.6 : 1.0;
      for (let ri = 0; ri < st.p.length; ri++) {
        const ring = st.p[ri];
        ctx.beginPath();
        for (let pi = 0; pi < ring.length; pi++) {
          const [px, py] = project(ring[pi][0], ring[pi][1]);
          if (pi === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.closePath();
        if (isStHl) ctx.fill();
        ctx.stroke();
      }
    }
  }

  // Animated great-circle routes (supports real city names, [lat, lon], or legacy normalized coords!)
  const isCompactMap = w < 780;
  const safeRoutes = Array.isArray(routes) ? routes.filter((r) => r && r.from != null && r.to != null) : [];
  safeRoutes.forEach((rt, idx) => {
    const rp = easeOutCubic(prog(p, idx * 0.14, idx * 0.14 + 0.54));
    if (rp <= 0.01) return;
    const p0 = _resolveGeoPoint(rt.from, project, x, y, w, h);
    const p1 = _resolveGeoPoint(rt.to, project, x, y, w, h);
    if (!p0 || !p1) return;
    const dist = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
    const curve = rt.curveOffset != null ? Number(rt.curveOffset) : -Math.min(72, dist * 0.16);
    const showRtLabel = (!isCompactMap && dist > 140) ? (rt.label || '') : '';
    drawLabeledArrow(ctx, p0[0], p0[1], p1[0], p1[1], showRtLabel, rt.col || th.accent, rp, t + idx * 0.35, themeId, { curveOffset: curve, lineWidth: isCompactMap ? 4.0 : 5.0 });
  });

  // Pulsing real geographic city/hub pins with collision-avoided editorial pill labels
  const placedLabels = [];
  const safePins = Array.isArray(pins) ? pins.filter((pn) => pn && (pn.pos != null || pn.city != null || pn.lat != null)) : [];
  safePins.forEach((pin, idx) => {
    const pp = easeOutBack(prog(p, 0.15 + idx * 0.11, 0.38 + idx * 0.11));
    if (pp <= 0.01) return;
    const rawPt = pin.pos != null ? pin.pos : (pin.city != null ? pin.city : { lat: pin.lat, lon: pin.lon });
    const pt = _resolveGeoPoint(rawPt, project, x, y, w, h);
    if (!pt) return;
    const [px, py] = pt;
    const pinCol = pin.col || th.danger;
    const pulse = 1 + 0.35 * Math.sin(t * 4.5 + idx);
    ctx.strokeStyle = pinCol; ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.arc(px, py, (isCompactMap ? 11 : 14) * pulse * pp, 0, Math.PI * 2); ctx.stroke();
    drawGlowCircle(ctx, px, py, (isCompactMap ? 6 : 7.5) * pp, pinCol, 1.0, isCompactMap ? 18 : 24);
    const labelTxt = String(pin.label || (typeof pin.city === 'string' ? pin.city.toUpperCase() : '')).trim();
    if (labelTxt) {
      ctx.font = isCompactMap ? '800 14px "JetBrains Mono", monospace' : '800 17px "JetBrains Mono", monospace';
      const tw = ctx.measureText(labelTxt).width;
      const bw = tw + (isCompactMap ? 16 : 22), bh = isCompactMap ? 24 : 28;
      const candOffsets = [
        [0, -38],
        [0, 18],
        [bw * 0.55 + 14, -12],
        [-bw * 0.55 - 14, -12],
      ];
      let bestLx = clamp(px - bw / 2, x + 10, x + w - bw - 10);
      let bestLy = clamp(py - 38, y + 10, y + h - bh - 10);
      for (const [ox, oy] of candOffsets) {
        const lx = clamp(px + ox - bw / 2, x + 10, x + w - bw - 10);
        const ly = clamp(py + oy, y + 10, y + h - bh - 10);
        const collides = placedLabels.some((b) => !(lx + bw + 4 < b[0] || lx > b[0] + b[2] + 4 || ly + bh + 4 < b[1] || ly > b[1] + b[3] + 4));
        if (!collides) {
          bestLx = lx; bestLy = ly;
          break;
        }
      }
      placedLabels.push([bestLx, bestLy, bw, bh]);
      ctx.fillStyle = 'rgba(7, 14, 28, 0.90)';
      ctx.strokeStyle = pinCol;
      ctx.lineWidth = 1.6;
      drawRoundedRect(ctx, bestLx, bestLy, bw, bh, 8);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#ffffff';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(labelTxt, bestLx + bw / 2, bestLy + bh / 2 + 1);
    }
  });

  // Subtle compass / region stamp in bottom-left corner of map
  if (opts && opts.mapCaption) {
    const cap = String(opts.mapCaption).toUpperCase();
    ctx.font = '800 15px "JetBrains Mono", monospace';
    const cw = ctx.measureText(cap).width + 24;
    ctx.fillStyle = 'rgba(7, 14, 28, 0.80)';
    drawRoundedRect(ctx, x + 16, y + h - 42, cw, 28, 7);
    ctx.fill();
    ctx.fillStyle = th.accent;
    ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
    ctx.fillText(cap, x + 28, y + h - 27);
  }
  ctx.restore();
}

export function createMotionHelpers(sfxCollector, durationSec, defaultThemeId = 'blue3brown_science', runtimeOpts = {}) {
  const defTh = defaultThemeId || 'blue3brown_science';
  const showTitleBanner = Boolean(runtimeOpts && runtimeOpts.showTitleBanner === true);
  const backdropImg = (runtimeOpts && runtimeOpts.backdropImage) || null;
  const threeOverlayFn = (runtimeOpts && typeof runtimeOpts.renderThreeOverlay === 'function')
    ? runtimeOpts.renderThreeOverlay
    : null;
  return {
    clamp,
    lerp,
    prog,
    easeOutCubic,
    easeInOutCubic,
    easeOutBack,
    easeOutElastic,
    CHANNEL_THEMES,
    GEO_REGIONS,
    GEO_CITIES,
    hasBackdrop: Boolean(backdropImg),
    backdropImage: backdropImg,
    getTheme: (themeId) => getTheme(themeId || defTh),
    wrapTextLines,
    drawStudioBackdrop,
    drawNanoBananaBackdrop: (ctx, W, H, t, u = 0, opts = {}) =>
      drawNanoBananaBackdrop(ctx, W, H, t, u, backdropImg, opts),
    drawThreeParallaxLayer: (ctx, W, H, t, u = 0) => {
      if (threeOverlayFn) threeOverlayFn(ctx, W, H, t, u);
    },
    drawChannelBackdrop: (ctx, W, H, t, themeId, u = 0) =>
      drawChannelBackdrop(ctx, W, H, t, themeId || defTh, backdropImg, u, threeOverlayFn),
    drawTitleBanner: (ctx, W, title, subtitle = '', progress = 1.0, themeId = null, badgeNum = '') => {
      if (!showTitleBanner) return;
      drawTitleBanner(ctx, W, title, subtitle, progress, themeId || defTh, badgeNum);
    },
    drawDiagramBox: (ctx, x, y, w, h, title, lines = [], accentColor = null, progress = 1.0, themeId = null) =>
      drawDiagramBox(ctx, x, y, w, h, title, lines, accentColor, progress, themeId || defTh),
    drawLabeledArrow: (ctx, x1, y1, x2, y2, label = '', color = null, progress = 1.0, t = 0, themeId = null, opts = {}) =>
      drawLabeledArrow(ctx, x1, y1, x2, y2, label, color, progress, t, themeId || defTh, opts),
    drawFormulaCard: (ctx, cx, cy, formulaText, caption = '', accentColor = null, progress = 1.0, themeId = null) =>
      drawFormulaCard(ctx, cx, cy, formulaText, caption, accentColor, progress, themeId || defTh),
    drawCodeCard: (ctx, x, y, w, h, title, codeLines = [], activeLineIdx = -1, progress = 1.0, themeId = null) =>
      drawCodeCard(ctx, x, y, w, h, title, codeLines, activeLineIdx, progress, themeId || defTh),
    drawBulletPanel: (ctx, x, y, w, h, heading, bullets = [], accentColor = null, progress = 1.0, themeId = null) =>
      drawBulletPanel(ctx, x, y, w, h, heading, bullets, accentColor, progress, themeId || defTh),
    drawMetricPill: (ctx, cx, cy, value, label, accentColor = null, progress = 1.0, themeId = null) =>
      drawMetricPill(ctx, cx, cy, value, label, accentColor, progress, themeId || defTh),
    drawCinemaStat: (ctx, x, y, bigText, subText = '', accentColor = null, progress = 1.0, align = 'left') =>
      drawCinemaStat(ctx, x, y, bigText, subText, accentColor || getTheme(defTh).accent, progress, align),
    drawWorldMapStage: (ctx, x, y, w, h, routes = [], pins = [], progress = 1.0, t = 0, themeId = null, opts = {}) =>
      drawWorldMapStage(ctx, x, y, w, h, routes, pins, progress, t, themeId || defTh, opts),
    drawRoundedRect,
    drawGlowCircle,
    drawArrowHead,
    evalCubic,
    drawFlowCurve,
    drawParticleBurst,
    drawBattery,
    drawLightBulb,
    drawServerNode,
    drawStampBadge,
    emitSfx: (tOrU, sfxName, gain = 0.85, isNormalized = false) => {
      const tSec = isNormalized ? clamp(Number(tOrU)) * durationSec : Number(tOrU);
      if (Number.isFinite(tSec) && tSec >= 0 && tSec <= durationSec + 0.2) {
        sfxCollector.push({ t: Number(tSec.toFixed(3)), sfx: String(sfxName || 'pop'), gain: Number(gain || 0.85) });
      }
    },
  };
}

function getDynamicLabels(spec) {
  const md = (spec && typeof spec.motion_data === 'object' && spec.motion_data) || {};
  const steps = Array.isArray(spec.tutorial_steps) && spec.tutorial_steps.length >= 2
    ? spec.tutorial_steps
    : ['INPUT SOURCE', 'CORE MECHANISM', 'FINAL OUTPUT'];
  const themeId = String(spec.channel_visual_theme || md.theme || 'blue3brown_science');
  const th = getTheme(themeId);
  const bullets = Array.isArray(md.bullets) && md.bullets.length >= 2
    ? md.bullets.slice(0, 4).map((b) => String(b).slice(0, 64))
    : [
        String(steps[0] || 'Request enters pipeline'),
        String(steps[1] || 'Core logic verifies state'),
        String(steps[2] || 'Guaranteed atomic output'),
      ];
  const codeLines = Array.isArray(md.code_lines) && md.code_lines.length >= 2
    ? md.code_lines.slice(0, 5).map((c) => String(c).slice(0, 56))
    : [
        `POST /api/v1/execute`,
        `Key: ${String(steps[0] || 'IDEMPOTENCY').toLowerCase().replace(/\s+/g, '_')}`,
        `Status: 200 OK · Verified`,
      ];
  return {
    themeId,
    theme: th,
    sceneNum: spec.scene_index ? String(spec.scene_index).padStart(2, '0') : '01',
    headline: String(md.headline || spec.callout || spec.chapter_label || 'VISUAL BREAKDOWN').slice(0, 46),
    subline: String(md.subline || spec.chapter_label || '').slice(0, 62),
    equation: String(md.equation || '').slice(0, 46),
    bullets,
    codeLines,
    steps: [
      String(steps[0] || 'STEP 01').slice(0, 24),
      String(steps[1] || 'STEP 02').slice(0, 24),
      String(steps[2] || 'STEP 03').slice(0, 24),
    ],
    metrics: Array.isArray(md.metrics) && md.metrics.length >= 2
      ? md.metrics.slice(0, 4)
      : [
          { label: steps[0] || 'FAST PATH', value: '99.9%', pct: 0.94, color: th.accent },
          { label: steps[1] || 'BASELINE', value: '58%', pct: 0.58, color: th.secondary },
          { label: steps[2] || 'BOTTLENECK', value: '18%', pct: 0.18, color: th.danger },
        ],
    mythText: String(md.myth_text || steps[0] || 'COMMON ASSUMPTION').slice(0, 36),
    truthText: String(md.truth_text || steps[2] || 'REAL MECHANISM').slice(0, 36),
    accent: (Array.isArray(spec.palette) && spec.palette[0]) || th.accent,
    secondary: (Array.isArray(spec.palette) && spec.palette[1]) || th.secondary,
  };
}

/**
 * Builds one of 8 genuinely high-motion, continuously animated Canvas 2D + 3D-projected
 * visual choreographies with deterministic frame-accurate SFX cues.
 */
function _inferGeoMapConfig(spec) {
  const sceneBlob = `${spec.chapter_label || ''} ${spec.callout || ''} ${(spec.motion_data && spec.motion_data.headline) || ''} ${(spec.motion_data && Array.isArray(spec.motion_data.bullets) ? spec.motion_data.bullets.join(' ') : '')}`.toLowerCase();
  const fullBlob = `${sceneBlob} ${(spec.motion_data && spec.motion_data.truth_text) || ''}`.toLowerCase();
  const match = (keys) => keys.some((k) => sceneBlob.includes(k)) || (!sceneBlob.trim() && keys.some((k) => fullBlob.includes(k)));
  if (match(['california', 'central valley', 'fresno', 'bakersfield', 'san francisco', 'los angeles', 'cahsr', 'viaduct'])) {
    return {
      region: 'california',
      highlightStates: ['California'],
      routes: [
        { from: 'San Francisco', to: 'Fresno', col: '#f59e0b', label: 'CENTRAL VALLEY' },
        { from: 'Fresno', to: 'Los Angeles', col: '#ef4444', label: 'LA CORRIDOR' },
      ],
      pins: [
        { city: 'San Francisco', label: 'SAN FRANCISCO', col: '#38bdf8' },
        { city: 'Fresno', label: 'FRESNO', col: '#f59e0b' },
        { city: 'Los Angeles', label: 'LOS ANGELES', col: '#ef4444' },
      ],
      mapCaption: 'CALIFORNIA',
    };
  }
  if (match(['high-speed rail', 'rail', 'interstate', 'transcontinental', 'amtrak', 'u.s.', 'united states', 'america'])) {
    return {
      region: 'usa',
      highlightCountries: ['United States of America'],
      highlightStates: ['California', 'New York'],
      routes: [
        { from: 'San Francisco', to: 'Los Angeles', col: '#ef4444', label: 'CAHSR' },
        { from: 'Boston', to: 'Washington DC', col: '#38bdf8', label: 'NE CORRIDOR' },
        { from: 'San Francisco', to: 'Omaha', col: '#f59e0b', label: 'TRANSCONTINENTAL' },
      ],
      pins: [
        { city: 'San Francisco', label: 'SAN FRANCISCO', col: '#f59e0b' },
        { city: 'Los Angeles', label: 'LOS ANGELES', col: '#ef4444' },
        { city: 'Chicago', label: 'CHICAGO', col: '#14b8a6' },
        { city: 'New York', label: 'NEW YORK', col: '#38bdf8' },
      ],
      mapCaption: 'UNITED STATES',
    };
  }
  if (match(['europe', 'france', 'spain', 'tgv', 'swiss', 'alps', 'paris', 'madrid'])) {
    return {
      region: 'europe',
      highlightCountries: ['France', 'Spain', 'Switzerland', 'Germany', 'Italy'],
      routes: [
        { from: 'Paris', to: 'Lyon', col: '#14b8a6', label: 'TGV · $22M/MI' },
        { from: 'Madrid', to: 'Barcelona', col: '#f59e0b', label: 'AVE · $29M/MI' },
        { from: 'Zurich', to: 'Milan', col: '#38bdf8', label: 'GOTTHARD' },
      ],
      pins: [
        { city: 'Paris', label: 'PARIS', col: '#14b8a6' },
        { city: 'Madrid', label: 'MADRID', col: '#f59e0b' },
        { city: 'Zurich', label: 'ZURICH', col: '#38bdf8' },
      ],
      mapCaption: 'EUROPE',
    };
  }
  if (match(['japan', 'shinkansen', 'tokyo', 'osaka'])) {
    return {
      region: 'japan',
      highlightCountries: ['Japan'],
      routes: [{ from: 'Tokyo', to: 'Osaka', col: '#14b8a6', label: 'SHINKANSEN' }],
      pins: [
        { city: 'Tokyo', label: 'TOKYO', col: '#14b8a6' },
        { city: 'Osaka', label: 'OSAKA', col: '#38bdf8' },
      ],
      mapCaption: 'JAPAN',
    };
  }
  if (match(['india', 'mumbai', 'delhi'])) {
    return {
      region: 'india',
      highlightCountries: ['India'],
      routes: [
        { from: 'Mumbai', to: 'Ahmedabad', col: '#f59e0b', label: 'HSR CORRIDOR' },
        { from: 'Delhi', to: 'Mumbai', col: '#14b8a6', label: 'WESTERN FREIGHT' },
      ],
      pins: [
        { city: 'Delhi', label: 'DELHI', col: '#38bdf8' },
        { city: 'Mumbai', label: 'MUMBAI', col: '#f59e0b' },
        { city: 'Bengaluru', label: 'BENGALURU', col: '#14b8a6' },
      ],
      mapCaption: 'INDIA',
    };
  }
  if (match(['nvidia', 'taiwan', 'tsmc', 'chip'])) {
    return {
      region: 'world',
      highlightCountries: ['United States of America', 'Taiwan', 'Netherlands', 'Japan'],
      routes: [
        { from: 'San Jose', to: 'Taipei', col: '#f59e0b', label: 'DESIGN → FAB' },
        { from: 'Eindhoven', to: 'Taipei', col: '#38bdf8', label: 'ASML EUV' },
      ],
      pins: [
        { city: 'San Jose', label: 'SILICON VALLEY', col: '#14b8a6' },
        { city: 'Eindhoven', label: 'ASML', col: '#38bdf8' },
        { city: 'Taipei', label: 'TSMC TAIWAN', col: '#ef4444' },
      ],
      mapCaption: 'GLOBAL SUPPLY CHAIN',
    };
  }
  return {
    region: 'world',
    highlightCountries: ['United States of America', 'France', 'Japan'],
    routes: [
      { from: 'New York', to: 'Paris', col: '#f59e0b', label: 'NORTH ATLANTIC' },
      { from: 'Paris', to: 'Tokyo', col: '#14b8a6', label: 'EURASIA' },
    ],
    pins: [
      { city: 'New York', label: 'USA', col: '#f59e0b' },
      { city: 'Paris', label: 'EUROPE', col: '#14b8a6' },
      { city: 'Tokyo', label: 'JAPAN', col: '#38bdf8' },
    ],
    mapCaption: 'GLOBAL MAP',
  };
}

export function buildMotionCanvasScene(spec, runtimeOpts = {}) {
  const durationSec = Math.max(1.0, Number(spec.duration_sec || 8.0));
  const variant = String(spec.motion_variant || spec.set_variant || 'system_architecture_flow');
  const lbl = getDynamicLabels(spec);
  const showBanner = Boolean(spec.show_callout === true);
  const backdropImg = (runtimeOpts && runtimeOpts.backdropImage) || null;
  const threeOverlayFn = (runtimeOpts && typeof runtimeOpts.renderThreeOverlay === 'function')
    ? runtimeOpts.renderThreeOverlay
    : null;
  const topY = showBanner ? 190 : 72;
  const sfxEvents = [];
  const addU = (uPos, sfx, gain = 0.85) => {
    sfxEvents.push({ t: Number((clamp(uPos) * durationSec).toFixed(3)), sfx, gain });
  };

  let renderVirtual = null;

  if (variant === 'bytebytego_architecture') {
    // ByteByteGo / Fireship signature clean whiteboard multi-node flow + crossed-out naive path + code payload + modular equation!
    addU(0.04, 'pop', 0.72);
    addU(0.20, 'whoosh', 0.68);
    addU(0.36, 'pop', 0.78);
    addU(0.56, 'whoosh', 0.70);
    addU(0.76, 'chime', 0.82);

    renderVirtual = (ctx, W, H, t, u) => {
      const thId = 'bytebytego_tech';
      const th = getTheme(thId);
      drawChannelBackdrop(ctx, W, H, t, thId, backdropImg, u, threeOverlayFn);
      if (showBanner) drawTitleBanner(ctx, W, lbl.headline, lbl.subline, prog(u, 0.0, 0.06), thId);

      const r1Y = showBanner ? 195 : 108;
      const r2Y = showBanner ? 520 : 458;
      // Row 1: 3 progressive architecture blocks + animated labeled arrows
      drawDiagramBox(ctx, 84, r1Y, 450, 285, lbl.steps[0], [lbl.bullets[0] || 'Client initiates request'], th.accent, prog(u, 0.03, 0.18), thId);
      drawLabeledArrow(ctx, 538, r1Y + 142, 728, r1Y + 142, 'REQUEST', th.accent, prog(u, 0.16, 0.34), t, thId);

      drawDiagramBox(ctx, 734, r1Y, 450, 285, lbl.steps[1], [lbl.bullets[1] || 'Core layer validates & routes'], th.purple, prog(u, 0.24, 0.42), thId);
      drawLabeledArrow(ctx, 1188, r1Y + 142, 1378, r1Y + 142, 'VERIFIED', th.secondary, prog(u, 0.40, 0.58), t, thId);

      drawDiagramBox(ctx, 1384, r1Y, 450, 285, lbl.steps[2], [lbl.bullets[2] || 'Atomic commit & response'], th.secondary, prog(u, 0.48, 0.66), thId);

      // Row 2: Live Code / Payload Card (left) + Progressive Bullet Takeaways (right)
      const activeLn = Math.floor(u * Math.max(1, lbl.codeLines.length)) % Math.max(1, lbl.codeLines.length);
      drawCodeCard(ctx, 84, r2Y, 820, 350, `${lbl.steps[0]} · LIVE TRACE`, lbl.codeLines, activeLn, prog(u, 0.14, 0.34), thId);
      drawBulletPanel(ctx, 944, r2Y, 890, 350, 'HOW IT WORKS STEP-BY-STEP', lbl.bullets, th.accent, prog(u, 0.22, 0.80), thId);

      // Bottom modular equation lockup (ByteByteGo signature synthesis strip!)
      const eqText = lbl.equation || `${lbl.steps[0]}  +  ${lbl.steps[1]}  =  ${lbl.steps[2]}`;
      drawFormulaCard(ctx, W / 2, 940, eqText, '', th.accent, prog(u, 0.58, 0.78), thId);
    };
  } else if (variant === 'finance_waterfall_math') {
    // Plain Bagel / Money & Macro / Whiteboard Finance: crisp editorial chart + bold $ math + formula card!
    addU(0.05, 'pop', 0.72);
    addU(0.28, 'tick', 0.62);
    addU(0.55, 'tick', 0.62);
    addU(0.76, 'chime', 0.85);

    renderVirtual = (ctx, W, H, t, u) => {
      const thId = 'plain_bagel_finance';
      const th = getTheme(thId);
      drawChannelBackdrop(ctx, W, H, t, thId, backdropImg, u, threeOverlayFn);
      if (showBanner) drawTitleBanner(ctx, W, lbl.headline, lbl.subline, prog(u, 0.0, 0.06), thId);

      // Left main animated financial chart panel
      const gx = 84, gy = topY, gw = 1040, gh = showBanner ? 640 : 755;
      ctx.save();
      ctx.fillStyle = backdropImg ? 'rgba(9, 20, 35, 0.82)' : th.cardBg;
      ctx.strokeStyle = th.cardBorder; ctx.lineWidth = 2.5;
      drawRoundedRect(ctx, gx, gy, gw, gh, 22);
      ctx.fill(); ctx.stroke();

      const drawP = easeOutCubic(prog(u, 0.06, 0.82));
      const padL = 74, padB = 72, padT = 56, padR = 46;
      const cx0 = gx + padL, cy0 = gy + gh - padB, cw = gw - padL - padR, ch = gh - padT - padB;
      ctx.strokeStyle = 'rgba(148,163,184,0.18)'; ctx.lineWidth = 1.5;
      for (let i = 0; i <= 4; i++) {
        const y = cy0 - (ch * i) / 4;
        ctx.beginPath(); ctx.moveTo(cx0, y); ctx.lineTo(cx0 + cw, y); ctx.stroke();
      }
      ctx.strokeStyle = 'rgba(148,163,184,0.5)'; ctx.lineWidth = 3.5; ctx.setLineDash([10, 8]);
      ctx.beginPath(); ctx.moveTo(cx0, cy0); ctx.lineTo(cx0 + cw * drawP, cy0 - ch * 0.34 * drawP); ctx.stroke();
      ctx.setLineDash([]);

      const pts = [];
      for (let s = 0; s <= Math.max(2, Math.floor(48 * drawP)); s++) {
        const f = s / 48;
        pts.push([cx0 + f * cw, cy0 - (Math.pow(f, 2.2) * 0.88 + f * 0.08) * ch]);
      }
      ctx.strokeStyle = th.accent; ctx.lineWidth = 6.5; ctx.shadowColor = th.accent; ctx.shadowBlur = 18;
      ctx.beginPath();
      pts.forEach(([px, py], i) => (i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)));
      ctx.stroke(); ctx.shadowBlur = 0;
      const tip = pts[pts.length - 1];
      drawGlowCircle(ctx, tip[0], tip[1], 10, th.secondary, 1.0, 28);
      ctx.restore();

      const curVal = Math.round(10000 * Math.pow(1.10, drawP * 30));
      drawMetricPill(ctx, gx + 235, gy + 100, `$${curVal.toLocaleString('en-US')}`, lbl.steps[0], th.secondary, prog(u, 0.04, 0.16), thId);

      // Right breakdown bullets + comparison boxes
      const rH1 = showBanner ? 405 : 485;
      drawBulletPanel(ctx, 1160, gy, 676, rH1, 'THE VISUAL MATH', lbl.bullets, th.accent, prog(u, 0.14, 0.74), thId);
      drawDiagramBox(ctx, 1160, gy + rH1 + 28, 676, gh - rH1 - 28, lbl.steps[2], [lbl.truthText], th.secondary, prog(u, 0.42, 0.62), thId);

      const eqText = lbl.equation || 'FV = PMT × ((1 + r)^n − 1) / r';
      drawFormulaCard(ctx, W / 2, 948, eqText, '', th.secondary, prog(u, 0.54, 0.76), thId);
    };
  } else if (variant === 'geopolitics_map_essay') {
    // Wendover Productions / PolyMatter / RealLifeLore: REAL Natural Earth vector map OR Hybrid Nano Banana cinema + overlays!
    addU(0.05, 'whoosh', 0.72);
    addU(0.30, 'pop', 0.75);
    addU(0.58, 'tick', 0.65);
    addU(0.78, 'chime', 0.80);

    const geoCfg = _inferGeoMapConfig(spec);

    renderVirtual = (ctx, W, H, t, u) => {
      const thId = 'wendover_geo';
      const th = getTheme(thId);
      drawChannelBackdrop(ctx, W, H, t, thId, backdropImg, u, threeOverlayFn);
      if (showBanner) drawTitleBanner(ctx, W, lbl.headline, lbl.subline, prog(u, 0.0, 0.06), thId);

      // Clean documentary typography WITHOUT chunky dark boxes / KEY FACTS / KEY TAKEAWAY tiles!
      const heroStat = lbl.headline || lbl.steps[0];
      const heroSub = (lbl.bullets && lbl.bullets[0] && lbl.bullets[0].length <= 54) ? lbl.bullets[0] : (geoCfg.mapCaption || '');

      if (backdropImg) {
        // Full-bleed Nano Banana + Three.js 3D depth: BIG bold borderless typography in top-left + clean locator map in bottom-right!
        drawCinemaStat(ctx, 92, showBanner ? 225 : 108, heroStat, heroSub, th.accent, prog(u, 0.06, 0.28), 'left');
        drawWorldMapStage(ctx, 1320, 560, 535, 365, geoCfg.routes, geoCfg.pins, prog(u, 0.16, 0.80), t, thId, {
          region: geoCfg.region,
          highlightCountries: geoCfg.highlightCountries,
          highlightStates: geoCfg.highlightStates,
          zoomFrom: 1.0,
          zoomTo: 1.14,
          mapCaption: geoCfg.mapCaption,
        });
      } else {
        // Full-bleed Real Natural Earth Vector Map Stage (NO opaque side boxes, NO Key Takeaway cards!)
        const mapY = showBanner ? 175 : 36;
        const mapH = showBanner ? 820 : 948;
        drawWorldMapStage(ctx, 44, mapY, 1832, mapH, geoCfg.routes, geoCfg.pins, prog(u, 0.04, 0.82), t, thId, {
          region: geoCfg.region,
          highlightCountries: geoCfg.highlightCountries,
          highlightStates: geoCfg.highlightStates,
          zoomFrom: 1.0,
          zoomTo: 1.15,
          mapCaption: '',
        });
        // Bold background-free documentary caption floating cleanly in lower-left open ocean margin!
        drawCinemaStat(ctx, 108, mapY + mapH - 135, heroStat, heroSub, th.accent, prog(u, 0.10, 0.34), 'left');
      }
    };
  } else if (variant === 'circuit_poynting_field') {
    addU(0.06, 'whoosh', 0.65);
    addU(0.32, 'switch_snap', 0.95);
    addU(0.35, 'spark_burst', 0.80);
    addU(0.42, 'hum_swell', 0.65);
    addU(0.55, 'power_bloom', 0.90);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, '#fbbf24');
      const batX = 330, bulbX = 1590, midY = 550, topY = 395, botY = 705;
      const wireP = easeOutCubic(prog(u, 0.0, 0.24));
      const swClose = easeOutCubic(prog(u, 0.28, 0.34));
      const fieldP = easeOutCubic(prog(u, 0.35, 0.65));
      const lit = easeOutCubic(prog(u, 0.34, 0.56));

      // Copper wire loop tracing on
      ctx.save();
      ctx.strokeStyle = 'rgba(245, 158, 11, 0.72)';
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(batX, midY - 105); ctx.lineTo(batX, topY);
      ctx.lineTo(lerp(batX, bulbX, wireP), topY);
      if (wireP > 0.85) ctx.lineTo(bulbX, lerp(topY, midY - 68, prog(wireP, 0.85, 1.0)));
      ctx.moveTo(batX, midY + 105); ctx.lineTo(batX, botY);
      ctx.lineTo(lerp(batX, bulbX, wireP), botY);
      if (wireP > 0.85) ctx.lineTo(bulbX, lerp(botY, midY + 86, prog(wireP, 0.85, 1.0)));
      ctx.stroke();
      ctx.restore();

      // Switch snap spark
      if (u > 0.32 && u < 0.50) {
        drawParticleBurst(ctx, 960, topY, prog(u, 0.32, 0.50), '#fde047', '#38bdf8', 20);
      }

      // Expanding Cyan E-field vertical vectors + 3D Magenta B rings
      if (fieldP > 0.02) {
        for (let x = 520; x <= 1400; x += 145) {
          ctx.save();
          ctx.strokeStyle = `rgba(34, 211, 238, ${0.42 * fieldP})`;
          ctx.lineWidth = 3;
          ctx.beginPath();
          ctx.moveTo(x, topY + 14);
          ctx.lineTo(x, lerp(topY + 14, botY - 14, fieldP));
          ctx.stroke();
          if (fieldP > 0.6) drawArrowHead(ctx, x, midY, Math.PI / 2, 11, '#67e8f9');
          // 3D Magenta B-field ring around top wire
          ctx.strokeStyle = `rgba(232, 121, 249, ${0.65 * fieldP})`;
          ctx.lineWidth = 3.2;
          ctx.beginPath(); ctx.ellipse(x, topY, 20 * fieldP, 52 * fieldP, 0, -Math.PI * 0.5, Math.PI * 0.5); ctx.stroke();
          const bang = (t * 3.0 + x * 0.01) % (Math.PI * 2);
          drawGlowCircle(ctx, x + Math.cos(bang) * 20 * fieldP, topY + Math.sin(bang) * 52 * fieldP, 5, '#f0abfc', 0.9 * fieldP, 16);
          ctx.restore();
        }
      }

      // 8 Blazing Golden Poynting Energy Streamlines sweeping through EMPTY SPACE into the bulb!
      const streams = [
        [[batX + 46, midY - 55], [570, 145], [1350, 145], [bulbX - 44, midY - 56]],
        [[batX + 54, midY - 38], [610, 250], [1310, 250], [bulbX - 52, midY - 38]],
        [[batX + 64, midY - 12], [720, 470], [1200, 470], [bulbX - 62, midY - 12]],
        [[batX + 64, midY + 12], [720, 630], [1200, 630], [bulbX - 62, midY + 12]],
        [[batX + 54, midY + 38], [610, 840], [1310, 840], [bulbX - 52, midY + 38]],
        [[batX + 46, midY + 55], [570, 925], [1350, 925], [bulbX - 44, midY + 56]],
      ];
      streams.forEach((pts, idx) => {
        drawFlowCurve(ctx, pts[0], pts[1], pts[2], pts[3], t, fieldP, {
          color: '#fde047',
          strokeColor: `rgba(251, 191, 36, ${0.52 * fieldP})`,
          arrows: 4,
          speed: 0.65,
          phase: idx * 0.13,
        });
      });

      drawBattery(ctx, batX, midY, easeOutBack(prog(u, 0.0, 0.16)) * 0.96, 1.15);
      drawLightBulb(ctx, bulbX, midY, lit, easeOutBack(prog(u, 0.06, 0.22)) * 1.0, t);

      // Top Equation / Concept Pill
      const eqS = easeOutBack(prog(u, 0.12, 0.26));
      ctx.save();
      ctx.translate(W / 2, 120); ctx.scale(eqS, eqS);
      ctx.fillStyle = 'rgba(10, 22, 46, 0.92)';
      ctx.strokeStyle = '#fbbf24'; ctx.lineWidth = 3;
      drawRoundedRect(ctx, -340, -44, 680, 88, 20);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#fde047';
      ctx.font = '900 34px "JetBrains Mono", monospace';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(lbl.equation || 'S = (1/μ₀) · E × B', 0, 2);
      ctx.restore();
    };
  } else if (variant === 'myth_vs_truth') {
    addU(0.08, 'pop', 0.75);
    addU(0.42, 'stamp_slam', 1.0);
    addU(0.45, 'spark_burst', 0.65);
    addU(0.62, 'whoosh', 0.75);
    addU(0.68, 'power_bloom', 0.90);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, u < 0.56 ? '#f43f5e' : '#00d4aa');
      const shake = (u > 0.41 && u < 0.49) ? Math.sin(t * 115) * (1 - prog(u, 0.41, 0.49)) * 11 : 0;
      ctx.save();
      ctx.translate(shake, shake * 0.5);

      // Left Card: The Myth (slides in early, gets slammed at u=0.42)
      const leftP = easeOutBack(prog(u, 0.04, 0.20));
      const leftX = lerp(W / 2, 520, easeInOutCubic(prog(u, 0.56, 0.72)));
      ctx.save();
      ctx.translate(leftX, 530);
      ctx.scale(leftP, leftP);
      ctx.fillStyle = 'rgba(15, 23, 42, 0.92)';
      ctx.strokeStyle = u > 0.42 ? '#ef4444' : '#38bdf8';
      ctx.lineWidth = 4;
      drawRoundedRect(ctx, -340, -185, 680, 370, 26);
      ctx.fill(); ctx.stroke();

      ctx.fillStyle = u > 0.42 ? '#fca5a5' : '#7dd3fc';
      ctx.font = '800 22px "JetBrains Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('COMMON ASSUMPTION', 0, -110);

      ctx.fillStyle = '#f8fafc';
      ctx.font = '900 34px "SF Pro Display", Inter, sans-serif';
      ctx.fillText(lbl.mythText.slice(0, 26), 0, -30);

      // Animated dashed pipeline inside myth box
      for (let i = 0; i < 6; i++) {
        const bx = -240 + ((t * 150 + i * 88) % 480);
        drawGlowCircle(ctx, bx, 65, 8, u > 0.42 ? '#f87171' : '#38bdf8', 0.85, 18);
      }
      ctx.restore();

      if (u > 0.41) {
        drawStampBadge(ctx, leftX, 530, '✕  MYTH BUSTED', '#ef4444', prog(u, 0.41, 0.50), -0.10);
      }
      if (u > 0.42 && u < 0.56) {
        drawParticleBurst(ctx, leftX, 530, prog(u, 0.42, 0.56), '#f87171', '#fde047', 22);
      }

      // Right Card: The Real Truth (sweeps in with golden flow arrows at u=0.58)
      if (u > 0.56) {
        const rightP = easeOutBack(prog(u, 0.58, 0.74));
        const rx = 1400;
        drawFlowCurve(ctx, [leftX + 350, 530], [920, 440], [1000, 440], [rx - 350, 530], t, prog(u, 0.60, 0.78), {
          color: '#00d4aa',
          arrows: 3,
          speed: 0.9,
        });
        ctx.save();
        ctx.translate(rx, 530);
        ctx.scale(rightP, rightP);
        ctx.fillStyle = 'rgba(6, 32, 44, 0.94)';
        ctx.strokeStyle = '#00d4aa';
        ctx.lineWidth = 4.5;
        ctx.shadowColor = '#00d4aa'; ctx.shadowBlur = 28;
        drawRoundedRect(ctx, -340, -185, 680, 370, 26);
        ctx.fill(); ctx.stroke();
        ctx.shadowBlur = 0;

        ctx.fillStyle = '#5eead4';
        ctx.font = '800 22px "JetBrains Mono", monospace';
        ctx.textAlign = 'center';
        ctx.fillText('✓  WHAT ACTUALLY HAPPENS', 0, -110);

        ctx.fillStyle = '#fef08a';
        ctx.font = '900 34px "SF Pro Display", Inter, sans-serif';
        ctx.fillText(lbl.truthText.slice(0, 26), 0, -25);

        // Glowing golden animated flux rings
        for (let k = 0; k < 3; k++) {
          const rp = ((t * 0.7 + k * 0.33) % 1);
          ctx.strokeStyle = `rgba(253, 224, 71, ${(1 - rp) * 0.85})`;
          ctx.lineWidth = 3.5;
          ctx.beginPath(); ctx.arc(0, 75, 16 + rp * 72, 0, Math.PI * 2); ctx.stroke();
        }
        drawGlowCircle(ctx, 0, 75, 14, '#fde047', 1.0, 34);
        ctx.restore();
      }
      ctx.restore();
    };
  } else if (variant === 'particle_zoom_cutaway') {
    addU(0.06, 'whoosh', 0.80);
    addU(0.32, 'pop', 0.75);
    addU(0.45, 'tick', 0.55);
    addU(0.58, 'tick', 0.55);
    addU(0.72, 'chime', 0.85);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, '#f97316');
      const zoomIn = easeOutCubic(prog(u, 0.0, 0.18));
      ctx.save();
      ctx.translate(W / 2, 410);
      ctx.scale(lerp(0.84, 1.0, zoomIn), lerp(0.84, 1.0, zoomIn));
      ctx.translate(-W / 2, -410);

      const wx = 170, wy = 225, ww = 1580, wh = 340;
      const cylG = ctx.createLinearGradient(0, wy, 0, wy + wh);
      cylG.addColorStop(0, '#9a3412'); cylG.addColorStop(0.16, '#ea580c');
      cylG.addColorStop(0.32, '#431407'); cylG.addColorStop(0.72, '#270c04');
      cylG.addColorStop(0.88, '#c2410c'); cylG.addColorStop(1, '#7c2d12');
      ctx.fillStyle = cylG;
      drawRoundedRect(ctx, wx, wy, ww, wh, 38);
      ctx.fill();

      const coreG = ctx.createLinearGradient(0, wy + 28, 0, wy + wh - 28);
      coreG.addColorStop(0, '#1c0f0a'); coreG.addColorStop(0.5, '#0b1528'); coreG.addColorStop(1, '#1c0f0a');
      ctx.fillStyle = coreG;
      drawRoundedRect(ctx, wx + 24, wy + 28, ww - 48, wh - 56, 22);
      ctx.fill();

      // 3x10 Vibrating lattice spheres
      for (let r = 0; r < 3; r++) {
        for (let c = 0; c < 10; c++) {
          const ax = wx + 115 + c * 148 + Math.sin(t * 17 + c * 2.1 + r * 3.7) * 5.5;
          const ay = wy + 96 + r * 74 + Math.cos(t * 19 + c * 3.3 + r * 1.9) * 5.5;
          const ag = ctx.createRadialGradient(ax - 7, ay - 7, 3, ax, ay, 24);
          ag.addColorStop(0, '#fed7aa'); ag.addColorStop(0.45, '#ea580c'); ag.addColorStop(1, '#7c2d12');
          ctx.fillStyle = ag;
          ctx.beginPath(); ctx.arc(ax, ay, 22, 0, Math.PI * 2); ctx.fill();
        }
      }

      // 24 Ricocheting bright cyan particles with wrap-safe scatter trails
      const spanW = ww - 140;
      for (let i = 0; i < 24; i++) {
        const seed = i * 1.713;
        const baseX = wx + 100 + ((i * 63) % (ww - 220));
        const baseY = wy + 68 + ((i * 89) % (wh - 136));
        const calcPos = (tm) => {
          const rawX = baseX - wx - 70 + tm * 22 + Math.sin(tm * 14 + seed * 5) * 42 + Math.cos(tm * 23 + seed * 3) * 22;
          const ex = wx + 70 + (((rawX % spanW) + spanW) % spanW);
          const ey = clamp(baseY + Math.cos(tm * 16 + seed * 4) * 34 + Math.sin(tm * 27 + seed) * 18, wy + 52, wy + wh - 52);
          return [ex, ey];
        };
        ctx.save();
        ctx.strokeStyle = 'rgba(56, 189, 248, 0.36)';
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        let prevX = null;
        for (let k = 0; k < 5; k++) {
          const [tx, ty] = calcPos(t - k * 0.045);
          if (k === 0 || (prevX !== null && Math.abs(tx - prevX) > 160)) ctx.moveTo(tx, ty);
          else ctx.lineTo(tx, ty);
          prevX = tx;
        }
        ctx.stroke();
        ctx.restore();
        const [ex, ey] = calcPos(t);
        drawGlowCircle(ctx, ex, ey, 7.5, '#38bdf8', 0.98, 22);
      }
      ctx.restore();

      // Animated 3-bar race card below cutaway
      const pCard = easeOutCubic(prog(u, 0.24, 0.42));
      if (pCard > 0.01) {
        ctx.save();
        ctx.globalAlpha = pCard;
        ctx.fillStyle = 'rgba(11, 21, 42, 0.92)';
        ctx.strokeStyle = 'rgba(148, 163, 184, 0.35)'; ctx.lineWidth = 2.5;
        drawRoundedRect(ctx, 150, 625, 1620, 265, 22);
        ctx.fill(); ctx.stroke();

        const raceP = easeOutCubic(prog(u, 0.32, 0.88));
        lbl.metrics.slice(0, 3).forEach((m, idx) => {
          const ry = 678 + idx * 74;
          const col = m.color || ['#fbbf24', '#34d399', '#f43f5e'][idx];
          ctx.fillStyle = '#e2e8f0';
          ctx.font = '800 22px "JetBrains Mono", monospace';
          ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
          ctx.fillText(String(m.label || '').slice(0, 22), 195, ry);

          ctx.fillStyle = 'rgba(148, 163, 184, 0.16)';
          drawRoundedRect(ctx, 525, ry - 18, 840, 36, 18);
          ctx.fill();

          const bw = Math.max(24, 840 * clamp(Number(m.pct || 0.5) * raceP));
          ctx.fillStyle = col; ctx.shadowColor = col; ctx.shadowBlur = 16;
          drawRoundedRect(ctx, 525, ry - 18, bw, 36, 18);
          ctx.fill(); ctx.shadowBlur = 0;

          ctx.fillStyle = col;
          ctx.fillText(String(m.value || '').slice(0, 22), 1390, ry);
        });
        ctx.restore();
      }
    };
  } else if (variant === 'finance_growth_curve') {
    addU(0.08, 'whoosh', 0.65);
    addU(0.30, 'tick', 0.55);
    addU(0.50, 'pop', 0.80);
    addU(0.72, 'chime', 0.85);
    addU(0.84, 'power_bloom', 0.90);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, '#10b981');
      const gx = 240, gy = 210, gw = 1440, gh = 610;
      const drawP = easeInOutCubic(prog(u, 0.08, 0.84));

      // Chart card background + subtle horizontal gridlines
      ctx.save();
      ctx.fillStyle = 'rgba(9, 19, 38, 0.88)';
      ctx.strokeStyle = 'rgba(56, 189, 248, 0.32)'; ctx.lineWidth = 2.5;
      drawRoundedRect(ctx, gx - 50, gy - 50, gw + 100, gh + 115, 24);
      ctx.fill(); ctx.stroke();

      ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)'; ctx.lineWidth = 1.5;
      for (let r = 0; r <= 4; r++) {
        const y = gy + (r / 4) * gh;
        ctx.beginPath(); ctx.moveTo(gx, y); ctx.lineTo(gx + gw, y); ctx.stroke();
      }

      // Linear baseline (blue dashed) vs Exponential Compounding curve (emerald/gold glowing!)
      const steps = 60;
      const maxS = Math.max(1, Math.floor(steps * drawP));

      // Baseline curve
      ctx.strokeStyle = '#60a5fa'; ctx.lineWidth = 4; ctx.setLineDash([12, 10]);
      ctx.beginPath();
      for (let i = 0; i <= maxS; i++) {
        const k = i / steps;
        const px = gx + k * gw;
        const py = gy + gh - k * gh * 0.34;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.stroke(); ctx.setLineDash([]);

      // Area fill under exponential curve
      const expPts = [];
      for (let i = 0; i <= maxS; i++) {
        const k = i / steps;
        const val = Math.pow(k, 2.35) * 0.92 + k * 0.06;
        expPts.push([gx + k * gw, gy + gh - val * gh]);
      }
      if (expPts.length > 1) {
        const areaG = ctx.createLinearGradient(0, gy, 0, gy + gh);
        areaG.addColorStop(0, 'rgba(16, 185, 129, 0.42)');
        areaG.addColorStop(1, 'rgba(16, 185, 129, 0.02)');
        ctx.fillStyle = areaG;
        ctx.beginPath();
        ctx.moveTo(expPts[0][0], gy + gh);
        for (const [px, py] of expPts) ctx.lineTo(px, py);
        ctx.lineTo(expPts[expPts.length - 1][0], gy + gh);
        ctx.closePath();
        ctx.fill();

        // Main glowing exponential curve
        ctx.strokeStyle = '#34d399'; ctx.lineWidth = 7;
        ctx.shadowColor = '#10b981'; ctx.shadowBlur = 22;
        ctx.beginPath();
        expPts.forEach(([px, py], idx) => (idx === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)));
        ctx.stroke(); ctx.shadowBlur = 0;

        // Live blazing tip bead + ticking readout card
        const tip = expPts[expPts.length - 1];
        drawGlowCircle(ctx, tip[0], tip[1], 11, '#fde047', 1.0, 34);
      }

      // Live animated counter badge top-left inside chart
      const curVal = Math.round(10000 * Math.pow(1.11, drawP * 30));
      ctx.fillStyle = 'rgba(15, 23, 42, 0.94)';
      ctx.strokeStyle = '#34d399'; ctx.lineWidth = 3;
      drawRoundedRect(ctx, gx + 28, gy + 16, 430, 118, 18);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#94a3b8';
      ctx.font = '800 20px "JetBrains Mono", monospace'; ctx.textAlign = 'left';
      ctx.fillText(lbl.steps[0] || 'COMPOUND GROWTH', gx + 54, gy + 52);
      ctx.fillStyle = '#fde047';
      ctx.font = '900 44px "JetBrains Mono", monospace';
      ctx.fillText(`$${curVal.toLocaleString('en-US')}`, gx + 54, gy + 102);

      // Milestone pop-out badges
      [0.45, 0.72, 0.92].forEach((mPos, mi) => {
        if (drawP >= mPos) {
          const mp = easeOutBack(prog(drawP, mPos, mPos + 0.08));
          const mx = gx + mPos * gw;
          const my = gy + gh - (Math.pow(mPos, 2.35) * 0.92 + mPos * 0.06) * gh;
          ctx.save();
          ctx.translate(mx, my - 52); ctx.scale(mp, mp);
          ctx.fillStyle = '#0f172a'; ctx.strokeStyle = '#fbbf24'; ctx.lineWidth = 2.5;
          drawRoundedRect(ctx, -95, -24, 190, 48, 12);
          ctx.fill(); ctx.stroke();
          ctx.fillStyle = '#fef08a';
          ctx.font = '800 18px "JetBrains Mono", monospace';
          ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
          ctx.fillText(lbl.steps[mi] || `YEAR ${(mi + 1) * 10}`, 0, 1);
          ctx.restore();
        }
      });
      ctx.restore();
    };
  } else if (variant === 'data_comparison_race') {
    addU(0.08, 'whoosh', 0.70);
    addU(0.28, 'tick', 0.55);
    addU(0.46, 'tick', 0.55);
    addU(0.64, 'tick', 0.55);
    addU(0.76, 'stamp_slam', 0.90);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, '#38bdf8');
      const raceP = easeOutCubic(prog(u, 0.12, 0.80));

      ctx.save();
      ctx.fillStyle = 'rgba(10, 20, 42, 0.90)';
      ctx.strokeStyle = 'rgba(56, 189, 248, 0.35)'; ctx.lineWidth = 3;
      drawRoundedRect(ctx, 160, 175, 1600, 710, 26);
      ctx.fill(); ctx.stroke();

      ctx.fillStyle = '#f8fafc';
      ctx.font = '900 38px "SF Pro Display", Inter, sans-serif';
      ctx.textAlign = 'left';
      ctx.fillText(lbl.headline.slice(0, 40), 220, 250);

      const bars = lbl.metrics.length >= 3
        ? lbl.metrics
        : [
            { label: lbl.steps[0], value: '95%', pct: 0.95, color: '#fbbf24' },
            { label: lbl.steps[1], value: '64%', pct: 0.64, color: '#38bdf8' },
            { label: lbl.steps[2], value: '28%', pct: 0.28, color: '#f43f5e' },
          ];
      bars.slice(0, 4).forEach((b, idx) => {
        const y = 355 + idx * 126;
        const delayP = easeOutCubic(prog(raceP, idx * 0.08, 1.0));
        const col = b.color || ['#fbbf24', '#38bdf8', '#34d399', '#f43f5e'][idx % 4];
        const barW = Math.max(36, 980 * clamp(Number(b.pct || 0.6)) * delayP);

        ctx.fillStyle = '#cbd5e1';
        ctx.font = '800 24px "JetBrains Mono", monospace';
        ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
        ctx.fillText(String(b.label || `ITEM ${idx + 1}`).slice(0, 22), 220, y - 34);

        ctx.fillStyle = 'rgba(148, 163, 184, 0.14)';
        drawRoundedRect(ctx, 220, y - 10, 1180, 52, 16);
        ctx.fill();

        const bg = ctx.createLinearGradient(220, 0, 220 + barW, 0);
        bg.addColorStop(0, col + 'bb'); bg.addColorStop(1, col);
        ctx.fillStyle = bg; ctx.shadowColor = col; ctx.shadowBlur = 18;
        drawRoundedRect(ctx, 220, y - 10, barW, 52, 16);
        ctx.fill(); ctx.shadowBlur = 0;

        // Animated shimmer sheen inside bar
        const sheenX = 220 + ((t * 280 + idx * 140) % Math.max(80, barW));
        ctx.fillStyle = 'rgba(255,255,255,0.22)';
        drawRoundedRect(ctx, sheenX, y - 10, Math.min(34, barW * 0.2), 52, 8);
        ctx.fill();

        ctx.fillStyle = col;
        ctx.font = '900 28px "JetBrains Mono", monospace';
        ctx.fillText(String(b.value || `${Math.round(Number(b.pct || 0.6) * 100 * delayP)}%`), 245 + barW, y + 17);
      });
      ctx.restore();
    };
  } else if (variant === 'ac_oscillation_cycle') {
    addU(0.08, 'whoosh', 0.70);
    addU(0.32, 'tick', 0.60);
    addU(0.56, 'tick', 0.60);
    addU(0.75, 'power_bloom', 0.85);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, '#34d399');
      const acWave = Math.sin(t * 4.4);
      const polarity = acWave >= 0 ? 1 : -1;
      const flipStr = Math.abs(acWave);
      const srcX = 330, bulbX = 1580, topY = 400, botY = 670, midY = 535;

      // Conductors
      ctx.save();
      ctx.strokeStyle = '#d97706'; ctx.lineWidth = 14;
      ctx.beginPath();
      ctx.moveTo(srcX + 60, topY); ctx.lineTo(bulbX - 40, topY);
      ctx.moveTo(srcX + 60, botY); ctx.lineTo(bulbX - 40, botY);
      ctx.stroke();
      ctx.restore();

      // Oscillating electrons in place
      const wiggle = Math.sin(t * 4.4) * 34;
      for (let i = 0; i < 11; i++) {
        const bx = 460 + i * 96;
        drawGlowCircle(ctx, bx + wiggle, topY, 8, '#38bdf8', 0.95, 18);
        drawGlowCircle(ctx, bx - wiggle, botY, 8, '#38bdf8', 0.95, 18);
      }

      // Flipping E arrows
      for (let x = 510; x <= 1410; x += 150) {
        const y0 = polarity > 0 ? topY + 26 : botY - 26;
        const y1 = polarity > 0 ? botY - 26 : topY + 26;
        ctx.strokeStyle = `rgba(34, 211, 238, ${0.35 + 0.55 * flipStr})`; ctx.lineWidth = 4;
        ctx.beginPath(); ctx.moveTo(x, y0); ctx.lineTo(x, y1); ctx.stroke();
        drawArrowHead(ctx, x, lerp(y0, y1, 0.72), polarity > 0 ? Math.PI / 2 : -Math.PI / 2, 13, '#67e8f9');
      }

      // Continuous non-reversing golden energy flow outside wires
      drawFlowCurve(ctx, [srcX + 65, midY - 60], [640, 235], [1260, 235], [bulbX - 55, midY - 45], t, 1.0, { color: '#fde047', arrows: 5, speed: 0.68 });
      drawFlowCurve(ctx, [srcX + 65, midY + 60], [640, 835], [1260, 835], [bulbX - 55, midY + 45], t, 1.0, { color: '#fde047', arrows: 5, speed: 0.68, phase: 0.12 });

      // AC 60 Hz Scope Box
      ctx.save();
      ctx.translate(srcX, midY);
      ctx.fillStyle = '#0f172a'; ctx.strokeStyle = '#34d399'; ctx.lineWidth = 4;
      ctx.shadowColor = '#10b981'; ctx.shadowBlur = 24;
      drawRoundedRect(ctx, -90, -110, 180, 220, 24);
      ctx.fill(); ctx.stroke(); ctx.shadowBlur = 0;
      ctx.fillStyle = '#6ee7b7'; ctx.font = '800 22px "JetBrains Mono", monospace'; ctx.textAlign = 'center';
      ctx.fillText('AC 60 Hz', 0, -72);
      ctx.strokeStyle = '#34d399'; ctx.lineWidth = 4.5;
      ctx.beginPath();
      for (let sx = -64; sx <= 64; sx += 4) {
        const sy = Math.sin((sx / 24) - t * 5.2) * 34;
        if (sx === -64) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
      }
      ctx.stroke();
      ctx.restore();

      drawLightBulb(ctx, bulbX, midY, 0.85 + 0.15 * flipStr, 1.0, t);

      // Live Sign-Flip Proof Banner
      const sgn = polarity > 0 ? '+' : '−';
      ctx.save();
      ctx.translate(W / 2, 132);
      ctx.fillStyle = 'rgba(10, 22, 46, 0.94)';
      ctx.strokeStyle = polarity > 0 ? '#22d3ee' : '#e879f9'; ctx.lineWidth = 3.5;
      drawRoundedRect(ctx, -390, -52, 780, 104, 20);
      ctx.fill(); ctx.stroke();
      ctx.font = '900 38px "JetBrains Mono", monospace';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillStyle = '#22d3ee'; ctx.fillText(`(${sgn}E)`, -275, 2);
      ctx.fillStyle = '#e2e8f0'; ctx.fillText('×', -180, 2);
      ctx.fillStyle = '#e879f9'; ctx.fillText(`(${sgn}B)`, -85, 2);
      ctx.fillStyle = '#e2e8f0'; ctx.fillText('=', 15, 2);
      ctx.fillStyle = '#fde047'; ctx.fillText('+S', 90, 2);
      ctx.fillStyle = '#fef08a'; ctx.fillText('ALWAYS!', 245, 2);
      ctx.restore();
    };
  } else if (
    variant === 'optics_mirror_lens' ||
    variant === 'atom_quantum' ||
    variant === 'dna_biology' ||
    variant === 'mechanics_forces' ||
    variant === 'vector_equation_lab'
  ) {
    addU(0.08, 'whoosh', 0.70);
    addU(0.34, 'hum_swell', 0.65);
    addU(0.58, 'chime', 0.80);
    addU(0.76, 'power_bloom', 0.85);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, lbl.accent);
      const rev = easeOutCubic(prog(u, 0.04, 0.35));

      if (variant === 'optics_mirror_lens') {
        const axisY = 550;
        const mirrorX = 1390;
        const focusX = 980;
        // Principal axis
        ctx.strokeStyle = 'rgba(148, 163, 184, 0.48)'; ctx.lineWidth = 3; ctx.setLineDash([12, 10]);
        ctx.beginPath(); ctx.moveTo(200, axisY); ctx.lineTo(1660, axisY); ctx.stroke(); ctx.setLineDash([]);
        // Curved glowing concave mirror
        ctx.save();
        ctx.strokeStyle = '#94a3b8'; ctx.lineWidth = 14; ctx.shadowColor = '#38bdf8'; ctx.shadowBlur = 20;
        ctx.beginPath(); ctx.arc(mirrorX - 420, axisY, 420, -0.58 * rev, 0.58 * rev); ctx.stroke();
        ctx.restore();
        // Animated incident & converging reflected laser rays + racing photons!
        const rayYs = [-180, -95, 95, 180];
        rayYs.forEach((dy, idx) => {
          const hitX = mirrorX - Math.abs(dy) * 0.16;
          const incP = easeOutCubic(prog(u, 0.12 + idx * 0.05, 0.42 + idx * 0.05));
          const refP = easeOutCubic(prog(u, 0.38 + idx * 0.05, 0.70 + idx * 0.05));
          drawFlowCurve(ctx, [260, axisY + dy], [620, axisY + dy], [980, axisY + dy], [hitX, axisY + dy], t, incP, {
            color: '#fde047', arrows: 3, speed: 0.72, phase: idx * 0.15,
          });
          const endX = focusX - (hitX - focusX) * 0.85;
          const endY = axisY - dy * 0.85;
          drawFlowCurve(ctx, [hitX, axisY + dy], [lerp(hitX, focusX, 0.5), lerp(axisY + dy, axisY, 0.5)], [focusX, axisY], [endX, endY], t, refP, {
            color: '#38bdf8', arrows: 3, speed: 0.72, phase: idx * 0.15,
          });
        });
        // Blazing Focal Point F
        drawGlowCircle(ctx, focusX, axisY, 13, '#fbbf24', easeOutCubic(prog(u, 0.45, 0.65)), 48);
        ctx.fillStyle = '#fde047'; ctx.font = '900 28px "JetBrains Mono", monospace'; ctx.textAlign = 'center';
        ctx.fillText('FOCUS (F)', focusX, axisY + 54);
      } else if (variant === 'atom_quantum') {
        const cx = W / 2, cy = 540;
        // 3D-tilted glowing electron orbital rings + probability wave rings
        for (let o = 0; o < 4; o++) {
          const rot = (o / 4) * Math.PI + t * 0.12;
          ctx.save();
          ctx.translate(cx, cy); ctx.rotate(rot);
          const rx = (230 + o * 56) * rev;
          const ry = (88 + o * 20) * rev;
          ctx.strokeStyle = o % 2 === 0 ? 'rgba(56, 189, 248, 0.65)' : 'rgba(192, 132, 252, 0.60)';
          ctx.lineWidth = 3.8;
          ctx.beginPath(); ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2); ctx.stroke();
          const ang = t * (2.6 + o * 0.55) + o * 1.4;
          drawGlowCircle(ctx, Math.cos(ang) * rx, Math.sin(ang) * ry, 10, o % 2 === 0 ? '#38bdf8' : '#fde047', 1.0, 28);
          ctx.restore();
        }
        // Pulsing nucleus cluster
        for (let i = 0; i < 14; i++) {
          const a = (i / 14) * Math.PI * 2 + t * 1.3;
          const r = 18 + (i % 3) * 14;
          drawGlowCircle(ctx, cx + Math.cos(a) * r, cy + Math.sin(a * 1.3) * r, 13, i % 2 === 0 ? '#f43f5e' : '#3b82f6', 0.95, 22);
        }
      } else if (variant === 'dna_biology') {
        const cx = W / 2, cy = 545;
        for (let i = -8; i <= 8; i++) {
          const x = cx + i * 74;
          const phase = i * 0.48 + t * 2.6;
          const y1 = cy + Math.sin(phase) * 165 * rev;
          const y2 = cy - Math.sin(phase) * 165 * rev;
          const depth = Math.cos(phase);
          ctx.strokeStyle = 'rgba(203, 213, 225, 0.55)'; ctx.lineWidth = 5;
          ctx.beginPath(); ctx.moveTo(x, y1); ctx.lineTo(x, y2); ctx.stroke();
          drawGlowCircle(ctx, x, y1, 13 + depth * 4, '#00d4aa', 0.95, 28);
          drawGlowCircle(ctx, x, y2, 13 - depth * 4, '#f43f5e', 0.95, 28);
        }
      } else {
        // Vector Wave / Harmonic Resonance Lab
        const cy = 540;
        const waves = [
          { amp: 135, freq: 0.0085, spd: 3.4, col: '#22d3ee', lw: 5 },
          { amp: 95, freq: 0.013, spd: -2.4, col: '#e879f9', lw: 4 },
          { amp: 175, freq: 0.006, spd: 2.0, col: '#fde047', lw: 6 },
        ];
        waves.forEach((wv) => {
          ctx.save();
          ctx.strokeStyle = wv.col; ctx.lineWidth = wv.lw;
          ctx.shadowColor = wv.col; ctx.shadowBlur = 18;
          ctx.beginPath();
          for (let x = 180; x <= 1740; x += 12) {
            const env = Math.sin(((x - 180) / 1560) * Math.PI);
            const y = cy + Math.sin(x * wv.freq - t * wv.spd) * wv.amp * env * rev;
            if (x === 180) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          }
          ctx.stroke();
          ctx.restore();
        });
      }

      // Header Formula / Concept Card
      const hS = easeOutBack(prog(u, 0.04, 0.18));
      ctx.save();
      ctx.translate(W / 2, 126); ctx.scale(hS, hS);
      ctx.fillStyle = 'rgba(10, 22, 46, 0.92)'; ctx.strokeStyle = lbl.accent; ctx.lineWidth = 3;
      drawRoundedRect(ctx, -360, -44, 720, 88, 20);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = '#f8fafc';
      ctx.font = '900 32px "JetBrains Mono", monospace';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(lbl.equation || lbl.headline.slice(0, 30), 0, 2);
      ctx.restore();
    };
  } else {
    // DEFAULT: Channel-Theme-Aware Crisp Multi-Node Architecture & Workflow Pipeline
    addU(0.06, 'pop', 0.80);
    addU(0.24, 'whoosh', 0.70);
    addU(0.34, 'pop', 0.80);
    addU(0.52, 'whoosh', 0.70);
    addU(0.62, 'pop', 0.80);
    addU(0.76, 'power_bloom', 0.90);

    renderVirtual = (ctx, W, H, t, u) => {
      const thId = lbl.themeId || 'bytebytego_tech';
      const th = getTheme(thId);
      drawChannelBackdrop(ctx, W, H, t, thId, backdropImg, u, threeOverlayFn);
      if (showBanner) drawTitleBanner(ctx, W, lbl.headline, lbl.subline, prog(u, 0.0, 0.06), thId);

      const colors = [th.accent, th.purple, th.secondary];
      const boxW = 480, boxH = 290, boxY = showBanner ? 215 : 120;
      const boxXs = [84, 720, 1356];

      drawDiagramBox(ctx, boxXs[0], boxY, boxW, boxH, lbl.steps[0], [lbl.bullets[0] || 'Stage 01 trigger'], colors[0], prog(u, 0.02, 0.18), thId);
      drawLabeledArrow(ctx, boxXs[0] + boxW + 6, boxY + boxH / 2, boxXs[1] - 8, boxY + boxH / 2, 'FLOW', colors[0], prog(u, 0.16, 0.36), t, thId);

      drawDiagramBox(ctx, boxXs[1], boxY, boxW, boxH, lbl.steps[1], [lbl.bullets[1] || 'Stage 02 core processing'], colors[1], prog(u, 0.24, 0.44), thId);
      drawLabeledArrow(ctx, boxXs[1] + boxW + 6, boxY + boxH / 2, boxXs[2] - 8, boxY + boxH / 2, 'OUTPUT', colors[2], prog(u, 0.42, 0.62), t, thId);

      drawDiagramBox(ctx, boxXs[2], boxY, boxW, boxH, lbl.steps[2], [lbl.bullets[2] || 'Stage 03 verified result'], colors[2], prog(u, 0.48, 0.68), thId);

      drawBulletPanel(ctx, 84, boxY + 340, 1752, 290, 'KEY MECHANISM', lbl.bullets, th.accent, prog(u, 0.18, 0.78), thId);
      const eqText = lbl.equation || `${lbl.steps[0]}  +  ${lbl.steps[1]}  =  ${lbl.steps[2]}`;
      drawFormulaCard(ctx, W / 2, 940, eqText, '', th.accent, prog(u, 0.56, 0.78), thId);
    };
  }

  return {
    sfxEvents,
    render: (ctx, W, H, t, u) => {
      // Scale virtual 1920x1080 stage cleanly into ANY landscape (1280x720 / 1920x1080) or portrait (1080x1920) output!
      const isPortrait = H > W;
      if (!isPortrait) {
        ctx.save();
        ctx.scale(W / 1920, H / 1080);
        renderVirtual(ctx, 1920, 1080, t, u);
        ctx.restore();
      } else {
        // Portrait 9:16 Vertical Shorts Layout: responsive to ANY portrait resolution (360x640, 540x960, 1080x1920)
        const ps = W / 1080;
        drawStudioBackdrop(ctx, W, H, t, lbl.accent);
        const stageScale = (W * 0.94) / 1920;
        const stageH = 1080 * stageScale;
        const stageY = (H - stageH) * 0.46;

        // Top vertical context header (auto-fit width, never overflows box!)
        const hdrX = W * 0.06;
        const hdrW = W * 0.88;
        const hdrH = Math.round(126 * ps);
        const hdrY = Math.max(Math.round(96 * ps), stageY - hdrH - Math.round(44 * ps));
        ctx.save();
        ctx.fillStyle = 'rgba(10, 20, 42, 0.88)';
        ctx.strokeStyle = lbl.accent + '99';
        ctx.lineWidth = Math.max(2, 3.2 * ps);
        drawRoundedRect(ctx, hdrX, hdrY, hdrW, hdrH, Math.round(24 * ps));
        ctx.fill(); ctx.stroke();

        const hdrText = lbl.headline.slice(0, 30);
        let fontPx = Math.round(40 * ps);
        ctx.font = `900 ${fontPx}px "SF Pro Display", Inter, sans-serif`;
        const maxTxtW = hdrW - Math.round(56 * ps);
        while (fontPx > Math.max(12, Math.round(18 * ps)) && ctx.measureText(hdrText).width > maxTxtW) {
          fontPx -= 1;
          ctx.font = `900 ${fontPx}px "SF Pro Display", Inter, sans-serif`;
        }
        ctx.fillStyle = '#f8fafc';
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillText(hdrText, W / 2, hdrY + hdrH * (lbl.subline ? 0.38 : 0.50), maxTxtW);

        if (lbl.subline) {
          const subPx = Math.max(10, Math.round(22 * ps));
          ctx.font = `700 ${subPx}px "JetBrains Mono", monospace`;
          ctx.fillStyle = lbl.accent;
          ctx.fillText(lbl.subline.slice(0, 36), W / 2, hdrY + hdrH * 0.74, maxTxtW);
        }
        ctx.restore();

        // Crisp framed center stage canvas
        const stX = W * 0.03;
        const stW = W * 0.94;
        const stRad = Math.round(26 * ps);
        ctx.save();
        drawRoundedRect(ctx, stX, stageY, stW, stageH, stRad);
        ctx.clip();
        ctx.translate(stX, stageY);
        ctx.scale(stageScale, stageScale);
        renderVirtual(ctx, 1920, 1080, t, u);
        ctx.restore();

        ctx.save();
        ctx.strokeStyle = 'rgba(56, 189, 248, 0.42)';
        ctx.lineWidth = Math.max(2, 3.2 * ps);
        drawRoundedRect(ctx, stX, stageY, stW, stageH, stRad);
        ctx.stroke();
        ctx.restore();

        // Subtle balanced equation / progress badge below stage (above subtitle safe-zone)
        if (lbl.equation) {
          const eqW = W * 0.72;
          const eqH = Math.round(74 * ps);
          const eqY = stageY + stageH + Math.round(36 * ps);
          if (eqY + eqH < H * 0.78) {
            ctx.save();
            ctx.fillStyle = 'rgba(9, 17, 34, 0.86)';
            ctx.strokeStyle = 'rgba(251, 191, 36, 0.55)';
            ctx.lineWidth = Math.max(1.5, 2.5 * ps);
            drawRoundedRect(ctx, (W - eqW) / 2, eqY, eqW, eqH, Math.round(18 * ps));
            ctx.fill(); ctx.stroke();
            ctx.fillStyle = '#fde047';
            ctx.font = `800 ${Math.max(12, Math.round(30 * ps))}px "JetBrains Mono", monospace`;
            ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
            ctx.fillText(lbl.equation, W / 2, eqY + eqH / 2, eqW - Math.round(36 * ps));
            ctx.restore();
          }
        }
      }
    },
  };
}

/**
 * Automated Pixel-Motion Verification Gate:
 * Renders 3 probe timestamps onto a tiny 160x90 canvas to guarantee a custom/AI-coded
 * animation is non-blank AND exhibits real visible motion (never frozen or lifeless!).
 */
export function verifyMotionRenderFn(renderFn, W, H, durationSec) {
  const probeW = 160;
  const probeH = Math.max(48, Math.round((probeW / Math.max(1, W)) * H));
  const fullC = document.createElement('canvas');
  fullC.width = W; fullC.height = H;
  const fullCtx = fullC.getContext('2d');
  const pC = document.createElement('canvas');
  pC.width = probeW; pC.height = probeH;
  const pCtx = pC.getContext('2d', { willReadFrequently: true });

  const sampleUs = [0.08, 0.48, 0.85];
  const buffers = [];
  let minLuma = 255;
  let minStd = 255;
  let maxStd = 0;

  for (const u of sampleUs) {
    fullCtx.clearRect(0, 0, W, H);
    renderFn(fullCtx, W, H, u * durationSec, u);
    pCtx.drawImage(fullC, 0, 0, W, H, 0, 0, probeW, probeH);
    const data = pCtx.getImageData(0, 0, probeW, probeH).data;
    buffers.push(new Uint8Array(data));

    let sum = 0;
    let sqSum = 0;
    const nPix = probeW * probeH;
    for (let i = 0; i < data.length; i += 4) {
      const lum = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      sum += lum;
      sqSum += lum * lum;
    }
    const mean = sum / nPix;
    const std = Math.sqrt(Math.max(0, sqSum / nPix - mean * mean));
    minLuma = Math.min(minLuma, mean);
    minStd = Math.min(minStd, std);
    maxStd = Math.max(maxStd, std);
  }

  let maxChangedPct = 0;
  let maxMAD = 0;
  for (let b = 1; b < buffers.length; b++) {
    const a0 = buffers[b - 1];
    const a1 = buffers[b];
    let changed = 0;
    let diffSum = 0;
    const nPix = probeW * probeH;
    for (let i = 0; i < a0.length; i += 4) {
      const dr = Math.abs(a1[i] - a0[i]);
      const dg = Math.abs(a1[i + 1] - a0[i + 1]);
      const db = Math.abs(a1[i + 2] - a0[i + 2]);
      diffSum += (dr + dg + db) / 3;
      if (Math.max(dr, dg, db) > 10) changed++;
    }
    maxChangedPct = Math.max(maxChangedPct, (changed / nPix) * 100);
    maxMAD = Math.max(maxMAD, diffSum / nPix);
  }

  const isBlank = minLuma < 5.0 || maxStd < 6.0 || minStd < 5.0;
  const isStatic = maxChangedPct < 2.2 && maxMAD < 1.8;
  return {
    ok: !isBlank && !isStatic,
    isBlank,
    isStatic,
    minLuma: Number(minLuma.toFixed(2)),
    colorStd: Number(maxStd.toFixed(2)),
    motionChangedPct: Number(maxChangedPct.toFixed(2)),
    motionMAD: Number(maxMAD.toFixed(2)),
  };
}
