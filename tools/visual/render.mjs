// Draws frames of the film engine WITHOUT a browser (node + @napi-rs/canvas) and compares them with golden/*.png.
//   cd tools/visual && npm install
//   node render.mjs            check: exit code 1 when a frame differs more than VISUAL_TOL (default 7, mean 0-255 per pixel) or more than VISUAL_AREA (default 0.02) of it changed clearly
//   node render.mjs --update   save the frames as the new golden ones (after a change you meant to make)
//   node render.mjs --out dir  also write the frames of this run to dir (to look at them)
// Text is drawn with whatever fonts the machine has, so the golden frames come from the machine of the person who updates them; keep VISUAL_TOL generous for text.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createCanvas } from '@napi-rs/canvas';

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, '..', '..');
const example = path.join(repo, 'engine', 'styles', 'film', 'example');
const golden = path.join(here, 'golden');
const args = process.argv.slice(2);
const update = args.includes('--update');
const out = args.includes('--out') ? args[args.indexOf('--out') + 1] : null;
const tol = Number(process.env.VISUAL_TOL || 7);            // mean difference per pixel (0-255)
const areaTol = Number(process.env.VISUAL_AREA || 0.02);     // share of the picture that changed clearly (a missing prop or actor is a small area)
const TIMES = [1.5, 5.0, 14.0, 22.0, 30.0, 40.0];
const SW = 270, SH = 480;

// the engine is plain ES modules for the browser: a copy with a package.json is what node needs
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'visual-'));
fs.cpSync(path.join(example, 'src'), path.join(work, 'src'), { recursive: true });
fs.cpSync(path.join(example, 'data'), path.join(work, 'data'), { recursive: true });
fs.writeFileSync(path.join(work, 'package.json'), '{"type":"module"}');
process.chdir(work);
globalThis.document = { createElement: () => createCanvas(1, 1), fonts: { load: async () => {} } };
globalThis.fetch = async (f) => ({ ok: fs.existsSync(f), json: async () => JSON.parse(fs.readFileSync(f, 'utf8')) });
const imp = (p) => import(pathToFileURL(path.join(work, p)).href);
const { W, H, clamp } = await imp('src/core/util.js');
const { T, loadTiming } = await imp('src/core/timing.js');
const { createFilm } = await imp('src/core/film.js');
const { BRAND } = await imp('src/core/brand.js');
await loadTiming();
const story = JSON.parse(fs.readFileSync('data/story.json', 'utf8'));
const film = createFilm({ story, hero: BRAND.character.look, makeCanvas: (w, h) => createCanvas(w, h) });
const full = createCanvas(W, H), fctx = full.getContext('2d'), small = createCanvas(SW, SH), sctx = small.getContext('2d');
fs.mkdirSync(golden, { recursive: true });
if (out) fs.mkdirSync(out, { recursive: true });

let worst = 0, failed = 0;
const report = {};
for (const t0 of TIMES) {
  const t = clamp(t0, 0, T.dur - 1e-4);
  fctx.setTransform(1, 0, 0, 1, 0, 0); fctx.globalAlpha = 1; fctx.save(); film.draw(fctx, t); fctx.restore();
  sctx.drawImage(full, 0, 0, SW, SH);
  const png = small.toBuffer('image/png'), name = `t${t0.toFixed(1)}.png`, file = path.join(golden, name);
  if (out) fs.writeFileSync(path.join(out, name), png);
  if (update || !fs.existsSync(file)) { fs.writeFileSync(file, png); report[name] = 'saved'; continue; }
  const a = sctx.getImageData(0, 0, SW, SH).data;
  const g = createCanvas(SW, SH).getContext('2d');
  const { loadImage } = await import('@napi-rs/canvas');
  g.drawImage(await loadImage(fs.readFileSync(file)), 0, 0);
  const b = g.getImageData(0, 0, SW, SH).data;
  let sum = 0, area = 0;
  for (let i = 0; i < a.length; i += 4) { const x = Math.abs(a[i] - b[i]), y = Math.abs(a[i + 1] - b[i + 1]), z = Math.abs(a[i + 2] - b[i + 2]); sum += (x + y + z) / 3; if (Math.max(x, y, z) > 40) area++; }
  const d = sum / (a.length / 4), share = area / (a.length / 4);
  report[name] = { mean: Number(d.toFixed(2)), changed: Number(share.toFixed(4)) };
  worst = Math.max(worst, d);
  if (d > tol || share > areaTol) failed++;
}
fs.rmSync(work, { recursive: true, force: true });
console.log(JSON.stringify({ tolerance: tol, worst: Number(worst.toFixed(2)), failed, frames: report }));
process.exit(failed ? 1 : 0);
