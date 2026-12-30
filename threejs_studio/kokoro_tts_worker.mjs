// OmniCreator Studio — Batch-Capable Local Kokoro-82M CPU TTS Worker (Tier 3 · English Only)
// Loads the cached ~/.flow-mcp/kokoro-engine-1.2.1 model ONCE and synthesizes 1..N English takes
// to 24kHz mono 16-bit PCM WAV files, printing one JSON result line to stdout.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";

const jobPath = process.argv[2];
if (!jobPath) {
  console.error("Usage: node kokoro_tts_worker.mjs <job.json>");
  process.exit(2);
}

const job = JSON.parse(readFileSync(jobPath, "utf8"));
const RATE = 24000;
const CHUNK = 300;

async function loadEngine() {
  if (job.engine) {
    return await import(pathToFileURL(join(job.engine, "load.mjs")).href);
  }
  const [kokoro, transformers] = await Promise.all([
    import("kokoro-js"),
    import("@huggingface/transformers"),
  ]);
  return { ...kokoro, env: transformers.env };
}

const { env, KokoroTTS, TextSplitterStream } = await loadEngine();
if (job.cache) {
  env.cacheDir = job.cache;
}

function splitChunks(text) {
  const splitter = new TextSplitterStream();
  splitter.push(String(text || "").trim());
  splitter.close();
  const out = [];
  for (const sentence of splitter) {
    const pieces = sentence.length > CHUNK ? sentence.split(/(?<=[,;:])\s+/) : [sentence];
    for (const piece of pieces) {
      const p = piece.trim();
      if (!p) continue;
      if (out.length && out[out.length - 1].length + p.length + 1 <= CHUNK) {
        out[out.length - 1] += " " + p;
      } else {
        out.push(p);
      }
    }
  }
  return out.length ? out : [String(text || ".").trim() || "."];
}

function trimEdges(a) {
  const loud = (x) => Math.abs(x) > 0.01;
  let start = a.findIndex(loud);
  if (start < 0) return a.subarray(0, 0);
  let end = a.length - 1;
  while (end > start && !loud(a[end])) end--;
  const margin = Math.round(RATE * 0.04);
  return a.subarray(Math.max(0, start - margin), Math.min(a.length, end + 1 + margin));
}

function writeMonoWav24k(outPath, parts) {
  mkdirSync(dirname(outPath), { recursive: true });
  const totalSamples = parts.reduce((n, p) => n + p.length, 0);
  const wav = Buffer.alloc(44 + totalSamples * 2);
  wav.write("RIFF", 0);
  wav.writeUInt32LE(36 + totalSamples * 2, 4);
  wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(RATE, 24);
  wav.writeUInt32LE(RATE * 2, 28);
  wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34);
  wav.write("data", 36);
  wav.writeUInt32LE(totalSamples * 2, 40);
  let at = 44;
  for (const part of parts) {
    for (let i = 0; i < part.length; i++) {
      const clamped = Math.max(-1, Math.min(1, part[i]));
      wav.writeInt16LE(Math.round(clamped * 32767), at);
      at += 2;
    }
  }
  writeFileSync(outPath, wav);
  return totalSamples / RATE;
}

const modelId = job.model || "onnx-community/Kokoro-82M-v1.0-ONNX";
const tts = await KokoroTTS.from_pretrained(modelId, { dtype: "fp32", device: "cpu" });
const pause = new Float32Array(Math.round(RATE * 0.34));

const items = Array.isArray(job.items)
  ? job.items
  : [{ id: 0, text: job.text, voice: job.voice, speed: job.speed, out: job.out }];

const results = [];
for (const item of items) {
  const voice = item.voice || job.voice || "am_michael";
  const speed = Number(item.speed || job.speed || 1.04);
  const parts = [];
  const textChunks = splitChunks(item.text);
  for (let i = 0; i < textChunks.length; i++) {
    if (i > 0) parts.push(pause);
    const audio = await tts.generate(textChunks[i], { voice, speed });
    const trimmed = trimEdges(audio.audio);
    if (trimmed.length > 0) parts.push(trimmed);
  }
  const seconds = writeMonoWav24k(item.out, parts);
  results.push({ id: item.id ?? 0, out: item.out, voice, seconds: Number(seconds.toFixed(3)) });
}

console.log(JSON.stringify({ ok: true, engine: "kokoro_82m", count: results.length, results }));
