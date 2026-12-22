"""The web export retains plush base colours and spatial accents."""
import importlib.util
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / 'design/home/blender/plush_colors.py'
spec = importlib.util.spec_from_file_location('plush_colors', path)
colors = importlib.util.module_from_spec(spec)
spec.loader.exec_module(colors)


def test_color_masks_keep_base_symmetry_and_soft_edge():
    palette = colors.prepare_palette('#ffffff', [('#000000', (1, 0, 0), (1, 1, 1), 0, .5)])
    assert colors.sample_color((4, 0, 0), palette) == pytest.approx((1, 1, 1, 1))
    assert colors.sample_color((1, 0, 0), palette) == pytest.approx((0, 0, 0, 1))
    assert colors.sample_color((-1, 0, 0), palette) == pytest.approx((0, 0, 0, 1))
    assert colors.sample_color((1.75, 0, 0), palette) == pytest.approx((.5, .5, .5, 1))


def test_masks_rotate_and_compose_in_linear_space():
    import math
    palette = colors.prepare_palette('#000000', [('#ffffff', (1, 0, 0), (2, 1, .1), math.pi / 2, .2),
                                                ('#ff0000', (1, 0, 0), (.2, .2, .2), 0, .1)])
    assert colors.sample_color((1, 0, 1), palette) == pytest.approx((1, 1, 1, 1))
    assert colors.sample_color((2, 0, 0), palette) == pytest.approx((0, 0, 0, 1))
    assert colors.sample_color((1, 0, 0), palette) == pytest.approx((1, 0, 0, 1))
