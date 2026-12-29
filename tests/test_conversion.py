import os
import subprocess
import tempfile
import unittest
from PIL import Image
from tmscanner import gorselleri_ice_aktar, disa_aktar


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = self.temp.name
        self.colors = [(230, 20, 10), (20, 220, 10), (10, 20, 230)]
        self.frames = [Image.new('RGB', (120, 160), color) for color in self.colors]
        self.source = os.path.join(self.path, 'source.tif')
        self.frames[0].save(self.source, save_all=True, append_images=self.frames[1:], compression='tiff_deflate', dpi=(300, 300))
        self.pages = gorselleri_ice_aktar([self.source], self.path)

    def test_tiff_roundtrip_keeps_every_page_and_pixels(self):
        target = os.path.join(self.path, 'result.tiff')
        disa_aktar(self.pages, target)
        with Image.open(target) as img:
            self.assertEqual(img.n_frames, 3)
            for i, color in enumerate(self.colors):
                img.seek(i)
                self.assertEqual(img.getpixel((0, 0)), color)
                self.assertEqual(img.size, (120, 160))

    def test_pdf_has_all_pages(self):
        target = os.path.join(self.path, 'result.pdf')
        disa_aktar(self.pages, target)
        result = subprocess.run(['pdfinfo', target], capture_output=True, text=True, check=True)
        self.assertRegex(result.stdout, r'Pages:\s+3')

    def test_numbered_images_keep_order(self):
        for suffix in ('png', 'jpg'):
            targets = disa_aktar(self.pages, os.path.join(self.path, 'result.' + suffix))
            self.assertEqual(len(targets), 3)
            for i, target in enumerate(targets):
                self.assertTrue(target.endswith(f'_{i + 1:03d}.{suffix}'))
                with Image.open(target) as img:
                    self.assertEqual(img.size, (120, 160))
                    for actual, expected in zip(img.getpixel((0, 0)), self.colors[i]):
                        self.assertLessEqual(abs(actual - expected), 4)

    def test_bad_import_rolls_back_only_new_pages(self):
        with self.assertRaises(Exception):
            gorselleri_ice_aktar([self.source, os.path.join(self.path, 'missing.tif')], self.path, 4)
        self.assertTrue(all(os.path.exists(p) for p in self.pages))
        self.assertFalse(os.path.exists(os.path.join(self.path, 'sayfa004.png')))

    def test_unsupported_export_creates_nothing(self):
        with self.assertRaises(ValueError):
            disa_aktar(self.pages, os.path.join(self.path, 'bad.xyz'))
        self.assertFalse(os.path.exists(os.path.join(self.path, 'bad.xyz')))


if __name__ == '__main__':
    unittest.main()
