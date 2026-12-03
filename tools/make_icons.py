"""Regenerate the application icon and the README logo from the source image.

Run from the repository root after changing ``docs/branding/LOGO.jpeg``::

    python tools/make_icons.py

It writes the icon files the package loads (``src/opensees_studio/data/branding``:
PNGs up to 512 px, the Windows ``.ico`` and the macOS ``.icns``) and the README
logo (``docs/branding/logo.png``, twice its display size). The result of a run is
committed, so neither the application nor a build needs Pillow.

The source is a JPEG, with no transparency: the tile is cut out along its rounded
corners here. Nothing is ever enlarged.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "branding" / "LOGO.jpeg"
OUT = ROOT / "src" / "opensees_studio" / "data" / "branding"
README_LOGO = ROOT / "docs" / "branding" / "logo.png"

#: PNG sizes (Linux, and the window icon on every system).
PNG_SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
#: Shown about 160 px wide in the README.
README_SIZE = 320

#: The corner radius of the tile, as a fraction of its side (measured on the source).
CORNER = 355 / 2048
#: Below this size the empty margin around the drawing is cut, or the drawing is
#: too small to read: the fraction of the side kept, centred.
SMALL = 48
SMALL_KEEP = 0.74


def _tile_mask(size: int) -> Image.Image:
    """The rounded tile as an antialiased alpha channel."""
    scale = 4
    side = size * scale
    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, side - 1, side - 1), radius=round(CORNER * side), fill=255
    )
    return mask.resize((size, size), Image.Resampling.LANCZOS)


def load_source() -> Image.Image:
    """The source, its white corners repainted with the tile's own colour (opaque)."""
    image = Image.open(SOURCE).convert("RGB")
    side = min(image.size)
    if image.size != (side, side):
        raise SystemExit(f"{SOURCE} is not square: {image.size}")
    background = image.getpixel((side // 2, side // 20))
    # The JPEG blurs the edge of the tile: repaint a little inside it as well.
    edge = side // 128
    inner = Image.new("L", image.size, 0)
    inner.paste(_tile_mask(side - 2 * edge), (edge, edge))
    return Image.composite(image, Image.new("RGB", image.size, background), inner)


def render(source: Image.Image, size: int) -> Image.Image:
    """The icon at ``size`` pixels, transparent outside the tile."""
    if size <= SMALL:
        side = source.width
        cut = round(side * (1 - SMALL_KEEP) / 2)
        source = source.crop((cut, cut, side - cut, side - cut))
    if size > source.width:
        raise SystemExit(f"the source is {source.width} px: too small for {size} px")
    icon = source.resize((size, size), Image.Resampling.LANCZOS).convert("RGBA")
    icon.putalpha(ImageChops.multiply(icon.getchannel("A"), _tile_mask(size)))
    return icon


def main() -> None:
    source = load_source()
    OUT.mkdir(parents=True, exist_ok=True)
    icons = {size: render(source, size) for size in PNG_SIZES}
    for size, icon in icons.items():
        icon.save(OUT / f"icon_{size}.png", optimize=True)
    largest = icons[256]
    largest.save(
        OUT / "icon.ico",
        sizes=[(s, s) for s in ICO_SIZES],
        append_images=[icons[s] for s in ICO_SIZES if s != 256],
    )
    # The .icns holds 1024 px too (512 pt on a Retina display): smaller than the source.
    sizes = (16, 32, 64, 128, 256, 512, 1024)
    frames = [icons[s] if s in icons else render(source, s) for s in sizes]
    frames[-1].save(OUT / "icon.icns", append_images=frames[:-1])
    render(source, README_SIZE).save(README_LOGO, optimize=True)
    print(f"source {source.width} x {source.height} px -> {OUT} and {README_LOGO}")


if __name__ == "__main__":
    from opensees_studio.console import use_utf8_streams

    use_utf8_streams()
    main()
