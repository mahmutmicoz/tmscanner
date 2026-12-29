#!/usr/bin/env python3
# TMScanner - Universal Scanner Application
# Developer: Mahmut MİCOZKADIOĞLU
# License: MIT

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import native_dialog as filedialog
import surukle_birak
from PIL import Image, ImageTk
import subprocess
import os
import glob
import re
import threading
import tempfile
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from PIL import ImageOps
from datetime import datetime
import uuid
import json
import shutil
from document_ui import DocumentUI
from ocr_engine import MODLAR, sayfalari_oku
from document_tools import Islem, IslemIptal, belge_kaydet, pdf_ice_aktar, sayfa_araligi, Arsiv, dosya_adi_oner

__version__ = "3.0.0"
__author__ = "Mahmut MİCOZKADIOĞLU"
__app_name__ = "TMScanner"

# Sürüm notları — sürüm etiketine tıklayınca gösterilir
SURUM_NOTLARI = {
    "Türkçe": (
        "TMScanner v3.0.0\n\n"
        "• Hukuk büro arşivi: müvekkil, dosya, belge, sürüm, teslim/iade ve yedek.\n"
        "• Zoom, sayfa düzenleme, yazdırma, aranabilir PDF ve oturum kurtarma.\n"
        "• PDF içe aktarma, arşiv arama ve Drive/OneDrive/Dropbox bağlantıları.\n"
        "• Tek Tara düğmesi: ADF doluysa besleyici, boşsa düz yüzey.\n"
        "• Türkçe OCR, kopyalanabilir metin ve UTF-8 TXT kaydı.\n"
        "• Açık renkli arayüz, kaydırılabilir ayarlar ve geniş önizleme.\n"
        "• Çok sayfalı TIF/TIFF ve birden fazla görseli sırayla içe aktarma.\n"
        "• PDF veya kayıpsız çok sayfalı TIFF olarak dışa aktarma.\n"
        "• PNG/JPEG: her sayfayı numaralı ayrı dosyaya dönüştürme.\n"
        "• Kaydetmeden sonra sayfaları başka biçimde tekrar dışa aktarma.\n"
        "• Erişilebilir tarayıcıyı otomatik bulma ve gerçek hata mesajları."
    ),
    "English": (
        "TMScanner v3.0.0\n\n"
        "• One Scan button: loaded ADF first, otherwise flatbed.\n"
        "• Turkish OCR, copyable text and UTF-8 TXT export.\n"
        "• Light interface, scrollable settings and large preview.\n"
        "• Import all pages of TIF/TIFF files and multiple images in order.\n"
        "• Export PDF or lossless multi-page TIFF documents.\n"
        "• Export numbered PNG/JPEG files for individual pages.\n"
        "• Keep pages available for exporting in another format.\n"
        "• Discover reachable scanners and display driver errors."
    ),
}


SON_CIHAZ_DOSYASI = os.path.expanduser("~/.config/tmscanner/son-tarayici")


def _calistir(cmd, timeout, islem):
    return islem.calistir(cmd, timeout=timeout) if islem else subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _cihazi_dene(cihaz, kaynak, islem):
    """Cihaz istenen kaynağı destekliyorsa (alan, None), değilse (None, hata) döner."""
    try:
        bilgi = _calistir(["scanimage", "-d", cihaz, "--all-options"], 20, islem)
    except subprocess.TimeoutExpired:
        return None, f"{cihaz}: zaman aşımı"
    kaynaklar = re.search(r"--source\s+([^\n]+)", bilgi.stdout)
    destek = kaynaklar.group(1).split(" [")[0].split("|") if kaynaklar else []
    if bilgi.returncode == 0 and (kaynak in destek if kaynak else any(s in destek for s in ("ADF", "Flatbed"))):
        alan = []
        for secenek, hedef in (("x", 210), ("y", 297)):
            sinir = re.search(rf"-{secenek}\s+[\d.]+\.\.([\d.]+)mm", bilgi.stdout)
            alan.extend([f"-{secenek}", str(min(hedef, float(sinir.group(1))) if sinir else hedef)])
        return alan, None
    return None, f"{cihaz}: {bilgi.stderr.strip() or 'İstenen tarama kaynağı desteklenmiyor'}"


def _son_cihaz_kaydet(cihaz):
    try:
        os.makedirs(os.path.dirname(SON_CIHAZ_DOSYASI), exist_ok=True)
        with open(SON_CIHAZ_DOSYASI, "w", encoding="utf-8") as f:
            f.write(cihaz)
    except OSError:
        pass


def tarayici_bul(kaynak=None, islem=None):
    """Değişebilen SANE adreslerini keşfet; erişilebilir kaynağı seç.

    Keşif (scanimage -L) ~15 sn sürer; bu yüzden önce son çalışan cihaz denenir.
    """
    try:
        with open(SON_CIHAZ_DOSYASI, encoding="utf-8") as f:
            son = f.read().strip()
    except OSError:
        son = ""
    if son:
        alan, _ = _cihazi_dene(son, kaynak, islem)
        if alan:
            return son, alan
    sonuc = _calistir(["scanimage", "--formatted-device-list=%d%n"], 45, islem)
    cihazlar = [s.strip() for s in sonuc.stdout.splitlines() if s.strip()]
    cihazlar = [s for s in cihazlar if not s.startswith("v4l:") and s != son]
    # Ağdaki eSCL bağlantısı, USB sürücülerinin aygıtı paylaşmasına ihtiyaç duymaz.
    cihazlar.sort(key=lambda s: (
        0 if s.startswith("escl:") and "localhost" not in s and "127.0.0.1" not in s
        else 1 if s.startswith("airscan:") and "(USB)" not in s
        else 2))
    hatalar = []
    for cihaz in cihazlar:
        alan, hata = _cihazi_dene(cihaz, kaynak, islem)
        if alan:
            _son_cihaz_kaydet(cihaz)
            return cihaz, alan
        hatalar.append(hata)
    raise RuntimeError("Tarayıcı açılamadı.\n" + "\n".join(hatalar or [sonuc.stderr.strip() or "SANE tarayıcı bulamadı."]))


KAYIT_KLASORU = os.path.expanduser("~/Documents/TMScanner")
DESTEKLENEN_UZANTILAR = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp"}


def adf_durumu(cihaz):
    """eSCL sensör bilgisi: dolu, boş veya bilinmiyor; sıkışmada hata."""
    if not cihaz.startswith("escl:"):
        return None
    adres = cihaz[5:].rstrip("/")
    if not adres.endswith("/eSCL"):
        adres += "/eSCL"
    try:
        with urllib.request.urlopen(adres + "/ScannerStatus", timeout=5) as cevap:
            xml = ET.fromstring(cevap.read(1024 * 1024))
    except (OSError, ET.ParseError, ValueError):
        return None
    degerler = {e.tag.rsplit("}", 1)[-1]: (e.text or "").strip() for e in xml.iter()}
    durum = degerler.get("AdfState")
    if durum == "ScannerAdfLoaded":
        return True
    if durum == "ScannerAdfEmpty":
        return False
    if durum in ("ScannerAdfJam", "ScannerAdfDoorOpen", "ScannerAdfProcessing"):
        raise RuntimeError("ADF hazır değil: " + durum + ". Kağıt sıkışmasını/kapağı kontrol edin.")
    return None


class TaramaHatasi(RuntimeError):
    def __init__(self, mesaj, sayfalar, kaynak):
        super().__init__(mesaj)
        self.sayfalar = sayfalar
        self.kaynak = kaynak


def otomatik_tara(cihaz, alan, klasor, coz=300, renk="Gray", adet=100, bildir=None, islem=None):
    """ADF önceliklidir; sadece boş besleyicide cam taramasına geçilir."""
    kaynak = "Flatbed" if adf_durumu(cihaz) is False else "ADF"
    def tara(secim):
        if bildir:
            bildir(secim)
        cmd = ["scanimage", f"--device-name={cihaz}", f"--source={secim}",
               f"--mode={renk}", f"--resolution={coz}", *alan, "--format=png"]
        if secim == "ADF":
            cmd += [f"--batch={klasor}/page%03d.png", f"--batch-count={adet}"]
        else:
            cmd += [f"--output-file={klasor}/page001.png"]
        try:
            sonuc = islem.calistir(cmd) if islem else subprocess.run(cmd, capture_output=True, text=True)
        except IslemIptal as error:
            sonuc = subprocess.CompletedProcess(cmd, 130, '', str(error))
        sayfalar = []
        bozuk = False
        for yol in sorted(glob.glob(os.path.join(klasor, "page*.png"))):
            try:
                with Image.open(yol) as img:
                    img.verify()
                sayfalar.append(yol)
            except (OSError, ValueError, SyntaxError):
                if sonuc.returncode != 7:
                    bozuk = True
                os.remove(yol)
        if bozuk:
            raise TaramaHatasi(sonuc.stderr.strip() or "Eksik tarama görüntüsü.", sayfalar, secim)
        return sonuc, sayfalar
    sonuc, sayfalar = tara(kaynak)
    if kaynak == "ADF" and sonuc.returncode == 7 and not sayfalar:
        kaynak = "Flatbed"
        sonuc, sayfalar = tara(kaynak)
    if sonuc.returncode not in ((0, 7) if kaynak == "ADF" else (0,)) or not sayfalar:
        raise TaramaHatasi(sonuc.stderr.strip() or "Hiç sayfa taranamadı.", sayfalar, kaynak)
    return sayfalar, kaynak


def turkce_ocr(sayfalar, bildir=None, islem=None, mod="Genel belge", rapor=None):
    return sayfalari_oku(sayfalar, bildir, islem, mod, rapor)


def metni_kaydet(metinler, cikti):
    """Türkçe karakterleri koruyan, sayfa ayırıcılı UTF-8 TXT kaydı."""
    gecici = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                dir=os.path.dirname(os.path.abspath(cikti)), delete=False) as dosya:
            gecici = dosya.name
            dosya.write("\n\n\f\n\n".join(metinler))
        os.replace(gecici, cikti)
    finally:
        if gecici and os.path.exists(gecici):
            os.remove(gecici)

# Ghostscript PDF sıkıştırma kalitesi:
# /screen=küçük, /ebook=dengeli (önerilen), /printer=yüksek kalite
GS_KALITE = "/ebook"


def sikistir_pdf(kaynak: str, hedef: str) -> bool:
    """Ghostscript ile PDF'i sıkıştırır. Başarısız olursa orijinali kopyalar."""
    try:
        subprocess.run([
            "gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
            f"-dPDFSETTINGS={GS_KALITE}", "-dNOPAUSE", "-dQUIET", "-dBATCH",
            f"-sOutputFile={hedef}", kaynak
        ], check=True, capture_output=True)
        return True
    except Exception:
        import shutil
        shutil.copy2(kaynak, hedef)
        return False

KOYU  = "#eef2f6"
PANEL = "#ffffff"
VURGU = "#2563eb"
VURGU2 = "#2563eb"
METIN = "#172b4d"
METIN2 = "#64748b"
YESIL = "#15803d"
KIRMIZI = "#dc2626"
GIRIS = "#e8eef7"


def gorselleri_ice_aktar(dosyalar, klasor, baslangic=1, islem=None):
    """Bütün kareleri sırayla oku; hata varsa bu işlemin dosyalarını geri al."""
    sayfalar = []
    try:
        for yol in dosyalar:
            with Image.open(yol) as kaynak:
                for kare in range(getattr(kaynak, "n_frames", 1)):
                    if islem:
                        islem.kontrol()
                    kaynak.seek(kare)
                    dpi = kaynak.info.get("dpi", (300, 300))
                    img = ImageOps.exif_transpose(kaynak).convert("RGBA")
                    beyaz = Image.new("RGB", img.size, "white")
                    beyaz.paste(img, mask=img.getchannel("A"))
                    hedef = os.path.join(klasor, f"sayfa{baslangic + len(sayfalar):03d}.png")
                    sayfalar.append(hedef)
                    beyaz.save(hedef, "PNG", dpi=dpi)
        return sayfalar
    except Exception:
        for yol in sayfalar:
            if os.path.exists(yol):
                os.remove(yol)
        raise


def disa_aktar(sayfalar, cikti, dpi=300):
    return belge_kaydet(sayfalar, cikti, dpi)

DILLER = {
    "Türkçe": {
        "baslik": "Tarayıcı Uygulaması",
        "kaynak": "KAYNAK",
        "adf": "ADF (Otomatik)",
        "duz": "Düz Yüzey",
        "cozunurluk": "ÇÖZÜNÜRLÜK",
        "renk_modu": "RENK MODU",
        "renkli": "Renkli",
        "gri": "Gri",
        "sb": "Siyah-Beyaz",
        "format": "FORMAT",
        "maks_sayfa": "MAKS SAYFA (ADF)",
        "klasor": "KAYIT KLASÖRÜ",
        "sec": "Seç",
        "hazir": "Hazır",
        "tara": "Tara",
        "dosya_ac": "Dosyayı Aç",
        "onizleme": "Önizleme",
        "onizleme_bos": "Belgelerinizi buraya ekleyin\n\nTarama başlatın veya Dosya ekle ile\nçok sayfalı TIFF ve görselleri açın.",
        "sayfa": "Sayfa",
        "taranıyor": "Taranıyor...",
        "kaydedildi": "Kaydedildi",
        "hata": "Hata",
        "hata_baslik": "Tarama Hatası",
        "kagit_yok": "Hiç sayfa taranamadı. Kağıt beslendi mi?",
        "dil": "DİL",
        "coklu": "Çoklu sayfa (tek PDF)",
        "sayfa_ekle": "➕ Sayfa Ekle",
        "bitir_kaydet": "Dışa aktar",
        "dosya_ekle_btn": "Dosya ekle / dönüştür",
        "biriken_temizle": "Temizle",
        "biriken": "{n} sayfa biriktirildi",
        "tara_ilk": "İLK SAYFAYI TARA",
        "kimlik_yanyana": "Kimlik · Yan yana A4",
        "kimlik_yetersiz": "Yan yana yerleştirmek için en az 2 sayfa taramalısınız (ön ve arka yüz).",
    },
    "English": {
        "baslik": "Scanner Application",
        "kaynak": "SOURCE",
        "adf": "ADF (Auto)",
        "duz": "Flatbed",
        "cozunurluk": "RESOLUTION",
        "renk_modu": "COLOR MODE",
        "renkli": "Color",
        "gri": "Grayscale",
        "sb": "Black & White",
        "format": "FORMAT",
        "maks_sayfa": "MAX PAGES (ADF)",
        "klasor": "SAVE FOLDER",
        "sec": "Browse",
        "hazir": "Ready",
        "tara": "SCAN",
        "dosya_ac": "Open File",
        "onizleme": "Preview",
        "onizleme_bos": "Preview will\nappear here",
        "sayfa": "Page",
        "taranıyor": "Scanning...",
        "kaydedildi": "Saved",
        "hata": "Error",
        "hata_baslik": "Scan Error",
        "kagit_yok": "No pages scanned. Is paper loaded?",
        "dil": "LANGUAGE",
        "coklu": "Multi-page (single PDF)",
        "sayfa_ekle": "➕ Add Page",
        "bitir_kaydet": "💾 Combine & Save",
        "dosya_ekle_btn": "📁 Add Files (JPG/TIFF/PNG)",
        "biriken_temizle": "✗ Clear",
        "biriken": "{n} pages collected",
        "tara_ilk": "SCAN FIRST PAGE",
        "kimlik_yanyana": "🪪 ID Copy (Side by Side on A4)",
        "kimlik_yetersiz": "Scan at least 2 pages (front and back) to place side by side.",
    },
    "Deutsch": {
        "baslik": "Scanner-Anwendung",
        "kaynak": "QUELLE",
        "adf": "ADF (Automatisch)",
        "duz": "Flachbett",
        "cozunurluk": "AUFLÖSUNG",
        "renk_modu": "FARBMODUS",
        "renkli": "Farbe",
        "gri": "Graustufen",
        "sb": "Schwarzweiß",
        "format": "FORMAT",
        "maks_sayfa": "MAX SEITEN (ADF)",
        "klasor": "SPEICHERORDNER",
        "sec": "Wählen",
        "hazir": "Bereit",
        "tara": "SCANNEN",
        "dosya_ac": "Datei öffnen",
        "onizleme": "Vorschau",
        "onizleme_bos": "Vorschau erscheint\nnach dem Scannen",
        "sayfa": "Seite",
        "taranıyor": "Wird gescannt...",
        "kaydedildi": "Gespeichert",
        "hata": "Fehler",
        "hata_baslik": "Scan-Fehler",
        "kagit_yok": "Keine Seiten gescannt. Ist Papier eingelegt?",
        "dil": "SPRACHE",
        "coklu": "Mehrseitig (eine PDF)",
        "sayfa_ekle": "➕ Seite hinzufügen",
        "bitir_kaydet": "💾 Zusammenführen & Speichern",
        "dosya_ekle_btn": "📁 Dateien hinzufügen",
        "biriken_temizle": "✗ Löschen",
        "biriken": "{n} Seiten gesammelt",
        "tara_ilk": "ERSTE SEITE SCANNEN",
        "kimlik_yanyana": "🪪 Ausweiskopie (Nebeneinander auf A4)",
        "kimlik_yetersiz": "Scannen Sie mindestens 2 Seiten (Vorder- und Rückseite), um sie nebeneinander zu platzieren.",
    },
    "Français": {
        "baslik": "Application Scanner",
        "kaynak": "SOURCE",
        "adf": "ADF (Auto)",
        "duz": "Plateau",
        "cozunurluk": "RÉSOLUTION",
        "renk_modu": "MODE COULEUR",
        "renkli": "Couleur",
        "gri": "Niveaux de gris",
        "sb": "Noir et blanc",
        "format": "FORMAT",
        "maks_sayfa": "MAX PAGES (ADF)",
        "klasor": "DOSSIER",
        "sec": "Parcourir",
        "hazir": "Prêt",
        "tara": "NUMÉRISER",
        "dosya_ac": "Ouvrir le fichier",
        "onizleme": "Aperçu",
        "onizleme_bos": "L'aperçu apparaîtra\naprès la numérisation",
        "sayfa": "Page",
        "taranıyor": "Numérisation...",
        "kaydedildi": "Enregistré",
        "hata": "Erreur",
        "hata_baslik": "Erreur de numérisation",
        "kagit_yok": "Aucune page numérisée. Le papier est-il chargé?",
        "dil": "LANGUE",
        "coklu": "Multipage (un seul PDF)",
        "sayfa_ekle": "➕ Ajouter une page",
        "bitir_kaydet": "💾 Combiner et enregistrer",
        "dosya_ekle_btn": "📁 Ajouter des fichiers",
        "biriken_temizle": "✗ Effacer",
        "biriken": "{n} pages collectées",
        "tara_ilk": "NUMÉRISER 1RE PAGE",
        "kimlik_yanyana": "🪪 Copie de pièce d'identité (côte à côte sur A4)",
        "kimlik_yetersiz": "Numérisez au moins 2 pages (recto et verso) pour les placer côte à côte.",
    },
    "Español": {
        "baslik": "Aplicación de Escáner",
        "kaynak": "FUENTE",
        "adf": "ADF (Auto)",
        "duz": "Plano",
        "cozunurluk": "RESOLUCIÓN",
        "renk_modu": "MODO DE COLOR",
        "renkli": "Color",
        "gri": "Escala de grises",
        "sb": "Blanco y negro",
        "format": "FORMATO",
        "maks_sayfa": "MÁX PÁGINAS (ADF)",
        "klasor": "CARPETA",
        "sec": "Elegir",
        "hazir": "Listo",
        "tara": "ESCANEAR",
        "dosya_ac": "Abrir archivo",
        "onizleme": "Vista previa",
        "onizleme_bos": "La vista previa\naparecerá aquí",
        "sayfa": "Página",
        "taranıyor": "Escaneando...",
        "kaydedildi": "Guardado",
        "hata": "Error",
        "hata_baslik": "Error de escaneo",
        "kagit_yok": "No se escaneó ninguna página. ¿Hay papel cargado?",
        "dil": "IDIOMA",
        "coklu": "Multipágina (un solo PDF)",
        "sayfa_ekle": "➕ Añadir página",
        "bitir_kaydet": "💾 Combinar y guardar",
        "dosya_ekle_btn": "📁 Añadir archivos",
        "biriken_temizle": "✗ Borrar",
        "biriken": "{n} páginas recogidas",
        "tara_ilk": "ESCANEAR 1A PÁGINA",
        "kimlik_yanyana": "🪪 Copia de identidad (lado a lado en A4)",
        "kimlik_yetersiz": "Escanee al menos 2 páginas (anverso y reverso) para colocarlas lado a lado.",
    },
}

class TMScanner(DocumentUI):
    def __init__(self, root):
        self.root = root
        self.root.geometry("1120x760")
        self.root.minsize(860, 600)
        self.root.configure(bg=KOYU)

        self.aktif_dil = tk.StringVar(value="Türkçe")
        self.renk      = tk.StringVar(value="renkli")
        self.cozunurluk = tk.StringVar(value="300")
        self.sayfa_sayisi = tk.StringVar(value="100")
        self.durum     = tk.StringVar(value="")
        self.kayit_yolu = tk.StringVar(value=KAYIT_KLASORU)

        # Çoklu sayfa (düz yüzey) biriktirme durumu
        self.biriken = []          # biriktirilen PNG sayfa yolları
        self.biriken_klasor = None  # kalıcı geçici klasör

        self.son_dosyayi = None
        self.onizleme_sayfalar = []
        self.aktif_sayfa = 0
        self._tk_img = None
        self._widgets = {}  # dil değişiminde güncellenecek widget'lar
        self.mesgul = False
        self.cikti_formati = tk.StringVar(value="PDF")
        self.ocr_otomatik = tk.BooleanVar(value=True)
        self.ocr_sonuclari = {}
        self.ocr_raporlari = {}
        self.ocr_modu = tk.StringVar(value="Genel belge")
        self.profil = tk.StringVar(value="Özel")
        self.cikti_kalite = tk.StringVar(value="Orijinal")
        self.dosya_adi = tk.StringVar(value="belge")
        self.cikti_sayfalari = tk.StringVar()
        self.etiketler = tk.StringVar()
        self.islem = Islem()

        self._stil_ayarla()
        self._arayuz_olustur()
        self._dil_guncelle()
        surukle_birak.etkinlestir(self.root, self._surukle_birak)

    def _(self, key):
        return DILLER.get(self.aktif_dil.get(), DILLER["Türkçe"]).get(key, key)

    def _stil_ayarla(self):
        stil = ttk.Style()
        stil.theme_use("clam")
        stil.configure("TProgressbar", troughcolor=GIRIS, background=VURGU,
                       lightcolor=VURGU, darkcolor=VURGU)
        stil.configure("TSeparator", background="#d8e1ed")
        stil.configure("TCombobox", fieldbackground=PANEL, background=GIRIS,
                       foreground=METIN, padding=5, bordercolor="#d8e1ed")
        stil.map("TCombobox", fieldbackground=[("readonly", PANEL)],
                 foreground=[("readonly", METIN)], selectbackground=[("readonly", PANEL)],
                 selectforeground=[("readonly", METIN)])
        stil.configure("TEntry", fieldbackground=PANEL, foreground=METIN, padding=5)
        stil.configure("TSpinbox", fieldbackground=PANEL, foreground=METIN, padding=5)
        stil.configure("Vertical.TScrollbar", background=GIRIS, troughcolor=PANEL,
                       bordercolor=PANEL, arrowcolor=METIN2)
        stil.configure("TNotebook", background=KOYU, borderwidth=0)
        stil.configure("TNotebook.Tab", padding=(14, 8), foreground=METIN)
        stil.map("TNotebook.Tab", background=[("selected", PANEL)])

    def _arayuz_olustur(self):
        self.root.option_add("*Font", "{DejaVu Sans} 10")
        self.root.option_add("*Button.borderWidth", 0)
        self.root.option_add("*Button.highlightThickness", 0)
        self.root.option_add("*Radiobutton.highlightThickness", 0)
        self.root.option_add("*Entry.highlightThickness", 0)
        try:
            yol = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
            if os.path.exists(yol):
                self.root.iconphoto(True, tk.PhotoImage(file=yol))
        except tk.TclError:
            pass
        ust = tk.Frame(self.root, bg="#14243b", padx=20, pady=9)
        ust.pack(fill=tk.X)
        tk.Label(ust, text="TMScanner", bg="#14243b", fg="white", font=("DejaVu Sans", 16, "bold")).pack(side=tk.LEFT)
        self._w("alt_baslik", tk.Label(ust, bg="#14243b", fg="#b8c9e2"))
        self._widgets["alt_baslik"].pack(side=tk.LEFT, padx=20)
        surum = tk.Label(ust, text=f"v{__version__}", bg="#14243b", fg="#b8c9e2", cursor="hand2")
        surum.pack(side=tk.RIGHT)
        surum.bind("<Button-1>", lambda _: self._surum_notlari_goster())
        ana = tk.Frame(self.root, bg=KOYU, padx=12, pady=10)
        ana.pack(fill=tk.BOTH, expand=True)
        sol = tk.Frame(ana, bg=PANEL, width=284)
        sol.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12))
        sol.pack_propagate(False)
        ayarlar = tk.Frame(sol, bg=PANEL)
        ayarlar.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(ayarlar, bg=PANEL, highlightthickness=0)
        scroll = ttk.Scrollbar(ayarlar, orient="vertical", command=canvas.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        canvas.configure(yscrollcommand=scroll.set)
        ic = tk.Frame(canvas, bg=PANEL, padx=16, pady=8)
        pencere = canvas.create_window((0, 0), window=ic, anchor="nw")
        ic.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(pencere, width=e.width))
        def teker(e):
            if canvas.winfo_rootx() <= e.x_root <= canvas.winfo_rootx() + canvas.winfo_width() and canvas.winfo_rooty() <= e.y_root <= canvas.winfo_rooty() + canvas.winfo_height():
                canvas.yview_scroll(-1 if e.num == 4 or getattr(e, "delta", 0) > 0 else 1, "units")
        for olay in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.root.bind(olay, teker, add="+")
        def baslik(key):
            lbl = self._w(key, tk.Label(ic, bg=PANEL, fg=METIN2, font=("DejaVu Sans", 9, "bold")))
            lbl.pack(anchor="w", pady=(16, 7))
        def secenekler(key, adlar, degerler, degisken):
            f = tk.Frame(ic, bg=PANEL)
            f.pack(fill=tk.X)
            self._widgets[key] = {}
            for index, (ad, deger) in enumerate(zip(adlar, degerler)):
                rb = tk.Radiobutton(f, variable=degisken, value=deger, indicatoron=False,
                    bg=GIRIS, fg=METIN, selectcolor="#dbeafe", activebackground="#dbeafe",
                    activeforeground=METIN, relief="flat", bd=0, padx=3, pady=9, cursor="hand2", font=("DejaVu Sans", 8 if key == "rg_coz" else 9))
                f.grid_columnconfigure(index, weight=1, uniform="choice")
                rb.grid(row=0, column=index, sticky="ew", padx=2)
                self._widgets[key][ad] = rb
        baslik("lbl_dil")
        ttk.Combobox(ic, textvariable=self.aktif_dil, values=list(DILLER), state="readonly", width=20).pack(fill=tk.X)
        self.aktif_dil.trace_add("write", lambda *_: self._dil_guncelle())
        ttk.Label(ic, text="Hazır profil").pack(anchor="w", pady=(12, 6))
        profil_combo = ttk.Combobox(ic, textvariable=self.profil, values=["Özel", "Türkçe metin", "Kimlik", "Renkli belge", "E-posta için küçük PDF"], state="readonly", width=20)
        profil_combo.pack(fill=tk.X)
        profil_combo.bind("<<ComboboxSelected>>", self._profil_uygula)
        baslik("lbl_kaynak")
        self._w("kaynak_bilgi", tk.Label(ic, bg=GIRIS, fg=METIN, justify=tk.LEFT, wraplength=240, padx=10, pady=10)).pack(fill=tk.X)
        self._w("ocr_check", tk.Checkbutton(ic, variable=self.ocr_otomatik, bg=PANEL, fg=METIN, activebackground=PANEL, selectcolor=PANEL, anchor="w", wraplength=240)).pack(fill=tk.X, pady=(12, 0))
        ttk.Combobox(ic, textvariable=self.ocr_modu, values=MODLAR, state="readonly").pack(fill=tk.X, pady=(6, 0))
        baslik("lbl_cozunurluk")
        secenekler("rg_coz", ["100", "200", "300", "600"], ["100", "200", "300", "600"], self.cozunurluk)
        baslik("lbl_renk")
        secenekler("rg_renk", ["renkli", "gri", "sb"], ["renkli", "gri", "sb"], self.renk)
        baslik("lbl_maks")
        ttk.Spinbox(ic, from_=1, to=100, textvariable=self.sayfa_sayisi, width=8).pack(anchor="w")
        baslik("lbl_klasor")
        f = tk.Frame(ic, bg=PANEL)
        f.pack(fill=tk.X)
        ttk.Entry(f, textvariable=self.kayit_yolu, width=16).pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._w("btn_sec", tk.Button(f, command=self._klasor_sec, bg=GIRIS, fg=METIN, padx=8, pady=5)).pack(side=tk.RIGHT, padx=(6, 0))
        self._w("btn_kimlik", tk.Button(ic, command=self._kimlik_yanyana_kaydet, bg=GIRIS, fg=METIN, pady=10, wraplength=245)).pack(fill=tk.X, pady=18)
        actions = tk.Frame(sol, bg=PANEL, padx=16, pady=16)
        actions.pack(fill=tk.X)
        self._w("btn_tara", tk.Button(actions, command=self._tara_baslat, bg=VURGU, fg="white", activebackground="#1d4ed8", activeforeground="white", font=("DejaVu Sans", 11, "bold"), pady=12, cursor="hand2")).pack(fill=tk.X)
        self._w("btn_dosya_ekle", tk.Button(actions, command=self._dosya_ekle, bg=GIRIS, fg=METIN, pady=11, cursor="hand2")).pack(fill=tk.X, pady=(8, 0))
        sag = tk.Frame(ana, bg=KOYU)
        sag.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        toolbar = tk.Frame(sag, bg=KOYU)
        toolbar.pack(fill=tk.X, pady=(0, 6))
        self._w("lbl_onizleme", tk.Label(toolbar, bg=KOYU, fg=METIN, font=("DejaVu Sans", 14, "bold"))).pack(side=tk.LEFT)
        self._w("btn_biriken_temizle", tk.Button(toolbar, command=self._coklu_temizle, bg=GIRIS, fg=METIN2, padx=12, pady=7)).pack(side=tk.RIGHT)
        self._w("btn_ocr", tk.Button(toolbar, command=self._ocr_baslat, bg=GIRIS, fg=METIN, padx=12, pady=7)).pack(side=tk.RIGHT, padx=(0, 8))
        self.sekmeler = ttk.Notebook(sag)
        self.sekmeler.pack(fill=tk.BOTH, expand=True)
        sayfa_paneli = tk.Frame(self.sekmeler, bg=KOYU)
        self.metin_paneli = tk.Frame(self.sekmeler, bg=PANEL)
        self.sekmeler.add(sayfa_paneli, text="Sayfalar")
        self.sekmeler.add(self.metin_paneli, text="Türkçe metin")
        self.metin_alani = scrolledtext.ScrolledText(self.metin_paneli, width=1, height=1, wrap=tk.WORD, bg=PANEL, fg=METIN, relief="flat", padx=16, pady=16, font=("DejaVu Sans", 11), state=tk.DISABLED,
                takefocus=True, exportselection=False, selectbackground="#2563eb", selectforeground="white")
        self.metin_alani.pack(fill=tk.BOTH, expand=True)
        self.metin_alani.tag_configure("ocr_dusuk", background="#fff0b3", foreground=METIN)
        self.metin_alani.tag_configure("ocr_numara", background="#dbeafe", foreground=METIN)
        self.metin_alani.bind("<Button-1>", lambda e: self.metin_alani.focus_set())
        for olay in ("<Control-c>", "<Control-C>", "<Control-Insert>", "<<Copy>>"):
            self.metin_alani.bind(olay, lambda e: self._metin_kopyala(secili=True))
        for olay in ("<Control-a>", "<Control-A>"):
            self.metin_alani.bind(olay, self._metin_tumunu_sec)
        self.metin_menu = tk.Menu(self.metin_alani, tearoff=False)
        self.metin_menu.add_command(label="Kopyala", command=lambda: self._metin_kopyala(secili=True))
        self.metin_menu.add_command(label="Tüm metni kopyala", command=self._metin_kopyala)
        self.metin_menu.add_separator()
        self.metin_menu.add_command(label="Tümünü seç", command=self._metin_tumunu_sec)
        self.metin_alani.bind("<Button-3>", self._metin_sag_tik)
        metin_actions = tk.Frame(self.metin_paneli, bg=PANEL, padx=12, pady=10)
        metin_actions.pack(fill=tk.X)
        self.ocr_bilgi = tk.Label(metin_actions, text="Sarı: düşük OCR güveni · Mavi: uzun numaraları kontrol edin", bg=PANEL, fg=METIN2, font=("DejaVu Sans", 9), wraplength=500)
        self.ocr_bilgi.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        self._w("btn_metin_kopyala", tk.Button(metin_actions, command=self._metin_kopyala, bg=GIRIS, fg=METIN, padx=12, pady=8)).pack(side=tk.LEFT)
        cerceve = tk.Frame(sayfa_paneli, bg="#d8e1ed", padx=1, pady=1)
        cerceve.pack(fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(cerceve, width=1, height=1, bg="#e1e8f0", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", self._canvas_boyut_degisti)
        nav = tk.Frame(sayfa_paneli, bg=KOYU, pady=3)
        nav.pack(fill=tk.X)
        self.onceki_btn = tk.Button(nav, text="‹", command=self._onceki_sayfa, bg=PANEL, fg=METIN, width=4, state=tk.DISABLED)
        self.onceki_btn.pack(side=tk.LEFT)
        self.sayfa_label = tk.Label(nav, bg=KOYU, fg=METIN2, width=20)
        self.sayfa_label.pack(side=tk.LEFT, padx=8)
        self.sonraki_btn = tk.Button(nav, text="›", command=self._sonraki_sayfa, bg=PANEL, fg=METIN, width=4, state=tk.DISABLED)
        self.sonraki_btn.pack(side=tk.LEFT)
        self._w("btn_dosya", tk.Button(nav, command=self._son_dosyayi_ac, bg=GIRIS, fg=METIN, padx=12, pady=6, state=tk.DISABLED)).pack(side=tk.RIGHT)
        self._w("btn_sayfa_sil", tk.Button(nav, text="Sayfayı çıkar", command=self._sayfa_sil,
                bg="#fee2e2", fg="#b91c1c", relief="flat", padx=10, pady=6,
                cursor="hand2", state=tk.DISABLED)).pack(side=tk.RIGHT, padx=6)
        self.header_panel, self.main_panel = ust, ana
        self.settings_panel, self.workspace_panel = sol, sag
        self._belge_araclari(sag, sayfa_paneli)
        options = tk.Frame(sag, bg=PANEL, padx=10, pady=5)
        options.pack(fill=tk.X)
        ttk.Label(options, text="Dosya adı").grid(row=0, column=0, sticky="w")
        ttk.Entry(options, textvariable=self.dosya_adi, width=18).grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Button(options, text="Öner", command=self._ad_oner).grid(row=0, column=2, padx=3)
        ttk.Combobox(options, textvariable=self.cikti_kalite, values=["Orijinal", "Küçük dosya"], state="readonly", width=13).grid(row=0, column=3, padx=3)
        ttk.Label(options, text="Sayfalar").grid(row=1, column=0, sticky="w")
        ttk.Entry(options, textvariable=self.cikti_sayfalari, width=18).grid(row=1, column=1, sticky="ew", padx=5)
        ttk.Label(options, text="boş: tümü · 1-3,5", font=("DejaVu Sans", 8)).grid(row=1, column=2, columnspan=2, sticky="w")
        ttk.Label(options, text="Etiketler").grid(row=2, column=0, sticky="w")
        ttk.Entry(options, textvariable=self.etiketler, width=18).grid(row=2, column=1, columnspan=3, sticky="ew", padx=5)
        options.grid_columnconfigure(1, weight=1)
        options.pack_forget()
        export = tk.Frame(sag, bg=PANEL, padx=12, pady=6)
        export.pack(fill=tk.X)
        self._w("lbl_format", tk.Label(export, bg=PANEL, fg=METIN2)).pack(side=tk.LEFT)
        ttk.Combobox(export, textvariable=self.cikti_formati, values=["PDF", "Aranabilir PDF", "TIFF", "PNG", "JPEG", "TXT"], state="readonly", width=15).pack(side=tk.LEFT, padx=8)
        ttk.Button(export, text="Ayarlar", command=self._cikti_ayar_dialog).pack(side=tk.LEFT)
        self._w("btn_bitir", tk.Button(export, command=self._coklu_bitir, bg=VURGU, fg="white", activebackground="#1d4ed8", activeforeground="white", padx=18, pady=9, state=tk.DISABLED)).pack(side=tk.RIGHT)
        self._w("export_hint", tk.Label(sag, bg=KOYU, fg=METIN2, anchor="w", wraplength=540, font=("DejaVu Sans", 9))).pack(fill=tk.X, pady=(8, 0))
        durum_f = tk.Frame(self.root, bg=PANEL, padx=18, pady=8)
        durum_f.pack(side=tk.BOTTOM, fill=tk.X, before=ana)
        self._w("lbl_durum", tk.Label(durum_f, textvariable=self.durum, bg=PANEL, fg=METIN2, anchor="w", wraplength=700)).pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._w("btn_iptal", tk.Button(durum_f, text="İptal", command=self._iptal_et, state=tk.DISABLED, bg=GIRIS, fg=METIN, padx=10)).pack(side=tk.RIGHT, padx=8)
        self.ilerleme = ttk.Progressbar(durum_f, mode="indeterminate", length=150)
        self.ilerleme.pack(side=tk.RIGHT)
        self._biriken_butonlari(False)
        self._metin_guncelle()

    def _mesgul_ayarla(self, deger):
        if deger and not self.mesgul:
            self.islem = Islem()
        self.mesgul = deger
        if "btn_iptal" in self._widgets:
            self._widgets["btn_iptal"].configure(state=tk.NORMAL if deger else tk.DISABLED)
        for key in ("btn_tara", "btn_dosya_ekle", "btn_bitir", "btn_biriken_temizle", "btn_kimlik", "btn_ocr", "btn_sayfa_sil"):
            izin = not deger and (key not in ("btn_bitir", "btn_biriken_temizle", "btn_kimlik", "btn_ocr", "btn_sayfa_sil") or bool(self.biriken))
            self._widgets[key].config(state=tk.NORMAL if izin else tk.DISABLED)
        if deger:
            self.ilerleme.start(10)
        else:
            self.ilerleme.stop()

    def _w(self, key, widget):
        self._widgets[key] = widget
        return widget

    def _dil_guncelle(self):
        d = self.aktif_dil.get()
        t = DILLER.get(d, DILLER["Türkçe"])
        self.root.title(__app_name__)

        self._widgets["alt_baslik"].config(text=t["baslik"])
        self._widgets["lbl_format"].config(text=t["format"])
        self._widgets["export_hint"].config(text="PDF / TIFF: tek belge · PNG / JPEG: ayrı sayfalar · TXT: Türkçe metin" if d == "Türkçe" else "PDF / TIFF: one document · PNG / JPEG: separate pages · TXT: Turkish text")
        self._widgets["lbl_dil"].config(text=t["dil"])
        self._widgets["lbl_kaynak"].config(text=t["kaynak"])
        self._widgets["lbl_cozunurluk"].config(text=t["cozunurluk"])
        self._widgets["lbl_renk"].config(text=t["renk_modu"])
        self._widgets["lbl_maks"].config(text=t["maks_sayfa"])
        self._widgets["lbl_klasor"].config(text=t["klasor"])
        self._widgets["btn_sec"].config(text=t["sec"])
        self._widgets["btn_tara"].config(text=t["tara"])
        self._widgets["btn_dosya"].config(text=t["dosya_ac"])
        self._widgets["lbl_onizleme"].config(text=t["onizleme"])
        self._widgets["btn_bitir"].config(text=t["bitir_kaydet"])
        self._widgets["btn_biriken_temizle"].config(text=t["biriken_temizle"])
        self._widgets["btn_dosya_ekle"].config(text=t["dosya_ekle_btn"])
        self._widgets["btn_kimlik"].config(text=t["kimlik_yanyana"])

        turkce = d == "Türkçe"
        self._widgets["kaynak_bilgi"].config(text="Otomatik kaynak seçimi\nADF doluysa besleyici, boşsa cam. İkisinde de belge varsa ADF önceliklidir." if turkce else "Automatic source\nLoaded ADF takes priority; otherwise use the flatbed.")
        self._widgets["ocr_check"].config(text="Tarama sonrası Türkçe metin çıkar" if turkce else "Extract Turkish text after scanning")
        self._widgets["btn_ocr"].config(text="Türkçe metin çıkar" if turkce else "Extract Turkish text")
        self._widgets["btn_metin_kopyala"].config(text="Metni kopyala" if turkce else "Copy text")
        self.metin_menu.entryconfigure(0, label="Kopyala" if turkce else "Copy")
        self.metin_menu.entryconfigure(1, label="Tüm metni kopyala" if turkce else "Copy all text")
        self.metin_menu.entryconfigure(3, label="Tümünü seç" if turkce else "Select all")
        self.sekmeler.tab(0, text="Sayfalar" if turkce else "Pages")
        self.sekmeler.tab(1, text="Türkçe metin" if turkce else "Turkish text")

        rg_c = self._widgets["rg_coz"]
        for dpi in ["100", "200", "300", "600"]:
            rg_c[dpi].config(text=f"{dpi} DPI")

        rg_r = self._widgets["rg_renk"]
        rg_r["renkli"].config(text=t["renkli"])
        rg_r["gri"].config(text=t["gri"])
        rg_r["sb"].config(text=t["sb"])

        if not self.durum.get() or self.durum.get() in [
            v["hazir"] for v in DILLER.values()
        ]:
            self.durum.set(t["hazir"])

        # Canvas placeholder
        if not self.onizleme_sayfalar:
            self.canvas.delete("all")
            w = self.canvas.winfo_width() or 500
            h = self.canvas.winfo_height() or 480
            self.canvas.create_text(w//2, h//2, text=t["onizleme_bos"],
                                    fill=METIN2, font=("DejaVu Sans", 12),
                                    justify=tk.CENTER, tags="placeholder")

        # Sayfa etiketi
        if self.onizleme_sayfalar:
            toplam = len(self.onizleme_sayfalar)
            self.sayfa_label.config(
                text=f"{t['sayfa']} {self.aktif_sayfa + 1} / {toplam}")

    def _klasor_sec(self):
        secilen = filedialog.askdirectory(initialdir=self.kayit_yolu.get())
        if secilen:
            self.kayit_yolu.set(secilen)

    def _tara_baslat(self):
        if self.mesgul:
            return
        try:
            adet = int(self.sayfa_sayisi.get())
            if not 1 <= adet <= 100:
                raise ValueError
        except ValueError:
            messagebox.showerror(self._("hata_baslik"), "ADF sayfa sınırı 1–100 arasında olmalı.")
            return
        ayarlar = (self.kayit_yolu.get(), int(self.cozunurluk.get()), self.renk.get(), adet, self.ocr_otomatik.get(), self.ocr_modu.get())
        self._mesgul_ayarla(True)
        self.durum.set("Tarayıcı ve kağıt kaynağı kontrol ediliyor…")
        self._widgets["lbl_durum"].config(fg=VURGU2)
        threading.Thread(target=self._tara, args=ayarlar, daemon=True).start()

    def _islem_durumu(self, mesaj):
        self.root.after(0, self.durum.set, mesaj)

    def _ocr_ilerleme(self, sayfa, toplam):
        self._islem_durumu(f"Türkçe metin çıkarılıyor: {sayfa}/{toplam} sayfa…")

    def _tara(self, klasor, coz, renk_mod, adet, ocr, ocr_mod="Genel belge"):
        try:
            os.makedirs(klasor, exist_ok=True)
            self.islem.kontrol()
            cihaz, alan = tarayici_bul(islem=self.islem)
            self.islem.kontrol()
            renk_deger = {"renkli": "Color", "gri": "Gray", "sb": "Gray"}.get(renk_mod, "Color")
            if not self.biriken_klasor:
                self.biriken_klasor = tempfile.mkdtemp(prefix=".biriken_", dir=klasor)
            uyari = None
            self._oturum_yaz()
            with tempfile.TemporaryDirectory(prefix="_tarama_", dir=self.biriken_klasor) as gecici:
                try:
                    yeni, kaynak = otomatik_tara(cihaz, alan, gecici, coz, renk_deger, adet,
                        lambda s: self._islem_durumu("ADF belgeleri taranıyor…" if s == "ADF" else "Düz yüzey taranıyor…"), self.islem)
                except TaramaHatasi as hata:
                    if not hata.sayfalar:
                        raise
                    yeni, kaynak = hata.sayfalar, hata.kaynak
                    uyari = "Tarama yarıda kaldı; alınan sayfalar korundu: " + str(hata)
                eklenen = []
                self._gecmis_ekle()
                for yol in yeni:
                    dst = os.path.join(self.biriken_klasor, f"scan_{uuid.uuid4().hex}.png")
                    if renk_mod == "sb":
                        with Image.open(yol) as img:
                            img.convert("L").point(lambda p: 255 if p > 128 else 0, "1").save(dst, dpi=(coz, coz))
                    else:
                        os.replace(yol, dst)
                    self.biriken.append(dst)
                    eklenen.append(dst)
            self._oturum_yaz()
            if ocr:
                try:
                    metinler = turkce_ocr(eklenen, self._ocr_ilerleme, self.islem, ocr_mod, lambda i, details: self.ocr_raporlari.update({eklenen[i - 1]: details}))
                    self.ocr_sonuclari.update(zip(eklenen, metinler))
                except Exception as hata:
                    uyari = (uyari + "\n" if uyari else "") + "Tarama kaydedildi; Türkçe metin çıkarılamadı: " + str(hata)
            self.root.after(0, self._tarama_bitti, kaynak, ocr, uyari)
        except Exception as e:
            self.root.after(0, self._tara_hata, str(e))

    def _tarama_bitti(self, kaynak, ocr, uyari):
        self._biriken_eklendi()
        self.durum.set(f"{kaynak if kaynak == 'ADF' else 'Düz yüzey'} · {len(self.biriken)} sayfa" + (" · Türkçe metin hazır" if ocr and not uyari else ""))
        self._metin_guncelle()
        if ocr and not uyari:
            self.sekmeler.select(self.metin_paneli)
            if not any(self.ocr_sonuclari.values()):
                self.durum.set("Tarama tamamlandı; okunabilir Türkçe metin bulunamadı.")
        if uyari:
            self.durum.set("Alınan sayfalar korundu; işlem uyarısı var.")
            messagebox.showwarning("Tarama / Türkçe OCR", uyari)

    def _ocr_baslat(self):
        if self.mesgul or not self.biriken:
            return
        self._mesgul_ayarla(True)
        threading.Thread(target=self._ocr_thread, args=(list(self.biriken), self.ocr_modu.get()), daemon=True).start()

    def _ocr_thread(self, sayfalar, mod="Genel belge"):
        try:
            self.ocr_sonuclari.update(zip(sayfalar, turkce_ocr(sayfalar, self._ocr_ilerleme, self.islem, mod, lambda i, details: self.ocr_raporlari.update({sayfalar[i - 1]: details}))))
            self.root.after(0, self._ocr_bitti)
        except Exception as hata:
            self.root.after(0, self._tara_hata, str(hata))

    def _ocr_bitti(self):
        self._mesgul_ayarla(False)
        self._metin_guncelle()
        self._oturum_yaz()
        self.sekmeler.select(self.metin_paneli)
        self.durum.set("Türkçe metin hazır. Kopyalayabilir veya TXT olarak dışa aktarabilirsiniz."
                       if any(self.ocr_sonuclari.values()) else "Okunabilir Türkçe metin bulunamadı. Belgeyi ve çözünürlüğü kontrol edin.")
        self._widgets["lbl_durum"].config(fg=YESIL)

    def _metin_guncelle(self):
        metin = "\n\n".join(f"— Sayfa {i} —\n{self.ocr_sonuclari.get(yol, 'Bu sayfadan henüz metin çıkarılmadı.') or 'Okunabilir metin bulunamadı.'}" for i, yol in enumerate(self.biriken, 1))
        self.metin_alani.configure(state=tk.NORMAL)
        self.metin_alani.delete("1.0", tk.END)
        self.metin_alani.insert("1.0", metin)
        offset = 0
        count = 0
        for i, path in enumerate(self.biriken, 1):
            header = f"— Sayfa {i} —\n"
            body = self.ocr_sonuclari.get(path, 'Bu sayfadan henüz metin çıkarılmadı.') or 'Okunabilir metin bulunamadı.'
            details = self.ocr_raporlari.get(path, {})
            if details.get('metin') == body:
                for tag, spans in (("ocr_dusuk", details.get('dusuk_guven', [])), ("ocr_numara", details.get('numaralar', []))):
                    for start, end in spans:
                        self.metin_alani.tag_add(tag, f"1.0+{offset + len(header) + start}c", f"1.0+{offset + len(header) + end}c")
                count += len(details.get('dusuk_guven', []))
            offset += len(header) + len(body) + 2
        self.ocr_bilgi.configure(text=f"{count} düşük güvenli kelime sarı ile işaretli · Uzun numaralar mavi. Orijinal belgeyle kontrol edin.")
        self.metin_alani.configure(state=tk.DISABLED)
        self._widgets["btn_metin_kopyala"].configure(state=tk.NORMAL if any(self.ocr_sonuclari.get(yol) for yol in self.biriken) else tk.DISABLED)

    def _metin_tumunu_sec(self, event=None):
        self.metin_alani.focus_set()
        self.metin_alani.tag_add(tk.SEL, "1.0", "end-1c")
        return "break"

    def _metin_sag_tik(self, event):
        self.metin_alani.focus_set()
        self.metin_menu.entryconfigure(0, state=tk.NORMAL if self.metin_alani.tag_ranges(tk.SEL) else tk.DISABLED)
        self.metin_menu.entryconfigure(1, state=self._widgets["btn_metin_kopyala"]["state"])
        try:
            self.metin_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.metin_menu.grab_release()
        return "break"

    def _metin_kopyala(self, secili=False):
        if secili and self.metin_alani.tag_ranges(tk.SEL):
            metin = self.metin_alani.get(tk.SEL_FIRST, tk.SEL_LAST)
        else:
            metin = "\n\n".join(self.ocr_sonuclari.get(yol, "") for yol in self.biriken).strip()
        if not metin:
            return "break"
        self.root.clipboard_clear()
        self.root.clipboard_append(metin)
        self.root.update_idletasks()
        self.durum.set("Türkçe metin panoya kopyalandı.")
        return "break"

    def _biriken_eklendi(self):
        """Tarama bitti; biriken sayfaları önizlemede göster, butonları aç."""
        self._mesgul_ayarla(False)
        t = DILLER.get(self.aktif_dil.get(), DILLER["Türkçe"])
        self.durum.set(t["biriken"].format(n=len(self.biriken)))
        self._widgets["lbl_durum"].config(fg=YESIL)
        self._biriken_butonlari(True)
        self._onizleme_yukle(self.biriken)
        self._metin_guncelle()
        self._oturum_yaz()
        # En son taranan sayfaya atla
        if self.onizleme_sayfalar:
            self.aktif_sayfa = len(self.onizleme_sayfalar) - 1
            self._sayfa_goster()

    def _biriken_butonlari(self, goster):
        self._mesgul_ayarla(self.mesgul)

    def _dosya_ekle(self):
        """Mevcut görselleri (JPG/TIFF/PNG vb.) biriktirmeye ekler."""
        if self.mesgul:
            return
        dosyalar = filedialog.askopenfilenames(
            title="Dosya Ekle",
            initialdir=self.kayit_yolu.get(),
            filetypes=[
                ("Belgeler ve görseller", "*.pdf *.PDF *.jpg *.jpeg *.png *.tif *.tiff *.TIF *.TIFF *.bmp *.gif *.webp"),
                ("PDF", "*.pdf *.PDF"),
                ("JPEG", "*.jpg *.jpeg"),
                ("TIFF", "*.tif *.tiff *.TIF *.TIFF"),
                ("PNG", "*.png"),
                ("Tüm dosyalar", "*.*"),
            ],
        )
        self._dosyalari_ekle(dosyalar)

    def _surukle_birak(self, yollar):
        """Dosya yöneticisinden bırakılan dosyaları Dosya Ekle ile aynı yoldan içe aktarır."""
        if self.mesgul:
            self.durum.set("Önceki işlem bitmeden dosya eklenemez.")
            return
        dosyalar = [p for p in yollar if os.path.isfile(p) and os.path.splitext(p)[1].lower() in DESTEKLENEN_UZANTILAR]
        if not dosyalar:
            messagebox.showwarning("Dosya Ekle", "Bırakılan dosyalar desteklenmiyor.\nPDF, JPG, PNG veya TIFF bırakın.")
            return
        self._dosyalari_ekle(dosyalar)

    def _dosyalari_ekle(self, dosyalar):
        if not dosyalar:
            return
        self._mesgul_ayarla(True)
        self.durum.set("Dosyalar içe aktarılıyor…")
        threading.Thread(target=self._dosya_ekle_thread, args=(list(dosyalar), self.kayit_yolu.get()),
                         daemon=True).start()

    def _dosya_ekle_thread(self, dosyalar, klasor):
        try:
            os.makedirs(klasor, exist_ok=True)
            if not self.biriken_klasor:
                self.biriken_klasor = tempfile.mkdtemp(prefix=".biriken_", dir=klasor)
            # Stage all input before committing; a bad file leaves existing pages intact.
            with tempfile.TemporaryDirectory(dir=self.biriken_klasor) as stage:
                staged = []
                for n, path in enumerate(dosyalar):
                    self.islem.kontrol()
                    self._islem_durumu(f"Dosya içe aktarılıyor: {n + 1}/{len(dosyalar)}…")
                    folder = os.path.join(stage, str(n))
                    os.mkdir(folder)
                    if path.lower().endswith('.pdf'):
                        staged.extend(pdf_ice_aktar(path, folder, int(self.cozunurluk.get()), self.islem))
                    else:
                        staged.extend(gorselleri_ice_aktar([path], folder, islem=self.islem))
                self.islem.kontrol()
                self._gecmis_ekle()
                for path in staged:
                    dst = os.path.join(self.biriken_klasor, f"import_{uuid.uuid4().hex}.png")
                    os.replace(path, dst)
                    self.biriken.append(dst)
            self.root.after(0, self._biriken_eklendi)
        except Exception as e:
            self.root.after(0, self._tara_hata, str(e))

    def _coklu_bitir(self):
        if not self.biriken or self.mesgul:
            return
        try:
            selected = sayfa_araligi(self.cikti_sayfalari.get(), len(self.biriken))
        except ValueError as error:
            messagebox.showerror("Sayfa seçimi", str(error))
            return
        bicim = self.cikti_formati.get()
        uzanti = {"PDF": ".pdf", "Aranabilir PDF": ".pdf", "TIFF": ".tiff", "PNG": ".png", "JPEG": ".jpg", "TXT": ".txt"}[bicim]
        hedef = filedialog.asksaveasfilename(
            title=self._("bitir_kaydet"), initialdir=self.kayit_yolu.get(),
            initialfile=f"{dosya_adi_oner(self.dosya_adi.get())}_{datetime.now():%Y%m%d_%H%M%S}{uzanti}",
            defaultextension=uzanti, filetypes=[(bicim, "*" + uzanti)])
        if not hedef:
            return
        if os.path.splitext(hedef)[1].lower() not in {"PDF": (".pdf",), "Aranabilir PDF": (".pdf",), "TIFF": (".tif", ".tiff"), "PNG": (".png",), "JPEG": (".jpg", ".jpeg"), "TXT": (".txt",)}[bicim]:
            messagebox.showerror(self._("hata_baslik"), f"{bicim} için {uzanti} uzantısını kullanın.")
            return
        if bicim in ("PNG", "JPEG") and len(selected) > 1:
            kok, ext = os.path.splitext(hedef)
            mevcut = [f"{kok}_{i:03d}{ext}" for i in range(1, len(selected) + 1) if os.path.exists(f"{kok}_{i:03d}{ext}")]
            if mevcut and not messagebox.askyesno("Dosyalar mevcut", f"{len(mevcut)} numaralı dosya değiştirilecek. Devam edilsin mi?"):
                return
        self._mesgul_ayarla(True)
        self.durum.set("Dosyalar dönüştürülüyor…")
        threading.Thread(target=self._coklu_kaydet, args=(hedef, [self.biriken[i] for i in selected], int(self.cozunurluk.get()), bicim == "Aranabilir PDF", self.cikti_kalite.get(), self.etiketler.get()), daemon=True).start()

    def _coklu_kaydet(self, cikti, sayfalar, dpi, searchable=False, quality="Orijinal", tags=""):
        try:
            if os.path.splitext(cikti)[1].lower() == ".txt":
                eksik = [yol for yol in sayfalar if yol not in self.ocr_sonuclari]
                if eksik:
                    self.ocr_sonuclari.update(zip(eksik, turkce_ocr(eksik, self._ocr_ilerleme, self.islem)))
                metni_kaydet([self.ocr_sonuclari[yol] for yol in sayfalar], cikti)
                hedefler = [cikti]
                self.root.after(0, self._metin_guncelle)
            else:
                hedefler = belge_kaydet(sayfalar, cikti, dpi, searchable, quality, self.islem,
                    lambda i, total: self._islem_durumu(f"Dışa aktarılıyor: {i}/{total} sayfa…"))
            text = "\n\n".join(self.ocr_sonuclari.get(path, "") for path in sayfalar)
            try:
                archive = Arsiv(os.path.join(os.path.dirname(self.biriken_klasor), 'arsiv.sqlite3'))
                for target in hedefler:
                    archive.ekle(target, text, tags)
            except Exception as error:
                self._islem_durumu('Belge kaydedildi; arşiv kaydı yapılamadı: ' + str(error))
            self.son_dosyayi = hedefler[0]
            mesaj = f"{len(sayfalar)} sayfa → {len(hedefler)} dosya · {os.path.basename(hedefler[0])}"
            self.root.after(0, self._coklu_kaydedildi, mesaj)
        except Exception as e:
            self.root.after(0, self._tara_hata, str(e))

    def _coklu_kaydedildi(self, mesaj):
        self.ilerleme.stop()
        self.durum.set(mesaj)
        self._widgets["lbl_durum"].config(fg=YESIL)
        self._widgets["btn_tara"].config(state=tk.NORMAL)
        self._widgets["btn_bitir"].config(state=tk.NORMAL)
        self._widgets["btn_kimlik"].config(state=tk.NORMAL)
        self._widgets["btn_dosya"].config(state=tk.NORMAL)
        self._mesgul_ayarla(False)  # farklı biçime tekrar dışa aktarabilmek için sayfaları koru
        self._oturum_yaz()

    def _a4_yanyana(self, dosyalar, dpi):
        """Sayfaları bir A4 üzerine yan yana (gerekirse birden çok satıra
        bölünerek) yerleştirir. Görseller taranan çözünürlükle aynı DPI'da
        olduğu için gerçek boyutlarında yerleşir; sığmazsa küçültülür."""
        MM_GENIS, MM_YUKSEK = 210, 297
        KENAR_MM, BOSLUK_MM = 8, 6

        def px(mm):
            return round(mm / 25.4 * dpi)

        sayfa_w, sayfa_h = px(MM_GENIS), px(MM_YUKSEK)
        kenar, bosluk = px(KENAR_MM), px(BOSLUK_MM)

        imgler = [Image.open(p).convert("RGB") for p in dosyalar]
        n = len(imgler)
        cols = n if n <= 3 else -(-n // 2)  # 2 sayfa -> yan yana; >3 -> 2 satır
        rows = -(-n // cols)

        alan_w = sayfa_w - 2 * kenar - (cols - 1) * bosluk
        alan_h = sayfa_h - 2 * kenar - (rows - 1) * bosluk
        hucre_w, hucre_h = alan_w // cols, alan_h // rows

        # Sadece büyükse küçült; küçükse gerçek boyutunda bırak
        for im in imgler:
            if im.width > hucre_w or im.height > hucre_h:
                im.thumbnail((hucre_w, hucre_h), Image.LANCZOS)

        canvas = Image.new("RGB", (sayfa_w, sayfa_h), "white")
        for i, im in enumerate(imgler):
            r, c = divmod(i, cols)
            hucre_x = kenar + c * (hucre_w + bosluk)
            hucre_y = kenar + r * (hucre_h + bosluk)
            x = hucre_x + (hucre_w - im.width) // 2
            y = hucre_y + (hucre_h - im.height) // 2
            canvas.paste(im, (x, y))
        return canvas

    def _kimlik_yanyana_kaydet(self):
        """Biriken sayfaları (ör. kimlik ön/arka yüzü) tek A4'e yan yana
        yerleştirip PDF/görsel olarak kaydeder."""
        t = DILLER.get(self.aktif_dil.get(), DILLER["Türkçe"])
        if len(self.biriken) < 2:
            messagebox.showwarning(t["hata_baslik"], t["kimlik_yetersiz"])
            return
        zaman = datetime.now().strftime("%Y%m%d_%H%M%S")
        hedef = filedialog.asksaveasfilename(
            title=t["kimlik_yanyana"],
            initialdir=self.kayit_yolu.get(),
            initialfile=f"kimlik_{zaman}.pdf",
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf"), ("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg")],
        )
        if not hedef:
            return
        self._mesgul_ayarla(True)
        threading.Thread(target=self._kimlik_yanyana_thread, args=(hedef,),
                         daemon=True).start()

    def _kimlik_yanyana_thread(self, cikti):
        try:
            t = DILLER.get(self.aktif_dil.get(), DILLER["Türkçe"])
            dpi = int(self.cozunurluk.get())
            kompozit = self._a4_yanyana(self.biriken, dpi)
            uzanti = os.path.splitext(cikti)[1].lower()

            if uzanti == ".pdf":
                klasor = os.path.dirname(cikti) or self.kayit_yolu.get()
                ham_pdf = os.path.join(klasor,
                                       f"_ham_{datetime.now():%H%M%S%f}.pdf")
                kompozit.save(ham_pdf, "PDF", resolution=dpi)
                sikistir_pdf(ham_pdf, cikti)
                try:
                    os.remove(ham_pdf)
                except Exception:
                    pass
            elif uzanti in (".jpg", ".jpeg"):
                kompozit.save(cikti, "JPEG", quality=90, dpi=(dpi, dpi))
            else:
                kompozit.save(cikti, "PNG", dpi=(dpi, dpi))

            self.son_dosyayi = cikti
            mesaj = f"{t['kaydedildi']}: {os.path.basename(cikti)}"
            self.root.after(0, self._coklu_kaydedildi, mesaj)
        except Exception as e:
            self.root.after(0, self._tara_hata, str(e))

    def _coklu_temizle(self):
        """Biriken sayfaları ve önizlemeyi temizler."""
        if self.mesgul:
            return
        for f in list(self.biriken):
            try:
                os.remove(f)
            except Exception:
                pass
        old_folder = self.biriken_klasor
        if old_folder:
            manifest = os.path.join(os.path.dirname(old_folder), '.tmscanner-session.json')
            if os.path.isfile(manifest):
                try:
                    with open(manifest, encoding='utf-8') as f:
                        owned = json.load(f).get('folder') == old_folder
                    if owned:
                        os.remove(manifest)
                except (OSError, ValueError):
                    pass
            shutil.rmtree(old_folder, ignore_errors=True)
        self._undo.clear()
        self._redo.clear()
        self._thumbs.clear()
        self.biriken = []
        self.ocr_sonuclari.clear()
        self.ocr_raporlari.clear()
        self._metin_guncelle()
        if self.biriken_klasor:
            try:
                for f in glob.glob(f"{self.biriken_klasor}/*"):
                    try:
                        os.remove(f)
                    except Exception:
                        pass
                os.rmdir(self.biriken_klasor)
            except Exception:
                pass
            self.biriken_klasor = None
        self._biriken_butonlari(False)
        self.onizleme_sayfalar = []
        self.aktif_sayfa = 0
        self.sayfa_label.config(text="")
        self.onceki_btn.config(state=tk.DISABLED)
        self.sonraki_btn.config(state=tk.DISABLED)
        t = DILLER.get(self.aktif_dil.get(), DILLER["Türkçe"])
        w = self.canvas.winfo_width() or 500
        h = self.canvas.winfo_height() or 480
        self.canvas.delete("all")
        self.canvas.create_text(w // 2, h // 2, text=t["onizleme_bos"],
                                fill=METIN2, font=("DejaVu Sans", 12),
                                justify=tk.CENTER, tags="placeholder")

    def _surum_notlari_goster(self):
        d = self.aktif_dil.get()
        metin = SURUM_NOTLARI.get(d, SURUM_NOTLARI["English"])
        messagebox.showinfo(f"{__app_name__} v{__version__}", metin)

    def _tara_hata(self, mesaj):
        self._mesgul_ayarla(False)
        t = DILLER.get(self.aktif_dil.get(), DILLER["Türkçe"])
        self.durum.set(f"{t['hata']}: {mesaj.splitlines()[0][:180]}")
        self._widgets["lbl_durum"].config(fg=KIRMIZI)
        self._widgets["btn_tara"].config(state=tk.NORMAL)
        if mesaj.startswith("İşlem iptal"):
            self.durum.set(mesaj)
            self._oturum_yaz()
            return
        messagebox.showerror(t["hata_baslik"], mesaj)

    def _onizleme_yukle(self, sayfalar):
        self.onizleme_sayfalar = list(sayfalar)
        self.zoom = 1
        self._preview_path = None
        if self.onizleme_sayfalar:
            self.aktif_sayfa = 0
            self._sayfa_goster()
        self._kucuk_onizlemeler()

    def _sayfa_goster(self):
        self._preview_goster()

    def _canvas_boyut_degisti(self, event):
        if self.onizleme_sayfalar:
            self._sayfa_goster()
        else:
            # Placeholder metnini ortala
            t = DILLER.get(self.aktif_dil.get(), DILLER["Türkçe"])
            self.canvas.delete("all")
            self.canvas.create_text(event.width // 2, event.height // 2,
                                    text=t["onizleme_bos"], fill=METIN2,
                                    font=("DejaVu Sans", 12), justify=tk.CENTER,
                                    tags="placeholder")

    def _onceki_sayfa(self):
        if self.aktif_sayfa > 0:
            self.aktif_sayfa -= 1
            self._sayfa_goster()

    def _sonraki_sayfa(self):
        if self.aktif_sayfa < len(self.onizleme_sayfalar) - 1:
            self.aktif_sayfa += 1
            self._sayfa_goster()

    def _son_dosyayi_ac(self):
        if self.son_dosyayi and os.path.exists(self.son_dosyayi):
            subprocess.Popen(["xdg-open", self.son_dosyayi])


if __name__ == "__main__":
    # className: pencere yöneticisinin (GNOME Shell) doğru simgeyi bulabilmesi
    # için .desktop dosyasındaki StartupWMClass ile eşleşmesi gerekiyor.
    root = tk.Tk(className="tmscanner")
    app = TMScanner(root)
    root.mainloop()
