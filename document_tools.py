"""TMScanner document processing. Originals are never edited in place."""
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from ocr_engine import ocr_parametreleri
from PIL import Image, ImageChops, ImageEnhance, ImageOps, ImageStat, TiffImagePlugin

RESAMPLE = getattr(Image, "Resampling", Image)
TRANSPOSE = getattr(Image, "Transpose", Image)
TRANSFORM = getattr(Image, "Transform", Image)
A4_INCH = (210 / 25.4, 297 / 25.4)


def a4_sigdir(width, height, xdpi, ydpi):
    """Returns DPI values that keep the page within A4; smaller pages keep their size.
    UYAP TIFFs often declare 1 DPI, which otherwise yields pages tens of metres wide."""
    short, long = sorted(A4_INCH)
    page_w, page_h = width / xdpi, height / ydpi
    a4_w, a4_h = (short, long) if page_h >= page_w else (long, short)
    scale = max(page_w / a4_w, page_h / a4_h)
    if scale > 1.02:
        return xdpi * scale, ydpi * scale
    return xdpi, ydpi


class IslemIptal(RuntimeError):
    pass


class _TiffWriter(TiffImagePlugin.AppendingTiffWriter):
    def close(self):
        if not self.f.closed:
            super().close()


class Islem:
    def __init__(self):
        self.iptal = threading.Event()

    def kontrol(self):
        if self.iptal.is_set():
            raise IslemIptal('İşlem iptal edildi; mevcut sayfalar korundu.')

    def durdur(self):
        self.iptal.set()

    def calistir(self, cmd, timeout=None, **kwargs):
        self.kontrol()
        # communicate drains stdout/stderr; no pipe deadlock on long jobs.
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding='utf-8', start_new_session=True) as process:
            start = time.monotonic()
            try:
                while True:
                    self.kontrol()
                    try:
                        stdout, stderr = process.communicate(timeout=.15)
                        return subprocess.CompletedProcess(cmd, process.returncode, stdout, stderr)
                    except subprocess.TimeoutExpired:
                        if timeout and time.monotonic() - start > timeout:
                            raise subprocess.TimeoutExpired(cmd, timeout)
            except Exception:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    process.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.communicate()
                raise


def komut(cmd, islem=None, timeout=180):
    result = (islem.calistir(cmd, timeout=timeout) if islem else
              subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', timeout=timeout))
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f'{cmd[0]} başarısız: {result.returncode}')
    return result


def pdf_birlestir(paths, target, islem=None):
    if len(paths) == 1:
        shutil.copyfile(paths[0], target)
        return
    # Limit argv length for large batches.
    if len(paths) > 80:
        with tempfile.TemporaryDirectory(dir=os.path.dirname(target)) as folder:
            groups = []
            for offset in range(0, len(paths), 80):
                part = os.path.join(folder, f'{offset}.pdf')
                pdf_birlestir(paths[offset:offset + 80], part, islem)
                groups.append(part)
            pdf_birlestir(groups, target, islem)
    else:
        komut(['pdfunite', *paths, target], islem)


def belge_kaydet(paths, target, dpi=300, searchable=False, quality='Orijinal', islem=None, progress=None):
    """Only one page's pixels are resident at a time, including TIFF/PDF."""
    if not paths:
        raise ValueError('Kaydedilecek sayfa yok.')
    ext = Path(target).suffix.lower()
    if ext not in ('.pdf', '.tif', '.tiff', '.png', '.jpg', '.jpeg'):
        raise ValueError('Desteklenmeyen dosya biçimi.')
    targets = [target]
    if ext in ('.png', '.jpg', '.jpeg') and len(paths) > 1:
        targets = [f'{os.path.splitext(target)[0]}_{i:03d}{ext}' for i in range(1, len(paths) + 1)]
    with tempfile.TemporaryDirectory(prefix='.tmscanner-', dir=os.path.dirname(os.path.abspath(target))) as folder:
        prepared, pdfs = [], []
        tiff_writer = None
        try:
            if ext in ('.tif', '.tiff'):
                combined = os.path.join(folder, 'document' + ext)
                tiff_writer = _TiffWriter(combined, new=True)
            for i, path in enumerate(paths):
                if islem:
                    islem.kontrol()
                if progress:
                    progress(i + 1, len(paths))
                with Image.open(path) as original:
                    image = original.convert('RGB')
                    page_dpi = original.info.get('dpi', (dpi, dpi))
                    try:
                        xdpi, ydpi = [max(1, float(x)) for x in page_dpi]
                    except (ValueError, TypeError):
                        xdpi = ydpi = dpi
                    xdpi, ydpi = a4_sigdir(image.width, image.height, xdpi, ydpi)
                    if quality == 'Küçük dosya':
                        ratio = min(1, 150 / max(xdpi, ydpi))
                        image.thumbnail((max(1, round(image.width * ratio)), max(1, round(image.height * ratio))), RESAMPLE.LANCZOS)
                        xdpi, ydpi = xdpi * ratio, ydpi * ratio
                    try:
                        if ext == '.pdf':
                            page = os.path.join(folder, f'page{i:06d}.pdf')
                            if searchable:
                                png = os.path.join(folder, f'ocr{i:06d}.png')
                                image.save(png, dpi=(xdpi, ydpi))
                                base = page[:-4]
                                komut(['tesseract', png, base, *ocr_parametreleri(), '-c', 'tessedit_create_pdf=1', '-c', 'tessedit_create_txt=0'], islem)
                            else:
                                image.save(page, 'PDF', dpi=(xdpi, ydpi), quality=85 if quality == 'Küçük dosya' else 95)
                            pdfs.append(page)
                        elif tiff_writer:
                            image.save(tiff_writer, 'TIFF', compression='tiff_deflate', dpi=(xdpi, ydpi))
                            tiff_writer.newFrame()
                        else:
                            page = os.path.join(folder, f'page{i}{ext}')
                            image.save(page, 'PNG' if ext == '.png' else 'JPEG', dpi=(xdpi, ydpi), **({'quality': 85 if quality == 'Küçük dosya' else 95} if ext != '.png' else {}))
                            prepared.append(page)
                    finally:
                        image.close()
        finally:
            if tiff_writer:
                tiff_writer.close()
        if ext == '.pdf':
            combined = os.path.join(folder, 'document.pdf')
            pdf_birlestir(pdfs, combined, islem)
            prepared = [combined]
        elif ext in ('.tif', '.tiff'):
            prepared = [combined]
        if islem:
            islem.kontrol()
        for source, destination in zip(prepared, targets):
            os.replace(source, destination)
    return targets


def pdf_ice_aktar(path, folder, dpi=300, islem=None):
    result = komut(['pdfinfo', os.path.abspath(path)], islem)
    match = re.search(r'^Pages:\s+(\d+)', result.stdout, re.M)
    if not match:
        raise ValueError('PDF sayfa sayısı okunamadı.')
    paths = []
    for page in range(1, int(match.group(1)) + 1):
        base = os.path.join(folder, f'pdf{page:06d}')
        komut(['pdftoppm', '-f', str(page), '-l', str(page), '-singlefile', '-r', str(dpi), '-png', os.path.abspath(path), base], islem)
        paths.append(base + '.png')
    return paths


def bos_sayfa(path):
    with Image.open(path) as im:
        gray = im.convert('L')
        gray.thumbnail((500, 500))
        dark = sum(gray.histogram()[:200]) / (gray.width * gray.height)
        return dark < .001 and ImageStat.Stat(gray).stddev[0] < 5


def otomatik_kirp(image):
    # Detect content differing from the corner background; conservative margin.
    rgb = image.convert('RGB')
    background = Image.new('RGB', rgb.size, rgb.getpixel((0, 0)))
    diff = ImageChops.difference(rgb, background).convert('L').point(lambda p: 255 if p > 35 else 0)
    box = diff.getbbox()
    if not box:
        return rgb
    margin = max(8, round(min(rgb.size) * .015))
    l, t, r, b = box
    return rgb.crop((max(0, l - margin), max(0, t - margin), min(rgb.width, r + margin), min(rgb.height, b + margin)))


def egiklik_duzelt(image):
    # Projection profile: horizontal text produces sharp row peaks when straight.
    sample = image.convert('L')
    sample.thumbnail((800, 800))
    binary = sample.point(lambda p: 255 if p < 160 else 0)
    def score(angle):
        rotated = binary.rotate(angle, expand=False, fillcolor=0)
        sums = [sum(rotated.crop((0, y, rotated.width, y + 1)).getdata()) for y in range(rotated.height)]
        return sum((b - a) ** 2 for a, b in zip(sums, sums[1:]))
    best = max((n / 2 for n in range(-10, 11)), key=score)
    if best == 0 or score(best) <= score(0) * 1.03:
        return image.copy()
    return image.rotate(best, RESAMPLE.BICUBIC, expand=True, fillcolor='white')


def sayfa_araligi(text, count):
    if not text.strip():
        return list(range(count))
    result = []
    for part in text.split(','):
        part = part.strip()
        if not re.fullmatch(r'\d+(?:\s*-\s*\d+)?', part):
            raise ValueError('Sayfa aralığı örneği: 1-3,5')
        ends = [int(n) for n in re.split(r'\s*-\s*', part)]
        first, last = ends[0], ends[-1]
        if first < 1 or last > count or first > last:
            raise ValueError('Sayfa aralığı belge sınırları dışında.')
        for n in range(first - 1, last):
            if n not in result:
                result.append(n)
    return result


def elle_duplex(paths, front_count, reverse_backs=True):
    fronts, backs = paths[:front_count], paths[front_count:]
    if len(fronts) != len(backs) or not fronts:
        raise ValueError('Ön ve arka yüz sayıları eşit olmalı.')
    if reverse_backs:
        backs = list(reversed(backs))
    return [p for pair in zip(fronts, backs) for p in pair]


def dosya_adi_oner(text):
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    title = re.sub(r'[^\wçğıöşüÇĞİÖŞÜ -]', '', lines[0] if lines else 'belge', flags=re.UNICODE)
    date = re.search(r'\b(\d{2})[./-](\d{2})[./-](\d{4})\b', text)
    prefix = f'{date[3]}-{date[2]}-{date[1]}_' if date else ''
    return prefix + title.strip().replace(' ', '_')[:65]


class Arsiv:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS documents (path TEXT PRIMARY KEY, created TEXT, tags TEXT, text TEXT)')

    def ekle(self, path, text='', tags=''):
        with sqlite3.connect(self.path) as db:
            db.execute('INSERT OR REPLACE INTO documents VALUES (?, datetime("now", "localtime"), ?, ?)', (os.path.abspath(path), tags, text))

    def ara(self, query=''):
        with sqlite3.connect(self.path) as db:
            return db.execute('SELECT path, created, tags, text FROM documents WHERE path LIKE ? OR tags LIKE ? OR text LIKE ? ORDER BY created DESC', tuple('%' + query + '%' for _ in range(3))).fetchall()


def oturum_kaydet(path, pages, texts, folder):
    payload = {'version': 1, 'folder': folder, 'pages': pages, 'texts': texts}
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(temporary, path)


def oturum_oku(path):
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    folder = os.path.realpath(data['folder'])
    if not os.path.basename(folder).startswith(('_biriken_', '.biriken_')):
        raise ValueError('Geçersiz oturum klasörü.')
    pages = [p for p in data['pages'] if os.path.isfile(p) and os.path.commonpath([os.path.realpath(p), folder]) == folder]
    # Interrupted ADF pages may still be inside the temporary scan folder.
    for p in sorted(Path(folder).glob('_tarama_*/page*.png')):
        try:
            with Image.open(p) as im:
                im.verify()
            pages.append(str(p))
        except (OSError, ValueError, SyntaxError):
            pass
    return folder, list(dict.fromkeys(pages)), {p: t for p, t in data.get('texts', {}).items() if p in pages}
