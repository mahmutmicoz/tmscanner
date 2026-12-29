import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from PIL import Image, ImageDraw, ImageFont
from document_tools import (Islem, IslemIptal, belge_kaydet, pdf_ice_aktar, bos_sayfa,
    otomatik_kirp, egiklik_duzelt, sayfa_araligi, elle_duplex, dosya_adi_oner,
    Arsiv, oturum_kaydet, oturum_oku)


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = self.tmp.name
        self.pages = []
        self.texts = ['İstanbul, İzmir, Iğdır, Şırnak.', 'Çağrı, öğrenci, güvenli çalışma.']
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 64)
        for i, text in enumerate(self.texts):
            image = Image.new('RGB', (1800, 420), 'white')
            ImageDraw.Draw(image).text((60, 120), text, font=font, fill='black')
            path = os.path.join(self.folder, f'page{i}.png')
            image.save(path, dpi=(300, 300))
            self.pages.append(path)

    def test_searchable_pdf_contains_turkish_text_and_two_pages(self):
        path = os.path.join(self.folder, 'searchable.pdf')
        belge_kaydet(self.pages, path, searchable=True)
        content = subprocess.run(['pdftotext', path, '-'], capture_output=True, text=True, check=True).stdout
        for text in self.texts:
            self.assertIn(text, content)
        info = subprocess.run(['pdfinfo', path], capture_output=True, text=True, check=True).stdout
        self.assertRegex(info, r'Pages:\s+2')

    def test_pdf_import_preserves_count_and_pixels_sizes(self):
        path = os.path.join(self.folder, 'normal.pdf')
        belge_kaydet(self.pages, path)
        destination = os.path.join(self.folder, 'import')
        os.mkdir(destination)
        pages = pdf_ice_aktar(path, destination, dpi=300)
        self.assertEqual(len(pages), 2)
        for page in pages:
            with Image.open(page) as image:
                self.assertLessEqual(abs(image.width - 1800), 1)
                self.assertLessEqual(abs(image.height - 420), 1)

    def test_small_file_keeps_physical_size(self):
        path = os.path.join(self.folder, 'small.png')
        belge_kaydet(self.pages[:1], path, quality='Küçük dosya')
        with Image.open(path) as image:
            self.assertEqual(image.size, (900, 210))
            self.assertAlmostEqual(image.info['dpi'][0], 150, delta=.1)

    def test_lossless_tiff_streams_all_pages(self):
        path = os.path.join(self.folder, 'out.tiff')
        belge_kaydet(self.pages * 5, path)
        with Image.open(path) as image:
            self.assertEqual(image.n_frames, 10)
            for i in range(10):
                image.seek(i)
                self.assertEqual(image.size, (1800, 420))

    def test_cancel_does_not_replace_existing_output(self):
        path = os.path.join(self.folder, 'output.pdf')
        Path(path).write_bytes(b'existing document')
        job = Islem()
        job.durdur()
        with self.assertRaises(IslemIptal):
            belge_kaydet(self.pages, path, islem=job)
        self.assertEqual(Path(path).read_bytes(), b'existing document')

    def test_cancellation_stops_subprocess(self):
        job = Islem()
        timer = threading.Timer(.15, job.durdur)
        timer.start()
        start = time.monotonic()
        try:
            with self.assertRaises(IslemIptal):
                job.calistir([sys.executable, '-c', 'import time; time.sleep(10)'])
        finally:
            timer.cancel()
        self.assertLess(time.monotonic() - start, 3)

    def test_ranges_and_manual_duplex(self):
        self.assertEqual(sayfa_araligi('1-3,5,2', 5), [0, 1, 2, 4])
        for invalid in ('0', '3-1', '6', 'x', '1--2'):
            with self.assertRaises(ValueError):
                sayfa_araligi(invalid, 5)
        self.assertEqual(elle_duplex(['front1', 'front2', 'back2', 'back1'], 2), ['front1', 'back1', 'front2', 'back2'])
        with self.assertRaises(ValueError):
            elle_duplex(['a', 'b', 'c'], 1)

    def test_blank_detection_and_auto_crop(self):
        white = os.path.join(self.folder, 'white.png')
        Image.new('RGB', (400, 500), 'white').save(white)
        self.assertTrue(bos_sayfa(white))
        self.assertFalse(bos_sayfa(self.pages[0]))
        with Image.open(self.pages[0]) as source:
            result = otomatik_kirp(source)
            self.assertLess(result.width, source.width)
            self.assertLess(result.height, source.height)

    def test_session_recovers_interrupted_adf_pages(self):
        folder = tempfile.mkdtemp(prefix='_biriken_', dir=self.folder)
        pending = os.path.join(folder, '_tarama_test')
        os.mkdir(pending)
        page = os.path.join(pending, 'page001.png')
        Image.new('RGB', (50, 50), 'white').save(page)
        manifest = os.path.join(self.folder, 'session.json')
        oturum_kaydet(manifest, [], {}, folder)
        restored, pages, texts = oturum_oku(manifest)
        self.assertEqual(restored, folder)
        self.assertEqual(pages, [page])

    def test_archive_search_and_filename_suggestion(self):
        archive = Arsiv(os.path.join(self.folder, 'archive.sqlite3'))
        archive.ekle('/tmp/doc.pdf', 'Çağrı öğrenci belgesi', 'okul')
        self.assertEqual(len(archive.ara('öğrenci')), 1)
        self.assertEqual(len(archive.ara('okul')), 1)
        self.assertEqual(len(archive.ara('not found')), 0)
        self.assertTrue(dosya_adi_oner('Çağrı Belgesi\n08.10.2026').startswith('2026-10-08_Çağrı'))


class A4SayfaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def page_size(self, image, dpi):
        source = os.path.join(self.tmp.name, 'kaynak.tif')
        image.save(source, dpi=dpi)
        target = os.path.join(self.tmp.name, 'cikti.pdf')
        belge_kaydet([source], target)
        info = subprocess.run(['pdfinfo', target], capture_output=True, text=True, check=True).stdout
        size = next(line for line in info.splitlines() if line.startswith('Page size'))
        width, height = [float(x) for x in size.split(':')[1].split('pts')[0].split('x')]
        return width / 72 * 25.4, height / 72 * 25.4

    def test_one_dpi_tiff_becomes_a4(self):
        # UYAP TIFF: A4 at 300 DPI pixels but declares 1 DPI.
        width, height = self.page_size(Image.new('RGB', (2480, 3507), 'white'), (1, 1))
        self.assertAlmostEqual(width, 210, delta=1)
        self.assertAlmostEqual(height, 297, delta=1)

    def test_landscape_fits_a4_landscape(self):
        width, height = self.page_size(Image.new('RGB', (3507, 2480), 'white'), (1, 1))
        self.assertAlmostEqual(width, 297, delta=1)
        self.assertAlmostEqual(height, 210, delta=1)

    def test_small_page_is_not_enlarged(self):
        width, height = self.page_size(Image.new('RGB', (1011, 638), 'white'), (300, 300))
        self.assertAlmostEqual(width, 85.6, delta=0.5)
        self.assertAlmostEqual(height, 54, delta=0.5)

    def test_correct_a4_is_unchanged(self):
        width, height = self.page_size(Image.new('RGB', (2480, 3507), 'white'), (300, 300))
        self.assertAlmostEqual(width, 210, delta=1)
        self.assertAlmostEqual(height, 297, delta=1)


if __name__ == '__main__':
    unittest.main()
