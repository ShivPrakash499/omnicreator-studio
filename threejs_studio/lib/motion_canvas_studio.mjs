/**
 * OMNI STUDIO — 2D/3D Code Motion Graphics Studio (`threejs_studio/lib/motion_canvas_studio.mjs`)
 * ===============================================================================================
 * Renders high-motion, Veritasium / 3Blue1Brown / ByteByteGo / Kurzgesagt-inspired programmatic
 * 2D + 3D-projected animations at $0 video credits across both 16:9 Landscape & 9:16 Vertical Shorts.
 * Every scene emits deterministic frame-accurate SFX event timestamps (.events.json) for sample-exact
 * audio synchronization and passes an automated pixel-motion verification gate.
 */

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

export function createMotionHelpers(sfxCollector, durationSec) {
  return {
    clamp,
    lerp,
    prog,
    easeOutCubic,
    easeInOutCubic,
    easeOutBack,
    easeOutElastic,
    drawStudioBackdrop,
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
  return {
    headline: String(md.headline || spec.callout || spec.chapter_label || 'VISUAL BREAKDOWN').toUpperCase().slice(0, 36),
    subline: String(md.subline || spec.chapter_label || '').toUpperCase().slice(0, 44),
    equation: String(md.equation || '').slice(0, 38),
    steps: [
      String(steps[0] || 'STEP 01').slice(0, 22),
      String(steps[1] || 'STEP 02').slice(0, 22),
      String(steps[2] || 'STEP 03').slice(0, 22),
    ],
    metrics: Array.isArray(md.metrics) && md.metrics.length >= 2
      ? md.metrics.slice(0, 4)
      : [
          { label: steps[0] || 'FAST PATH', value: '100%', pct: 0.94, color: '#fbbf24' },
          { label: steps[1] || 'BASELINE', value: '52%', pct: 0.52, color: '#34d399' },
          { label: steps[2] || 'BOTTLENECK', value: '14%', pct: 0.14, color: '#f43f5e' },
        ],
    mythText: String(md.myth_text || steps[0] || 'COMMON ASSUMPTION').slice(0, 36),
    truthText: String(md.truth_text || steps[2] || 'REAL MECHANISM').slice(0, 36),
    accent: (Array.isArray(spec.palette) && spec.palette[0]) || '#00d4aa',
    secondary: (Array.isArray(spec.palette) && spec.palette[1]) || '#38bdf8',
  };
}

/**
 * Builds one of 8 genuinely high-motion, continuously animated Canvas 2D + 3D-projected
 * visual choreographies with deterministic frame-accurate SFX cues.
 */
export function buildMotionCanvasScene(spec) {
  const durationSec = Math.max(1.0, Number(spec.duration_sec || 8.0));
  const variant = String(spec.motion_variant || spec.set_variant || 'system_architecture_flow');
  const lbl = getDynamicLabels(spec);
  const sfxEvents = [];
  const addU = (uPos, sfx, gain = 0.85) => {
    sfxEvents.push({ t: Number((clamp(uPos) * durationSec).toFixed(3)), sfx, gain });
  };

  let renderVirtual = null;

  if (variant === 'circuit_poynting_field') {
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
    // DEFAULT: ByteByteGo / Fireship High-Motion System Architecture & Workflow Pipeline
    addU(0.06, 'pop', 0.80);
    addU(0.24, 'whoosh', 0.70);
    addU(0.34, 'pop', 0.80);
    addU(0.52, 'whoosh', 0.70);
    addU(0.62, 'pop', 0.80);
    addU(0.76, 'power_bloom', 0.90);

    renderVirtual = (ctx, W, H, t, u) => {
      drawStudioBackdrop(ctx, W, H, t, lbl.accent);
      const nodeXs = [370, 960, 1550];
      const nodeY = 505;
      const colors = [lbl.accent, lbl.secondary, '#fbbf24'];
      const subs = ['STAGE 01 · TRIGGER', 'STAGE 02 · ENGINE', 'STAGE 03 · RESULT'];

      // Animated high-speed curved fiber-optic conduits + flowing data packets
      const link1P = easeOutCubic(prog(u, 0.18, 0.42));
      const link2P = easeOutCubic(prog(u, 0.46, 0.70));

      drawFlowCurve(ctx, [nodeXs[0] + 195, nodeY], [610, nodeY - 68], [720, nodeY - 68], [nodeXs[1] - 195, nodeY], t, link1P, {
        color: lbl.accent, arrows: 3, speed: 0.95,
      });
      drawFlowCurve(ctx, [nodeXs[0] + 195, nodeY + 26], [610, nodeY + 86], [720, nodeY + 86], [nodeXs[1] - 195, nodeY + 26], t, link1P, {
        color: lbl.secondary, arrows: 2, speed: 0.78, phase: 0.25,
      });
      drawFlowCurve(ctx, [nodeXs[1] + 195, nodeY], [1200, nodeY - 68], [1310, nodeY - 68], [nodeXs[2] - 195, nodeY], t, link2P, {
        color: '#fbbf24', arrows: 3, speed: 0.95, phase: 0.1,
      });
      drawFlowCurve(ctx, [nodeXs[1] + 195, nodeY + 26], [1200, nodeY + 86], [1310, nodeY + 86], [nodeXs[2] - 195, nodeY + 26], t, link2P, {
        color: lbl.accent, arrows: 2, speed: 0.78, phase: 0.4,
      });

      // 3 Sleek Glassmorphic Architecture Nodes springing in sequentially!
      [0, 1, 2].forEach((i) => {
        const np = prog(u, i * 0.26 + 0.02, i * 0.26 + 0.18);
        if (np > 0.01) {
          const floatY = Math.sin(t * 2.5 + i * 1.4) * 9;
          drawServerNode(ctx, nodeXs[i], nodeY + floatY, 375, 225, lbl.steps[i], subs[i], colors[i], np, t);
        }
        if (u > i * 0.26 + 0.14 && u < i * 0.26 + 0.28) {
          drawParticleBurst(ctx, nodeXs[i], nodeY, prog(u, i * 0.26 + 0.14, i * 0.26 + 0.28), colors[i], '#ffffff', 12);
        }
      });

      // Live Telemetry / Progress Strip below architecture
      const stripP = easeOutCubic(prog(u, 0.20, 0.40));
      if (stripP > 0.01) {
        ctx.save();
        ctx.globalAlpha = stripP;
        ctx.fillStyle = 'rgba(10, 20, 42, 0.90)';
        ctx.strokeStyle = 'rgba(56, 189, 248, 0.35)'; ctx.lineWidth = 2.5;
        drawRoundedRect(ctx, 270, 745, 1380, 118, 20);
        ctx.fill(); ctx.stroke();

        const pctVal = Math.round(clamp(u * 1.12) * 100);
        ctx.fillStyle = '#94a3b8';
        ctx.font = '800 20px "JetBrains Mono", monospace';
        ctx.textAlign = 'left';
        ctx.fillText(lbl.headline.slice(0, 38), 315, 788);
        ctx.fillStyle = '#fde047'; ctx.textAlign = 'right';
        ctx.fillText(`${pctVal}% SYNCED`, 1605, 788);

        ctx.fillStyle = 'rgba(148, 163, 184, 0.16)';
        drawRoundedRect(ctx, 315, 814, 1290, 24, 12);
        ctx.fill();
        const barG = ctx.createLinearGradient(315, 0, 1605, 0);
        barG.addColorStop(0, lbl.accent); barG.addColorStop(0.5, lbl.secondary); barG.addColorStop(1, '#fbbf24');
        ctx.fillStyle = barG;
        drawRoundedRect(ctx, 315, 814, Math.max(24, 1290 * clamp(u * 1.08)), 24, 12);
        ctx.fill();
        ctx.restore();
      }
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

  const sampleUs = [0.20, 0.54, 0.86];
  const buffers = [];
  let minLuma = 255;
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

  const isBlank = minLuma < 5.0 || maxStd < 4.5;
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
