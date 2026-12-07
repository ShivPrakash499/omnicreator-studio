/**
 * OMNI STUDIO — Viral Auto-Coverage Cinematography (cinematography.mjs)
 * Calibrated on viral Roblox story shorts (Town Story Engine style bible):
 *  - Hard cuts every ~1.1s (0.55–1.8s), 7-shot coverage rotation (wide/medium/close x chest/high/ground)
 *  - Framing by fraction of frame height (wide 0.25 · medium 0.52 · close 0.85), head-top at 34% from top
 *  - Every shot opens at full speed (velocity x0.85/frame) then drifts 0.35%/frame — camera never static
 *  - Reaction punch-in cut placed 0.05s before the mid-scene expression swap
 *  - Automatic shot QA: raycast clear line-of-sight, rotate +-45/90/135 to dodge blockers
 *  - Per-frame cutaway of flagged walls/ceilings between camera and subject
 *  - Vivid look: UnrealBloom (0.3 / 0.9) + S-curve/gamma/vibrance/warmth grade shader
 */

const CHAR_H = 2.95;

// 7 fixed coverage setups, rotated by (scene*3 + shot) % 7
const COVERAGE = [
  { size: 'medium', height: 'chest', az: 20 },
  { size: 'wide', height: 'chest', az: -35 },
  { size: 'close', height: 'chest', az: 10 },
  { size: 'medium', height: 'high', az: 55 },
  { size: 'medium', height: 'ground', az: -50 },
  { size: 'wide', height: 'high', az: 120 },
  { size: 'close', height: 'chest', az: -25 },
];
const FRAC = { wide: 0.25, medium: 0.52, close: 0.85 };

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Damped spring step: reaches target in ~1.2 frames, ~15% overshoot at ~2.5 frames, settles by ~8 frames. */
export function springSnap(dtSec) {
  if (dtSec <= 0) return 0;
  return 1 - Math.exp(-18 * dtSec) * Math.cos(30 * dtSec);
}

function isUnderCharacter(obj) {
  let o = obj;
  while (o) {
    if (o.userData && o.userData.isCharacter) return o;
    o = o.parent;
  }
  return null;
}

function collectSubjects(THREE, scene) {
  const subjects = [];
  scene.traverse((o) => {
    if (o.userData && o.userData.isCharacter && o.userData.rig) subjects.push(o);
  });
  return subjects;
}

function subjectSnapshot(THREE, root) {
  const rig = root.userData.rig;
  const head = new THREE.Vector3();
  rig.headPivot.getWorldPosition(head);
  const scale = root.scale.x || 1;
  const headTop = head.y + 0.78 * scale;
  const ry = root.rotation.y;
  return {
    root,
    headTop,
    ground: root.position.y,
    pos: new THREE.Vector3(head.x, head.y, head.z),
    fwd: new THREE.Vector3(Math.sin(ry), 0, Math.cos(ry)),
    h: Math.max(1.4, headTop - root.position.y),
  };
}

function groupSnapshot(THREE, snaps, frontDir = null) {
  if (!snaps.length) return null;
  const c = new THREE.Vector3();
  const f = new THREE.Vector3();
  let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity, top = -Infinity, ground = Infinity;
  for (const s of snaps) {
    c.add(s.pos); f.add(s.fwd);
    minX = Math.min(minX, s.pos.x); maxX = Math.max(maxX, s.pos.x);
    minZ = Math.min(minZ, s.pos.z); maxZ = Math.max(maxZ, s.pos.z);
    top = Math.max(top, s.headTop); ground = Math.min(ground, s.ground);
  }
  c.divideScalar(snaps.length);
  if (frontDir) f.set(frontDir[0], 0, frontDir[1]);
  if (f.lengthSq() < 0.01) f.set(0, 0, 1);
  f.normalize();
  const spread = Math.hypot(maxX - minX, maxZ - minZ);
  return { pos: c, fwd: f, headTop: top, ground, h: Math.max(CHAR_H, top - ground), spread, group: true };
}

function rotY(vec, deg) {
  const a = (deg * Math.PI) / 180;
  const c = Math.cos(a), s = Math.sin(a);
  return { x: vec.x * c + vec.z * s, z: -vec.x * s + vec.z * c };
}

function framePose(THREE, subj, cov, aspect, baseFov) {
  let fov = cov.height === 'ground' ? 72 : (cov.size === 'wide' && subj.group ? 38 : baseFov);
  const frac = FRAC[cov.size] || 0.52;
  const tanHalf = Math.tan((fov * Math.PI) / 360);
  let visH = subj.h / frac;
  if (subj.group && cov.size === 'wide') {
    visH = Math.max(visH, (subj.spread + 2.4) / Math.max(0.5, aspect));
  } else if (subj.group) {
    visH = Math.max(visH, (subj.spread * 0.55 + 1.6) / Math.max(0.5, aspect));
  }
  // Cap so wides never fly out past the dressed set edges
  visH = Math.min(visH, subj.group ? 10.5 : 8.0);
  const dist = visH / (2 * tanHalf);
  const target = new THREE.Vector3(subj.pos.x, subj.headTop - 0.16 * visH, subj.pos.z);

  let elev = 0.04;
  if (cov.height === 'high') elev = (30 * Math.PI) / 180;
  if (cov.height === 'ground') {
    const camY = subj.ground + 0.12 * CHAR_H;
    elev = Math.asin(Math.max(-0.6, Math.min(0.0, (camY - target.y) / dist)));
  }
  const dir = rotY(subj.fwd, cov.az);
  const horiz = Math.cos(elev) * dist;
  const pos = new THREE.Vector3(target.x + dir.x * horiz, target.y + Math.sin(elev) * dist, target.z + dir.z * horiz);
  return { pos, target, fov, dist };
}

function isThinParallaxProp(THREE, obj) {
  if (!obj || !obj.geometry) return false;
  if (obj.userData && obj.userData.isThinProp) return true;
  if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();
  const bb = obj.geometry.boundingBox;
  if (!bb) return false;
  const sx = (bb.max.x - bb.min.x) * (obj.scale ? obj.scale.x : 1);
  const sz = (bb.max.z - bb.min.z) * (obj.scale ? obj.scale.z : 1);
  return Math.max(sx, sz) < 0.36;
}

function lineBlocked(THREE, raycaster, blockers, from, to, subjectRoot, frameH = 2.0) {
  const one = (a, b, staticOnly = false) => {
    const dirV = new THREE.Vector3().subVectors(b, a);
    const len = dirV.length();
    if (len < 0.01) return false;
    dirV.normalize();
    raycaster.set(a, dirV);
    raycaster.far = len;
    const hits = raycaster.intersectObjects(blockers, false);
    for (const h of hits) {
      if (h.distance < 0.35) continue; // subject's own surface
      const owner = isUnderCharacter(h.object);
      if (owner && (staticOnly || owner === subjectRoot || subjectRoot === '__props_ignore_people__')) continue;
      // Thin foreground lamp posts/poles far enough from lens create natural parallax rather than blocking!
      if (!owner && (len - h.distance) > 2.4 && isThinParallaxProp(THREE, h.object)) continue;
      return true;
    }
    return false;
  };
  // Camera inside / hugging geometry (another character, wall, prop) => reject
  const pad = new THREE.Vector3(0.45, 0.45, 0.45);
  const box = new THREE.Box3();
  for (const m of blockers) {
    const owner = isUnderCharacter(m);
    if (owner && (owner === subjectRoot || subjectRoot === '__props_ignore_people__')) continue;
    box.setFromObject(m).expandByVector(pad);
    if (box.containsPoint(to)) return true;
  }
  if (one(from, to)) return true;
  // Frame-coverage check: 4 offset rays around the subject (face/torso area must stay mostly visible)
  const view = new THREE.Vector3().subVectors(to, from).normalize();
  const side = new THREE.Vector3().crossVectors(view, new THREE.Vector3(0, 1, 0));
  if (side.lengthSq() < 1e-4) side.set(1, 0, 0);
  side.normalize().multiplyScalar(Math.max(0.55, 0.3 * frameH));
  let blockedCount = 0;
  const vy = Math.max(0.45, 0.18 * frameH);
  for (const [sx, sy] of [[1, 0], [-1, 0], [0, vy], [0, -vy * 1.4]]) {
    const p = from.clone().addScaledVector(side, sx);
    p.y += sy;
    if (one(p, to, true)) blockedCount++;
  }
  return blockedCount >= 1;
}

function collectBlockers(THREE, scene) {
  const list = [];
  scene.traverse((o) => {
    if (!o.isMesh || !o.visible) return;
    if (o.userData && (o.userData.occluder || o.userData.noBlock)) return;
    const m = Array.isArray(o.material) ? o.material[0] : o.material;
    if (!m || m.side === THREE.BackSide || m.transparent) return;
    if (o.geometry && o.geometry.type === 'PlaneGeometry' && o.rotation.x !== 0 && Math.abs(o.rotation.x + Math.PI / 2) < 0.01) return; // floors
    list.push(o);
  });
  return list;
}

/**
 * Plans a fast-cut viral coverage storyboard for one scene, using actual character head positions,
 * prop anchors (scene.userData.propAnchors) and raycast shot QA.
 */
export function buildViralCoverage(THREE, scene, opts = {}) {
  const duration = Math.max(2.0, Number(opts.duration || 8.0));
  const aspect = Number(opts.aspect || 16 / 9);
  const sceneIdx = Number(opts.sceneIndex || 1);
  const tickFn = opts.tickFn;
  const baseFov = aspect < 1 ? 56 : 48;
  const reactionU = Number(opts.reactionU ?? 0.36);
  const rnd = mulberry32(sceneIdx * 7919 + 17);

  const roots = collectSubjects(THREE, scene);
  if (!roots.length) return null;

  // 1. Shot durations: median ~1.1s, 0.55–1.8s, total == duration
  const n = Math.max(3, Math.min(11, Math.round(duration / 1.15)));
  let lens = [];
  for (let i = 0; i < n; i++) lens.push(0.65 + rnd() * 1.0);
  const sum = lens.reduce((a, b) => a + b, 0);
  lens = lens.map((l) => (l / sum) * duration);
  const bounds = [0];
  for (const l of lens) bounds.push(bounds[bounds.length - 1] + l);
  bounds[bounds.length - 1] = duration;
  // Snap the boundary nearest the reaction moment to 0.05s before it (cut-before-reaction)
  const reactT = reactionU * duration - 0.05;
  let bestI = 1, bestD = Infinity;
  for (let i = 1; i < bounds.length - 1; i++) {
    const d = Math.abs(bounds[i] - reactT);
    if (d < bestD) { bestD = d; bestI = i; }
  }
  if (bestD < 0.9 && reactT > bounds[bestI - 1] + 0.45 && reactT < bounds[bestI + 1] - 0.45) bounds[bestI] = reactT;
  const reactionShot = bestI;

  const props = Array.isArray(scene.userData.propAnchors) ? scene.userData.propAnchors : [];
  const raycaster = new THREE.Raycaster();
  const blockers = collectBlockers(THREE, scene);
  const shots = [];
  const sfxEvents = [];
  // Calibrated on DqdgiZqN-kE viral winner telemetry (133 shots / 134s):
  // ~55% push, ~15% pull, ~12% hard_snap, ~18% hold/orbit
  const movePattern = ['push', 'push', 'hard_snap', 'pull', 'push', 'hold', 'orbit', 'push'];
  const totalShots = bounds.length - 1;

  for (let k = 0; k < totalShots; k++) {
    const t0 = bounds[k], t1 = bounds[k + 1];
    const tMid = (t0 + t1) * 0.5;
    if (typeof tickFn === 'function') tickFn(tMid, 1 / 24);
    scene.updateMatrixWorld(true);
    const snaps = roots.map((r) => subjectSnapshot(THREE, r));
    const frontDir = Array.isArray(scene.userData.frontDir) ? scene.userData.frontDir : null;
    const grp = groupSnapshot(THREE, snaps, frontDir);

    let cov = COVERAGE[(sceneIdx * 3 + k) % COVERAGE.length];
    let subj;
    let isProp = false;
    if (k === 0) {
      // Establishing hook: prop reveal (TV / letter / shop window) if present, else wide group
      if (props.length) {
        const p = props[0];
        subj = { pos: new THREE.Vector3(...p.pos), fwd: new THREE.Vector3(p.facing[0], 0, p.facing[1]).normalize(), headTop: p.pos[1] + p.size * 0.5, ground: p.pos[1] - p.size * 0.5, h: p.size, root: null };
        cov = { size: 'medium', height: p.height || 'chest', az: 8 };
        isProp = true;
      } else {
        subj = grp;
        cov = { size: 'wide', height: 'high', az: -20 };
      }
    } else if (k === reactionShot) {
      // Reaction punch-in on the lead character's face
      subj = snaps[(sceneIdx + k) % snaps.length];
      cov = { size: 'close', height: 'chest', az: (k % 2 ? 12 : -12) };
    } else if (cov.size === 'wide') {
      subj = grp;
      if (frontDir && Math.abs(cov.az) > 60) cov = { ...cov, az: Math.sign(cov.az) * 50 };
    } else if (props.length && k % 4 === 3) {
      const p = props[(k >> 2) % props.length];
      subj = { pos: new THREE.Vector3(...p.pos), fwd: new THREE.Vector3(p.facing[0], 0, p.facing[1]).normalize(), headTop: p.pos[1] + p.size * 0.5, ground: p.pos[1] - p.size * 0.5, h: p.size, root: null };
      cov = { size: 'medium', height: p.height || 'chest', az: (k % 2 ? 14 : -14) };
      isProp = true;
    } else {
      subj = snaps[(k + sceneIdx) % snaps.length];
      if (Math.abs(cov.az) > 70) cov = { ...cov, az: Math.sign(cov.az) * 55 };
    }

    // 2. Shot QA: clear line of sight; rotate +-45/90/135 if blocked, then try closer + ground clearance clamp
    const subjRoot = subj && subj.root ? subj.root : null;
    const minGroundY = Math.max(0.45, (subj ? subj.ground : 0) + 0.45);
    const tries = [0, 45, -45, 90, -90, 135, -135];
    let pose = null;
    const covVariants = cov.height === 'ground' ? [cov, { ...cov, height: 'chest' }] : [cov];
    for (const cv of covVariants) {
      for (const off of tries) {
        if (!subj.group && !isProp && Math.abs(cv.az + off) > 100) continue;
        if (subj.group && frontDir && Math.abs(cv.az + off) > 95) continue;
        if (isProp && Math.abs(cv.az + off) > 60) continue;
        const cand = framePose(THREE, subj, { ...cv, az: cv.az + off }, aspect, baseFov);
        if (cand.pos.y < minGroundY) cand.pos.y = minGroundY;
        const frameH = 2 * cand.dist * Math.tan((cand.fov * Math.PI) / 360);
        const qaRoot = isProp ? '__props_ignore_people__' : subjRoot;
        if (!lineBlocked(THREE, raycaster, blockers, cand.target, cand.pos, qaRoot, frameH)) { pose = cand; break; }
        const closer = cand.target.clone().lerp(cand.pos, 0.62);
        if (closer.y < minGroundY) closer.y = minGroundY;
        if (!lineBlocked(THREE, raycaster, blockers, cand.target, closer, qaRoot, frameH * 0.62)) { cand.pos.copy(closer); pose = cand; break; }
      }
      if (pose) break;
    }
    if (!pose) {
      for (const az of [0, 50, -50, 90, -90]) {
        const cand = framePose(THREE, grp, { size: 'wide', height: 'high', az }, aspect, baseFov);
        const frameH = 2 * cand.dist * Math.tan((cand.fov * Math.PI) / 360);
        if (!lineBlocked(THREE, raycaster, blockers, cand.target, cand.pos, null, frameH)) { pose = cand; break; }
      }
      if (!pose) pose = framePose(THREE, grp, { size: 'wide', height: 'high', az: 0 }, aspect, baseFov);
    }

    // 3. Motion + Viral Camera Accents (mid-shot punch, crash zoom, Dutch tilt, 2D whip/zoom transitions)
    const isFinalShot = k === totalShots - 1 && totalShots >= 4;
    const move = k === reactionShot ? 'punch' : (isFinalShot ? 'push' : movePattern[(k + sceneIdx) % movePattern.length]);
    const off = new THREE.Vector3().subVectors(pose.pos, pose.target);
    let fromOff = off.clone();
    let toOff = off.clone();
    let easeMode = 'viral';
    if (move === 'push') { fromOff.multiplyScalar(1.16); toOff.multiplyScalar(0.92); }
    else if (move === 'pull') { fromOff.multiplyScalar(0.90); toOff.multiplyScalar(1.08); }
    else if (move === 'hard_snap') { fromOff.multiplyScalar(1.24); toOff.multiplyScalar(0.92); easeMode = 'hard_snap'; }
    else if (move === 'hold') { fromOff.multiplyScalar(1.02); toOff.multiplyScalar(0.98); easeMode = 'hold'; }
    else if (move === 'punch') { fromOff.multiplyScalar(1.12); toOff.multiplyScalar(0.94); }
    else {
      const half = (10 * Math.PI) / 180 * (k % 2 ? 1 : -1);
      fromOff.applyAxisAngle(new THREE.Vector3(0, 1, 0), -half);
      toOff.applyAxisAngle(new THREE.Vector3(0, 1, 0), half);
    }

    // ~4.5 deg Dutch tilt on ~1 in 6 dramatic/reaction shots
    const dutchRoll = (k === reactionShot || (k > 0 && (k + sceneIdx) % 6 === 0))
      ? ((k % 2 === 0 ? 1 : -1) * 4.5)
      : 0;

    // Mid-shot FOV punch-in on reaction shot
    const shotDur = t1 - t0;
    const punchSpec = (k === reactionShot && shotDur >= 0.7)
      ? { t0: t0 + Math.min(0.28, shotDur * 0.25), amount: 0.16 }
      : null;

    // Climax crash zoom on the closing beat of multi-shot scenes!
    let crashSpec = null;
    if (isFinalShot && shotDur >= 0.85 && !subj.group) {
      const crashOff = off.clone().multiplyScalar(0.68);
      crashSpec = {
        t0: t0 + shotDur * 0.25,
        dur: 0.32,
        toPos: pose.target.clone().add(crashOff).toArray(),
        toTarget: pose.target.toArray(),
      };
    }

    // Crisp 1-pass 2D cut transitions ONLY on reaction punch-in or opening whip (never spammy!)
    let transitionIn = null;
    if (k === reactionShot) transitionIn = 'zoom';
    else if (k === totalShots - 2 && totalShots >= 5) transitionIn = 'whip';

    // Record deterministic SFX sync cues for audio mastering
    if (k > 0) {
      sfxEvents.push({ t: Number(t0.toFixed(3)), sfx: transitionIn === 'whip' ? 'whoosh' : 'tick', gain: transitionIn ? 0.55 : 0.22, why: `cut_${k}` });
    }
    if (punchSpec) {
      sfxEvents.push({ t: Number(punchSpec.t0.toFixed(3)), sfx: 'swish', gain: 0.65, why: 'reaction_punch' });
    }
    if (crashSpec) {
      sfxEvents.push({ t: Number(crashSpec.t0.toFixed(3)), sfx: 'whoosh_long', gain: 0.62, why: 'climax_crash' });
      sfxEvents.push({ t: Number((crashSpec.t0 + crashSpec.dur).toFixed(3)), sfx: 'impact', gain: 0.58, why: 'crash_land' });
    }

    shots.push({
      startU: t0 / duration,
      endU: k === totalShots - 1 ? 1.01 : t1 / duration,
      fromPos: pose.target.clone().add(fromOff).toArray(),
      toPos: pose.target.clone().add(toOff).toArray(),
      fromTarget: pose.target.toArray(),
      toTarget: pose.target.toArray(),
      fov: pose.fov,
      ease: easeMode,
      rollDeg: dutchRoll,
      handheld: true,
      handheldAmt: move === 'hold' ? 0.012 : 0.025,
      punch: punchSpec,
      crash: crashSpec,
      transitionIn,
      whipDir: k % 2 === 0 ? 1 : -1,
      shake: move === 'punch' ? 0.018 : 0,
      shakeDecay: move === 'punch' ? 0.32 : 0,
    });
  }
  if (typeof tickFn === 'function') tickFn(0, 1 / 24);
  shots.sfxEvents = sfxEvents;
  return shots;
}

/** Flag-based cutaway: hides walls/ceilings (userData.occluder) between camera and subject every frame. */
export function prepareOccluders(THREE, scene) {
  const occ = [];
  scene.traverse((o) => {
    if (o.isMesh && o.userData && o.userData.occluder) {
      o.updateMatrixWorld(true);
      occ.push({ mesh: o, box: new THREE.Box3().setFromObject(o) });
    }
  });
  return occ;
}

export function updateOccluders(THREE, occ, camera, target) {
  if (!occ || !occ.length || !target) return;
  const dir = new THREE.Vector3().subVectors(target, camera.position);
  const len = dir.length();
  dir.normalize();
  const ray = new THREE.Ray(camera.position.clone(), dir);
  const hit = new THREE.Vector3();
  for (const o of occ) {
    const inside = o.box.containsPoint(camera.position);
    const p = ray.intersectBox(o.box, hit);
    o.mesh.visible = !(inside || (p && camera.position.distanceTo(p) < len));
  }
}

const GradeShader = {
  uniforms: {
    tDiffuse: { value: null },
    uContrast: { value: 0.30 },
    uGamma: { value: 0.93 },
    uVibrance: { value: 0.45 },
    uWarmth: { value: 0.04 },
  },
  vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `
    uniform sampler2D tDiffuse; uniform float uContrast; uniform float uGamma; uniform float uVibrance; uniform float uWarmth;
    varying vec2 vUv;
    void main(){
      vec4 c = texture2D(tDiffuse, vUv);
      vec3 col = clamp(c.rgb, 0.0, 1.0);
      col = mix(col, col * col * (3.0 - 2.0 * col), uContrast);
      col = pow(max(col, vec3(0.0)), vec3(uGamma));
      float mx = max(col.r, max(col.g, col.b));
      float mn = min(col.r, min(col.g, col.b));
      float l = dot(col, vec3(0.299, 0.587, 0.114));
      col = mix(vec3(l), col, 1.0 + uVibrance * (1.0 - (mx - mn)));
      float sky = smoothstep(0.04, 0.22, col.b - max(col.r, col.g)) * smoothstep(0.45, 0.8, l);
      col.r *= 1.0 + uWarmth * (1.0 - sky);
      col.b *= 1.0 - uWarmth * 0.5 * (1.0 - sky);
      gl_FragColor = vec4(clamp(col, 0.0, 1.0), c.a);
    }`,
};

export function createVividPost(THREE, addons, renderer, scene, camera, width, height, night = false, lookPreset = 'golden_viral') {
  const { EffectComposer, RenderPass, UnrealBloomPass, OutputPass, ShaderPass } = addons;
  // Hardware WebGL2 MSAA inside EffectComposer eliminates jagged block edges under bloom & color grade!
  let renderTarget = null;
  try {
    const gl = renderer.getContext();
    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
    const glName = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || '') : '';
    const isSoftware = /swiftshader|llvmpipe|software/i.test(glName);
    if (renderer.capabilities && renderer.capabilities.isWebGL2) {
      renderTarget = new THREE.WebGLRenderTarget(width, height, {
        type: THREE.HalfFloatType,
        samples: isSoftware ? 0 : 4,
      });
    }
  } catch (_) {
    renderTarget = null;
  }

  const composer = renderTarget ? new EffectComposer(renderer, renderTarget) : new EffectComposer(renderer);
  composer.setPixelRatio(1);
  composer.setSize(width, height);
  composer.addPass(new RenderPass(scene, camera));

  const bloomStrength = night ? 0.52 : (lookPreset === 'vibrant_toy' ? 0.30 : (lookPreset === 'cinematic_doc' ? 0.20 : 0.26));
  const bloomThreshold = night ? 0.78 : (lookPreset === 'vibrant_toy' ? 0.92 : 1.02);
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(width, height), bloomStrength, 0.42, bloomThreshold));
  composer.addPass(new OutputPass());

  const gradePass = new ShaderPass(GradeShader);
  if (lookPreset === 'vibrant_toy') {
    gradePass.uniforms.uContrast.value = 0.26;
    gradePass.uniforms.uGamma.value = 0.94;
    gradePass.uniforms.uVibrance.value = 0.56;
    gradePass.uniforms.uWarmth.value = 0.03;
  } else if (lookPreset === 'cinematic_doc') {
    gradePass.uniforms.uContrast.value = 0.34;
    gradePass.uniforms.uGamma.value = 0.95;
    gradePass.uniforms.uVibrance.value = 0.32;
    gradePass.uniforms.uWarmth.value = 0.05;
  } else {
    // golden_viral (default: crisp punchy Roblox Studio golden-hour pop!)
    gradePass.uniforms.uContrast.value = 0.30;
    gradePass.uniforms.uGamma.value = 0.92;
    gradePass.uniforms.uVibrance.value = 0.48;
    gradePass.uniforms.uWarmth.value = 0.055;
  }
  composer.addPass(gradePass);
  return composer;
}
