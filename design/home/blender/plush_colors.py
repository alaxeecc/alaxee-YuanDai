"""Export-safe approximation of the procedural plush colour masks.

Coordinates are in the original plush design space. Colours are linear RGB,
matching the Blender shader; the result is stored as a vertex colour for glTF.
"""
import math


def linear_color(hex_color):
    h = hex_color.lstrip('#')
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)


def prepare_palette(base, blobs):
    return linear_color(base), [(linear_color(color), center, radii, angle, softness)
                                for color, center, radii, angle, softness in blobs]


def sample_color(point, palette):
    color, blobs = palette
    color = list(color)
    x, y, z = abs(point[0]), point[1], point[2]
    for target, center, radii, angle, softness in blobs:
        dx, dy, dz = x - center[0], y - center[1], z - center[2]
        if angle:
            co, si = math.cos(angle), math.sin(angle)
            dx, dz = co * dx - si * dz, si * dx + co * dz
        distance = math.sqrt((dx / radii[0]) ** 2 + (dy / radii[1]) ** 2 + (dz / radii[2]) ** 2)
        strength = max(0.0, min(1.0, (1.0 - distance) / softness)) if softness else float(distance < 1.0)
        color = [a * (1.0 - strength) + b * strength for a, b in zip(color, target)]
    return (*color, 1.0)
