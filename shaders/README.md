# Phi center field

The OpenGL 3.3 core pair `phi.vert` and `phi.frag` implements the instanced
geometry in `mac/Phi.metal`. Draw after clearing the background and before
veRn, rails and text. Use the same smooth Flow or Still field selection as
`mac/Rails.m`. Skip Plain and Pack.

Bind an empty vertex array. Use premultiplied source-over blending
(`ONE, ONE_MINUS_SRC_ALPHA`), no culling or depth test. Draw 2,048 instances
of six vertices with `GL_TRIANGLES` starting from vertex zero. The shader
uses the OpenGL lower-left origin. Flip readback rows once for Pillow.

Uniform `float p[36]` uses the layout in `app/focus/mac_rails.py`. A driver
can report only 28 active entries. Upload the active prefix.

| Index | Value |
| --- | --- |
| 0, 1 | Physical framebuffer width and height |
| 2 | Motion-adjusted border clock in seconds, frozen on pause, zero for Still |
| 6 | Main 0, Activity 1, Progress 2 |
| 9–11, 12–14 | Two RGB accent colors, each component 0–255 |
| 27 | Strength from 0 to 2 |

No session identifiers or terminal data are needed. Keep the per-pane
rotation independent, even when both side panes have the same dimensions.
