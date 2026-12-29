"""tkinter.filedialog yerine sistemin GTK dosya penceresi (zenity).

Liste görünümü, tarihe göre sıralama ve kenar çubuğundaki klasörler için. Aynı
fonksiyon adlarını ve parametreleri kabul eder; zenity yoksa veya hata verirse
tkinter.filedialog'a döner.
"""
import os
import shutil
import subprocess
import time
import tkinter as tk
from tkinter import filedialog as _tk
from tkinter import messagebox

# Snap/VS Code gibi ortamlardan gelen kütüphane yolları GTK'yı bozabilir.
_TEMIZLENECEK = ("LD_LIBRARY_PATH", "LD_PRELOAD", "GTK_PATH", "GTK_EXE_PREFIX", "GIO_MODULE_DIR",
                 "GDK_PIXBUF_MODULE_FILE", "GTK_IM_MODULE_FILE")


def _filtreler(filetypes):
    args = []
    for name, pattern in filetypes or ():
        if isinstance(pattern, (list, tuple)):
            pattern = " ".join(pattern)
        pattern = " ".join("*" if p == "*.*" else p for p in pattern.split())
        args.append(f"--file-filter={name} | {pattern}")
    return args


def _calistir(args, parent):
    """Seçimi döndürür; iptalde '', zenity kullanılamazsa None."""
    if not shutil.which("zenity"):
        return None
    root = parent or tk._default_root
    env = {k: v for k, v in os.environ.items() if k not in _TEMIZLENECEK}
    try:
        proc = subprocess.Popen(["zenity", "--file-selection", *args], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, env=env)
    except OSError:
        return None
    # Pencere açıkken ana pencere donmuş görünmesin; kullanıcı girdisi işlenmez.
    while proc.poll() is None:
        if root:
            try:
                root.update_idletasks()
            except tk.TclError:
                pass
        time.sleep(0.05)
    out = proc.stdout.read().rstrip("\n")
    if proc.returncode == 0:
        return out
    if proc.returncode == 1:
        return ""
    return None


def _baslangic(initialdir, initialfile=""):
    folder = initialdir if initialdir and os.path.isdir(initialdir) else os.path.expanduser("~")
    return f"--filename={os.path.join(folder, initialfile or '')}"


def askopenfilename(title="Dosya aç", initialdir=None, filetypes=(), parent=None, **kw):
    sonuc = _calistir([f"--title={title}", _baslangic(initialdir), *_filtreler(filetypes)], parent)
    if sonuc is None:
        return _tk.askopenfilename(title=title, initialdir=initialdir, filetypes=filetypes or [("", "*")],
                                   parent=parent, **kw)
    return sonuc


def askopenfilenames(title="Dosya aç", initialdir=None, filetypes=(), parent=None, **kw):
    sonuc = _calistir([f"--title={title}", "--multiple", "--separator=\n", _baslangic(initialdir),
                       *_filtreler(filetypes)], parent)
    if sonuc is None:
        return _tk.askopenfilenames(title=title, initialdir=initialdir, filetypes=filetypes or [("", "*")],
                                    parent=parent, **kw)
    return tuple(p for p in sonuc.split("\n") if p)


def asksaveasfilename(title="Kaydet", initialdir=None, initialfile="", defaultextension="", filetypes=(),
                      parent=None, **kw):
    sonuc = _calistir([f"--title={title}", "--save", _baslangic(initialdir, initialfile),
                       *_filtreler(filetypes)], parent)
    if sonuc is None:
        return _tk.asksaveasfilename(title=title, initialdir=initialdir, initialfile=initialfile,
                                     defaultextension=defaultextension, filetypes=filetypes or [("", "*")],
                                     parent=parent, **kw)
    if sonuc and defaultextension and not os.path.splitext(sonuc)[1]:
        sonuc += defaultextension
        # GTK yalnız yazılan adı sordu; uzantı eklenince oluşan dosyayı ayrıca sor.
        if os.path.exists(sonuc) and not messagebox.askyesno(
                "Dosya mevcut", f"{os.path.basename(sonuc)} zaten var. Değiştirilsin mi?", parent=parent):
            return ""
    return sonuc


def askdirectory(title="Klasör seç", initialdir=None, parent=None, **kw):
    sonuc = _calistir([f"--title={title}", "--directory", _baslangic(initialdir)], parent)
    if sonuc is None:
        return _tk.askdirectory(title=title, initialdir=initialdir, parent=parent, **kw)
    return sonuc
