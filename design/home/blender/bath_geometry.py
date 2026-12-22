"""Export-friendly bathroom asset geometry and a small repeating tile image."""
from array import array


def vessel_profile():
    """(height in metres, radius factor) from exterior base to inner bottom."""
    return [(0.005, .57), (.018, .76), (.052, .94), (.095, 1.0),
            (.112, 1.0), (.112, .90), (.095, .88), (.055, .70),
            (.028, .40), (.025, .08)]


def brick_pixels(tile, grout, width=512, height=256, line=3):
    """Two staggered rows of two tiles, RGBA in Blender's linear colour space.

    The 2:1 tile aspect is preserved: with the export mapping this image repeats
    every .32m horizontally and .16m vertically. Seam pixels repeat at edges.
    """
    if width <= 0 or height <= 0 or width % 4 or height % 2 or line < 1:
        raise ValueError('invalid tile image dimensions')
    tw, th = width // 2, height // 2
    if line * 2 >= min(tw, th):
        raise ValueError('grout too wide')
    pixels = array('f')
    for y in range(height):
        row = y // th
        for x in range(width):
            shifted = (x + row * (tw // 2)) % tw
            in_grout = (y % th < line or shifted < line)
            pixels.extend((*((grout if in_grout else tile)[:3]), 1.0))
    return pixels


def floor_pixels(tile, grout, size=256, line=2):
    """Two-by-two square floor tiles; their physical size is set by UV scaling."""
    if size <= 0 or size % 2 or line < 1 or line * 2 >= size // 2:
        raise ValueError('invalid floor tile image dimensions')
    period = size // 2
    pixels = array('f')
    for y in range(size):
        for x in range(size):
            in_grout = x % period < line or y % period < line
            pixels.extend((*((grout if in_grout else tile)[:3]), 1.0))
    return pixels
