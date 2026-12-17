"""Kontrast loga podle WCAG na syntetických obrázcích."""

import io

import pytest
from PIL import Image, ImageDraw

from wlc import contrast


def _logo(parts):
    """parts: [(barva, box)] na průhledném plátně 100×40."""
    img = Image.new("RGBA", (100, 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for color, box in parts:
        d.rectangle(box, fill=color + (255,))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_ratio_black_white():
    assert contrast.contrast_ratio((0, 0, 0), (255, 255, 255)) == pytest.approx(21.0, rel=1e-3)
    assert contrast.contrast_ratio((10, 10, 10), (10, 10, 10)) == pytest.approx(1.0)


def test_white_logo_with_black_slash_on_black_fails():
    png = _logo([((255, 255, 255), (0, 0, 69, 39)), ((0, 0, 0), (70, 0, 99, 39))])
    r = contrast.logo_contrast(png, (0, 0, 0))
    assert r["verdict"] == "fail"
    assert r["worst"]["color"] == "#000000"
    assert "splývá" in r["msg"] and "30 %" in r["msg"]


def test_white_logo_on_black_passes():
    png = _logo([((255, 255, 255), (0, 0, 99, 39))])
    r = contrast.logo_contrast(png, (0, 0, 0))
    assert r["verdict"] == "pass"
    assert r["min_ratio"] > 20


def test_mid_gray_on_black_warns():
    png = _logo([((70, 70, 70), (0, 0, 99, 39))])
    r = contrast.logo_contrast(png, (0, 0, 0))
    assert 1.5 <= r["min_ratio"] < 3
    assert r["verdict"] == "warn"
    assert "slabý kontrast" in r["msg"]


def test_small_cluster_ignored_and_transparent_empty():
    png = _logo([((255, 255, 255), (0, 0, 97, 39)), ((0, 0, 0), (98, 0, 99, 39))])  # 2 % černé
    assert contrast.logo_contrast(png, (0, 0, 0))["verdict"] == "pass"
    assert contrast.logo_contrast(_logo([]), (0, 0, 0))["verdict"] == "error"


@pytest.mark.parametrize("css, rgba", [
    ("rgb(0, 0, 0)", (0, 0, 0, 1.0)),
    ("rgba(255, 255, 255, 0.5)", (255, 255, 255, 0.5)),
    ("rgb(10 20 30 / 50%)", (10, 20, 30, 0.5)),
    ("#fff", (255, 255, 255, 1.0)),
    ("transparent", (0, 0, 0, 0.0)),
    ("color(srgb 1 0 0)", (255, 0, 0, 1.0)),
])
def test_parse_css_color(css, rgba):
    assert contrast.parse_css_color(css) == rgba


def test_median_ring():
    img = Image.new("RGB", (40, 40), (20, 30, 40))
    ImageDraw.Draw(img).rectangle((12, 12, 27, 27), fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    assert contrast.median_ring_color(buf.getvalue(), (12, 12, 28, 28)) == (20, 30, 40)
