"""Dosya yöneticisinden pencereye sürükle-bırak (tkdnd).

Sistem `tkdnd` paketini (apt install tkdnd) ya da `tkinterdnd2` içindeki kopyayı
kullanır. İkisi de yoksa sürükle-bırak devre dışı kalır, uygulama etkilenmez.
"""
import tkinter as tk
from urllib.parse import unquote, urlparse


def _tkdnd_yukle(root):
    try:
        root.tk.call("package", "require", "tkdnd")
        return True
    except tk.TclError:
        pass
    try:
        from tkinterdnd2 import TkinterDnD
        TkinterDnD._require(root)
        return True
    except Exception:  # noqa: BLE001 - paket yok ya da platform desteklenmiyor
        return False


def yollari_coz(root, data):
    """tkdnd'nin Tcl listesini dosya yollarına çevirir; file:// adreslerini de kabul eder."""
    yollar = []
    for item in root.tk.splitlist(data):
        if item.startswith("file://"):
            item = unquote(urlparse(item).path)
        if item:
            yollar.append(item)
    return yollar


def etkinlestir(root, callback, widget=None):
    """Bırakılan dosyaları callback(yollar) ile bildirir. Etkinleşirse True döner.
    Pencerenin kendisine kaydolmak yeterli: tkdnd, alt widget'lardan üst pencereye çıkar."""
    if not _tkdnd_yukle(root):
        return False
    target = (widget or root)._w

    def kabul(*_):
        return "copy"

    def birak(data):
        yollar = yollari_coz(root, data)
        if yollar:
            root.after(0, callback, yollar)
        return "copy"

    root.tk.call("tkdnd::drop_target", "register", target, "DND_Files")
    root.tk.call("bind", target, "<<DropEnter>>", root.register(kabul))
    root.tk.call("bind", target, "<<DropPosition>>", root.register(kabul))
    root.tk.call("bind", target, "<<Drop:DND_Files>>", root.register(birak) + " %D")
    return True
