# Faces: one picture for each feature

Binding: `docs/architecture/design-2.md` (main folder), sections 3, 6 and 7. The look is world b: **agents are quicksilver, what is yours is gold**. Nothing else may be gold.

- `<key>/Face.tsx` exports `Face(props: FaceProps)`, its styles in `<key>/face.module.css`, its reading of the answer in `<key>/read.ts` (pure, tested in `read.test.ts` against the sample).
- **Figures only from the answer.** Look at `samples/<key>__<service>.json` first (real saved answers; the holdings are made up). Positions may be worked out, a figure that is shown may not. What is missing is said in words, never drawn as zero. Use `lib/figures.ts` for every figure.
- Colours only by the variables in `look.css` (names of `styles/tokens.css`) and `color-mix`. No library beyond React, three.js where depth earns it, and plain SVG or canvas.
- The picture answers in three seconds without its text, reacts to the pointer, the keyboard and touch, arrives once in at most 900 ms, holds 60 pictures a second, is complete at once with `still`, and works at 390 px.
- Look: `http://127.0.0.1:8071/app/faces.html?face=<key>` (the lead keeps the server running). Pictures of your own with Playwright, one browser at a time.
