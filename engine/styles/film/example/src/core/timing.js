// Timing: everything on screen is placed on the narration's clock.
//   data/lines.json  { duration, lines: [{ i, text, start, end }] }   (voice.py, or estimate.py for captions-only)
//   data/words.json  [{ w, line, s, e }]                                (words.py, or estimate.py)
// L(i) = line i start · Le(i) = line i end · Wd(word, line) = start of the first word in that line matching
// the prefix (case/punctuation ignored; throws if it isn't there, so a rewritten script can't silently drift).
export const T = { dur: 0, lines: [], words: [] };
const norm = (w) => String(w).toLowerCase().replace(/[^a-z0-9']+/g, '');

export async function loadTiming() {
  const get = async (f) => { const r = await fetch(f, { cache: 'no-store' }); if (!r.ok) throw new Error(`missing ${f}: run voice.py + words.py (or estimate.py)`); return r.json(); };
  const lines = await get('data/lines.json'), words = await get('data/words.json');
  T.lines = lines.lines; T.words = words; T.dur = lines.duration;
  return T;
}
export const L = (i) => { const l = T.lines[i]; if (!l) throw new Error(`no line ${i}`); return l.start; };
export const Le = (i) => { const l = T.lines[i]; if (!l) throw new Error(`no line ${i}`); return l.end; };
export function Wd(word, line, which = 's') {
  const n = norm(word);
  const hit = T.words.find((w) => (line == null || w.line === line) && norm(w.w).startsWith(n));
  if (!hit) throw new Error(`word "${word}" not found${line != null ? ` in line ${line}` : ''}`);
  return hit[which];
}
export const lineWords = (i) => T.words.filter((w) => w.line === i);

// ---- speech: the mouth, the nods and the gestures follow the real words (words.json), not a metronome ----
const syllables = (w) => Math.max(1, (String(w).toLowerCase().replace(/[^a-z]/g, '').replace(/e$/, '').match(/[aeiouy]+/g) || []).length);
const weightOf = (w) => { const n = String(w).replace(/[^A-Za-z]/g, '').length; return (n <= 3 ? 0.25 : 0.55 + Math.min(1, (n - 3) / 6)) + (/[.?!]$/.test(w) ? 0.35 : 0); };
/**
 * What the narrator is doing with his voice at film time t, or null when there is no word timing.
 *   open   0..1  how far the mouth is open: it opens once per syllable inside a word and closes in the gaps between words
 *   accent 0..~1.8 a short impulse on the first moments of a stressed word (head nod, eyebrows)
 *   energy 0..1  a slow build-up of recent stress: the arms gesture while it is high and settle when it fades
 *   vis    'A'|'O'|'E'|'M'  the shape of the mouth: wide open (a), round (o, u), wide and flat (e, i), closed (m, b, p at the start of a word)
 *   mix    0..1  which hand leads the gestures: 1 right, 0 left, it drifts slowly from one to the other (no sudden swap)
 */
export function speech(t) {
  const W = T.words; if (!W || !W.length) return null;
  let lo = 0, hi = W.length - 1, i = -1;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (W[m].s <= t) { i = m; lo = m + 1; } else hi = m - 1; }
  let open = 0, accent = 0, energy = 0, vis = '';
  for (let k = i; k >= 0 && k > i - 7; k--) {
    const w = W[k], age = t - w.s; if (age > 1.8) break;
    const wt = weightOf(w.w);
    energy += wt * Math.exp(-age * 2.4);
    if (age < 0.5) accent += wt * (age < 0.05 ? age / 0.05 : Math.exp(-(age - 0.05) * 7));
  }
  if (i >= 0) {
    const w = W[i], end = w.e + 0.05;
    if (t <= end) {
      const d = Math.max(0.1, w.e - w.s), p = (t - w.s) / d, n = syllables(w.w);
      open = (0.3 + 0.7 * Math.abs(Math.sin(Math.PI * n * p))) * Math.min(1, (t - w.s) / 0.04) * Math.min(1, (end - t) / 0.06);
      const lw = String(w.w).toLowerCase().replace(/[^a-z]/g, ''), vg = lw.match(/[aeiouy]+/g) || ['a'], v0 = vg[Math.min(vg.length - 1, Math.floor(p * vg.length))][0];
      vis = p < 0.18 && /^[mbp]/.test(lw) ? 'M' : v0 === 'a' ? 'A' : v0 === 'o' || v0 === 'u' ? 'O' : 'E';
    }
  }
  return { vis, open: Math.max(0, Math.min(1, open)), accent: Math.min(1.8, accent), energy: Math.min(1, energy * 0.5), mix: i >= 0 ? 0.5 + 0.5 * Math.cos(Math.PI * i / 5) : 1 };
}
