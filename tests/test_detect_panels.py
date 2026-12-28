"""Synthetic-image tests for orientation and panel detection (no network / fixtures)."""
import os
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import split_a3_to_a4 as core  # noqa: E402

QUIET = lambda *a, **k: None  # noqa: E731


def make_spread(gutters, width=600, height=400):
    """White sheet with text-like lines in every panel; gutters stay fully blank."""
    im = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(im)
    bounds = [0] + list(gutters) + [width]
    for k in range(0, len(bounds) - 1, 2):
        x0, x1 = bounds[k], bounds[k + 1]
        for y in range(20, height - 20, 16):
            draw.line((x0, y, x1 - 1, y), fill=0, width=2)
    return im


class DetectPanelsTest(unittest.TestCase):
    def test_three_panel_sheet(self):
        im = make_spread([190, 210, 390, 410])
        cuts = core.detect_panels(im, "auto", log=QUIET)
        self.assertEqual(len(cuts) - 1, 3, f"expected 3 panels, cuts={cuts}")
        self.assertAlmostEqual(cuts[1], 200, delta=6)
        self.assertAlmostEqual(cuts[2], 400, delta=6)

    def test_two_panel_sheet(self):
        im = make_spread([290, 310])
        cuts = core.detect_panels(im, "auto", log=QUIET)
        self.assertEqual(len(cuts) - 1, 2, f"expected 2 panels, cuts={cuts}")
        self.assertAlmostEqual(cuts[1], 300, delta=6)

    def test_forced_panel_count(self):
        im = make_spread([190, 210, 390, 410])
        self.assertEqual(len(core.detect_panels(im, "3", log=QUIET)) - 1, 3)
        self.assertEqual(len(core.detect_panels(im, "4", log=QUIET)) - 1, 4)

    def test_orientation_auto(self):
        landscape = make_spread([290, 310])
        self.assertEqual(core.rotate(landscape, "auto", log=QUIET).size, (600, 400))
        portrait = landscape.transpose(Image.Transpose.ROTATE_90)
        self.assertEqual(core.rotate(portrait, "auto", log=QUIET).size, (600, 400))


if __name__ == "__main__":
    unittest.main()
