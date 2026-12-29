#!/usr/bin/env python3
"""TMScanner modern arayüz: yerel HTTP sunucusu + HTML5/Bootstrap 5 ön yüz.

Tarama, OCR ve dönüştürme mevcut modüllerden gelir; burada yalnız oturum durumu ve
JSON API vardır. Sunucu yalnız 127.0.0.1'de dinler ve her istekte açılışta üretilen
anahtarı ister. Ön yüz Chrome uygulama penceresinde açılır; pencere kapanınca
sunucu da kapanır.
"""
import io
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from PIL import Image, ImageOps

import native_dialog
from document_tools import (Islem, IslemIptal, belge_kaydet, dosya_adi_oner, komut, oturum_kaydet,
                            oturum_oku, pdf_ice_aktar, sayfa_araligi)
from ocr_engine import MODLAR
from tmscanner import (DESTEKLENEN_UZANTILAR, KAYIT_KLASORU, TaramaHatasi, gorselleri_ice_aktar,
                       metni_kaydet, otomatik_tara, tarayici_bul, turkce_ocr)

KOK = os.path.dirname(os.path.abspath(__file__))
STATIK = os.path.join(KOK, "web", "static")
OTURUM_DOSYASI = ".tmscanner-web-session.json"
KIMLIK_DUZENLERI = {"Kimlik A4 · yan yana (PDF)": "yanyana", "Kimlik A4 · üst/alt (PDF)": "ustalt"}
# Kimlik kartı 85,6 × 54 mm; camın sol üst köşesine konur, biraz pay bırakılır.
KIMLIK_ALANI = ["-x", "90", "-y", "60"]
BICIMLER = {"PDF": ".pdf", "Aranabilir PDF": ".pdf", "TIFF": ".tiff", "PNG": ".png", "JPEG": ".jpg", "TXT": ".txt",
            **{ad: ".pdf" for ad in KIMLIK_DUZENLERI}}
KUCUK_RESIM = 260
ONIZLEME = 2000


class Hata(Exception):
    """Kullanıcıya gösterilecek, 400 ile dönen hata."""


class Oturum:
    def __init__(self, kayit_klasoru):
        self.kilit = threading.RLock()
        self.kayit_klasoru = kayit_klasoru
        self.klasor = None
        self.sayfalar = []        # [{"id", "path", "v"}]
        self.metinler = {}        # path -> OCR metni
        self.gecmis = []          # geri alma için sayfa listesi kopyaları
        self.is_ = None           # çalışan/son iş
        self.islem = Islem()
        self.son_cikti = None
        self.onbellek = {}
        self._geri_yukle()

    # --- kalıcılık ------------------------------------------------------
    def _oturum_yolu(self):
        return os.path.join(self.kayit_klasoru, OTURUM_DOSYASI)

    def _geri_yukle(self):
        try:
            folder, pages, texts = oturum_oku(self._oturum_yolu())
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            return
        self.klasor = folder
        self.sayfalar = [self._yeni_sayfa(p) for p in pages]
        self.metinler = texts

    def kaydet(self):
        if self.klasor:
            os.makedirs(self.kayit_klasoru, exist_ok=True)
            oturum_kaydet(self._oturum_yolu(), [s["path"] for s in self.sayfalar], self.metinler, self.klasor)

    def calisma_klasoru(self):
        if not self.klasor or not os.path.isdir(self.klasor):
            os.makedirs(self.kayit_klasoru, exist_ok=True)
            self.klasor = tempfile.mkdtemp(prefix=".biriken_", dir=self.kayit_klasoru)
        return self.klasor

    # --- sayfalar -------------------------------------------------------
    @staticmethod
    def _yeni_sayfa(path):
        return {"id": uuid.uuid4().hex, "path": path, "v": 1}

    def sayfa(self, sid):
        for s in self.sayfalar:
            if s["id"] == sid:
                return s
        raise Hata("Sayfa bulunamadı.")

    def secili(self, ids):
        if not ids:
            return list(self.sayfalar)
        return [self.sayfa(i) for i in ids]

    def gecmise_ekle(self):
        self.gecmis.append([dict(s) for s in self.sayfalar])
        del self.gecmis[:-30]

    def ekle(self, yollar):
        with self.kilit:
            self.gecmise_ekle()
            for yol in yollar:
                dst = os.path.join(self.calisma_klasoru(), f"page_{uuid.uuid4().hex}.png")
                os.replace(yol, dst)
                self.sayfalar.append(self._yeni_sayfa(dst))
            self.kaydet()

    def durum(self):
        with self.kilit:
            return {
                "pages": [{"id": s["id"], "v": s["v"], "text": bool(self.metinler.get(s["path"]))} for s in self.sayfalar],
                "job": self.is_,
                "canUndo": bool(self.gecmis),
                "saveDir": self.kayit_klasoru,
                "lastOutput": self.son_cikti,
                "ocrModes": list(MODLAR),
                "formats": list(BICIMLER),
            }

    # --- arka plan işleri -------------------------------------------------
    def is_baslat(self, tur, hedef, *args):
        with self.kilit:
            if self.is_ and self.is_["running"]:
                raise Hata("Önceki işlem sürüyor.")
            self.islem = Islem()
            self.is_ = {"id": uuid.uuid4().hex, "kind": tur, "running": True, "message": "Başlatılıyor…",
                        "progress": None, "error": None, "warning": None, "result": None}
            job = self.is_

        def calistir():
            try:
                job["result"] = hedef(job, *args)
            except IslemIptal as e:
                job["warning"] = str(e)
            except Exception as e:  # noqa: BLE001 - kullanıcıya iletilir
                job["error"] = str(e)
            finally:
                job["running"] = False
                job["progress"] = None

        threading.Thread(target=calistir, daemon=True).start()
        return job

    def ilerleme(self, job, mesaj, i=None, toplam=None):
        job["message"] = mesaj
        job["progress"] = round(100 * i / toplam) if i and toplam else None


# --- işler -------------------------------------------------------------------

def is_ice_aktar(oturum, job, dosyalar, dpi=300):
    with tempfile.TemporaryDirectory(dir=oturum.calisma_klasoru()) as stage:
        staged = []
        for n, path in enumerate(dosyalar):
            oturum.islem.kontrol()
            oturum.ilerleme(job, f"İçe aktarılıyor: {os.path.basename(path)}", n + 1, len(dosyalar))
            folder = os.path.join(stage, str(n))
            os.mkdir(folder)
            if path.lower().endswith(".pdf"):
                staged.extend(pdf_ice_aktar(path, folder, dpi, oturum.islem))
            else:
                staged.extend(gorselleri_ice_aktar([path], folder, islem=oturum.islem))
        oturum.ekle(staged)
    job["message"] = f"{len(staged)} sayfa eklendi"
    return {"added": len(staged)}


def is_tara(oturum, job, dpi, renk, adet, ocr, ocr_modu, alan_secimi="a4"):
    oturum.ilerleme(job, "Tarayıcı ve kağıt kaynağı kontrol ediliyor…")
    cihaz, alan = tarayici_bul(islem=oturum.islem)
    if alan_secimi == "kimlik":
        alan = KIMLIK_ALANI
    renk_deger = {"renkli": "Color", "gri": "Gray", "sb": "Gray"}.get(renk, "Color")
    with tempfile.TemporaryDirectory(prefix="_tarama_", dir=oturum.calisma_klasoru()) as gecici:
        try:
            yeni, kaynak = otomatik_tara(cihaz, alan, gecici, dpi, renk_deger, adet,
                                         lambda s: oturum.ilerleme(job, "Besleyiciden taranıyor…" if s == "ADF" else "Camdan taranıyor…"),
                                         oturum.islem)
        except TaramaHatasi as hata:
            if not hata.sayfalar:
                raise
            yeni, kaynak = hata.sayfalar, hata.kaynak
            job["warning"] = "Tarama yarıda kaldı; alınan sayfalar korundu: " + str(hata)
        if renk == "sb":
            for yol in yeni:
                with Image.open(yol) as img:
                    img.convert("L").point(lambda p: 255 if p > 128 else 0, "1").save(yol, dpi=(dpi, dpi))
        once = len(oturum.sayfalar)
        oturum.ekle(yeni)
    eklenen = [s["path"] for s in oturum.sayfalar[once:]]
    if ocr and eklenen:
        try:
            _ocr(oturum, job, eklenen, ocr_modu)
        except Exception as hata:  # noqa: BLE001
            job["warning"] = (job["warning"] + "\n" if job["warning"] else "") + "Türkçe metin çıkarılamadı: " + str(hata)
    job["message"] = f"{'Besleyici' if kaynak == 'ADF' else 'Cam'} · {len(eklenen)} sayfa tarandı"
    return {"added": len(eklenen)}


def _ocr(oturum, job, yollar, mod):
    metinler = turkce_ocr(yollar, lambda i, t: oturum.ilerleme(job, f"Türkçe metin çıkarılıyor: {i}/{t}", i, t),
                          oturum.islem, mod)
    with oturum.kilit:
        oturum.metinler.update(zip(yollar, metinler))
        oturum.kaydet()


def is_ocr(oturum, job, yollar, mod):
    _ocr(oturum, job, yollar, mod)
    job["message"] = "Türkçe metin hazır"
    return {"text": True}


def is_disa_aktar(oturum, job, hedef, yollar, bicim, kalite):
    if bicim == "TXT":
        eksik = [y for y in yollar if y not in oturum.metinler]
        if eksik:
            _ocr(oturum, job, eksik, MODLAR[0])
        metni_kaydet([oturum.metinler.get(y, "") for y in yollar], hedef)
        hedefler = [hedef]
    elif bicim in KIMLIK_DUZENLERI:
        oturum.ilerleme(job, "Kimlik sayfaları A4'e yerleştiriliyor…")
        kimlik_a4_kaydet(yollar, hedef, KIMLIK_DUZENLERI[bicim])
        hedefler = [hedef]
    else:
        hedefler = belge_kaydet(yollar, hedef, 300, bicim == "Aranabilir PDF", kalite, oturum.islem,
                                lambda i, t: oturum.ilerleme(job, f"Dışa aktarılıyor: {i}/{t} sayfa", i, t))
    oturum.son_cikti = hedefler[0]
    job["message"] = f"Kaydedildi: {os.path.basename(hedefler[0])}"
    return {"files": hedefler}


BASKI_DUZENLERI = ("normal", "yanyana", "ustalt")
ONIZLEME_SINIRI = 8  # önizlemede gösterilecek en çok A4 sayfası


def baski_pdf(yollar, hedef, duzen="normal", islem=None):
    """Yazdırılacak PDF'i hazırlar; kimlik düzenlerinde ön/arka yüz tek A4'e yerleşir."""
    if duzen in ("yanyana", "ustalt"):
        kimlik_a4_kaydet(yollar, hedef, duzen)
    else:
        belge_kaydet(yollar, hedef, islem=islem)


def baski_onizleme(yollar, duzen):
    """Yazıcıya gidecek sayfaların küçük PNG görüntüleri (data URL) ve toplam A4 sayısı."""
    import base64
    cift = duzen in ("yanyana", "ustalt")
    toplam = -(-len(yollar) // 2) if cift else len(yollar)
    secilen = yollar[:ONIZLEME_SINIRI * (2 if cift else 1)]
    with tempfile.TemporaryDirectory(prefix="tmscanner-preview-") as folder:
        pdf = os.path.join(folder, "onizleme.pdf")
        baski_pdf(secilen, pdf, duzen)
        subprocess.run(["pdftoppm", "-r", "45", "-png", pdf, os.path.join(folder, "s")],
                       capture_output=True, timeout=120, check=True)
        sayfalar = []
        for ad in sorted(f for f in os.listdir(folder) if f.endswith(".png")):
            with open(os.path.join(folder, ad), "rb") as f:
                sayfalar.append("data:image/png;base64," + base64.b64encode(f.read()).decode())
    return {"pages": sayfalar, "total": toplam}


def is_yazdir(oturum, job, yollar, yazici, kopya, duplex, sigdir, duzen="normal"):
    oturum.ilerleme(job, "Yazdırma hazırlanıyor…")
    with tempfile.TemporaryDirectory(prefix="tmscanner-print-") as folder:
        pdf = os.path.join(folder, "print.pdf")
        baski_pdf(yollar, pdf, duzen, oturum.islem)
        sonuc = komut(["lp", "-d", yazici, "-n", str(kopya), "-o", "media=A4",
                       "-o", "fit-to-page" if sigdir else "print-scaling=none",
                       "-o", "sides=two-sided-long-edge" if duplex else "sides=one-sided", pdf], oturum.islem)
    job["message"] = "Yazıcıya gönderildi"
    return {"output": sonuc.stdout.strip()}


# --- yardımcılar -------------------------------------------------------------

def _kart_maskesi(img):
    return img.convert("L").point(lambda p: 255 if p < 225 else 0)


def kart_duzelt(img):
    """Cama eğik konmuş kartı düzeltir: ±10° arasında kartın kapladığı kutuyu en küçülten açıyı bulur."""
    kucuk = img.copy()
    kucuk.thumbnail((400, 400))
    maske = _kart_maskesi(kucuk)
    if not maske.getbbox():
        return img

    def alan(aci):
        kutu = maske.rotate(aci, resample=Image.NEAREST, expand=True).getbbox()
        return (kutu[2] - kutu[0]) * (kutu[3] - kutu[1]) if kutu else 0

    en_iyi = min((a / 2 for a in range(-20, 21)), key=alan)
    if abs(en_iyi) < 0.5 or alan(en_iyi) > 0.99 * alan(0):
        return img
    return img.rotate(en_iyi, resample=Image.BICUBIC, expand=True, fillcolor="white")


def kart_kirp(img, dpi):
    """Taranan alandaki boş (beyaz) kenarları kırpar; kart bulunamazsa olduğu gibi bırakır."""
    kutu = _kart_maskesi(img).getbbox()
    if not kutu:
        return img
    x0, y0, x1, y1 = kutu
    if (x1 - x0) * (y1 - y0) < 0.35 * img.width * img.height:
        return img  # çok küçük: büyük ihtimalle kart değil, leke/gölge
    pay = round(dpi / 25.4)  # 1 mm
    return img.crop((max(0, x0 - pay), max(0, y0 - pay), min(img.width, x1 + pay), min(img.height, y1 + pay)))


def kimlik_a4_kaydet(yollar, hedef, duzen="ustalt", dpi=300):
    """Kimlik ön/arka yüzünü A4'e yerleştirir; her A4'e bir çift (ön + arka) gelir.

    ustalt : ön yüz üst yarıda, arka yüz alt yarıda; kart ~1,6 kat büyütülür.
    yanyana: ön yüz solda, arka yüz sağda; kart ~1,1 kat büyütülür.
    Yarıların arasına ince kesik kesim çizgisi çizilir.
    """
    from PIL import ImageDraw

    mm = lambda deger: round(deger / 25.4 * dpi)  # noqa: E731
    sayfa_w, sayfa_h = mm(210), mm(297)
    if duzen == "yanyana":
        kenar, bosluk = mm(8), mm(6)
        kutu_w = (sayfa_w - 2 * kenar - bosluk) // 2
        kutu_h = mm(90)
        yerler = [(kenar, mm(20)), (kenar + kutu_w + bosluk, mm(20))]
    else:
        kutu_w, kutu_h = mm(140), mm(120)
        yari = sayfa_h // 2
        yerler = [((sayfa_w - kutu_w) // 2, (yari - kutu_h) // 2),
                  ((sayfa_w - kutu_w) // 2, yari + (yari - kutu_h) // 2)]
    sayfalar = []
    for bas in range(0, len(yollar), 2):
        a4 = Image.new("RGB", (sayfa_w, sayfa_h), "white")
        for (kx, ky), yol in zip(yerler, yollar[bas:bas + 2]):
            with Image.open(yol) as kaynak:
                kdpi = kaynak.info.get("dpi", (dpi, dpi))
                img = ImageOps.exif_transpose(kaynak).convert("RGB")
            try:
                kdpi = max(1.0, float(kdpi[0]))
            except (TypeError, ValueError, IndexError):
                kdpi = dpi
            img = kart_kirp(kart_duzelt(img), kdpi)
            olcek = min(kutu_w / img.width, kutu_h / img.height)
            img = img.resize((max(1, round(img.width * olcek)), max(1, round(img.height * olcek))), Image.LANCZOS)
            a4.paste(img, (kx + (kutu_w - img.width) // 2, ky + (kutu_h - img.height) // 2 if duzen != "yanyana" else ky))
            img.close()
        # kesim çizgisi
        ciz = ImageDraw.Draw(a4)
        adim, kalin, renk = mm(3), max(1, mm(0.3)), (190, 190, 190)
        if duzen == "yanyana":
            orta = sayfa_w // 2
            for y in range(mm(10), mm(20) + kutu_h + mm(10), adim * 2):
                ciz.line([(orta, y), (orta, y + adim)], fill=renk, width=kalin)
        else:
            orta = sayfa_h // 2
            for x in range(mm(10), sayfa_w - mm(10), adim * 2):
                ciz.line([(x, orta), (x + adim, orta)], fill=renk, width=kalin)
        sayfalar.append(a4)
    sayfalar[0].save(hedef, "PDF", resolution=dpi, save_all=True, append_images=sayfalar[1:])


def yazicilar():
    try:
        out = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=10).stdout.split()
        varsayilan = subprocess.run(["lpstat", "-d"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return [], None
    secili = varsayilan.rsplit(":", 1)[-1].strip() if ":" in varsayilan else None
    return out, secili if secili in out else (out[0] if out else None)


def gorsel_jpeg(path, boyut):
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((boyut, boyut))
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()


def ac(yol):
    env = {k: v for k, v in os.environ.items() if k not in native_dialog._TEMIZLENECEK}
    subprocess.Popen(["xdg-open", yol], env=env, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def kaydet_penceresi(baslik, klasor, dosya, bicim):
    uzanti = BICIMLER[bicim]
    sonuc = native_dialog._calistir([f"--title={baslik}", "--save", native_dialog._baslangic(klasor, dosya),
                                     f"--file-filter={bicim} | *{uzanti}"], None)
    if sonuc is None:
        raise Hata("Kaydetme penceresi açılamadı (zenity gerekli).")
    if sonuc and not os.path.splitext(sonuc)[1]:
        sonuc += uzanti
    return sonuc


# --- HTTP --------------------------------------------------------------------

class Sunucu(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, oturum):
        super().__init__(("127.0.0.1", 0), Istek)
        self.oturum = oturum
        self.anahtar = secrets.token_urlsafe(24)
        self.son_ping = time.monotonic()

    @property
    def adres(self):
        return f"http://127.0.0.1:{self.server_port}/?t={self.anahtar}"


class Istek(BaseHTTPRequestHandler):
    server: Sunucu

    def log_message(self, *args):
        pass

    # --- yanıtlar ---
    def _gonder(self, kod, govde, tur="application/json; charset=utf-8", onbellek=False):
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "private, max-age=31536000" if onbellek else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(govde)

    def _json(self, veri, kod=200):
        self._gonder(kod, json.dumps(veri, ensure_ascii=False).encode())

    def _yetkili(self, sorgu):
        host = self.headers.get("Host", "")
        if host != f"127.0.0.1:{self.server.server_port}":
            return False
        anahtar = self.headers.get("X-Token") or sorgu.get("t", [""])[0]
        return secrets.compare_digest(anahtar, self.server.anahtar)

    def _govde(self):
        uzunluk = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(uzunluk) if uzunluk else b""

    # --- GET ---
    def do_GET(self):
        url = urlparse(self.path)
        sorgu = parse_qs(url.query)
        yol = url.path
        if yol == "/" or yol.startswith("/static/"):
            return self._statik("index.html" if yol == "/" else yol[len("/static/"):])
        if not self._yetkili(sorgu):
            return self._json({"error": "Yetkisiz"}, 403)
        oturum = self.server.oturum
        try:
            if yol == "/api/state":
                return self._json(oturum.durum())
            if yol.startswith(("/api/thumb/", "/api/image/")):
                with oturum.kilit:
                    path = oturum.sayfa(yol.rsplit("/", 1)[1])["path"]
                boyut = KUCUK_RESIM if yol.startswith("/api/thumb/") else ONIZLEME
                return self._gonder(200, gorsel_jpeg(path, boyut), "image/jpeg", onbellek=True)
            if yol == "/api/text":
                with oturum.kilit:
                    ids = [i for i in sorgu.get("ids", [""])[0].split(",") if i]
                    secili = oturum.secili(ids)
                    metin = "\n\n".join(oturum.metinler.get(s["path"], "") for s in secili).strip()
                return self._json({"text": metin})
            if yol == "/api/printers":
                liste, varsayilan = yazicilar()
                return self._json({"printers": liste, "default": varsayilan})
            return self._json({"error": "Bulunamadı"}, 404)
        except Hata as e:
            return self._json({"error": str(e)}, 400)

    def _statik(self, ad):
        hedef = os.path.realpath(os.path.join(STATIK, unquote(ad)))
        if os.path.commonpath([hedef, STATIK]) != STATIK or not os.path.isfile(hedef):
            return self._json({"error": "Bulunamadı"}, 404)
        tur = mimetypes.guess_type(hedef)[0] or "application/octet-stream"
        if tur.startswith("text/") or tur in ("application/javascript",):
            tur += "; charset=utf-8"
        with open(hedef, "rb") as f:
            self._gonder(200, f.read(), tur, onbellek="/vendor/" in hedef)

    # --- POST ---
    def do_POST(self):
        url = urlparse(self.path)
        sorgu = parse_qs(url.query)
        if not self._yetkili(sorgu):
            return self._json({"error": "Yetkisiz"}, 403)
        oturum = self.server.oturum
        yol = url.path
        try:
            if yol == "/api/upload":
                return self._yukle(oturum, sorgu)
            veri = json.loads(self._govde() or b"{}")
            sonuc = self._islem(oturum, yol, veri)
            return self._json(sonuc if sonuc is not None else oturum.durum())
        except Hata as e:
            return self._json({"error": str(e)}, 400)
        except (ValueError, KeyError, TypeError) as e:
            return self._json({"error": f"Geçersiz istek: {e}"}, 400)

    def _yukle(self, oturum, sorgu):
        """Tarayıcıya bırakılan dosyalar tek tek gelir; ad yalnız uzantı için kullanılır."""
        ad = os.path.basename(sorgu.get("name", ["dosya"])[0])
        uzanti = os.path.splitext(ad)[1].lower()
        if uzanti not in DESTEKLENEN_UZANTILAR:
            raise Hata(f"{ad}: desteklenmeyen dosya türü.")
        klasor = os.path.join(oturum.calisma_klasoru(), "_yukleme")
        os.makedirs(klasor, exist_ok=True)
        hedef = os.path.join(klasor, uuid.uuid4().hex + uzanti)
        kalan = int(self.headers.get("Content-Length") or 0)
        with open(hedef, "wb") as f:
            while kalan > 0:
                parca = self.rfile.read(min(kalan, 1 << 20))
                if not parca:
                    break
                f.write(parca)
                kalan -= len(parca)
        return self._json({"upload": os.path.basename(hedef)})

    def _islem(self, oturum, yol, veri):
        if yol == "/api/ping":
            self.server.son_ping = time.monotonic()
            return {"ok": True}

        if yol == "/api/import":
            klasor = os.path.join(oturum.calisma_klasoru(), "_yukleme")
            dosyalar = [os.path.join(klasor, os.path.basename(u)) for u in veri["uploads"]]
            dosyalar = [d for d in dosyalar if os.path.isfile(d)]
            if not dosyalar:
                raise Hata("Eklenecek dosya yok.")

            def is_(job):
                try:
                    return is_ice_aktar(oturum, job, dosyalar)
                finally:
                    for d in dosyalar:
                        if os.path.exists(d):
                            os.remove(d)
            oturum.is_baslat("import", is_)
            return None

        if yol == "/api/add-dialog":
            filtre = "Belgeler ve görseller | " + " ".join("*" + u for u in sorted(DESTEKLENEN_UZANTILAR))
            sonuc = native_dialog._calistir(["--title=Dosya ekle", "--multiple", "--separator=\n",
                                             native_dialog._baslangic(os.path.expanduser("~/İndirilenler")
                                                                      if os.path.isdir(os.path.expanduser("~/İndirilenler"))
                                                                      else oturum.kayit_klasoru),
                                             f"--file-filter={filtre}", "--file-filter=Tüm dosyalar | *"], None)
            if sonuc is None:
                raise Hata("Dosya penceresi açılamadı (zenity gerekli).")
            dosyalar = [p for p in sonuc.split("\n") if p]
            if dosyalar:
                oturum.is_baslat("import", lambda job: is_ice_aktar(oturum, job, dosyalar))
            return None

        if yol == "/api/scan":
            adet = int(veri.get("max", 100))
            if not 1 <= adet <= 100:
                raise Hata("Besleyici sayfa sınırı 1–100 arasında olmalı.")
            oturum.is_baslat("scan", lambda job: is_tara(oturum, job, int(veri.get("dpi", 300)), veri.get("color", "renkli"),
                                                         adet, bool(veri.get("ocr")), veri.get("ocrMode", MODLAR[0]),
                                                         "kimlik" if veri.get("area") == "kimlik" else "a4"))
            return None

        if yol == "/api/cancel":
            oturum.islem.durdur()
            return None

        if yol == "/api/pages/order":
            with oturum.kilit:
                ids = veri["ids"]
                if sorted(ids) != sorted(s["id"] for s in oturum.sayfalar):
                    raise Hata("Sayfa listesi değişmiş; yenileyin.")
                oturum.gecmise_ekle()
                sira = {i: n for n, i in enumerate(ids)}
                oturum.sayfalar.sort(key=lambda s: sira[s["id"]])
                oturum.kaydet()
            return None

        if yol == "/api/pages/delete":
            with oturum.kilit:
                ids = set(veri["ids"])
                oturum.gecmise_ekle()
                # Dosyalar geri alınabilsin diye silinmez; Temizle'de klasörle gider.
                oturum.sayfalar = [s for s in oturum.sayfalar if s["id"] not in ids]
                oturum.kaydet()
            return None

        if yol == "/api/pages/rotate":
            aci = int(veri.get("angle", 90))
            with oturum.kilit:
                oturum.gecmise_ekle()
                for s in oturum.secili(veri["ids"]):
                    # Çalışma kopyası döndürülür; orijinal dosyalar hiç değişmez.
                    yeni = os.path.join(oturum.calisma_klasoru(), f"page_{uuid.uuid4().hex}.png")
                    with Image.open(s["path"]) as img:
                        dpi = img.info.get("dpi")
                        img.rotate(-aci, expand=True).save(yeni, **({"dpi": dpi} if dpi else {}))
                    if s["path"] in oturum.metinler:
                        oturum.metinler[yeni] = oturum.metinler[s["path"]]
                    s["path"], s["v"] = yeni, s["v"] + 1
                oturum.kaydet()
            return None

        if yol == "/api/undo":
            with oturum.kilit:
                if oturum.gecmis:
                    oturum.sayfalar = oturum.gecmis.pop()
                    oturum.kaydet()
            return None

        if yol == "/api/clear":
            with oturum.kilit:
                if oturum.is_ and oturum.is_["running"]:
                    raise Hata("İşlem sürerken temizlenemez.")
                if oturum.klasor:
                    shutil.rmtree(oturum.klasor, ignore_errors=True)
                oturum.klasor, oturum.sayfalar, oturum.metinler, oturum.gecmis = None, [], {}, []
                try:
                    os.remove(oturum._oturum_yolu())
                except FileNotFoundError:
                    pass
            return None

        if yol == "/api/ocr":
            with oturum.kilit:
                yollar = [s["path"] for s in oturum.secili(veri.get("ids"))]
            if not yollar:
                raise Hata("Sayfa yok.")
            oturum.is_baslat("ocr", lambda job: is_ocr(oturum, job, yollar, veri.get("mode", MODLAR[0])))
            return None

        if yol == "/api/export":
            bicim = veri.get("format", "PDF")
            if bicim not in BICIMLER:
                raise Hata("Bilinmeyen biçim.")
            with oturum.kilit:
                secili = oturum.secili(veri.get("ids"))
                if veri.get("range"):
                    secili = [secili[i] for i in sayfa_araligi(veri["range"], len(secili))]
                yollar = [s["path"] for s in secili]
            if not yollar:
                raise Hata("Kaydedilecek sayfa yok.")
            ad = f"{dosya_adi_oner(veri.get('name') or 'belge')}_{datetime.now():%Y%m%d_%H%M%S}{BICIMLER[bicim]}"
            hedef = kaydet_penceresi("Belgeyi kaydet", oturum.kayit_klasoru, ad, bicim)
            if not hedef:
                return {"cancelled": True}
            if os.path.splitext(hedef)[1].lower() not in ((".tif", ".tiff") if bicim == "TIFF" else (".jpg", ".jpeg") if bicim == "JPEG" else (BICIMLER[bicim],)):
                raise Hata(f"{bicim} için {BICIMLER[bicim]} uzantısını kullanın.")
            oturum.is_baslat("export", lambda job: is_disa_aktar(oturum, job, hedef, yollar, bicim, veri.get("quality", "Orijinal")))
            return None

        if yol == "/api/print":
            with oturum.kilit:
                yollar = [s["path"] for s in oturum.secili(veri.get("ids"))]
            if not yollar:
                raise Hata("Yazdırılacak sayfa yok.")
            kopya = int(veri.get("copies", 1))
            if not 1 <= kopya <= 99:
                raise Hata("Kopya sayısı 1–99 arasında olmalı.")
            liste, _ = yazicilar()
            if veri.get("printer") not in liste:
                raise Hata("Yazıcı bulunamadı.")
            duzen = veri.get("layout", "normal")
            if duzen not in BASKI_DUZENLERI:
                raise Hata("Bilinmeyen sayfa düzeni.")
            oturum.is_baslat("print", lambda job: is_yazdir(oturum, job, yollar, veri["printer"], kopya,
                                                           bool(veri.get("duplex", True)), bool(veri.get("fit", True)),
                                                           duzen))
            return None

        if yol == "/api/print-preview":
            with oturum.kilit:
                yollar = [s["path"] for s in oturum.secili(veri.get("ids"))]
            if not yollar:
                raise Hata("Yazdırılacak sayfa yok.")
            duzen = veri.get("layout", "normal")
            if duzen not in BASKI_DUZENLERI:
                raise Hata("Bilinmeyen sayfa düzeni.")
            try:
                return baski_onizleme(yollar, duzen)
            except (OSError, subprocess.SubprocessError) as hata:
                raise Hata("Önizleme hazırlanamadı: " + str(hata)) from hata

        if yol == "/api/open":
            hedef = oturum.son_cikti
            if not hedef or not os.path.exists(hedef):
                raise Hata("Açılacak dosya yok.")
            ac(os.path.dirname(hedef) if veri.get("what") == "folder" else hedef)
            return {"ok": True}

        if yol == "/api/save-dir":
            sonuc = native_dialog._calistir(["--title=Kayıt klasörü", "--directory",
                                             native_dialog._baslangic(oturum.kayit_klasoru)], None)
            if sonuc:
                with oturum.kilit:
                    oturum.kayit_klasoru = sonuc
                    oturum.kaydet()
            return None

        if yol == "/api/classic":
            subprocess.Popen([sys.executable, os.path.join(KOK, "tmscanner.py")], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"ok": True}

        raise Hata("Bilinmeyen işlem.")


# --- başlatma ----------------------------------------------------------------

def tarayici_ac(adres):
    """Chrome varsa ayrı profille uygulama penceresi açar ve süreci döndürür."""
    env = {k: v for k, v in os.environ.items() if k not in native_dialog._TEMIZLENECEK}
    for chrome in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        yol = shutil.which(chrome)
        if yol:
            profil = os.path.expanduser("~/.config/tmscanner-web/browser")
            return subprocess.Popen([yol, f"--app={adres}", f"--user-data-dir={profil}", "--no-first-run",
                                     "--no-default-browser-check", "--class=TMScanner", "--window-size=1400,900",
                                     # Wayland app_id'yi denetleyemiyoruz; XWayland'de WM_CLASS=TMScanner
                                     # masaüstü dosyasındaki StartupWMClass ile eşleşir (doğru simge, tek grup).
                                     "--ozone-platform=x11"],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.Popen(["xdg-open", adres], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return None


def main():
    sunucu = Sunucu(Oturum(KAYIT_KLASORU))
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    if "--no-browser" in sys.argv:
        print(sunucu.adres, flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return
    surec = tarayici_ac(sunucu.adres)
    # Pencere kapanınca (veya ön yüz 45 sn ping atmazsa) sunucuyu kapat.
    while True:
        time.sleep(2)
        if surec and surec.poll() is not None and time.monotonic() - sunucu.son_ping > 10:
            break
        if time.monotonic() - sunucu.son_ping > 45:
            break
    sunucu.shutdown()


if __name__ == "__main__":
    main()
