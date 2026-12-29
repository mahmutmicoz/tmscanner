"""Local Turkish OCR with the official tessdata_best model and review marks."""
import csv
import io
import os
import re
import subprocess
import tempfile
from PIL import Image, ImageChops, ImageOps

MODLAR = ('Genel belge', 'Tek sütun / dilekçe', 'Siyah metin / damga azalt')


def model_klasoru():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ocr_models')
    return path if os.path.isfile(os.path.join(path, 'tur.traineddata')) else None


def ocr_parametreleri(mod='Genel belge'):
    args = ['-l', 'tur', '--oem', '1', '--psm', '6' if mod == 'Tek sütun / dilekçe' else '3']
    folder = model_klasoru()
    if folder:
        args += ['--tessdata-dir', folder]
    return args


def gorsel_hazirla(source, target, mod='Genel belge'):
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original).convert('RGB')
        dpi = original.info.get('dpi', (300, 300))
        try:
            xdpi, ydpi = [float(value) for value in dpi]
            if xdpi <= 0 or ydpi <= 0:
                raise ValueError
        except (TypeError, ValueError):
            xdpi = ydpi = 300
        if mod == 'Siyah metin / damga azalt':
            r, g, b = image.split()
            gray = ImageChops.lighter(ImageChops.lighter(r, g), b)
        else:
            gray = image.convert('L')
        # Preserve faint Turkish dots: no destructive threshold/erosion filter.
        gray = ImageOps.autocontrast(gray, cutoff=.2)
        ratio = min(2, max(1, 300 / min(xdpi, ydpi)))
        if ratio > 1:
            gray = gray.resize((round(gray.width * ratio), round(gray.height * ratio)), getattr(Image, 'Resampling', Image).LANCZOS)
        gray.save(target, dpi=(xdpi * ratio, ydpi * ratio))
        image.close()
        gray.close()


def tsv_raporu(text, tsv):
    low = []
    scores = []
    cursor = 0
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t'):
        if row.get('level') != '5' or not row.get('text', '').strip():
            continue
        token = row['text']
        try:
            confidence = float(row['conf'])
        except (ValueError, KeyError):
            continue
        start = text.find(token, cursor)
        if start >= 0:
            cursor = start + len(token)
            if confidence < 65:
                low.append((start, cursor))
        scores.append((confidence, len(token)))
    numbers = [(match.start(), match.end()) for match in re.finditer(r'\b\d{7,}\b', text)]
    return {'metin': text, 'dusuk_guven': low, 'numaralar': numbers,
            'guven': sum(score * weight for score, weight in scores) / max(1, sum(weight for _, weight in scores))}


def sayfalari_oku(paths, progress=None, job=None, mod='Genel belge', report=None):
    folder = model_klasoru()
    cmd = ['tesseract', '--list-langs'] + (['--tessdata-dir', folder] if folder else [])
    try:
        languages = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    except FileNotFoundError as error:
        raise RuntimeError('Türkçe OCR için tesseract-ocr ve tesseract-ocr-tur kurulmalı.') from error
    if languages.returncode or 'tur' not in languages.stdout.splitlines():
        raise RuntimeError('Türkçe OCR dil paketi eksik: tesseract-ocr-tur kurun.')
    texts = []
    with tempfile.TemporaryDirectory(prefix='tmscanner-ocr-') as temporary:
        for index, path in enumerate(paths, 1):
            if job:
                job.kontrol()
            if progress:
                progress(index, len(paths))
            image = os.path.join(temporary, 'input.png')
            base = os.path.join(temporary, 'result')
            gorsel_hazirla(path, image, mod)
            # Explicit output flags work even if the model folder has no config files.
            cmd = ['tesseract', image, base, *ocr_parametreleri(mod),
                   '-c', 'tessedit_create_txt=1', '-c', 'tessedit_create_tsv=1']
            result = job.calistir(cmd, timeout=180) if job else subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', timeout=180)
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or f'{index}. sayfada OCR başarısız.')
            with open(base + '.txt', encoding='utf-8') as f:
                text = f.read().strip()
            with open(base + '.tsv', encoding='utf-8') as f:
                details = tsv_raporu(text, f.read())
            texts.append(text)
            if report:
                report(index, details)
    return texts
