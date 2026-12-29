"""Document editing, zoom, print, archive and cloud UI for TMScanner."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import native_dialog as filedialog
from PIL import Image, ImageTk, ImageEnhance
from document_tools import (Islem, IslemIptal, Arsiv, belge_kaydet, komut, pdf_ice_aktar,
    bos_sayfa, otomatik_kirp, egiklik_duzelt, sayfa_araligi, elle_duplex,
    dosya_adi_oner, oturum_kaydet, oturum_oku)

RESAMPLE = getattr(Image, "Resampling", Image)
TRANSPOSE = getattr(Image, "Transpose", Image)
TRANSFORM = getattr(Image, "Transform", Image)


class DocumentUI:
    def _cikti_ayar_dialog(self):
        if self.mesgul:
            return
        win = tk.Toplevel(self.root)
        win.title('Çıktı ayarları')
        fields = ttk.Frame(win, padding=20)
        fields.pack(fill=tk.BOTH, expand=True)
        for row, (title, widget) in enumerate([
            ('Dosya adı', ttk.Entry(fields, textvariable=self.dosya_adi, width=32)),
            ('Kalite', ttk.Combobox(fields, textvariable=self.cikti_kalite, values=['Orijinal', 'Küçük dosya'], state='readonly', width=30)),
            ('Sayfalar', ttk.Entry(fields, textvariable=self.cikti_sayfalari, width=32)),
            ('Etiketler', ttk.Entry(fields, textvariable=self.etiketler, width=32))]):
            ttk.Label(fields, text=title).grid(row=row, column=0, sticky='w', padx=8, pady=8)
            widget.grid(row=row, column=1, sticky='ew', pady=8)
        ttk.Label(fields, text='Sayfalar: boş = tümü; örnek: 1-3,5. Etiketler arşivde aranabilir.', wraplength=400).grid(row=4, column=0, columnspan=2, pady=10)
        ttk.Button(fields, text='Dosya adı öner', command=self._ad_oner).grid(row=5, column=0, pady=10)
        ttk.Button(fields, text='Tamam', command=win.destroy).grid(row=5, column=1, pady=10)

    def _belge_araclari(self, parent, preview_frame):
        self.zoom = 1.0  # relative to fitted page
        self._preview_path = None
        self._preview_image = None
        self._undo = []
        self._redo = []
        self._thumbs = OrderedDict()
        self._thumb_drag = None
        self._crop_mode = False
        self._crop_start = None
        self._crop_box = None
        self._crop_rect = None
        self.islem = Islem()
        self._cloud_process = None
        self.root.protocol('WM_DELETE_WINDOW', self._kapat)
        menu = tk.Menu(self.root)
        self.root.config(menu=menu)
        belge = tk.Menu(menu, tearoff=False)
        menu.add_cascade(label='Belge', menu=belge)
        for label, command in [('Hukuk büro arşivi…', self._buro_arsiv), ('Yazdır…', self._yazdir_dialog), ('Eski tarama kayıtları…', self._arsiv_dialog),
            ('Buluta yükle…', self._bulut_dialog), ('Elle çift taraflı sırala…', self._duplex_dialog),
            ('Otomatik dosya adı öner', self._ad_oner), ('Oturumu kaydet', self._oturum_yaz)]:
            belge.add_command(label=label, command=command)
        duzen = tk.Menu(menu, tearoff=False)
        menu.add_cascade(label='Düzenle', menu=duzen)
        for label, command in [('Geri al', self._geri_al), ('Yinele', self._yinele),
            ('Sayfayı sola döndür', lambda: self._duzenle('sol')), ('Sayfayı sağa döndür', lambda: self._duzenle('sag')),
            ('Kırpma alanı seç', self._kirp_modu), ('Kırpmayı uygula', self._kirp_uygula),
            ('Otomatik kırp', lambda: self._duzenle('kirp')), ('Eğikliği düzelt', lambda: self._duzenle('egiklik')),
            ('Parlaklık / kontrast…', self._ton_dialog), ('Boş sayfaları kontrol et…', self._bos_kontrol),
            ('Sayfa sil', self._sayfa_sil), ('Sayfayı öne taşı', lambda: self._sayfa_tasi(-1)),
            ('Sayfayı arkaya taşı', lambda: self._sayfa_tasi(1)), ('OCR metnini düzelt…', self._metin_duzelt)]:
            duzen.add_command(label=label, command=command)
        self.root.bind('<Control-z>', lambda e: self._geri_al())
        self.root.bind('<Control-y>', lambda e: self._yinele())
        # Keep the document tall: one compact toolbar and a vertical page rail.
        page_frame = self.canvas.master
        self.preview_body = tk.Frame(preview_frame, bg='#eef2f6')
        self.preview_body.pack(fill=tk.BOTH, expand=True, before=page_frame)
        page_frame.pack_forget()
        self.thumbnail_panel = tk.Frame(self.preview_body, bg='#eef2f6', width=86)
        self.thumbnail_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
        self.thumbnail_panel.pack_propagate(False)
        self.thumb_canvas = tk.Canvas(self.thumbnail_panel, width=72, height=1, bg='#eef2f6', highlightthickness=0)
        self.thumb_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        def thumb_view(*args):
            self.thumb_canvas.yview(*args)
            self._kucuk_onizlemeler()
        scroll = ttk.Scrollbar(self.thumbnail_panel, orient='vertical', command=thumb_view)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.thumb_canvas.configure(yscrollcommand=scroll.set)
        page_frame.pack(in_=self.preview_body, side=tk.LEFT, fill=tk.BOTH, expand=True)
        page_frame.lift()
        tools = tk.Frame(preview_frame, bg='#eef2f6', pady=4)
        tools.pack(fill=tk.X, before=self.preview_body)
        def button(text, cmd):
            w = tk.Button(tools, text=text, command=cmd, bg='#e8eef7', fg='#172b4d', relief='flat', padx=7, pady=5)
            w.pack(side=tk.LEFT, padx=(0, 4))
            return w
        button('−', lambda: self._zoom_degistir(1 / 1.2))
        button('+', lambda: self._zoom_degistir(1.2))
        button('Sığdır', self._zoom_sifirla)
        self.zoom_label = tk.Label(tools, text='Sığdır', bg='#eef2f6', fg='#64748b', width=6)
        self.zoom_label.pack(side=tk.LEFT, padx=4)
        edit_button = tk.Menubutton(tools, text='Düzenle ▾', menu=duzen, bg='#e8eef7', fg='#172b4d', relief='flat', padx=7, pady=5)
        edit_button.pack(side=tk.LEFT, padx=4)
        button('Yazdır', self._yazdir_dialog)
        self._focus_mode = False
        self.focus_button = button('Odak', self._odak_degistir)
        self.root.bind('<F11>', lambda e: self._odak_degistir())
        self.root.bind('<Escape>', self._odak_cik)
        self.thumb_canvas.bind('<ButtonPress-1>', self._thumb_bas)
        self.thumb_canvas.bind('<ButtonRelease-1>', self._thumb_birak)
        self.thumb_canvas.bind('<Configure>', lambda e: self._kucuk_onizlemeler())
        self.thumb_canvas.bind('<MouseWheel>', lambda e: self._thumb_scroll(-1 if e.delta > 0 else 1))
        self.thumb_canvas.bind('<Button-4>', lambda e: self._thumb_scroll(-1))
        self.thumb_canvas.bind('<Button-5>', lambda e: self._thumb_scroll(1))
        self.thumb_canvas.bind('<Delete>', lambda e: self._sayfa_sil())
        self.canvas.bind('<Delete>', lambda e: self._sayfa_sil())
        for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.canvas.bind(event, self._zoom_teker)
        self.canvas.bind('<ButtonPress-1>', self._canvas_bas)
        self.canvas.bind('<B1-Motion>', self._canvas_surukle)
        self.canvas.bind('<ButtonRelease-1>', self._canvas_birak)
        self.canvas.bind('<Escape>', lambda e: self._kirp_iptal())
        frame = self.canvas.master
        self.canvas.pack_forget()
        self.canvas.grid(row=0, column=0, sticky='nsew')
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        self.preview_vscroll = ttk.Scrollbar(frame, orient='vertical', command=lambda *a: self._kaydir('y', *a))
        self.preview_vscroll.grid(row=0, column=1, sticky='ns')
        self.preview_hscroll = ttk.Scrollbar(frame, orient='horizontal', command=lambda *a: self._kaydir('x', *a))
        self.preview_hscroll.grid(row=1, column=0, sticky='ew')
        self.canvas.configure(xscrollcommand=self.preview_hscroll.set, yscrollcommand=self.preview_vscroll.set)
        self._recover_after = self.root.after(150, self._oturum_kurtar)

    def _odak_degistir(self):
        self._focus_mode = not self._focus_mode
        if self._focus_mode:
            self.settings_panel.pack_forget()
            self.thumbnail_panel.pack_forget()
            self.header_panel.pack_forget()
        else:
            self.header_panel.pack(side=tk.TOP, fill=tk.X, before=self.main_panel)
            self.settings_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12), before=self.workspace_panel)
            self.thumbnail_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8), before=self.canvas.master)
        self.focus_button.configure(text='Geri dön' if self._focus_mode else 'Odak')
        self.root.after_idle(self._sayfa_goster)

    def _odak_cik(self, event=None):
        if self._focus_mode:
            self._odak_degistir()
        self._kirp_iptal()

    def _thumb_scroll(self, step):
        self.thumb_canvas.yview_scroll(step, 'units')
        self._kucuk_onizlemeler()
        return 'break'

    def _kucuk_onizlemeler(self):
        if not hasattr(self, 'thumb_canvas'):
            return
        count = len(self.biriken)
        self.thumb_canvas.configure(scrollregion=(0, 0, 72, max(1, count * 90)))
        start = max(0, int(self.thumb_canvas.canvasy(0) // 90))
        end = min(count, start + max(1, self.thumb_canvas.winfo_height() // 90) + 2)
        self.thumb_canvas.delete('all')
        active = set()
        for index in range(start, end):
            path = self.biriken[index]
            active.add(path)
            if path not in self._thumbs:
                try:
                    with Image.open(path) as source:
                        source.thumbnail((58, 62))
                        self._thumbs[path] = ImageTk.PhotoImage(source.copy())
                except OSError:
                    continue
            self._thumbs.move_to_end(path)
            x, y = 36, index * 90
            self.thumb_canvas.create_rectangle(1, y + 1, 71, y + 85, fill='#dbeafe' if index == self.aktif_sayfa else 'white', outline='#2563eb' if index == self.aktif_sayfa else '#d8e1ed')
            self.thumb_canvas.create_image(x, y + 35, image=self._thumbs[path])
            self.thumb_canvas.create_text(x, y + 76, text=str(index + 1), fill='#172b4d')
            if index == self.aktif_sayfa:
                self.thumb_canvas.create_oval(51, y + 3, 69, y + 21, fill='#2563eb', outline='', tags='selected_page')
                self.thumb_canvas.create_text(60, y + 12, text='✓', fill='white', font=('DejaVu Sans', 9, 'bold'), tags='selected_page')
        for path in list(self._thumbs):
            if len(self._thumbs) > 16 and path not in active:
                del self._thumbs[path]

    def _thumb_bas(self, event):
        self.thumb_canvas.focus_set()
        index = int(self.thumb_canvas.canvasy(event.y) // 90)
        if 0 <= index < len(self.biriken):
            self._thumb_drag = index
            self.aktif_sayfa = index
            self.zoom = 1
            self._sayfa_goster()

    def _thumb_birak(self, event):
        if self._thumb_drag is None:
            return
        end = min(max(0, int(self.thumb_canvas.canvasy(event.y) // 90)), len(self.biriken) - 1)
        if not self.mesgul and end != self._thumb_drag:
            self._gecmis_ekle()
            path = self.biriken.pop(self._thumb_drag)
            self.biriken.insert(end, path)
            self.aktif_sayfa = end
            self._belge_yenile()
        self._thumb_drag = None

    def _zoom_teker(self, event):
        direction = 1 if getattr(event, 'num', None) == 4 or getattr(event, 'delta', 0) > 0 else -1
        self._zoom_degistir(1.2 if direction > 0 else 1 / 1.2, event.x, event.y)
        return 'break'

    def _zoom_degistir(self, multiplier, x=None, y=None):
        if not self.biriken:
            return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        x, y = (w / 2 if x is None else x), (h / 2 if y is None else y)
        previous = self.zoom
        new = max(.25, min(8, previous * multiplier))
        point = (self.canvas.canvasx(x), self.canvas.canvasy(y))
        old_offset = getattr(self, '_page_origin', (24, 24))
        self.zoom = new
        self._sayfa_goster()
        new_offset = self._page_origin
        virtualw, virtualh = self._virtual_size
        self.canvas.xview_moveto(max(0, (new_offset[0] + (point[0] - old_offset[0]) * new / previous - x) / virtualw))
        self.canvas.yview_moveto(max(0, (new_offset[1] + (point[1] - old_offset[1]) * new / previous - y) / virtualh))
        self._sayfa_goster()

    def _zoom_sifirla(self):
        self.zoom = 1
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self._sayfa_goster()

    def _kaydir(self, axis, *args):
        getattr(self.canvas, axis + 'view')(*args)
        self._sayfa_goster()

    def _preview_goster(self):
        if not self.biriken:
            return
        self.aktif_sayfa = min(self.aktif_sayfa, len(self.biriken) - 1)
        path = self.biriken[self.aktif_sayfa]
        if path != self._preview_path:
            if self._preview_image:
                self._preview_image.close()
            with Image.open(path) as source:
                self._preview_image = source.convert('RGB')
            self._preview_path = path
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)
            self._kirp_iptal()
        image = self._preview_image
        w, h = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        fit = min(max(1, w - 48) / image.width, max(1, h - 48) / image.height)
        scale = fit * self.zoom
        sw, sh = image.width * scale, image.height * scale
        virtualw, virtualh = max(w, sw + 48), max(h, sh + 48)
        ox, oy = (virtualw - sw) / 2, (virtualh - sh) / 2
        self._page_origin, self._page_scale = (ox, oy), scale
        self._virtual_size = virtualw, virtualh
        self.canvas.configure(scrollregion=(0, 0, virtualw, virtualh))
        left, top = self.canvas.canvasx(0), self.canvas.canvasy(0)
        l, t, r, b = max(ox, left), max(oy, top), min(ox + sw, left + w), min(oy + sh, top + h)
        self.canvas.delete('all')
        self.canvas.create_rectangle(ox + 4, oy + 4, ox + sw + 4, oy + sh + 4, fill='#c3cddb', outline='')
        if r > l and b > t:
            box = ((l - ox) / scale, (t - oy) / scale, (r - ox) / scale, (b - oy) / scale)
            tile = image.transform((max(1, round(r - l)), max(1, round(b - t))), TRANSFORM.EXTENT, box, RESAMPLE.BICUBIC)
            self._tk_img = ImageTk.PhotoImage(tile)
            self.canvas.create_image(l, t, anchor='nw', image=self._tk_img)
            tile.close()
        if self._crop_box:
            a, b, c, d = self._crop_box
            self.canvas.create_rectangle(ox + a * scale, oy + b * scale, ox + c * scale, oy + d * scale, outline='#2563eb', width=2)
        self.zoom_label.configure(text="Sığdır" if abs(self.zoom - 1) < .001 else f'{scale * 100:.0f}%')
        self.sayfa_label.configure(text=f'Seçili: {self.aktif_sayfa + 1} / {len(self.biriken)}')
        self._widgets['btn_sayfa_sil'].configure(text=f'{self.aktif_sayfa + 1}. sayfayı çıkar')
        self.onceki_btn.configure(state='normal' if self.aktif_sayfa else 'disabled')
        self.sonraki_btn.configure(state='normal' if self.aktif_sayfa < len(self.biriken) - 1 else 'disabled')
        self._kucuk_onizlemeler()

    def _canvas_bas(self, event):
        self.canvas.focus_set()
        if self._crop_mode:
            self._crop_start = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        else:
            self.canvas.scan_mark(event.x, event.y)

    def _canvas_surukle(self, event):
        if not self.biriken:
            return
        if self._crop_mode and self._crop_start:
            ox, oy = self._page_origin
            scale = self._page_scale
            x, y = self._crop_start
            ex, ey = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
            self._crop_box = (max(0, (min(x, ex) - ox) / scale), max(0, (min(y, ey) - oy) / scale),
                min(self._preview_image.width, (max(x, ex) - ox) / scale), min(self._preview_image.height, (max(y, ey) - oy) / scale))
            self._sayfa_goster()
        else:
            self.canvas.scan_dragto(event.x, event.y, gain=1)
            self._sayfa_goster()

    def _canvas_birak(self, event):
        self._crop_start = None

    def _kirp_modu(self):
        if self.mesgul or not self.biriken:
            return
        self.sekmeler.select(0)
        self._crop_mode = True
        self.canvas.configure(cursor='crosshair')
        self.durum.set('Kırpılacak alanı fareyle seçin, sonra Uygula düğmesine basın. Esc: vazgeç.')

    def _kirp_iptal(self):
        self._crop_mode = False
        self._crop_box = None
        self.canvas.configure(cursor='')

    def _kirp_uygula(self):
        if not self._crop_box or self.mesgul:
            return
        box = tuple(round(x) for x in self._crop_box)
        if box[2] - box[0] < 5 or box[3] - box[1] < 5:
            return
        self._duzenle('alan', box)
        self._kirp_iptal()

    def _gecmis_ekle(self):
        self._undo.append((list(self.biriken), dict(self.ocr_sonuclari), self.aktif_sayfa))
        self._undo = self._undo[-20:]
        self._redo.clear()

    def _geri_al(self):
        self._history_apply(self._undo, self._redo)

    def _yinele(self):
        self._history_apply(self._redo, self._undo)

    def _history_apply(self, source, destination):
        if self.mesgul or not source:
            return
        destination.append((list(self.biriken), dict(self.ocr_sonuclari), self.aktif_sayfa))
        self.biriken, self.ocr_sonuclari, self.aktif_sayfa = source.pop()
        self._belge_yenile()

    def _belge_yenile(self):
        self.onizleme_sayfalar = list(self.biriken)
        self._mesgul_ayarla(False)
        self._metin_guncelle()
        self._oturum_yaz()
        if self.biriken:
            self.aktif_sayfa = min(max(0, self.aktif_sayfa), len(self.biriken) - 1)
            self._sayfa_goster()
        else:
            self.canvas.delete('all')
            self.canvas.configure(scrollregion=(0, 0, 0, 0))
            self.canvas.create_text(self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2,
                text='Önizlemede sayfa yok.\nTarama başlatın veya dosya ekleyin.', fill='#64748b', justify=tk.CENTER)
            self.sayfa_label.configure(text='')
            self.onceki_btn.configure(state=tk.DISABLED)
            self.sonraki_btn.configure(state=tk.DISABLED)
            self._kirp_iptal()
            if self._preview_image:
                self._preview_image.close()
                self._preview_image = None
            self._preview_path = None
            self._tk_img = None
            self._kucuk_onizlemeler()

    def _duzenle(self, kind, value=None):
        if self.mesgul or not self.biriken:
            return
        path = self.biriken[self.aktif_sayfa]
        self._mesgul_ayarla(True)
        def work():
            try:
                with Image.open(path) as source:
                    image = source.convert('RGB')
                    dpi = source.info.get('dpi', (300, 300))
                if kind == 'sol':
                    result = image.transpose(TRANSPOSE.ROTATE_90)
                elif kind == 'sag':
                    result = image.transpose(TRANSPOSE.ROTATE_270)
                elif kind == 'alan':
                    result = image.crop(value)
                elif kind == 'kirp':
                    result = otomatik_kirp(image)
                elif kind == 'egiklik':
                    result = egiklik_duzelt(image)
                else:
                    result = ImageEnhance.Contrast(ImageEnhance.Brightness(image).enhance(value[0])).enhance(value[1])
                self.islem.kontrol()
                target = os.path.join(self.biriken_klasor, f'edit_{uuid.uuid4().hex}.png')
                result.save(target, dpi=dpi)
                result.close()
                image.close()
                self.root.after(0, self._duzenleme_bitti, target)
            except Exception as error:
                self.root.after(0, self._tara_hata, str(error))
        threading.Thread(target=work, daemon=True).start()

    def _duzenleme_bitti(self, target):
        self._gecmis_ekle()
        self.biriken[self.aktif_sayfa] = target
        self._kirp_iptal()
        self._belge_yenile()
        self.durum.set('Sayfa düzenlendi. OCR metni bu sayfa için yeniden çıkarılmalı. Geri al kullanılabilir.')

    def _ton_dialog(self):
        if self.mesgul or not self.biriken:
            return
        win = tk.Toplevel(self.root)
        win.title('Parlaklık / kontrast')
        values = [tk.DoubleVar(value=1), tk.DoubleVar(value=1)]
        for label, var in zip(('Parlaklık', 'Kontrast'), values):
            ttk.Label(win, text=label).pack(padx=20, pady=(10, 0))
            tk.Scale(win, variable=var, from_=.3, to=2, resolution=.05, orient='horizontal', length=300).pack(padx=20)
        def apply():
            self._duzenle('ton', tuple(v.get() for v in values))
            win.destroy()
        ttk.Button(win, text='Uygula', command=apply).pack(pady=15)

    def _sayfa_sil(self):
        if self.mesgul or not self.biriken:
            return
        self._gecmis_ekle()
        removed = self.aktif_sayfa + 1
        self.biriken.pop(self.aktif_sayfa)
        self.cikti_sayfalari.set('')
        self._belge_yenile()
        self.durum.set(f'{removed}. sayfa belgeden çıkarıldı. {len(self.biriken)} sayfa kaldı. Geri al ile geri getirebilirsiniz.')

    def _sayfa_tasi(self, direction):
        if self.mesgul or not self.biriken:
            return
        old, new = self.aktif_sayfa, self.aktif_sayfa + direction
        if 0 <= new < len(self.biriken):
            self._gecmis_ekle()
            self.biriken[old], self.biriken[new] = self.biriken[new], self.biriken[old]
            self.aktif_sayfa = new
            self._belge_yenile()

    def _bos_kontrol(self):
        if self.mesgul or not self.biriken:
            return
        paths = list(self.biriken)
        self._mesgul_ayarla(True)
        def work():
            try:
                found = []
                for i, path in enumerate(paths):
                    self.islem.kontrol()
                    if bos_sayfa(path):
                        found.append(i)
                self.root.after(0, finish, found)
            except Exception as error:
                self.root.after(0, self._tara_hata, str(error))
        def finish(found):
            self._mesgul_ayarla(False)
            if not found:
                messagebox.showinfo('Boş sayfa kontrolü', 'Boş görünen sayfa bulunamadı.')
            elif messagebox.askyesno('Boş sayfa kontrolü', 'Boş görünen sayfalar: ' + ', '.join(str(i + 1) for i in found) + '\nBu sayfalar çıkarılsın mı? Geri al kullanılabilir.'):
                self._gecmis_ekle()
                self.biriken = [path for i, path in enumerate(paths) if i not in found]
                self._belge_yenile()
        threading.Thread(target=work, daemon=True).start()

    def _duplex_dialog(self):
        if self.mesgul or len(self.biriken) < 2:
            return
        count = simpledialog.askinteger('Elle çift taraflı tarama', 'Önce tüm ön yüzleri, sonra arka yüzleri tarayın.\nİlk kaç sayfa ön yüz?', minvalue=1, maxvalue=len(self.biriken) - 1, parent=self.root)
        if count is None:
            return
        reverse = messagebox.askyesno('Arka yüz sırası', 'Arka yüzler ters sırada mı tarandı?')
        try:
            paths = elle_duplex(self.biriken, count, reverse)
        except ValueError as error:
            messagebox.showerror('Çift taraflı sıralama', str(error))
            return
        self._gecmis_ekle()
        self.biriken = paths
        self._belge_yenile()

    def _metin_duzelt(self):
        if self.mesgul or not self.biriken:
            return
        path = self.biriken[self.aktif_sayfa]
        win = tk.Toplevel(self.root)
        win.title(f'OCR düzeltme · Sayfa {self.aktif_sayfa + 1}')
        win.geometry('960x600')
        with Image.open(path) as source:
            source.thumbnail((430, 500))
            photo = ImageTk.PhotoImage(source.copy())
        image_label = tk.Label(win, image=photo)
        image_label.photo = photo
        image_label.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        pane = tk.Frame(win)
        pane.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        text = tk.Text(pane, wrap='word', width=40)
        text.pack(fill=tk.BOTH, expand=True)
        text.insert('1.0', self.ocr_sonuclari.get(path, ''))
        def save():
            if self.mesgul or path not in self.biriken:
                return
            self._gecmis_ekle()
            self.ocr_sonuclari[path] = text.get('1.0', 'end-1c')
            self._metin_guncelle()
            self._oturum_yaz()
            win.destroy()
        ttk.Label(pane, text='Düzeltmeler TXT çıktısına uygulanır. Aranabilir PDF metni OCR ile yeniden üretilir.', wraplength=400).pack(pady=5)
        ttk.Button(pane, text='Metni kaydet', command=save).pack(pady=8)

    def _ad_oner(self):
        text = '\n'.join(self.ocr_sonuclari.get(p, '') for p in self.biriken)
        self.dosya_adi.set(dosya_adi_oner(text))

    def _profil_uygula(self, event=None):
        profile = self.profil.get()
        settings = {'Türkçe metin': ('300', 'gri', True, 'Aranabilir PDF', 'Orijinal'),
            'Kimlik': ('300', 'renkli', False, 'PDF', 'Orijinal'),
            'Renkli belge': ('300', 'renkli', False, 'PDF', 'Orijinal'),
            'E-posta için küçük PDF': ('200', 'gri', True, 'Aranabilir PDF', 'Küçük dosya')}
        if profile in settings and not self.mesgul:
            dpi, mode, ocr, form, quality = settings[profile]
            self.cozunurluk.set(dpi)
            self.renk.set(mode)
            self.ocr_otomatik.set(ocr)
            self.cikti_formati.set(form)
            self.cikti_kalite.set(quality)

    def _oturum_yaz(self):
        if not self.biriken_klasor:
            return
        try:
            oturum_kaydet(os.path.join(os.path.dirname(self.biriken_klasor), '.tmscanner-session.json'), self.biriken, self.ocr_sonuclari, self.biriken_klasor)
        except OSError as error:
            self._islem_durumu('Oturum kaydı yapılamadı: ' + str(error))

    def _oturum_kurtar(self):
        if self.biriken or self.mesgul:
            return
        path = os.path.join(self.kayit_yolu.get(), '.tmscanner-session.json')
        if not os.path.isfile(path):
            return
        try:
            folder, pages, texts = oturum_oku(path)
            if pages and messagebox.askyesno('Oturum kurtarma', f'Önceki oturumda {len(pages)} sayfa bulundu. Devam edilsin mi?'):
                self.biriken_klasor, self.biriken, self.ocr_sonuclari = folder, pages, texts
                self._belge_yenile()
        except (OSError, ValueError, KeyError, TypeError):
            self.durum.set('Önceki oturum okunamadı. Mevcut dosyalar korunuyor.')

    def _iptal_et(self):
        if self.mesgul:
            self.islem.durdur()
            self.durum.set('İşlem durduruluyor; alınan sayfalar korunacak…')

    def _kapat(self):
        if self.mesgul:
            self._iptal_et()
            self.root.after(200, self._kapat)
            return
        self._oturum_yaz()
        try:
            self.root.after_cancel(self._recover_after)
        except tk.TclError:
            pass
        if self._preview_image:
            self._preview_image.close()
        for folder in getattr(self, '_office_copies', []):
            shutil.rmtree(folder, ignore_errors=True)
        self.root.destroy()

    def _yazdir_dialog(self):
        if self.mesgul or not self.biriken:
            return
        win = tk.Toplevel(self.root)
        win.title('Yazdırma önizlemesi')
        win.geometry('650x620')
        self._print_window = win
        label = tk.Label(win)
        label.pack(fill=tk.BOTH, expand=True)
        paths = list(self.biriken)
        index = [0]
        page_label = ttk.Label(win)
        page_label.pack()
        def preview(step=0):
            index[0] = min(max(0, index[0] + step), len(paths) - 1)
            with Image.open(paths[index[0]]) as source:
                source.thumbnail((550, 330))
                photo = ImageTk.PhotoImage(source.copy())
            label.configure(image=photo)
            label.photo = photo
            page_label.configure(text=f'Sayfa {index[0] + 1}/{len(paths)}')
        nav = ttk.Frame(win)
        nav.pack()
        ttk.Button(nav, text='Önceki', command=lambda: preview(-1)).pack(side=tk.LEFT)
        ttk.Button(nav, text='Sonraki', command=lambda: preview(1)).pack(side=tk.LEFT)
        fields = ttk.Frame(win, padding=10)
        fields.pack(fill=tk.X)
        printer = tk.StringVar()
        combo = ttk.Combobox(fields, textvariable=printer, state='readonly', width=30)
        copies = tk.StringVar(value='1')
        ranges = tk.StringVar()
        fit = tk.BooleanVar(value=True)
        duplex = tk.BooleanVar(value=False)
        for row, (title, widget) in enumerate([('Yazıcı', combo), ('Kopya', ttk.Spinbox(fields, from_=1, to=99, textvariable=copies, width=8)), ('Sayfalar (boş = tümü)', ttk.Entry(fields, textvariable=ranges))]):
            ttk.Label(fields, text=title).grid(row=row, column=0, sticky='w', padx=8, pady=3)
            widget.grid(row=row, column=1, sticky='w', pady=3)
        ttk.Checkbutton(fields, text='Sayfaya sığdır (kapalı: gerçek boyut)', variable=fit).grid(row=3, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(fields, text='Çift taraflı yazdır (yazıcı destekliyorsa)', variable=duplex).grid(row=4, column=0, columnspan=2, sticky='w')
        def printers():
            try:
                result = komut(['lpstat', '-a'], timeout=10)
                names = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
                self.root.after(0, loaded, names)
            except Exception as error:
                self.root.after(0, loaded, [], str(error))
        def loaded(names, error=''):
            if not win.winfo_exists():
                return
            combo.configure(values=names)
            if names:
                printer.set(names[0])
            else:
                page_label.configure(text='Kullanılabilir yazıcı bulunamadı. ' + error[:160])
        def submit():
            if self.mesgul:
                return
            if paths != self.biriken:
                messagebox.showwarning('Belge değişti', 'Önizlemedeki sayfalar değişti. Yazdırma penceresini kapatıp yeniden açın.')
                return
            try:
                selected = sayfa_araligi(ranges.get(), len(paths))
                n = int(copies.get())
                if not printer.get() or not 1 <= n <= 99:
                    raise ValueError('Yazıcı ve geçerli kopya sayısı seçin.')
            except ValueError as error:
                messagebox.showerror('Yazdırma', str(error))
                return
            options = (printer.get(), n, fit.get(), duplex.get())
            self._mesgul_ayarla(True)
            threading.Thread(target=self._yazdir_worker, args=([paths[i] for i in selected], options), daemon=True).start()
            win.destroy()
        ttk.Button(win, text='Yazdır', command=submit).pack(pady=10)
        preview()
        threading.Thread(target=printers, daemon=True).start()

    def _yazdir_worker(self, paths, options):
        try:
            printer, copies, fit, duplex = options
            with tempfile.TemporaryDirectory(prefix='tmscanner-print-') as folder:
                pdf = os.path.join(folder, 'print.pdf')
                belge_kaydet(paths, pdf, islem=self.islem)
                result = komut(['lp', '-d', printer, '-n', str(copies), '-o', 'media=A4', '-o', 'fit-to-page' if fit else 'print-scaling=none', '-o', 'sides=two-sided-long-edge' if duplex else 'sides=one-sided', pdf], self.islem)
            self.root.after(0, self._islem_bitti, 'Yazdırma kuyruğuna gönderildi: ' + result.stdout.strip())
        except Exception as error:
            self.root.after(0, self._tara_hata, str(error))

    def _islem_bitti(self, message):
        self._mesgul_ayarla(False)
        self.durum.set(message)

    def _buro_arsiv(self):
        if self.mesgul:
            return
        current = getattr(self, '_office_window', None)
        if current and current.window.winfo_exists():
            current.window.lift()
            return
        from law_archive_ui import OfficeWindow
        try:
            self._office_window = OfficeWindow(self)
        except Exception as error:
            messagebox.showerror('Büro arşivi', str(error))

    def _bulut_worker(self, path, target, remote):
        try:
            komut(['rclone', 'copyto', os.path.abspath(path), target, '--immutable'], self.islem, timeout=3600)
            self.root.after(0, self._islem_bitti, 'Buluta yükleme tamamlandı: ' + remote)
        except Exception as error:
            self.root.after(0, self._tara_hata, str(error))

    def _arsiv_dialog(self):
        if self.mesgul:
            return
        archive = Arsiv(os.path.join(self.kayit_yolu.get(), 'arsiv.sqlite3'))
        win = tk.Toplevel(self.root)
        win.title('Belge arşivi')
        win.geometry('850x480')
        query = tk.StringVar()
        entry = ttk.Entry(win, textvariable=query)
        entry.pack(fill=tk.X, padx=12, pady=12)
        tree = ttk.Treeview(win, columns=('date', 'tags', 'file'), show='headings')
        for key, text in [('date', 'Tarih'), ('tags', 'Etiket'), ('file', 'Dosya')]:
            tree.heading(key, text=text)
        tree.pack(fill=tk.BOTH, expand=True, padx=12)
        paths = {}
        def search(*args):
            tree.delete(*tree.get_children())
            for path, date, tags, text in archive.ara(query.get()):
                item = tree.insert('', 'end', values=(date, tags, path))
                paths[item] = path
        def opened(event=None):
            selection = tree.selection()
            if selection and os.path.exists(paths[selection[0]]):
                subprocess.Popen(['xdg-open', paths[selection[0]]])
        query.trace_add('write', search)
        tree.bind('<Double-1>', opened)
        ttk.Button(win, text='Seçili belgeyi aç', command=opened).pack(pady=10)
        search()

    def _bulut_dialog(self):
        if self.mesgul:
            return
        win = tk.Toplevel(self.root)
        win.title('Google Drive / OneDrive / Dropbox')
        win.geometry('650x360')
        ttk.Label(win, text='Kaydedilmiş belgeyi buluta yükleyin. Önce hesabınızı bağlayın, sonra bağlantıyı seçin.', wraplength=600).pack(padx=15, pady=15)
        remote = tk.StringVar()
        destination = tk.StringVar(value='TMScanner')
        selected = tk.StringVar(value=self.son_dosyayi or '')
        combo = ttk.Combobox(win, textvariable=remote, state='readonly', width=40)
        combo.pack(pady=5)
        ttk.Label(win, text='Buluttaki hedef klasör').pack()
        ttk.Entry(win, textvariable=destination, width=50).pack(pady=5)
        ttk.Entry(win, textvariable=selected, width=65).pack(padx=15, pady=5)
        def choose():
            path = filedialog.askopenfilename(parent=win)
            if path:
                selected.set(path)
        ttk.Button(win, text='Dosya seç', command=choose).pack()
        status = ttk.Label(win, text='', wraplength=600)
        status.pack(pady=5)
        def refresh():
            try:
                result = komut(['rclone', 'listremotes'], timeout=10)
                names = result.stdout.splitlines()
                combo.configure(values=names)
                if names:
                    remote.set(names[0])
                status.configure(text='Hesap bağlı değilse Bağlantıları yönet ile ekleyin.' if not names else 'Bağlantılar hazır.')
            except Exception as error:
                status.configure(text=str(error))
        def configure():
            if not shutil.which('rclone'):
                status.configure(text='rclone kurulmalı: sudo apt install rclone')
                return
            subprocess.Popen(['x-terminal-emulator', '-e', 'rclone', 'config'])
            status.configure(text='Açılan bağlantı sihirbazında drive, onedrive veya dropbox seçip tarayıcıda giriş yapın. Sonra Yenile düğmesine basın.')
        def upload():
            if self.mesgul:
                return
            path, name, folder = selected.get(), remote.get(), destination.get().strip('/')
            if not os.path.isfile(path) or name not in combo['values'] or ':' in folder:
                status.configure(text='Geçerli dosya, bağlı hesap ve hedef klasör seçin.')
                return
            target = name + (folder + '/' if folder else '') + os.path.basename(path)
            self._mesgul_ayarla(True)
            self.durum.set('Buluta yükleniyor: ' + name)
            win.destroy()
            threading.Thread(target=self._bulut_worker, args=(path, target, name), daemon=True).start()
        buttons = ttk.Frame(win)
        buttons.pack(pady=10)
        for label, cmd in [('Bağlantıları yönet', configure), ('Yenile', refresh), ('Yükle', upload)]:
            ttk.Button(buttons, text=label, command=cmd).pack(side=tk.LEFT, padx=5)
        refresh()
