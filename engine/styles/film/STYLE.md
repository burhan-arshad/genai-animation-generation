
# Film: history stories as a short film, 9:16

Flat vector people and places, drawn by code (2D canvas, no GPU, no three.js). Every scene is a layered set with parallax, the camera moves in
every shot, people act on beats, objects move, and the host (the History Student) appears only at the start (the hook) and at the end (the punchline).
Example: `example/` = **THE CARDIFF GIANT HOAX** (1869; 52 s, 19 shots).

## 1. Rules
- The host introduces (first 1-3 lines) and closes (last 1-2 lines) in his study, in front of a panel showing the story's key object. His voice then runs over the story.
- In between the story is a film: places, people, objects, cause and effect. A viewer with the sound off must understand it. Reveal each object on its spoken word.
- Camera moves in every shot (push_in, pull_out, pan, drift, crane, punch_in, handheld). At least 4 different moves and 3 framings per film, close-ups for reactions only.
- People act: a mood on a spoken word (`beats`), a gesture (arms), a walk (x0 -> x1). Objects move (rise, drop, slide, grow, shake, spin).
- Captions: one word at a time, white with a dark edge, low on the screen (y 1590). Callouts (years, numbers, names, signs) in `label`, `pop` or `stamp` style.
- Palette: flat saturated colours, navy #17203A for night and title cards, warm gold #F4C542 for emphasis, red #D9503F for danger and stamps.

## 2. Engine map (`example/src/core/`)
| file | gives you |
|---|---|
| `film.js` | `createFilm({ story, hero, makeCanvas })` -> `draw(g, t)`, `shots()`, `cues()`. Cameras, acting, props, callouts, transitions, sound cues |
| `people.js` | `drawPerson(g, look, state)`: moods, arm poses, walk, talk. Look fields = brand/brand.json (`body, pattern, hat, neck, extra, hairStyle, satchel, kid` + `skin, pants, dress`) |
| `props.js` | 52 built-in objects (`P`), `drawBlueprint` for the story's own objects (plain shapes), `PROP_SIZE` |
| `worlds.js` | `makeSet(def)`: kinds field, street, room, study (the host's), city, sea, desert, mountain, map, card; times day, dusk, night, dawn, sepia, storm |
| `fx.js` | dust, rain, snow, embers, confetti, leaves, fireflies, vignette, grain |
| `captions.js`, `timing.js` | one-word captions and the narration clock (same as the other styles) |
| `brand.js` | generated from brand/brand.json (the host's look) |

## 3. story.json (written by shorts_agent/filmboard.py, times are absolute seconds)
`{ title, meta, duration, cast{id: look}, sets{id: {kind, time, sign, deck, dress[]}}, custom{name: blueprint}, shots[] }`
shot = `{ id, at, end, set, framing, camera, focus_x, transition, effect, fx, note, actors[], props[], callouts[], panel? }`
actor = `{ who, x0, x1, d, face, mood, arms{l,r}, legs, talk, held{r}, beats[{t, mood, arms, act, face}] }`
prop = `{ name, x, d, s, t0, move, c, text }`. Stage x runs 0..100, depth d 0 (back) .. 2 (front).

## 4. QA
`node tools/capture.mjs sheet review/all.jpg 1 10` and read the sheet: every shot must show the thing its line talks about; nothing may cover a face
(callouts sit at y 210-700); people stay inside the frame. Rendering is cheap: a full film draws in about a minute.
`node tools/layout_audit.mjs` finds the same problems without drawing a pixel (people cut by the frame, a face under the captions, people on top of each other, text over a face or over other text) and exits 1 if there are any.
Layout rules the engine keeps by itself: callouts are moved off faces and off each other (`planCallouts` in film.js, geometry in `core/layout.js`), a camera move never pushes the people out of the frame, and a crane in a close-up cannot drop the face under the captions.
`shorts_agent/layout_guard.py` repairs the story data: at most 3 people per shot, 17 stage-percent apart and inside x 16..84, people stand on the ship's deck (`dy`) on a sea set, big scenery at depth 0, a hook is never cut inside a word.

## Seeing the objects (no guessing)
`python tools/dump_props.py` writes the object blueprints; serve `engine/styles/film/example` (`python -m http.server`) and open `tools/prop_gallery.html?kind=builtin&page=0` or `?kind=extra&page=2`: every ready-made object, drawn by the real engine.
`shorts_agent/objectlib2.py` holds 53 objects a mystery channel needs: sea and cold (iceberg, sled, cairn, anchor, helm, whale, submarine, shipwreck, lifebuoy, igloo, camp tent, mountain), crime and evidence (safe, handcuffs, padlock, dagger, badge, folder, telegraph key, tape recorder, typewriter, passport, flashlight, searchlight, binoculars, flask), the supernatural (ghost, ouija, crystal ball, haunted house, dead tree, bones, mummy, sarcophagus), history (cannon, pickaxe, mine entrance, mine cart, stone circle, runestone, Phaistos disc, trophy, dice), and the modern age (television, microphone, megaphone, radio mast, bicycle, balloon, blimp, parachute, meteor, backpack).
What a person holds is drawn about 150 px on its longest side (`heldScale` in film.js): a key, a book or a letter used to be a speck. People on a night or storm set get a cool rim light, so they do not melt into the dark.
The ship is a three-masted sailing ship; with people on it the layout guard makes it big (1.6x) and the crew smaller (0.8x). An object whose name is not in the library is never turned into a similar-looking one (`lock` was a clock): it becomes a drawn custom object or a labelled sign.
Blueprint objects used to lose the top of their drawing (the sprite box was 0.8 of their height): fixed in `props.js` (`finished`).

