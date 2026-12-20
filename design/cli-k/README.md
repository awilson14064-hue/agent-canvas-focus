# cli_K • Mac design handoff

Mac leads the next design pass. This branch is a reference archive based on [b73644f](https://github.com/awilson14064-hue/agent-canvas-focus/commit/b73644f) and stays out of the app. Keep [PR #15](https://github.com/awilson14064-hue/agent-canvas-focus/pull/15) open for owner review. Hold Windows artwork changes, renaming, merging and release updates.

[Current vector master](../../assets/branding/agent-canvas.svg) · [1024 px PNG](../../assets/branding/agent-canvas.png) · [11-frame Windows icon](../../assets/branding/agent-canvas.ico)

<img src="../../assets/branding/agent-canvas.png" width="200" alt="Current grayscale terminal icon">

## Next comparison

The owner prefers the medium B2 borders, gently rounded turns on horizontal and vertical branches, neutral grays and a greater-than prompt inside each terminal. Preserve the old tall left window and two identical right windows. The owner rejected the A/play mark and the diagonal links. The working spelling is **cli_K**, pronounced “click”. Keep the underscore in the lettering. Naming and trademark clearance remain open.

For the Mac comparison, duplicate the current SVG locally. Compare the original **4.5** connector width with **5.5** to match the window strokes. Change only the first path's stroke width. The 128-unit viewBox has a center junction at (76,64), with branches at y=40 and 88. The small prompts have 3.75-unit strokes. Keep the two windows aligned while checking the gaps around the junction.

| Physical pixels | 16 | 24 | 32 | 48 | 64 | 80 | 96 | 128 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ICO | ![16](Frames/frame16.png) | ![24](Frames/frame24.png) | ![32](Frames/frame32.png) | ![48](Frames/frame48.png) | ![64](Frames/frame64.png) | ![80](Frames/frame80.png) | ![96](Frames/frame96.png) | ![128](Frames/frame128.png) |

[All 11 sizes](Frames/) come from the current ICO. [Mac verification](https://github.com/awilson14064-hue/agent-canvas-focus/pull/15#issuecomment-7881714978) confirmed an exact Finder and Dock match at 1024 px. In the extracted ICNS the small chevrons became specks at 16 physical pixels, looked tight at 32 and read clearly at 64+. Compare at actual sizes before deciding if a small-size adjustment is needed. [Windows native checks](https://github.com/awilson14064-hue/agent-canvas-focus/pull/7#issuecomment-7881570723) covered the earlier colored 2a7c735 revision. The current grayscale ICO passed offline checks.

## Lettering

Mac and Linux both favor D. Mac's second choice is C. The owner is still comparing options. Each lettering SVG has outlined glyphs and includes the icon as it appeared at b73644f. Replace the icon group if making a new pairing. For D, edit the custom paths in the Drawn case of [type.py](Grayscale/type.py).

| Treatment | On light | On dark |
| --- | --- | --- |
| A · Ubuntu Mono Bold | [SVG](Grayscale/cli_K-A-light.svg) | [SVG](Grayscale/cli_K-A-dark.svg) |
| B · URW Gothic Demi | [SVG](Grayscale/cli_K-B-light.svg) | [SVG](Grayscale/cli_K-B-dark.svg) |
| C · DejaVu Sans Mono Bold | [SVG](Grayscale/cli_K-C-light.svg) | [SVG](Grayscale/cli_K-C-dark.svg) |
| D · Custom rounded | [SVG](Grayscale/cli_K-D-light.svg) | [SVG](Grayscale/cli_K-D-dark.svg) |

[![Lettering comparison](Grayscale/cli_K-type.png)](Grayscale/cli_K-type.svg)

## Earlier concepts

- [Original detailed terminal](CLIK.svg) matches [14eac8e](https://github.com/awilson14064-hue/agent-canvas-focus/tree/14eac8e/assets/branding). [Original and simplified comparison](Concept/Review.svg) · [early raster study](Concept/study.png) · [white, ink, tiny, uppercase and PNG exports](Concept/) · [early reel mockups](Outro/).
- [Diagonal exploration and three separators](Branch/Comparison.svg) · [individual SVGs](Branch/) · [7d0cf6f](https://github.com/awilson14064-hue/agent-canvas-focus/tree/7d0cf6f/assets/branding). The desktop comparison included an external reference strip. The archived version preserves the original design area and omits third-party images. References were [TermSplit](https://termsplit.com/), [Junct](https://apps.apple.com/jp/app/easysshclient/id6749483323) and [Terminal Map](https://github.com/barrcodes/vscode-terminal-map).
- [Square turns with empty panes](Proportions/previous.svg) at 2a7c735. [Six weights and turns](Proportions/review.svg) · [individual SVGs](Proportions/). B1 at 7439fae used square turns and bars. [Colored B2](Proportions/B2.svg) is the soft-turn ancestor of the current grayscale master.
- The retired [A artwork](../../assets/branding/agent-canvas-app.png) remains in the base checkout. The old ZIP duplicated the Concept files. No separate source was found for the raster study. The full local grayscale SVG, PNG and ICO match the three files linked at the top.

[![Weight and corner options](Proportions/review.png)](Proportions/review.svg)

## Reproduce the studies

The current packaging path is [sync_icon.py](../../scripts/sync_icon.py) with [setup and test instructions](../../assets/branding/README.md). Run from the repository root in a disposable checkout when ready to export.

```sh
python3 scripts/sync_icon.py --from-svg
python3 -B -m unittest discover -s tests -p test_branding.py
```

The archived study scripts write files in their working directory. Run each from a scratch copy of its own folder. Keep CLIK.svg one level above Concept. Prebuilt outlines and PNGs are included so the Mac can open them without installing authoring tools.

| Script | Linux authoring tools |
| --- | --- |
| [Concept/clik-vector.py](Concept/clik-vector.py) | PyGObject, GdkPixbuf with SVG support |
| [Branch/build.py](Branch/build.py) and [Proportions/make.py](Proportions/make.py) | FFmpeg with SVG support |
| [Grayscale/type.py](Grayscale/type.py) | pycairo, resvg-py 0.5.0, the A–C fonts above and DejaVu Sans for labels |

Keep the archive separate. Use the current app branch for packaging checks so recent Mac icon refresh changes are included. Only the approved master and generated exports belong in the final artwork update.
