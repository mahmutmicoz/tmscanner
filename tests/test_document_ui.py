import os
from pathlib import Path
import subprocess
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from PIL import Image
from tmscanner import TMScanner
from document_tools import belge_kaydet


@unittest.skipUnless(os.environ.get('DISPLAY'), 'GUI tests require Xvfb / DISPLAY')
class DocumentUITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = tk.Tk()
        self.addCleanup(self.shutdown)
        self.app = TMScanner(self.root)
        self.app.kayit_yolu.set(self.temp.name)
        self.folder = tempfile.mkdtemp(prefix='_biriken_', dir=self.temp.name)
        self.app.biriken_klasor = self.folder
        self.paths = []
        for i, color in enumerate(('white', 'skyblue', 'lightgreen')):
            path = os.path.join(self.folder, f'page{i}.png')
            Image.new('RGB', (500, 700), color).save(path, dpi=(300, 300))
            self.paths.append(path)
        self.app.biriken = list(self.paths)
        self.app._biriken_eklendi()
        self.app.sekmeler.select(0)
        self.errors = []
        self.root.report_callback_exception = lambda *args: (self.errors.append(args), self.root.quit())
        self.root.update()

    def shutdown(self):
        for callback in self.root.tk.call('after', 'info'):
            self.root.after_cancel(callback)
        if self.app._preview_image:
            self.app._preview_image.close()
        self.root.destroy()

    def wait(self):
        def check():
            if self.app.mesgul:
                self.root.after(25, check)
            else:
                self.root.quit()
        timer = self.root.after(8000, lambda: (self.errors.append('timeout'), self.root.quit()))
        self.root.after(25, check)
        self.root.mainloop()
        self.root.after_cancel(timer)
        self.assertFalse(self.errors)
        self.root.update()

    def test_wheel_zoom_pan_and_fit(self):
        old = self.app._page_scale
        self.app.canvas.event_generate('<Button-4>', x=120, y=100)
        self.root.update()
        self.assertGreater(self.app._page_scale, old)
        self.app.canvas.event_generate('<Button-5>', x=120, y=100)
        self.root.update()
        self.assertAlmostEqual(self.app.zoom, 1)
        for _ in range(8):
            self.app._zoom_degistir(1.2)
        self.app._kaydir('y', 'moveto', .4)
        self.assertGreater(self.app.canvas.yview()[0], 0)
        # Rendering stays viewport-sized, not a huge image allocation.
        self.assertLessEqual(self.app._tk_img.width(), self.app.canvas.winfo_width() + 1)
        self.app._zoom_sifirla()
        self.assertEqual(self.app.zoom, 1)

    def test_rotate_undo_redo_keeps_original(self):
        original = self.app.biriken[self.app.aktif_sayfa]
        self.app._duzenle('sag')
        self.wait()
        edited = self.app.biriken[self.app.aktif_sayfa]
        with Image.open(edited) as image:
            self.assertEqual(image.size, (700, 500))
        with Image.open(original) as image:
            self.assertEqual(image.size, (500, 700))
        self.app._geri_al()
        self.assertEqual(self.app.biriken[self.app.aktif_sayfa], original)
        self.app._yinele()
        self.assertEqual(self.app.biriken[self.app.aktif_sayfa], edited)

    def test_delete_reorder_and_undo(self):
        self.app.aktif_sayfa = 0
        self.app._sayfa_tasi(1)
        self.assertEqual(self.app.biriken[:2], [self.paths[1], self.paths[0]])
        self.app._sayfa_sil()
        self.assertEqual(len(self.app.biriken), 2)
        self.app._geri_al()
        self.assertEqual(len(self.app.biriken), 3)
        self.assertTrue(all(os.path.exists(p) for p in self.paths))

    def test_pdf_import_and_selected_page_export(self):
        pdf = os.path.join(self.temp.name, 'input.pdf')
        belge_kaydet(self.paths[:2], pdf)
        with patch('tmscanner.filedialog.askopenfilenames', return_value=(pdf,)):
            self.app._dosya_ekle()
        self.wait()
        self.assertEqual(len(self.app.biriken), 5)
        self.app.cikti_sayfalari.set('2,4')
        target = os.path.join(self.temp.name, 'selected.pdf')
        with patch('tmscanner.filedialog.asksaveasfilename', return_value=target):
            self.app._coklu_bitir()
        self.wait()
        info = subprocess.run(['pdfinfo', target], capture_output=True, text=True, check=True).stdout
        self.assertRegex(info, r'Pages:\s+2')
        self.assertEqual(len(self.app.biriken), 5)

    def test_drag_and_drop_imports_supported_files(self):
        tif = os.path.join(self.temp.name, 'uyap belge.tif')
        Image.new('RGB', (500, 700), 'white').save(tif, dpi=(1, 1))
        txt = os.path.join(self.temp.name, 'not.txt')
        Path(txt).write_text('x')
        self.app._surukle_birak([tif, txt])
        self.wait()
        self.assertEqual(len(self.app.biriken), 4)

    def test_drag_and_drop_rejects_unsupported_files(self):
        txt = os.path.join(self.temp.name, 'not.txt')
        Path(txt).write_text('x')
        with patch('tmscanner.messagebox.showwarning') as warning:
            self.app._surukle_birak([txt])
        warning.assert_called_once()
        self.assertEqual(len(self.app.biriken), 3)

    def test_drop_data_paths_are_parsed(self):
        import surukle_birak
        data = '{/home/u/İndirilenler/a b.tif} file:///home/u/%C4%B0ndirilenler/c%20d.pdf'
        self.assertEqual(surukle_birak.yollari_coz(self.root, data),
                         ['/home/u/İndirilenler/a b.tif', '/home/u/İndirilenler/c d.pdf'])

    def test_crop_selection_applies_only_working_copy(self):
        old = self.app.biriken[self.app.aktif_sayfa]
        self.app._crop_box = (20, 30, 300, 400)
        self.app._kirp_uygula()
        self.wait()
        with Image.open(self.app.biriken[self.app.aktif_sayfa]) as image:
            self.assertEqual(image.size, (280, 370))
        self.assertTrue(os.path.isfile(old))

    def test_print_uses_selected_printer_and_scaling_without_real_job(self):
        self.app._mesgul_ayarla(True)
        with patch('document_ui.komut', return_value=subprocess.CompletedProcess([], 0, 'request id test-1', '')) as command:
            import threading
            threading.Thread(target=self.app._yazdir_worker, args=(self.paths[:1], ('TestPrinter', 2, True, False)), daemon=True).start()
            self.wait()
            args = command.call_args.args[0]
            self.assertEqual(args[:5], ['lp', '-d', 'TestPrinter', '-n', '2'])
            self.assertIn('fit-to-page', args)
            self.assertIn('sides=one-sided', args)

    def test_minimum_window_controls_and_language_changes(self):
        for size in ('860x600', '1120x760'):
            self.root.geometry(size)
            self.root.update()
            for key in ('btn_tara', 'btn_dosya_ekle', 'btn_bitir', 'btn_ocr', 'lbl_durum', 'btn_iptal'):
                w = self.app._widgets[key]
                self.assertTrue(w.winfo_ismapped(), (size, key))
                self.assertLessEqual(w.winfo_rooty() + w.winfo_height(), self.root.winfo_rooty() + self.root.winfo_height(), (size, key))
                self.assertLessEqual(w.winfo_rootx() + w.winfo_width(), self.root.winfo_rootx() + self.root.winfo_width(), (size, key))
        for language in ('English', 'Deutsch', 'Français', 'Español', 'Türkçe'):
            self.app.aktif_dil.set(language)
            self.root.update()
        self.assertFalse(self.errors)

    def test_cloud_dialog_lists_all_three_providers(self):
        with patch('document_ui.komut', return_value=subprocess.CompletedProcess([], 0, 'drive:\nonedrive:\ndropbox:\n', '')) as command:
            self.app._bulut_dialog()
            self.root.update()
            self.assertEqual(command.call_args.args[0], ['rclone', 'listremotes'])
            window = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
            combo = next(w for w in window.winfo_children() if w.winfo_class() == 'TCombobox')
            self.assertEqual(tuple(combo['values']), ('drive:', 'onedrive:', 'dropbox:'))
            window.destroy()

    def test_all_cloud_uploads_construct_safe_commands(self):
        import threading
        for remote in ('drive:', 'onedrive:', 'dropbox:'):
            with self.subTest(remote=remote), patch('document_ui.komut', return_value=subprocess.CompletedProcess([], 0, '', '')) as command:
                self.app._mesgul_ayarla(True)
                target = remote + 'TMScanner/page.png'
                threading.Thread(target=self.app._bulut_worker, args=(self.paths[0], target, remote), daemon=True).start()
                self.wait()
                self.assertEqual(command.call_args.args[0], ['rclone', 'copyto', os.path.abspath(self.paths[0]), target, '--immutable'])

    def test_session_restores_page_order_and_ocr(self):
        self.app.biriken = [self.paths[2], self.paths[0]]
        self.app.ocr_sonuclari = {self.paths[2]: 'Çağrı öğrenci'}
        self.app._oturum_yaz()
        self.app.biriken = []
        self.app.ocr_sonuclari = {}
        with patch('document_ui.messagebox.askyesno', return_value=True):
            self.app._oturum_kurtar()
        self.assertEqual(self.app.biriken, [self.paths[2], self.paths[0]])
        self.assertEqual(self.app.ocr_sonuclari[self.paths[2]], 'Çağrı öğrenci')

    def prepare_text(self):
        self.app.ocr_sonuclari = {self.paths[0]: 'İstanbul, Iğdır, Şırnak; öğrenci çağrı.', self.paths[1]: 'İkinci belge.'}
        self.app._metin_guncelle()
        self.app.sekmeler.select(1)
        self.root.update()
        self.root.focus_force()
        self.app.metin_alani.event_generate('<Button-1>', x=20, y=20)
        self.root.update()

    def test_ocr_ctrl_c_copies_selected_turkish_text(self):
        self.prepare_text()
        widget = self.app.metin_alani
        widget.tag_add(tk.SEL, '2.0', '2.end')
        widget.event_generate('<Control-c>')
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), self.app.ocr_sonuclari[self.paths[0]])
        self.assertEqual(str(widget['state']), 'disabled')

    def test_ocr_ctrl_a_then_c_and_copy_button(self):
        self.prepare_text()
        widget = self.app.metin_alani
        widget.event_generate('<Control-a>')
        widget.event_generate('<Control-c>')
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), widget.get('1.0', 'end-1c'))
        self.app._widgets['btn_metin_kopyala'].invoke()
        self.assertEqual(self.root.clipboard_get(), 'İstanbul, Iğdır, Şırnak; öğrenci çağrı.\n\nİkinci belge.')

    def test_ocr_right_click_menu_and_read_only_text(self):
        self.prepare_text()
        widget = self.app.metin_alani
        original = widget.get('1.0', 'end-1c')
        widget.tag_add(tk.SEL, '2.0', '2.end')
        widget.event_generate('<Button-3>', x=20, y=30)
        self.root.update()
        self.assertEqual(str(self.app.metin_menu.entrycget(0, 'state')), 'normal')
        self.app.metin_menu.invoke(0)
        self.app.metin_menu.unpost()
        self.assertEqual(self.root.clipboard_get(), self.app.ocr_sonuclari[self.paths[0]])
        widget.event_generate('<KeyPress-x>')
        self.root.update()
        self.assertEqual(widget.get('1.0', 'end-1c'), original)

    def test_preview_height_focus_mode_and_fit_on_resize(self):
        self.root.geometry('1120x760')
        self.root.update()
        self.app._zoom_sifirla()
        original = self.app.canvas.winfo_width(), self.app.canvas.winfo_height()
        self.assertGreater(original[1], 380)
        ox, oy = self.app._page_origin
        image = self.app._preview_image
        self.assertLessEqual(oy + image.height * self.app._page_scale, original[1])
        self.app._odak_degistir()
        self.root.update()
        self.assertGreater(self.app.canvas.winfo_width(), original[0])
        self.assertGreater(self.app.canvas.winfo_height(), original[1])
        self.assertFalse(self.app.settings_panel.winfo_ismapped())
        self.app._odak_cik()
        self.root.update()
        self.assertTrue(self.app.settings_panel.winfo_ismapped())
        self.assertTrue(self.app.thumbnail_panel.winfo_ismapped())

    def test_vertical_thumbnail_drag_reorders_pages(self):
        from types import SimpleNamespace
        self.app._thumb_bas(SimpleNamespace(y=20))
        self.app._thumb_birak(SimpleNamespace(y=195))
        self.assertEqual(self.app.biriken, [self.paths[1], self.paths[2], self.paths[0]])
        self.app._geri_al()
        self.assertEqual(self.app.biriken, self.paths)

    def test_ocr_review_highlights_do_not_change_copied_text(self):
        path = self.paths[0]
        self.app.ocr_sonuclari[path] = 'Çağrı öğrenci 12345678901'
        self.app.ocr_raporlari[path] = {'metin': self.app.ocr_sonuclari[path], 'dusuk_guven': [(6, 13)], 'numaralar': [(14, 25)]}
        self.app._metin_guncelle()
        self.assertTrue(self.app.metin_alani.tag_ranges('ocr_dusuk'))
        self.assertTrue(self.app.metin_alani.tag_ranges('ocr_numara'))
        self.app._metin_kopyala()
        self.assertEqual(self.root.clipboard_get(), self.app.ocr_sonuclari[path])

    def test_remove_preview_page_excludes_it_from_text_and_pdf(self):
        self.app.ocr_sonuclari = dict(zip(self.paths, ('İlk sayfa', 'ÇIKARILAN SAYFA', 'Son sayfa')))
        self.app.aktif_sayfa = 1
        self.app.cikti_sayfalari.set('1-3')
        self.app._widgets['btn_sayfa_sil'].invoke()
        self.assertEqual(self.app.biriken, [self.paths[0], self.paths[2]])
        self.assertEqual(self.app.cikti_sayfalari.get(), '')
        self.assertNotIn('ÇIKARILAN SAYFA', self.app.metin_alani.get('1.0', 'end'))
        self.app._metin_kopyala()
        self.assertEqual(self.root.clipboard_get(), 'İlk sayfa\n\nSon sayfa')
        target = os.path.join(self.temp.name, 'without-removed-page.pdf')
        with patch('tmscanner.filedialog.asksaveasfilename', return_value=target):
            self.app._coklu_bitir()
        self.wait()
        info = subprocess.run(['pdfinfo', target], capture_output=True, text=True, check=True).stdout
        self.assertRegex(info, r'Pages:\s+2')
        self.app._geri_al()
        self.assertEqual(self.app.biriken, self.paths)

    def test_removing_last_page_clears_preview_and_disables_export(self):
        while self.app.biriken:
            self.app._sayfa_sil()
        self.assertEqual(self.app.onizleme_sayfalar, [])
        self.assertIsNone(self.app._preview_image)
        self.assertIsNone(self.app._tk_img)
        self.assertFalse(any(self.app.canvas.type(item) == 'image' for item in self.app.canvas.find_all()))
        for key in ('btn_bitir', 'btn_ocr', 'btn_sayfa_sil'):
            self.assertEqual(str(self.app._widgets[key]['state']), 'disabled')
        self.app._geri_al()
        self.assertEqual(len(self.app.biriken), 1)
        self.assertEqual(str(self.app._widgets['btn_sayfa_sil']['state']), 'normal')

    def test_thumbnail_selection_marks_and_removes_exact_page(self):
        from types import SimpleNamespace
        self.app._thumb_bas(SimpleNamespace(y=110))
        self.app._thumb_birak(SimpleNamespace(y=110))
        self.assertEqual(self.app.aktif_sayfa, 1)
        self.assertEqual(self.app._widgets['btn_sayfa_sil']['text'], '2. sayfayı çıkar')
        self.assertEqual(len(self.app.thumb_canvas.find_withtag('selected_page')), 2)
        self.app._widgets['btn_sayfa_sil'].invoke()
        self.assertEqual(self.app.biriken, [self.paths[0], self.paths[2]])


if __name__ == '__main__':
    unittest.main()
