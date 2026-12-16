// Layout audit: finds picture problems in data/story.json WITHOUT rendering (no Chrome, no canvas): people cut by the frame, a face under the captions,
// people standing on each other, text over a face or over other text, text leaving the frame.  It runs the real film.js (cameras included) on a fake canvas
// that only measures text, so it takes about a second.
//   node tools/layout_audit.mjs [path/to/story.json] [--json]      exit code 1 = problems found
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const arg = process.argv.slice(2).filter((a) => !a.startsWith('--'))[0];
const storyPath = path.resolve(arg || path.join(here, '..', 'data', 'story.json'));
const asJson = process.argv.includes('--json');
const core = (f) => import(pathToFileURL(path.join(here, '..', 'src', 'core', f)).href);

function fakeCtx() {                                    // draws nothing; measures text like a font of 0.6 em per letter
  const st = { font: '900 100px Inter' };
  const proxy = new Proxy(function () {}, {
    get(_, p) {
      if (p === 'measureText') return (s) => ({ width: String(s).length * (+(/(\d+)px/.exec(st.font) || [0, 100])[1]) * 0.6 });
      if (p === 'createLinearGradient' || p === 'createRadialGradient') return () => ({ addColorStop() {} });
      if (p === 'createPattern') return () => ({});
      return p in st ? st[p] : () => proxy;
    },
    set(_, p, v) { st[p] = v; return true; },
    apply: () => proxy,
  });
  return proxy;
}

const { createFilm } = await core('film.js');
const { BRAND } = await core('brand.js');
const story = JSON.parse(fs.readFileSync(storyPath, 'utf8'));
const film = createFilm({ story, hero: BRAND.character.look, makeCanvas: (w, h) => ({ width: w, height: h, getContext: fakeCtx }) });
const g = fakeCtx();
for (let t = 0; t < film.duration; t += 0.5) film.draw(g, t);       // the film must draw end to end
const issues = film.audit(g);

if (asJson) console.log(JSON.stringify({ story: storyPath, shots: film.shots().length, issues }, null, 2));
else {
  console.log(`${path.basename(storyPath)}: ${film.shots().length} shots, ${issues.length} layout problem(s)`);
  issues.forEach((i) => console.log(`  ${i.shot}  t=${i.t}s  ${i.kind}: ${i.detail}`));
}
process.exit(issues.length ? 1 : 0);
