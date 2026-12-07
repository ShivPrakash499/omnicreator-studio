/**
 * OMNI STUDIO — Bespoke Narrative 3D Worlds & Multi-Shot Cinematography (narrative_scenes.mjs)
 * Builds story-authentic 3D worlds where Roblox characters genuinely ACT out the narration:
 *  - tv_broadcast_living_room  (1970s American family seated watching Breaking News on CRT TV in shock & despair)
 *  - tv_news_studio            (Retro TV Evening News anchor desk + glowing live broadcast screen)
 *  - street_crowd_despair_protest (10-12 citizens kneeling/grieving at TV shop window + protesters with picket signs)
 *  - oval_office_desk_letter   (Executive desk with physical unread letter/dossier + seated leader reading/slamming desk)
 *  - underground_tunnel_cutaway (3D cross-section: US patrol & Huey above jungle floor, tunnel fighters below)
 *  - battlefield_trench_bombing (Sandbagged trench, crouching soldiers taking cover, streaking jets & smoke plumes)
 *  + 3-Shot hard-cut camera storyboards for all sets (no static center dancing, no forced scene-name boxes!)
 */

import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import {
  makeCanvasTexture,
  drawFactionEmblem,
  createRobloxCharacter,
  animateRobloxCharacter,
  createAnimatedFlagPole,
  createHueyHelicopter,
  createPalmTree,
  applyLightingAndScenicBackdrop,
  spawnAmbientWalkers,
} from './rigs_and_props.mjs';

function makeTvScreenCanvas(headline, subline, mood = 'defeat') {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 384;
  const ctx = canvas.getContext('2d');

  const drawFrame = (t) => {
    // Deep CRT broadcast backdrop
    const grd = ctx.createLinearGradient(0, 0, 0, 384);
    if (mood === 'defeat' || mood === 'crisis') {
      grd.addColorStop(0, '#0f172a');
      grd.addColorStop(0.55, '#1e293b');
      grd.addColorStop(1, '#3b0a0a');
    } else {
      grd.addColorStop(0, '#0c1d3d');
      grd.addColorStop(1, '#1e3a5f');
    }
    ctx.fillStyle = grd;
    ctx.fillRect(0, 0, 512, 384);

    // Top red BREAKING NEWS bar + pulsing LIVE badge
    ctx.fillStyle = '#dc2626';
    ctx.fillRect(0, 0, 512, 62);
    ctx.fillStyle = '#ffffff';
    ctx.font = '900 30px Inter, Arial, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText('BREAKING NEWS', 22, 32);

    const pulse = Math.sin(t * 7.0) > -0.2;
    if (pulse) {
      ctx.fillStyle = '#fef08a';
      ctx.beginPath(); ctx.arc(410, 32, 9, 0, Math.PI * 2); ctx.fill();
    }
    ctx.fillStyle = '#ffffff';
    ctx.font = '800 22px Inter, Arial, sans-serif';
    ctx.fillText('LIVE', 428, 33);

    // Stylized Vietnam / war-map news graphic in center-left + flag icon
    ctx.fillStyle = 'rgba(255,255,255,0.08)';
    ctx.fillRect(20, 78, 175, 138);
    ctx.strokeStyle = 'rgba(148,163,184,0.45)';
    ctx.lineWidth = 2;
    ctx.strokeRect(20, 78, 175, 138);

    // Stylized coastline + pulsing crisis marker
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(95, 92); ctx.quadraticCurveTo(132, 132, 118, 172); ctx.quadraticCurveTo(108, 194, 86, 206);
    ctx.stroke();
    ctx.fillStyle = '#ef4444';
    const rPulse = 7 + Math.sin(t * 6.0) * 3;
    ctx.beginPath(); ctx.arc(110, 186, rPulse, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 14px Inter, Arial, sans-serif';
    ctx.fillText('SAIGON', 124, 188);

    // Mini US flag & red alert tag on top-right
    drawFactionEmblem(ctx, 'us_flag', 214, 82, 76, 46);
    ctx.fillStyle = '#facc15';
    ctx.font = '900 18px Inter, Arial, sans-serif';
    ctx.fillText('SPECIAL REPORT', 302, 105);

    // Bold TV Headline (wrapped cleanly to 2 lines so it reads clearly in over-the-shoulder shot!)
    const mainTxt = String(headline || 'U.S. LOSES VIETNAM WAR').toUpperCase().slice(0, 34);
    const words = mainTxt.split(' ');
    const mid = Math.ceil(words.length / 2);
    const l1 = words.length > 2 ? words.slice(0, mid).join(' ') : mainTxt;
    const l2 = words.length > 2 ? words.slice(mid).join(' ') : '';
    ctx.fillStyle = '#ffffff';
    ctx.font = '900 32px Inter, Arial, sans-serif';
    ctx.fillText(l1, 214, 158, 282);
    if (l2) {
      ctx.fillStyle = '#fde047';
      ctx.fillText(l2, 214, 198, 282);
    }

    // Lower third chyron bar + scrolling ticker
    ctx.fillStyle = '#b91c1c';
    ctx.fillRect(0, 236, 512, 54);
    ctx.fillStyle = '#ffffff';
    ctx.font = '800 24px Inter, Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(String(subline || 'SAIGON FALLS · FINAL EVACUATION').toUpperCase().slice(0, 38), 256, 264, 484);

    // Scrolling dark ticker band at bottom
    ctx.fillStyle = '#090d16';
    ctx.fillRect(0, 290, 512, 94);
    ctx.fillStyle = '#e2e8f0';
    ctx.font = '700 20px Inter, Arial, sans-serif';
    ctx.textAlign = 'left';
    const tickerStr = `+++ ${mainTxt} +++ ${String(subline || 'NATION IN SHOCK').toUpperCase()} +++ MILLIONS WATCHING LIVE +++ `;
    const scrollX = -((t * 85) % 620);
    ctx.fillText(tickerStr + tickerStr, scrollX, 326);

    // Subtle vintage CRT horizontal scanlines + flicker
    ctx.fillStyle = 'rgba(0, 0, 0, 0.16)';
    for (let y = 0; y < 384; y += 6) {
      ctx.fillRect(0, y, 512, 2);
    }
    const barY = (t * 140) % 384;
    ctx.fillStyle = 'rgba(186, 230, 253, 0.09)';
    ctx.fillRect(0, barY, 512, 26);
  };

  drawFrame(0);
  return { canvas, drawFrame };
}

export function createVintageCRTTelevision(THREE, headline, subline, mood = 'defeat', scale = 1.0) {
  const grp = new THREE.Group();
  grp.scale.setScalar(scale);

  const woodMat = new THREE.MeshStandardMaterial({ color: '#5c3820', roughness: 0.72 });
  const bezelMat = new THREE.MeshStandardMaterial({ color: '#1f2937', roughness: 0.55 });
  const knobMat = new THREE.MeshStandardMaterial({ color: '#cbd5e1', metalness: 0.6, roughness: 0.3 });

  // Console cabinet + 4 vintage tapered legs
  const cabinet = new THREE.Mesh(new THREE.BoxGeometry(3.2, 2.25, 1.45), woodMat);
  cabinet.position.set(0, 1.72, 0);
  cabinet.castShadow = true; cabinet.receiveShadow = true;
  grp.add(cabinet);

  for (const [lx, lz] of [[-1.3, -0.5], [1.3, -0.5], [-1.3, 0.5], [1.3, 0.5]]) {
    const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.05, 0.65, 8), woodMat);
    leg.position.set(lx, 0.32, lz);
    grp.add(leg);
  }

  // Dark CRT bezel + right speaker/dial panel
  const bezel = new THREE.Mesh(new THREE.BoxGeometry(2.38, 1.85, 0.12), bezelMat);
  bezel.position.set(-0.26, 1.74, 0.70);
  grp.add(bezel);

  for (let i = 0; i < 3; i++) {
    const knob = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.12, 12), knobMat);
    knob.rotation.x = Math.PI / 2;
    knob.position.set(1.22, 2.28 - i * 0.36, 0.76);
    grp.add(knob);
  }

  // Rabbit-ear V antennas on top
  const antMat = new THREE.MeshStandardMaterial({ color: '#94a3b8', metalness: 0.8, roughness: 0.2 });
  const antBase = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.22, 0.12, 12), bezelMat);
  antBase.position.set(0, 2.90, 0);
  const antL = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 1.5, 6), antMat);
  antL.position.set(-0.48, 3.55, 0); antL.rotation.z = 0.52;
  const antR = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 1.5, 6), antMat);
  antR.position.set(0.48, 3.55, 0); antR.rotation.z = -0.52;
  grp.add(antBase, antL, antR);

  // Live Animated Glowing CRT Screen!
  const tvData = makeTvScreenCanvas(headline, subline, mood);
  const screenTex = new THREE.CanvasTexture(tvData.canvas);
  screenTex.colorSpace = THREE.SRGBColorSpace;
  const screenMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(2.18, 1.66),
    new THREE.MeshBasicMaterial({ map: screenTex })
  );
  screenMesh.position.set(-0.26, 1.74, 0.78);
  grp.add(screenMesh);

  // Flickering cool-blue TV bounce light illuminating the watching faces!
  const tvGlow = new THREE.PointLight('#7dd3fc', 6.5, 16);
  tvGlow.position.set(0, 2.0, 2.2);
  grp.add(tvGlow);

  return {
    group: grp,
    update: (t) => {
      tvData.drawFrame(t);
      screenTex.needsUpdate = true;
      tvGlow.intensity = 6.2 + Math.sin(t * 17.0) * 0.75 + Math.cos(t * 9.0) * 0.45;
    },
  };
}

function makeSofa(THREE, color = '#7c4a2d', width = 4.6) {
  const g = new THREE.Group();
  const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.92 });
  const wood = new THREE.MeshStandardMaterial({ color: '#3b2412', roughness: 0.75 });
  const base = new THREE.Mesh(new THREE.BoxGeometry(width, 0.55, 1.45), mat);
  base.position.set(0, 0.45, 0); base.castShadow = true; base.receiveShadow = true;
  const back = new THREE.Mesh(new THREE.BoxGeometry(width, 1.35, 0.36), mat);
  back.position.set(0, 1.15, 0.56); back.castShadow = true;
  const armL = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.95, 1.48), mat);
  armL.position.set(-width / 2 + 0.21, 0.72, 0);
  const armR = armL.clone(); armR.position.x = width / 2 - 0.21;
  g.add(base, back, armL, armR);
  for (const lx of [-width / 2 + 0.3, width / 2 - 0.3]) {
    for (const lz of [-0.52, 0.52]) {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.22, 0.14), wood);
      leg.position.set(lx, 0.11, lz);
      g.add(leg);
    }
  }
  return g;
}

function spawnCharacters(THREE, scene, charSpecs, showBadges) {
  return charSpecs.slice(0, 16).map((cs, idx) => {
    const rig = createRobloxCharacter(THREE, { ...cs, show_role_badge: showBadges });
    const sx = Number(cs.x ?? (-2.4 + idx * 1.5));
    const sy = Number(cs.y ?? 0);
    const sz = Number(cs.z ?? 0);
    rig.basePos.set(sx, sy, sz);
    rig.root.position.copy(rig.basePos);
    if (cs.endX !== undefined || cs.endZ !== undefined) {
      rig.endPos = new THREE.Vector3(Number(cs.endX ?? sx), sy, Number(cs.endZ ?? sz));
    }
    rig.baseRotY = Number(cs.rotY ?? 0);
    rig.root.rotation.y = rig.baseRotY;
    scene.add(rig.root);
    return { rig, action: cs.action || 'talk_gesture', offset: idx * 1.35 };
  });
}

// =============================================================================
// 1. VINTAGE 1970s LIVING ROOM — FAMILY WATCHING TV BROADCAST IN DESPAIR
// =============================================================================
export function buildTvBroadcastLivingRoom(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  scene.background = new THREE.Color('#27221d');
  scene.fog = new THREE.FogExp2('#27221d', 0.014);

  // Warm domestic living room lighting + camera-side fill so reverse close-up faces read brightly!
  scene.add(new THREE.HemisphereLight('#ffe7c7', '#4a3d33', 1.25));
  const roomKey = new THREE.DirectionalLight('#fff0d9', 1.45);
  roomKey.position.set(5, 10, -4); roomKey.castShadow = true;
  scene.add(roomKey);
  const faceFill = new THREE.DirectionalLight('#bae6fd', 1.15);
  faceFill.position.set(-2, 5, -5);
  scene.add(faceFill);

  // Wood plank floor + retro woven living-room rug
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(34, 34),
    new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.78 })
  );
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);

  const rugTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#7f1d1d'; ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#d97706'; ctx.lineWidth = 18; ctx.strokeRect(18, 18, w - 36, h - 36);
    ctx.strokeStyle = '#fef3c7'; ctx.lineWidth = 6; ctx.strokeRect(42, 42, w - 84, h - 84);
  });
  const rug = new THREE.Mesh(new THREE.PlaneGeometry(7.6, 5.4), new THREE.MeshStandardMaterial({ map: rugTex, roughness: 0.95 }));
  rug.rotation.x = -Math.PI / 2; rug.position.set(0, 0.02, 0.4); rug.receiveShadow = true;
  scene.add(rug);

  // Living room back wall (behind TV) & left side wall with curtained window
  const wallTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#d4c3a3'; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(130, 102, 68, 0.14)';
    for (let x = 0; x < w; x += 24) ctx.fillRect(x, 0, 8, h);
    ctx.fillStyle = '#5c3a21'; ctx.fillRect(0, h - 24, w, 24); // baseboard
  }, 4, 1);
  const wallMat = new THREE.MeshStandardMaterial({ map: wallTex, roughness: 0.88 });
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(16, 7.2, 0.35), wallMat);
  backWall.position.set(0, 3.6, -4.4); backWall.receiveShadow = true;
  const leftWall = new THREE.Mesh(new THREE.BoxGeometry(0.35, 7.2, 14), wallMat);
  leftWall.position.set(-7.6, 3.6, 2.2); leftWall.receiveShadow = true;
  backWall.userData.occluder = true;
  leftWall.userData.occluder = true;
  scene.add(backWall, leftWall);

  // Curtained window on back-left wall showing daylight/sunset sky or Nano Banana backdrop
  const winMat = backdropTex
    ? new THREE.MeshBasicMaterial({ map: backdropTex })
    : new THREE.MeshBasicMaterial({ color: '#60a5fa' });
  const winPane = new THREE.Mesh(new THREE.PlaneGeometry(3.2, 2.6), winMat);
  winPane.position.set(-4.4, 3.6, -4.18);
  const curtMat = new THREE.MeshStandardMaterial({ color: '#1e3a5f', roughness: 0.9 });
  const curtL = new THREE.Mesh(new THREE.BoxGeometry(0.55, 3.0, 0.18), curtMat);
  curtL.position.set(-6.0, 3.55, -4.10);
  const curtR = curtL.clone(); curtR.position.x = -2.8;
  scene.add(winPane, curtL, curtR);

  // Standing warm floor lamp on back-right
  const lampPole = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.12, 3.6, 10), new THREE.MeshStandardMaterial({ color: '#78350f', roughness: 0.5 }));
  lampPole.position.set(4.2, 1.8, -3.2);
  const lampShade = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.72, 0.82, 16, 1, true), new THREE.MeshStandardMaterial({ color: '#fef3c7', emissive: '#f59e0b', emissiveIntensity: 0.45, side: THREE.DoubleSide }));
  lampShade.position.set(4.2, 3.7, -3.2);
  const lampLight = new THREE.PointLight('#fbbf24', 5.2, 16);
  lampLight.position.set(4.2, 3.5, -2.9);
  scene.add(lampPole, lampShade, lampLight);

  // Centerpiece Vintage CRT Television elevated on a wooden credenza so the FULL screen reads clearly above seated viewers!
  const tvStand = new THREE.Mesh(new THREE.BoxGeometry(4.4, 0.72, 1.65), new THREE.MeshStandardMaterial({ color: '#452714', roughness: 0.72 }));
  tvStand.position.set(0, 0.36, -2.65); tvStand.castShadow = true; tvStand.receiveShadow = true;
  scene.add(tvStand);
  const tv = createVintageCRTTelevision(
    THREE,
    spec.tv_headline || 'U.S. LOSES VIETNAM WAR',
    spec.tv_subline || 'SAIGON FALLS · NATION IN SHOCK',
    spec.tv_mood || 'defeat',
    1.28
  );
  tv.group.position.set(0, 0.65, -2.65);
  scene.add(tv.group);
  animHooks.push((t) => tv.update(t));
  scene.userData.propAnchors = [{ pos: [-0.33, 2.88, -1.62], facing: [0, 1], size: 2.4 }];

  // Sofa & Armchair facing the TV + Coffee Table with newspapers in between
  const sofa = makeSofa(THREE, '#854d27', 4.9);
  sofa.position.set(-0.2, 0, 2.55);
  scene.add(sofa);

  const chair = makeSofa(THREE, '#3f6212', 1.85);
  chair.position.set(3.55, 0, 0.85);
  chair.rotation.y = -0.82;
  scene.add(chair);

  const coffeeTable = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.52, 1.15), new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.65 }));
  coffeeTable.position.set(-0.2, 0.26, 0.45); coffeeTable.castShadow = true; coffeeTable.receiveShadow = true;
  const newsPaperOnTable = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.04, 0.55), new THREE.MeshStandardMaterial({ color: '#e7e5e4', roughness: 0.9 }));
  newsPaperOnTable.position.set(-0.5, 0.54, 0.45); newsPaperOnTable.rotation.y = 0.22;
  scene.add(coffeeTable, newsPaperOnTable);

  // Story-matched cast: American family seated on sofa & armchair facing TV + grieving kneeling relative!
  const defaultCast = [
    { outfit: 'civilian_plaid', torsoColor: '#9a3412', headgear: 'short_part', hairColor: '#3b2412', expression: 'worried', midExpression: 'despair', action: 'sit_watch_tv', x: -1.65, z: 2.25, rotY: Math.PI },
    { outfit: 'civilian_dress', torsoColor: '#9f1239', headgear: 'bob_hair', hairColor: '#7c2d12', expression: 'shock', midExpression: 'cry', action: 'sit_watch_tv', x: -0.2, z: 2.25, rotY: Math.PI },
    { outfit: 'civilian_sweater', torsoColor: '#b45309', headgear: 'short_part', hairColor: '#1e1b18', expression: 'worried', midExpression: 'shock', action: 'sit_despair', x: 1.25, z: 2.25, rotY: Math.PI },
    { outfit: 'civilian_jacket', torsoColor: '#1e3a8a', headgear: 'afro_70s', hairColor: '#1c1917', expression: 'shock', midExpression: 'despair', action: 'sit_despair', x: 3.35, z: 0.68, rotY: Math.PI - 0.82 },
    { outfit: 'protester_denim', torsoColor: '#334155', headgear: 'ponytail', hairColor: '#451a03', expression: 'despair', midExpression: 'cry', action: 'kneel_despair', x: -3.25, z: 0.85, rotY: Math.PI - 0.65 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 2. RETRO TV NEWS BROADCAST STUDIO — LIVE ANCHOR & SPECIAL REPORT SCREEN
// =============================================================================
export function buildTvNewsStudio(THREE, scene, spec, tex) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  scene.background = new THREE.Color('#0f1b33');
  scene.fog = new THREE.FogExp2('#0f1b33', 0.012);
  scene.add(new THREE.HemisphereLight('#e0f2fe', '#1e293b', 1.4));
  const spot = new THREE.DirectionalLight('#ffffff', 2.2);
  spot.position.set(3, 12, 10); spot.castShadow = true;
  scene.add(spot);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(40, 40),
    new THREE.MeshStandardMaterial({ color: '#1e293b', roughness: 0.35, metalness: 0.2 })
  );
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);

  // Studio curved background wall + glowing red/blue broadcast light strips
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(18, 7.5, 0.4), new THREE.MeshStandardMaterial({ color: '#172554', roughness: 0.65 }));
  backWall.position.set(0, 3.75, -4.6);
  const stripeRed = new THREE.Mesh(new THREE.BoxGeometry(17.8, 0.24, 0.46), new THREE.MeshBasicMaterial({ color: '#dc2626' }));
  stripeRed.position.set(0, 5.4, -4.55);
  const stripeBlue = new THREE.Mesh(new THREE.BoxGeometry(17.8, 0.16, 0.46), new THREE.MeshBasicMaterial({ color: '#38bdf8' }));
  stripeBlue.position.set(0, 1.4, -4.55);
  scene.add(backWall, stripeRed, stripeBlue);

  // Giant live animated Studio Graphics Screen behind anchor!
  const tvData = makeTvScreenCanvas(
    spec.tv_headline || 'SPECIAL WAR REPORT',
    spec.tv_subline || 'LIVE BREAKING COVERAGE',
    spec.tv_mood || 'defeat'
  );
  const sTex = new THREE.CanvasTexture(tvData.canvas);
  sTex.colorSpace = THREE.SRGBColorSpace;
  const bigScreen = new THREE.Mesh(new THREE.PlaneGeometry(5.8, 3.8), new THREE.MeshBasicMaterial({ map: sTex }));
  bigScreen.position.set(2.3, 3.5, -4.32);
  const frame = new THREE.Mesh(new THREE.BoxGeometry(6.1, 4.1, 0.2), new THREE.MeshStandardMaterial({ color: '#0f172a' }));
  frame.position.set(2.3, 3.5, -4.44);
  scene.add(frame, bigScreen);
  animHooks.push((t) => { tvData.drawFrame(t); sTex.needsUpdate = true; });
  backWall.userData.occluder = true;
  scene.userData.propAnchors = [{ pos: [2.3, 3.5, -4.25], facing: [0, 1], size: 4.0 }];

  // Anchor desk with EVENING NEWS front placard & vintage broadcast microphone
  const desk = new THREE.Mesh(new THREE.BoxGeometry(5.4, 1.35, 1.65), new THREE.MeshStandardMaterial({ color: '#1e3a5f', roughness: 0.45 }));
  desk.position.set(-1.1, 0.68, 0.7); desk.castShadow = true; desk.receiveShadow = true;
  const deskTop = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.14, 1.8), new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.4 }));
  deskTop.position.set(-1.1, 1.38, 0.7);
  const deskPlacardTex = makeCanvasTexture(THREE, 512, 128, (ctx, w, h) => {
    ctx.fillStyle = '#0b132b'; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = '#dc2626'; ctx.fillRect(0, 0, w, 18);
    ctx.fillStyle = '#ffffff'; ctx.font = '900 46px Inter, Arial, sans-serif';
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText('EVENING NEWS LIVE', w / 2, 74);
  });
  const placard = new THREE.Mesh(new THREE.PlaneGeometry(3.8, 0.88), new THREE.MeshBasicMaterial({ map: deskPlacardTex }));
  placard.position.set(-1.1, 0.72, 1.54);
  const micStand = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.06, 0.42, 8), new THREE.MeshStandardMaterial({ color: '#94a3b8', metalness: 0.8 }));
  micStand.position.set(-1.1, 1.64, 0.95);
  const micHead = new THREE.Mesh(new THREE.SphereGeometry(0.09, 10, 10), new THREE.MeshStandardMaterial({ color: '#334155', metalness: 0.7 }));
  micHead.position.set(-1.1, 1.88, 0.95);
  scene.add(desk, deskTop, placard, micStand, micHead);

  const defaultCast = [
    { outfit: 'news_anchor_suit', faction: 'press', headgear: 'slick_back', hairColor: '#cbd5e1', expression: 'serious', midExpression: 'worried', action: 'news_anchor', x: -1.1, z: -0.25, rotY: 0.05 },
    { outfit: 'us_embassy_officer', faction: 'us_flag', headgear: 'short_part', hairColor: '#292524', prop: 'clipboard', expression: 'worried', midExpression: 'serious', action: 'point_explain', x: 3.1, z: -1.6, rotY: -0.35 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 3. AMERICAN STREET CROWD — DESPAIR AT TV SHOP WINDOW + ANTI-WAR PROTESTERS
// =============================================================================
export function buildStreetCrowdDespairProtest(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'tropical_overcast' }, backdropTex);

  // Asphalt avenue + concrete sidewalk
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), new THREE.MeshStandardMaterial({ color: '#374151', roughness: 0.88 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true;
  const sidewalk = new THREE.Mesh(new THREE.BoxGeometry(16, 0.22, 24), new THREE.MeshStandardMaterial({ map: tex.concreteTex, roughness: 0.85 }));
  sidewalk.position.set(-4.5, 0.11, -2); sidewalk.receiveShadow = true;
  scene.add(ground, sidewalk);

  // Retro Brick Electronics / TV Storefront on left with 3 glowing TVs in display window!
  const shopWall = new THREE.Mesh(new THREE.BoxGeometry(7.2, 5.8, 3.2), new THREE.MeshStandardMaterial({ color: '#7c2d12', roughness: 0.85 }));
  shopWall.position.set(-4.6, 2.9, -4.6); shopWall.castShadow = true;
  const shopSignTex = makeCanvasTexture(THREE, 512, 96, (ctx, w, h) => {
    ctx.fillStyle = '#0f172a'; ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#fbbf24'; ctx.lineWidth = 6; ctx.strokeRect(4, 4, w - 8, h - 8);
    ctx.fillStyle = '#fef08a'; ctx.font = '900 34px Inter, Arial, sans-serif';
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText('METRO TELEVISION & RADIO', w / 2, h / 2, w - 36);
  });
  const shopSign = new THREE.Mesh(new THREE.PlaneGeometry(6.6, 1.1), new THREE.MeshBasicMaterial({ map: shopSignTex }));
  shopSign.position.set(-4.6, 4.95, -2.96);
  const windowBack = new THREE.Mesh(new THREE.BoxGeometry(5.8, 2.9, 0.2), new THREE.MeshStandardMaterial({ color: '#111827' }));
  windowBack.position.set(-4.6, 1.9, -2.95);
  scene.add(shopWall, shopSign, windowBack);

  const tvHeadline = spec.tv_headline || 'U.S. LOSES VIETNAM WAR';
  const tvSubline = spec.tv_subline || 'NATION IN SHOCK · TROOPS HOME';
  for (let i = 0; i < 3; i++) {
    const miniTv = createVintageCRTTelevision(THREE, tvHeadline, tvSubline, 'defeat', 0.58);
    miniTv.group.position.set(-6.3 + i * 1.75, 0.72, -2.55);
    scene.add(miniTv.group);
    animHooks.push((t) => miniTv.update(t));
  }
  scene.userData.propAnchors = [{ pos: [-4.55, 2.05, -2.1], facing: [0, 1], size: 2.8, height: 'high' }];

  // Right-side US Flag Pole flying over the plaza
  const flag = createAnimatedFlagPole(THREE, 'us_flag', 6.4);
  flag.group.position.set(6.4, 0, -4.2);
  scene.add(flag.group);
  animHooks.push((t) => flag.update(t));

  // Living Crowd of 11 distinct American Citizens: grieving/kneeling at TV window + marching protesters with signs!
  const signs = Array.isArray(spec.sign_texts) && spec.sign_texts.length > 0
    ? spec.sign_texts
    : ['END THE WAR', 'BRING THEM HOME', 'PEACE NOW', 'NO MORE WAR'];

  const defaultCast = [
    // Front group devastated in front of the TV shop window!
    { outfit: 'civilian_plaid', torsoColor: '#9a3412', headgear: 'short_part', expression: 'shock', midExpression: 'despair', action: 'despair_head_in_hands', x: -5.8, z: -0.2, rotY: Math.PI },
    { outfit: 'civilian_dress', torsoColor: '#be123c', headgear: 'bob_hair', hairColor: '#78350f', expression: 'despair', midExpression: 'cry', action: 'kneel_despair', x: -4.2, z: 0.15, rotY: Math.PI },
    { outfit: 'civilian_sweater', torsoColor: '#b45309', headgear: 'afro_70s', expression: 'shock', midExpression: 'despair', action: 'crowd_despair', x: -2.6, z: -0.1, rotY: Math.PI - 0.25 },
    { outfit: 'civilian_jacket', torsoColor: '#334155', headgear: 'ponytail', prop: 'newspaper', headline: 'WAR LOST', expression: 'despair', midExpression: 'cry', action: 'despair_head_in_hands', x: -4.8, z: 1.55, rotY: 0.2 },
    // Marching anti-war protest crowd across the street holding picket signs!
    { outfit: 'protester_denim', torsoColor: '#1d4ed8', headgear: 'short_part', prop: 'protest_sign', signText: signs[0], expression: 'angry', midExpression: 'scream', action: 'crowd_protest', x: 0.4, z: 1.8, endX: 0.1, endZ: 0.4, rotY: 0.1 },
    { outfit: 'civilian_sweater', torsoColor: '#15803d', headgear: 'bob_hair', hairColor: '#451a03', prop: 'protest_sign', signText: signs[1 % signs.length], expression: 'angry', midExpression: 'despair', action: 'crowd_protest', x: 2.3, z: 1.5, endX: 1.9, endZ: 0.2, rotY: -0.1 },
    { outfit: 'civilian_jacket', torsoColor: '#7e22ce', headgear: 'afro_70s', prop: 'protest_sign', signText: signs[2 % signs.length], expression: 'scream', midExpression: 'angry', action: 'crowd_protest', x: 4.2, z: 1.9, endX: 3.7, endZ: 0.5, rotY: -0.2 },
    { outfit: 'civilian_plaid', torsoColor: '#b91c1c', headgear: 'short_part', prop: 'protest_sign', signText: signs[3 % signs.length], expression: 'angry', midExpression: 'scream', action: 'crowd_protest', x: 1.4, z: 3.5, endX: 1.1, endZ: 2.1, rotY: 0.05 },
    { outfit: 'civilian_dress', torsoColor: '#0f766e', headgear: 'ponytail', expression: 'despair', midExpression: 'cry', action: 'crowd_despair', x: 3.3, z: 3.4, endX: 3.0, endZ: 2.2, rotY: -0.15 },
    { outfit: 'protester_denim', torsoColor: '#475569', headgear: 'short_part', expression: 'worried', midExpression: 'despair', action: 'crowd_despair', x: -0.9, z: 3.2, endX: -1.1, endZ: 2.1, rotY: 0.18 },
    { outfit: 'civilian_jacket', torsoColor: '#92400e', headgear: 'glasses', expression: 'shock', midExpression: 'despair', action: 'despair_head_in_hands', x: 5.5, z: 2.8, endX: 5.0, endZ: 1.8, rotY: -0.35 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 4. OVAL OFFICE / EXECUTIVE DESK — PHYSICAL LETTER & LEADER REACTION
// =============================================================================
export function buildOvalOfficeDeskLetter(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'indoor_bright' }, backdropTex);

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.72 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);

  const ovalRug = new THREE.Mesh(
    new THREE.CylinderGeometry(4.4, 4.4, 0.04, 32),
    new THREE.MeshStandardMaterial({ color: '#1e3a5f', roughness: 0.92 })
  );
  ovalRug.position.set(0, 0.02, 0.2); ovalRug.receiveShadow = true;
  scene.add(ovalRug);

  // Heavy mahogany executive desk + leather chair + brass lamp + physical stamped letter!
  const woodMat = new THREE.MeshStandardMaterial({ color: '#5c341d', roughness: 0.52 });
  const desk = new THREE.Mesh(new THREE.BoxGeometry(4.6, 1.32, 2.1), woodMat);
  desk.position.set(0, 0.66, 0.2); desk.castShadow = true; desk.receiveShadow = true;
  scene.add(desk);

  const chairBack = new THREE.Mesh(new THREE.BoxGeometry(1.3, 2.2, 0.28), new THREE.MeshStandardMaterial({ color: '#29180e', roughness: 0.65 }));
  chairBack.position.set(0, 1.45, -1.65);
  scene.add(chairBack);

  // Crisp readable physical Letter / Classified Dossier right on the desk!
  const docTitle = String(spec.document_title || 'HANOI · 1946').toUpperCase().slice(0, 22);
  const docTex = makeCanvasTexture(THREE, 256, 320, (ctx, w, h) => {
    ctx.fillStyle = '#f5eedc'; ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#991b1b'; ctx.lineWidth = 10; ctx.strokeRect(18, 22, w - 36, 62);
    ctx.fillStyle = '#991b1b'; ctx.font = '900 24px Inter, Arial, sans-serif'; ctx.textAlign = 'center';
    ctx.fillText(docTitle, w / 2, 60, w - 48);
    ctx.fillStyle = '#334155';
    for (let i = 0; i < 9; i++) ctx.fillRect(28, 108 + i * 20, w - 56 - (i % 3) * 24, 7);
  });
  const letter = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.04, 1.25), new THREE.MeshStandardMaterial({ map: docTex, roughness: 0.85 }));
  letter.position.set(0.2, 1.35, 0.35); letter.rotation.y = -0.15;
  scene.add(letter);
  scene.userData.propAnchors = [{ pos: [0.2, 1.4, 0.35], facing: [0, 1], size: 1.5, height: 'high' }];

  // Vintage rotary telephone & brass desk lamp
  const phone = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.24, 0.36), new THREE.MeshStandardMaterial({ color: '#111827', roughness: 0.35 }));
  phone.position.set(-1.55, 1.44, 0.35);
  const lampBase = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.22, 0.68, 10), new THREE.MeshStandardMaterial({ color: '#d4af37', metalness: 0.7, roughness: 0.25 }));
  lampBase.position.set(1.65, 1.66, -0.3);
  const lampTop = new THREE.Mesh(new THREE.BoxGeometry(0.65, 0.26, 0.36), new THREE.MeshStandardMaterial({ color: '#15803d', emissive: '#22c55e', emissiveIntensity: 0.35 }));
  lampTop.position.set(1.65, 2.04, -0.3);
  scene.add(phone, lampBase, lampTop);

  // Flags flanking the executive desk
  const f1 = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[0]) || 'us_flag', 5.2);
  f1.group.position.set(-4.2, 0, -3.2);
  const f2 = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[1]) || 'vietnam_communist', 5.2);
  f2.group.position.set(4.2, 0, -3.2);
  scene.add(f1.group, f2.group);
  animHooks.push((t) => { f1.update(t); f2.update(t); });

  const defaultCast = [
    { outfit: 'president_suit', faction: 'us_flag', headgear: 'balding_president', hairColor: '#cbd5e1', expression: 'serious', midExpression: 'angry', action: 'sit_desk_read', x: 0.0, z: -1.1, rotY: 0.0 },
    { outfit: 'us_embassy_officer', faction: 'us_flag', headgear: 'short_part', prop: 'dossier', expression: 'worried', midExpression: 'shock', action: 'talk_gesture', x: -3.1, z: -0.3, rotY: 0.95 },
    { outfit: 'communist_officer', faction: 'communist_star', headgear: 'pith_helmet', prop: 'scroll', expression: 'determined', midExpression: 'serious', action: 'point_command', x: 3.2, z: -0.4, rotY: -0.95 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 5. UNDERGROUND CU CHI TUNNELS — 3D EARTH CROSS-SECTION CUTAWAY!
// =============================================================================
export function buildUndergroundTunnelCutaway(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'daylight_clear' }, backdropTex);

  // Underground tunnel floor (y = 0) & deep earth back-wall with timber support beams
  const dirtMat = new THREE.MeshStandardMaterial({ color: '#5c3c24', roughness: 0.96 });
  const darkDirtMat = new THREE.MeshStandardMaterial({ color: '#3b2414', roughness: 0.98 });
  const tunnelFloor = new THREE.Mesh(new THREE.PlaneGeometry(40, 20), dirtMat);
  tunnelFloor.rotation.x = -Math.PI / 2; tunnelFloor.receiveShadow = true;
  const tunnelBack = new THREE.Mesh(new THREE.BoxGeometry(22, 3.6, 1.2), darkDirtMat);
  tunnelBack.position.set(0, 1.8, -2.8);
  scene.add(tunnelFloor, tunnelBack);
  scene.userData.propAnchors = [{ pos: [0, 2.4, -0.6], facing: [0, 1], size: 4.6 }];

  // Timber tunnel support posts & warm glowing underground oil lanterns
  const timberMat = new THREE.MeshStandardMaterial({ color: '#784824', roughness: 0.85 });
  for (const bx of [-6.5, -3.2, 0.2, 3.6, 6.8]) {
    const post = new THREE.Mesh(new THREE.BoxGeometry(0.28, 3.1, 0.28), timberMat);
    post.position.set(bx, 1.55, -2.0);
    const beam = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.26, 3.4), timberMat);
    beam.position.set(bx, 3.05, -0.5);
    scene.add(post, beam);
  }
  for (const lx of [-3.5, 2.2]) {
    const lGlow = new THREE.PointLight('#fb923c', 7.0, 12);
    lGlow.position.set(lx, 2.4, -0.5);
    const orb = new THREE.Mesh(new THREE.SphereGeometry(0.16, 10, 10), new THREE.MeshBasicMaterial({ color: '#fde047' }));
    orb.position.set(lx, 2.55, -1.6);
    scene.add(lGlow, orb);
  }

  // Supply crates inside underground chamber
  const crateMat = new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.8 });
  for (const [cx, cz] of [[-4.8, -1.2], [-4.0, -1.1], [4.6, -1.2]]) {
    const c = new THREE.Mesh(new THREE.BoxGeometry(0.85, 0.72, 0.85), crateMat);
    c.position.set(cx, 0.36, cz); c.castShadow = true;
    scene.add(c);
  }

  // UPPER SURFACE JUNGLE SLAB (y = 3.35) showing the ground ABOVE the hidden tunnels!
  const earthRoof = new THREE.Mesh(new THREE.BoxGeometry(24, 0.75, 5.2), dirtMat);
  earthRoof.position.set(0, 3.45, -0.6); earthRoof.receiveShadow = true;
  const grassTop = new THREE.Mesh(new THREE.BoxGeometry(24, 0.22, 5.25), new THREE.MeshStandardMaterial({ map: tex.grassTex, roughness: 0.88 }));
  grassTop.position.set(0, 3.92, -0.6); grassTop.receiveShadow = true;
  scene.add(earthRoof, grassTop);

  // Swaying jungle palms on the surface ABOVE
  for (const [px, pz, ps] of [[-7.2, -1.8, 0.85], [-1.8, -2.2, 0.9], [5.8, -1.7, 0.85]]) {
    const palm = createPalmTree(THREE, px, pz, ps);
    palm.group.position.y = 4.0;
    scene.add(palm.group);
    animHooks.push((t) => palm.update(t));
  }

  // Patrolling US Huey helicopter sweeping across the sky ABOVE the jungle!
  const heli = createHueyHelicopter(THREE);
  heli.group.scale.setScalar(0.76);
  heli.group.position.set(-7.5, 8.2, -2.8);
  scene.add(heli.group);
  animHooks.push((t) => {
    heli.update(t);
    heli.group.position.x = -7.5 + (t * 2.1) % 16.0;
  });

  // Underground fighters moving BELOW (y=0) + US soldiers patrolling ABOVE (y=4.03)!
  const defaultCast = [
    { outfit: 'communist_soldier', faction: 'communist_star', headgear: 'pith_helmet', prop: 'lantern', expression: 'determined', action: 'crawl_tunnel', x: -5.2, y: 0.0, z: -0.4, endX: -1.6, endZ: -0.3, rotY: Math.PI / 2 },
    { outfit: 'communist_officer', faction: 'communist_star', headgear: 'pith_helmet', prop: 'scroll', expression: 'serious', action: 'brief_map', x: 1.4, y: 0.0, z: -0.6, rotY: -0.35 },
    { outfit: 'communist_soldier', faction: 'communist_star', headgear: 'pith_helmet', prop: 'radio', expression: 'determined', action: 'crawl_tunnel', x: 4.8, y: 0.0, z: -0.3, endX: 2.8, endZ: -0.2, rotY: -Math.PI / 2 },
    { outfit: 'us_soldier', faction: 'us_flag', headgear: 'helmet', prop: 'radio', expression: 'worried', action: 'march', x: -4.4, y: 4.03, z: -0.2, endX: 0.8, endZ: -0.1, rotY: Math.PI / 2 },
    { outfit: 'us_soldier', faction: 'us_flag', headgear: 'helmet', prop: 'binoculars', expression: 'serious', action: 'march', x: -1.8, y: 4.03, z: 0.3, endX: 3.2, endZ: 0.2, rotY: Math.PI / 2 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 6. BATTLEFIELD TRENCH & BOMBING RUN — TAKING COVER + JETS + SMOKE PLUMES
// =============================================================================
export function buildBattlefieldTrenchBombing(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'golden_sunset' }, backdropTex);

  const ground = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), new THREE.MeshStandardMaterial({ color: '#5c4d3c', roughness: 0.94 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true;
  scene.add(ground);

  // Curved multi-row sandbag fortification wall
  const sbMat = new THREE.MeshStandardMaterial({ color: '#a89674', roughness: 0.92 });
  for (let row = 0; row < 3; row++) {
    for (let i = -5; i <= 5; i++) {
      const sb = new THREE.Mesh(new THREE.BoxGeometry(1.05, 0.44, 0.56), sbMat);
      sb.position.set(i * 1.02 + (row % 2) * 0.45, 0.22 + row * 0.38, -0.7 - Math.abs(i) * 0.14);
      sb.castShadow = true; sb.receiveShadow = true;
      scene.add(sb);
    }
  }

  // Twin streaking fighter jets roaring overhead across the sky!
  const makeJet = () => {
    const j = new THREE.Group();
    const m = new THREE.MeshStandardMaterial({ color: '#64748b', metalness: 0.5, roughness: 0.35 });
    const fuse = new THREE.Mesh(new THREE.BoxGeometry(3.2, 0.42, 0.55), m);
    const wings = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.10, 3.8), m);
    const tail = new THREE.Mesh(new THREE.BoxGeometry(0.7, 0.85, 0.12), m);
    tail.position.set(-1.3, 0.45, 0);
    const afterburner = new THREE.Mesh(new THREE.ConeGeometry(0.24, 1.2, 8), new THREE.MeshBasicMaterial({ color: '#fb923c' }));
    afterburner.rotation.z = Math.PI / 2; afterburner.position.set(-2.1, 0, 0);
    j.add(fuse, wings, tail, afterburner);
    return j;
  };
  const jet1 = makeJet(); jet1.position.set(-14, 7.6, -7.5);
  const jet2 = makeJet(); jet2.position.set(-18, 8.8, -10.5);
  scene.add(jet1, jet2);

  // Rising animated dark smoke plumes + distant orange explosion flash
  const smokeMat = new THREE.MeshStandardMaterial({ color: '#27272a', roughness: 0.95, transparent: true, opacity: 0.78 });
  const puffs = [];
  for (let i = 0; i < 14; i++) {
    const p = new THREE.Mesh(new THREE.DodecahedronGeometry(0.85 + (i % 3) * 0.35, 1), smokeMat);
    const bx = -7.5 + (i % 5) * 3.8;
    const bz = -6.5 - (i % 3) * 2.4;
    p.position.set(bx, 0.8 + i * 0.4, bz);
    scene.add(p);
    puffs.push({ mesh: p, bx, bz, phase: i * 0.45 });
  }
  const blastLight = new THREE.PointLight('#fb923c', 0, 36);
  blastLight.position.set(2.5, 4.0, -7.0);
  scene.add(blastLight);

  animHooks.push((t) => {
    jet1.position.x = -15 + ((t * 9.5) % 34);
    jet2.position.x = -19 + ((t * 9.5) % 34);
    for (const pf of puffs) {
      const h = ((t * 1.4 + pf.phase) % 5.5);
      pf.mesh.position.y = 0.6 + h * 1.25;
      const sc = 0.65 + h * 0.22;
      pf.mesh.scale.setScalar(sc);
    }
    const flash = Math.pow(Math.max(0, Math.sin(t * 2.6)), 8);
    blastLight.intensity = flash * 16.0;
  });

  const f1 = createAnimatedFlagPole(THREE, (spec.flags && spec.flags[0]) || 'us_flag', 5.4);
  f1.group.position.set(-6.2, 0, -2.5);
  scene.add(f1.group);
  animHooks.push((t) => f1.update(t));

  const defaultCast = [
    { outfit: 'us_soldier', faction: 'us_flag', headgear: 'helmet', expression: 'shock', midExpression: 'worried', action: 'take_cover', x: -2.6, z: 0.45, rotY: 0.25 },
    { outfit: 'us_soldier', faction: 'us_flag', headgear: 'helmet', prop: 'radio', expression: 'determined', midExpression: 'scream', action: 'radio_call', x: -0.4, z: 0.75, rotY: -0.15 },
    { outfit: 'us_soldier', faction: 'us_flag', headgear: 'helmet', prop: 'binoculars', expression: 'serious', midExpression: 'shock', action: 'take_cover', x: 1.8, z: 0.45, rotY: -0.35 },
    { outfit: 'communist_soldier', faction: 'communist_star', headgear: 'pith_helmet', expression: 'determined', action: 'take_cover', x: 3.9, z: 0.85, rotY: -0.55 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// Helper: Blocky multi-tier bright-green Roblox tree (matching viral thumbnail street look!)
function createBlockyRobloxTree(THREE, x, z, scale = 1.0) {
  const grp = new THREE.Group();
  grp.position.set(x, 0, z);
  grp.scale.setScalar(scale);
  const trunk = new THREE.Mesh(
    new RoundedBoxGeometry(0.62, 2.7, 0.62, 2, 0.08),
    new THREE.MeshStandardMaterial({ color: '#7c4d2b', roughness: 0.85 })
  );
  trunk.position.y = 1.35; trunk.castShadow = true; trunk.receiveShadow = true;
  const leafDark = new THREE.MeshStandardMaterial({ color: '#22a047', roughness: 0.62 });
  const leafBright = new THREE.MeshStandardMaterial({ color: '#38c758', roughness: 0.58 });
  const tier1 = new THREE.Mesh(new RoundedBoxGeometry(2.6, 1.5, 2.6, 2, 0.16), leafDark);
  tier1.position.y = 3.1; tier1.castShadow = true; tier1.receiveShadow = true;
  const tier2 = new THREE.Mesh(new RoundedBoxGeometry(1.9, 1.35, 1.9, 2, 0.16), leafBright);
  tier2.position.set(0.15, 4.25, -0.1); tier2.castShadow = true;
  const tier3 = new THREE.Mesh(new RoundedBoxGeometry(1.2, 0.95, 1.2, 2, 0.14), leafBright);
  tier3.position.set(-0.1, 5.15, 0.08); tier3.castShadow = true;
  grp.add(trunk, tier1, tier2, tier3);
  return grp;
}

// Helper: Glowing amber Roblox streetlamp (warm glow even in daytime + full practical PointLight at night!)
function createAmberStreetLamp(THREE, scene, x, z) {
  const grp = new THREE.Group();
  grp.position.set(x, 0, z);
  const poleMat = new THREE.MeshStandardMaterial({ color: '#374151', metalness: 0.45, roughness: 0.42 });
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.10, 0.14, 4.4, 10), poleMat);
  pole.position.y = 2.2; pole.castShadow = true;
  pole.userData.isThinProp = true;
  const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.46, 0.34, 6), poleMat);
  cap.position.y = 4.92; cap.userData.isThinProp = true;
  const bulbMat = new THREE.MeshStandardMaterial({
    color: '#fef08a', emissive: '#f59e0b', emissiveIntensity: 1.15, roughness: 0.25,
  });
  const lantern = new THREE.Mesh(new RoundedBoxGeometry(0.56, 0.72, 0.56, 2, 0.08), bulbMat);
  lantern.position.y = 4.48; lantern.userData.isThinProp = true;
  const light = new THREE.PointLight('#ffcf70', 2.2, 16, 1.5);
  light.position.set(0, 4.3, 0);
  grp.add(pole, cap, lantern, light);
  scene.add(grp);
  if (!Array.isArray(scene.userData.practicalLights)) scene.userData.practicalLights = [];
  scene.userData.practicalLights.push({ light, bulbMat, dayInt: 2.2, duskInt: 9.0, nightInt: 22.0, dayEmissive: 1.15 });
  return grp;
}

// Helper: Pastel Pink & Blue Ice Cream Truck with Giant 3D Swirl Cone on Roof!
function createIceCreamTruck(THREE) {
  const grp = new THREE.Group();
  const bodyTex = makeCanvasTexture(THREE, 256, 128, (ctx, w, h) => {
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = '#f472b6'; ctx.fillRect(0, h * 0.56, w, h * 0.22);
    ctx.fillStyle = '#60a5fa'; ctx.fillRect(0, h * 0.78, w, h * 0.22);
    ctx.fillStyle = '#fef08a'; ctx.fillRect(0, h * 0.50, w, h * 0.06);
  });
  const vanBody = new THREE.Mesh(
    new RoundedBoxGeometry(4.8, 2.2, 2.2, 3, 0.18),
    new THREE.MeshStandardMaterial({ map: bodyTex, roughness: 0.42 })
  );
  vanBody.position.set(0, 1.52, 0); vanBody.castShadow = true; vanBody.receiveShadow = true;
  const windshield = new THREE.Mesh(
    new RoundedBoxGeometry(0.18, 0.88, 1.85, 2, 0.04),
    new THREE.MeshStandardMaterial({ color: '#bae6fd', roughness: 0.15, metalness: 0.25 })
  );
  windshield.position.set(2.38, 1.86, 0);
  const serveWin = new THREE.Mesh(
    new THREE.PlaneGeometry(1.75, 0.85),
    new THREE.MeshStandardMaterial({ color: '#1e293b', roughness: 0.2 })
  );
  serveWin.position.set(-0.3, 1.82, 1.12);
  const awnTex = makeCanvasTexture(THREE, 128, 64, (ctx, w, h) => {
    for (let i = 0; i < 8; i++) {
      ctx.fillStyle = i % 2 === 0 ? '#ec4899' : '#ffffff';
      ctx.fillRect(i * (w / 8), 0, w / 8, h);
    }
  });
  const awning = new THREE.Mesh(
    new THREE.BoxGeometry(1.9, 0.12, 0.65),
    new THREE.MeshStandardMaterial({ map: awnTex, roughness: 0.55 })
  );
  awning.position.set(-0.3, 2.32, 1.38); awning.rotation.x = 0.24;
  const cone = new THREE.Mesh(
    new THREE.ConeGeometry(0.42, 1.05, 12),
    new THREE.MeshStandardMaterial({ color: '#eab308', roughness: 0.68 })
  );
  cone.rotation.x = Math.PI; cone.position.set(0.3, 3.12, 0); cone.castShadow = true;
  const scoop1 = new THREE.Mesh(
    new THREE.SphereGeometry(0.52, 16, 12),
    new THREE.MeshStandardMaterial({ color: '#f9a8d4', roughness: 0.45 })
  );
  scoop1.position.set(0.3, 3.82, 0); scoop1.castShadow = true;
  const scoop2 = new THREE.Mesh(
    new THREE.SphereGeometry(0.36, 14, 10),
    new THREE.MeshStandardMaterial({ color: '#fbcfe8', roughness: 0.42 })
  );
  scoop2.position.set(0.3, 4.25, 0);
  const wheelMat = new THREE.MeshStandardMaterial({ color: '#18181b', roughness: 0.8 });
  const rimMat = new THREE.MeshStandardMaterial({ color: '#f4f4f5', roughness: 0.35 });
  for (const wx of [-1.45, 1.45]) {
    for (const wz of [-1.08, 1.08]) {
      const tire = new THREE.Mesh(new THREE.CylinderGeometry(0.46, 0.46, 0.28, 16), wheelMat);
      tire.rotation.x = Math.PI / 2; tire.position.set(wx, 0.46, wz);
      const rim = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 0.30, 12), rimMat);
      rim.rotation.x = Math.PI / 2; rim.position.set(wx, 0.46, wz);
      grp.add(tire, rim);
    }
  }
  grp.add(vanBody, windshield, serveWin, awning, cone, scoop1, scoop2);
  return grp;
}

// =============================================================================
// 7. BRIGHT SUBURBAN ROBLOX TOWN STREET ("IN THIS TOWN" VIRAL LOOK!)
// =============================================================================
export function buildSuburbanTownStreet(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'golden_viral' }, backdropTex);

  const grass = new THREE.Mesh(
    new THREE.PlaneGeometry(110, 110),
    new THREE.MeshStandardMaterial({ color: '#52b44b', roughness: 0.92 })
  );
  grass.rotation.x = -Math.PI / 2; grass.receiveShadow = true;
  const road = new THREE.Mesh(
    new THREE.BoxGeometry(10.2, 0.06, 95),
    new THREE.MeshStandardMaterial({ color: '#475569', roughness: 0.88 })
  );
  road.position.y = 0.03; road.receiveShadow = true;
  scene.add(grass, road);

  const dashMat = new THREE.MeshStandardMaterial({ color: '#f8fafc', roughness: 0.7 });
  for (let z = -34; z <= 34; z += 4.5) {
    const dash = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.02, 2.2), dashMat);
    dash.position.set(0, 0.07, z);
    dash.userData.noBlock = true;
    scene.add(dash);
  }
  for (let i = -3; i <= 3; i++) {
    const cw = new THREE.Mesh(new THREE.BoxGeometry(0.82, 0.02, 2.4), dashMat);
    cw.position.set(i * 1.25, 0.07, 4.8);
    cw.userData.noBlock = true;
    scene.add(cw);
  }
  const swMat = new THREE.MeshStandardMaterial({ map: tex.concreteTex, color: '#cbd5e1', roughness: 0.85 });
  const curbMat = new THREE.MeshStandardMaterial({ color: '#e2e8f0', roughness: 0.82 });
  for (const side of [-1, 1]) {
    const sw = new THREE.Mesh(new THREE.BoxGeometry(3.6, 0.22, 95), swMat);
    sw.position.set(side * 6.9, 0.11, 0); sw.receiveShadow = true;
    const curb = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.26, 95), curbMat);
    curb.position.set(side * 5.2, 0.13, 0); curb.receiveShadow = true;
    scene.add(sw, curb);
  }

  if (!Array.isArray(scene.userData.emissiveWindows)) scene.userData.emissiveWindows = [];
  const houseStyles = [
    { side: -1, z: -15, w: 6.2, h: 6.2, col: '#e25444', roof: '#8a2a24' },
    { side: -1, z: -6.5, w: 5.8, h: 4.8, col: '#f3d4a0', roof: '#475569' },
    { side: -1, z: 3.0, w: 6.0, h: 5.6, col: '#93c5fd', roof: '#1e3a8a' },
    { side: 1, z: -15, w: 6.0, h: 5.8, col: '#a7f3d0', roof: '#166534' },
    { side: 1, z: -5.5, w: 6.4, h: 6.8, col: '#fde68a', roof: '#9a3412' },
    { side: 1, z: 4.5, w: 5.6, h: 5.0, col: '#ddd6fe', roof: '#4c1d95' },
  ];
  for (const hs of houseStyles) {
    const hg = new THREE.Group();
    hg.position.set(hs.side * 12.2, 0, hs.z);
    const body = new THREE.Mesh(
      new RoundedBoxGeometry(6.0, hs.h, hs.w, 2, 0.12),
      new THREE.MeshStandardMaterial({ color: hs.col, roughness: 0.72 })
    );
    body.position.y = hs.h * 0.5; body.castShadow = true; body.receiveShadow = true;
    const roof = new THREE.Mesh(
      new THREE.ConeGeometry(4.6, 2.3, 4),
      new THREE.MeshStandardMaterial({ color: hs.roof, roughness: 0.75, flatShading: true })
    );
    roof.position.y = hs.h + 1.15; roof.rotation.y = Math.PI / 4; roof.castShadow = true;
    hg.add(body, roof);

    const faceX = -hs.side * 3.03;
    const rotY = hs.side > 0 ? -Math.PI / 2 : Math.PI / 2;
    for (const wy of [2.4, hs.h - 1.5]) {
      for (const wz of [-1.4, 1.4]) {
        const wMat = new THREE.MeshStandardMaterial({ color: '#bfe2ff', emissive: '#ffd27a', emissiveIntensity: 0, roughness: 0.2 });
        const win = new THREE.Mesh(new THREE.PlaneGeometry(1.15, 1.15), wMat);
        win.position.set(faceX, wy, wz); win.rotation.y = rotY;
        hg.add(win);
        scene.userData.emissiveWindows.push(wMat);
      }
    }
    scene.add(hg);
  }

  const truck = createIceCreamTruck(THREE);
  truck.position.set(-3.6, 0.06, -4.4);
  truck.rotation.y = -Math.PI / 2 + 0.14;
  scene.add(truck);

  for (const [tx, tz, ts] of [[6.9, -11.5, 1.05], [6.9, -3.5, 1.15], [6.9, 5.0, 1.0], [-7.2, -11.8, 1.1], [-7.2, 6.2, 1.05]]) {
    scene.add(createBlockyRobloxTree(THREE, tx, tz, ts));
  }
  for (const [lx, lz] of [[5.6, -7.8], [5.6, 0.8], [5.6, 8.8], [-5.6, -9.2], [-5.6, 1.2]]) {
    createAmberStreetLamp(THREE, scene, lx, lz);
  }

  spawnAmbientWalkers(THREE, scene, 4, { x: [-8.2, -5.8], z: [-14, 8], y: 0.22 }, animHooks);

  const defaultCast = [
    { outfit: 'streetwear_hoodie', torsoColor: '#181a20', accentColor: '#ffffff', headgear: 'spiky_hair', hairColor: '#3b2412', expression: 'grin', midExpression: 'shock', action: 'wave', x: 0.2, z: 1.5, rotY: 0.05 },
    { outfit: 'casual_stripe', torsoColor: '#1fbf6a', accentColor: '#ffffff', headgear: 'cap', hatColor: '#e8352e', isKid: true, expression: 'smile', midExpression: 'surprised', action: 'clap', x: -2.2, z: 0.8, rotY: 0.42 },
    { outfit: 'civilian_jacket', torsoColor: '#2563eb', headgear: 'bob_hair', hairColor: '#6b3a1e', expression: 'smile', midExpression: 'laugh', action: 'talk_gesture', x: 2.5, z: 0.6, rotY: -0.45 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);
  scene.userData.frontDir = [0, 1];

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 8. TOWN PLAZA WITH ANIMATED PARTICLE FOUNTAIN & MAYOR PODIUM (CLAP TOWN!)
// =============================================================================
export function buildTownPlazaFountain(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'golden_viral' }, backdropTex);

  const grass = new THREE.Mesh(
    new THREE.PlaneGeometry(110, 110),
    new THREE.MeshStandardMaterial({ color: '#4cb047', roughness: 0.94 })
  );
  grass.rotation.x = -Math.PI / 2; grass.receiveShadow = true;
  const plaza = new THREE.Mesh(
    new THREE.CylinderGeometry(16, 16.5, 0.14, 48),
    new THREE.MeshStandardMaterial({ map: tex.concreteTex, color: '#9ca3af', roughness: 0.86 })
  );
  plaza.position.y = 0.07; plaza.receiveShadow = true;
  scene.add(grass, plaza);

  const ftn = new THREE.Group();
  ftn.position.set(0, 0.14, -4.8);
  const stoneM = new THREE.MeshStandardMaterial({ map: tex.stoneTex, color: '#cbd5e1', roughness: 0.82 });
  const basin = new THREE.Mesh(new THREE.CylinderGeometry(3.2, 3.4, 0.85, 32), stoneM);
  basin.position.y = 0.42; basin.castShadow = true; basin.receiveShadow = true;
  const waterMat = new THREE.MeshStandardMaterial({ color: '#38bdf8', emissive: '#0284c7', emissiveIntensity: 0.25, roughness: 0.12, metalness: 0.15 });
  const waterPool = new THREE.Mesh(new THREE.CylinderGeometry(2.95, 2.95, 0.08, 32), waterMat);
  waterPool.position.y = 0.82;
  const pedestal = new THREE.Mesh(new THREE.CylinderGeometry(0.75, 1.05, 1.85, 20), stoneM);
  pedestal.position.y = 1.65; pedestal.castShadow = true;
  const bowl = new THREE.Mesh(new THREE.CylinderGeometry(1.55, 0.85, 0.36, 24), stoneM);
  bowl.position.y = 2.65; bowl.castShadow = true;
  const spire = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.42, 1.0, 16), stoneM);
  spire.position.y = 3.25;
  ftn.add(basin, waterPool, pedestal, bowl, spire);

  const dropTex = makeCanvasTexture(THREE, 64, 64, (c) => {
    const q = c.createRadialGradient(32, 32, 0, 32, 32, 32);
    q.addColorStop(0, 'rgba(255,255,255,1)');
    q.addColorStop(0.45, 'rgba(200,235,255,0.85)');
    q.addColorStop(1, 'rgba(255,255,255,0)');
    c.fillStyle = q; c.fillRect(0, 0, 64, 64);
  });
  const jetCount = 12;
  const perJet = 32;
  const pGeo = new THREE.BufferGeometry();
  const pArr = new Float32Array(jetCount * perJet * 3);
  pGeo.setAttribute('position', new THREE.BufferAttribute(pArr, 3));
  const pMat = new THREE.PointsMaterial({ color: '#e0f2fe', size: 0.20, map: dropTex, transparent: true, depthWrite: false, opacity: 0.88 });
  const fountainDrops = new THREE.Points(pGeo, pMat);
  fountainDrops.userData.noBlock = true;
  ftn.add(fountainDrops);
  scene.add(ftn);

  animHooks.push((t) => {
    const arr = pGeo.attributes.position.array;
    let idx = 0;
    for (let j = 0; j < jetCount; j++) {
      const a = (j / jetCount) * Math.PI * 2;
      for (let i = 0; i < perJet; i++) {
        const s = (i / perJet + t * 0.62 + (j % 3) * 0.08) % 1.0;
        const r = 0.25 + s * 2.35;
        const y = 3.72 + (0.85 - 3.72) * s + 4 * 1.45 * s * (1 - s);
        arr[idx++] = Math.cos(a) * r;
        arr[idx++] = y;
        arr[idx++] = Math.sin(a) * r;
      }
    }
    pGeo.attributes.position.needsUpdate = true;
  });

  const lectern = new THREE.Group();
  lectern.position.set(0, 0.14, 2.2);
  const lWood = new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.62 });
  const lBody = new THREE.Mesh(new RoundedBoxGeometry(1.75, 1.55, 0.85, 2, 0.06), lWood);
  lBody.position.y = 0.78; lBody.castShadow = true;
  const lTop = new THREE.Mesh(new RoundedBoxGeometry(2.05, 0.14, 1.1, 2, 0.04), lWood);
  lTop.position.set(0, 1.62, 0.04); lTop.rotation.x = 0.15;
  const sealTex = makeCanvasTexture(THREE, 128, 128, (c, w, h) => {
    c.fillStyle = '#facc15'; c.beginPath(); c.arc(w / 2, h / 2, 56, 0, Math.PI * 2); c.fill();
    c.fillStyle = '#a16207'; c.beginPath(); c.arc(w / 2, h / 2, 42, 0, Math.PI * 2); c.fill();
    c.fillStyle = '#fef08a'; c.font = '900 54px Arial'; c.textAlign = 'center'; c.textBaseline = 'middle';
    c.fillText('★', w / 2, h / 2 + 4);
  });
  const seal = new THREE.Mesh(new THREE.PlaneGeometry(0.75, 0.75), new THREE.MeshBasicMaterial({ map: sealTex, transparent: true }));
  seal.position.set(0, 0.92, 0.44);
  lectern.add(lBody, lTop, seal);
  scene.add(lectern);

  for (const [lx, lz] of [[-7.2, -5.2], [7.2, -5.2], [-8.4, 2.2], [8.4, 2.2]]) {
    createAmberStreetLamp(THREE, scene, lx, lz);
  }
  for (const [tx, tz, ts] of [[-11.5, -9.5, 1.25], [11.5, -9.5, 1.2], [-12.2, -1.0, 1.1], [12.4, -0.5, 1.15], [0, -13.5, 1.3]]) {
    scene.add(createBlockyRobloxTree(THREE, tx, tz, ts));
  }

  const defaultCast = [
    { outfit: 'mayor_suit', skinColor: '#f5cd30', headgear: 'top_hat', extras: ['stache'], prop: 'gavel', expression: 'smirk', midExpression: 'shock', action: 'point_command', x: 0.0, y: 0.14, z: 1.15, rotY: 0.0 },
    { outfit: 'casual_stripe', skinColor: '#f5cd30', headgear: 'cap', hatColor: '#e8352e', isKid: true, expression: 'smile', midExpression: 'grin', bulbAt: 2.2, action: 'clap', x: -2.9, y: 0.14, z: 0.8, rotY: 0.35 },
    { outfit: 'streetwear_hoodie', headgear: 'spiky_hair', expression: 'sus', midExpression: 'laugh', action: 'shrug', x: 3.0, y: 0.14, z: 0.7, rotY: -0.35 },
    { outfit: 'civilian_dress', torsoColor: '#ec4899', headgear: 'ponytail', expression: 'happy', midExpression: 'surprised', action: 'crowd_rally', x: -5.2, y: 0.14, z: -0.5, rotY: 0.55 },
    { outfit: 'civilian_jacket', torsoColor: '#2563eb', headgear: 'short_part', expression: 'furious', midExpression: 'strain', action: 'tremble', x: 5.0, y: 0.14, z: -0.6, rotY: -0.55 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);
  scene.userData.propAnchors = [{ pos: [0, 2.3, -4.8], facing: [0, 1], size: 4.0 }];

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 9. SUNLIT SCHOOL CLASSROOM — CHALKBOARD, STUDENT DESKS & TEACHER
// =============================================================================
export function buildSchoolClassroom(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'indoor_bright' }, backdropTex);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(24, 20),
    new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.72 })
  );
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);

  const wallMat = new THREE.MeshStandardMaterial({ color: '#f2e8cf', roughness: 0.88 });
  const trimMat = new THREE.MeshStandardMaterial({ color: '#3b82f6', roughness: 0.78 });
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(16, 6.8, 0.35), wallMat);
  backWall.position.set(0, 3.4, -4.6); backWall.receiveShadow = true; backWall.userData.occluder = true;
  const trim = new THREE.Mesh(new THREE.BoxGeometry(16, 1.4, 0.38), trimMat);
  trim.position.set(0, 0.7, -4.58); trim.userData.occluder = true;
  scene.add(backWall, trim);

  const boardHeadline = String(spec.tv_headline || spec.callout || 'POP QUIZ TODAY!').toUpperCase().slice(0, 26);
  const boardTex = makeCanvasTexture(THREE, 512, 256, (c, w, h) => {
    c.fillStyle = '#1f4d36'; c.fillRect(0, 0, w, h);
    c.strokeStyle = '#925d30'; c.lineWidth = 22; c.strokeRect(0, 0, w, h);
    c.fillStyle = '#f8fafc'; c.font = '800 44px Inter, Arial, sans-serif';
    c.textAlign = 'center'; c.textBaseline = 'middle';
    c.fillText(boardHeadline, w / 2, h * 0.42, w - 70);
    c.fillStyle = '#fde047'; c.font = '700 28px Inter, Arial, sans-serif';
    c.fillText('RULE #1: NO TALKING', w / 2, h * 0.70, w - 80);
  });
  const board = new THREE.Mesh(new THREE.PlaneGeometry(6.6, 3.1), new THREE.MeshBasicMaterial({ map: boardTex }));
  board.position.set(0, 3.55, -4.38);
  scene.add(board);
  scene.userData.propAnchors = [{ pos: [0, 3.55, -4.3], facing: [0, 1], size: 3.4 }];

  const deskWood = new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.65 });
  const metalM = new THREE.MeshStandardMaterial({ color: '#334155', metalness: 0.55, roughness: 0.38 });
  for (const rz of [0.8, 3.4]) {
    for (const cx of [-3.4, 0.0, 3.4]) {
      const top = new THREE.Mesh(new RoundedBoxGeometry(2.1, 0.12, 1.15, 2, 0.04), deskWood);
      top.position.set(cx, 0.96, rz); top.castShadow = true; top.receiveShadow = true;
      const legL = new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.94, 0.10), metalM);
      legL.position.set(cx - 0.85, 0.47, rz);
      const legR = legL.clone(); legR.position.x = cx + 0.85;
      scene.add(top, legL, legR);
    }
  }

  const defaultCast = [
    { outfit: 'news_anchor_suit', torsoColor: '#f8fafc', headgear: 'glasses', extras: ['glasses'], prop: 'pointer', expression: 'serious', midExpression: 'shock', action: 'point_explain', x: -2.2, z: -2.4, rotY: 0.25 },
    { outfit: 'casual_stripe', skinColor: '#f5cd30', headgear: 'cap', hatColor: '#e8352e', isKid: true, expression: 'smirk', midExpression: 'grin', bulbAt: 2.0, action: 'sit_desk_read', x: 0.0, z: 1.55, rotY: Math.PI },
    { outfit: 'streetwear_hoodie', headgear: 'spiky_hair', isKid: true, expression: 'nervous', midExpression: 'shock', action: 'sit_desk_read', x: -3.4, z: 1.55, rotY: Math.PI },
    { outfit: 'civilian_dress', torsoColor: '#ec4899', headgear: 'ponytail', isKid: true, expression: 'surprised', midExpression: 'laugh', action: 'sit_desk_read', x: 3.4, z: 1.55, rotY: Math.PI },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// 10. MODERN BEDROOM / CREATOR STUDIO OFFICE — GLOWING MONITORS & SKYLINE
// =============================================================================
export function buildEverydayBedroomOffice(THREE, scene, spec, tex, backdropTex = null) {
  const animHooks = [];
  const dur = Number(spec.duration_sec || 8.0);
  const showBadges = spec.show_role_badges === true;

  applyLightingAndScenicBackdrop(THREE, scene, { ...spec, lighting_mood: spec.lighting_mood || 'indoor_bright' }, backdropTex);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(24, 20),
    new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.72 })
  );
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  scene.add(floor);

  const wallMat = new THREE.MeshStandardMaterial({ color: '#dbeafe', roughness: 0.88 });
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(16, 6.8, 0.35), wallMat);
  backWall.position.set(0, 3.4, -4.4); backWall.receiveShadow = true; backWall.userData.occluder = true;
  scene.add(backWall);

  const winMat = backdropTex
    ? new THREE.MeshBasicMaterial({ map: backdropTex })
    : new THREE.MeshStandardMaterial({ color: '#60a5fa', emissive: '#93c5fd', emissiveIntensity: 0.55 });
  const win = new THREE.Mesh(new THREE.PlaneGeometry(4.4, 2.8), winMat);
  win.position.set(-3.2, 3.8, -4.18);
  scene.add(win);

  const desk = new THREE.Mesh(
    new RoundedBoxGeometry(4.2, 1.35, 1.65, 2, 0.06),
    new THREE.MeshStandardMaterial({ color: '#1e293b', roughness: 0.5 })
  );
  desk.position.set(1.6, 0.68, -2.1); desk.castShadow = true; desk.receiveShadow = true;
  const monTex = makeCanvasTexture(THREE, 256, 160, (c, w, h) => {
    c.fillStyle = '#0f172a'; c.fillRect(0, 0, w, h);
    c.fillStyle = '#00d4aa'; c.fillRect(16, 18, w - 32, 24);
    c.fillStyle = '#38bdf8'; c.fillRect(16, 56, w * 0.55, 80);
    c.fillStyle = '#f59e0b'; c.fillRect(w * 0.66, 56, w * 0.28, 36);
    c.fillStyle = '#f43f5e'; c.fillRect(w * 0.66, 100, w * 0.28, 36);
  });
  const mon = new THREE.Mesh(new RoundedBoxGeometry(2.1, 1.25, 0.12, 2, 0.03), new THREE.MeshStandardMaterial({ color: '#090d16', roughness: 0.35 }));
  mon.position.set(1.6, 2.08, -2.55);
  const monScr = new THREE.Mesh(new THREE.PlaneGeometry(1.94, 1.08), new THREE.MeshBasicMaterial({ map: monTex }));
  monScr.position.set(1.6, 2.08, -2.47);
  const monGlow = new THREE.PointLight('#38bdf8', 4.0, 12);
  monGlow.position.set(1.6, 2.1, -1.6);
  scene.add(desk, mon, monScr, monGlow);
  scene.userData.propAnchors = [{ pos: [1.6, 2.08, -2.4], facing: [0, 1], size: 2.2 }];

  const bedFrame = new THREE.Mesh(new RoundedBoxGeometry(3.1, 0.85, 4.4, 2, 0.10), new THREE.MeshStandardMaterial({ color: '#784523', roughness: 0.72 }));
  bedFrame.position.set(-4.6, 0.42, -1.2); bedFrame.castShadow = true;
  const blanket = new THREE.Mesh(new RoundedBoxGeometry(3.0, 0.36, 3.0, 2, 0.10), new THREE.MeshStandardMaterial({ color: '#2563eb', roughness: 0.88 }));
  blanket.position.set(-4.6, 0.98, -0.5);
  const pillow = new THREE.Mesh(new RoundedBoxGeometry(2.1, 0.34, 0.95, 2, 0.14), new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.9 }));
  pillow.position.set(-4.6, 1.02, -2.6);
  scene.add(bedFrame, blanket, pillow);

  const defaultCast = [
    { outfit: 'streetwear_hoodie', headgear: 'spiky_hair', expression: 'determined', midExpression: 'shock', bulbAt: 2.6, action: 'type', x: 1.6, z: -0.85, rotY: Math.PI },
    { outfit: 'casual_stripe', headgear: 'beanie', hatColor: '#8b5cf6', prop: 'phone', expression: 'smirk', midExpression: 'laugh', action: 'talk_gesture', x: -1.4, z: 0.6, rotY: 0.55 },
  ];
  const chars = spawnCharacters(THREE, scene, (spec.characters && spec.characters.length > 0) ? spec.characters : defaultCast, showBadges);

  return (t, dt) => {
    const u = Math.max(0, Math.min(1, t / Math.max(1.0, dur)));
    for (const h of animHooks) h(t, dt);
    for (const c of chars) animateRobloxCharacter(c.rig, t, c.action, c.offset, u);
  };
}

// =============================================================================
// DEFAULT 3-SHOT HARD-CUT CINEMATOGRAPHY PLANS (ZERO STATIC CENTER ORBITS!)
// =============================================================================
export function getDefaultMultiShots(variant, isPortrait = false) {
  const zMul = isPortrait ? 1.24 : 1.0;
  const fDef = isPortrait ? 52 : 44;

  if (variant === 'tv_broadcast_living_room') {
    return [
      // Shot 1: Elevated over-the-shoulder behind family looking cleanly OVER their heads onto the glowing BREAKING NEWS TV!
      { startU: 0.0, endU: 0.36, fromPos: [0.3, 3.65, 5.2 * zMul], toPos: [0.05, 3.15, 2.9 * zMul], fromTarget: [0, 2.55, -2.6], toTarget: [0, 2.55, -2.6], fov: fDef },
      // Shot 2: HARD CUT reverse medium close-up facing ALL 3 seated family members' shocked & tearful faces!
      { startU: 0.36, endU: 0.70, fromPos: [-0.35, 2.35, -1.65], toPos: [0.25, 2.25, -1.15], fromTarget: [-0.2, 1.85, 2.25], toTarget: [-0.15, 1.85, 2.25], fov: fDef + 4 },
      // Shot 3: HARD CUT dramatic 3/4 wide room shot showing glowing TV on left + family in despair & kneeling on right!
      { startU: 0.70, endU: 1.01, fromPos: [6.4 * zMul, 3.4, 5.4 * zMul], toPos: [5.3 * zMul, 3.05, 4.4 * zMul], fromTarget: [-0.4, 1.95, 0.2], toTarget: [-0.3, 1.9, 0.0], fov: fDef },
    ];
  }
  if (variant === 'tv_news_studio') {
    return [
      { startU: 0.0, endU: 0.38, fromPos: [0.8, 2.4, 6.2 * zMul], toPos: [0.5, 2.35, 5.1 * zMul], fromTarget: [0.5, 2.15, -1.8], toTarget: [0.5, 2.15, -1.8], fov: fDef },
      { startU: 0.38, endU: 0.72, fromPos: [-1.1, 2.15, 3.6 * zMul], toPos: [-1.0, 2.1, 2.9 * zMul], fromTarget: [-1.1, 1.95, -0.25], toTarget: [-1.1, 1.95, -0.25], fov: fDef - 4 },
      { startU: 0.72, endU: 1.01, fromPos: [-4.2 * zMul, 2.9, 5.8 * zMul], toPos: [-3.2 * zMul, 2.7, 4.9 * zMul], fromTarget: [0.4, 2.1, -1.5], toTarget: [0.6, 2.1, -1.5], fov: fDef },
    ];
  }
  if (variant === 'street_crowd_despair_protest') {
    return [
      // Shot 1: Wide street push-in showing glowing TV shopfront + grieving citizens + marching protesters holding upright signs!
      { startU: 0.0, endU: 0.36, fromPos: [-0.6, 3.4, 10.6 * zMul], toPos: [-1.3, 2.9, 8.2 * zMul], fromTarget: [-0.6, 2.0, -0.4], toTarget: [-1.2, 1.95, -0.8], fov: fDef },
      // Shot 2: HARD CUT angled side-front close-up showing grieving/kneeling citizens' tearful faces AND glowing TVs behind them!
      { startU: 0.36, endU: 0.68, fromPos: [-8.2 * zMul, 2.35, 3.2 * zMul], toPos: [-6.8 * zMul, 2.15, 2.6 * zMul], fromTarget: [-4.3, 1.55, -0.4], toTarget: [-4.2, 1.55, -0.6], fov: fDef },
      // Shot 3: HARD CUT dynamic tracking pan across protesters marching with upright picket signs!
      { startU: 0.68, endU: 1.01, fromPos: [0.6, 2.2, 7.6 * zMul], toPos: [3.6, 2.35, 6.8 * zMul], fromTarget: [1.8, 2.15, 1.0], toTarget: [2.4, 2.2, 0.8], fov: fDef },
    ];
  }
  if (variant === 'oval_office_desk_letter') {
    return [
      // Shot 1: Unobstructed angled push-in onto crisp physical letter on desk + seated President reading!
      { startU: 0.0, endU: 0.36, fromPos: [1.5 * zMul, 3.0, 3.6 * zMul], toPos: [0.8 * zMul, 2.45, 2.5 * zMul], fromTarget: [0.1, 1.55, -0.15], toTarget: [0.1, 1.55, -0.15], fov: fDef - 2 },
      // Shot 2: HARD CUT close-up on leader's face slamming the desk!
      { startU: 0.36, endU: 0.70, fromPos: [-0.3, 2.3, 2.9 * zMul], toPos: [0.1, 2.22, 2.3 * zMul], fromTarget: [0.0, 1.95, -1.0], toTarget: [0.0, 1.95, -1.0], fov: fDef - 3, shake: 0.025 },
      // Shot 3: HARD CUT wide executive office two-shot with flags & aides
      { startU: 0.70, endU: 1.01, fromPos: [-4.4 * zMul, 3.0, 6.2 * zMul], toPos: [-3.2 * zMul, 2.8, 5.2 * zMul], fromTarget: [0.0, 1.8, -0.2], toTarget: [0.0, 1.8, -0.2], fov: fDef },
    ];
  }
  if (variant === 'underground_tunnel_cutaway') {
    return [
      // Shot 1: Wide dramatic 3D cutaway showing jungle surface + chopper ABOVE and lit tunnels BELOW!
      { startU: 0.0, endU: 0.38, fromPos: [0.0, 3.6, 12.2 * zMul], toPos: [0.0, 3.2, 9.6 * zMul], fromTarget: [0, 2.6, -0.8], toTarget: [0, 2.3, -0.8], fov: fDef + 2 },
      // Shot 2: HARD CUT tight zoom right inside the glowing subterranean tunnel chamber!
      { startU: 0.38, endU: 0.72, fromPos: [-2.8, 1.65, 4.2 * zMul], toPos: [0.6, 1.55, 3.8 * zMul], fromTarget: [-1.2, 1.35, -0.5], toTarget: [0.6, 1.35, -0.5], fov: fDef - 2 },
      // Shot 3: HARD CUT low-angle surface shot of US patrol marching above the concealed tunnels!
      { startU: 0.72, endU: 1.01, fromPos: [-3.8 * zMul, 5.6, 5.4 * zMul], toPos: [1.2 * zMul, 5.4, 4.8 * zMul], fromTarget: [-0.8, 5.1, -0.2], toTarget: [0.8, 5.1, -0.2], fov: fDef },
    ];
  }
  if (variant === 'battlefield_trench_bombing') {
    return [
      { startU: 0.0, endU: 0.36, fromPos: [-1.8, 3.2, 8.6 * zMul], toPos: [0.2, 2.9, 6.8 * zMul], fromTarget: [0.0, 2.1, -1.5], toTarget: [0.2, 2.1, -1.8], fov: fDef, shake: 0.035 },
      { startU: 0.36, endU: 0.70, fromPos: [-3.4 * zMul, 1.8, 3.6 * zMul], toPos: [-1.2 * zMul, 1.75, 3.2 * zMul], fromTarget: [-1.0, 1.35, 0.4], toTarget: [-0.2, 1.35, 0.5], fov: fDef - 3, shake: 0.055 },
      { startU: 0.70, endU: 1.01, fromPos: [4.8 * zMul, 2.6, 6.4 * zMul], toPos: [3.4 * zMul, 2.4, 5.0 * zMul], fromTarget: [-0.4, 1.8, -0.6], toTarget: [-0.4, 1.8, -0.6], fov: fDef, shake: 0.03 },
    ];
  }
  if (variant === 'embassy_rooftop_evac') {
    return [
      { startU: 0.0, endU: 0.36, fromPos: [-4.6 * zMul, 2.9, 8.2 * zMul], toPos: [-3.2 * zMul, 2.6, 6.4 * zMul], fromTarget: [0.4, 2.2, -1.2], toTarget: [0.8, 2.4, -1.8], fov: fDef, shake: 0.025 },
      { startU: 0.36, endU: 0.70, fromPos: [0.2, 2.2, 5.0 * zMul], toPos: [0.8, 2.15, 4.1 * zMul], fromTarget: [-1.0, 1.85, 1.1], toTarget: [-0.4, 1.85, 1.1], fov: fDef - 3, shake: 0.03 },
      { startU: 0.70, endU: 1.01, fromPos: [5.4 * zMul, 3.8, 7.2 * zMul], toPos: [3.8 * zMul, 3.3, 5.6 * zMul], fromTarget: [0.6, 2.5, -1.6], toTarget: [0.6, 2.6, -1.6], fov: fDef, shake: 0.02 },
    ];
  }
  if (variant === 'suburban_town_street' || variant === 'town_plaza_fountain') {
    return [
      { startU: 0.0, endU: 0.36, fromPos: [0.5, 2.75, 8.2 * zMul], toPos: [0.1, 2.45, 5.8 * zMul], fromTarget: [0.0, 1.9, 0.4], toTarget: [0.0, 1.9, 0.4], fov: fDef },
      { startU: 0.36, endU: 0.70, fromPos: [-2.6 * zMul, 2.25, 4.6 * zMul], toPos: [-1.8 * zMul, 2.15, 3.6 * zMul], fromTarget: [0.0, 2.0, 1.1], toTarget: [0.0, 2.0, 1.1], fov: fDef - 3 },
      { startU: 0.70, endU: 1.01, fromPos: [4.2 * zMul, 3.4, 7.6 * zMul], toPos: [2.8 * zMul, 2.95, 6.0 * zMul], fromTarget: [-0.4, 2.0, -1.0], toTarget: [-0.4, 2.0, -1.0], fov: fDef },
    ];
  }
  if (variant === 'school_classroom' || variant === 'everyday_bedroom_office') {
    return [
      { startU: 0.0, endU: 0.36, fromPos: [-1.8 * zMul, 2.8, 6.2 * zMul], toPos: [-1.0 * zMul, 2.6, 4.8 * zMul], fromTarget: [0.0, 2.0, -1.6], toTarget: [0.0, 2.0, -1.6], fov: fDef },
      { startU: 0.36, endU: 0.70, fromPos: [1.6 * zMul, 2.3, 4.2 * zMul], toPos: [1.0 * zMul, 2.2, 3.4 * zMul], fromTarget: [0.0, 1.85, 0.5], toTarget: [0.0, 1.85, 0.5], fov: fDef - 3 },
      { startU: 0.70, endU: 1.01, fromPos: [3.8 * zMul, 3.0, 5.8 * zMul], toPos: [2.6 * zMul, 2.7, 4.8 * zMul], fromTarget: [0.0, 2.0, -0.8], toTarget: [0.0, 2.0, -0.8], fov: fDef },
    ];
  }
  // Clean 3-shot documentary framing for briefing room, street, jungle, temple
  return [
    { startU: 0.0, endU: 0.36, fromPos: [-2.4 * zMul, 3.1, 8.6 * zMul], toPos: [-1.4 * zMul, 2.8, 7.0 * zMul], fromTarget: [0, 1.8, 0.2], toTarget: [0, 1.8, 0.2], fov: fDef },
    { startU: 0.36, endU: 0.70, fromPos: [1.6 * zMul, 2.25, 4.8 * zMul], toPos: [1.1 * zMul, 2.18, 4.0 * zMul], fromTarget: [-0.5, 1.85, 0.8], toTarget: [-0.3, 1.85, 0.8], fov: fDef - 3 },
    { startU: 0.70, endU: 1.01, fromPos: [3.6 * zMul, 3.2, 8.2 * zMul], toPos: [2.2 * zMul, 2.8, 6.8 * zMul], fromTarget: [0, 1.8, 0.0], toTarget: [0, 1.8, 0.0], fov: fDef },
  ];
}
