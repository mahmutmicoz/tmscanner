import io
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageFont
from tmscanner import adf_durumu, otomatik_tara, turkce_ocr, metni_kaydet, TaramaHatasi
from ocr_engine import gorsel_hazirla, tsv_raporu, ocr_parametreleri


class AutomaticScanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = self.temp.name
        self.calls = []
        self.device = 'escl:http://example.test:80'

    def run_scanner(self, cmd, **kwargs):
        self.calls.append(cmd)
        Image.new('RGB', (30, 40), 'white').save(os.path.join(self.folder, 'page001.png'))
        return subprocess.CompletedProcess(cmd, 0, '', '')

    def test_loaded_adf_scans_only_adf(self):
        with patch('tmscanner.adf_durumu', return_value=True), patch('tmscanner.subprocess.run', side_effect=self.run_scanner):
            pages, source = otomatik_tara(self.device, [], self.folder)
        self.assertEqual(source, 'ADF')
        self.assertEqual(len(pages), 1)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('--source=ADF', self.calls[0])

    def test_empty_adf_uses_flatbed_without_feeding(self):
        with patch('tmscanner.adf_durumu', return_value=False), patch('tmscanner.subprocess.run', side_effect=self.run_scanner):
            pages, source = otomatik_tara(self.device, [], self.folder)
        self.assertEqual(source, 'Flatbed')
        self.assertIn('--source=Flatbed', self.calls[0])

    def test_unknown_sensor_falls_back_only_on_empty_adf(self):
        def run(cmd, **kwargs):
            if '--source=ADF' in cmd:
                self.calls.append(cmd)
                open(os.path.join(self.folder, 'page001.png'), 'wb').close()
                return subprocess.CompletedProcess(cmd, 7, '', 'Document feeder out of documents')
            return self.run_scanner(cmd, **kwargs)
        with patch('tmscanner.adf_durumu', return_value=None), patch('tmscanner.subprocess.run', side_effect=run):
            _, source = otomatik_tara(self.device, [], self.folder)
        self.assertEqual(source, 'Flatbed')
        self.assertEqual(len(self.calls), 2)

    def test_adf_exhaustion_after_pages_does_not_scan_glass(self):
        def run(cmd, **kwargs):
            result = self.run_scanner(cmd)
            open(os.path.join(self.folder, 'page002.png'), 'wb').close()
            result.returncode = 7
            return result
        with patch('tmscanner.adf_durumu', return_value=True), patch('tmscanner.subprocess.run', side_effect=run):
            pages, source = otomatik_tara(self.device, [], self.folder)
        self.assertEqual(source, 'ADF')
        self.assertEqual(len(pages), 1)
        self.assertEqual(len(self.calls), 1)

    def test_jam_or_io_error_never_falls_back(self):
        for status in (6, 9, 11):
            with self.subTest(status=status), patch('tmscanner.adf_durumu', return_value=None), patch('tmscanner.subprocess.run', return_value=subprocess.CompletedProcess([], status, '', 'scanner error')) as run:
                with self.assertRaises(TaramaHatasi):
                    otomatik_tara(self.device, [], self.folder)
                self.assertEqual(run.call_count, 1)

    def test_pages_acquired_before_jam_are_recoverable(self):
        def run(cmd, **kwargs):
            result = self.run_scanner(cmd)
            result.returncode, result.stderr = 6, 'Document jammed'
            return result
        with patch('tmscanner.adf_durumu', return_value=True), patch('tmscanner.subprocess.run', side_effect=run):
            with self.assertRaises(TaramaHatasi) as caught:
                otomatik_tara(self.device, [], self.folder)
        self.assertEqual(len(caught.exception.sayfalar), 1)
        self.assertEqual(caught.exception.kaynak, 'ADF')
        self.assertEqual(len(self.calls), 1)

    def test_escl_sensor_states(self):
        for state, expected in [('ScannerAdfLoaded', True), ('ScannerAdfEmpty', False), ('Unknown', None)]:
            xml = f'<scan:ScannerStatus xmlns:scan="urn:test"><scan:AdfState>{state}</scan:AdfState></scan:ScannerStatus>'
            with patch('tmscanner.urllib.request.urlopen', return_value=io.BytesIO(xml.encode())) as request:
                self.assertIs(adf_durumu(self.device), expected)
                self.assertEqual(request.call_args.args[0], 'http://example.test:80/eSCL/ScannerStatus')

    def test_sensor_jam_raises(self):
        with patch('tmscanner.urllib.request.urlopen', return_value=io.BytesIO(b'<ScannerStatus><AdfState>ScannerAdfJam</AdfState></ScannerStatus>')):
            with self.assertRaises(RuntimeError):
                adf_durumu(self.device)

    def test_sensor_timeout_and_invalid_xml_are_unknown(self):
        with patch('tmscanner.urllib.request.urlopen', side_effect=TimeoutError):
            self.assertIsNone(adf_durumu(self.device))
        with patch('tmscanner.urllib.request.urlopen', return_value=io.BytesIO(b'bad XML')):
            self.assertIsNone(adf_durumu(self.device))


class TurkishOCRTests(unittest.TestCase):
    def test_review_marks_preserve_text_and_flag_uncertain_words_and_numbers(self):
        text = 'Çağrı öğrenci 12345678901'
        tsv = 'level\tconf\ttext\n5\t92\tÇağrı\n5\t43\töğrenci\n5\t99\t12345678901\n'
        report = tsv_raporu(text, tsv)
        self.assertEqual(report['metin'], text)
        self.assertEqual(report['dusuk_guven'], [(6, 13)])
        self.assertEqual(report['numaralar'], [(14, 25)])

    def test_stamp_reduction_affects_only_ocr_copy_and_keeps_black_text(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = os.path.join(folder, 'source.png'), os.path.join(folder, 'ocr.png')
            image = Image.new('RGB', (100, 100), 'white')
            ImageDraw.Draw(image).rectangle((10, 10, 30, 30), fill=(80, 145, 245))
            ImageDraw.Draw(image).rectangle((50, 50, 70, 70), fill='black')
            image.save(source, dpi=(150, 150))
            with open(source, 'rb') as f:
                before = f.read()
            gorsel_hazirla(source, target, 'Siyah metin / damga azalt')
            with Image.open(target) as prepared:
                self.assertEqual(prepared.size, (200, 200))
                self.assertGreater(prepared.getpixel((40, 40)), 230)
                self.assertLess(prepared.getpixel((120, 120)), 10)
            with open(source, 'rb') as f:
                self.assertEqual(f.read(), before)

    def test_single_column_mode_and_best_model_selection(self):
        args = ocr_parametreleri('Tek sütun / dilekçe')
        self.assertEqual(args[args.index('--psm') + 1], '6')
        self.assertIn('--tessdata-dir', args)
    def test_missing_turkish_model_is_actionable(self):
        with patch('tmscanner.subprocess.run', return_value=subprocess.CompletedProcess([], 0, 'eng\nosd\n', '')):
            with self.assertRaisesRegex(RuntimeError, 'tesseract-ocr-tur'):
                turkce_ocr(['page.png'])

    def test_missing_engine_is_actionable(self):
        with patch('tmscanner.subprocess.run', side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RuntimeError, 'tesseract-ocr'):
                turkce_ocr(['page.png'])

    def test_utf8_text_export_and_page_order(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, 'text.txt')
            pages = ['İstanbul, Iğdır, Şırnak; öğrenci çağrı.', 'İkinci sayfa: ÇĞİÖŞÜ çğıöşü.']
            metni_kaydet(pages, target)
            with open(target, encoding='utf-8') as f:
                self.assertEqual(f.read().split('\n\n\f\n\n'), pages)

    def test_real_turkish_ocr_and_multiple_pages(self):
        if not shutil.which('tesseract'):
            self.skipTest('Tesseract not installed')
        langs = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True)
        if 'tur' not in langs.stdout.splitlines():
            self.skipTest('Turkish model not installed')
        font_path = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
        if not os.path.exists(font_path):
            self.skipTest('Test font unavailable')
        with tempfile.TemporaryDirectory() as folder:
            pages = []
            expected = ['İstanbul, İzmir, Iğdır, Şırnak.', 'Çağrı, öğrenci, güvenli çalışma.']
            for i, text in enumerate(expected):
                image = Image.new('RGB', (1800, 420), 'white')
                ImageDraw.Draw(image).text((60, 120), text, fill='black', font=ImageFont.truetype(font_path, 64))
                path = os.path.join(folder, f'page{i}.png')
                image.save(path, dpi=(300, 300))
                pages.append(path)
            self.assertEqual(turkce_ocr(pages), expected)


if __name__ == '__main__':
    unittest.main()
