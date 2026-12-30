// OmniCreator Studio — Batch-Capable Local Supertonic 3 ONNX CPU Worker (Tier 5 · 31 Languages incl. EN, EU, HI)
// Uses local onnxruntime-node (zero Python onnxruntime wheel needed on Intel macOS Python 3.14).
// Adapted from official Supertone Supertonic 3 ONNX specification (Supertone/supertonic-3).
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const jobPath = process.argv[2];
if (!jobPath) {
  console.error("Usage: node supertonic3_worker.mjs <job.json>");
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

const AVAILABLE_LANGS = new Set([
  "en", "ko", "ja", "ar", "bg", "cs", "da", "de", "el", "es", "et", "fi", "fr", "hi",
  "hr", "hu", "id", "it", "lt", "lv", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv",
  "tr", "uk", "vi", "na",
]);

class UnicodeProcessor {
  constructor(unicodeIndexerJsonPath) {
    this.indexer = JSON.parse(fs.readFileSync(unicodeIndexerJsonPath, "utf8"));
  }

  _preprocessText(text, lang) {
    text = String(text || "").normalize("NFKD");
    const emojiPattern =
      /[\u{1F600}-\u{1F64F}\u{1F300}-\u{1F5FF}\u{1F680}-\u{1F6FF}\u{1F700}-\u{1F77F}\u{1F780}-\u{1F7FF}\u{1F800}-\u{1F8FF}\u{1F900}-\u{1F9FF}\u{1FA00}-\u{1FA6F}\u{1FA70}-\u{1FAFF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}\u{1F1E6}-\u{1F1FF}]+/gu;
    text = text.replace(emojiPattern, "");
    const replacements = {
      "–": "-", "‑": "-", "—": "-", "_": " ",
      "\u201C": '"', "\u201D": '"', "\u2018": "'", "\u2019": "'",
      "´": "'", "`": "'", "[": " ", "]": " ", "|": " ", "/": " ", "#": " ", "→": " ", "←": " ",
    };
    for (const [k, v] of Object.entries(replacements)) text = text.replaceAll(k, v);
    text = text.replace(/[♥☆♡©\\]/g, "");
    text = text.replaceAll("@", " at ").replaceAll("e.g.,", "for example, ").replaceAll("i.e.,", "that is, ");
    text = text
      .replace(/ ,/g, ",").replace(/ \./g, ".").replace(/ !/g, "!").replace(/ \?/g, "?")
      .replace(/ ;/g, ";").replace(/ :/g, ":").replace(/ '/g, "'");
    while (text.includes('""')) text = text.replace('""', '"');
    while (text.includes("''")) text = text.replace("''", "'");
    while (text.includes("``")) text = text.replace("``", "`");
    text = text.replace(/\s+/g, " ").trim();
    if (!/[.!?;:,'"\')\]}…。」』】〉》›»।]$/.test(text)) {
      text += ".";
    }
    const normLang = AVAILABLE_LANGS.has(lang) ? lang : "na";
    return `<${normLang}>${text}</${normLang}>`;
  }

  call(textList, langList) {
    const processedTexts = textList.map((t, i) => this._preprocessText(t, langList[i]));
    const lengths = processedTexts.map((t) => Array.from(t).length);
    const maxLen = Math.max(...lengths);
    const bsz = processedTexts.length;
    const flatIds = new BigInt64Array(bsz * maxLen);
    const flatMask = new Float32Array(bsz * maxLen);

    for (let i = 0; i < bsz; i++) {
      const chars = Array.from(processedTexts[i]);
      const base = i * maxLen;
      for (let j = 0; j < chars.length; j++) {
        const cp = chars[j].codePointAt(0);
        const mapped = cp !== undefined && cp < this.indexer.length ? this.indexer[cp] : 0;
        flatIds[base + j] = BigInt(Number.isFinite(mapped) ? mapped : 0);
        flatMask[base + j] = 1.0;
      }
    }
    return {
      textIdsTensor: new ort.Tensor("int64", flatIds, [bsz, maxLen]),
      textMaskTensor: new ort.Tensor("float32", flatMask, [bsz, 1, maxLen]),
    };
  }
}

function chunkText(text, maxLen = 280) {
  const paragraphs = String(text || "").trim().split(/\n\s*\n+/).filter((p) => p.trim());
  const chunks = [];
  for (const rawP of paragraphs) {
    const p = rawP.trim();
    if (!p) continue;
    const sentences = p.split(
      /(?<!Mr\.|Mrs\.|Ms\.|Dr\.|Prof\.|Sr\.|Jr\.|etc\.|e\.g\.|i\.e\.|vs\.)(?<!\b[A-Z]\.)(?<=[.!?।])\s+/
    );
    let cur = "";
    for (const s of sentences) {
      if (cur && cur.length + s.length + 1 > maxLen) {
        chunks.push(cur.trim());
        cur = s;
      } else {
        cur = cur ? `${cur} ${s}` : s;
      }
    }
    if (cur.trim()) chunks.push(cur.trim());
  }
  return chunks.length ? chunks : [String(text || ".").trim() || "."];
}

function loadVoiceStyle(voicePath) {
  const raw = JSON.parse(fs.readFileSync(voicePath, "utf8"));
  const ttlDims = raw.style_ttl.dims;
  const dpDims = raw.style_dp.dims;
  const ttlData = Float32Array.from(raw.style_ttl.data.flat(Infinity));
  const dpData = Float32Array.from(raw.style_dp.data.flat(Infinity));
  return {
    ttl: new ort.Tensor("float32", ttlData, [1, ttlDims[1], ttlDims[2]]),
    dp: new ort.Tensor("float32", dpData, [1, dpDims[1], dpDims[2]]),
  };
}

function writeMonoWav(outPath, audioFloat, sampleRate) {
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  const n = audioFloat.length;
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
    const s = Math.max(-1, Math.min(1, audioFloat[i]));
    buf.writeInt16LE(Math.round(s * 32767), 44 + i * 2);
  }
  fs.writeFileSync(outPath, buf);
  return n / sampleRate;
}

const assetsDir = job.assets_dir;
const onnxDir = path.join(assetsDir, "onnx");
const stylesDir = path.join(assetsDir, "voice_styles");
const cfgs = JSON.parse(fs.readFileSync(path.join(onnxDir, "tts.json"), "utf8"));
const sampleRate = Number(cfgs.ae.sample_rate);
const baseChunkSize = Number(cfgs.ae.base_chunk_size);
const chunkCompressFactor = Number(cfgs.ttl.chunk_compress_factor);
const ldim = Number(cfgs.ttl.latent_dim);
const latentDim = ldim * chunkCompressFactor;
const latentUnit = baseChunkSize * chunkCompressFactor;

const sessOpts = {
  intraOpNumThreads: Math.min(os.cpus().length || 4, 4),
  interOpNumThreads: 1,
};

const [dpOrt, textEncOrt, vectorEstOrt, vocoderOrt] = await Promise.all([
  ort.InferenceSession.create(path.join(onnxDir, "duration_predictor.onnx"), sessOpts),
  ort.InferenceSession.create(path.join(onnxDir, "text_encoder.onnx"), sessOpts),
  ort.InferenceSession.create(path.join(onnxDir, "vector_estimator.onnx"), sessOpts),
  ort.InferenceSession.create(path.join(onnxDir, "vocoder.onnx"), sessOpts),
]);
const processor = new UnicodeProcessor(path.join(onnxDir, "unicode_indexer.json"));
const styleCache = new Map();

function getStyle(voiceName) {
  const key = String(voiceName || "M1").replace(/\.json$/i, "");
  if (!styleCache.has(key)) {
    let vp = path.join(stylesDir, `${key}.json`);
    if (!fs.existsSync(vp)) vp = path.join(stylesDir, "M1.json");
    styleCache.set(key, loadVoiceStyle(vp));
  }
  return styleCache.get(key);
}

async function synthChunk(chunkStr, lang, style, totalStep, speed) {
  const { textIdsTensor, textMaskTensor } = processor.call([chunkStr], [lang]);
  const dpRes = await dpOrt.run({
    text_ids: textIdsTensor,
    style_dp: style.dp,
    text_mask: textMaskTensor,
  });
  const durSec = Math.max(0.2, Number(dpRes.duration.data[0]) / speed);
  const encRes = await textEncOrt.run({
    text_ids: textIdsTensor,
    style_ttl: style.ttl,
    text_mask: textMaskTensor,
  });
  const textEmbTensor = encRes.text_emb;

  const wavLen = Math.max(latentUnit, Math.floor(durSec * sampleRate));
  const latentLen = Math.max(1, Math.floor((wavLen + latentUnit - 1) / latentUnit));
  const latentData = new Float32Array(latentDim * latentLen);
  for (let i = 0; i < latentData.length; i++) {
    const u1 = Math.max(1e-10, Math.random());
    const u2 = Math.random();
    latentData[i] = Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
  }
  const latentMaskData = new Float32Array(latentLen).fill(1.0);
  const latentMaskTensor = new ort.Tensor("float32", latentMaskData, [1, 1, latentLen]);
  const totalStepTensor = new ort.Tensor("float32", Float32Array.from([totalStep]), [1]);

  let currentLatent = latentData;
  for (let step = 0; step < totalStep; step++) {
    const vecRes = await vectorEstOrt.run({
      noisy_latent: new ort.Tensor("float32", currentLatent, [1, latentDim, latentLen]),
      text_emb: textEmbTensor,
      style_ttl: style.ttl,
      text_mask: textMaskTensor,
      latent_mask: latentMaskTensor,
      total_step: totalStepTensor,
      current_step: new ort.Tensor("float32", Float32Array.from([step]), [1]),
    });
    currentLatent = Float32Array.from(vecRes.denoised_latent.data);
  }

  const vocRes = await vocoderOrt.run({
    latent: new ort.Tensor("float32", currentLatent, [1, latentDim, latentLen]),
  });
  const full = vocRes.wav_tts.data;
  const keepLen = Math.min(full.length, Math.max(Math.floor(sampleRate * 0.25), wavLen));
  return Float32Array.from(full.subarray(0, keepLen));
}

const items = Array.isArray(job.items)
  ? job.items
  : [{ id: 0, text: job.text, lang: job.lang, voice: job.voice, speed: job.speed, steps: job.steps, out: job.out }];

const results = [];
for (const item of items) {
  const lang = String(item.lang || job.lang || "en").toLowerCase();
  const voice = String(item.voice || job.voice || "M1");
  const speed = Number(item.speed || job.speed || 1.05);
  const steps = Math.max(2, Math.min(16, Number(item.steps || job.steps || 5)));
  const style = getStyle(voice);
  const maxLen = lang === "ko" || lang === "ja" ? 120 : 280;
  const parts = [];
  const silLen = Math.floor(0.24 * sampleRate);
  const sil = new Float32Array(silLen);

  const chunks = chunkText(item.text, maxLen);
  for (let i = 0; i < chunks.length; i++) {
    if (i > 0) parts.push(sil);
    parts.push(await synthChunk(chunks[i], lang, style, steps, speed));
  }
  const totalLen = parts.reduce((acc, a) => acc + a.length, 0);
  const merged = new Float32Array(totalLen);
  let off = 0;
  for (const p of parts) {
    merged.set(p, off);
    off += p.length;
  }
  const seconds = writeMonoWav(item.out, merged, sampleRate);
  results.push({ id: item.id ?? 0, out: item.out, lang, voice, sample_rate: sampleRate, seconds: Number(seconds.toFixed(3)) });
}

console.log(JSON.stringify({ ok: true, engine: "supertonic_3", count: results.length, results }));
