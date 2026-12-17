"""Kontrast podle WCAG a shluky barev loga (Pillow).

Postup pro dev.footer_signature: logo se vyfotí s průhledným pozadím, neprůhledné pixely
(alfa nad 200) se zaokrouhlí na 16 úrovní na kanál, shluky pod 5 % se zahodí a každý shluk
se porovná s barvou pozadí. Hranice: 3 : 1 a víc pass, 1,5 až 3 warn, pod 1,5 fail.
"""

from __future__ import annotations

import io
import re
from statistics import median
from typing import Optional

from PIL import Image

PASS_RATIO = 3.0
FAIL_RATIO = 1.5
MIN_ALPHA = 200
LEVELS = 16
MIN_SHARE = 0.05

RGB = tuple[int, int, int]


def _lin(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: RGB) -> float:
    r, g, b = rgb[:3]
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(a: RGB, b: RGB) -> float:
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def hex_color(rgb: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*[max(0, min(255, int(round(c)))) for c in rgb[:3]])


def parse_css_color(value: str) -> Optional[tuple[int, int, int, float]]:
    """Vypočtená barva z prohlížeče → (r, g, b, a). Neznámý formát vrátí None.

    Podporuje rgb(), rgba(), zápis s mezerami a lomítkem, #hex, transparent, color(srgb …).
    """
    if not value:
        return None
    v = value.strip().lower()
    if v == "transparent":
        return (0, 0, 0, 0.0)
    m = re.fullmatch(r"#([0-9a-f]{3,8})", v)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) not in (6, 8):
            return None
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)
    m = re.fullmatch(r"rgba?\((.*)\)", v)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m.group(1).strip()) if p]
        if len(parts) < 3:
            return None
        try:
            rgb = [float(p[:-1]) * 2.55 if p.endswith("%") else float(p) for p in parts[:3]]
            a = 1.0
            if len(parts) >= 4:
                a = float(parts[3][:-1]) / 100 if parts[3].endswith("%") else float(parts[3])
        except ValueError:
            return None
        return (int(round(rgb[0])), int(round(rgb[1])), int(round(rgb[2])), a)
    m = re.fullmatch(r"color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*/\s*([\d.]+%?))?\)", v)
    if m:
        a = 1.0
        if m.group(4):
            a = float(m.group(4)[:-1]) / 100 if m.group(4).endswith("%") else float(m.group(4))
        return (int(round(float(m.group(1)) * 255)), int(round(float(m.group(2)) * 255)),
                int(round(float(m.group(3)) * 255)), a)
    return None


def _open(png_bytes: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png_bytes)).convert("RGBA")


def color_clusters(png_bytes: bytes, min_alpha: int = MIN_ALPHA, levels: int = LEVELS,
                   min_share: float = MIN_SHARE) -> tuple[list[dict], int]:
    """Shluky barev neprůhledných pixelů. Vrátí ([{color, rgb, share}], počet neprůhledných pixelů).

    Barva shluku je průměr skutečných pixelů v koši, ne střed koše.
    """
    img = _open(png_bytes)
    step = 256 // levels
    bins: dict[tuple, list] = {}
    total = 0
    for r, g, b, a in getattr(img, "get_flattened_data", img.getdata)():
        if a <= min_alpha:
            continue
        total += 1
        key = (r // step, g // step, b // step)
        acc = bins.get(key)
        if acc is None:
            bins[key] = [1, r, g, b]
        else:
            acc[0] += 1
            acc[1] += r
            acc[2] += g
            acc[3] += b
    out = []
    if not total:
        return out, 0
    for n, r, g, b in bins.values():
        share = n / total
        if share >= min_share:
            rgb = (r / n, g / n, b / n)
            out.append({"color": hex_color(rgb), "rgb": [int(round(c)) for c in rgb], "share": round(share, 4)})
    out.sort(key=lambda c: -c["share"])
    return out, total


def logo_contrast(logo_png_bytes: bytes, bg_rgb: RGB) -> dict:
    """Kontrast každého shluku barev loga vůči pozadí.

    Vrátí {verdict: pass|warn|fail|error, bg, clusters: [{color, share, ratio}], min_ratio, worst, msg}.
    """
    bg = tuple(int(c) for c in bg_rgb[:3])
    clusters, total = color_clusters(logo_png_bytes)
    out = {"bg": hex_color(bg), "clusters": [], "opaque_pixels": total, "min_ratio": None,
           "worst": None, "verdict": "error", "msg": ""}
    if not clusters:
        out["msg"] = "Logo nemá žádné neprůhledné pixely. Kontrast nejde spočítat."
        return out
    for c in clusters:
        c["ratio"] = round(contrast_ratio(tuple(c["rgb"]), bg), 2)
    out["clusters"] = clusters
    worst = min(clusters, key=lambda c: c["ratio"])
    out["worst"] = worst
    out["min_ratio"] = worst["ratio"]
    ratio_cz = f"{worst['ratio']:.2f}".replace(".", ",")
    if worst["ratio"] >= PASS_RATIO:
        out["verdict"] = "pass"
        out["msg"] = f"Všechny barvy loga mají kontrast aspoň {ratio_cz} : 1 vůči pozadí {out['bg']}."
    elif worst["ratio"] >= FAIL_RATIO:
        out["verdict"] = "warn"
        out["msg"] = f"Část loga má slabý kontrast ({ratio_cz} : 1)."
    else:
        out["verdict"] = "fail"
        pct = round(worst["share"] * 100)
        out["msg"] = (f"Část loga ({worst['color']}, {pct} % loga) splývá s pozadím patičky ({out['bg']}). "
                      f"Kontrast je {ratio_cz} : 1.")
    return out


def median_ring_color(png_bytes: bytes, inner_box: tuple[int, int, int, int]) -> Optional[RGB]:
    """Medián barev v pruhu kolem loga. inner_box = (x0, y0, x1, y1) loga v obrázku.

    Obrázek je výřez stránky, který logo obklopuje pruhem (obvykle 12 px). Pixely uvnitř
    inner_box se nepočítají.
    """
    img = _open(png_bytes).convert("RGB")
    w, h = img.size
    x0, y0, x1, y1 = inner_box
    rs, gs, bs = [], [], []
    px = img.load()
    for y in range(h):
        inside_y = y0 <= y < y1
        for x in range(w):
            if inside_y and x0 <= x < x1:
                continue
            r, g, b = px[x, y]
            rs.append(r)
            gs.append(g)
            bs.append(b)
    if not rs:
        return None
    return (int(median(rs)), int(median(gs)), int(median(bs)))
