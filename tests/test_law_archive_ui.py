import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from PIL import Image
from tmscanner import TMScanner
from law_archive_ui import OfficeWindow


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI tests need DISPLAY / Xvfb')
class OfficeUITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.environment = patch.dict(os.environ, {'TMSCANNER_OFFICE_ARCHIVE': os.path.join(self.temp.name, 'office')})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.root = tk.Tk()
        self.addCleanup(self.shutdown)
        self.app = TMScanner(self.root)
        self.app.kayit_yolu.set(self.temp.name)
        self.app.biriken_klasor = tempfile.mkdtemp(prefix='_biriken_', dir=self.temp.name)
        path = os.path.join(self.app.biriken_klasor, 'scan.png')
        Image.new('RGB', (300, 400), 'white').save(path, dpi=(300, 300))
        self.app.biriken = [path]
        self.app._biriken_eklendi()
        self.app._buro_arsiv()
        self.office = self.app._office_window
        self.errors = []
        self.root.report_callback_exception = lambda *error: (self.errors.append(error), self.root.quit())
        self.root.update()

    def shutdown(self):
        for callback in self.root.tk.call('after', 'info'):
            self.root.after_cancel(callback)
        self.root.destroy()

    def wait(self):
        def check():
            if self.app.mesgul:
                self.root.after(20, check)
            else:
                self.root.quit()
        limit = self.root.after(10000, lambda: (self.errors.append('timeout'), self.root.quit()))
        self.root.after(20, check)
        self.root.mainloop()
        self.root.after_cancel(limit)
        self.assertFalse(self.errors)
        self.root.update()

    def make_matter(self):
        client = self.office.service.create_client('Örnek Müvekkil')
        matter = self.office.service.create_matter(client, 'B-2026-001', 'Örnek dosya', physical_location='Dolap A')
        self.office.refresh()
        return matter

    def test_create_client_and_matter_using_forms(self):
        self.office.client_form()
        win = next(w for w in self.office.window.winfo_children() if isinstance(w, tk.Toplevel))
        pane = win.winfo_children()[0]
        entry = pane.grid_slaves(row=0, column=1)[0]
        entry.insert(0, 'Örnek Müvekkil')
        next(w for w in pane.winfo_children() if w.winfo_class() == 'TButton').invoke()
        self.assertEqual(self.office.service.clients()[0]['name'], 'Örnek Müvekkil')
        self.office.matter_form()
        win = next(w for w in self.office.window.winfo_children() if isinstance(w, tk.Toplevel))
        pane = win.winfo_children()[0]
        pane.grid_slaves(row=1, column=1)[0].insert(0, 'B-001')
        pane.grid_slaves(row=2, column=1)[0].insert(0, 'Örnek dava')
        next(w for w in pane.winfo_children() if w.winfo_class() == 'TButton').invoke()
        self.assertEqual(len(self.office.service.matters()), 1)

    def test_scan_to_managed_archive_and_sources(self):
        self.make_matter()
        self.office.document_form(scan=True)
        win = next(w for w in self.office.window.winfo_children() if isinstance(w, tk.Toplevel))
        pane = win.winfo_children()[0]
        searchable = pane.grid_slaves(row=7, column=1)[0]
        searchable.set('Görüntü PDF')
        next(w for w in pane.winfo_children() if w.winfo_class() == 'TButton').invoke()
        self.wait()
        docs = self.office.service.documents()
        self.assertEqual(len(docs), 1)
        self.assertEqual(len(self.office.service.source_pages(docs[0]['id'])), 1)
        self.assertEqual(self.office.service.verify(), [])
        self.app._coklu_temizle()
        self.assertTrue(self.office.service.document_path(docs[0]['id'])[0].exists())
        self.assertEqual(self.office.service.verify(), [])

    def test_search_review_hide_and_view_copy(self):
        matter = self.make_matter()
        source = Path(self.temp.name) / 'document.txt'
        source.write_text('Türkçe öğrenci çağrı', encoding='utf-8')
        identity = self.office.service.add_document(matter, source, 'Belge', text=source.read_text())
        self.office.query.set('öğrenci')
        self.office.refresh()
        self.assertEqual(self.office.docs.get_children(), (identity,))
        self.office.docs.selection_set(identity)
        self.office.review()
        self.assertEqual(self.office.service.documents()[0]['status'], 'Kontrol edildi')
        self.office.docs.selection_set(identity)
        with patch('law_archive_ui.subprocess.Popen') as viewer:
            self.office.open_document()
            self.wait()
            opened = Path(viewer.call_args.args[0][1])
            self.assertTrue(opened.is_file())
            self.assertFalse(str(opened).startswith(str(self.office.service.blobs)))
        self.office.docs.selection_set(identity)
        self.office.hide_document()
        self.assertFalse(self.office.docs.get_children())
        self.office.show_hidden.set(True)
        self.office.refresh()
        self.assertEqual(self.office.docs.get_children(), (identity,))

    def test_archive_window_reused_and_imported_text_indexed(self):
        self.make_matter()
        self.app._buro_arsiv()
        self.assertIs(self.app._office_window, self.office)
        text = Path(self.temp.name) / 'text.txt'
        text.write_text('İstanbul örnek belge', encoding='utf-8')
        self.assertEqual(self.office.extract_text(text), 'İstanbul örnek belge')


if __name__ == '__main__':
    unittest.main()
