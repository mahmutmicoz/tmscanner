"""Desktop workflow for the single-office legal archive."""
from datetime import date
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import native_dialog as filedialog
from law_archive import LawArchive, DuplicateDocument
from document_tools import belge_kaydet, pdf_ice_aktar, komut
from ocr_engine import sayfalari_oku
from PIL import Image

TYPES = ('Vekâletname', 'Dilekçe', 'Karar', 'Tutanak', 'Tebligat', 'Sözleşme', 'Dekont', 'Kimlik', 'Diğer')


class OfficeWindow:
    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.settings = Path(os.path.expanduser('~/.config/tmscanner/office.json'))
        override = os.environ.get('TMSCANNER_OFFICE_ARCHIVE')
        self.persist_settings = not bool(override)
        archive_root = override or os.path.expanduser('~/Documents/TMScanner/BuroArsivi')
        if not override and self.settings.is_file():
            try:
                archive_root = json.loads(self.settings.read_text(encoding='utf-8'))['root']
            except (OSError, ValueError, KeyError):
                pass
        self.service = LawArchive(archive_root)
        self.window = tk.Toplevel(self.root)
        self.window.title('Hukuk Büro Arşivi')
        self.window.geometry('1120x760')
        self.window.minsize(900, 600)
        self.window.configure(bg='#eef2f6')
        style = ttk.Style(self.window)
        style.configure('Office.TFrame', background='#eef2f6')
        style.configure('Office.TLabel', background='#eef2f6', foreground='#172b4d')
        style.configure('Office.Treeview', background='white', fieldbackground='white', foreground='#172b4d', rowheight=28)
        style.configure('Office.Treeview.Heading', background='#e8eef7', foreground='#172b4d', font=('DejaVu Sans', 10, 'bold'))
        style.map('Office.Treeview', background=[('selected', '#dbeafe')], foreground=[('selected', '#172b4d')])
        header = tk.Frame(self.window, bg='#14243b', padx=16, pady=12)
        header.pack(fill=tk.X)
        tk.Label(header, text='Hukuk Büro Arşivi', bg='#14243b', fg='white', font=('DejaVu Sans', 17, 'bold')).pack(side=tk.LEFT)
        ttk.Button(header, text='Arşiv klasörü', command=self.change_root).pack(side=tk.RIGHT)
        self.location = self.label(self.window, text=str(self.service.root), foreground='#64748b')
        self.location.pack(fill=tk.X, padx=12)
        actions = self.frame(self.window, padding=12)
        actions.pack(fill=tk.X)
        for text, command in [('Yeni müvekkil', self.client_form), ('Yeni dosya', self.matter_form),
            ('Taramayı arşivle', lambda: self.document_form(scan=True)), ('Dosyadan belge ekle', self.document_form),
            ('Yedek al', self.backup), ('Yedeği geri yükle', self.restore)]:
            ttk.Button(actions, text=text, command=command).pack(side=tk.LEFT, padx=(0, 5))
        self.tabs = ttk.Notebook(self.window)
        self.tabs.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))
        self.docs_tab = self.frame(self.tabs)
        self.clients_tab = self.frame(self.tabs)
        self.matters_tab = self.frame(self.tabs)
        self.history_tab = self.frame(self.tabs)
        for tab, label in [(self.docs_tab, 'Belgeler'), (self.clients_tab, 'Müvekkiller'), (self.matters_tab, 'Büro dosyaları'), (self.history_tab, 'İşlem geçmişi')]:
            self.tabs.add(tab, text=label)
        filters = self.frame(self.docs_tab, padding=8)
        filters.pack(fill=tk.X)
        self.query = tk.StringVar()
        self.matter_filter = tk.StringVar(value='Tüm dosyalar')
        self.type_filter = tk.StringVar(value='Tümü')
        self.from_date, self.to_date = tk.StringVar(), tk.StringVar()
        self.show_hidden = tk.BooleanVar()
        ttk.Entry(filters, textvariable=self.query, width=30).grid(row=0, column=0, sticky='ew', padx=3)
        self.matter_combo = ttk.Combobox(filters, textvariable=self.matter_filter, state='readonly', width=28)
        self.matter_combo.grid(row=0, column=1, padx=3)
        ttk.Combobox(filters, textvariable=self.type_filter, values=('Tümü', *TYPES), state='readonly', width=16).grid(row=0, column=2, padx=3)
        ttk.Button(filters, text='Ara / Yenile', command=self.refresh).grid(row=0, column=3, padx=3)
        filters.grid_columnconfigure(0, weight=1)
        dates = self.frame(filters)
        dates.grid(row=1, column=0, columnspan=4, sticky='w', pady=8)
        self.label(dates, text='Belge tarihi (YYYY-AA-GG):').pack(side=tk.LEFT)
        ttk.Entry(dates, textvariable=self.from_date, width=12).pack(side=tk.LEFT, padx=4)
        self.label(dates, text='→').pack(side=tk.LEFT)
        ttk.Entry(dates, textvariable=self.to_date, width=12).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(dates, text='Kaldırılan kayıtları göster', variable=self.show_hidden, command=self.refresh).pack(side=tk.LEFT, padx=12)
        self.docs = self.tree(self.docs_tab, [('title', 'Belge'), ('client', 'Müvekkil'), ('matter', 'Dosya no'), ('kind', 'Tür'), ('date', 'Tarih'), ('status', 'Kontrol'), ('version', 'Sürüm')])
        self.docs.bind('<Double-1>', lambda e: self.open_document())
        self.docs.bind('<<TreeviewSelect>>', self.show_details)
        buttons = self.frame(self.docs_tab, padding=8)
        buttons.pack(fill=tk.X)
        for text, command in [('Belgeyi aç', self.open_document), ('Kontrol edildi', self.review),
            ('Sürümler', self.versions), ('Yeni sürüm ekle', self.new_revision), ('Listeden kaldır / geri getir', self.hide_document)]:
            ttk.Button(buttons, text=text, command=command).pack(side=tk.LEFT, padx=3)
        tools = self.frame(self.docs_tab, padding=(8, 0, 8, 5))
        tools.pack(fill=tk.X)
        ttk.Button(tools, text='Arşivlenen tarama sayfaları', command=self.original_pages).pack(side=tk.LEFT)
        ttk.Button(tools, text='OCR metnini göster', command=self.show_ocr).pack(side=tk.LEFT, padx=6)
        self.details = tk.Text(self.docs_tab, height=4, wrap='word', relief='flat', state='disabled')
        self.details.pack(fill=tk.X, padx=10, pady=(0, 8))
        self.clients_tree = self.tree(self.clients_tab, [('name', 'Müvekkil'), ('id', 'Kimlik / vergi / referans'), ('phone', 'Telefon'), ('email', 'E-posta')])
        self.clients_tree.bind('<Double-1>', self.client_details)
        ttk.Button(self.clients_tab, text='Seçili müvekkili düzenle', command=self.edit_client).pack(pady=8)
        self.matters_tree = self.tree(self.matters_tab, [('ref', 'Büro dosya no'), ('client', 'Müvekkil'), ('title', 'Konu'), ('authority', 'Mahkeme / kurum'), ('official', 'Esas / takip no'), ('location', 'Fiziksel yer'), ('borrower', 'Dosya kimde?')])
        matter_actions = self.frame(self.matters_tab, padding=10)
        matter_actions.pack(fill=tk.X)
        for text, command in [('Dosyaya ait belgeler', self.filter_matter), ('Dosyayı düzenle', self.edit_matter), ('Fiziksel dosyayı teslim et', self.loan), ('İade al', self.return_matter)]:
            ttk.Button(matter_actions, text=text, command=command).pack(side=tk.LEFT, padx=5)
        self.history_tree = self.tree(self.history_tab, [('time', 'Zaman'), ('actor', 'Kullanıcı'), ('action', 'İşlem'), ('object', 'Kayıt kimliği')])
        history_actions = self.frame(self.history_tab, padding=10)
        history_actions.pack(fill=tk.X)
        ttk.Button(history_actions, text='Arşiv bütünlüğünü kontrol et', command=self.verify).pack(side=tk.LEFT)
        ttk.Button(history_actions, text='Eski tarama kayıtlarını aktar', command=self.migrate_legacy).pack(side=tk.LEFT, padx=8)
        self.status = self.label(self.window, text='Tek bilgisayarda kullanım · İşlemler işletim sistemi kullanıcısı ile kaydedilir.', padding=10)
        self.status.pack(fill=tk.X)
        self.window.bind('<Return>', lambda e: self.refresh())
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self._opened = []
        self.refresh()

    def frame(self, parent, **kwargs):
        return ttk.Frame(parent, style='Office.TFrame', **kwargs)

    def label(self, parent, **kwargs):
        return ttk.Label(parent, style='Office.TLabel', **kwargs)

    def tree(self, parent, columns):
        frame = self.frame(parent)
        frame.pack(fill=tk.BOTH, expand=True)
        tree = ttk.Treeview(frame, columns=[key for key, _ in columns], show='headings', selectmode='browse', style='Office.Treeview')
        for key, title in columns:
            tree.heading(key, text=title)
            tree.column(key, width=125, minwidth=70)
        vertical = ttk.Scrollbar(frame, orient='vertical', command=tree.yview)
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        tree.grid(row=0, column=0, sticky='nsew')
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        return tree

    def close(self):
        if self.app.mesgul:
            self.status.configure(text='İşlem sürüyor. Tamamlandıktan sonra pencereyi kapatın.')
            return
        self.window.destroy()

    def use_archive(self, service):
        self.service = service
        self.location.configure(text=str(service.root))
        if self.persist_settings:
            self.settings.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            temporary = self.settings.with_suffix('.tmp')
            temporary.write_text(json.dumps({'root': str(service.root)}), encoding='utf-8')
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.settings)
        self.refresh()

    def busy(self):
        return self.app.mesgul

    def task(self, work, message='İşlem tamamlandı.'):
        if self.busy():
            return
        self.app._mesgul_ayarla(True)
        self.status.configure(text='İşlem sürüyor…')
        def run():
            try:
                result = work()
                self.root.after(0, done, result)
            except Exception as error:
                self.root.after(0, failed, str(error))
        def done(result=None):
            self.app._mesgul_ayarla(False)
            if self.window.winfo_exists():
                self.status.configure(text=result if isinstance(result, str) else message)
                self.refresh()
        def failed(error):
            self.app._mesgul_ayarla(False)
            if self.window.winfo_exists():
                self.status.configure(text=error)
                messagebox.showerror('Büro arşivi', error, parent=self.window)
        threading.Thread(target=run, daemon=True).start()

    def refresh(self):
        from law_archive import valid_date
        try:
            valid_date(self.from_date.get())
            valid_date(self.to_date.get())
            matters = self.service.matters()
            self.matter_names = {m['reference'] + ' · ' + m['client_name']: m['id'] for m in matters}
            self.matter_combo.configure(values=('Tüm dosyalar', *self.matter_names))
            if self.matter_filter.get() not in self.matter_names:
                self.matter_filter.set('Tüm dosyalar')
            records = self.service.documents(self.query.get(), self.matter_names.get(self.matter_filter.get()),
                '' if self.type_filter.get() == 'Tümü' else self.type_filter.get(), self.from_date.get(), self.to_date.get(), self.show_hidden.get())
        except Exception as error:
            messagebox.showerror('Arşiv arama', str(error), parent=self.window)
            return
        for tree in (self.docs, self.clients_tree, self.matters_tree, self.history_tree):
            tree.delete(*tree.get_children())
        self.records = {r['id']: r for r in records}
        for r in records:
            self.docs.insert('', 'end', iid=r['id'], values=(r['title'], r['client_name'], r['reference'], r['kind'], r['document_date'], 'Listeden kaldırıldı' if r['archived'] else r['status'], r['revision']))
        self.client_records = {r['id']: r for r in self.service.clients(self.query.get())}
        for r in self.client_records.values():
            self.clients_tree.insert('', 'end', iid=r['id'], values=(r['name'], r['identity_no'], r['phone'], r['email']))
        for m in matters:
            self.matters_tree.insert('', 'end', iid=m['id'], values=(m['reference'], m['client_name'], m['title'], m['authority'], m['official_no'], m['physical_location'], m['borrower'] or 'Arşivde'))
        for row in self.service.history()[:500]:
            self.history_tree.insert('', 'end', values=(row['time'], row['actor'], row['action'], row['object_id']))
        self.details.configure(state='normal')
        self.details.delete('1.0', 'end')
        self.details.configure(state='disabled')

    def form(self, title, fields, submit):
        if self.busy():
            return
        win = tk.Toplevel(self.window)
        win.title(title)
        pane = self.frame(win, padding=18)
        pane.pack(fill=tk.BOTH, expand=True)
        variables = {}
        for i, (key, label, default, choices) in enumerate(fields):
            self.label(pane, text=label).grid(row=i, column=0, sticky='w', padx=(0, 12), pady=6)
            variable = tk.StringVar(value=default)
            variables[key] = variable
            widget = ttk.Combobox(pane, textvariable=variable, values=choices, width=44, state='readonly') if choices else ttk.Entry(pane, textvariable=variable, width=47)
            widget.grid(row=i, column=1, sticky='ew', pady=6)
        def save():
            if self.busy():
                return
            try:
                submit({key: variable.get() for key, variable in variables.items()})
            except Exception as error:
                messagebox.showerror(title, str(error), parent=win)
                return
            win.destroy()
            self.refresh()
        ttk.Button(pane, text='Kaydet', command=save).grid(row=len(fields), column=1, sticky='e', pady=14)
        return win

    def client_form(self):
        self.form('Yeni müvekkil', [(k, label, '', None) for k, label in [('name', 'Ad / unvan *'), ('identity_no', 'Kimlik / vergi / referans no'), ('phone', 'Telefon'), ('email', 'E-posta'), ('address', 'Adres'), ('notes', 'Not')]], lambda values: self.service.create_client(**values))

    def matter_form(self):
        clients = self.service.clients()
        if not clients:
            messagebox.showinfo('Yeni dosya', 'Önce bir müvekkil kaydı oluşturun.', parent=self.window)
            return
        options = {c['name'] + ' · ' + (c['identity_no'] or c['id'][:8]): c['id'] for c in clients}
        fields = [('client', 'Müvekkil *', next(iter(options)), list(options))] + [(k, label, '', None) for k, label in [('reference', 'Büro dosya numarası *'), ('title', 'Dosya konusu *'), ('kind', 'Dosya türü'), ('authority', 'Mahkeme / kurum'), ('official_no', 'Esas / takip numarası'), ('opponent', 'Karşı taraf'), ('physical_location', 'Dolap / raf / kutu'), ('notes', 'Not')]]
        def save(values):
            values['client_id'] = options[values.pop('client')]
            self.service.create_matter(**values)
        self.form('Yeni büro dosyası', fields, save)

    def edit_client(self):
        selection = self.clients_tree.selection()
        if not selection:
            return
        identity = selection[0]
        row = self.client_records[identity]
        fields = [(key, label, row[key], None) for key, label in [('name', 'Ad / unvan *'), ('identity_no', 'Kimlik / vergi / ref.'), ('phone', 'Telefon'), ('email', 'E-posta'), ('address', 'Adres'), ('notes', 'Not')]]
        self.form('Müvekkili düzenle', fields, lambda values: self.service.update_client(identity, **values))

    def edit_matter(self):
        selection = self.matters_tree.selection()
        if not selection:
            return
        identity = selection[0]
        row = next(m for m in self.service.matters() if m['id'] == identity)
        fields = [(key, label, row[key], None) for key, label in [('reference', 'Büro dosya no *'), ('title', 'Konu *'), ('kind', 'Tür'), ('authority', 'Mahkeme / kurum'), ('official_no', 'Esas / takip no'), ('opponent', 'Karşı taraf'), ('physical_location', 'Dolap / raf / kutu'), ('notes', 'Not')]]
        fields.append(('status', 'Durum', row['status'], ('Açık', 'Kapalı')))
        self.form('Büro dosyasını düzenle', fields, lambda values: self.service.update_matter(identity, **values))

    def extract_text(self, path):
        suffix = Path(path).suffix.lower()
        if suffix == '.txt':
            return Path(path).read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory(prefix='office-ocr-') as folder:
            if suffix == '.pdf':
                text = komut(['pdftotext', os.path.abspath(path), '-'], self.app.islem).stdout.strip()
                if text:
                    return text
                pages = pdf_ice_aktar(path, folder, 300, self.app.islem)
            elif suffix in ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp'):
                pages = []
                with Image.open(path) as source:
                    for index in range(getattr(source, 'n_frames', 1)):
                        self.app.islem.kontrol()
                        source.seek(index)
                        target = os.path.join(folder, f'page{index}.png')
                        source.convert('RGB').save(target, dpi=source.info.get('dpi', (300, 300)))
                        pages.append(target)
            else:
                return ''
            return '\n\n'.join(sayfalari_oku(pages, job=self.app.islem))

    def document_form(self, scan=False):
        if self.busy():
            return
        matters = self.service.matters()
        if not matters:
            messagebox.showinfo('Belge ekle', 'Önce müvekkil ve büro dosyası oluşturun.', parent=self.window)
            return
        if scan and not self.app.biriken:
            messagebox.showinfo('Taramayı arşivle', 'Önce tarama yapın veya önizlemeye dosya ekleyin.', parent=self.window)
            return
        sources = [] if scan else list(filedialog.askopenfilenames(parent=self.window, title='Arşivlenecek orijinal belgeleri seçin'))
        if not scan and not sources:
            return
        options = {m['reference'] + ' · ' + m['client_name']: m['id'] for m in matters}
        paths = list(self.app.biriken)
        text = '\n\n'.join(self.app.ocr_sonuclari.get(p, '') for p in paths)
        fields = [('matter', 'Büro dosyası *', next(iter(options)), list(options)),
            ('title', 'Belge başlığı *', 'Taranan belge' if scan else Path(sources[0]).stem, None),
            ('kind', 'Belge türü', 'Diğer', TYPES), ('document_date', 'Belge tarihi (YYYY-AA-GG)', date.today().isoformat(), None),
            ('tags', 'Etiketler', '', None), ('notes', 'Not', '', None),
            ('reviewed', 'Görüntü ve OCR kontrolü', 'Kontrol bekliyor', ('Kontrol bekliyor', 'Kontrol edildi'))]
        if scan:
            fields.append(('searchable', 'PDF metin katmanı', 'Türkçe aranabilir PDF', ('Türkçe aranabilir PDF', 'Görüntü PDF')))
        else:
            fields.append(('extract', 'İçerikten arama', 'Türkçe metin çıkar', ('Türkçe metin çıkar', 'Yalnız orijinali sakla')))
        def save(values):
            if not values['title'].strip():
                raise ValueError('Belge başlığı zorunlu.')
            from law_archive import valid_date
            valid_date(values['document_date'])
            values['matter_id'] = options[values.pop('matter')]
            values['reviewed'] = values['reviewed'] == 'Kontrol edildi'
            searchable = values.pop('searchable', '') == 'Türkçe aranabilir PDF'
            extract = values.pop('extract', '') == 'Türkçe metin çıkar'
            dpi = int(self.app.cozunurluk.get())
            if scan and paths != self.app.biriken:
                raise ValueError('Önizleme sayfaları değişti. Belge ekleme penceresini yeniden açın.')
            def work():
                if scan:
                    with tempfile.TemporaryDirectory(prefix='office-scan-') as temporary:
                        path = Path(temporary) / 'tarama.pdf'
                        belge_kaydet(paths, str(path), dpi, searchable=searchable, islem=self.app.islem)
                        self.service.add_document(source=path, text=text, job=self.app.islem, originals=paths, **values)
                else:
                    count = duplicate = 0
                    for source in sources:
                        self.app.islem.kontrol()
                        item = dict(values)
                        if len(sources) > 1:
                            item['title'] = Path(source).stem
                        try:
                            extracted = self.extract_text(source) if extract else ''
                            self.service.add_document(source=source, text=extracted, job=self.app.islem, **item)
                            count += 1
                        except DuplicateDocument:
                            duplicate += 1
                    return f'{count} belge arşive alındı; {duplicate} mükerrer içerik zaten kayıtlı.'
            self.task(work, 'Belge arşive alındı; orijinal içerik kontrollü depoda saklanıyor.')
        self.form('Taramayı arşivle' if scan else 'Belgeyi arşivle', fields, save)

    def selected_document(self):
        selection = self.docs.selection()
        return self.records.get(selection[0]) if selection else None

    def show_details(self, event=None):
        row = self.selected_document()
        self.details.configure(state='normal')
        self.details.delete('1.0', 'end')
        if row:
            self.details.insert('1.0', f"{row['client_name']} · {row['reference']} · {row['title']}\nMahkeme/kurum: {row['authority']} · Esas/takip: {row['official_no']}\nFiziksel konum: {row['physical_location']} · Etiketler: {row['tags']}\nBelge tarihi: {row['document_date']} · {row['status']} · Sürüm {row['revision']}\nNot: {row['notes']}")
        self.details.configure(state='disabled')

    def open_document(self, revision=None, document_id=None):
        row = self.records.get(document_id) if document_id else self.selected_document()
        if not row or self.busy():
            return
        def work():
            # External viewers receive a disposable copy, never the managed original.
            temporary = tempfile.mkdtemp(prefix='office-view-')
            path = self.service.checkout(row['id'], temporary, revision)
            self._opened.append(temporary)
            if not hasattr(self.app, '_office_copies'):
                self.app._office_copies = []
            self.app._office_copies.append(temporary)
            subprocess.Popen(['xdg-open', str(path)])
        self.task(work, 'Belge görüntüleme kopyası açıldı.')

    def review(self):
        row = self.selected_document()
        if row and not self.busy():
            self.service.mark_reviewed(row['id'])
            self.refresh()

    def show_ocr(self):
        from tkinter import scrolledtext
        row = self.selected_document()
        if not row:
            return
        win = tk.Toplevel(self.window)
        win.title('Arşiv belgesi · OCR metni')
        win.geometry('700x500')
        text = scrolledtext.ScrolledText(win, wrap='word', padx=12, pady=12)
        text.pack(fill=tk.BOTH, expand=True)
        text.insert('1.0', row['ocr_text'] or 'Bu belge için OCR metni kaydedilmemiş.')
        text.configure(state='disabled', exportselection=False)
        text.bind('<Button-1>', lambda e: text.focus_set())
        def copy(event=None):
            value = text.get('sel.first', 'sel.last') if text.tag_ranges('sel') else row['ocr_text']
            if value:
                self.root.clipboard_clear()
                self.root.clipboard_append(value)
            return 'break'
        text.bind('<Control-c>', copy)
        text.bind('<Control-a>', lambda e: (text.tag_add('sel', '1.0', 'end-1c'), 'break')[-1])
        ttk.Button(win, text='Metni kopyala', command=copy).pack(pady=8)

    def original_pages(self):
        row = self.selected_document()
        if not row or self.busy():
            return
        pages = self.service.source_pages(row['id'])
        if not pages:
            messagebox.showinfo('Tarama sayfaları', 'Bu kayıt bir dosyadan eklenmiş. Orijinal dosya Belgeyi aç düğmesiyle görüntülenebilir.', parent=self.window)
            return
        win = tk.Toplevel(self.window)
        win.title('Arşivlenen tarama sayfaları')
        tree = self.tree(win, [('page', 'Sayfa'), ('name', 'Orijinal görüntü'), ('size', 'Bayt')])
        for i, page in enumerate(pages):
            tree.insert('', 'end', iid=str(i), values=(page['position'], page['original_name'], page['size']))
        def open_page():
            selection = tree.selection()
            if not selection:
                return
            page = pages[int(selection[0])]
            def work():
                folder = tempfile.mkdtemp(prefix='office-original-view-')
                path = self.service.checkout_source(row['id'], page['position'], folder, page['revision'])
                if not hasattr(self.app, '_office_copies'):
                    self.app._office_copies = []
                self.app._office_copies.append(folder)
                subprocess.Popen(['xdg-open', str(path)])
            self.task(work, 'Arşivlenen sayfanın görüntüleme kopyası açıldı.')
        ttk.Button(win, text='Seçili sayfayı aç', command=open_page).pack(pady=10)

    def hide_document(self):
        row = self.selected_document()
        if row and not self.busy():
            self.service.archive_document(row['id'], not row['archived'])
            self.refresh()
            self.status.configure(text='Kayıt görünürlüğü değişti. Belgenin bütün sürümleri depoda korunuyor.')

    def versions(self):
        row = self.selected_document()
        if not row:
            return
        revisions = self.service.revisions(row['id'])
        win = tk.Toplevel(self.window)
        win.title('Belge sürümleri')
        tree = self.tree(win, [('number', 'Sürüm'), ('date', 'Zaman'), ('name', 'Orijinal dosya'), ('size', 'Bayt')])
        for r in revisions:
            tree.insert('', 'end', iid=str(r['number']), values=(r['number'], r['created'], r['original_name'], r['size']))
        def open_version():
            selection = tree.selection()
            if selection:
                self.open_document(int(selection[0]), row['id'])
        ttk.Button(win, text='Seçili sürümü aç', command=open_version).pack(pady=10)

    def new_revision(self):
        row = self.selected_document()
        if not row or self.busy():
            return
        source = filedialog.askopenfilename(parent=self.window, title='Yeni sürümün dosyasını seçin')
        if source:
            self.task(lambda: self.service.new_revision(row['id'], source, job=self.app.islem), 'Yeni sürüm eklendi; önceki sürüm korunuyor.')

    def client_details(self, event=None):
        selection = self.clients_tree.selection()
        if selection:
            r = self.client_records[selection[0]]
            messagebox.showinfo('Müvekkil kartı', f"{r['name']}\nKimlik/ref.: {r['identity_no']}\nTelefon: {r['phone']}\nE-posta: {r['email']}\nAdres: {r['address']}\nNot: {r['notes']}", parent=self.window)

    def filter_matter(self):
        selection = self.matters_tree.selection()
        if selection:
            selected = next((name for name, identity in self.matter_names.items() if identity == selection[0]), None)
            if selected:
                self.matter_filter.set(selected)
                self.tabs.select(self.docs_tab)
                self.refresh()

    def loan(self):
        selection = self.matters_tree.selection()
        if not selection or self.busy():
            return
        matter_id = selection[0]
        self.form('Fiziksel dosya teslimi', [('borrower', 'Teslim alan *', '', None), ('due_date', 'Beklenen iade (YYYY-AA-GG)', '', None)], lambda values: self.service.loan(matter_id, **values))

    def return_matter(self):
        selection = self.matters_tree.selection()
        if selection and not self.busy():
            try:
                self.service.return_matter(selection[0])
                self.refresh()
            except Exception as error:
                messagebox.showerror('Dosya iadesi', str(error), parent=self.window)

    def backup(self):
        if self.busy():
            return
        target = filedialog.asksaveasfilename(parent=self.window, title='Büro arşivi yedeği', defaultextension='.zip', initialfile='buro-arsivi-' + date.today().isoformat() + '.zip', filetypes=[('Arşiv yedeği', '*.zip')])
        if target:
            self.task(lambda: self.service.backup(target, self.app.islem), 'Belgeler ve kayıtlar birlikte yedeklendi.')

    def restore(self):
        if self.busy():
            return
        source = filedialog.askopenfilename(parent=self.window, title='Yedek ZIP dosyası', filetypes=[('Arşiv yedeği', '*.zip')])
        if not source:
            return
        parent = filedialog.askdirectory(parent=self.window, title='Geri yükleme için boş klasör seçin')
        if not parent:
            return
        def work():
            restored = LawArchive.restore(source, parent, self.app.islem)
            self.root.after(0, self.use_archive, restored)
        self.task(work, 'Yedek doğrulandı ve ayrı klasöre geri yüklendi.')

    def verify(self):
        def work():
            errors = self.service.verify()
            if errors:
                raise ValueError('\n'.join(errors[:10]))
        self.task(work, 'Belge dosyaları ve işlem kaydı zinciri doğrulandı.')

    def change_root(self):
        if self.busy():
            return
        folder = filedialog.askdirectory(parent=self.window, title='Büro arşivi klasörü seçin')
        if folder:
            try:
                self.use_archive(LawArchive(folder))
            except Exception as error:
                messagebox.showerror('Arşiv klasörü', str(error), parent=self.window)

    def migrate_legacy(self):
        if self.busy():
            return
        selection = self.matters_tree.selection()
        if not selection:
            messagebox.showinfo('Aktarım', 'Büro dosyaları sekmesinden belgelerin bağlanacağı dosyayı seçin.', parent=self.window)
            return
        legacy = Path(self.app.kayit_yolu.get()) / 'arsiv.sqlite3'
        if not legacy.is_file():
            messagebox.showinfo('Aktarım', 'Eski tarama arşivi bulunamadı.', parent=self.window)
            return
        matter_id = selection[0]
        def work():
            with sqlite3.connect(legacy) as db:
                rows = db.execute('SELECT path,tags,text FROM documents').fetchall()
            imported = missing = duplicate = 0
            for path, tags, text in rows:
                self.app.islem.kontrol()
                if not os.path.isfile(path):
                    missing += 1
                    continue
                try:
                    self.service.add_document(matter_id, path, Path(path).stem, tags=tags, text=text)
                    imported += 1
                except DuplicateDocument:
                    duplicate += 1
            self.root.after(0, messagebox.showinfo, 'Aktarım sonucu', f'{imported} belge aktarıldı. {duplicate} mükerrer, {missing} kaynak dosya bulunamadı.')
        self.task(work, 'Eski kayıt aktarımı tamamlandı; eski arşiv değiştirilmedi.')
