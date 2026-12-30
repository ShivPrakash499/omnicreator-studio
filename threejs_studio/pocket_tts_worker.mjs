// OmniCreator Studio — Batch-Capable Local Kyutai Pocket TTS ONNX CPU Worker (Tier 4 · EN, FR, ES, PT, IT, DE)
// Uses local onnxruntime-node + pure-JS SentencePiece Unigram tokenizer (zero PyTorch or cmake deps on Intel Mac!).
// Supports zero-shot voice cloning from any 24kHz mono WAV reference (or bundle reference_sample.wav).
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const jobPath = process.argv[2];
if (!jobPath) {
  console.error("Usage: node pocket_tts_worker.mjs <job.json>");
  process.exit(2);
}

const job = JSON.parse(fs.readFileSync(jobPath, "utf8"));

function loadOrt() {
  const candidates = [];
  if (job.ort_module) candidates.push(job.ort_module);
  candidates.push(
    path.join(os.homedir(), ".flow-mcp", "kokoro-engine-1.2.1", "node_modules", "onnxruntime-node"),
    "onnxruntime-node"
  );
  for (const cand of candidates) {
    try {
      return require(cand);
    } catch {}
  }
  throw new Error("Could not load onnxruntime-node from ~/.flow-mcp/kokoro-engine-1.2.1 or global node_modules.");
}

const ort = loadOrt();

// ---------------------------------------------------------------------------
// Minimal Pure-JS Protobuf Reader for SentencePiece `tokenizer.model`
// ---------------------------------------------------------------------------
function readVarint(buf, pos) {
  let val = 0n;
  let shift = 0n;
  while (pos < buf.length) {
    const b = BigInt(buf[pos++]);
    val |= (b & 0x7fn) << shift;
    if ((b & 0x80n) === 0n) break;
    shift += 7n;
  }
  return [Number(val), pos];
}

function parseSentencePieceModel(modelPath) {
  const buf = fs.readFileSync(modelPath);
  const pieces = [];
  const pieceToId = new Map();
  const byteToId = new Map();
  let unkId = 0;

  let pos = 0;
  while (pos < buf.length) {
    const [tag, p1] = readVarint(buf, pos);
    pos = p1;
    const field = tag >> 3;
    const wire = tag & 7;
    if (field === 1 && wire === 2) {
      const [len, p2] = readVarint(buf, pos);
      const end = p2 + len;
      let spPos = p2;
      let pieceStr = "";
      let score = -10.0;
      let spType = 1; // NORMAL
      while (spPos < end) {
        const [st, s1] = readVarint(buf, spPos);
        spPos = s1;
        const sf = st >> 3;
        const sw = st & 7;
        if (sf === 1 && sw === 2) {
          const [slen, s2] = readVarint(buf, spPos);
          pieceStr = buf.subarray(s2, s2 + slen).toString("utf8");
          spPos = s2 + slen;
        } else if (sf === 2 && sw === 5) {
          score = buf.readFloatLE(spPos);
          spPos += 4;
        } else if (sf === 3 && sw === 0) {
          const [tv, s2] = readVarint(buf, spPos);
          spType = tv;
          spPos = s2;
        } else if (sw === 0) {
          [, spPos] = readVarint(buf, spPos);
        } else if (sw === 1) {
          spPos += 8;
        } else if (sw === 2) {
          const [skip, s2] = readVarint(buf, spPos);
          spPos = s2 + skip;
        } else if (sw === 5) {
          spPos += 4;
        } else {
          break;
        }
      }
      const id = pieces.length;
      pieces.push({ piece: pieceStr, score, type: spType });
      if (spType === 2) unkId = id;
      if (spType === 6) {
        const m = /^<0x([0-9A-Fa-f]{2})>$/.exec(pieceStr);
        if (m) byteToId.set(parseInt(m[1], 16), id);
      } else if (spType === 1 || spType === 4) {
        pieceToId.set(pieceStr, id);
      }
      pos = end;
    } else if (wire === 0) {
      [, pos] = readVarint(buf, pos);
    } else if (wire === 1) {
      pos += 8;
    } else if (wire === 2) {
      const [len, p2] = readVarint(buf, pos);
      pos = p2 + len;
    } else if (wire === 5) {
      pos += 4;
    } else {
      break;
    }
  }

  let maxPieceLen = 1;
  for (const k of pieceToId.keys()) {
    if (k.length > maxPieceLen) maxPieceLen = k.length;
  }

  function encode(text) {
    const norm = "\u2581" + String(text || "").normalize("NFKC").replace(/\s+/g, " ").trim().replace(/ /g, "\u2581");
    const n = norm.length;
    const bestScore = new Float64Array(n + 1).fill(-1e18);
    const prevIdx = new Int32Array(n + 1).fill(-1);
    const bestTok = new Int32Array(n + 1).fill(-1);
    bestScore[0] = 0;

    for (let i = 0; i < n; i++) {
      if (bestScore[i] <= -1e17) continue;
      let matched = false;
      const limit = Math.min(n, i + maxPieceLen);
      for (let j = i + 1; j <= limit; j++) {
        const sub = norm.slice(i, j);
        const id = pieceToId.get(sub);
        if (id !== undefined) {
          matched = true;
          const sc = bestScore[i] + pieces[id].score;
          if (sc > bestScore[j]) {
            bestScore[j] = sc;
            prevIdx[j] = i;
            bestTok[j] = id;
          }
        }
      }
      if (!matched) {
        const cp = norm.codePointAt(i);
        const charLen = cp > 0xffff ? 2 : 1;
        const j = i + charLen;
        const sc = bestScore[i] - 25.0;
        if (sc > bestScore[j]) {
          bestScore[j] = sc;
          prevIdx[j] = i;
          bestTok[j] = -2; // byte fallback marker
        }
      }
    }

    const revTokens = [];
    let cur = n;
    while (cur > 0) {
      const p = prevIdx[cur];
      const tok = bestTok[cur];
      if (p < 0) break;
      if (tok === -2) {
        const bytes = Buffer.from(norm.slice(p, cur), "utf8");
        for (let b = bytes.length - 1; b >= 0; b--) {
          revTokens.push(byteToId.has(bytes[b]) ? byteToId.get(bytes[b]) : unkId);
        }
      } else {
        revTokens.push(tok);
      }
      cur = p;
    }
    revTokens.reverse();
    return revTokens;
  }

  return { encode, pieces };
}

// ---------------------------------------------------------------------------
// Minimal `.npy` Float32 Reader & 24kHz Mono WAV Reader/Writer
// ---------------------------------------------------------------------------
function readNpyFloat32(npyPath) {
  const buf = fs.readFileSync(npyPath);
  const major = buf[6];
  let hdrLen, offset;
  if (major === 1) {
    hdrLen = buf.readUInt16LE(8);
    offset = 10 + hdrLen;
  } else {
    hdrLen = buf.readUInt32LE(8);
    offset = 12 + hdrLen;
  }
  const hdr = buf.subarray(major === 1 ? 10 : 12, offset).toString("latin1");
  const m = /'shape':\s*\(([^)]*)\)/.exec(hdr);
  const shape = m
    ? m[1].split(",").map((s) => s.trim()).filter(Boolean).map(Number)
    : [];
  const data = new Float32Array(
    buf.buffer,
    buf.byteOffset + offset,
    Math.floor((buf.byteLength - offset) / 4)
  );
  return { data: Float32Array.from(data), shape };
}

function readWavMonoFloat32(wavPath, targetSr) {
  const buf = fs.readFileSync(wavPath);
  let sr = 24000;
  let ch = 1;
  let bits = 16;
  let dataStart = 44;
  let dataLen = buf.length - 44;
  let pos = 12;
  while (pos + 8 <= buf.length) {
    const id = buf.subarray(pos, pos + 4).toString("ascii");
    const sz = buf.readUInt32LE(pos + 4);
    if (id === "fmt ") {
      ch = buf.readUInt16LE(pos + 10);
      sr = buf.readUInt32LE(pos + 12);
      bits = buf.readUInt16LE(pos + 22);
    } else if (id === "data") {
      dataStart = pos + 8;
      dataLen = Math.min(sz, buf.length - dataStart);
      break;
    }
    pos += 8 + sz + (sz % 2);
  }
  const bps = bits / 8;
  const totalFrames = Math.floor(dataLen / (bps * ch));
  let mono = new Float32Array(totalFrames);
  for (let i = 0; i < totalFrames; i++) {
    let sum = 0;
    for (let c = 0; c < ch; c++) {
      const off = dataStart + (i * ch + c) * bps;
      sum += bits === 16 ? buf.readInt16LE(off) / 32768.0 : buf.readFloatLE(off);
    }
    mono[i] = sum / ch;
  }
  if (sr !== targetSr) {
    const newLen = Math.max(1, Math.round((mono.length * targetSr) / sr));
    const res = new Float32Array(newLen);
    const ratio = (mono.length - 1) / Math.max(1, newLen - 1);
    for (let i = 0; i < newLen; i++) {
      const idx = i * ratio;
      const i0 = Math.floor(idx);
      const i1 = Math.min(mono.length - 1, i0 + 1);
      const frac = idx - i0;
      res[i] = mono[i0] * (1 - frac) + mono[i1] * frac;
    }
    mono = res;
  }
  // Cap reference voice prompt cleanly to ~10 seconds so mimi_encoder stays fast on CPU
  const maxRef = targetSr * 10;
  if (mono.length > maxRef) mono = mono.subarray(0, maxRef);
  return mono;
}

function writeMonoWav(outPath, samples, sampleRate) {
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  const n = samples.length;
  const buf = Buffer.alloc(44 + n * 2);
  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + n * 2, 4);
  buf.write("WAVEfmt ", 8);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write("data", 36);
  buf.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    buf.writeInt16LE(Math.round(s * 32767), 44 + i * 2);
  }
  fs.writeFileSync(outPath, buf);
  return n / sampleRate;
}

// ---------------------------------------------------------------------------
// Pocket TTS ONNX Inference Engine
// ---------------------------------------------------------------------------
const bundleDir = job.bundle_dir;
const meta = JSON.parse(fs.readFileSync(path.join(bundleDir, "bundle.json"), "utf8"));
const sampleRate = Number(meta.sample_rate || 24000);
const frameRate = Number(meta.frame_rate || 12.5);
const latentDim = Number(meta.latent_dim || 32);
const condDim = Number(meta.conditioning_dim || 1024);
const maxTokensPerChunk = Number(meta.max_token_per_chunk || 48);
const flowManifest = meta.flow_lm_state_manifest || [];
const mimiManifest = meta.mimi_state_manifest || [];
const temperature = job.temperature !== undefined ? Number(job.temperature) : 0.7;
const lsdSteps = Math.max(1, Number(job.lsd_steps || 1));

const spm = parseSentencePieceModel(path.join(bundleDir, meta.tokenizer_file || "tokenizer.model"));

let bosBeforeVoice = null;
if (meta.bos_before_voice_file) {
  const bosPath = path.join(bundleDir, meta.bos_before_voice_file);
  if (fs.existsSync(bosPath)) bosBeforeVoice = readNpyFloat32(bosPath);
}

function resolveModel(stem) {
  const int8Path = path.join(bundleDir, `${stem}_int8.onnx`);
  if (fs.existsSync(int8Path)) return int8Path;
  const fp32Path = path.join(bundleDir, `${stem}.onnx`);
  if (fs.existsSync(fp32Path)) return fp32Path;
  throw new Error(`Missing Pocket TTS ONNX file: ${stem} in ${bundleDir}`);
}

const sessOpts = {
  intraOpNumThreads: Math.min(os.cpus().length || 4, 4),
  interOpNumThreads: 1,
};

const [mimiEncoder, textConditioner, flowMain, flowFlow, mimiDecoder] = await Promise.all([
  ort.InferenceSession.create(
    fs.existsSync(path.join(bundleDir, "mimi_encoder.onnx"))
      ? path.join(bundleDir, "mimi_encoder.onnx")
      : resolveModel("mimi_encoder"),
    sessOpts
  ),
  ort.InferenceSession.create(
    fs.existsSync(path.join(bundleDir, "text_conditioner.onnx"))
      ? path.join(bundleDir, "text_conditioner.onnx")
      : resolveModel("text_conditioner"),
    sessOpts
  ),
  ort.InferenceSession.create(resolveModel("flow_lm_main"), sessOpts),
  ort.InferenceSession.create(resolveModel("flow_lm_flow"), sessOpts),
  ort.InferenceSession.create(resolveModel("mimi_decoder"), sessOpts),
]);

function makeStateTensor(entry) {
  const shape = entry.shape;
  const total = shape.reduce((a, b) => a * b, 1);
  if (entry.dtype === "int64") {
    const arr = new BigInt64Array(total);
    if (entry.fill === "ones") arr.fill(1n);
    return new ort.Tensor("int64", arr, shape);
  }
  if (entry.dtype === "bool") {
    const arr = new Uint8Array(total);
    if (entry.fill === "ones") arr.fill(1);
    return new ort.Tensor("bool", arr, shape);
  }
  const arr = new Float32Array(total);
  if (entry.fill === "nan") arr.fill(Number.NaN);
  else if (entry.fill === "ones") arr.fill(1.0);
  return new ort.Tensor("float32", arr, shape);
}

function initState(manifest) {
  const st = {};
  for (const e of manifest) st[e.input_name] = makeStateTensor(e);
  return st;
}

function cloneState(st) {
  const out = {};
  for (const [k, t] of Object.entries(st)) {
    const copy = new t.data.constructor(t.data);
    out[k] = new ort.Tensor(t.type, copy, [...t.dims]);
  }
  return out;
}

function updateState(st, resMap, manifest) {
  for (const e of manifest) {
    if (e.output_name && resMap[e.output_name]) {
      st[e.input_name] = resMap[e.output_name];
    }
  }
}

async function buildBaseVoiceState(refWavPath) {
  const mono = readWavMonoFloat32(refWavPath, sampleRate);
  const encOut = await mimiEncoder.run({
    audio: new ort.Tensor("float32", mono, [1, 1, mono.length]),
  });
  const firstOutKey = Object.keys(encOut)[0];
  let emb = encOut[firstOutKey];
  let dims = [...emb.dims];
  while (dims.length > 3 && dims[0] === 1) dims.shift();
  if (dims.length === 2) dims = [1, dims[0], dims[1]];
  let voiceData = Float32Array.from(emb.data);
  let seqLen = dims[1];
  const featDim = dims[2];

  if (meta.insert_bos_before_voice && bosBeforeVoice) {
    const bosLen = bosBeforeVoice.shape.length === 3 ? bosBeforeVoice.shape[1] : 1;
    const cat = new Float32Array(bosBeforeVoice.data.length + voiceData.length);
    cat.set(bosBeforeVoice.data, 0);
    cat.set(voiceData, bosBeforeVoice.data.length);
    voiceData = cat;
    seqLen += bosLen;
  }

  const state = initState(flowManifest);
  const res = await flowMain.run({
    sequence: new ort.Tensor("float32", new Float32Array(0), [1, 0, latentDim]),
    text_embeddings: new ort.Tensor("float32", voiceData, [1, seqLen, featDim]),
    ...state,
  });
  updateState(state, res, flowManifest);
  return state;
}

function preparePromptText(rawText) {
  let t = String(rawText || "").replace(/\s+/g, " ").trim();
  if (!t) t = ".";
  if (meta.remove_semicolons) t = t.replaceAll(";", ",");
  const wordCount = t.split(/\s+/).length;
  const eosGuess = wordCount <= 4 ? 3 : 1;
  if (t.length && /[a-z]/.test(t[0])) t = t[0].toUpperCase() + t.slice(1);
  if (/[A-Za-z0-9\u00C0-\u024F]$/.test(t)) t += ".";
  if (meta.pad_with_spaces_for_short_inputs && wordCount < 5) t = "        " + t;
  return { text: t, eosGuess };
}

function splitTextIntoChunks(rawText) {
  const { text } = preparePromptText(rawText);
  const sentences = text.split(/(?<=[.!?])\s+/).filter((s) => s.trim());
  const chunks = [];
  let cur = "";
  for (const s of sentences) {
    const cand = cur ? `${cur} ${s}` : s;
    if (cur && spm.encode(cand).length > maxTokensPerChunk) {
      chunks.push(cur.trim());
      cur = s;
    } else {
      cur = cand;
    }
  }
  if (cur.trim()) chunks.push(cur.trim());
  return chunks.length ? chunks : [text];
}

const stBuffers = [];
const dt = 1.0 / lsdSteps;
for (let j = 0; j < lsdSteps; j++) {
  const sVal = j / lsdSteps;
  const tVal = sVal + dt;
  stBuffers.push([
    new ort.Tensor("float32", Float32Array.from([sVal]), [1, 1]),
    new ort.Tensor("float32", Float32Array.from([tVal]), [1, 1]),
  ]);
}

function randn(std) {
  const u1 = Math.max(1e-10, Math.random());
  const u2 = Math.random();
  return Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2) * std;
}

const flowMainOutNames = flowMain.outputNames;
const mimiDecOutNames = mimiDecoder.outputNames;
const flowFlowOutNames = flowFlow.outputNames;
const textCondOutNames = textConditioner.outputNames;

async function synthChunkAudio(baseState, chunkText) {
  const { text, eosGuess } = preparePromptText(chunkText);
  const framesAfterEos =
    meta.model_recommended_frames_after_eos != null
      ? Number(meta.model_recommended_frames_after_eos)
      : eosGuess + 2;
  const tokenIds = spm.encode(text);
  const idTensor = new ort.Tensor("int64", BigInt64Array.from(tokenIds.map((x) => BigInt(x))), [1, tokenIds.length]);
  const tcRes = await textConditioner.run({ token_ids: idTensor });
  let textEmb = tcRes[textCondOutNames[0]];
  if (textEmb.dims.length === 2) {
    textEmb = new ort.Tensor("float32", Float32Array.from(textEmb.data), [1, textEmb.dims[0], textEmb.dims[1]]);
  }

  const state = cloneState(baseState);
  const emptySeq = new ort.Tensor("float32", new Float32Array(0), [1, 0, latentDim]);
  const emptyText = new ort.Tensor("float32", new Float32Array(0), [1, 0, condDim]);

  const initRes = await flowMain.run({
    sequence: emptySeq,
    text_embeddings: textEmb,
    ...state,
  });
  updateState(state, initRes, flowManifest);

  const frameLimit = Math.max(20, Math.ceil((tokenIds.length / 2.6 + 2.5) * frameRate));
  let currArr = new Float32Array(latentDim).fill(Number.NaN);
  let eosStep = null;
  const latents = [];
  const std = temperature > 0 ? Math.sqrt(temperature) : 0;

  for (let step = 0; step < frameLimit; step++) {
    const stepRes = await flowMain.run({
      sequence: new ort.Tensor("float32", currArr, [1, 1, latentDim]),
      text_embeddings: emptyText,
      ...state,
    });
    const conditioning = stepRes[flowMainOutNames[0]];
    const eosLogit = Number(stepRes[flowMainOutNames[1]].data[0]);
    updateState(state, stepRes, flowManifest);

    if (eosLogit > -4.0 && eosStep === null) eosStep = step;
    if (eosStep !== null && step >= eosStep + framesAfterEos) break;

    const x = new Float32Array(latentDim);
    if (std > 0) {
      for (let d = 0; d < latentDim; d++) x[d] = randn(std);
    }
    for (const [sTen, tTen] of stBuffers) {
      const fRes = await flowFlow.run({
        c: conditioning,
        s: sTen,
        t: tTen,
        x: new ort.Tensor("float32", x, [1, latentDim]),
      });
      const fv = fRes[flowFlowOutNames[0]].data;
      for (let d = 0; d < latentDim; d++) x[d] += fv[d] * dt;
    }
    latents.push(Float32Array.from(x));
    currArr = x;
  }

  if (!latents.length) return new Float32Array(0);

  // Decode latents in 12-frame chunks via Mimi decoder
  const mimiState = initState(mimiManifest);
  const decodedParts = [];
  const decChunk = 12;
  for (let i = 0; i < latents.length; i += decChunk) {
    const slice = latents.slice(i, i + decChunk);
    const flat = new Float32Array(slice.length * latentDim);
    for (let k = 0; k < slice.length; k++) flat.set(slice[k], k * latentDim);
    const dRes = await mimiDecoder.run({
      latent: new ort.Tensor("float32", flat, [1, slice.length, latentDim]),
      ...mimiState,
    });
    decodedParts.push(Float32Array.from(dRes[mimiDecOutNames[0]].data));
    updateState(mimiState, dRes, mimiManifest);
  }
  const total = decodedParts.reduce((a, b) => a + b.length, 0);
  const merged = new Float32Array(total);
  let off = 0;
  for (const p of decodedParts) {
    merged.set(p, off);
    off += p.length;
  }
  return merged;
}

const voiceStateCache = new Map();
async function getVoiceState(refWavPath) {
  const key = path.resolve(refWavPath);
  if (!voiceStateCache.has(key)) {
    voiceStateCache.set(key, await buildBaseVoiceState(key));
  }
  return voiceStateCache.get(key);
}

const items = Array.isArray(job.items)
  ? job.items
  : [{ id: 0, text: job.text, reference_wav: job.reference_wav, out: job.out }];

const results = [];
const silGap = new Float32Array(Math.floor(0.22 * sampleRate));

for (const item of items) {
  const refWav = item.reference_wav || job.reference_wav;
  if (!refWav || !fs.existsSync(refWav)) {
    throw new Error(`Pocket TTS requires an existing reference_wav for zero-shot voice cloning: ${refWav}`);
  }
  const baseState = await getVoiceState(refWav);
  const chunks = splitTextIntoChunks(item.text);
  const parts = [];
  for (let i = 0; i < chunks.length; i++) {
    if (i > 0) parts.push(silGap);
    const pcm = await synthChunkAudio(baseState, chunks[i]);
    if (pcm.length > 0) parts.push(pcm);
  }
  const total = parts.reduce((a, b) => a + b.length, 0);
  const merged = new Float32Array(total);
  let off = 0;
  for (const p of parts) {
    merged.set(p, off);
    off += p.length;
  }
  const seconds = writeMonoWav(item.out, merged, sampleRate);
  results.push({ id: item.id ?? 0, out: item.out, bundle: meta.bundle_name, seconds: Number(seconds.toFixed(3)) });
}

console.log(JSON.stringify({ ok: true, engine: "kyutai_pocket_tts", bundle: meta.bundle_name, count: results.length, results }));
