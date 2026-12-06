# Visual check of the film engine (no browser needed)

Draws six frames of the film engine and compares them with the saved ones in `golden/`. It catches a change that breaks the look
(a missing prop, a broken set, an actor that is gone) without a render in Chrome.

```
cd tools/visual
npm install
node render.mjs               # check; exit code 1 when a frame differs more than VISUAL_TOL (default 7)
node render.mjs --update      # after a change you meant to make: save the new frames as the golden ones
node render.mjs --out frames  # also write this run's frames, to look at them
```

From pytest: `set VISUAL_TESTS=1` (Windows) or `VISUAL_TESTS=1 pytest tests/test_visual.py`.

The text is drawn with the fonts of the machine, so update the golden frames on your own machine once (`--update`) before you rely on them.
