"""Guess a back view from a front character PNG. A faceless chibi seen from behind is hair/hijab,
the back of the outfit and the shoes, so each row takes the dominant clothing colour of its
silhouette rim (skin, held items and outline excluded), smoothed vertically, inside the
mirrored silhouette."""
import sys

import numpy as np
from PIL import Image, ImageFilter

src, out = sys.argv[1], sys.argv[2]
rim = int(sys.argv[3]) if len(sys.argv) > 3 else 10

im = Image.open(src).convert("RGBA")
rgba = np.asarray(im).astype(np.float32) / 255.0
rgb, alpha = rgba[..., :3], rgba[..., 3]
mask = alpha > 0.5
eroded = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(rim * 2 + 1))) > 127
band = mask & ~eroded

r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
lum = rgb.mean(axis=2)
sat = rgb.max(axis=2) - rgb.min(axis=2)
skin = (r > 0.75) & (r > g + 0.06) & (g > b + 0.04)
item = (sat < 0.08) & (lum < 0.38)  # dark grey tablets, phones, laptops
outline = lum < 0.1
usable = band & ~skin & ~item & ~outline

h, w = mask.shape
rows = np.full((h, 3), np.nan, dtype=np.float32)
for y in range(h):
    pix = rgb[y][usable[y]]
    if len(pix) >= 3:
        rows[y] = np.median(pix, axis=0)
# carry colours into empty rows, then smooth vertically
last = None
for y in range(h):
    if np.isnan(rows[y, 0]):
        if last is not None:
            rows[y] = last
    else:
        last = rows[y]
first = next((rows[y] for y in range(h) if not np.isnan(rows[y, 0])), np.array([0.5, 0.5, 0.5]))
rows[np.isnan(rows[:, 0])] = first
kernel = np.ones(25) / 25
rows = np.stack([np.convolve(np.pad(rows[:, c], 12, mode="edge"), kernel, mode="valid") for c in range(3)], axis=1)

back = np.repeat(rows[:, None, :], w, axis=1)
# keep the front's soft shading (normalised luminance) so the back is not flat
shade = np.where(mask, lum, 0)
row_mean = np.array([shade[y][mask[y]].mean() if mask[y].any() else 1 for y in range(h)])
shade_ratio = np.clip(np.where(mask, lum / np.maximum(row_mean[:, None], 1e-3), 1), 0.85, 1.1)
back = np.clip(back * np.where(usable | ~mask, 1.0, shade_ratio)[..., None] ** 0.0, 0, 1)
# keep the dark outline on the silhouette edge
edge = mask & ~(np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(5))) > 127)
back[edge] = back[edge] * 0.45
outimg = np.dstack([back, alpha])
Image.fromarray((outimg * 255).astype(np.uint8), "RGBA").transpose(Image.FLIP_LEFT_RIGHT).save(out)
print("ok", im.size)
