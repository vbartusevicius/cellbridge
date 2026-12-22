#!/usr/bin/env python3
"""Studio-lit True 3D Shaded Renderer for CellBridge CAD Assemblies & Adapters.

Uses CadQuery OCCT exact tessellation (`shape.tessellate()`) + vectorized NumPy
Blinn-Phong shaded triangle rasterizer + PIL anti-aliased supersampling (2x)
to produce photorealistic, high-contrast industrial 3D PNG renders inside Docker `cad`
with ZERO X11/OpenGL display dependency.
"""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cadquery as cq
import numpy as np
from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True)
class RenderItem:
    shape: cq.Workplane
    rgb: tuple[int, int, int]
    spec: float = 0.25
    ambient: float = 0.30


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for p in candidates:
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _camera_basis(azim_deg: float, elev_deg: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return orthonormal right (u), up (v), and view-from-origin (eye_dir) vectors with +Z world UP."""
    az = math.radians(azim_deg)
    el = math.radians(elev_deg)
    eye = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)], dtype=np.float64)
    world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    u = np.cross(world_up, eye)
    n_u = np.linalg.norm(u)
    if n_u < 1e-6:
        u = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    else:
        u /= n_u
    v = np.cross(eye, u)
    v /= np.linalg.norm(v)
    return u, v, eye


def render_shaded_3d(
    items: Sequence[RenderItem],
    width: int,
    height: int,
    azim_deg: float = -48.0,
    elev_deg: float = 32.0,
    bg_rgb: tuple[int, int, int] = (248, 250, 252),
    tess_tol: float = 0.28,
    supersample: int = 2,
    pad_frac: float = 0.10,
) -> Image.Image:
    """Rasterize CadQuery solids into a crisp studio-lit Blinn-Phong 3D PNG."""
    W = width * supersample
    H = height * supersample
    u, v, eye = _camera_basis(azim_deg, elev_deg)

    # Studio 3-point lighting (key upper-left, soft fill right, crisp rim top-back)
    l_key = np.array([0.45 * u[0] + 0.65 * v[0] + 0.60 * eye[0],
                      0.45 * u[1] + 0.65 * v[1] + 0.60 * eye[1],
                      0.45 * u[2] + 0.65 * v[2] + 0.60 * eye[2]], dtype=np.float64)
    l_key /= np.linalg.norm(l_key)
    l_fill = np.array([-0.75 * u[0] + 0.25 * v[0] + 0.60 * eye[0],
                       -0.75 * u[1] + 0.25 * v[1] + 0.60 * eye[1],
                       -0.75 * u[2] + 0.25 * v[2] + 0.60 * eye[2]], dtype=np.float64)
    l_fill /= np.linalg.norm(l_fill)
    h_key = l_key + eye
    h_key /= np.linalg.norm(h_key)

    # Tessellate all items into world-space triangles + shaded colors
    all_v0: list[np.ndarray] = []
    all_v1: list[np.ndarray] = []
    all_v2: list[np.ndarray] = []
    all_col: list[np.ndarray] = []

    for item in items:
        verts_raw, tris_raw = item.shape.val().tessellate(tess_tol)
        if not tris_raw:
            continue
        verts = np.array([(p.x, p.y, p.z) for p in verts_raw], dtype=np.float64)
        tris = np.array(tris_raw, dtype=np.int32)
        p0 = verts[tris[:, 0]]
        p1 = verts[tris[:, 1]]
        p2 = verts[tris[:, 2]]
        normals = np.cross(p1 - p0, p2 - p0)
        norms = np.linalg.norm(normals, axis=1, keepdims=True)
        valid = norms[:, 0] > 1e-9
        p0, p1, p2, normals = p0[valid], p1[valid], p2[valid], normals[valid] / norms[valid]

        # Ensure normals face camera for robust two-sided shading
        ndote = normals @ eye
        flip = ndote < 0.0
        normals[flip] = -normals[flip]
        ndote = np.abs(ndote)

        # Blinn-Phong + hemisphere sky/ground ambient occlusion feel
        diff_key = np.clip(normals @ l_key, 0.0, 1.0)
        diff_fill = np.clip(normals @ l_fill, 0.0, 1.0)
        hemi = 0.5 + 0.5 * normals[:, 2]  # Brighter on upward +Z faces!
        spec_term = np.power(np.clip(normals @ h_key, 0.0, 1.0), 28.0) * item.spec
        # Slight silhouette darkening for crisp CAD edge definition
        edge_boost = 0.86 + 0.14 * np.sqrt(np.clip(ndote, 0.0, 1.0))
        shade = (item.ambient * (0.72 + 0.28 * hemi) + 0.62 * diff_key + 0.24 * diff_fill) * edge_boost

        base_c = np.array(item.rgb, dtype=np.float64)[None, :]
        col = np.clip(base_c * shade[:, None] + 255.0 * spec_term[:, None], 0.0, 255.0).astype(np.uint8)

        all_v0.append(p0)
        all_v1.append(p1)
        all_v2.append(p2)
        all_col.append(col)

    if not all_v0:
        return Image.new("RGB", (width, height), bg_rgb)

    v0 = np.concatenate(all_v0, axis=0)
    v1 = np.concatenate(all_v1, axis=0)
    v2 = np.concatenate(all_v2, axis=0)
    cols = np.concatenate(all_col, axis=0)

    # Orthographic projection into camera (sx, sy, depth)
    pts_all = np.concatenate([v0, v1, v2], axis=0)
    ux = pts_all @ u
    vy = pts_all @ v
    xmin, xmax = float(ux.min()), float(ux.max())
    ymin, ymax = float(vy.min()), float(vy.max())
    span_x = max(xmax - xmin, 1.0)
    span_y = max(ymax - ymin, 1.0)
    scale = min((W * (1.0 - 2 * pad_frac)) / span_x, (H * (1.0 - 2 * pad_frac)) / span_y)
    cx = (xmin + xmax) * 0.5
    cy = (ymin + ymax) * 0.5

    def proj(p: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        px = (p @ u - cx) * scale + W * 0.5
        py = H * 0.5 - (p @ v - cy) * scale  # +v (+Z up!) maps to TOP of image!
        pz = p @ eye  # Larger pz = closer to camera!
        return px, py, pz

    x0, y0, z0 = proj(v0)
    x1, y1, z1 = proj(v1)
    x2, y2, z2 = proj(v2)

    # Sort back-to-front by centroid depth AND use exact per-pixel Z-buffer for zero sorting artifacts!
    img_buf = np.empty((H, W, 3), dtype=np.uint8)
    img_buf[:, :] = bg_rgb
    z_buf = np.full((H, W), -1e18, dtype=np.float32)

    # Bounding boxes of all triangles
    minx = np.clip(np.floor(np.minimum(np.minimum(x0, x1), x2)).astype(np.int32), 0, W - 1)
    maxx = np.clip(np.ceil(np.maximum(np.maximum(x0, x1), x2)).astype(np.int32), 0, W - 1)
    miny = np.clip(np.floor(np.minimum(np.minimum(y0, y1), y2)).astype(np.int32), 0, H - 1)
    maxy = np.clip(np.ceil(np.maximum(np.maximum(y0, y1), y2)).astype(np.int32), 0, H - 1)

    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    valid_t = np.abs(area) > 0.05
    idxs = np.nonzero(valid_t)[0]

    for i in idxs:
        ix0, ix1 = int(minx[i]), int(maxx[i])
        iy0, iy1 = int(miny[i]), int(maxy[i])
        if ix1 < ix0 or iy1 < iy0:
            continue
        ax, ay, az = x0[i], y0[i], z0[i]
        bx, by, bz = x1[i], y1[i], z1[i]
        cx_, cy_, cz = x2[i], y2[i], z2[i]
        inv_a = 1.0 / area[i]

        xs = np.arange(ix0, ix1 + 1, dtype=np.float64)[None, :] + 0.5
        ys = np.arange(iy0, iy1 + 1, dtype=np.float64)[:, None] + 0.5

        w0 = ((bx - xs) * (cy_ - ys) - (cx_ - xs) * (by - ys)) * inv_a
        w1 = ((cx_ - xs) * (ay - ys) - (ax - xs) * (cy_ - ys)) * inv_a
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not inside.any():
            continue
        z_interp = (w0 * az + w1 * bz + w2 * cz).astype(np.float32)
        sub_z = z_buf[iy0 : iy1 + 1, ix0 : ix1 + 1]
        mask = inside & (z_interp > sub_z)
        if mask.any():
            sub_z[mask] = z_interp[mask]
            img_buf[iy0 : iy1 + 1, ix0 : ix1 + 1][mask] = cols[i]

    # Subtle edge crease detection from depth gradient -> crisp CAD visual clarity!
    dz_x = np.abs(np.diff(z_buf, axis=1, prepend=z_buf[:, :1]))
    dz_y = np.abs(np.diff(z_buf, axis=0, prepend=z_buf[:1, :]))
    fg = z_buf > -1e17
    outline = fg & ((dz_x > 2.2) | (dz_y > 2.2))
    img_buf[outline] = (img_buf[outline].astype(np.float32) * 0.58).astype(np.uint8)

    pil_img = Image.fromarray(img_buf, mode="RGB")
    if supersample > 1:
        pil_img = pil_img.resize((width, height), Image.Resampling.LANCZOS)
    return pil_img


def wrap_png_as_svg(png_path: Path, svg_path: Path, title: str) -> None:
    """Embed a crisp high-res 3D PNG inside a standalone SVG (with zero overlapping text)."""
    img = Image.open(png_path)
    w, h = img.size
    b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
        f"  <title>{title}</title>\n"
        f'  <image href="data:image/png;base64,{b64}" x="0" y="0" width="{w}" height="{h}"/>\n'
        f"</svg>\n"
    )
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text(svg, encoding="utf-8")
