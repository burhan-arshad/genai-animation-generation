// Sets: layered, parallax backdrops drawn in world coordinates (the world is 2400 px wide, 1920 px tall; the camera starts at x 1200, y 960).
// makeSet(def) -> { kind, groundY, layers: [{ p, front, draw(g, t) }], light }. p = parallax: 0 never moves, 1 moves with the actors.
import { WIDE,TAU, clamp, lerp, shade, mix, alpha, rnd, circ, ell, poly, rr, vgrad } from './util.js';
import { drawProp } from './props.js';

export const WW = 2400, WH = 1920;
export const KINDS = ['field', 'street', 'room', 'study', 'city', 'sea', 'desert', 'mountain', 'forest', 'graveyard', 'map', 'card'];
export const TIMES = ['day', 'dusk', 'night', 'dawn', 'sepia', 'storm'];

const PAL = {
  day:   { top: '#6FB8E8', bot: '#D4EEF9', sun: '#FFF1B8', far: '#A9CFB0', mid: '#7DBB86', near: '#5FA36A', grass: '#6BB36F', dirt: '#C99A63', wall: '#EAD9B8', light: null },
  dawn:  { top: '#7A9AD0', bot: '#FFD9A8', sun: '#FFE9A8', far: '#B5B5C8', mid: '#8FAF9A', near: '#6E9C7C', grass: '#7FAE78', dirt: '#C99A7A', wall: '#EAD0B0', light: 'rgba(255,190,130,0.10)' },
  dusk:  { top: '#4A3A7A', bot: '#F29A6B', sun: '#FFC27A', far: '#7A5A8C', mid: '#5A4A7E', near: '#44406E', grass: '#4E7A5E', dirt: '#8A5E5A', wall: '#C9A890', light: 'rgba(255,140,70,0.16)' },
  night: { top: '#0C1230', bot: '#27386A', sun: '#F4EAD0', far: '#1F2D56', mid: '#18244C', near: '#121C3C', grass: '#1F3A4C', dirt: '#2B3358', wall: '#3A4468', light: 'rgba(20,30,90,0.34)' },
  sepia: { top: '#C9A877', bot: '#EAD7B0', sun: '#F8EBC8', far: '#B89868', mid: '#9A7C4E', near: '#7B6038', grass: '#9A8650', dirt: '#B8956A', wall: '#E2CCA0', light: 'rgba(150,110,60,0.16)' },
  storm: { top: '#363F54', bot: '#7A8AA0', sun: '#B9C2D0', far: '#5C6C7C', mid: '#4A5C64', near: '#3E5058', grass: '#4A6A5A', dirt: '#6A5A52', wall: '#8A8A90', light: 'rgba(30,40,60,0.26)' },
};
export const palette = (time) => PAL[time] || PAL.day;

const sunY = (groundY, time) => (time === 'dusk' || time === 'dawn' ? groundY - (WIDE ? 520 : 380) : groundY - (WIDE ? 780 : 900));

function skyLayer(pal, groundY, time, o = {}) {
  return { p: 0, draw(g, t) {
    vgrad(g, -1400, -1400, WW + 2800, groundY + 1500, [[0, pal.top], [1, pal.bot]]);
    if (time === 'night') { for (let i = 0; i < 70; i++) { const x = rnd(i) * WW, y = rnd(i + 99) * (groundY - 300); circ(g, x, y, 1.5 + rnd(i + 7) * 2, `rgba(255,255,255,${0.35 + 0.4 * Math.abs(Math.sin(t * 1.5 + i))})`); } }
    if (o.sun !== false) { const sx = o.sunX ?? 1500, sy = sunY(groundY, time); const gr = g.createRadialGradient(sx, sy, 20, sx, sy, 380); gr.addColorStop(0, alpha(pal.sun, 0.55)); gr.addColorStop(1, alpha(pal.sun, 0)); g.fillStyle = gr; g.fillRect(sx - 400, sy - 400, 800, 800); if (time === 'night') { g.save(); g.beginPath(); g.arc(sx, sy, 64, 0, TAU); g.clip(); g.beginPath(); g.arc(sx, sy, 70, 0, TAU); g.arc(sx + 26, sy - 12, 56, 0, TAU); g.fillStyle = pal.sun; g.fill('evenodd'); g.restore(); } else circ(g, sx, sy, 90, pal.sun); }
  } };
}
function cloudLayer(pal, groundY, time) {
  if (time === 'night') return null;
  return { p: 0.12, draw(g, t) { const col = time === 'storm' ? 'rgba(70,80,96,0.85)' : time === 'dusk' ? 'rgba(255,200,170,0.75)' : 'rgba(255,255,255,0.85)';
    for (let i = 0; i < 7; i++) { const x = ((rnd(i) * 3200 + t * (8 + i * 2)) % 3600) - 600, y = (WIDE ? 560 : 180) + rnd(i + 4) * (WIDE ? 380 : (groundY - 900) * 0.7), s = 0.7 + rnd(i + 9) * 0.9; g.fillStyle = col; [[0, 0, 60], [64, 12, 50], [-64, 16, 46], [20, 26, 54]].forEach(([dx, dy, r]) => { g.beginPath(); g.arc(x + dx * s, y + dy * s, r * s, 0, TAU); g.fill(); }); } } };
}
function hillLayer(p, y0, amp, freq, seed, col, trees) {
  return { p, draw(g, t) { const pts = []; for (let x = -900; x <= WW + 900; x += 30) pts.push([x, y0 + Math.sin(x * freq + seed) * amp + Math.sin(x * freq * 2.3 + seed * 2) * amp * 0.4]);
    g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.lineTo(WW + 900, 2600); g.lineTo(-900, 2600); g.closePath(); g.fillStyle = col; g.fill();
    if (trees) for (let i = 0; i < 26; i++) { const x = -600 + i * 150 + rnd(i + seed) * 60, y = y0 + Math.sin(x * freq + seed) * amp + Math.sin(x * freq * 2.3 + seed * 2) * amp * 0.4 + 6, s = 26 + rnd(i) * 22; circ(g, x, y - s * 1.4, s, shade(col, 0.82)); rr(g, x - 3, y - s * 0.6, 6, s * 0.7, 2); g.fillStyle = shade(col, 0.6); g.fill(); } } };
}
// the ground in front of the actors: tufts and flowers, cracks and pebbles, puddles, sand ripples. Nearer (lower) things are bigger.
function groundDetail(pal, groundY, kind) {
  const dark = pal === PAL.night ? 0.55 : pal === PAL.dusk ? 0.8 : 1, base = kind === 'dirt' || kind === 'stone' ? pal.dirt : kind === 'sand' ? '#E8C98A' : pal.grass;
  return (g, t) => {
    for (let i = 0; i < 170; i++) {
      const x = -700 + rnd(i * 3.1 + 1) * (WW + 1400), v = rnd(i * 7.7 + 2), y = groundY - 40 + v * 560, k = 0.55 + v * 1.0;
      if (kind === 'grass') {
        if (i % 4 === 0) { const c = ['#F4F1E8', '#F4C542', '#F08AA8'][i % 3]; g.strokeStyle = shade('#4E8A55', dark); g.lineWidth = 3 * k; g.beginPath(); g.moveTo(x, y); g.lineTo(x, y - 26 * k); g.stroke(); circ(g, x, y - 28 * k, 7 * k, shade(c, dark)); circ(g, x, y - 28 * k, 2.6 * k, shade('#E8A33A', dark)); }
        else if (i % 7 === 1) ell(g, x, y, 16 * k, 6 * k, shade('#9AA19A', dark));
        else { g.strokeStyle = shade(base, 0.68); g.lineWidth = 3.5 * k; g.lineCap = 'round'; for (let b = -1; b <= 1; b++) { g.beginPath(); g.moveTo(x + b * 7 * k, y); g.quadraticCurveTo(x + b * 10 * k, y - 14 * k, x + b * 13 * k + Math.sin(t * 1.5 + i) * 2, y - 26 * k); g.stroke(); } }
      } else if (kind === 'dirt' || kind === 'stone') {
        if (i % 9 === 0 && kind === 'stone') { ell(g, x, y + 8 * k, 60 * k, 13 * k, alpha(pal.top, 0.35)); ell(g, x - 14 * k, y + 5 * k, 24 * k, 4 * k, 'rgba(255,255,255,0.35)'); }
        else if (i % 3 === 0) { g.strokeStyle = shade(base, 0.62); g.lineWidth = 2.5 * k; g.beginPath(); g.moveTo(x, y); g.lineTo(x + 18 * k, y + 6 * k); g.lineTo(x + 30 * k, y - 2 * k); g.lineTo(x + 52 * k, y + 5 * k); g.stroke(); }
        else { ell(g, x, y, 14 * k, 6 * k, shade(base, 0.7)); ell(g, x - 3 * k, y - 2 * k, 8 * k, 3 * k, shade(base, 1.12)); }
      } else if (kind === 'sand') {
        if (i % 6 === 0) { ell(g, x, y, 18 * k, 8 * k, shade('#B98A55', dark)); ell(g, x - 4 * k, y - 3 * k, 9 * k, 3.5 * k, shade('#D2A872', dark)); }
        else { g.strokeStyle = shade(base, i % 2 ? 1.07 : 0.88); g.lineWidth = 3.5 * k; g.lineCap = 'round'; g.beginPath(); g.moveTo(x - 60 * k, y); g.quadraticCurveTo(x, y - 10 * k, x + 60 * k, y); g.stroke(); }
      }
    }
  };
}
function groundLayer(pal, groundY, kind = 'grass') {
  const detail = ['grass', 'dirt', 'stone', 'sand'].includes(kind) ? groundDetail(pal, groundY, kind) : null;
  const L = groundLayerBase(pal, groundY, kind);
  return detail ? { p: L.p, draw(g, t) { L.draw(g, t); detail(g, t); } } : L;
}
// light that comes from somewhere: a glow round every lamp and a pool of light on the ground (dusk and night only)
function glowLayer(pal, time, groundY, kind) {
  const spots = kind === 'street' ? [300, 1100, 1900].map((x) => ({ x, y: groundY - 560, gy: groundY - 80 })) : kind === 'room' ? [{ x: 1200, y: 236, gy: groundY - 20, wall: true }] : [];
  const a = time === 'night' ? 1 : 0.6;
  return { p: 1, draw(g, t) {
    g.save(); g.globalCompositeOperation = 'lighter';
    spots.forEach((s, i) => {
      const fl = 1 + Math.sin(t * 2.3 + i * 1.7) * 0.03;
      if (!s.wall) { const gr = g.createRadialGradient(s.x, s.y, 6, s.x, s.y, 420 * fl); gr.addColorStop(0, `rgba(255,225,150,${0.5 * a})`); gr.addColorStop(1, 'rgba(255,225,150,0)'); g.fillStyle = gr; g.fillRect(s.x - 440, s.y - 440, 880, 880); }
      g.save(); g.translate(s.x, s.gy); g.scale(1, 0.2); const gp = g.createRadialGradient(0, 0, 10, 0, 0, 420); gp.addColorStop(0, `rgba(255,220,140,${0.34 * a})`); gp.addColorStop(1, 'rgba(255,220,140,0)'); g.fillStyle = gp; g.fillRect(-440, -440, 880, 880); g.restore();
    });
    g.restore();
  } };
}
// the study (every video opens and ends here): wall lights, a moulding, a globe and a chest at the edges of the picture
function studyDetail(groundY) {
  const floorY = groundY - 130;
  return { p: 0.97, draw(g, t) {
    g.fillStyle = 'rgba(255,255,255,0.05)'; g.fillRect(-900, floorY - 230, WW + 1800, 14); g.fillStyle = 'rgba(0,0,0,0.22)'; g.fillRect(-900, floorY - 216, WW + 1800, 10);
    [700, 1700].forEach((x, i) => {
      const y = floorY - 560, fl = 1 + Math.sin(t * 1.7 + i * 2.1) * 0.04;
      g.fillStyle = '#C98B2E'; g.fillRect(x - 6, y - 34, 12, 60); poly(g, [[x - 34, y + 70], [x + 34, y + 70], [x + 20, y + 20], [x - 20, y + 20]], '#E8D6A8', INKC, 4); g.beginPath(); g.ellipse(x, y + 70, 34, 7, 0, 0, TAU); g.fillStyle = '#FFE9A8'; g.fill();
      g.save(); g.globalCompositeOperation = 'lighter'; const gr = g.createRadialGradient(x, y + 90, 8, x, y + 90, 300 * fl); gr.addColorStop(0, 'rgba(255,215,140,0.24)'); gr.addColorStop(1, 'rgba(255,215,140,0)'); g.fillStyle = gr; g.fillRect(x - 320, y - 240, 640, 640); g.restore();
    });
    g.save(); g.translate(690, floorY + 60); g.scale(0.9, 0.9); drawProp(g, 'globe', {}); g.restore();
    g.save(); g.translate(1740, floorY + 70); g.scale(0.8, 0.8); drawProp(g, 'chest', {}); g.restore();
  } };
}
const INKC = '#2A2036';
// a band of trees as one flat colour (several bands at different depths make a forest); pines or round crowns
function treeBand(p, base, col, seed, h, round = false) {
  return { p, draw(g, t) {
    for (let i = 0; i < 26; i++) {
      const x = -500 + i * 170 + rnd(i * 3 + seed) * 90, hh = h * (0.7 + rnd(i * 5 + seed) * 0.7), w = hh * 0.34;
      g.fillStyle = col; g.fillRect(x - w * 0.09, base - hh * 0.3, w * 0.18, hh * 0.3 + 40);
      if (round) { g.beginPath(); g.ellipse(x, base - hh * 0.62, w * 0.85, hh * 0.42, 0, 0, TAU); g.fill(); g.beginPath(); g.ellipse(x - w * 0.45, base - hh * 0.46, w * 0.55, hh * 0.28, 0, 0, TAU); g.fill(); }
      else for (let k = 0; k < 4; k++) { const y = base - hh * (0.28 + k * 0.2), ww = w * (1 - k * 0.2) * (1 + Math.sin(t * 0.6 + i) * 0.01); poly(g, [[x - ww, y], [x, y - hh * 0.34], [x + ww, y]], col); }
    }
  } };
}
// mist that drifts along the ground (in the set itself, so every shot of a forest or a graveyard has it)
function mistLayer(pal, groundY, strength) {
  return { p: 0.9, draw(g, t) {
    for (let i = 0; i < 8; i++) {
      const wr = WW + 1600, x = ((rnd(i + 40) * wr + t * (6 + rnd(i + 43) * 10)) % wr) - 800, y = groundY - 40 + rnd(i + 41) * 120, rx = 360 + rnd(i + 42) * 380, ry = 60 + rnd(i + 44) * 60;
      g.save(); g.translate(x, y); g.scale(1, ry / rx); const gr = g.createRadialGradient(0, 0, 0, 0, 0, rx); gr.addColorStop(0, `rgba(215,222,240,${0.3 * strength})`); gr.addColorStop(1, 'rgba(215,222,240,0)'); g.fillStyle = gr; g.fillRect(-rx, -rx, rx * 2, rx * 2); g.restore();
    }
  } };
}
// a graveyard: stones of three kinds in rows, an iron fence, a bare tree
function graves(pal, groundY, time) {
  const dark = pal === PAL.night ? 0.5 : pal === PAL.dusk ? 0.75 : 0.95, stone = shade('#8E93A6', dark), line = shade('#2A2A3A', dark);
  return { p: 0.75, draw(g, t) {
    g.strokeStyle = line; g.lineWidth = 5;
    for (let x = -600; x < WW + 600; x += 38) { g.beginPath(); g.moveTo(x, groundY - 150); g.lineTo(x, groundY - 262); g.stroke(); poly(g, [[x - 5, groundY - 262], [x, groundY - 280], [x + 5, groundY - 262]], line); }
    g.beginPath(); g.moveTo(-600, groundY - 230); g.lineTo(WW + 600, groundY - 230); g.moveTo(-600, groundY - 175); g.lineTo(WW + 600, groundY - 175); g.stroke();
    for (let i = 0; i < 16; i++) {
      const x = -400 + i * 260 + rnd(i * 7) * 120, y = groundY - 60 + rnd(i * 3) * 30, k = i % 3, s = 1.25 + rnd(i * 5) * 0.55;
      g.save(); g.translate(x, y); g.scale(s, s); g.fillStyle = stone;
      if (k === 0) { rr(g, -34, -110, 68, 110, 6); g.fill(); g.beginPath(); g.ellipse(0, -110, 34, 30, 0, Math.PI, 0); g.fill(); }
      else if (k === 1) { g.fillRect(-9, -150, 18, 150); g.fillRect(-36, -112, 72, 16); }
      else { poly(g, [[-26, 0], [-18, -140], [0, -170], [18, -140], [26, 0]], stone); g.fillStyle = shade('#6A6F82', dark); g.fillRect(-32, -10, 64, 12); }
      g.restore();
    }
    g.strokeStyle = shade('#1E1B2A', dark); g.lineCap = 'round';                                // the bare tree
    const bx = 820, by = groundY - 70, br = (x0, y0, a, len, w, d) => { const x1 = x0 + Math.cos(a) * len, y1 = y0 - Math.sin(a) * len; g.lineWidth = w; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke(); if (d > 0) { br(x1, y1, a + 0.5 + Math.sin(t * 0.4 + d) * 0.015, len * 0.72, w * 0.68, d - 1); br(x1, y1, a - 0.45, len * 0.7, w * 0.66, d - 1); } };
    br(bx, by, Math.PI / 2 + 0.05, 230, 26, 5);
  } };
}
// the room: a clock on the wall, a rug under the actors, a plant in the corner
function roomExtras(pal, groundY) {
  const floorY = groundY - 130, dark = pal === PAL.night ? 0.55 : pal === PAL.dusk ? 0.8 : 1;
  const wall = { p: 0.94, draw(g, t) { g.save(); g.translate(1000, floorY - 430); g.scale(0.75, 0.75); drawProp(g, 'clock', { t }); g.restore(); } };
  const floor = { p: 1, draw(g, t) {
    rr(g, 690, groundY - 40, 1020, 230, 26); g.fillStyle = shade('#8C2F3A', dark); g.fill();
    rr(g, 720, groundY - 20, 960, 190, 18); g.strokeStyle = shade('#E0B25A', dark); g.lineWidth = 6; g.stroke();
    for (let i = 0; i < 9; i++) { g.fillStyle = alpha('#E0B25A', 0.35 * dark); g.fillRect(760 + i * 100, groundY + 6, 40, 4); g.fillRect(760 + i * 100, groundY + 150, 40, 4); }
    g.save(); g.translate(1730, groundY + 10); poly(g, [[-46, -70], [46, -70], [34, 0], [-34, 0]], shade('#B5643C', dark), INKC, 4); g.translate(0, -70); g.scale(0.55, 0.55); drawProp(g, 'bush', {}); g.restore();
  } };
  return [wall, floor];
}
// wires across the street with birds on them
function wires(pal, groundY, time) {
  return { p: 0.6, draw(g, t) {
    g.strokeStyle = alpha('#241F3E', 0.6); g.lineWidth = 3;
    [[-900, groundY - 980, 4400, 120], [-900, groundY - 900, 4400, 90]].forEach(([x0, y0, w, sag]) => { g.beginPath(); g.moveTo(x0, y0); g.quadraticCurveTo(x0 + w / 2, y0 + sag * 2, x0 + w, y0); g.stroke(); });
    if (time === 'night') return;
    for (let i = 0; i < 4; i++) { const x = 500 + i * 430 + rnd(i) * 80, y = groundY - 980 + 2 * 120 * 0.5 - 6 + Math.sin(x * 0.0014) * 0, hop = Math.max(0, Math.sin(t * 1.3 + i * 2.1)) ** 8 * 8;
      g.fillStyle = 'rgba(36,31,62,0.85)'; g.beginPath(); g.ellipse(x, y - 16 - hop, 17, 12, 0, 0, TAU); g.fill(); g.beginPath(); g.arc(x + 14, y - 26 - hop, 8, 0, TAU); g.fill(); poly(g, [[x + 21, y - 27 - hop], [x + 31, y - 24 - hop], [x + 21, y - 22 - hop]], '#C98B2E'); poly(g, [[x - 14, y - 16 - hop], [x - 34, y - 8 - hop], [x - 12, y - 8 - hop]], 'rgba(36,31,62,0.85)'); }
  } };
}
// a ship far out at sea
function farShip(pal, groundY) {
  return { p: 0.12, draw(g, t) { const x = 700 + Math.sin(t * 0.05) * 140 + t * 4 % 600, y = groundY - 262 + Math.sin(t * 0.9) * 2; g.save(); g.translate(x, y); g.fillStyle = shade(pal.far, 0.7); poly(g, [[-70, 0], [70, 0], [52, 22], [-54, 22]], shade(pal.far, 0.7)); poly(g, [[-4, -4], [-4, -86], [44, -8]], shade(pal.far, 0.82)); poly(g, [[-10, -4], [-10, -70], [-48, -8]], shade(pal.far, 0.9)); g.restore(); } };
}
// dark shapes at the bottom edge of the picture, in front of the actors: depth without hiding a face
function foregroundLow(kind, pal, groundY) {
  const col = shade(pal.near, 0.3);
  return { p: 1.22, front: true, draw(g, t) {
    [-60, 820, 1590, 2500].forEach((x, i) => {
      const y = groundY + 520 + (i % 2) * 20;
      g.save(); g.translate(x, y); g.fillStyle = col;
      if (kind === 'street' || kind === 'city') { if (i % 2) { g.fillRect(-60, -150, 120, 150); g.fillRect(-72, -164, 144, 18); } else { g.fillRect(-52, -170, 104, 170); g.beginPath(); g.ellipse(0, -170, 52, 14, 0, 0, TAU); g.fill(); g.fillRect(-56, -110, 112, 10); } }
      else if (kind === 'desert') { if (i % 2) { g.beginPath(); g.ellipse(0, -30, 90, 34, 0, 0, TAU); g.fill(); g.beginPath(); g.ellipse(70, -12, 50, 20, 0, 0, TAU); g.fill(); } else { rr(g, -22, -250, 44, 250, 22); g.fill(); rr(g, -86, -170, 28, 90, 14); g.fill(); rr(g, -86, -100, 80, 26, 13); g.fill(); rr(g, 58, -210, 28, 100, 14); g.fill(); rr(g, 6, -120, 80, 26, 13); g.fill(); } }
      else if (kind === 'sea') { rr(g, -22, -160, 44, 160, 10); g.fill(); g.beginPath(); g.ellipse(0, -160, 30, 12, 0, 0, TAU); g.fill(); g.strokeStyle = col; g.lineWidth = 14; g.lineCap = 'round'; g.beginPath(); g.moveTo(-22, -110); g.quadraticCurveTo(-120, -70, -150, -10); g.stroke(); }
      else if (kind === 'forest') { for (let k = -3; k <= 3; k++) { g.save(); g.rotate(k * 0.3 + Math.sin(t * 1.1 + k + i) * 0.03); g.beginPath(); g.ellipse(0, -130, 22, 130, 0, 0, TAU); g.fill(); g.restore(); } }
      else if (kind === 'graveyard') { if (i % 2) { g.fillRect(-9, -190, 18, 190); g.fillRect(-40, -150, 80, 16); } else { rr(g, -38, -150, 76, 150, 8); g.fill(); g.beginPath(); g.ellipse(0, -150, 38, 34, 0, Math.PI, 0); g.fill(); } }
      else if (kind === 'room') { for (let k = -3; k <= 3; k++) { g.save(); g.rotate(k * 0.28 + Math.sin(t * 1.2 + k) * 0.03); g.beginPath(); g.ellipse(0, -120, 24, 120, 0, 0, TAU); g.fill(); g.restore(); } }
      g.restore();
    });
  } };
}
function groundLayerBase(pal, groundY, kind = 'grass') {
  return { p: 1, draw(g, t) {
    if (kind === 'grass') { vgrad(g, -900, groundY - 120, WW + 1800, 700, [[0, pal.grass], [1, shade(pal.grass, 0.8)]]); g.fillStyle = shade(pal.grass, 0.8); g.fillRect(-900, groundY + 580, WW + 1800, 2400); for (let i = 0; i < 90; i++) { const x = rnd(i) * (WW + 600) - 300, y = groundY - 110 + rnd(i + 50) * 520; g.strokeStyle = shade(pal.grass, i % 2 ? 1.18 : 0.78); g.lineWidth = 4; g.beginPath(); g.moveTo(x, y); g.lineTo(x - 6, y - 16); g.moveTo(x, y); g.lineTo(x + 7, y - 14); g.stroke(); }
      g.beginPath(); g.moveTo(-900, groundY - 120); for (let x = -900; x <= WW + 900; x += 40) g.lineTo(x, groundY - 120 - Math.sin(x * 0.01) * 6); g.lineTo(WW + 900, groundY - 150); g.lineTo(-900, groundY - 150); g.closePath(); g.fillStyle = shade(pal.grass, 1.12); g.fill(); }
    else if (kind === 'dirt') { g.fillStyle = pal.dirt; g.fillRect(-900, groundY - 140, WW + 1800, 2400); g.fillStyle = shade(pal.dirt, 0.9); g.fillRect(-900, groundY + 100, WW + 1800, 2400); for (let i = 0; i < 60; i++) { const x = rnd(i) * (WW + 600) - 300, y = groundY - 120 + rnd(i + 30) * 500; ell(g, x, y, 30 + rnd(i + 3) * 40, 6, shade(pal.dirt, 0.82)); } }
    else if (kind === 'wood') { g.fillStyle = shade(pal.wall, 0.6); g.fillRect(-900, groundY - 130, WW + 1800, 2400); g.fillStyle = shade(pal.wall, 0.42); g.fillRect(-900, groundY - 140, WW + 1800, 26); for (let y = groundY - 100, k = 0; y < 2100; y += 64 + k * 8, k++) { g.fillStyle = k % 2 ? shade(pal.wall, 0.55) : shade(pal.wall, 0.64); g.fillRect(-900, y, WW + 1800, 60 + k * 8); for (let x = -900 + ((k * 211) % 300); x < WW + 900; x += 360 + k * 30) { g.fillStyle = shade(pal.wall, 0.44); g.fillRect(x, y, 4, 60 + k * 8); } } }
    else if (kind === 'stone') { g.fillStyle = shade(pal.dirt, 0.8); g.fillRect(-900, groundY - 120, WW + 1800, 2400); for (let y = groundY - 120, k = 0; y < 2100; y += 70 + k * 6, k++) for (let x = -900 + (k % 2) * 60; x < WW + 900; x += 130 + k * 8) { rr(g, x + 3, y + 3, 124 + k * 8, 64 + k * 6, 10); g.fillStyle = shade(pal.dirt, 0.7 + ((x * 7 + y * 3) % 5) * 0.04); g.fill(); } }
    else if (kind === 'sand') { g.fillStyle = '#E8C98A'; g.fillRect(-900, groundY - 120, WW + 1800, 2400); g.fillStyle = '#D9B773'; g.fillRect(-900, groundY + 140, WW + 1800, 2400); }
  } };
}
function dressLayer(def, groundY) {
  const items = def.dress || [];
  if (!items.length) return null;
  return { p: 1, draw(g, t) { items.slice().sort((a, b) => (a.d ?? 1) - (b.d ?? 1)).forEach((it) => { const d = it.d ?? 0; g.save(); g.translate(600 + (it.x ?? 50) * 12, groundY + (d - 1) * 70 - 6); const s = (it.s || 1) * (0.78 + d * 0.22); g.scale(s, s); drawProp(g, it.item, { c: it.c, text: it.text, t }); g.restore(); }); } };
}

function skyline(p, base, col, seed, windows, lit, smoke) {
  return { p, draw(g, t) { let x = -700; let i = 0; while (x < WW + 700) { const w = 110 + rnd(seed + i) * 130, h = 200 + rnd(seed + i + 40) * 420; rr(g, x, base - h, w, h + 400, 3); g.fillStyle = col; g.fill();
    if (rnd(seed + i + 7) > 0.6) poly(g, [[x - 6, base - h], [x + w / 2, base - h - 60], [x + w + 6, base - h]], shade(col, 0.88));
    if (windows) for (let wy = base - h + 30; wy < base - 20; wy += 46) for (let wx = x + 16; wx < x + w - 24; wx += 34) { g.fillStyle = lit && rnd(wx + wy + seed) > 0.45 ? '#FFE9A8' : shade(col, 0.82); g.fillRect(wx, wy, 16, 22); }
    if (smoke && rnd(seed + i + 3) > 0.72) { rr(g, x + w * 0.3, base - h - 90, 28, 90, 3); g.fillStyle = shade(col, 0.8); g.fill(); for (let k = 0; k < 5; k++) { const u = ((t * 0.25 + k / 5) % 1); circ(g, x + w * 0.3 + 14 + u * 40, base - h - 90 - u * 260, 22 + u * 46, `rgba(120,120,140,${(1 - u) * 0.4})`); } }
    x += w + 6 + rnd(seed + i + 90) * 20; i++; } } };
}
function buildings(pal, groundY, def) {
  const cols = ['#C9A878', '#B5776A', '#7FA08C', '#C98E5A', '#8C9AB8', '#D8C090', '#A8856A'];
  return { p: 0.92, draw(g, t) { let x = -300, i = 0; const base = groundY - 120;
    while (x < WW + 300) { const w = 300 + rnd(i) * 130, h = 380 + rnd(i + 11) * 200, c = shade(cols[i % cols.length], pal === PAL.night ? 0.45 : pal === PAL.dusk ? 0.8 : 1); const shop = i === (def.signIndex ?? 2);
      rr(g, x, base - h, w, h, 4); g.fillStyle = c; g.fill(); g.fillStyle = 'rgba(0,0,0,0.12)'; g.fillRect(x + w - 26, base - h, 26, h);
      rr(g, x - 8, base - h - 26, w + 16, 30, 3); g.fillStyle = shade(c, 0.78); g.fill();
      for (let r = 0; r < 2; r++) for (let k = 0; k < 3; k++) { const wx = x + 36 + k * (w - 90) / 2.2, wy = base - h + 50 + r * 130; rr(g, wx, wy, 52, 80, 4); g.fillStyle = pal === PAL.night || pal === PAL.dusk ? '#FFE0A0' : '#9CC8DC'; g.fill(); g.strokeStyle = shade(c, 0.6); g.lineWidth = 5; g.stroke(); }
      rr(g, x + w / 2 - 36, base - 190, 72, 190, 4); g.fillStyle = shade(c, 0.55); g.fill();
      if (shop) { g.save(); g.translate(x + w / 2, base - 214); drawProp(g, 'sign', { text: def.sign || 'SHOP', c: '#F4EAD0' }); g.restore(); }
      for (let k = 0; k < 6; k++) poly(g, [[x + k * (w / 6), base - 190], [x + (k + 1) * (w / 6), base - 190], [x + (k + 1) * (w / 6) - 5, base - 150], [x + k * (w / 6) + 5, base - 150]], k % 2 ? '#F4F1E8' : '#C8283A');
      x += w + 10; i++; } } };
}

function roomLayers(pal, groundY, def) {
  const floorY = groundY - 130, wallC = pal.wall;
  const wall = { p: 0.94, draw(g, t) {
    g.fillStyle = wallC; g.fillRect(-900, -900, WW + 1800, floorY + 2600);
    for (let x = -800; x < WW + 800; x += 90) for (let y = -60; y < floorY - 300; y += 110) { circ(g, x + ((y / 110) % 2) * 45, y, 6, shade(wallC, 0.9)); }
    g.fillStyle = shade(wallC, 0.78); g.fillRect(-900, floorY - 300, WW + 1800, 300); g.fillStyle = shade(wallC, 0.6); g.fillRect(-900, floorY - 306, WW + 1800, 10);
    // window with a view
    g.save(); if (WIDE) { g.translate(1200, floorY - 330); g.scale(0.62, 0.62); g.translate(-1200, -880); }
        const wx = 380, wy = 360; rr(g, wx - 14, wy - 14, 388, 548, 8); g.fillStyle = shade(wallC, 0.5); g.fill(); vgrad(g, wx, wy, 360, 520, [[0, pal.top], [1, pal.bot]]); g.fillStyle = pal.far; g.fillRect(wx, wy + 380, 360, 140); g.fillStyle = shade(wallC, 0.5); g.fillRect(wx + 172, wy, 16, 520); g.fillRect(wx, wy + 250, 360, 16);
    // pictures
    [[1250, 420, 220, 280], [1560, 520, 160, 200]].forEach(([x, y, w, h], i) => { rr(g, x - 10, y - 10, w + 20, h + 20, 6); g.fillStyle = WOOD(); g.fill(); g.fillStyle = i ? pal.far : '#C9B58A'; g.fillRect(x, y, w, h); circ(g, x + w * 0.35, y + h * 0.4, w * 0.2, i ? '#F4C542' : '#8C5A3A'); });
    // hanging lamp
    g.strokeStyle = '#3A3F55'; g.lineWidth = 6; g.beginPath(); g.moveTo(1200, -100); g.lineTo(1200, 160); g.stroke(); poly(g, [[1140, 230], [1260, 230], [1230, 160], [1170, 160]], '#3A3F55'); circ(g, 1200, 236, 22, '#FFE9A8');
    const gr = g.createRadialGradient(1200, 240, 10, 1200, 240, 620); gr.addColorStop(0, 'rgba(255,225,150,0.35)'); gr.addColorStop(1, 'rgba(255,225,150,0)'); g.fillStyle = gr; g.fillRect(500, -300, 1400, 1400); g.restore();
  } };
  const floor = groundLayer(pal, groundY, 'wood');
  return [wall, floor, ...roomExtras(pal, groundY)];
}
const WOOD = () => '#6B4526';

function studyLayers(pal, groundY, def) {
  const floorY = groundY - 130, wall = pal.wall, PY = WIDE ? 140 : 0;
  const back = { p: 0.94, draw(g, t) {
    g.fillStyle = shade('#3A2A55', 1); vgrad(g, -900, -900, WW + 1800, floorY + 900, [[0, '#2A2748'], [1, '#3B3466']]); g.fillStyle = '#3B3466'; g.fillRect(-900, floorY, WW + 1800, 2600);
    for (let x = -800; x < WW + 800; x += 120) for (let y = -60; y < floorY; y += 120) { g.fillStyle = 'rgba(255,255,255,0.035)'; g.beginPath(); g.arc(x + ((y / 120) % 2) * 60, y, 8, 0, TAU); g.fill(); }
    g.fillStyle = '#241F3E'; g.fillRect(-900, floorY - 120, WW + 1800, 2600);
    [WIDE ? 520 : 260, WIDE ? 1880 : 2140].forEach((x) => { g.save(); g.translate(x, floorY); g.scale(1.25, 1.25); drawProp(g, 'bookshelf', {}); g.restore(); });
    // the story panel (the film draws the story's key picture here)
    rr(g, 1200 - 330, 440 + PY, 660, 520, 16); g.fillStyle = '#F4EAD0'; g.fill(); g.strokeStyle = '#C98B2E'; g.lineWidth = 14; g.stroke();
    const gr = g.createRadialGradient(1200, 640 + PY, 10, 1200, 640 + PY, 900); gr.addColorStop(0, 'rgba(255,225,150,0.28)'); gr.addColorStop(1, 'rgba(255,225,150,0)'); g.fillStyle = gr; g.fillRect(0, -200, WW, 1500);
  } };
  const floor = { p: 1, draw(g, t) { g.fillStyle = '#4A3322'; g.fillRect(-900, groundY - 120, WW + 1800, 2400); for (let y = groundY - 120, k = 0; y < 2100; y += 64 + k * 8, k++) { g.fillStyle = k % 2 ? '#3E2A1C' : '#553A28'; g.fillRect(-900, y, WW + 1800, 60 + k * 8); } rr(g, 600, groundY - 40, 1200, 220, 20); g.fillStyle = '#8C2F3A'; g.fill(); rr(g, 640, groundY - 20, 1120, 180, 14); g.strokeStyle = '#F4C542'; g.lineWidth = 5; g.stroke(); } };
  return [back, floor];
}

function seaLayers(pal, groundY, def) {
  const yH = groundY - 420;
  const water = { p: 0.3, draw(g, t) { vgrad(g, -900, yH, WW + 1800, 2200, [[0, shade('#3F7FC4', pal === PAL.night ? 0.35 : pal === PAL.dusk ? 0.7 : 1)], [1, shade('#1F4E8C', pal === PAL.night ? 0.35 : 0.9)]]);
    for (let i = 0; i < 22; i++) { const y = yH + 20 + i * i * 2.4, a = 0.1 + i * 0.01; g.beginPath(); for (let x = -900; x <= WW + 900; x += 30) g.lineTo(x, y + Math.sin(x * 0.012 + t * (0.8 + i * 0.05) + i) * (4 + i * 0.6)); g.strokeStyle = `rgba(255,255,255,${a})`; g.lineWidth = 2 + i * 0.1; g.stroke(); } } };
  const front = { p: 1.15, front: true, draw(g, t) { g.beginPath(); g.moveTo(-900, 2300); for (let x = -900; x <= WW + 900; x += 30) g.lineTo(x, groundY + 330 + Math.sin(x * 0.006 + t * 1.6) * 26); g.lineTo(WW + 900, 2300); g.closePath(); g.fillStyle = 'rgba(31,78,140,0.88)'; g.fill(); } };
  const deck = def.deck ? { p: 1, draw(g, t) { g.fillStyle = '#8C5A3A'; g.fillRect(-900, groundY - 120, WW + 1800, 2400); for (let y = groundY - 120, k = 0; y < 2100; y += 70, k++) { g.fillStyle = k % 2 ? '#7A4C30' : '#9A6642'; g.fillRect(-900, y, WW + 1800, 66); } g.fillStyle = '#6B4526'; g.fillRect(-900, groundY - 330, WW + 1800, 22); for (let x = -900; x < WW + 900; x += 160) g.fillRect(x, groundY - 330, 16, 220); } } : null;
  return { water, front, deck };
}

function mapLayer(def) {
  return { p: 0, draw(g, t) {
    vgrad(g, -100, -100, WW, WH + 200, [[0, '#E9D6A8'], [1, '#D2B987']]);
    for (let i = 0; i < 30; i++) ell(g, rnd(i) * 1080, rnd(i + 20) * 1920, 40 + rnd(i + 9) * 90, 30 + rnd(i + 3) * 60, 'rgba(150,110,60,0.07)');
    // seas and land
    g.fillStyle = 'rgba(111,160,196,0.45)'; g.fillRect(-100, -100, 1300, 2200);
    const land = [[620, 560, 330], [380, 1140, 250], [760, 1380, 300]];
    land.forEach(([x, y, r], i) => { g.beginPath(); for (let a = 0; a <= TAU + 0.1; a += 0.2) g.lineTo(x + Math.cos(a) * (r + Math.sin(a * 3 + i) * 50), y + Math.sin(a) * (r * 0.7 + Math.cos(a * 4 + i) * 36)); g.closePath(); g.fillStyle = '#C8B07A'; g.fill(); g.strokeStyle = '#8C6B3A'; g.lineWidth = 6; g.stroke(); });
    for (let y = 80; y < 1900; y += 60) { g.strokeStyle = 'rgba(63,127,196,0.35)'; g.lineWidth = 2; g.beginPath(); g.moveTo(40, y); g.quadraticCurveTo(80, y - 10, 120, y); g.stroke(); }
    // compass
    g.save(); g.translate(880, 1620); circ(g, 0, 0, 90, 'rgba(255,255,255,0.35)'); poly(g, [[0, -86], [16, 0], [0, 86], [-16, 0]], '#8C2F3A'); poly(g, [[-86, 0], [0, -16], [86, 0], [0, 16]], '#2F4E8F'); g.fillStyle = '#2B1A10'; g.font = '900 30px Inter, sans-serif'; g.textAlign = 'center'; g.fillText('N', 0, -100); g.restore();
    // route
    const route = def.route || [], dur = def.routeDur || 5;
    if (route.length > 1) { const prog = clamp((t % (dur + 1.5)) / dur); const pts = route.map(([x, y]) => [x / 100 * 1080, y / 100 * 1920]); let total = 0; const L = []; for (let i = 1; i < pts.length; i++) { const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); L.push(d); total += d; }
      let left = prog * total; g.beginPath(); g.moveTo(...pts[0]); let end = pts[0]; for (let i = 1; i < pts.length && left > 0; i++) { const f = Math.min(1, left / L[i - 1]); end = [lerp(pts[i - 1][0], pts[i][0], f), lerp(pts[i - 1][1], pts[i][1], f)]; g.lineTo(...end); left -= L[i - 1]; }
      g.setLineDash([26, 18]); g.strokeStyle = '#C8283A'; g.lineWidth = 12; g.lineCap = 'round'; g.stroke(); g.setLineDash([]); circ(g, end[0], end[1], 20, '#C8283A'); circ(g, end[0], end[1], 8, '#F4EAD0'); }
    (def.pins || []).forEach((p) => { const x = p.x / 100 * 1080, y = p.y / 100 * 1920; circ(g, x, y, 16, '#2F4E8F'); circ(g, x, y, 6, '#F4EAD0'); g.fillStyle = '#2B1A10'; g.font = '900 40px Inter, sans-serif'; g.textAlign = 'left'; g.fillText(p.label || '', x + 28, y + 12); });
    const gr = g.createRadialGradient(540, 960, 500, 540, 960, 1250); gr.addColorStop(0, 'rgba(90,50,10,0)'); gr.addColorStop(1, 'rgba(90,50,10,0.45)'); g.fillStyle = gr; g.fillRect(-100, -100, 1300, 2200);
  } };
}
function cardLayer(pal) {
  return { p: 0, draw(g, t) { vgrad(g, -100, -100, WW, WH + 200, [[0, '#17203A'], [1, '#243A6B']]); for (let i = -6; i < 16; i++) { g.fillStyle = 'rgba(255,255,255,0.03)'; g.beginPath(); g.moveTo(i * 120 + t * 12, 0); g.lineTo(i * 120 + 60 + t * 12, 0); g.lineTo(i * 120 - 400 + 60 + t * 12, 1920); g.lineTo(i * 120 - 400 + t * 12, 1920); g.closePath(); g.fill(); } } };
}

/** build a set from its definition { id, kind, time, sign, dress, deck, route, pins } */
function raysLayer(pal, groundY, time) {
  return { p: 0.08, draw(g, t) { const sx = 1500, sy = sunY(groundY, time); g.save(); g.globalCompositeOperation = 'lighter';
    for (let i = 0; i < 9; i++) { const a = -0.5 + i * 0.34 + Math.sin(t * 0.18 + i) * 0.05, w = 0.07 + 0.03 * Math.sin(t * 0.4 + i * 2); g.beginPath(); g.moveTo(sx, sy); g.lineTo(sx + Math.cos(a + w) * 3400, sy + Math.sin(a + w) * 3400); g.lineTo(sx + Math.cos(a - w) * 3400, sy + Math.sin(a - w) * 3400); g.closePath(); g.fillStyle = alpha(pal.sun, 0.05); g.fill(); }
    g.restore(); } };
}
function birdsLayer(groundY) {
  return { p: 0.14, draw(g, t) { g.strokeStyle = 'rgba(40,50,70,0.75)'; g.lineWidth = 5; g.lineCap = 'round';
    for (let i = 0; i < 5; i++) { const x = ((rnd(i) * 3000 + t * (46 + i * 8)) % 3800) - 700, y = (WIDE ? 600 : 260) + rnd(i + 5) * (WIDE ? 200 : (groundY - 1200) * 0.6) + Math.sin(t * 0.8 + i) * 18, f = Math.sin(t * 9 + i * 2) * 14, s = 1 + rnd(i + 9) * 0.6;
      g.beginPath(); g.moveTo(x - 26 * s, y - f * s); g.quadraticCurveTo(x - 10 * s, y - 6 * s, x, y); g.quadraticCurveTo(x + 10 * s, y - 6 * s, x + 26 * s, y - f * s); g.stroke(); } } };
}
function foregroundGrass(pal, groundY) {
  return { p: 1.22, front: true, draw(g, t) { for (let i = 0; i < 70; i++) { const x = -500 + i * 52 + rnd(i) * 30, h = 70 + rnd(i + 3) * 120, sway = Math.sin(t * 1.6 + i) * 9, base = groundY + 470 + rnd(i + 8) * 40; g.beginPath(); g.moveTo(x - 14, base); g.quadraticCurveTo(x - 4 + sway * 0.5, base - h * 0.6, x + sway, base - h); g.quadraticCurveTo(x + 6 + sway * 0.5, base - h * 0.6, x + 14, base); g.closePath(); g.fillStyle = shade(pal.near, i % 3 ? 0.62 : 0.5); g.fill(); } } };
}
function windowBeams(time) {
  return { p: 1, front: true, draw(g, t) { if (time === 'night') return; const a = 0.06 + 0.02 * Math.sin(t * 0.5); g.save(); g.globalCompositeOperation = 'lighter'; [[380, 740, 760, 1260], [520, 740, 1020, 1500]].forEach(([x0, x1, y1, xx], i) => { g.beginPath(); g.moveTo(x0, 360); g.lineTo(x1, 360); g.lineTo(x1 + 520 + i * 160, 1560); g.lineTo(x0 + 420 + i * 160, 1560); g.closePath(); g.fillStyle = `rgba(255,238,190,${a * (i ? 0.6 : 1)})`; g.fill(); }); g.restore(); } };
}

export function makeSet(def) {
  const kind = KINDS.includes(def.kind) ? def.kind : 'field', time = TIMES.includes(def.time) ? def.time : 'day', pal = PAL[time], groundY = def.groundY || 1400;
  const L = [];
  const add = (l) => { if (l) L.push(l); };
  if (kind === 'map') { add(mapLayer(def)); return { kind, time, groundY, layers: L, light: null, bare: true }; }
  if (kind === 'card') { add(cardLayer(pal)); return { kind, time, groundY, layers: L, light: null, bare: true }; }
  if (kind === 'room') { roomLayers(pal, groundY, def).forEach(add); add(dressLayer(def, groundY)); add(windowBeams(time)); if (time !== 'day') add(glowLayer(pal, time, groundY, 'room')); add(foregroundLow('room', pal, groundY)); return { kind, time, groundY, layers: L, light: pal.light, indoor: true }; }
  if (kind === 'study') { studyLayers(pal, groundY, def).forEach(add); add(studyDetail(groundY)); add(dressLayer(def, groundY)); return { kind, time, groundY, layers: L, light: null, indoor: true, panel: { x: 1200, y: 700 + (WIDE ? 140 : 0), w: 600, h: 460 } }; }
  add(skyLayer(pal, groundY, time, { sun: kind !== 'sea' || true }));
  add(cloudLayer(pal, groundY, time));
  if (['day', 'dawn', 'dusk'].includes(time) && kind !== 'sea') add(raysLayer(pal, groundY, time));
  if (time === 'day' || time === 'dawn') add(birdsLayer(groundY));
  if (kind === 'field') { add(hillLayer(0.25, groundY - 460, 70, 0.0032, 1, pal.far)); add(hillLayer(0.45, groundY - 300, 60, 0.0045, 3, pal.mid, true)); add(hillLayer(0.7, groundY - 190, 40, 0.006, 6, pal.near, true)); add(groundLayer(pal, groundY, 'grass')); }
  if (kind === 'street') { add(skyline(0.3, groundY - 280, shade(pal.far, 0.95), 5, false, false, false)); add(wires(pal, groundY, time)); add(buildings(pal, groundY, def)); add(groundLayer(pal, groundY, 'dirt'));
    add({ p: 1, draw(g, t) { g.fillStyle = shade(pal.dirt, 1.18); g.fillRect(-900, groundY - 140, WW + 1800, 70); for (let x = -900; x < WW + 900; x += 120) { g.fillStyle = shade(pal.dirt, 0.95); g.fillRect(x, groundY - 140, 4, 70); } [300, 1100, 1900].forEach((x) => { g.save(); g.translate(x, groundY - 110); drawProp(g, 'lamp', {}); g.restore(); }); } }); }
  if (kind === 'city') { add(skyline(0.25, groundY - 380, shade(pal.far, 1.0), 12, false, false, false)); add(skyline(0.5, groundY - 200, shade(pal.mid, 0.9), 33, true, time !== 'day', true)); add(skyline(0.8, groundY - 120, shade(pal.near, 0.85), 61, true, time !== 'day', true)); add(groundLayer(pal, groundY, 'stone')); }
  if (kind === 'desert') { add(hillLayer(0.3, groundY - 340, 80, 0.0028, 2, '#E8B77A')); add(hillLayer(0.55, groundY - 220, 70, 0.004, 5, '#D9A15F')); add(groundLayer(pal, groundY, 'sand')); }
  if (kind === 'mountain') { add({ p: 0.3, draw(g, t) { for (let i = 0; i < 6; i++) { const x = -300 + i * 520, h = 520 + rnd(i) * 300; poly(g, [[x - 360, groundY - 160], [x, groundY - 160 - h], [x + 360, groundY - 160]], pal.far); poly(g, [[x - 90, groundY - 160 - h + 230], [x, groundY - 160 - h], [x + 90, groundY - 160 - h + 230], [x + 36, groundY - 160 - h + 190], [x, groundY - 160 - h + 250], [x - 40, groundY - 160 - h + 196]], '#F4F1E8'); } } }); add(hillLayer(0.55, groundY - 250, 60, 0.004, 4, pal.mid, true)); add(groundLayer(pal, groundY, 'grass')); }
  if (kind === 'forest') { add(treeBand(0.3, groundY - 330, shade(pal.far, 0.85), 11, 430)); add(treeBand(0.5, groundY - 215, shade(pal.mid, 0.74), 21, 380, true)); add(groundLayer(pal, groundY, 'grass')); add(treeBand(0.82, groundY - 110, shade(pal.near, 0.55), 31, 520));
    add(mistLayer(pal, groundY, time === 'night' ? 1 : 0.8)); }
  if (kind === 'graveyard') { add(hillLayer(0.3, groundY - 420, 60, 0.0035, 4, shade(pal.far, 0.8))); add(graves(pal, groundY, time)); add(groundLayer(pal, groundY, 'grass')); add(mistLayer(pal, groundY, 1)); }
  if (kind === 'sea') { const s = seaLayers(pal, groundY, def); add(s.water); if (s.deck) add(s.deck); add(dressLayer(def, groundY)); add(farShip(pal, groundY)); add(s.front); add(foregroundLow('sea', pal, groundY)); return { kind, time, groundY, layers: L, light: pal.light }; }
  if (kind === 'street' && time !== 'day') add(glowLayer(pal, time, groundY, 'street'));
  add(dressLayer(def, groundY));
  if (kind === 'field' || kind === 'mountain') add(foregroundGrass(pal, groundY));
  if (['street', 'city', 'desert', 'forest', 'graveyard'].includes(kind)) add(foregroundLow(kind, pal, groundY));
  if (kind === 'forest' || kind === 'graveyard') add(foregroundGrass(pal, groundY));
  return { kind, time, groundY, layers: L, light: pal.light };
}

