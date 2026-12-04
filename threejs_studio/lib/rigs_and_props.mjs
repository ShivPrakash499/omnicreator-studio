/**
 * OMNI STUDIO — Procedural Three.js 3D Library (rigs_and_props.mjs)
 * Builds articulated Roblox R6/R15 characters, procedural textures, 3D callouts,
 * History/Documentary sets, ToppersLab 3D Science/Math Labs, Fern Noir, and Voxel sets.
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

export function createProceduralTextures(THREE) {
  const stoneTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#4e4841';
    ctx.fillRect(0, 0, w, h);
    const rows = 8;
    const cols = 4;
    const bh = h / rows;
    const bw = w / cols;
    for (let r = 0; r < rows; r++) {
      const offset = (r % 2) * (bw * 0.5);
      for (let c = -1; c <= cols; c++) {
        const shade = 65 + ((r * 37 + c * 53) & 31);
        ctx.fillStyle = `rgb(${shade + 8}, ${shade + 2}, ${shade - 4})`;
        ctx.fillRect(c * bw + offset + 2, r * bh + 2, bw - 4, bh - 4);
      }
    }
  }, 6, 6);

  const cobbleTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#2d2b29';
    ctx.fillRect(0, 0, w, h);
    for (let y = 0; y < 8; y++) {
      for (let x = 0; x < 8; x++) {
        const v = 54 + ((x * 29 + y * 47) % 34);
        ctx.fillStyle = `rgb(${v + 4}, ${v}, ${v - 2})`;
        ctx.beginPath();
        ctx.roundRect(x * 32 + 2 + ((y % 2) * 8) % 16, y * 32 + 2, 26, 26, 6);
        ctx.fill();
      }
    }
  }, 8, 8);

  const woodTex = makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = '#5c3a21';
    ctx.fillRect(0, 0, w, h);
    for (let i = 0; i < 6; i++) {
      const y = i * (h / 6);
      ctx.fillStyle = i % 2 === 0 ? '#654126' : '#53331c';
      ctx.fillRect(0, y + 2, w, h / 6 - 3);
      ctx.strokeStyle = 'rgba(20,10,4,0.35)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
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
    grd.addColorStop(0, '#d8be8d');
    grd.addColorStop(1, '#b8945c');
    ctx.fillStyle = grd;
    ctx.fillRect(0, 0, w, h);
    // Coastlines & strategic routes
    ctx.fillStyle = 'rgba(72, 118, 128, 0.35)';
    ctx.fillRect(0, 0, w, 90);
    ctx.fillRect(360, 280, 152, 232);
    ctx.strokeStyle = '#7c2d12';
    ctx.setLineDash([10, 6]);
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(60, 420);
    ctx.bezierCurveTo(150, 320, 260, 240, 390, 140);
    ctx.stroke();
    ctx.setLineDash([]);
    // Compass circle
    ctx.strokeStyle = '#3b2412';
    ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(95, 165, 36, 0, Math.PI * 2); ctx.stroke();
  });

  return { stoneTex, cobbleTex, woodTex, blueprintTex, parchmentTex };
}

export function createRobloxFaceTexture(THREE, expression = 'determined', skinColor = '#f1c27d') {
  return makeCanvasTexture(THREE, 256, 256, (ctx, w, h) => {
    ctx.fillStyle = skinColor;
    ctx.fillRect(0, 0, w, h);

    // Subtle cheek warmth
    ctx.fillStyle = 'rgba(220, 120, 95, 0.18)';
    ctx.beginPath(); ctx.arc(64, 154, 22, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.arc(192, 154, 22, 0, Math.PI * 2); ctx.fill();

    // Eyes
    ctx.fillStyle = '#14171f';
    const drawEye = (ex, ey, rY = 16) => {
      ctx.beginPath();
      ctx.ellipse(ex, ey, 11, rY, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ffffff';
      ctx.beginPath();
      ctx.arc(ex - 3, ey - 5, 3.8, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#14171f';
    };
    drawEye(88, 114, expression === 'surprised' ? 19 : 15);
    drawEye(168, 114, expression === 'surprised' ? 19 : 15);

    // Eyebrows
    ctx.strokeStyle = '#2b1b12';
    ctx.lineWidth = 7;
    ctx.lineCap = 'round';
    if (expression === 'serious' || expression === 'determined') {
      ctx.beginPath(); ctx.moveTo(64, 82); ctx.lineTo(106, 94); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(192, 82); ctx.lineTo(150, 94); ctx.stroke();
    } else if (expression === 'surprised') {
      ctx.beginPath(); ctx.moveTo(66, 80); ctx.lineTo(106, 74); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(190, 80); ctx.lineTo(150, 74); ctx.stroke();
    } else {
      ctx.beginPath(); ctx.moveTo(68, 86); ctx.lineTo(104, 84); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(152, 84); ctx.lineTo(188, 86); ctx.stroke();
    }

    // Mouth
    ctx.strokeStyle = '#231610';
    ctx.lineWidth = 6;
    ctx.beginPath();
    if (expression === 'happy') {
      ctx.arc(128, 154, 32, 0.15 * Math.PI, 0.85 * Math.PI);
      ctx.stroke();
    } else if (expression === 'surprised') {
      ctx.fillStyle = '#2b1010';
      ctx.beginPath(); ctx.ellipse(128, 174, 15, 20, 0, 0, Math.PI * 2); ctx.fill();
    } else if (expression === 'serious') {
      ctx.moveTo(100, 174); ctx.lineTo(156, 170); ctx.stroke();
    } else {
      ctx.arc(128, 160, 24, 0.1 * Math.PI, 0.72 * Math.PI);
      ctx.stroke();
    }
  });
}

export function createCalloutBillboard(THREE, text, accentHex = '#00d4aa', subLabel = '') {
  const display = String(text || '').trim().slice(0, 48);
  const sub = String(subLabel || '').trim().slice(0, 40);
  if (!display) return null;

  const tex = makeCanvasTexture(THREE, 768, 220, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(10, 14, 24, 0.88)';
    ctx.beginPath();
    ctx.roundRect(14, 14, w - 28, h - 28, 26);
    ctx.fill();

    ctx.strokeStyle = accentHex;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.roundRect(14, 14, w - 28, h - 28, 26);
    ctx.stroke();

    // Top accent bar
    ctx.fillStyle = accentHex;
    ctx.fillRect(42, 34, 68, 7);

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
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 1.2), mat);
  return mesh;
}

export function createRobloxCharacter(THREE, opts = {}) {
  const skinColor = opts.skinColor || '#f1c27d';
  const torsoColor = opts.torsoColor || '#1e3a8a';
  const limbColor = opts.limbColor || '#0f172a';
  const accentColor = opts.accentColor || '#f59e0b';
  const expression = opts.expression || 'determined';
  const headgear = opts.headgear || 'hair';
  const propType = opts.prop || 'none';
  const scale = Number(opts.scale || 1.0);

  const root = new THREE.Group();
  root.scale.setScalar(scale);

  const skinMat = new THREE.MeshStandardMaterial({ color: skinColor, roughness: 0.55, metalness: 0.05 });
  const torsoMat = new THREE.MeshStandardMaterial({ color: torsoColor, roughness: 0.45, metalness: 0.12 });
  const legMat = new THREE.MeshStandardMaterial({ color: limbColor, roughness: 0.6, metalness: 0.08 });
  const accentMat = new THREE.MeshStandardMaterial({ color: accentColor, roughness: 0.35, metalness: 0.45 });

  // Torso (centered at y = 1.65, height 1.1)
  const torso = new THREE.Mesh(new THREE.BoxGeometry(1.05, 1.1, 0.55), torsoMat);
  torso.position.set(0, 1.65, 0);
  torso.castShadow = true;
  torso.receiveShadow = true;
  root.add(torso);

  // Chest badge / sash
  const sash = new THREE.Mesh(new THREE.BoxGeometry(1.09, 0.16, 0.58), accentMat);
  sash.position.set(0, 1.32, 0);
  root.add(sash);

  // Head pivot at neck y = 2.22
  const headPivot = new THREE.Group();
  headPivot.position.set(0, 2.22, 0);
  const faceTex = createRobloxFaceTexture(THREE, expression, skinColor);
  const headSideMat = skinMat;
  const headFrontMat = new THREE.MeshStandardMaterial({ map: faceTex, roughness: 0.5 });
  const headGeo = new THREE.CylinderGeometry(0.42, 0.42, 0.72, 16);
  const headMesh = new THREE.Mesh(headGeo, [headSideMat, headSideMat, headSideMat]);
  headMesh.position.y = 0.38;
  headMesh.castShadow = true;
  headPivot.add(headMesh);

  // Front face plate (curved subtly forward)
  const facePlate = new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.62, 0.08), headFrontMat);
  facePlate.position.set(0, 0.38, 0.39);
  headPivot.add(facePlate);

  // Headgear
  if (headgear === 'crown') {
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
    const helm = new THREE.Mesh(new THREE.SphereGeometry(0.47, 16, 12, 0, Math.PI * 2, 0, Math.PI * 0.58), accentMat);
    helm.position.y = 0.52;
    headPivot.add(helm);
    const crest = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.26, 0.65), torsoMat);
    crest.position.set(0, 0.96, -0.04);
    headPivot.add(crest);
  } else if (headgear === 'turban') {
    const turb = new THREE.Mesh(new THREE.TorusGeometry(0.36, 0.16, 10, 18), accentMat);
    turb.rotation.x = Math.PI / 2;
    turb.position.y = 0.72;
    headPivot.add(turb);
    const topCap = new THREE.Mesh(new THREE.SphereGeometry(0.38, 12, 10), accentMat);
    topCap.position.y = 0.76;
    headPivot.add(topCap);
  } else if (headgear === 'glasses') {
    const hair = new THREE.Mesh(new THREE.BoxGeometry(0.86, 0.24, 0.86), legMat);
    hair.position.set(0, 0.72, -0.02);
    headPivot.add(hair);
    const frameMat = new THREE.MeshStandardMaterial({ color: '#0ea5e9', metalness: 0.7, roughness: 0.2 });
    const gL = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.15, 0.06), frameMat);
    gL.position.set(-0.16, 0.41, 0.45);
    const gR = gL.clone();
    gR.position.x = 0.16;
    headPivot.add(gL, gR);
  } else if (headgear === 'cap') {
    const dome = new THREE.Mesh(new THREE.BoxGeometry(0.88, 0.24, 0.88), accentMat);
    dome.position.set(0, 0.72, 0);
    const brim = new THREE.Mesh(new THREE.BoxGeometry(0.84, 0.06, 0.42), accentMat);
    brim.position.set(0, 0.62, 0.44);
    headPivot.add(dome, brim);
  } else {
    const hairMat = new THREE.MeshStandardMaterial({ color: '#1e1b18', roughness: 0.75 });
    const topHair = new THREE.Mesh(new THREE.BoxGeometry(0.88, 0.24, 0.88), hairMat);
    topHair.position.set(0, 0.72, -0.02);
    headPivot.add(topHair);
  }
  root.add(headPivot);

  // Arms pivoting at shoulder y = 2.12
  const makeArm = (side) => {
    const pivot = new THREE.Group();
    pivot.position.set(side * 0.76, 2.12, 0);
    const armMesh = new THREE.Mesh(new THREE.BoxGeometry(0.4, 1.05, 0.44), skinMat);
    armMesh.position.y = -0.45;
    armMesh.castShadow = true;
    const sleeve = new THREE.Mesh(new THREE.BoxGeometry(0.43, 0.42, 0.46), torsoMat);
    sleeve.position.y = -0.15;
    pivot.add(armMesh, sleeve);
    return pivot;
  };
  const leftArmPivot = makeArm(-1);
  const rightArmPivot = makeArm(1);
  root.add(leftArmPivot, rightArmPivot);

  // Held props attached cleanly to right hand
  let flameLight = null;
  if (propType === 'torch') {
    const stick = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.04, 0.9, 8), new THREE.MeshStandardMaterial({ color: '#5c3a21' }));
    stick.rotation.x = Math.PI / 2;
    stick.position.set(0, -0.95, 0.35);
    const flame = new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.36, 8), new THREE.MeshBasicMaterial({ color: '#ff8c1a' }));
    flame.rotation.x = Math.PI / 2;
    flame.position.set(0, -0.95, 0.85);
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
    scroll.rotation.z = Math.PI / 2;
    scroll.position.set(0, -0.96, 0.24);
    rightArmPivot.add(scroll);
  } else if (propType === 'pointer') {
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.035, 1.35, 8), new THREE.MeshStandardMaterial({ color: '#38bdf8', emissive: '#0284c7', emissiveIntensity: 0.7 }));
    rod.rotation.x = Math.PI / 2.2;
    rod.position.set(0, -0.9, 0.55);
    rightArmPivot.add(rod);
  } else if (propType === 'book') {
    const book = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.12, 0.58), accentMat);
    book.position.set(0, -0.95, 0.25);
    rightArmPivot.add(book);
  }

  // Legs pivoting at hip y = 1.1
  const makeLeg = (side) => {
    const pivot = new THREE.Group();
    pivot.position.set(side * 0.27, 1.1, 0);
    const legMesh = new THREE.Mesh(new THREE.BoxGeometry(0.46, 1.08, 0.5), legMat);
    legMesh.position.y = -0.54;
    legMesh.castShadow = true;
    legMesh.receiveShadow = true;
    pivot.add(legMesh);
    return pivot;
  };
  const leftLegPivot = makeLeg(-1);
  const rightLegPivot = makeLeg(1);
  root.add(leftLegPivot, rightLegPivot);

  return {
    root,
    torso,
    headPivot,
    leftArmPivot,
    rightArmPivot,
    leftLegPivot,
    rightLegPivot,
    flameLight,
    basePos: new THREE.Vector3(),
    baseRotY: 0,
  };
}

export function animateRobloxCharacter(rig, t, action = 'talk_gesture', phaseOffset = 0) {
  const s = t + phaseOffset;
  if (rig.flameLight) {
    rig.flameLight.intensity = 3.0 + Math.sin(t * 14 + phaseOffset) * 0.8 + Math.cos(t * 23) * 0.4;
  }

  // Reset subtle joints
  rig.headPivot.rotation.set(0, 0, 0);
  rig.leftArmPivot.rotation.set(0, 0, 0);
  rig.rightArmPivot.rotation.set(0, 0, 0);
  rig.leftLegPivot.rotation.set(0, 0, 0);
  rig.rightLegPivot.rotation.set(0, 0, 0);

  if (action === 'walk' || action === 'march') {
    const spd = action === 'march' ? 6.5 : 4.6;
    const sw = Math.sin(s * spd) * 0.65;
    rig.leftLegPivot.rotation.x = sw;
    rig.rightLegPivot.rotation.x = -sw;
    rig.leftArmPivot.rotation.x = -sw * 0.8;
    rig.rightArmPivot.rotation.x = sw * 0.7;
    rig.root.position.y = rig.basePos.y + Math.abs(Math.sin(s * spd)) * 0.08;
    rig.headPivot.rotation.y = Math.sin(s * 1.4) * 0.14;
  } else if (action === 'point_explain') {
    rig.rightArmPivot.rotation.x = -1.25 + Math.sin(s * 3.0) * 0.14;
    rig.rightArmPivot.rotation.z = -0.18;
    rig.leftArmPivot.rotation.x = -0.3 + Math.cos(s * 2.5) * 0.2;
    rig.headPivot.rotation.y = Math.sin(s * 1.8) * 0.22;
    rig.headPivot.rotation.x = Math.sin(s * 3.0) * 0.06;
  } else if (action === 'hero_stance') {
    rig.rightArmPivot.rotation.x = -1.1 + Math.sin(s * 2.0) * 0.08;
    rig.leftArmPivot.rotation.z = 0.2;
    rig.headPivot.rotation.y = Math.sin(s * 1.2) * 0.15;
    rig.root.position.y = rig.basePos.y + Math.sin(s * 2.2) * 0.03;
  } else if (action === 'shock_react') {
    rig.leftArmPivot.rotation.x = -2.1 + Math.sin(s * 6) * 0.15;
    rig.rightArmPivot.rotation.x = -2.1 - Math.sin(s * 6) * 0.15;
    rig.headPivot.rotation.x = -0.18;
    rig.root.position.y = rig.basePos.y + Math.abs(Math.sin(s * 5)) * 0.16;
  } else {
    // talk_gesture
    rig.leftArmPivot.rotation.x = -0.35 + Math.sin(s * 3.6) * 0.28;
    rig.rightArmPivot.rotation.x = -0.55 + Math.cos(s * 3.1) * 0.34;
    rig.headPivot.rotation.y = Math.sin(s * 2.1) * 0.18;
    rig.headPivot.rotation.x = Math.sin(s * 3.8) * 0.07;
  }
}

export function buildRobloxHistoryScene(THREE, scene, spec, tex) {
  const variant = spec.set_variant || 'ancient_temple';
  const palette = spec.palette || ['#d97706', '#991b1b', '#0f172a', '#fbbf24'];
  const animHooks = [];

  scene.background = new THREE.Color(variant === 'town_street' ? '#1e293b' : '#120d16');
  scene.fog = new THREE.FogExp2(scene.background.getHex(), variant === 'battlefield_fortress' ? 0.022 : 0.018);

  const hemi = new THREE.HemisphereLight('#ffd599', '#1e1b2e', 0.9);
  scene.add(hemi);

  const sun = new THREE.DirectionalLight('#ffcf87', 1.9);
  sun.position.set(14, 22, 12);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.camera.near = 1;
  sun.shadow.camera.far = 65;
  sun.shadow.camera.left = -22;
  sun.shadow.camera.right = 22;
  sun.shadow.camera.top = 22;
  sun.shadow.camera.bottom = -22;
  scene.add(sun);

  const groundMat = new THREE.MeshStandardMaterial({
    map: variant === 'war_room_map' ? tex.woodTex : (variant === 'town_street' ? tex.cobbleTex : tex.stoneTex),
    roughness: 0.85,
  });
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), groundMat);
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  const stoneMat = new THREE.MeshStandardMaterial({ map: tex.stoneTex, roughness: 0.78 });
  const goldMat = new THREE.MeshStandardMaterial({ color: palette[3] || '#fbbf24', metalness: 0.75, roughness: 0.25 });
  const roofMat = new THREE.MeshStandardMaterial({ color: palette[1] || '#991b1b', roughness: 0.55 });
  const woodMat = new THREE.MeshStandardMaterial({ map: tex.woodTex, roughness: 0.7 });

  if (variant === 'war_room_map') {
    // Strategic war table with holographic 3D map blocks & surrounding chairs/banners
    const tableBase = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.95, 4.4), woodMat);
    tableBase.position.set(0, 0.48, 0);
    tableBase.castShadow = true; tableBase.receiveShadow = true;
    scene.add(tableBase);

    const mapBoard = new THREE.Mesh(new THREE.PlaneGeometry(6.6, 3.9), new THREE.MeshStandardMaterial({ map: tex.parchmentTex, roughness: 0.65 }));
    mapBoard.rotation.x = -Math.PI / 2;
    mapBoard.position.set(0, 0.97, 0);
    scene.add(mapBoard);

    // 3D miniature fortresses / pins on map
    for (let i = 0; i < 7; i++) {
      const mini = new THREE.Mesh(
        new THREE.ConeGeometry(0.18, 0.55, 6),
        new THREE.MeshStandardMaterial({ color: i % 2 === 0 ? '#ef4444' : '#3b82f6', emissive: i % 2 === 0 ? '#7f1d1d' : '#1e3a8a', emissiveIntensity: 0.6 })
      );
      mini.position.set(-2.2 + i * 0.75, 1.25, Math.sin(i * 1.3) * 1.1);
      scene.add(mini);
    }

    // Room backdrop walls & tall torches
    const wall = new THREE.Mesh(new THREE.BoxGeometry(22, 8, 0.6), stoneMat);
    wall.position.set(0, 4, -7);
    scene.add(wall);
  } else if (variant === 'town_street') {
    // Viral "In This Town" Roblox street with stylized houses, street lamps & road
    const road = new THREE.Mesh(new THREE.BoxGeometry(7.2, 0.08, 60), new THREE.MeshStandardMaterial({ color: '#1f2937', roughness: 0.9 }));
    road.position.y = 0.04;
    road.receiveShadow = true;
    scene.add(road);

    const houseColors = ['#ef4444', '#3b82f6', '#eab308', '#10b981', '#8b5cf6', '#f97316'];
    for (let i = 0; i < 6; i++) {
      const side = i % 2 === 0 ? -1 : 1;
      const z = -12 + Math.floor(i / 2) * 8;
      const hMat = new THREE.MeshStandardMaterial({ color: houseColors[i], roughness: 0.6 });
      const body = new THREE.Mesh(new THREE.BoxGeometry(5.2, 4.2, 5.4), hMat);
      body.position.set(side * 6.8, 2.1, z);
      body.castShadow = true; body.receiveShadow = true;
      const roof = new THREE.Mesh(new THREE.ConeGeometry(4.2, 2.2, 4), roofMat);
      roof.rotation.y = Math.PI / 4;
      roof.position.set(side * 6.8, 5.2, z);
      scene.add(body, roof);

      // Glowing windows
      const win = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.1, 0.15), new THREE.MeshBasicMaterial({ color: '#fde68a' }));
      win.position.set(side * 4.15, 2.5, z);
      win.rotation.y = Math.PI / 2;
      scene.add(win);
    }
  } else if (variant === 'battlefield_fortress') {
    // Fortress crenellated wall + watchtowers + banners
    const mainWall = new THREE.Mesh(new THREE.BoxGeometry(24, 5.2, 2.2), stoneMat);
    mainWall.position.set(0, 2.6, -8.5);
    mainWall.castShadow = true;
    scene.add(mainWall);
    for (let x = -10; x <= 10; x += 2.2) {
      const merlon = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.0, 2.3), stoneMat);
      merlon.position.set(x, 5.6, -8.5);
      scene.add(merlon);
    }
    for (const sx of [-9, 9]) {
      const tower = new THREE.Mesh(new THREE.CylinderGeometry(2.0, 2.2, 8.2, 10), stoneMat);
      tower.position.set(sx, 4.1, -8.5);
      tower.castShadow = true;
      const topCone = new THREE.Mesh(new THREE.ConeGeometry(2.5, 2.4, 10), roofMat);
      topCone.position.set(sx, 9.2, -8.5);
      scene.add(tower, topCone);
    }
  } else {
    // ancient_temple or throne_palace: stepped pyramid/dais + colonnade + golden shrine/throne
    for (let step = 0; step < 3; step++) {
      const dais = new THREE.Mesh(new THREE.BoxGeometry(12 - step * 2.2, 0.45, 9 - step * 1.6), stoneMat);
      dais.position.set(0, 0.225 + step * 0.45, -4.5);
      dais.receiveShadow = true; dais.castShadow = true;
      scene.add(dais);
    }
    for (const sx of [-4.2, -2.1, 2.1, 4.2]) {
      const col = new THREE.Mesh(new THREE.CylinderGeometry(0.36, 0.44, 6.2, 12), stoneMat);
      col.position.set(sx, 3.6, -5.5);
      col.castShadow = true;
      scene.add(col);
    }
    const shrine = new THREE.Mesh(new THREE.BoxGeometry(2.4, 3.0, 1.8), goldMat);
    shrine.position.set(0, 2.8, -6.2);
    shrine.castShadow = true;
    scene.add(shrine);

    // Pedestal fire braziers
    for (const bx of [-3.4, 3.4]) {
      const bowl = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 0.3, 1.1, 8), stoneMat);
      bowl.position.set(bx, 0.55, -1.5);
      const fire = new THREE.Mesh(new THREE.ConeGeometry(0.42, 0.9, 8), new THREE.MeshBasicMaterial({ color: '#ff7b1c' }));
      fire.position.set(bx, 1.4, -1.5);
      const bLight = new THREE.PointLight('#ff8426', 6, 15);
      bLight.position.set(bx, 2.1, -1.5);
      scene.add(bowl, fire, bLight);
      animHooks.push((t) => {
        fire.scale.y = 0.85 + Math.sin(t * 14 + bx) * 0.25;
        bLight.intensity = 5.5 + Math.sin(t * 11 + bx) * 1.5;
      });
    }
  }

  // Atmospheric floating embers
  const pCount = 90;
  const pGeo = new THREE.BufferGeometry();
  const pPos = new Float32Array(pCount * 3);
  for (let i = 0; i < pCount; i++) {
    pPos[i * 3] = (Math.random() - 0.5) * 24;
    pPos[i * 3 + 1] = Math.random() * 8 + 0.5;
    pPos[i * 3 + 2] = (Math.random() - 0.5) * 22;
  }
  pGeo.setAttribute('position', new THREE.BufferAttribute(pPos, 3));
  const pMat = new THREE.PointsMaterial({ color: '#fbbf24', size: 0.14, transparent: true, opacity: 0.78 });
  const embers = new THREE.Points(pGeo, pMat);
  scene.add(embers);
  animHooks.push((t, dt) => {
    const arr = pGeo.attributes.position.array;
    for (let i = 0; i < pCount; i++) {
      arr[i * 3 + 1] += dt * 0.85;
      arr[i * 3] += Math.sin(t * 1.5 + i) * dt * 0.25;
      if (arr[i * 3 + 1] > 9.5) arr[i * 3 + 1] = 0.5;
    }
    pGeo.attributes.position.needsUpdate = true;
  });

  // Cast Roblox Characters
  const charSpecs = Array.isArray(spec.characters) && spec.characters.length > 0
    ? spec.characters
    : [
        { role: 'narrator', torsoColor: palette[0] || '#b45309', accentColor: palette[3] || '#fbbf24', headgear: 'crown', prop: 'scroll', expression: 'determined', action: 'talk_gesture', x: -1.4, z: 0.8, rotY: 0.35 },
        { role: 'commander', torsoColor: palette[1] || '#991b1b', accentColor: '#e2e8f0', headgear: 'helmet', prop: 'spear', expression: 'serious', action: 'hero_stance', x: 1.6, z: 0.4, rotY: -0.45 },
      ];

  const chars = charSpecs.slice(0, 4).map((cs, idx) => {
    const rig = createRobloxCharacter(THREE, cs);
    const startX = Number(cs.x ?? (idx === 0 ? -1.2 : 1.5));
    const startZ = Number(cs.z ?? (variant === 'war_room_map' ? (idx % 2 === 0 ? 2.7 : -2.7) : 0.6));
    rig.basePos.set(startX, 0, startZ);
    rig.root.position.copy(rig.basePos);
    rig.baseRotY = Number(cs.rotY ?? (idx === 0 ? 0.3 : -0.35));
    rig.root.rotation.y = rig.baseRotY;
    scene.add(rig.root);
    return { rig, action: cs.action || (idx === 0 ? 'talk_gesture' : 'march'), offset: idx * 1.7, movePath: cs.action === 'walk' || cs.action === 'march' };
  });

  // Callout label
  if (spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, palette[3] || '#fbbf24', spec.chapter_label || 'HISTORY');
    if (bb) {
      bb.position.set(0, 4.1, -0.4);
      scene.add(bb);
      animHooks.push((t) => {
        bb.position.y = 4.1 + Math.sin(t * 2.1) * 0.1;
      });
    }
  }

  return (t, dt) => {
    for (const h of animHooks) h(t, dt);
    for (const c of chars) {
      if (c.movePath) {
        c.rig.root.position.z = c.rig.basePos.z + Math.sin(t * 0.7 + c.offset) * 1.4;
      }
      animateRobloxCharacter(c.rig, t, c.action, c.offset);
    }
  };
}

export function buildToppersLab3DScene(THREE, scene, spec, tex) {
  const variant = spec.set_variant || 'optics_mirror_lens';
  const accent = (spec.palette && spec.palette[0]) || '#00d4aa';
  const secondary = (spec.palette && spec.palette[1]) || '#38bdf8';
  const animHooks = [];

  scene.background = new THREE.Color('#070b14');
  scene.fog = new THREE.FogExp2('#070b14', 0.015);

  scene.add(new THREE.HemisphereLight('#a5f3fc', '#0f172a', 1.1));
  const keyLight = new THREE.DirectionalLight('#ffffff', 2.0);
  keyLight.position.set(8, 16, 12);
  keyLight.castShadow = true;
  scene.add(keyLight);

  const cyanLight = new THREE.PointLight(accent, 5, 22);
  cyanLight.position.set(-4, 5, 4);
  scene.add(cyanLight);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(70, 70),
    new THREE.MeshStandardMaterial({ map: tex.blueprintTex, roughness: 0.45, metalness: 0.25 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);

  const stageGroup = new THREE.Group();
  stageGroup.position.set(0, 2.1, -0.8);
  scene.add(stageGroup);

  if (variant === 'optics_mirror_lens') {
    // 3D Principal Axis + Concave Spherical Mirror + Glowing Focus/Center + Animated Light Rays!
    const axis = new THREE.Mesh(
      new THREE.CylinderGeometry(0.03, 0.03, 10.5, 8),
      new THREE.MeshBasicMaterial({ color: '#64748b' })
    );
    axis.rotation.z = Math.PI / 2;
    stageGroup.add(axis);

    // Curved Concave Mirror arc built from torus-like curve / spheres strip
    const mirrorGroup = new THREE.Group();
    mirrorGroup.position.x = 3.2;
    const mirrorMat = new THREE.MeshStandardMaterial({ color: '#94a3b8', metalness: 0.95, roughness: 0.08 });
    const backMat = new THREE.MeshStandardMaterial({ color: '#475569', roughness: 0.8 });
    for (let i = -8; i <= 8; i++) {
      const ang = (i / 8) * 0.65;
      const r = 3.2;
      const seg = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.34, 1.3), mirrorMat);
      seg.position.set(r - Math.cos(ang) * r, Math.sin(ang) * r, 0);
      seg.rotation.z = -ang;
      const back = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.34, 1.32), backMat);
      back.position.set(seg.position.x + Math.cos(ang) * 0.1, seg.position.y - Math.sin(ang) * 0.1, 0);
      back.rotation.z = -ang;
      mirrorGroup.add(seg, back);
    }
    stageGroup.add(mirrorGroup);

    // Glowing nodes P, F, C
    const addNode = (x, col) => {
      const m = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 16), new THREE.MeshBasicMaterial({ color: col }));
      m.position.set(x, 0, 0);
      stageGroup.add(m);
    };
    addNode(3.2, '#ffffff');   // Pole P
    addNode(1.6, '#fbbf24');   // Focus F
    addNode(0.0, '#f43f5e');   // Center C

    // Object arrow (upright glowing emerald) at x = -1.6
    const objArrow = new THREE.Group();
    objArrow.position.set(-1.6, 0, 0);
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 1.35, 10), new THREE.MeshBasicMaterial({ color: '#00d4aa' }));
    stem.position.y = 0.68;
    const head = new THREE.Mesh(new THREE.ConeGeometry(0.16, 0.35, 10), new THREE.MeshBasicMaterial({ color: '#00d4aa' }));
    head.position.y = 1.48;
    objArrow.add(stem, head);
    stageGroup.add(objArrow);

    // Animated light rays (top parallel -> through F; through C -> back)
    const rayMat1 = new THREE.MeshBasicMaterial({ color: '#facc15' });
    const rayMat2 = new THREE.MeshBasicMaterial({ color: '#38bdf8' });
    const incRay = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 4.7, 8), rayMat1);
    incRay.rotation.z = Math.PI / 2;
    incRay.position.set(0.75, 1.48, 0);

    const refRay = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, 5.2, 8), rayMat2);
    refRay.position.set(1.2, 0.1, 0);
    refRay.rotation.z = Math.atan2(1.48, 3.15 - 1.6) + Math.PI / 2;

    const pulsePhoton = new THREE.Mesh(new THREE.SphereGeometry(0.11, 12, 12), new THREE.MeshBasicMaterial({ color: '#ffffff' }));
    stageGroup.add(incRay, refRay, pulsePhoton);

    // Real inverted image arrow formed beyond C
    const imgArrow = new THREE.Group();
    imgArrow.position.set(-2.5, 0, 0);
    const iStem = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 1.85, 10), new THREE.MeshBasicMaterial({ color: '#f97316' }));
    iStem.position.y = -0.92;
    const iHead = new THREE.Mesh(new THREE.ConeGeometry(0.15, 0.32, 10), new THREE.MeshBasicMaterial({ color: '#f97316' }));
    iHead.rotation.z = Math.PI;
    iHead.position.y = -1.92;
    imgArrow.add(iStem, iHead);
    stageGroup.add(imgArrow);

    animHooks.push((t) => {
      const u = (t * 0.55) % 1;
      if (u < 0.5) {
        const k = u / 0.5;
        pulsePhoton.position.set(-1.6 + k * 4.7, 1.48, 0);
      } else {
        const k = (u - 0.5) / 0.5;
        pulsePhoton.position.set(3.1 - k * 5.6, 1.48 - k * 3.4, 0);
      }
      objArrow.position.x = -1.6 + Math.sin(t * 1.1) * 0.25;
    });
  } else if (variant === 'atom_quantum') {
    const nucleus = new THREE.Group();
    for (let i = 0; i < 12; i++) {
      const sph = new THREE.Mesh(
        new THREE.SphereGeometry(0.22, 14, 14),
        new THREE.MeshStandardMaterial({ color: i % 2 === 0 ? '#ef4444' : '#3b82f6', emissive: i % 2 === 0 ? '#991b1b' : '#1e40af', emissiveIntensity: 0.45 })
      );
      const phi = (i / 12) * Math.PI * 2;
      sph.position.set(Math.cos(phi) * 0.24, Math.sin(i * 1.7) * 0.2, Math.sin(phi) * 0.24);
      nucleus.add(sph);
    }
    stageGroup.add(nucleus);

    const orbits = [];
    for (let o = 0; o < 3; o++) {
      const grp = new THREE.Group();
      grp.rotation.set(o * 0.85, o * 1.1, 0.4);
      const ring = new THREE.Mesh(new THREE.TorusGeometry(2.2 + o * 0.5, 0.025, 8, 64), new THREE.MeshBasicMaterial({ color: secondary }));
      const electron = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 14), new THREE.MeshBasicMaterial({ color: accent }));
      grp.add(ring, electron);
      stageGroup.add(grp);
      orbits.push({ grp, electron, r: 2.2 + o * 0.5, spd: 2.2 + o * 0.8 });
    }
    animHooks.push((t) => {
      nucleus.rotation.y = t * 0.9;
      for (const o of orbits) {
        const a = t * o.spd;
        o.electron.position.set(Math.cos(a) * o.r, Math.sin(a) * o.r, 0);
      }
    });
  } else if (variant === 'dna_biology') {
    const helix = new THREE.Group();
    const pairs = 14;
    for (let i = 0; i < pairs; i++) {
      const y = (i - pairs / 2) * 0.34;
      const a = i * 0.52;
      const r = 1.05;
      const b1 = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 12), new THREE.MeshStandardMaterial({ color: '#00d4aa', emissive: '#065f46', emissiveIntensity: 0.5 }));
      const b2 = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 12), new THREE.MeshStandardMaterial({ color: '#f43f5e', emissive: '#881337', emissiveIntensity: 0.5 }));
      b1.position.set(Math.cos(a) * r, y, Math.sin(a) * r);
      b2.position.set(-Math.cos(a) * r, y, -Math.sin(a) * r);
      const bridge = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, r * 2, 8), new THREE.MeshStandardMaterial({ color: '#cbd5e1' }));
      bridge.position.set(0, y, 0);
      bridge.rotation.z = Math.PI / 2;
      bridge.rotation.y = -a;
      helix.add(b1, b2, bridge);
    }
    stageGroup.add(helix);
    animHooks.push((t) => {
      helix.rotation.y = t * 1.1;
      helix.rotation.z = 0.22;
    });
  } else if (variant === 'mechanics_forces') {
    const gears = [];
    const makeGear = (x, r, teeth, col, dir) => {
      const g = new THREE.Group();
      g.position.set(x, 0, 0);
      const disc = new THREE.Mesh(new THREE.CylinderGeometry(r, r, 0.28, 24), new THREE.MeshStandardMaterial({ color: col, metalness: 0.7, roughness: 0.25 }));
      disc.rotation.x = Math.PI / 2;
      g.add(disc);
      for (let i = 0; i < teeth; i++) {
        const a = (i / teeth) * Math.PI * 2;
        const tMesh = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.32, 0.3), new THREE.MeshStandardMaterial({ color: col, metalness: 0.7, roughness: 0.25 }));
        tMesh.position.set(Math.cos(a) * (r + 0.1), Math.sin(a) * (r + 0.1), 0);
        tMesh.rotation.z = a;
        g.add(tMesh);
      }
      stageGroup.add(g);
      gears.push({ g, dir });
    };
    makeGear(-1.45, 1.35, 12, '#00d4aa', 1);
    makeGear(1.38, 1.05, 10, '#f59e0b', -1.25);
    animHooks.push((t) => {
      for (const item of gears) item.g.rotation.z = t * 1.4 * item.dir;
    });
  } else {
    // math_graph_3d or solar_gravity
    const bars = [];
    for (let ix = -3; ix <= 3; ix++) {
      for (let iz = -2; iz <= 2; iz++) {
        const h = 0.8 + ((Math.abs(ix) + Math.abs(iz)) % 3) * 0.65;
        const bar = new THREE.Mesh(
          new THREE.BoxGeometry(0.42, h, 0.42),
          new THREE.MeshStandardMaterial({ color: ix % 2 === 0 ? accent : secondary, emissive: '#0c4a6e', emissiveIntensity: 0.35, roughness: 0.3 })
        );
        bar.position.set(ix * 0.72, h / 2 - 1.2, iz * 0.72);
        stageGroup.add(bar);
        bars.push({ bar, ix, iz, baseH: h });
      }
    }
    animHooks.push((t) => {
      for (const b of bars) {
        const s = 0.65 + 0.55 * (0.5 + 0.5 * Math.sin(t * 2.8 + b.ix * 0.7 + b.iz * 0.5));
        b.bar.scale.y = s;
        b.bar.position.y = -1.2 + (b.baseH * s) / 2;
      }
    });
  }

  // Add ToppersLab presenter avatar standing beside the 3D hologram
  const presenter = createRobloxCharacter(THREE, {
    torsoColor: '#0f766e',
    limbColor: '#0f172a',
    accentColor: '#00d4aa',
    headgear: 'glasses',
    prop: 'pointer',
    expression: 'happy',
    scale: 0.92,
  });
  presenter.basePos.set(-4.3, 0, 1.6);
  presenter.root.position.copy(presenter.basePos);
  presenter.root.rotation.y = 0.55;
  scene.add(presenter.root);

  if (spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, accent, spec.chapter_label || 'TOPPERSLAB 3D');
    if (bb) {
      bb.position.set(0.3, 4.45, -0.5);
      scene.add(bb);
      animHooks.push((t) => {
        bb.position.y = 4.45 + Math.sin(t * 2.0) * 0.08;
      });
    }
  }

  return (t, dt) => {
    for (const h of animHooks) h(t, dt);
    animateRobloxCharacter(presenter, t, 'point_explain', 0.3);
  };
}

export function buildFernNoir3DScene(THREE, scene, spec, tex) {
  scene.background = new THREE.Color('#090a10');
  scene.fog = new THREE.FogExp2('#090a10', 0.028);

  scene.add(new THREE.HemisphereLight('#64748b', '#020617', 0.65));
  const spot = new THREE.SpotLight('#e2e8f0', 40, 35, Math.PI / 5, 0.45, 1.2);
  spot.position.set(4, 12, 6);
  spot.castShadow = true;
  scene.add(spot);

  const rim = new THREE.PointLight('#ef4444', 6, 18);
  rim.position.set(-5, 3, -3);
  scene.add(rim);

  const ground = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.MeshStandardMaterial({ map: tex.cobbleTex, roughness: 0.4, metalness: 0.25 }));
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  // Noir skyscrapers silhouette + evidence desk
  const bMat = new THREE.MeshStandardMaterial({ color: '#111827', roughness: 0.7 });
  for (let i = -3; i <= 3; i++) {
    const h = 4 + ((Math.abs(i) * 3 + 2) % 7);
    const b = new THREE.Mesh(new THREE.BoxGeometry(2.6, h, 2.4), bMat);
    b.position.set(i * 3.4, h / 2, -9 - (i % 2) * 2);
    scene.add(b);
  }

  const investigator = createRobloxCharacter(THREE, {
    torsoColor: '#1f2937',
    limbColor: '#030712',
    accentColor: '#dc2626',
    headgear: 'cap',
    prop: 'torch',
    expression: 'serious',
  });
  investigator.basePos.set(0, 0, 1.2);
  investigator.root.position.copy(investigator.basePos);
  scene.add(investigator.root);

  if (spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, '#ef4444', spec.chapter_label || 'CASE FILE');
    if (bb) {
      bb.position.set(0, 4.1, 0);
      scene.add(bb);
    }
  }

  return (t) => {
    animateRobloxCharacter(investigator, t, 'walk', 0);
  };
}

export function buildVoxelExplainer3DScene(THREE, scene, spec, tex) {
  scene.background = new THREE.Color('#0f172a');
  scene.fog = new THREE.Fog('#0f172a', 18, 52);

  scene.add(new THREE.HemisphereLight('#ffffff', '#334155', 1.2));
  const dir = new THREE.DirectionalLight('#fff7ed', 1.8);
  dir.position.set(10, 16, 10);
  dir.castShadow = true;
  scene.add(dir);

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.MeshStandardMaterial({ map: tex.blueprintTex, roughness: 0.7 }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  scene.add(floor);

  const colors = ['#00d4aa', '#38bdf8', '#f59e0b', '#ec4899', '#a855f7'];
  const voxels = [];
  for (let x = -2; x <= 2; x++) {
    for (let z = -2; z <= 2; z++) {
      const hCount = 1 + ((Math.abs(x) + Math.abs(z)) % 3);
      for (let y = 0; y < hCount; y++) {
        const cube = new THREE.Mesh(
          new THREE.BoxGeometry(0.92, 0.92, 0.92),
          new THREE.MeshStandardMaterial({ color: colors[(Math.abs(x + z + y)) % colors.length], roughness: 0.35 })
        );
        cube.position.set(x * 1.1, 0.5 + y * 1.0, z * 1.1 - 1.5);
        cube.castShadow = true;
        scene.add(cube);
        voxels.push({ cube, baseY: cube.position.y, delay: (x + z + 4) * 0.15 });
      }
    }
  }

  if (spec.callout) {
    const bb = createCalloutBillboard(THREE, spec.callout, '#38bdf8', spec.chapter_label || 'EXPLAINED');
    if (bb) {
      bb.position.set(0, 4.3, -1.0);
      scene.add(bb);
    }
  }

  return (t) => {
    for (const v of voxels) {
      v.cube.position.y = v.baseY + Math.sin(t * 2.5 + v.delay) * 0.12;
      v.cube.rotation.y = Math.sin(t * 0.8 + v.delay) * 0.12;
    }
  };
}

export function updateCameraRig(camera, t, duration, shotType = 'slow_orbit', targetVec) {
  const u = Math.max(0, Math.min(1, t / Math.max(1, duration)));
  const tgt = targetVec;

  if (shotType === 'dolly_in') {
    camera.position.set(Math.sin(u * 0.8) * 1.1, 2.9 - u * 0.35, 9.6 - u * 3.4);
  } else if (shotType === 'low_angle_push') {
    camera.position.set(-1.6 + u * 2.4, 1.35 + u * 0.5, 7.8 - u * 2.2);
  } else if (shotType === 'crane_reveal') {
    camera.position.set(Math.sin(u * 1.1) * 2.2, 6.2 - u * 2.6, 10.5 - u * 2.0);
  } else if (shotType === 'pan_tracking') {
    camera.position.set(-4.2 + u * 8.4, 3.0, 8.8);
  } else if (shotType === 'isometric_float') {
    const ang = 0.65 + u * 0.55;
    camera.position.set(Math.sin(ang) * 9.8, 5.4 + Math.sin(u * Math.PI) * 0.6, Math.cos(ang) * 9.8);
  } else {
    // slow_orbit
    const ang = -0.35 + u * 0.72;
    const rad = 9.0 - u * 0.9;
    camera.position.set(Math.sin(ang) * rad, 3.1 + Math.sin(u * Math.PI) * 0.45, Math.cos(ang) * rad);
  }
  camera.lookAt(tgt);
}
