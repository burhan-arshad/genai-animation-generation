// Pure screen geometry for the film (no canvas, no DOM): where a person is on the screen, and where a callout can sit
// without covering a face, another callout, or leaving the frame. film.js uses it to place text; tools/layout_audit.mjs uses it to check a story.
// A box is { x0, y0, x1, y1 } in screen pixels.
export const SAFE_TOP = 90;            // nothing readable above this
export const SAFE_BOTTOM = 1430;       // the one-word captions live at y ~1590: callouts stay above them
export const SIDE = 36;                // text keeps this far from the left and right edges

export const overlaps = (a, b, pad = 0) => a.x0 < b.x1 + pad && a.x1 > b.x0 - pad && a.y0 < b.y1 + pad && a.y1 > b.y0 - pad;
export const shiftBox = (b, dx, dy) => ({ x0: b.x0 + dx, x1: b.x1 + dx, y0: b.y0 + dy, y1: b.y1 + dy });
export const area = (b) => Math.max(0, b.x1 - b.x0) * Math.max(0, b.y1 - b.y0);
export function overlapArea(a, b) {
  const w = Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0), h = Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0);
  return w > 0 && h > 0 ? w * h : 0;
}

/** a person: feet at (feetX, feetY) in the world, drawn at `scale` px per drawing unit. people.js: feet (0,0), head centre (0,-135), cap top -172.
 *  Returns the screen boxes of the whole body, of the upper body (head and chest: what text must never cover) and of the head. */
export function personBoxes(feetX, feetY, scale, cam, W, H) {
  const sx = W / 2 + (feetX - cam.x) * cam.z, sy = H / 2 + (feetY - cam.y) * cam.z, k = scale * cam.z;
  return {
    body: { x0: sx - 50 * k, x1: sx + 50 * k, y0: sy - 176 * k, y1: sy },
    upper: { x0: sx - 48 * k, x1: sx + 48 * k, y0: sy - 176 * k, y1: sy - 55 * k },
    head: { x0: sx - 42 * k, x1: sx + 42 * k, y0: sy - 176 * k, y1: sy - 92 * k },
  };
}

/** the horizontal shift that brings a text box back inside the frame */
export function fitX(box, W, side = SIDE) {
  if (box.x1 - box.x0 > W - 2 * side) return (W / 2) - (box.x0 + box.x1) / 2;
  if (box.x0 < side) return side - box.x0;
  if (box.x1 > W - side) return W - side - box.x1;
  return 0;
}

/** the vertical shift (px) for a text box: the place that costs least. `avoid` = boxes ({ box, w }, w = how bad it is to cover it: a head 8, a chest 3, other text 6).
 *  A free place nearest to the wanted one wins; if the frame is so full that there is none, the place that covers the least wins. */
export function pickShift(box, avoid, { top = SAFE_TOP, bottom = SAFE_BOTTOM, pad = 18, step = 30, max = 1300 } = {}) {
  const grow = (b) => ({ x0: b.x0 - pad, x1: b.x1 + pad, y0: b.y0 - pad, y1: b.y1 + pad });
  const cost = (dy) => {
    const b = shiftBox(box, 0, dy); if (b.y0 < top || b.y1 > bottom) return Infinity;
    return avoid.reduce((c, a) => c + (a.w ?? 1) * overlapArea(b, grow(a.box || a)), 0) + Math.abs(dy) * 5;
  };
  let best = 0, bc = cost(0);
  if (bc === 0) return 0;
  for (let d = step; d <= max; d += step) for (const dy of [-d, d]) { const c = cost(dy); if (c < bc) { bc = c; best = dy; } }
  return best;
}
