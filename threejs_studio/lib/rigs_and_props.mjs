/**
 * OMNI STUDIO — Next-Gen Procedural Three.js 3D Library (rigs_and_props.mjs)
 * - 5 dynamic script-matched Lighting & Sky Presets (bright daylight, tropical overcast,
 *   golden sunset, bright indoor office, tense night — NO MORE always-dark backgrounds!)
 * - Curved 3D Nano Banana Scenic Panorama Backdrop integration
 * - Articulated Roblox R6/R15 characters with Faction Uniforms & Flag/Star Badges on Coat & Cap
 *   (US Embassy Officer, US Soldier, Communist Officer/Soldier, Press, Diplomat, Historical)
 * - Animated 3D Huey Helicopters, Fluttering National Flags, Moving Military Vehicles,
 *   Swaying Palm Trees, Rooftop Helipads, Briefing Rooms, and ToppersLab 3D Science Apparatus!
 */

export function makeCanvasTexture(THREE, width, height, drawFn, repeatX = 1, repeatY = 1) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  drawFn(ctx, width, height);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  if (repeatX > 1 || repeatY > 1) {
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeatX, repeatY);
  }
  tex.needsUpdate = true;
  return tex;
}

export function drawFactionEmblem(ctx, faction, x, y, w, h) {
  ctx.save();
  if (faction === 'us_flag') {
    // Crisp miniature US Stars & Stripes patch
    const stripeH = h / 7;
    for (let i = 0; i < 7; i++) {
      ctx.fillStyle = i % 2 === 0 ? '#dc2626' : '#f8fafc';
      ctx.fillRect(x, y + i * stripeH, w, stripeH + 0.5);
    }
    ctx.fillStyle = '#1d4ed8';
    ctx.fillRect(x, y, w * 0.46, h * 0.54);
    ctx.fillStyle = '#ffffff';
    for (let r = 0; r < 3; r++) {
      for (let c = 0; c < 3; c++) {
        ctx.fillRect(x + w * 0.06 + c * (w * 0.13), y + h * 0.08 + r * (h * 0.15), Math.max(2, w * 0.05), Math.max(2, h * 0.06));
      }
    }
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = Math.max(1.5, w * 0.03);
    ctx.strokeRect(x, y, w, h);
  } else if (faction === 'communist_star' || faction === 'vietnam_communist' || faction === 'soviet_star') {
    // Crimson shield + bold 5-point golden yellow star
    ctx.fillStyle = '#dc2626';
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = '#facc15';
    ctx.lineWidth = Math.max(1.5, w * 0.04);
    ctx.strokeRect(x, y, w, h);
    const cx = x + w / 2;
    const cy = y + h / 2;
    const outerR = Math.min(w, h) * 0.36;
    const innerR = outerR * 0.42;
    ctx.fillStyle = '#facc15';
    ctx.beginPath();
    for (let i = 0; i < 10; i++) {
      const r = i % 2 === 0 ? outerR : innerR;
      const a = -Math.PI / 2 + (i * Math.PI) / 5;
      const px = cx + Math.cos(a) * r;
      const py = cy + Math.sin(a) * r;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.fill();
  } else if (faction === 'south_vietnam') {
    ctx.fillStyle = '#facc15';
    ctx.fillRect(x, y, w, h);
    ctx.fillStyle = '#dc2626';
    for (const fy of [0.28, 0.47, 0.66]) {
      ctx.fillRect(x, y + h * fy, w, h * 0.1);
    }
  } else if (faction === 'india_flag') {
    ctx.fillStyle = '#f97316'; ctx.fillRect(x, y, w, h / 3);
    ctx.fillStyle = '#ffffff'; ctx.fillRect(x, y + h / 3, w, h / 3);
    ctx.fillStyle = '#16a34a'; ctx.fillRect(x, y + (2 * h) / 3, w, h / 3);
    ctx.strokeStyle = '#1d4ed8'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(x + w / 2, y + h / 2, h * 0.13, 0, Math.PI * 2); ctx.stroke();
  } else if (faction === 'press') {
    ctx.fillStyle = '#0f172a';
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2;
    ctx.strokeRect(x, y, w, h);
    ctx.fillStyle = '#ffffff';
    ctx.font = `900 ${Math.max(10, Math.floor(h * 0.56))}px Inter, Arial, sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('PRESS', x + w / 2, y + h / 2);
  } else if (faction === 'un_blue') {
    ctx.fillStyle = '#0284c7';
    ctx.fillRect(x, y, w, h);
    ctx.fillStyle = '#ffffff';
    ctx.font = `900 ${Math.max(10, Math.floor(h * 0.55))}px Inter, Arial, sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('UN', x + w / 2, y + h / 2);
  } else {
    ctx.fillStyle = '#f59e0b';
    ctx.fillRect(x, y, w, h);
  }
  ctx.restore();
}

export function createUniformTorsoTexture(THREE, opts = {}) {
  const torsoColor = opts.torsoColor || '#1e3a8a';
  const accentColor = opts.accentColor || '#fbbf24';
  const outfit = opts.outfit || 'standard';
  const faction = opts.faction || 'none';

  return makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = torsoColor;
    ctx.fillRect(0, 0, w, h);

    if (outfit === 'us_embassy_officer' || outfit === 'diplomat') {
      // Crisp white dress shirt V-neck + dark navy suit lapels + crimson tie
      ctx.fillStyle = '#f8fafc';
      ctx.beginPath();
      ctx.moveTo(w * 0.34, 0); ctx.lineTo(w * 0.66, 0); ctx.lineTo(w * 0.5, h * 0.58);
      ctx.closePath(); ctx.fill();
      ctx.fillStyle = '#b91c1c';
      ctx.beginPath();
      ctx.moveTo(w * 0.46, 0); ctx.lineTo(w * 0.54, 0); ctx.lineTo(w * 0.56, h * 0.54);
      ctx.lineTo(w * 0.5, h * 0.64); ctx.lineTo(w * 0.44, h * 0.54);
      ctx.closePath(); ctx.fill();
      // Suit buttons & pocket
      ctx.fillStyle = '#0f172a';
      ctx.fillRect(w * 0.16, h * 0.62, w * 0.2, 8);
      ctx.fillRect(w * 0.64, h * 0.62, w * 0.2, 8);
      // Bold US Flag or faction patch right on suit coat chest!
      if (faction && faction !== 'none') {
        drawFactionEmblem(ctx, faction, w * 0.62, h * 0.18, 66, 42);
      }
      // Diplomatic ID badge on left chest
      ctx.fillStyle = '#e2e8f0';
      ctx.fillRect(w * 0.16, h * 0.22, 46, 56);
      ctx.fillStyle = '#1d4ed8';
      ctx.fillRect(w * 0.16, h * 0.22, 46, 14);
    } else if (outfit === 'us_soldier' || outfit === 'communist_soldier' || outfit === 'communist_officer') {
      // Tactical military pockets, collar tabs, belt & prominent faction patch on chest
      ctx.fillStyle = 'rgba(0,0,0,0.22)';
      ctx.fillRect(w * 0.12, h * 0.48, w * 0.30, h * 0.26);
      ctx.fillRect(w * 0.58, h * 0.48, w * 0.30, h * 0.26);
      // Belt
      ctx.fillStyle = '#292524';
      ctx.fillRect(0, h * 0.80, w, h * 0.15);
      ctx.fillStyle = '#d4af37';
      ctx.fillRect(w * 0.42, h * 0.81, w * 0.16, h * 0.13);
      // Collar insignia
      if (outfit === 'communist_soldier' || outfit === 'communist_officer') {
        ctx.fillStyle = '#dc2626';
        ctx.fillRect(w * 0.26, h * 0.04, 34, 18);
        ctx.fillRect(w * 0.60, h * 0.04, 34, 18);
      }
      if (faction && faction !== 'none') {
        drawFactionEmblem(ctx, faction, w * 0.56, h * 0.14, 76, 48);
      }
    } else if (outfit === 'press') {
      ctx.fillStyle = '#1e293b';
      ctx.fillRect(0, 0, w, h);
      drawFactionEmblem(ctx, 'press', w * 0.18, h * 0.24, w * 0.64, h * 0.34);
    } else if (outfit === 'news_anchor_suit' || outfit === 'president_suit') {
      // Crisp 1960s/70s broadcast / presidential suit with white shirt, tie & lapel pin
      ctx.fillStyle = outfit === 'president_suit' ? '#172554' : '#1f2937';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = '#f8fafc';
      ctx.beginPath();
      ctx.moveTo(w * 0.33, 0); ctx.lineTo(w * 0.67, 0); ctx.lineTo(w * 0.5, h * 0.62);
      ctx.closePath(); ctx.fill();
      ctx.fillStyle = outfit === 'president_suit' ? '#dc2626' : '#0284c7';
      ctx.beginPath();
      ctx.moveTo(w * 0.45, 0); ctx.lineTo(w * 0.55, 0); ctx.lineTo(w * 0.57, h * 0.58);
      ctx.lineTo(w * 0.5, h * 0.68); ctx.lineTo(w * 0.43, h * 0.58);
      ctx.closePath(); ctx.fill();
      ctx.fillStyle = '#f8fafc';
      ctx.fillRect(w * 0.65, h * 0.30, 34, 10); // pocket square
      if (faction && faction !== 'none') {
        drawFactionEmblem(ctx, faction, w * 0.65, h * 0.14, 48, 30);
      }
    } else if (outfit === 'civilian_plaid') {
      ctx.fillStyle = torsoColor;
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = 'rgba(0,0,0,0.22)';
      for (let i = 0; i < w; i += 32) ctx.fillRect(i, 0, 10, h);
      for (let j = 0; j < h; j += 32) ctx.fillRect(0, j, w, 10);
      ctx.fillStyle = accentColor;
      for (let i = 16; i < w; i += 64) ctx.fillRect(i, 0, 4, h);
      for (let j = 16; j < h; j += 64) ctx.fillRect(0, j, w, 4);
      ctx.fillStyle = '#1e293b';
      for (let b = 0; b < 4; b++) ctx.fillRect(w * 0.48, 38 + b * 48, 10, 10);
    } else if (outfit === 'civilian_sweater' || outfit === 'civilian_dress') {
      ctx.fillStyle = torsoColor;
      ctx.fillRect(0, 0, w, h);
      // Warm knit collar + horizontal retro 1970s stripe band
      ctx.fillStyle = '#f8fafc';
      ctx.beginPath();
      ctx.arc(w / 2, 0, 46, 0, Math.PI);
      ctx.fill();
      ctx.fillStyle = accentColor;
      ctx.fillRect(0, h * 0.38, w, h * 0.14);
      ctx.fillStyle = 'rgba(255,255,255,0.28)';
      ctx.fillRect(0, h * 0.54, w, h * 0.05);
    } else if (outfit === 'civilian_jacket' || outfit === 'protester_denim') {
      ctx.fillStyle = torsoColor;
      ctx.fillRect(0, 0, w, h);
      // Inner t-shirt + open retro jacket lapels + pockets
      ctx.fillStyle = accentColor;
      ctx.fillRect(w * 0.35, 0, w * 0.30, h);
      ctx.fillStyle = 'rgba(0,0,0,0.25)';
      ctx.fillRect(w * 0.33, 0, 8, h);
      ctx.fillRect(w * 0.65, 0, 8, h);
      ctx.fillRect(w * 0.10, h * 0.54, w * 0.18, h * 0.24);
      ctx.fillRect(w * 0.72, h * 0.54, w * 0.18, h * 0.24);
    } else {
      // Standard sash / chest emblem
      ctx.fillStyle = accentColor;
      ctx.fillRect(0, h * 0.72, w, h * 0.12);
      if (faction && faction !== 'none') {
        drawFactionEmblem(ctx, faction, w * 0.58, h * 0.18, 68, 44);
      }
    }
  });
}

export function createSkyGradientTexture(THREE, mood = 'daylight_clear') {
  return makeCanvasTexture(THREE, 512, 512, (ctx, w, h) => {
    const grd = ctx.createLinearGradient(0, 0, 0, h);
    if (mood === 'daylight_clear') {
      grd.addColorStop(0.0, '#1e6bd6');
      grd.addColorStop(0.45, '#68b5f8');
      grd.addColorStop(0.78, '#d9eefc');
      grd.addColorStop(1.0, '#f5e6c8');
    } else if (mood === 'tropical_overcast') {
      grd.addColorStop(0.0, '#4f6d7a');
      grd.addColorStop(0.45, '#89a7b3');
      grd.addColorStop(0.80, '#c6d8db');
      grd.addColorStop(1.0, '#9fb5a1');
    } else if (mood === 'golden_sunset') {
      grd.addColorStop(0.0, '#2b2d5c');
      grd.addColorStop(0.36, '#9c3d41');
      grd.addColorStop(0.68, '#f08a38');
      grd.addColorStop(1.0, '#ffd88a');
    } else if (mood === 'indoor_bright') {
      grd.addColorStop(0.0, '#d6cfc2');
      grd.addColorStop(0.55, '#c4b8a6');
      grd.addColorStop(1.0, '#8f7d67');
    } else {
      // tense_night
      grd.addColorStop(0.0, '#070b1a');
      grd.addColorStop(0.55, '#17203a');
      grd.addColorStop(1.0, '#2a1d2e');
    }
    ctx.fillStyle = grd;
    ctx.fillRect(0, 0, w, h);

    // Subtle soft daylight clouds for bright/overcast/sunset moods
    if (mood === 'daylight_clear' || mood === 'golden_sunset' || mood === 'tropical_overcast') {
      ctx.fillStyle = mood === 'golden_sunset' ? 'rgba(255, 224, 178, 0.25)' : 'rgba(255, 255, 255, 0.34)';
      for (let i = 0; i < 14; i++) {
        const cx = ((i * 89) % w);
        const cy = 90 + ((i * 47) % 190);
        ctx.beginPath();
        ctx.ellipse(cx, cy, 70 + (i % 3) * 28, 18 + (i % 2) * 10, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  });
}

export function createProceduralTextures(THREE) {
  const stoneTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#736a5e';
    ctx.fillRect(0, 0, w, h);
    const rows = 8;
    const cols = 4;
    const bh = h / rows;
    const bw = w / cols;
    for (let r = 0; r < rows; r++) {
      const offset = (r % 2) * (bw * 0.5);
      for (let c = -1; c <= cols; c++) {
        const shade = 96 + ((r * 37 + c * 53) & 31);
        ctx.fillStyle = `rgb(${shade + 10}, ${shade + 4}, ${shade - 4})`;
        ctx.fillRect(c * bw + offset + 2, r * bh + 2, bw - 4, bh - 4);
      }
    }
  }, 6, 6);

  const cobbleTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#5a5650';
    ctx.fillRect(0, 0, w, h);
    for (let y = 0; y < 8; y++) {
      for (let x = 0; x < 8; x++) {
        const v = 88 + ((x * 29 + y * 47) % 36);
        ctx.fillStyle = `rgb(${v + 6}, ${v + 2}, ${v - 2})`;
        ctx.beginPath();
        ctx.roundRect(x * 32 + 2 + ((y % 2) * 8) % 16, y * 32 + 2, 26, 26, 6);
        ctx.fill();
      }
    }
  }, 8, 8);

  const grassTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#3f5e32';
    ctx.fillRect(0, 0, w, h);
    for (let i = 0; i < 650; i++) {
      const gx = (i * 53) % w;
      const gy = (i * 97) % h;
      ctx.fillStyle = i % 3 === 0 ? '#4e733b' : (i % 3 === 1 ? '#2f4925' : '#6b7042');
      ctx.fillRect(gx, gy, 5, 11);
    }
  }, 8, 8);

  const concreteTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#8b8d8e';
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = 'rgba(40,42,46,0.28)';
    ctx.lineWidth = 2;
    for (let i = 0; i <= w; i += 64) {
      ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, h); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(w, i); ctx.stroke();
    }
  }, 6, 6);

  const woodTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#7c4f2b';
    ctx.fillRect(0, 0, w, h);
    for (let i = 0; i < 6; i++) {
      const y = i * (h / 6);
      ctx.fillStyle = i % 2 === 0 ? '#8a5933' : '#6d4323';
      ctx.fillRect(0, y + 2, w, h / 6 - 3);
      ctx.strokeStyle = 'rgba(20,10,4,0.35)';
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }
  }, 4, 4);

  const blueprintTex = makeCanvasTexture(THREE, 512, 512, (ctx, w, h) => {
    ctx.fillStyle = '#09111f';
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = 'rgba(0, 212, 170, 0.14)';
    ctx.lineWidth = 1;
    for (let i = 0; i <= w; i += 32) {
      ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, h); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(w, i); ctx.stroke();
    }
    ctx.strokeStyle = 'rgba(0, 212, 170, 0.34)';
    ctx.lineWidth = 2;
    for (let i = 0; i <= w; i += 128) {
      ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, h); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(w, i); ctx.stroke();
    }
  }, 6, 6);

  const parchmentTex = makeCanvasTexture(THREE, 512, 512, (ctx, w, h) => {
    const grd = ctx.createLinearGradient(0, 0, w, h);
    grd.addColorStop(0, '#e3cb9d');
    grd.addColorStop(1, '#c5a268');
    ctx.fillStyle = grd;
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(56, 132, 155, 0.38)';
    ctx.fillRect(0, 0, w, 90);
    ctx.fillRect(360, 280, 152, 232);
    ctx.strokeStyle = '#991b1b';
    ctx.setLineDash([10, 6]);
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(60, 420);
    ctx.bezierCurveTo(150, 320, 260, 240, 390, 140);
    ctx.stroke();
    ctx.setLineDash([]);
  });

  return { stoneTex, cobbleTex, grassTex, concreteTex, woodTex, blueprintTex, parchmentTex };
}

export function createRobloxFaceTexture(THREE, expression = 'determined', skinColor = '#f1c27d', opts = {}) {
  const blink = Boolean(opts.blink);
  const mouthOpen = Boolean(opts.mouthOpen);
  return makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = skinColor;
    ctx.fillRect(0, 0, w, h);

    // Subtle top/chin painted shading for crisp toy depth (inspired by viral R6 story shorts)
    const topShade = ctx.createLinearGradient(0, 0, 0, 44);
    topShade.addColorStop(0, 'rgba(70, 30, 22, 0.22)');
    topShade.addColorStop(1, 'rgba(70, 30, 22, 0.0)');
    ctx.fillStyle = topShade;
    ctx.fillRect(0, 0, w, 44);

    // Warm radial cheek blush
    const blush = (cx, cy) => {
      const rg = ctx.createRadialGradient(cx, cy, 4, cx, cy, 26);
      rg.addColorStop(0, 'rgba(225, 105, 92, 0.28)');
      rg.addColorStop(1, 'rgba(225, 105, 92, 0)');
      ctx.fillStyle = rg;
      ctx.beginPath(); ctx.arc(cx, cy, 26, 0, Math.PI * 2); ctx.fill();
    };
    blush(64, 152);
    blush(192, 152);

    // Eyes (with blinking, hollow shock, squeezed cry, angry, and gleaming white highlights)
    ctx.strokeStyle = '#14171f';
    ctx.fillStyle = '#14171f';
    ctx.lineCap = 'round';
    const drawDotEye = (ex, ey, rX = 12, rY = 17) => {
      ctx.fillStyle = '#14171f';
      ctx.beginPath(); ctx.ellipse(ex, ey, rX, rY, 0, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#ffffff';
      ctx.beginPath(); ctx.arc(ex - 3.5, ey - 5.5, 4.2, 0, Math.PI * 2); ctx.fill();
    };

    if (blink) {
      ctx.lineWidth = 8;
      ctx.beginPath(); ctx.moveTo(70, 114); ctx.lineTo(106, 114); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(150, 114); ctx.lineTo(186, 114); ctx.stroke();
    } else if (expression === 'cry') {
      // Squeezed shut crying eyes (> <) + glistening blue tear streaks!
      ctx.lineWidth = 8;
      ctx.beginPath(); ctx.moveTo(70, 104); ctx.lineTo(104, 116); ctx.lineTo(70, 128); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(186, 104); ctx.lineTo(152, 116); ctx.lineTo(186, 128); ctx.stroke();
      ctx.fillStyle = '#38bdf8';
      ctx.beginPath(); ctx.ellipse(84, 146, 7, 15, 0.12, 0, Math.PI * 2); ctx.fill();
      ctx.beginPath(); ctx.ellipse(172, 146, 7, 15, -0.12, 0, Math.PI * 2); ctx.fill();
    } else if (expression === 'shock' || expression === 'surprised' || expression === 'scream') {
      // Hollow wide shocked eyes with small pinprick pupils
      for (const ex of [88, 168]) {
        ctx.fillStyle = '#ffffff';
        ctx.beginPath(); ctx.ellipse(ex, 114, 18, 22, 0, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = '#14171f'; ctx.lineWidth = 6; ctx.stroke();
        ctx.fillStyle = '#14171f';
        ctx.beginPath(); ctx.arc(ex, 116, 6.5, 0, Math.PI * 2); ctx.fill();
      }
    } else if (expression === 'despair' || expression === 'worried') {
      drawDotEye(88, 118, 12, 16);
      drawDotEye(168, 118, 12, 16);
      if (expression === 'despair') {
        // Glistening teardrops beneath worried eyes
        ctx.fillStyle = 'rgba(56, 189, 248, 0.88)';
        ctx.beginPath(); ctx.ellipse(80, 145, 5.5, 11, 0.1, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.ellipse(176, 145, 5.5, 11, -0.1, 0, Math.PI * 2); ctx.fill();
      }
    } else {
      drawDotEye(88, 114, 12, 16);
      drawDotEye(168, 114, 12, 16);
    }

    // Expressive Bold Eyebrows (0.03 * S stroke for distance legibility!)
    ctx.strokeStyle = '#231610';
    ctx.lineWidth = 8.5;
    if (expression === 'angry' || expression === 'serious' || expression === 'determined') {
      const dip = expression === 'angry' ? 22 : 13;
      ctx.beginPath(); ctx.moveTo(62, 78); ctx.lineTo(108, 78 + dip); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(194, 78); ctx.lineTo(148, 78 + dip); ctx.stroke();
    } else if (expression === 'despair' || expression === 'worried' || expression === 'cry') {
      // Upturned inner worried/grief brows
      ctx.beginPath(); ctx.moveTo(62, 94); ctx.lineTo(108, 76); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(194, 94); ctx.lineTo(148, 76); ctx.stroke();
    } else if (expression === 'shock' || expression === 'surprised' || expression === 'scream') {
      ctx.beginPath(); ctx.moveTo(64, 74); ctx.lineTo(108, 66); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(192, 74); ctx.lineTo(148, 66); ctx.stroke();
    } else {
      ctx.beginPath(); ctx.moveTo(66, 84); ctx.lineTo(106, 82); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(150, 82); ctx.lineTo(190, 84); ctx.stroke();
    }

    // Mouths (with talking animation override for non-extreme mouths)
    ctx.strokeStyle = '#231610';
    ctx.lineWidth = 7.5;
    if (mouthOpen && !['shock', 'surprised', 'scream', 'cry', 'despair'].includes(expression)) {
      ctx.fillStyle = '#3b1111';
      ctx.beginPath(); ctx.ellipse(128, 174, 22, 15, 0, 0, Math.PI * 2); ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#ef4444';
      ctx.beginPath(); ctx.ellipse(128, 182, 12, 5, 0, 0, Math.PI * 2); ctx.fill();
    } else if (expression === 'happy') {
      ctx.beginPath(); ctx.arc(128, 154, 32, 0.15 * Math.PI, 0.85 * Math.PI); ctx.stroke();
    } else if (expression === 'shock' || expression === 'surprised') {
      ctx.fillStyle = '#2b1010';
      ctx.beginPath(); ctx.ellipse(128, 176, 17, 23, 0, 0, Math.PI * 2); ctx.fill();
      ctx.stroke();
    } else if (expression === 'scream' || expression === 'cry') {
      ctx.fillStyle = '#3b1111';
      ctx.beginPath(); ctx.roundRect(96, 158, 64, 38, 14); ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(102, 161, 52, 8);
    } else if (expression === 'despair' || expression === 'worried') {
      // Deeply downturned sad/devastated frown
      ctx.beginPath();
      ctx.arc(128, 198, 28, 1.18 * Math.PI, 1.82 * Math.PI);
      ctx.stroke();
    } else if (expression === 'angry') {
      ctx.beginPath();
      ctx.moveTo(96, 180); ctx.quadraticCurveTo(128, 162, 160, 180);
      ctx.stroke();
    } else if (expression === 'serious') {
      ctx.beginPath(); ctx.moveTo(100, 174); ctx.lineTo(156, 172); ctx.stroke();
    } else {
      ctx.beginPath(); ctx.arc(128, 162, 24, 0.14 * Math.PI, 0.78 * Math.PI); ctx.stroke();
    }
  });
}

export function createCalloutBillboard(THREE, text, accentHex = '#00d4aa', subLabel = '') {
  const display = String(text || '').trim().slice(0, 48);
  const sub = String(subLabel || '').trim().slice(0, 40);
  if (!display) return null;

  const tex = makeCanvasTexture(THREE, 768, 220, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(10, 14, 24, 0.86)';
    ctx.beginPath(); ctx.roundRect(14, 14, w - 28, h - 28, 26); ctx.fill();
    ctx.strokeStyle = accentHex; ctx.lineWidth = 5;
    ctx.beginPath(); ctx.roundRect(14, 14, w - 28, h - 28, 26); ctx.stroke();
    ctx.fillStyle = accentHex; ctx.fillRect(42, 34, 68, 7);
    if (sub) {
      ctx.fillStyle = accentHex;
      ctx.font = 'bold 24px Inter, Arial, sans-serif';
      ctx.fillText(sub.toUpperCase(), 126, 46);
    }
    ctx.fillStyle = '#f8fafc';
    const fontSize = display.length > 26 ? 34 : 44;
    ctx.font = `800 ${fontSize}px Inter, Arial, sans-serif`;
    ctx.textBaseline = 'middle';
    ctx.fillText(display, 42, sub ? 128 : 114, w - 84);
  });

  const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, side: THREE.DoubleSide });
  return new THREE.Mesh(new THREE.PlaneGeometry(4.2, 1.2), mat);
}

export function createRoleBadgeBillboard(THREE, label, faction = 'none') {
  const txt = String(label || '').trim().slice(0, 26);
  if (!txt) return null;
  const accent = faction === 'us_flag' ? '#3b82f6' : ((faction === 'communist_star' || faction === 'vietnam_communist') ? '#ef4444' : '#fbbf24');
  const tex = makeCanvasTexture(THREE, 420, 88, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(10, 14, 22, 0.85)';
    ctx.beginPath(); ctx.roundRect(8, 8, w - 16, h - 16, 18); ctx.fill();
    ctx.strokeStyle = accent; ctx.lineWidth = 4;
    ctx.beginPath(); ctx.roundRect(8, 8, w - 16, h - 16, 18); ctx.stroke();
    let textStartX = 24;
    if (faction && faction !== 'none') {
      drawFactionEmblem(ctx, faction, 22, 22, 58, 42);
      textStartX = 94;
    }
    ctx.fillStyle = '#f8fafc';
    ctx.font = '800 26px Inter, Arial, sans-serif';
    ctx.textBaseline = 'middle';
    ctx.fillText(txt.toUpperCase(), textStartX, h / 2, w - textStartX - 20);
  });
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false })
  );
  sprite.scale.set(1.95, 0.42, 1);
  return sprite;
}

export function createAnimatedFlagPole(THREE, faction = 'us_flag', height = 6.2) {
  const grp = new THREE.Group();
  const pole = new THREE.Mesh(
    new THREE.CylinderGeometry(0.06, 0.08, height, 10),
    new THREE.MeshStandardMaterial({ color: '#cbd5e1', metalness: 0.75, roughness: 0.25 })
  );
  pole.position.y = height / 2;
  pole.castShadow = true;
  const finial = new THREE.Mesh(
    new THREE.SphereGeometry(0.13, 12, 12),
    new THREE.MeshStandardMaterial({ color: '#fbbf24', metalness: 0.8, roughness: 0.2 })
  );
  finial.position.y = height + 0.08;

  const flagTex = makeCanvasTexture(THREE, 256, 160, (ctx, w, h) => {
    drawFactionEmblem(ctx, faction, 0, 0, w, h);
  });
  const flagGeo = new THREE.PlaneGeometry(2.2, 1.35, 14, 6);
  const flagMat = new THREE.MeshStandardMaterial({ map: flagTex, side: THREE.DoubleSide, roughness: 0.55 });
  const flagMesh = new THREE.Mesh(flagGeo, flagMat);
  flagMesh.position.set(1.12, height - 0.78, 0);
  flagMesh.castShadow = true;
  grp.add(pole, finial, flagMesh);

  const origPos = flagGeo.attributes.position.array.slice();
  const update = (t) => {
    const arr = flagGeo.attributes.position.array;
    for (let i = 0; i < arr.length; i += 3) {
      const lx = origPos[i] + 1.1; // 0 at pole -> 2.2 at outer tip
      const factor = Math.max(0, lx / 2.2);
      arr[i + 2] = Math.sin(lx * 3.4 - t * 6.5) * 0.22 * factor;
      arr[i + 1] = origPos[i + 1] + Math.cos(lx * 2.2 - t * 5.0) * 0.06 * factor;
    }
    flagGeo.attributes.position.needsUpdate = true;
    flagGeo.computeVertexNormals();
  };
  return { group: grp, update };
}

export function createHueyHelicopter(THREE) {
  const grp = new THREE.Group();
  const oliveMat = new THREE.MeshStandardMaterial({ color: '#3f5334', roughness: 0.55, metalness: 0.2 });
  const glassMat = new THREE.MeshStandardMaterial({ color: '#38bdf8', roughness: 0.15, metalness: 0.7, transparent: true, opacity: 0.8 });
  const darkMat = new THREE.MeshStandardMaterial({ color: '#111827', roughness: 0.4, metalness: 0.6 });

  const body = new THREE.Mesh(new THREE.BoxGeometry(3.4, 1.35, 1.65), oliveMat);
  body.castShadow = true;
  const nose = new THREE.Mesh(new THREE.BoxGeometry(1.05, 1.0, 1.55), glassMat);
  nose.position.set(2.0, -0.08, 0);
  const tailBoom = new THREE.Mesh(new THREE.BoxGeometry(3.8, 0.36, 0.36), oliveMat);
  tailBoom.position.set(-3.4, 0.25, 0);
  const tailFin = new THREE.Mesh(new THREE.BoxGeometry(0.55, 1.25, 0.16), oliveMat);
  tailFin.position.set(-5.1, 0.72, 0);

  // US star insignia on fuselage side
  const sidePatchTex = makeCanvasTexture(THREE, 128, 80, (ctx, w, h) => drawFactionEmblem(ctx, 'us_flag', 0, 0, w, h));
  const sideBadge = new THREE.Mesh(new THREE.PlaneGeometry(0.9, 0.56), new THREE.MeshBasicMaterial({ map: sidePatchTex, side: THREE.DoubleSide }));
  sideBadge.position.set(0.2, 0.05, 0.84);

  // Skids
  for (const sz of [-0.75, 0.75]) {
    const skid = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 3.6, 8), darkMat);
    skid.rotation.z = Math.PI / 2;
    skid.position.set(0.2, -1.05, sz);
    grp.add(skid);
  }

  // Spinning main rotor + tail rotor
  const mainRotor = new THREE.Group();
  mainRotor.position.set(0.1, 1.05, 0);
  const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.11, 0.55, 8), darkMat);
  mast.position.y = -0.2;
  const blade1 = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.05, 0.24), darkMat);
  const blade2 = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.05, 7.2), darkMat);
  mainRotor.add(mast, blade1, blade2);

  const tailRotor = new THREE.Group();
  tailRotor.position.set(-5.15, 0.85, 0.2);
  const tb = new THREE.Mesh(new THREE.BoxGeometry(0.14, 1.4, 0.05), darkMat);
  tailRotor.add(tb);

  grp.add(body, nose, tailBoom, tailFin, sideBadge, mainRotor, tailRotor);
  return {
    group: grp,
    update: (t) => {
      mainRotor.rotation.y = t * 24.0;
      tailRotor.rotation.z = t * 32.0;
    },
  };
}

export function createMilitaryVehicle(THREE, faction = 'us_flag') {
  const grp = new THREE.Group();
  const bodyMat = new THREE.MeshStandardMaterial({
    color: faction === 'communist_star' ? '#4a5d3a' : '#3d4f32',
    roughness: 0.65,
  });
  const wheelMat = new THREE.MeshStandardMaterial({ color: '#171717', roughness: 0.85 });
  const cab = new THREE.Mesh(new THREE.BoxGeometry(2.1, 1.25, 1.75), bodyMat);
  cab.position.set(1.1, 1.05, 0); cab.castShadow = true;
  const bed = new THREE.Mesh(new THREE.BoxGeometry(2.8, 1.45, 1.85), new THREE.MeshStandardMaterial({ color: '#5c6648', roughness: 0.8 }));
  bed.position.set(-1.35, 1.15, 0); bed.castShadow = true;

  const badgeTex = makeCanvasTexture(THREE, 128, 80, (ctx, w, h) => drawFactionEmblem(ctx, faction, 0, 0, w, h));
  const doorBadge = new THREE.Mesh(new THREE.PlaneGeometry(0.65, 0.42), new THREE.MeshBasicMaterial({ map: badgeTex, side: THREE.DoubleSide }));
  doorBadge.position.set(1.1, 1.0, 0.89);

  const wheels = [];
  for (const wx of [-1.8, 1.35]) {
    for (const wz of [-0.95, 0.95]) {
      const wMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.42, 0.28, 14), wheelMat);
      wMesh.rotation.x = Math.PI / 2;
      wMesh.position.set(wx, 0.42, wz);
      grp.add(wMesh);
      wheels.push(wMesh);
    }
  }
  grp.add(cab, bed, doorBadge);
  return {
    group: grp,
    update: (t) => {
      for (const w of wheels) w.rotation.z = -t * 5.0;
    },
  };
}

export function createPalmTree(THREE, x, z, scale = 1.0) {
  const grp = new THREE.Group();
  grp.position.set(x, 0, z);
  grp.scale.setScalar(scale);
  const trunkMat = new THREE.MeshStandardMaterial({ color: '#6b4c32', roughness: 0.85 });
  const leafMat = new THREE.MeshStandardMaterial({ color: '#2f6b2f', roughness: 0.65, side: THREE.DoubleSide });
  const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.28, 5.2, 8), trunkMat);
  trunk.position.y = 2.6; trunk.rotation.z = 0.08; trunk.castShadow = true;
  const crown = new THREE.Group();
  crown.position.set(-0.2, 5.1, 0);
  for (let i = 0; i < 6; i++) {
    const frond = new THREE.Mesh(new THREE.BoxGeometry(2.5, 0.08, 0.55), leafMat);
    const a = (i / 6) * Math.PI * 2;
    frond.position.set(Math.cos(a) * 1.1, -0.15, Math.sin(a) * 1.1);
    frond.rotation.y = -a;
    frond.rotation.z = -0.32;
    crown.add(frond);
  }
  grp.add(trunk, crown);
  return {
    group: grp,
    update: (t) => {
      crown.rotation.z = Math.sin(t * 1.8 + x) * 0.06;
    },
  };
}

export function createRobloxCharacter(THREE, opts = {}) {
  const skinColor = opts.skinColor || '#f1c27d';
  const outfit = opts.outfit || 'standard';
  const faction = opts.faction || 'none';
  const defaultTorso =
    outfit === 'us_embassy_officer' || outfit === 'diplomat' ? '#1e293b'
      : outfit === 'president_suit' ? '#172554'
      : outfit === 'news_anchor_suit' ? '#1f2937'
      : outfit === 'us_soldier' ? '#4b5d3b'
      : (outfit === 'communist_soldier' || outfit === 'communist_officer') ? '#6b6f47'
      : outfit === 'civilian_plaid' ? '#9a3412'
      : outfit === 'civilian_sweater' ? '#b45309'
      : outfit === 'civilian_jacket' ? '#334155'
      : outfit === 'civilian_dress' ? '#9f1239'
      : outfit === 'protester_denim' ? '#1d4ed8'
      : (opts.torsoColor || '#1e3a8a');
  const torsoColor = opts.torsoColor || defaultTorso;
  const limbColor = opts.limbColor || (
    outfit === 'us_embassy_officer' || outfit === 'president_suit' || outfit === 'news_anchor_suit' ? '#0f172a'
      : outfit.startsWith('civilian') || outfit === 'protester_denim' ? '#334155'
      : '#2f3a28'
  );
  const accentColor = opts.accentColor || (faction === 'communist_star' ? '#dc2626' : '#fbbf24');
  const expression = opts.expression || 'determined';
  const midExpression = opts.midExpression || '';
  const hairColor = opts.hairColor || '#261b14';
  const headgear = opts.headgear || (
    outfit === 'us_embassy_officer' ? 'officer_cap'
      : outfit === 'us_soldier' ? 'helmet'
      : (outfit === 'communist_soldier' || outfit === 'communist_officer') ? 'communist_cap'
      : outfit === 'civilian_dress' ? 'bob_hair'
      : outfit === 'president_suit' ? 'slick_back'
      : 'short_part'
  );
  const propType = opts.prop || 'none';
  const scale = Number(opts.scale || 1.0);

  const root = new THREE.Group();
  root.scale.setScalar(scale);

  // Soft radial contact shadow directly beneath feet so characters feel grounded (no floating look!)
  const shadowTex = makeCanvasTexture(THREE, 128, 128, (ctx, w, h) => {
    const grd = ctx.createRadialGradient(w / 2, h / 2, 6, w / 2, h / 2, w * 0.46);
    grd.addColorStop(0, 'rgba(0,0,0,0.62)');
    grd.addColorStop(0.65, 'rgba(0,0,0,0.22)');
    grd.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = grd;
    ctx.fillRect(0, 0, w, h);
  });
  const contactShadow = new THREE.Mesh(
    new THREE.PlaneGeometry(1.75, 1.45),
    new THREE.MeshBasicMaterial({ map: shadowTex, transparent: true, depthWrite: false })
  );
  contactShadow.rotation.x = -Math.PI / 2;
  contactShadow.position.y = 0.025;
  root.add(contactShadow);

  // Crisp matte toy materials (roughness 0.84, metalness 0 — authentic Roblox storytelling look!)
  const skinMat = new THREE.MeshStandardMaterial({ color: skinColor, roughness: 0.72, metalness: 0.0 });
  const torsoBaseMat = new THREE.MeshStandardMaterial({ color: torsoColor, roughness: 0.84, metalness: 0.02 });
  const torsoFrontTex = createUniformTorsoTexture(THREE, { torsoColor, accentColor, outfit, faction });
  const torsoFrontMat = new THREE.MeshStandardMaterial({ map: torsoFrontTex, roughness: 0.82, metalness: 0.02 });
  const legMat = new THREE.MeshStandardMaterial({ color: limbColor, roughness: 0.86, metalness: 0.0 });
  const accentMat = new THREE.MeshStandardMaterial({ color: accentColor, roughness: 0.55, metalness: 0.15 });
  const hairMat = new THREE.MeshStandardMaterial({ color: hairColor, roughness: 0.85, metalness: 0.0 });

  // Body container (allows sitting/kneeling/crouching Y shifts without moving contactShadow below floor!)
  const bodyGroup = new THREE.Group();
  root.add(bodyGroup);

  // Torso with crisp faction uniform / civilian clothes
  const torso = new THREE.Mesh(
    new THREE.BoxGeometry(1.06, 1.12, 0.56),
    [torsoBaseMat, torsoBaseMat, torsoBaseMat, torsoBaseMat, torsoFrontMat, torsoBaseMat]
  );
  torso.position.set(0, 1.65, 0);
  torso.castShadow = true;
  torso.receiveShadow = true;
  bodyGroup.add(torso);

  // Head pivot + dynamic expression/blink/lip-sync face texture cache!
  const headPivot = new THREE.Group();
  headPivot.position.set(0, 2.22, 0);
  const faceCache = {
    base: createRobloxFaceTexture(THREE, expression, skinColor),
    blink: createRobloxFaceTexture(THREE, expression, skinColor, { blink: true }),
    talk: createRobloxFaceTexture(THREE, expression, skinColor, { mouthOpen: true }),
  };
  if (midExpression && midExpression !== expression) {
    faceCache.mid = createRobloxFaceTexture(THREE, midExpression, skinColor);
    faceCache.midBlink = createRobloxFaceTexture(THREE, midExpression, skinColor, { blink: true });
    faceCache.midTalk = createRobloxFaceTexture(THREE, midExpression, skinColor, { mouthOpen: true });
  }
  const faceMat = new THREE.MeshStandardMaterial({ map: faceCache.base, roughness: 0.72, metalness: 0.0 });
  const headMesh = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.42, 0.72, 20), [skinMat, skinMat, skinMat]);
  headMesh.position.y = 0.38;
  headMesh.castShadow = true;
  const facePlate = new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.62, 0.08), faceMat);
  facePlate.position.set(0, 0.38, 0.39);
  headPivot.add(headMesh, facePlate);

  // Helper to stamp faction emblem onto front of cap/helmet!
  const makeCapEmblem = (fac) => {
    const eTex = makeCanvasTexture(THREE, 96, 64, (ctx, w, h) => drawFactionEmblem(ctx, fac, 0, 0, w, h));
    return new THREE.Mesh(new THREE.PlaneGeometry(0.32, 0.21), new THREE.MeshBasicMaterial({ map: eTex }));
  };

  if (headgear === 'officer_cap') {
    const capTop = new THREE.Mesh(new THREE.CylinderGeometry(0.50, 0.42, 0.24, 16), torsoBaseMat);
    capTop.position.set(0, 0.80, 0);
    const brim = new THREE.Mesh(new THREE.BoxGeometry(0.84, 0.06, 0.42), new THREE.MeshStandardMaterial({ color: '#0b0f19', roughness: 0.35 }));
    brim.position.set(0, 0.67, 0.40);
    const band = new THREE.Mesh(new THREE.CylinderGeometry(0.43, 0.43, 0.08, 16), accentMat);
    band.position.set(0, 0.70, 0);
    headPivot.add(capTop, brim, band);
    if (faction && faction !== 'none') {
      const emb = makeCapEmblem(faction);
      emb.position.set(0, 0.80, 0.47);
      headPivot.add(emb);
    }
  } else if (headgear === 'communist_cap' || headgear === 'pith_helmet') {
    const capMat = new THREE.MeshStandardMaterial({ color: '#55613b', roughness: 0.82 });
    const dome = new THREE.Mesh(new THREE.SphereGeometry(0.48, 16, 12, 0, Math.PI * 2, 0, Math.PI * 0.56), capMat);
    dome.position.set(0, 0.56, 0);
    const brim = new THREE.Mesh(new THREE.CylinderGeometry(0.58, 0.62, 0.06, 16), capMat);
    brim.position.set(0, 0.60, 0.05);
    const starBadge = makeCapEmblem(faction !== 'none' ? faction : 'communist_star');
    starBadge.position.set(0, 0.76, 0.46);
    headPivot.add(dome, brim, starBadge);
  } else if (headgear === 'crown') {
    const band = new THREE.Mesh(new THREE.CylinderGeometry(0.45, 0.43, 0.2, 8), accentMat);
    band.position.y = 0.76;
    headPivot.add(band);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const spike = new THREE.Mesh(new THREE.ConeGeometry(0.08, 0.22, 4), accentMat);
      spike.position.set(Math.cos(a) * 0.34, 0.92, Math.sin(a) * 0.34);
      headPivot.add(spike);
    }
  } else if (headgear === 'helmet') {
    const hMat = new THREE.MeshStandardMaterial({ color: outfit === 'us_soldier' ? '#3d4f32' : accentColor, roughness: 0.75 });
    const helm = new THREE.Mesh(new THREE.SphereGeometry(0.48, 16, 12, 0, Math.PI * 2, 0, Math.PI * 0.50), hMat);
    helm.position.y = 0.60;
    headPivot.add(helm);
    if (faction && faction !== 'none') {
      const emb = makeCapEmblem(faction);
      emb.position.set(0, 0.78, 0.45);
      headPivot.add(emb);
    }
  } else if (headgear === 'turban') {
    const turb = new THREE.Mesh(new THREE.TorusGeometry(0.36, 0.16, 10, 18), accentMat);
    turb.rotation.x = Math.PI / 2; turb.position.y = 0.72;
    const topCap = new THREE.Mesh(new THREE.SphereGeometry(0.38, 12, 10), accentMat);
    topCap.position.y = 0.76;
    headPivot.add(turb, topCap);
  } else if (headgear === 'glasses') {
    const hair = new THREE.Mesh(new THREE.BoxGeometry(0.86, 0.24, 0.86), hairMat);
    hair.position.set(0, 0.72, -0.02);
    const frameMat = new THREE.MeshStandardMaterial({ color: '#1e293b', roughness: 0.35 });
    const gL = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.15, 0.06), frameMat);
    gL.position.set(-0.16, 0.41, 0.45);
    const gR = gL.clone(); gR.position.x = 0.16;
    headPivot.add(hair, gL, gR);
  } else if (headgear === 'bob_hair' || headgear === 'ponytail') {
    const topH = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.26, 0.90), hairMat);
    topH.position.set(0, 0.72, -0.03);
    const backH = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.72, 0.22), hairMat);
    backH.position.set(0, 0.36, -0.40);
    const sideL = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.56, 0.62), hairMat);
    sideL.position.set(-0.44, 0.42, -0.10);
    const sideR = sideL.clone(); sideR.position.x = 0.44;
    headPivot.add(topH, backH, sideL, sideR);
    if (headgear === 'ponytail') {
      const tail = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.58, 0.26), hairMat);
      tail.position.set(0, 0.35, -0.56); tail.rotation.x = 0.28;
      headPivot.add(tail);
    }
  } else if (headgear === 'afro_70s') {
    const afro = new THREE.Mesh(new THREE.SphereGeometry(0.58, 16, 14), hairMat);
    afro.position.set(0, 0.66, -0.06);
    headPivot.add(afro);
  } else if (headgear === 'slick_back' || headgear === 'balding_president') {
    const sMat = new THREE.MeshStandardMaterial({ color: opts.hairColor || '#94a3b8', roughness: 0.78 });
    const topH = new THREE.Mesh(new THREE.BoxGeometry(0.86, 0.18, 0.84), sMat);
    topH.position.set(0, 0.72, -0.04);
    const backH = new THREE.Mesh(new THREE.BoxGeometry(0.86, 0.42, 0.16), sMat);
    backH.position.set(0, 0.50, -0.38);
    headPivot.add(topH, backH);
  } else if (headgear === 'cap') {
    const dome = new THREE.Mesh(new THREE.BoxGeometry(0.88, 0.24, 0.88), accentMat);
    dome.position.set(0, 0.72, 0);
    const brim = new THREE.Mesh(new THREE.BoxGeometry(0.84, 0.06, 0.42), accentMat);
    brim.position.set(0, 0.62, 0.44);
    headPivot.add(dome, brim);
    if (faction && faction !== 'none') {
      const emb = makeCapEmblem(faction);
      emb.position.set(0, 0.74, 0.46);
      headPivot.add(emb);
    }
  } else {
    // Classic clean blocky Roblox parted hair
    const topHair = new THREE.Mesh(new THREE.BoxGeometry(0.90, 0.24, 0.88), hairMat);
    topHair.position.set(0, 0.72, -0.02);
    const backHair = new THREE.Mesh(new THREE.BoxGeometry(0.88, 0.44, 0.16), hairMat);
    backHair.position.set(0, 0.48, -0.38);
    const fringe = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.12, 0.14), hairMat);
    fringe.position.set(-0.14, 0.64, 0.42);
    headPivot.add(topHair, backHair, fringe);
  }
  bodyGroup.add(headPivot);

  // Arms with shoulder flag patch (for uniformed factions)
  const makeArm = (side) => {
    const pivot = new THREE.Group();
    pivot.position.set(side * 0.76, 2.12, 0);
    const armMesh = new THREE.Mesh(new THREE.BoxGeometry(0.40, 1.05, 0.44), skinMat);
    armMesh.position.y = -0.45; armMesh.castShadow = true;
    const sleeve = new THREE.Mesh(new THREE.BoxGeometry(0.43, 0.64, 0.46), torsoBaseMat);
    sleeve.position.y = -0.26;
    pivot.add(armMesh, sleeve);
    if (faction && faction !== 'none') {
      const shTex = makeCanvasTexture(THREE, 96, 64, (ctx, w, h) => drawFactionEmblem(ctx, faction, 0, 0, w, h));
      const patch = new THREE.Mesh(new THREE.PlaneGeometry(0.26, 0.18), new THREE.MeshBasicMaterial({ map: shTex }));
      patch.position.set(side * 0.225, -0.18, 0);
      patch.rotation.y = side > 0 ? Math.PI / 2 : -Math.PI / 2;
      pivot.add(patch);
    }
    return pivot;
  };
  const leftArmPivot = makeArm(-1);
  const rightArmPivot = makeArm(1);
  bodyGroup.add(leftArmPivot, rightArmPivot);

  // Held narrative props (including 3D Protest Picket Signs, Newspapers, Lanterns, Binoculars, Dossiers!)
  let flameLight = null;
  if (propType === 'protest_sign') {
    const signTxt = String(opts.signText || 'END THE WAR').toUpperCase().slice(0, 18);
    // Group counter-rotated so when arm raises to -1.25 rad, the picket pole stands straight vertical & text is RIGHT-SIDE UP!
    const signHolder = new THREE.Group();
    signHolder.position.set(0, -0.92, 0.14);
    signHolder.rotation.x = 1.25;
    const pole = new THREE.Mesh(new THREE.BoxGeometry(0.08, 2.25, 0.08), new THREE.MeshStandardMaterial({ color: '#8b5a2b', roughness: 0.85 }));
    pole.position.set(0, 0.85, 0);
    const sTex = makeCanvasTexture(THREE, 256, 160, (ctx, w, h) => {
      ctx.fillStyle = '#f5eedc'; ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = '#dc2626'; ctx.lineWidth = 12; ctx.strokeRect(8, 8, w - 16, h - 16);
      ctx.fillStyle = '#111827'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.font = '900 34px Inter, Arial, sans-serif';
      const words = signTxt.split(' ');
      if (words.length >= 2) {
        const mid = Math.ceil(words.length / 2);
        ctx.fillText(words.slice(0, mid).join(' '), w / 2, h * 0.36, w - 34);
        ctx.fillText(words.slice(mid).join(' '), w / 2, h * 0.68, w - 34);
      } else {
        ctx.fillText(signTxt, w / 2, h / 2, w - 34);
      }
    });
    const board = new THREE.Mesh(
      new THREE.BoxGeometry(1.55, 0.96, 0.07),
      [
        new THREE.MeshStandardMaterial({ color: '#d6cbb8' }),
        new THREE.MeshStandardMaterial({ color: '#d6cbb8' }),
        new THREE.MeshStandardMaterial({ color: '#d6cbb8' }),
        new THREE.MeshStandardMaterial({ color: '#d6cbb8' }),
        new THREE.MeshStandardMaterial({ map: sTex, roughness: 0.85 }),
        new THREE.MeshStandardMaterial({ map: sTex, roughness: 0.85 }),
      ]
    );
    board.position.set(0, 1.95, 0);
    board.castShadow = true;
    signHolder.add(pole, board);
    rightArmPivot.add(signHolder);
  } else if (propType === 'newspaper') {
    const nTex = makeCanvasTexture(THREE, 256, 180, (ctx, w, h) => {
      ctx.fillStyle = '#f1ece1'; ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = '#111827'; ctx.fillRect(10, 12, w - 20, 34);
      ctx.fillStyle = '#ffffff'; ctx.font = '900 22px Georgia, serif'; ctx.textAlign = 'center';
      ctx.fillText('DAILY CHRONICLE', w / 2, 36);
      ctx.fillStyle = '#b91c1c'; ctx.font = '900 26px Inter, Arial, sans-serif';
      ctx.fillText(String(opts.headline || 'WAR NEWS').slice(0, 16), w / 2, 76);
      ctx.fillStyle = '#64748b';
      for (let i = 0; i < 4; i++) ctx.fillRect(16, 98 + i * 16, w - 32, 6);
    });
    const paper = new THREE.Mesh(new THREE.BoxGeometry(0.64, 0.44, 0.03), new THREE.MeshStandardMaterial({ map: nTex, roughness: 0.9 }));
    paper.position.set(-0.22, -0.78, 0.44);
    paper.rotation.x = -0.35;
    rightArmPivot.add(paper);
  } else if (propType === 'lantern') {
    const cage = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.16, 0.34, 8), new THREE.MeshStandardMaterial({ color: '#3f3f46', roughness: 0.6 }));
    cage.position.set(0, -1.04, 0.24);
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.10, 10, 10), new THREE.MeshBasicMaterial({ color: '#fbbf24' }));
    bulb.position.set(0, -1.04, 0.24);
    flameLight = new THREE.PointLight('#fb923c', 4.5, 10);
    flameLight.position.set(0, -1.04, 0.35);
    rightArmPivot.add(cage, bulb, flameLight);
  } else if (propType === 'binoculars') {
    const bMat = new THREE.MeshStandardMaterial({ color: '#111827', roughness: 0.4 });
    const bL = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.10, 0.32, 10), bMat);
    bL.rotation.x = Math.PI / 2; bL.position.set(-0.10, -0.88, 0.30);
    const bR = bL.clone(); bR.position.x = 0.10;
    rightArmPivot.add(bL, bR);
  } else if (propType === 'briefcase') {
    const bcase = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.44, 0.58), new THREE.MeshStandardMaterial({ color: '#3b2412', roughness: 0.65 }));
    bcase.position.set(0, -1.08, 0.08);
    rightArmPivot.add(bcase);
  } else if (propType === 'radio') {
    const body = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.34, 0.14), new THREE.MeshStandardMaterial({ color: '#1f2937' }));
    body.position.set(0, -0.92, 0.22);
    const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.015, 0.6, 6), new THREE.MeshStandardMaterial({ color: '#94a3b8' }));
    ant.position.set(0, -0.58, 0.22);
    rightArmPivot.add(body, ant);
  } else if (propType === 'clipboard' || propType === 'book' || propType === 'dossier') {
    const col = propType === 'dossier' ? '#d4b483' : '#e2e8f0';
    const board = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.08, 0.54), new THREE.MeshStandardMaterial({ color: col, roughness: 0.8 }));
    board.position.set(0, -0.92, 0.28);
    rightArmPivot.add(board);
  } else if (propType === 'flag_pole') {
    const miniPole = createAnimatedFlagPole(THREE, faction !== 'none' ? faction : 'us_flag', 2.4);
    miniPole.group.position.set(0, -0.95, 0.25);
    miniPole.group.scale.setScalar(0.55);
    rightArmPivot.add(miniPole.group);
  } else if (propType === 'torch') {
    const stick = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.04, 0.9, 8), new THREE.MeshStandardMaterial({ color: '#5c3a21' }));
    stick.rotation.x = Math.PI / 2; stick.position.set(0, -0.95, 0.35);
    const flame = new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.36, 8), new THREE.MeshBasicMaterial({ color: '#ff8c1a' }));
    flame.rotation.x = Math.PI / 2; flame.position.set(0, -0.95, 0.85);
    flameLight = new THREE.PointLight('#ff7b1c', 3.5, 9);
    flameLight.position.set(0, -0.95, 0.95);
    rightArmPivot.add(stick, flame, flameLight);
  } else if (propType === 'spear') {
    const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 2.6, 8), new THREE.MeshStandardMaterial({ color: '#6b4226' }));
    shaft.position.set(0, -0.65, 0.25);
    const tip = new THREE.Mesh(new THREE.ConeGeometry(0.11, 0.4, 4), new THREE.MeshStandardMaterial({ color: '#e2e8f0', metalness: 0.85, roughness: 0.2 }));
    tip.position.set(0, 0.8, 0.25);
    rightArmPivot.add(shaft, tip);
  } else if (propType === 'scroll') {
    const scroll = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 0.72, 12), new THREE.MeshStandardMaterial({ color: '#e7d5a8', roughness: 0.7 }));
    scroll.rotation.z = Math.PI / 2; scroll.position.set(0, -0.96, 0.24);
    rightArmPivot.add(scroll);
  } else if (propType === 'pointer') {
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.035, 1.35, 8), new THREE.MeshStandardMaterial({ color: '#38bdf8', emissive: '#0284c7', emissiveIntensity: 0.7 }));
    rod.rotation.x = Math.PI / 2.2; rod.position.set(0, -0.9, 0.55);
    rightArmPivot.add(rod);
  }

  // Legs
  const makeLeg = (side) => {
    const pivot = new THREE.Group();
    pivot.position.set(side * 0.27, 1.1, 0);
    const legMesh = new THREE.Mesh(new THREE.BoxGeometry(0.46, 1.08, 0.50), legMat);
    legMesh.position.y = -0.54; legMesh.castShadow = true; legMesh.receiveShadow = true;
    pivot.add(legMesh);
    return pivot;
  };
  const leftLegPivot = makeLeg(-1);
  const rightLegPivot = makeLeg(1);
  bodyGroup.add(leftLegPivot, rightLegPivot);

  // Floating role badge is strictly OPT-IN (default OFF for clean cinematic look!)
  if (opts.show_role_badge === true && opts.role_label) {
    const badge = createRoleBadgeBillboard(THREE, opts.role_label, faction);
    if (badge) {
      badge.position.set(0, 3.45, 0);
      bodyGroup.add(badge);
    }
  }

  const rigOut = {
    root,
    bodyGroup,
    torso,
    headPivot,
    leftArmPivot,
    rightArmPivot,
    leftLegPivot,
    rightLegPivot,
    faceMat,
    faceCache,
    hasMidFace: Boolean(faceCache.mid),
    flameLight,
    basePos: new THREE.Vector3(),
    endPos: null,
    baseRotY: 0,
    lookAtTarget: null,
  };
  // Tag for auto-coverage cinematography (camera finds real head positions & facing)
  root.userData.isCharacter = true;
  root.userData.rig = rigOut;
  contactShadow.userData.noBlock = true;
  return rigOut;
}

// Damped spring snap (keys reached in ~1.2 frames, ~15% overshoot, settles ~8 frames) — viral Roblox acting feel
function springSnapPose(dtSec) {
  if (dtSec <= 0) return 0;
  return 1 - Math.exp(-18 * dtSec) * Math.cos(30 * dtSec);
}

export function animateRobloxCharacter(rig, t, action = 'talk_gesture', phaseOffset = 0, progressU = 0) {
  const s = t + phaseOffset;
  const u = Math.max(0, Math.min(1, progressU));
  const sceneDur = u > 0.001 ? t / u : 8.0;
  const reactDt = t - 0.36 * sceneDur;
  if (rig.flameLight) {
    rig.flameLight.intensity = 3.2 + Math.sin(t * 14 + phaseOffset) * 0.7;
  }

  // Reset pose cleanly every frame
  if (rig.bodyGroup) {
    rig.bodyGroup.position.set(0, 0, 0);
    rig.bodyGroup.rotation.set(0, 0, 0);
  }
  rig.headPivot.rotation.set(0, 0, 0);
  rig.leftArmPivot.rotation.set(0, 0, 0);
  rig.rightArmPivot.rotation.set(0, 0, 0);
  rig.leftLegPivot.rotation.set(0, 0, 0);
  rig.rightLegPivot.rotation.set(0, 0, 0);

  // Live automatic blinking (every ~3.1s seeded by phaseOffset) + mid-scene expression swap + lip-sync!
  if (rig.faceMat && rig.faceCache) {
    const useMid = rig.hasMidFace && u >= 0.36;
    const blinkCycle = (s * 0.34 + 0.17) % 1.0;
    const isBlinking = blinkCycle > 0.965;
    const isTalking = ['news_anchor', 'talk_gesture', 'radio_call', 'point_command', 'point_explain'].includes(action)
      && (Math.sin(s * 15.0) > 0.15);
    let nextTex = useMid ? rig.faceCache.mid : rig.faceCache.base;
    if (isBlinking) {
      nextTex = useMid ? rig.faceCache.midBlink : rig.faceCache.blink;
    } else if (isTalking) {
      nextTex = useMid ? rig.faceCache.midTalk : rig.faceCache.talk;
    }
    if (rig.faceMat.map !== nextTex) {
      rig.faceMat.map = nextTex;
      rig.faceMat.needsUpdate = true;
    }
  }

  // Interpolate actual 3D world movement path if `endPos` is specified!
  if (rig.endPos) {
    rig.root.position.x = rig.basePos.x + (rig.endPos.x - rig.basePos.x) * u;
    rig.root.position.z = rig.basePos.z + (rig.endPos.z - rig.basePos.z) * u;
    const dx = rig.endPos.x - rig.basePos.x;
    const dz = rig.endPos.z - rig.basePos.z;
    if (Math.hypot(dx, dz) > 0.25) {
      rig.root.rotation.y = Math.atan2(dx, dz);
    }
  }

  // True Narrative Acting Poses!
  if (action === 'sit_watch_tv' || action === 'sit_despair') {
    // Actually seated on sofa/chair (hips lowered, legs bent 90 deg forward!)
    if (rig.bodyGroup) rig.bodyGroup.position.y = -0.56;
    rig.leftLegPivot.rotation.x = -Math.PI * 0.48;
    rig.rightLegPivot.rotation.x = -Math.PI * 0.48;
    const inDespair = action === 'sit_despair' || u >= 0.36;
    if (inDespair) {
      // Shocked & grieving: hands raised OUTWARD beside temples/cheeks so tearful shocked FACE stays 100% visible!
      const rise = action === 'sit_despair' ? 1.0 : springSnapPose(reactDt);
      if (rig.bodyGroup) rig.bodyGroup.rotation.x = 0.12 * rise;
      rig.leftArmPivot.rotation.x = -0.60 - 1.35 * rise;
      rig.rightArmPivot.rotation.x = -0.60 - 1.35 * rise;
      rig.leftArmPivot.rotation.z = 0.34 * rise;
      rig.rightArmPivot.rotation.z = -0.34 * rise;
      rig.headPivot.rotation.x = 0.10 * rise;
      rig.headPivot.rotation.y = Math.sin(s * 2.4) * 0.14 * rise;
    } else {
      // Leaning slightly forward watching the TV screen intently
      if (rig.bodyGroup) rig.bodyGroup.rotation.x = 0.06;
      rig.leftArmPivot.rotation.x = -0.65;
      rig.rightArmPivot.rotation.x = -0.65;
      rig.headPivot.rotation.y = Math.sin(s * 0.9) * 0.06;
    }
  } else if (action === 'despair_head_in_hands' || action === 'crowd_despair') {
    // Standing devastation: hands raised beside head/cheeks (leaving shocked/tearful face visible!), shaking head in grief!
    const react = action === 'despair_head_in_hands' ? 1.0 : Math.max(0.35, springSnapPose(t - 0.10 * sceneDur));
    if (rig.bodyGroup) rig.bodyGroup.rotation.x = 0.10 * react;
    rig.leftArmPivot.rotation.x = -1.95 * react - 0.3 * (1 - react);
    rig.rightArmPivot.rotation.x = -1.95 * react - 0.3 * (1 - react);
    rig.leftArmPivot.rotation.z = 0.38 * react;
    rig.rightArmPivot.rotation.z = -0.38 * react;
    rig.headPivot.rotation.x = 0.14 * react;
    rig.headPivot.rotation.y = Math.sin(s * 2.1) * 0.16;
  } else if (action === 'kneel_despair') {
    // Collapsed onto knees on the ground in deep grief & shock (arms framing face clearly!)
    if (rig.bodyGroup) {
      rig.bodyGroup.position.y = -0.68;
      rig.bodyGroup.rotation.x = 0.20;
    }
    rig.leftLegPivot.rotation.x = 1.35;
    rig.rightLegPivot.rotation.x = 1.35;
    rig.leftArmPivot.rotation.x = -1.75;
    rig.rightArmPivot.rotation.x = -1.75;
    rig.leftArmPivot.rotation.z = 0.36;
    rig.rightArmPivot.rotation.z = -0.36;
    rig.headPivot.rotation.x = 0.16;
    rig.headPivot.rotation.y = Math.sin(s * 1.9) * 0.14;
  } else if (action === 'crowd_protest') {
    // Marching protesters holding vertical picket signs RIGHT-SIDE UP and pumping rhythmically!
    const pump = Math.sin(s * 5.0);
    rig.rightArmPivot.rotation.x = -1.25 + pump * 0.16;
    rig.leftArmPivot.rotation.x = -1.85 - pump * 0.22;
    rig.leftArmPivot.rotation.z = 0.22;
    rig.leftLegPivot.rotation.x = Math.sin(s * 4.2) * 0.30;
    rig.rightLegPivot.rotation.x = -Math.sin(s * 4.2) * 0.30;
    rig.root.position.y = rig.basePos.y + Math.abs(Math.sin(s * 4.2)) * 0.06;
    rig.headPivot.rotation.y = Math.sin(s * 1.6) * 0.12;
  } else if (action === 'sit_desk_read' || action === 'slam_desk') {
    // Seated behind executive / Oval Office desk reading document or slamming desk!
    if (rig.bodyGroup) rig.bodyGroup.position.y = -0.52;
    rig.leftLegPivot.rotation.x = -Math.PI * 0.48;
    rig.rightLegPivot.rotation.x = -Math.PI * 0.48;
    if (action === 'slam_desk' || u >= 0.42) {
      const slamWave = Math.max(0, Math.sin((s * 3.8) % (Math.PI * 2)));
      if (rig.bodyGroup) rig.bodyGroup.rotation.x = 0.18 + slamWave * 0.14;
      rig.leftArmPivot.rotation.x = -1.15 - slamWave * 0.65;
      rig.rightArmPivot.rotation.x = -1.25 - slamWave * 0.72;
      rig.headPivot.rotation.x = 0.12;
    } else {
      if (rig.bodyGroup) rig.bodyGroup.rotation.x = 0.12;
      rig.leftArmPivot.rotation.x = -0.95;
      rig.rightArmPivot.rotation.x = -0.95;
      rig.headPivot.rotation.x = 0.26;
      rig.headPivot.rotation.y = Math.sin(s * 1.3) * 0.16;
    }
  } else if (action === 'news_anchor') {
    // Seated behind TV News Desk delivering breaking report with subtle authoritative nods
    if (rig.bodyGroup) rig.bodyGroup.position.y = -0.52;
    rig.leftLegPivot.rotation.x = -Math.PI * 0.48;
    rig.rightLegPivot.rotation.x = -Math.PI * 0.48;
    rig.leftArmPivot.rotation.x = -0.98 + Math.sin(s * 2.2) * 0.08;
    rig.rightArmPivot.rotation.x = -1.08 + Math.cos(s * 2.6) * 0.14;
    rig.headPivot.rotation.x = Math.sin(s * 3.2) * 0.07;
    rig.headPivot.rotation.y = Math.sin(s * 1.1) * 0.10;
  } else if (action === 'take_cover') {
    // Deep frontline crouch behind sandbags looking up nervously at jets/blasts
    if (rig.bodyGroup) {
      rig.bodyGroup.position.y = -0.52;
      rig.bodyGroup.rotation.x = 0.34;
    }
    rig.leftLegPivot.rotation.x = -0.85;
    rig.rightLegPivot.rotation.x = 0.75;
    rig.leftArmPivot.rotation.x = -1.9 + Math.sin(s * 4.0) * 0.12;
    rig.rightArmPivot.rotation.x = -1.8 + Math.cos(s * 3.5) * 0.12;
    rig.headPivot.rotation.x = -0.18 + Math.sin(s * 2.5) * 0.12;
    rig.headPivot.rotation.y = Math.sin(s * 1.9) * 0.24;
  } else if (action === 'crawl_tunnel') {
    // Low crouched stealth advance through underground Cu Chi tunnel holding lantern/gear
    if (rig.bodyGroup) {
      rig.bodyGroup.position.y = -0.44;
      rig.bodyGroup.rotation.x = 0.45;
    }
    const sw = Math.sin(s * 5.5) * 0.48;
    rig.leftLegPivot.rotation.x = sw;
    rig.rightLegPivot.rotation.x = -sw;
    rig.rightArmPivot.rotation.x = -1.35 + Math.sin(s * 2.4) * 0.08;
    rig.leftArmPivot.rotation.x = -0.65 - sw * 0.4;
    rig.headPivot.rotation.x = -0.32;
  } else if (action === 'climb_evac' || action === 'evacuate_run' || action === 'walk' || action === 'march') {
    const spd = (action === 'evacuate_run' || action === 'climb_evac') ? 9.5 : (action === 'march' ? 6.8 : 4.8);
    const amp = (action === 'evacuate_run' || action === 'climb_evac') ? 0.92 : 0.65;
    const sw = Math.sin(s * spd) * amp;
    rig.leftLegPivot.rotation.x = sw;
    rig.rightLegPivot.rotation.x = -sw;
    rig.leftArmPivot.rotation.x = action === 'climb_evac' ? (-2.1 + Math.sin(s * 6.5) * 0.25) : (-sw * 0.85);
    rig.rightArmPivot.rotation.x = sw * 0.75;
    rig.root.position.y = rig.basePos.y + Math.abs(Math.sin(s * spd)) * (action === 'evacuate_run' ? 0.14 : 0.08);
    rig.headPivot.rotation.y = Math.sin(s * 1.4) * 0.12;
  } else if (action === 'salute') {
    rig.rightArmPivot.rotation.x = -2.15;
    rig.rightArmPivot.rotation.z = 0.42;
    rig.headPivot.rotation.y = Math.sin(s * 0.8) * 0.06;
  } else if (action === 'radio_call') {
    rig.rightArmPivot.rotation.x = -1.75 + Math.sin(s * 3.0) * 0.08;
    rig.rightArmPivot.rotation.z = 0.28;
    rig.leftArmPivot.rotation.x = -0.45 + Math.cos(s * 2.4) * 0.18;
    rig.headPivot.rotation.y = -0.22 + Math.sin(s * 1.6) * 0.12;
  } else if (action === 'point_explain' || action === 'brief_map' || action === 'point_command') {
    rig.rightArmPivot.rotation.x = -1.32 + Math.sin(s * 3.2) * 0.14;
    rig.rightArmPivot.rotation.z = -0.2;
    rig.leftArmPivot.rotation.x = -0.4 + Math.cos(s * 2.5) * 0.18;
    rig.headPivot.rotation.y = Math.sin(s * 1.8) * 0.22;
    rig.headPivot.rotation.x = action === 'brief_map' ? 0.22 : Math.sin(s * 2.8) * 0.06;
  } else if (action === 'crowd_rally' || action === 'shock_react') {
    rig.leftArmPivot.rotation.x = -2.25 + Math.sin(s * 5.2) * 0.24;
    rig.rightArmPivot.rotation.x = -2.15 - Math.sin(s * 5.2) * 0.24;
    rig.root.position.y = rig.basePos.y + Math.abs(Math.sin(s * 4.5)) * 0.14;
  } else if (action === 'hero_stance') {
    rig.rightArmPivot.rotation.x = -1.05 + Math.sin(s * 2.0) * 0.08;
    rig.leftArmPivot.rotation.z = 0.18;
    rig.headPivot.rotation.y = Math.sin(s * 1.2) * 0.15;
  } else {
    // Snappy measured conversational posture (no wild flapping!)
    rig.leftArmPivot.rotation.x = -0.28 + Math.sin(s * 2.2) * 0.14;
    rig.rightArmPivot.rotation.x = -0.42 + Math.cos(s * 2.5) * 0.18;
    rig.headPivot.rotation.y = Math.sin(s * 1.6) * 0.12;
  }
}

export function applyLightingAndScenicBackdrop(THREE, scene, spec, backdropTex) {
  const mood = spec.lighting_mood || 'daylight_clear';
  const skyTex = createSkyGradientTexture(THREE, mood);

  // Full Sky Dome (bright daylight / tropical overcast / golden sunset / warm indoor / night)
  const skyDome = new THREE.Mesh(
    new THREE.SphereGeometry(62, 28, 18),
    new THREE.MeshBasicMaterial({ map: skyTex, side: THREE.BackSide, fog: false })
  );
  scene.add(skyDome);

  // Realistic Nano Banana Scenic Panorama Cyclorama directly behind the 3D action stage!
  if (backdropTex) {
    backdropTex.colorSpace = THREE.SRGBColorSpace;
    const cyc = new THREE.Mesh(
      new THREE.CylinderGeometry(24, 24, 15.5, 40, 1, true, Math.PI * 0.62, Math.PI * 0.76),
      new THREE.MeshBasicMaterial({ map: backdropTex, side: THREE.BackSide, fog: false })
    );
    cyc.position.set(0, 6.2, 2.0);
    scene.add(cyc);
  }

  // Dynamic Scene Lighting + Fog matching the script's time-of-day!
  if (mood === 'daylight_clear') {
    // Viral Roblox day look: warm sun 52deg front-left, blue-violet ambient shadows, pale-blue haze
    scene.fog = new THREE.Fog('#cfe6f4', backdropTex ? 40 : 30, backdropTex ? 170 : 140);
    scene.add(new THREE.HemisphereLight('#dfe7ff', '#a7aef0', 1.55));
    const sun = new THREE.DirectionalLight('#fff1dc', 2.75);
    sun.position.set(-12, 25.6, 14);
    sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.radius = 3;
    sun.shadow.camera.left = -22; sun.shadow.camera.right = 22;
    sun.shadow.camera.top = 22; sun.shadow.camera.bottom = -22;
    scene.add(sun);
  } else if (mood === 'tropical_overcast') {
    scene.fog = new THREE.FogExp2('#9eb7bf', backdropTex ? 0.006 : 0.015);
    scene.add(new THREE.HemisphereLight('#d4e6eb', '#4d6645', 1.35));
    const sun = new THREE.DirectionalLight('#eef7fa', 1.85);
    sun.position.set(10, 24, 12);
    sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
    scene.add(sun);
  } else if (mood === 'golden_sunset') {
    scene.fog = new THREE.FogExp2('#d9926a', backdropTex ? 0.005 : 0.011);
    scene.add(new THREE.HemisphereLight('#ffd4a3', '#6b5a8e', 1.3));
    const sun = new THREE.DirectionalLight('#ffb070', 2.6);
    sun.position.set(-20, 6.5, 14); // ~14deg dusk elevation
    sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
    scene.add(sun);
  } else if (mood === 'indoor_bright') {
    scene.fog = new THREE.FogExp2('#b5a998', 0.007);
    scene.add(new THREE.HemisphereLight('#fff7eb', '#786958', 1.5));
    const key = new THREE.DirectionalLight('#fff2dd', 2.0);
    key.position.set(6, 16, 10);
    key.castShadow = true;
    scene.add(key);
    const fill = new THREE.PointLight('#ffe8c2', 4.5, 24);
    fill.position.set(-5, 6, 4);
    scene.add(fill);
  } else {
    // tense_night (only when script actually calls for night!)
    scene.fog = new THREE.FogExp2('#151a2e', backdropTex ? 0.006 : 0.016);
    scene.add(new THREE.HemisphereLight('#7a92c9', '#1e1b2e', 0.9));
    const moon = new THREE.DirectionalLight('#bcd2ff', 1.55);
    moon.position.set(12, 22, 12);
    moon.castShadow = true;
    scene.add(moon);
  }
}

export function buildRobloxHistoryScene(THREE, scene, spec, tex, backdropTex = null) {
  const variant = spec.set_variant || 'embassy_rooftop_evac';
  const palette = spec.palette || ['#d97706', '#991b1b', '#1e3a8a', '#fbbf24'];
  const animHooks = [];

  applyLightingAndScenicBackdrop(THREE, scene, spec, backdropTex);

  const groundTex =
    variant === 'jungle_patrol' ? tex.grassTex
      : variant === 'embassy_rooftop_evac' ? tex.concreteTex
      : (variant === 'war_room_map' || variant === 'embassy_briefing_room') ? tex.woodTex
      : variant === 'saigon_daylight_street' || variant === 'town_street' ? tex.cobbleTex
      : tex.stoneTex;
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(76, 76),
    new THREE.MeshStandardMaterial({ map: groundTex, roughness: 0.82 })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  const stoneMat = new THREE.MeshStandardMaterial({ map: tex.stoneTex, roughness: 0.78 });
  const woodMat = new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.65 });
  const roofMat = new THREE.MeshStandardMaterial({ color: palette[1] || '#991b1b', roughness: 0.55 });
  const sandbagMat = new THREE.MeshStandardMaterial({ color: '#a89674', roughness: 0.9 });

  if (variant === 'embassy_rooftop_evac') {
    // Iconic Embassy Rooftop with painted Helipad "H", parapet wall, sandbags, US Flag & Hovering Huey Helicopter!
    const padTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
      ctx.fillStyle = '#52565c'; ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = '#facc15'; ctx.lineWidth = 14;
      ctx.beginPath(); ctx.arc(w / 2, h / 2, 106, 0, Math.PI * 2); ctx.stroke();
      ctx.fillStyle = '#facc15';
      ctx.fillRect(w * 0.30, h * 0.24, 24, h * 0.52);
      ctx.fillRect(w * 0.61, h * 0.24, 24, h * 0.52);
      ctx.fillRect(w * 0.30, h * 0.45, w * 0.40, 22);
    });
    const helipad = new THREE.Mesh(new THREE.PlaneGeometry(7.6, 7.6), new THREE.MeshStandardMaterial({ map: padTex, roughness: 0.85 }));
    helipad.rotation.x = -Math.PI / 2; helipad.position.set(1.4, 0.03, -2.0);
    scene.add(helipad);

    // Parapet wall + sandbags
    const wall = new THREE.Mesh(new THREE.BoxGeometry(22, 1.35, 0.6), new THREE.MeshStandardMaterial({ map: tex.concreteTex }));
    wall.position.set(0, 0.68, -7.2);
    scene.add(wall);
    for (let i = 0; i < 6; i++) {
      const sb = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.42, 0.52), sandbagMat);
      sb.position.set(-4.8 + i * 0.9, 0.22 + (i % 2) * 0.28, -1.8);
      scene.add(sb);
    }

    // Hovering Animated Huey Helicopter descending toward the rooftop!
    const heli = createHueyHelicopter(THREE);
    heli.group.position.set(2.4, 3.8, -3.2);
    heli.group.rotation.y = -0.55;
    scene.add(heli.group);
    animHooks.push((t) => {
      heli.update(t);
      heli.group.position.y = 3.55 + Math.sin(t * 1.4) * 0.38;
      heli.group.rotation.z = Math.sin(t * 1.8) * 0.05;
    });

    const usFlag = createAnimatedFlagPole(THREE, 'us_flag', 6.4);
    usFlag.group.position.set(-5.8, 0, -4.5);
    scene.add(usFlag.group);
    animHooks.push((t) => usFlag.update(t));
  } else if (variant === 'jungle_patrol') {
    // Sunlit / Misty Vietnam Jungle with swaying palm trees, river stream, & patrolling chopper overhead!
    const river = new THREE.Mesh(
      new THREE.PlaneGeometry(5.5, 68),
      new THREE.MeshStandardMaterial({ color: '#2b585e', roughness: 0.25, metalness: 0.3 })
    );
    river.rotation.x = -Math.PI / 2; river.position.set(5.6, 0.04, 0);
    scene.add(river);

    const palmCoords = [[-6.5, -5.0, 1.15], [-4.2, -8.5, 1.0], [3.5, -7.8, 1.2], [7.8, -4.2, 0.95], [-7.5, 1.5, 1.05], [8.4, 2.2, 1.1]];
    for (const [px, pz, ps] of palmCoords) {
      const pTree = createPalmTree(THREE, px, pz, ps);
      scene.add(pTree.group);
      animHooks.push((t) => pTree.update(t));
    }

    const heli = createHueyHelicopter(THREE);
    heli.group.scale.setScalar(0.82);
    heli.group.position.set(-8.0, 7.2, -9.5);
    scene.add(heli.group);
    animHooks.push((t) => {
      heli.update(t);
      heli.group.position.x = -8.5 + (t * 2.2) % 18.0;
      heli.group.position.y = 7.0 + Math.sin(t * 1.7) * 0.25;
    });
  } else if (variant === 'embassy_briefing_room' || variant === 'war_room_map') {
    // Brightly lit Diplomatic / War Briefing Table with 3D Strategy Map + Standing Faction Flags!
    const tableBase = new THREE.Mesh(new THREE.BoxGeometry(6.8, 0.95, 3.8), woodMat);
    tableBase.position.set(0, 0.48, -0.3);
    tableBase.castShadow = true; tableBase.receiveShadow = true;
    scene.add(tableBase);

    const mapBoard = new THREE.Mesh(new THREE.PlaneGeometry(6.2, 3.3), new THREE.MeshStandardMaterial({ map: tex.parchmentTex, roughness: 0.6 }));
    mapBoard.rotation.x = -Math.PI / 2; mapBoard.position.set(0, 0.97, -0.3);
    scene.add(mapBoard);

    for (let i = 0; i < 6; i++) {
      const pin = new THREE.Mesh(
        new THREE.ConeGeometry(0.16, 0.52, 6),
        new THREE.MeshStandardMaterial({ color: i % 2 === 0 ? '#ef4444' : '#2563eb' })
      );
      pin.position.set(-2.0 + i * 0.8, 1.24, -0.3 + Math.sin(i * 1.4) * 0.9);
      scene.add(pin);
    }

    if (!backdropTex) {
      const wall = new THREE.Mesh(new THREE.BoxGeometry(20, 7.5, 0.5), new THREE.MeshStandardMaterial({ color: '#d6cdc0', roughness: 0.8 }));
      wall.position.set(0, 3.75, -6.5);
      scene.add(wall);
    }
    const f1 = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[0]) || 'us_flag', 5.4);
    f1.group.position.set(-5.2, 0, -4.6);
    const f2 = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[1]) || 'vietnam_communist', 5.4);
    f2.group.position.set(4.6, 0, -4.6);
    scene.add(f1.group, f2.group);
    animHooks.push((t) => { f1.update(t); f2.update(t); });
  } else if (variant === 'saigon_daylight_street' || variant === 'town_street') {
    const road = new THREE.Mesh(new THREE.BoxGeometry(7.4, 0.08, 60), new THREE.MeshStandardMaterial({ color: '#334155', roughness: 0.85 }));
    road.position.y = 0.04; road.receiveShadow = true;
    scene.add(road);

    // Moving Military Vehicle rolling smoothly down the boulevard!
    const veh = createMilitaryVehicle(THREE, (spec.flags && spec.flags[0]) || 'us_flag');
    veh.group.position.set(-1.6, 0.06, -9.0);
    veh.group.rotation.y = Math.PI / 2;
    scene.add(veh.group);
    animHooks.push((t) => {
      veh.update(t);
      veh.group.position.z = -9.5 + (t * 1.4) % 14.0;
    });

    if (!backdropTex) {
      const bColors = ['#d4b996', '#c29b7a', '#b8c4cc', '#d6c7a9'];
      for (let i = 0; i < 6; i++) {
        const side = i % 2 === 0 ? -1 : 1;
        const z = -12 + Math.floor(i / 2) * 8;
        const body = new THREE.Mesh(new THREE.BoxGeometry(5.0, 4.8, 5.2), new THREE.MeshStandardMaterial({ color: bColors[i % bColors.length], roughness: 0.7 }));
        body.position.set(side * 6.9, 2.4, z); body.castShadow = true;
        scene.add(body);
      }
    }
    const stFlag = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[0]) || 'us_flag', 5.8);
    stFlag.group.position.set(4.5, 0, -3.5);
    scene.add(stFlag.group);
    animHooks.push((t) => stFlag.update(t));
  } else if (variant === 'battlefield_fortress') {
    if (!backdropTex) {
      const mainWall = new THREE.Mesh(new THREE.BoxGeometry(24, 5.2, 2.2), stoneMat);
      mainWall.position.set(0, 2.6, -8.5);
      scene.add(mainWall);
    }
    for (let i = 0; i < 5; i++) {
      const sb = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.48, 0.6), sandbagMat);
      sb.position.set(-3.2 + i * 1.4, 0.24, -2.5);
      scene.add(sb);
    }
    const fLeft = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[0]) || 'us_flag', 6.0);
    fLeft.group.position.set(-5.2, 0, -4.8);
    const fRight = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[1]) || 'vietnam_communist', 6.0);
    fRight.group.position.set(4.8, 0, -4.8);
    scene.add(fLeft.group, fRight.group);
    animHooks.push((t) => { fLeft.update(t); fRight.update(t); });
  } else {
    // ancient_temple / throne_palace
    for (let step = 0; step < 3; step++) {
      const dais = new THREE.Mesh(new THREE.BoxGeometry(12 - step * 2.2, 0.45, 9 - step * 1.6), stoneMat);
      dais.position.set(0, 0.225 + step * 0.45, -4.5);
      dais.receiveShadow = true;
      scene.add(dais);
    }
    for (const sx of [-4.2, -2.1, 2.1, 4.2]) {
      const col = new THREE.Mesh(new THREE.CylinderGeometry(0.36, 0.44, 6.2, 12), stoneMat);
      col.position.set(sx, 3.6, -5.5); col.castShadow = true;
      scene.add(col);
    }
  }

  // Optional weather particles (monsoon rain or light embers)
  if (spec.weather === 'rain') {
    const rCount = 180;
    const rGeo = new THREE.BufferGeometry();
    const rPos = new Float32Array(rCount * 3);
    for (let i = 0; i < rCount; i++) {
      rPos[i * 3] = (Math.random() - 0.5) * 24;
      rPos[i * 3 + 1] = Math.random() * 12;
      rPos[i * 3 + 2] = (Math.random() - 0.5) * 20;
    }
    rGeo.setAttribute('position', new THREE.BufferAttribute(rPos, 3));
    const rain = new THREE.Points(rGeo, new THREE.PointsMaterial({ color: '#cbd5e1', size: 0.10, transparent: true, opacity: 0.65 }));
    scene.add(rain);
    animHooks.push((t, dt) => {
      const arr = rGeo.attributes.position.array;
      for (let i = 0; i < rCount; i++) {
        arr[i * 3 + 1] -= dt * 11.0;
        if (arr[i * 3 + 1] < 0) arr[i * 3 + 1] = 12.0;
      }
      rGeo.attributes.position.needsUpdate = true;
    });
  }

  // Cast 3–4 Story-Matched Roblox Characters with real Faction Identity & Movement Paths!
  const charSpecs = Array.isArray(spec.characters) && spec.characters.length > 0
    ? spec.characters
    : [
        { role_label: 'US EMBASSY', outfit: 'us_embassy_officer', faction: 'us_flag', prop: 'briefcase', expression: 'determined', action: 'point_command', x: -2.0, z: 1.0, endX: -0.9, endZ: 0.4, rotY: 0.45 },
        { role_label: 'US OFFICER', outfit: 'us_soldier', faction: 'us_flag', prop: 'radio', expression: 'serious', action: 'radio_call', x: 0.2, z: 1.4, endX: 0.5, endZ: 0.8, rotY: -0.25 },
        { role_label: 'COMMUNIST FORCE', outfit: 'communist_soldier', faction: 'communist_star', prop: 'flag_pole', expression: 'determined', action: 'march', x: 2.8, z: -0.4, endX: 1.8, endZ: 0.9, rotY: -0.6 },
      ];

  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;
  const chars = charSpecs.slice(0, 16).map((cs, idx) => {
    const rig = createRobloxCharacter(THREE, { ...cs, show_role_badge: showBadges });
    const sx = Number(cs.x ?? (-2.4 + idx * 1.6));
    const sy = Number(cs.y ?? 0);
    const sz = Number(cs.z ?? (variant === 'war_room_map' || variant === 'embassy_briefing_room' ? (idx % 2 === 0 ? 2.3 : -2.6) : 0.8));
    rig.basePos.set(sx, sy, sz);
    rig.root.position.copy(rig.basePos);
    if (cs.endX !== undefined || cs.endZ !== undefined) {
      rig.endPos = new THREE.Vector3(Number(cs.endX ?? sx), sy, Number(cs.endZ ?? sz));
    }
    rig.baseRotY = Number(cs.rotY ?? (idx === 0 ? 0.35 : -0.35));
    rig.root.rotation.y = rig.baseRotY;
    scene.add(rig.root);
    return { rig, action: cs.action || 'talk_gesture', offset: idx * 1.4 };
  });

  // Scene title billboard is strictly OPT-IN (default OFF so clips look like real cinema!)
  if (spec.show_callout === true && spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, palette[3] || '#fbbf24', spec.chapter_label || 'DOCUMENTARY');
    if (bb) {
      bb.position.set(0, 4.85, -1.2);
      scene.add(bb);
      animHooks.push((t) => { bb.position.y = 4.85 + Math.sin(t * 2.0) * 0.08; });
    }
  }

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) {
      animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
    }
  };
}

export function buildToppersLab3DScene(THREE, scene, spec, tex, backdropTex = null) {
  const variant = spec.set_variant || 'optics_mirror_lens';
  const accent = (spec.palette && spec.palette[0]) || '#00d4aa';
  const secondary = (spec.palette && spec.palette[1]) || '#38bdf8';
  const animHooks = [];

  scene.background = new THREE.Color('#091324');
  scene.fog = new THREE.FogExp2('#091324', backdropTex ? 0.006 : 0.014);
  if (backdropTex) {
    backdropTex.colorSpace = THREE.SRGBColorSpace;
    const cyc = new THREE.Mesh(
      new THREE.CylinderGeometry(24, 24, 15, 40, 1, true, Math.PI * 0.62, Math.PI * 0.76),
      new THREE.MeshBasicMaterial({ map: backdropTex, side: THREE.BackSide, fog: false, transparent: true, opacity: 0.58 })
    );
    cyc.position.set(0, 5.8, 2.0);
    scene.add(cyc);
  }

  scene.add(new THREE.HemisphereLight('#c4f5ff', '#16233b', 1.35));
  const keyLight = new THREE.DirectionalLight('#ffffff', 2.2);
  keyLight.position.set(8, 16, 12); keyLight.castShadow = true;
  scene.add(keyLight);

  const cyanLight = new THREE.PointLight(accent, 5, 22);
  cyanLight.position.set(-4, 5, 4);
  scene.add(cyanLight);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(70, 70),
    new THREE.MeshStandardMaterial({ map: tex.blueprintTex, roughness: 0.42, metalness: 0.25 })
  );
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);

  const stageGroup = new THREE.Group();
  stageGroup.position.set(0, 2.1, -0.8);
  scene.add(stageGroup);

  if (variant === 'optics_mirror_lens') {
    const axis = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 10.5, 8), new THREE.MeshBasicMaterial({ color: '#64748b' }));
    axis.rotation.z = Math.PI / 2;
    stageGroup.add(axis);
    const mirrorGroup = new THREE.Group();
    mirrorGroup.position.x = 3.2;
    const mirrorMat = new THREE.MeshStandardMaterial({ color: '#94a3b8', metalness: 0.95, roughness: 0.08 });
    const backMat = new THREE.MeshStandardMaterial({ color: '#475569', roughness: 0.8 });
    for (let i = -8; i <= 8; i++) {
      const ang = (i / 8) * 0.65;
      const r = 3.2;
      const seg = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.34, 1.3), mirrorMat);
      seg.position.set(r - Math.cos(ang) * r, Math.sin(ang) * r, 0); seg.rotation.z = -ang;
      const back = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.34, 1.32), backMat);
      back.position.set(seg.position.x + Math.cos(ang) * 0.1, seg.position.y - Math.sin(ang) * 0.1, 0); back.rotation.z = -ang;
      mirrorGroup.add(seg, back);
    }
    stageGroup.add(mirrorGroup);
    const addNode = (x, col) => {
      const m = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 16), new THREE.MeshBasicMaterial({ color: col }));
      m.position.set(x, 0, 0); stageGroup.add(m);
    };
    addNode(3.2, '#ffffff'); addNode(1.6, '#fbbf24'); addNode(0.0, '#f43f5e');
    const objArrow = new THREE.Group(); objArrow.position.set(-1.6, 0, 0);
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 1.35, 10), new THREE.MeshBasicMaterial({ color: '#00d4aa' }));
    stem.position.y = 0.68;
    const head = new THREE.Mesh(new THREE.ConeGeometry(0.16, 0.35, 10), new THREE.MeshBasicMaterial({ color: '#00d4aa' }));
    head.position.y = 1.48;
    objArrow.add(stem, head); stageGroup.add(objArrow);
    const incRay = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 4.7, 8), new THREE.MeshBasicMaterial({ color: '#facc15' }));
    incRay.rotation.z = Math.PI / 2; incRay.position.set(0.75, 1.48, 0);
    const refRay = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 5.2, 8), new THREE.MeshBasicMaterial({ color: '#38bdf8' }));
    refRay.position.set(1.2, 0.1, 0); refRay.rotation.z = Math.atan2(1.48, 3.15 - 1.6) + Math.PI / 2;
    const pulsePhoton = new THREE.Mesh(new THREE.SphereGeometry(0.11, 12, 12), new THREE.MeshBasicMaterial({ color: '#ffffff' }));
    stageGroup.add(incRay, refRay, pulsePhoton);
    animHooks.push((t) => {
      const u = (t * 0.55) % 1;
      if (u < 0.5) pulsePhoton.position.set(-1.6 + (u / 0.5) * 4.7, 1.48, 0);
      else { const k = (u - 0.5) / 0.5; pulsePhoton.position.set(3.1 - k * 5.6, 1.48 - k * 3.4, 0); }
    });
  } else if (variant === 'atom_quantum') {
    const nucleus = new THREE.Group();
    for (let i = 0; i < 12; i++) {
      const sph = new THREE.Mesh(new THREE.SphereGeometry(0.22, 14, 14), new THREE.MeshStandardMaterial({ color: i % 2 === 0 ? '#ef4444' : '#3b82f6' }));
      const phi = (i / 12) * Math.PI * 2;
      sph.position.set(Math.cos(phi) * 0.24, Math.sin(i * 1.7) * 0.2, Math.sin(phi) * 0.24);
      nucleus.add(sph);
    }
    stageGroup.add(nucleus);
    const orbits = [];
    for (let o = 0; o < 3; o++) {
      const grp = new THREE.Group(); grp.rotation.set(o * 0.85, o * 1.1, 0.4);
      const ring = new THREE.Mesh(new THREE.TorusGeometry(2.2 + o * 0.5, 0.025, 8, 64), new THREE.MeshBasicMaterial({ color: secondary }));
      const electron = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 14), new THREE.MeshBasicMaterial({ color: accent }));
      grp.add(ring, electron); stageGroup.add(grp);
      orbits.push({ electron, r: 2.2 + o * 0.5, spd: 2.2 + o * 0.8 });
    }
    animHooks.push((t) => {
      nucleus.rotation.y = t * 0.9;
      for (const o of orbits) { const a = t * o.spd; o.electron.position.set(Math.cos(a) * o.r, Math.sin(a) * o.r, 0); }
    });
  } else if (variant === 'dna_biology') {
    const helix = new THREE.Group();
    for (let i = 0; i < 14; i++) {
      const y = (i - 7) * 0.34; const a = i * 0.52; const r = 1.05;
      const b1 = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 12), new THREE.MeshStandardMaterial({ color: '#00d4aa' }));
      const b2 = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 12), new THREE.MeshStandardMaterial({ color: '#f43f5e' }));
      b1.position.set(Math.cos(a) * r, y, Math.sin(a) * r); b2.position.set(-Math.cos(a) * r, y, -Math.sin(a) * r);
      const bridge = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, r * 2, 8), new THREE.MeshStandardMaterial({ color: '#cbd5e1' }));
      bridge.position.set(0, y, 0); bridge.rotation.z = Math.PI / 2; bridge.rotation.y = -a;
      helix.add(b1, b2, bridge);
    }
    stageGroup.add(helix);
    animHooks.push((t) => { helix.rotation.y = t * 1.1; helix.rotation.z = 0.22; });
  } else if (variant === 'mechanics_forces') {
    const gears = [];
    const makeGear = (x, r, teeth, col, dir) => {
      const g = new THREE.Group(); g.position.set(x, 0, 0);
      const disc = new THREE.Mesh(new THREE.CylinderGeometry(r, r, 0.28, 24), new THREE.MeshStandardMaterial({ color: col, metalness: 0.7, roughness: 0.25 }));
      disc.rotation.x = Math.PI / 2; g.add(disc);
      for (let i = 0; i < teeth; i++) {
        const a = (i / teeth) * Math.PI * 2;
        const tMesh = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.32, 0.3), new THREE.MeshStandardMaterial({ color: col, metalness: 0.7 }));
        tMesh.position.set(Math.cos(a) * (r + 0.1), Math.sin(a) * (r + 0.1), 0); tMesh.rotation.z = a;
        g.add(tMesh);
      }
      stageGroup.add(g); gears.push({ g, dir });
    };
    makeGear(-1.45, 1.35, 12, '#00d4aa', 1); makeGear(1.38, 1.05, 10, '#f59e0b', -1.25);
    animHooks.push((t) => { for (const item of gears) item.g.rotation.z = t * 1.4 * item.dir; });
  } else {
    const bars = [];
    for (let ix = -3; ix <= 3; ix++) {
      for (let iz = -2; iz <= 2; iz++) {
        const h = 0.8 + ((Math.abs(ix) + Math.abs(iz)) % 3) * 0.65;
        const bar = new THREE.Mesh(new THREE.BoxGeometry(0.42, h, 0.42), new THREE.MeshStandardMaterial({ color: ix % 2 === 0 ? accent : secondary, roughness: 0.3 }));
        bar.position.set(ix * 0.72, h / 2 - 1.2, iz * 0.72);
        stageGroup.add(bar); bars.push({ bar, ix, iz, baseH: h });
      }
    }
    animHooks.push((t) => {
      for (const b of bars) {
        const s = 0.65 + 0.55 * (0.5 + 0.5 * Math.sin(t * 2.8 + b.ix * 0.7 + b.iz * 0.5));
        b.bar.scale.y = s; b.bar.position.y = -1.2 + (b.baseH * s) / 2;
      }
    });
  }

  const presenter = createRobloxCharacter(THREE, {
    torsoColor: '#0f766e', limbColor: '#0f172a', accentColor: '#00d4aa',
    headgear: 'glasses', prop: 'pointer', expression: 'happy', role_label: 'TOPPERSLAB 3D',
    show_role_badge: spec.show_role_badges === true, scale: 0.92,
  });
  presenter.basePos.set(-4.3, 0, 1.6);
  presenter.root.position.copy(presenter.basePos);
  presenter.root.rotation.y = 0.55;
  scene.add(presenter.root);

  if (spec.show_callout === true && spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, accent, spec.chapter_label || 'TOPPERSLAB 3D');
    if (bb) { bb.position.set(0.3, 4.55, -0.5); scene.add(bb); }
  }
  return (t, dt) => {
    for (const h of animHooks) h(t, dt);
    animateRobloxCharacter(presenter, t, 'point_explain', 0.3);
  };
}

export function buildFernNoir3DScene(THREE, scene, spec, tex, backdropTex = null) {
  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'golden_sunset' }, backdropTex);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.MeshStandardMaterial({ map: tex.cobbleTex, roughness: 0.45 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true;
  scene.add(ground);

  const inv = createRobloxCharacter(THREE, {
    outfit: 'us_embassy_officer', faction: 'press', prop: 'clipboard', expression: 'serious', role_label: 'INVESTIGATOR',
    show_role_badge: spec.show_role_badges === true,
  });
  inv.basePos.set(-1.2, 0, 1.4); inv.endPos = new THREE.Vector3(0.8, 0, 0.6);
  inv.root.position.copy(inv.basePos);
  scene.add(inv.root);
  if (spec.show_callout === true && spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, '#ef4444', spec.chapter_label || 'CASE FILE');
    if (bb) { bb.position.set(0, 4.5, -0.8); scene.add(bb); }
  }
  const dur = Number(spec.duration_sec || 8.0);
  return (t) => animateRobloxCharacter(inv, t, 'walk', 0, Math.min(1, t / Math.max(1, dur)));
}

export function buildVoxelExplainer3DScene(THREE, scene, spec, tex, backdropTex = null) {
  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'daylight_clear' }, backdropTex);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.MeshStandardMaterial({ map: tex.blueprintTex, roughness: 0.65 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);
  const colors = ['#00d4aa', '#38bdf8', '#f59e0b', '#ec4899', '#a855f7'];
  const voxels = [];
  for (let x = -2; x <= 2; x++) {
    for (let z = -2; z <= 2; z++) {
      const hCount = 1 + ((Math.abs(x) + Math.abs(z)) % 3);
      for (let y = 0; y < hCount; y++) {
        const cube = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.92, 0.92), new THREE.MeshStandardMaterial({ color: colors[(Math.abs(x + z + y)) % colors.length], roughness: 0.35 }));
        cube.position.set(x * 1.1, 0.5 + y * 1.0, z * 1.1 - 1.5); cube.castShadow = true;
        scene.add(cube); voxels.push({ cube, baseY: cube.position.y, delay: (x + z + 4) * 0.15 });
      }
    }
  }
  if (spec.show_callout === true && spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, '#38bdf8', spec.chapter_label || 'EXPLAINED');
    if (bb) { bb.position.set(0, 4.4, -1.0); scene.add(bb); }
  }
  return (t) => {
    for (const v of voxels) {
      v.cube.position.y = v.baseY + Math.sin(t * 2.5 + v.delay) * 0.12;
      v.cube.rotation.y = Math.sin(t * 0.8 + v.delay) * 0.12;
    }
  };
}

export function updateCameraRig(camera, t, duration, shotType = 'slow_orbit', targetVec, shots = null) {
  const u = Math.max(0, Math.min(1, t / Math.max(1, duration)));
  if (!updateCameraRig._tgt) updateCameraRig._tgt = targetVec.clone();

  // True Multi-Shot Hard-Cut Cinematography (2–3 dramatic shots per scene, zero repetitive spinning!)
  if (Array.isArray(shots) && shots.length > 0) {
    let active = shots[shots.length - 1];
    for (const sh of shots) {
      const s0 = Number(sh.startU ?? 0);
      const s1 = Number(sh.endU ?? 1);
      if (u >= s0 && u <= s1) {
        active = sh;
        break;
      }
    }
    const s0 = Number(active.startU ?? 0);
    const s1 = Math.max(s0 + 0.01, Number(active.endU ?? 1));
    const lu = Math.max(0, Math.min(1, (u - s0) / (s1 - s0)));
    const fp = active.fromPos || [0, 3.0, 9.0];
    const tp = active.toPos || fp;
    const ft = active.fromTarget || [0, 1.8, 0];
    const tt = active.toTarget || ft;

    // 'viral' ease: shot opens at full speed, velocity x0.85 per frame (30fps), then constant 0.35%/frame drift
    let e = lu;
    let drift = 0;
    const localT = Math.max(0, (u - s0) * Math.max(1, duration));
    if (active.ease === 'viral') {
      const fr = localT * 30.0;
      e = 1 - Math.pow(0.85, fr);
      drift = Math.min(0.22, 0.0035 * fr);
    }
    let tx = ft[0] + (tt[0] - ft[0]) * e;
    let ty = ft[1] + (tt[1] - ft[1]) * e;
    let tz = ft[2] + (tt[2] - ft[2]) * e;
    let cx = fp[0] + (tp[0] - fp[0]) * e;
    let cy = fp[1] + (tp[1] - fp[1]) * e;
    let cz = fp[2] + (tp[2] - fp[2]) * e;
    if (drift > 0) {
      cx = tx + (cx - tx) * (1 - drift);
      cy = ty + (cy - ty) * (1 - drift);
      cz = tz + (cz - tz) * (1 - drift);
    }

    if (active.shake && Number(active.shake) > 0) {
      let shAmp = Number(active.shake);
      if (active.shakeDecay) shAmp *= Math.exp(-localT / Number(active.shakeDecay));
      cx += Math.sin(t * 37.0) * shAmp;
      cy += Math.cos(t * 43.0) * shAmp * 0.8;
    }
    if (active.fov && Math.abs(camera.fov - Number(active.fov)) > 0.5) {
      camera.fov = Number(active.fov);
      camera.updateProjectionMatrix();
    }
    camera.position.set(cx, cy, cz);
    camera.lookAt(tx, ty, tz);
    updateCameraRig._tgt.set(tx, ty, tz);
    return updateCameraRig._tgt;
  }

  const tgt = targetVec;
  if (shotType === 'dolly_in' || shotType === 'hero_dolly_in') {
    camera.position.set(Math.sin(u * 0.6) * 0.7, 2.75 - u * 0.25, 8.8 - u * 2.4);
  } else if (shotType === 'low_angle_push') {
    camera.position.set(-1.3 + u * 2.0, 1.65 + u * 0.35, 7.8 - u * 1.8);
  } else if (shotType === 'crane_reveal') {
    camera.position.set(Math.sin(u * 0.9) * 1.8, 5.4 - u * 2.0, 9.8 - u * 1.8);
  } else if (shotType === 'pan_tracking') {
    camera.position.set(-3.2 + u * 6.4, 2.8, 8.4);
  } else if (shotType === 'isometric_float') {
    const ang = 0.55 + u * 0.38;
    camera.position.set(Math.sin(ang) * 9.2, 4.8 + Math.sin(u * Math.PI) * 0.4, Math.cos(ang) * 9.2);
  } else {
    const ang = -0.24 + u * 0.48;
    const rad = 8.8 - u * 0.9;
    camera.position.set(Math.sin(ang) * rad, 2.9 + Math.sin(u * Math.PI) * 0.3, Math.cos(ang) * rad);
  }
  camera.lookAt(tgt);
  updateCameraRig._tgt.copy(tgt);
  return updateCameraRig._tgt;
}
