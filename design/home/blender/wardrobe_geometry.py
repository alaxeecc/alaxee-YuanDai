"""Small, deterministic geometry helpers for the open wardrobe (metres)."""
import math


def garment_profile(length, style=0):
    """Outline in the hanger's local y/z plane, measured down from its rail.

    A shallow neckline and shoulders lead into sleeves, a slightly shaped waist,
    and a varied hem. The profile stays inside the wardrobe's 60 cm depth.
    """
    if not math.isfinite(length) or length < .55:
        raise ValueError('garment length must be at least 0.55 m')
    hem = (.17, .20, .15)[style % 3]
    waist = (.145, .16, .13)[style % 3]
    side = [(0.045, -.08), (.15, -.115), (.215, -.205), (.20, -.29),
            (.155, -.285), (waist, -length * .58), (hem, -length)]
    return [(-y, z) for y, z in side] + [(y, z) for y, z in reversed(side)]


def garment_placements(a, b):
    """Space side-hung clothes and leave room for one gently angled front piece."""
    if b - a < .5:
        raise ValueError('wardrobe compartment is too narrow')
    out = []
    x, index = a + .065, 0
    while x < b - .34:
        out.append((x, (-.10, .04, .13)[index % 3], .75 + .28 * ((index * 7) % 5) / 4, index))
        x += .105 + .005 * (index % 2)
        index += 1
    out.append((b - .18, .68, .95, index))
    return out
