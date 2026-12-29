import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile
from law_archive import LawArchive, DuplicateDocument, digest
from document_tools import Islem, IslemIptal


class OfficeArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.archive = LawArchive(self.base / 'office', actor='test-operator')
        self.client = self.archive.create_client('Örnek Müvekkil', phone='test-phone')
        self.matter = self.archive.create_matter(self.client, 'B-2026-001', 'İstanbul icra dosyası', authority='Örnek mahkeme', official_no='2026/1', physical_location='Dolap A / Raf 2')
        self.source = self.base / 'document.pdf'
        self.source.write_bytes(b'%PDF-demo-original')

    def add(self, **options):
        return self.archive.add_document(self.matter, self.source, 'Çağrı dilekçesi', kind='Dilekçe', document_date='2026-10-08', text='İstanbul, öğrenci ve çağrı.', **options)

    def test_archive_keeps_bytes_after_source_moves_or_changes(self):
        identity = self.add()
        self.source.write_bytes(b'changed external source')
        path, name = self.archive.document_path(identity)
        self.assertEqual(path.read_bytes(), b'%PDF-demo-original')
        self.source.unlink()
        self.assertEqual(self.archive.document_path(identity)[0].read_bytes(), b'%PDF-demo-original')
        self.assertEqual(self.archive.verify(), [])

    def test_duplicate_content_same_case_does_not_create_record(self):
        identity = self.add()
        renamed = self.base / 'different-name.pdf'
        renamed.write_bytes(self.source.read_bytes())
        with self.assertRaises(DuplicateDocument) as error:
            self.archive.add_document(self.matter, renamed, 'Başka başlık')
        self.assertEqual(error.exception.document_id, identity)
        self.assertEqual(len(self.archive.documents()), 1)

    def test_identical_names_with_different_contents_are_distinct(self):
        self.add()
        self.source.write_bytes(b'different document')
        self.add()
        self.assertEqual(len(self.archive.documents()), 2)
        self.assertEqual(len({r['sha256'] for r in self.archive.documents()}), 2)

    def test_new_version_preserves_old_version(self):
        identity = self.add()
        self.source.write_bytes(b'new version')
        self.assertEqual(self.archive.new_revision(identity, self.source, 'Yeni OCR'), 2)
        self.assertEqual(self.archive.document_path(identity, 1)[0].read_bytes(), b'%PDF-demo-original')
        self.assertEqual(self.archive.document_path(identity)[0].read_bytes(), b'new version')
        self.assertEqual(len(self.archive.revisions(identity)), 2)

    def test_search_turkish_text_metadata_and_filters(self):
        self.add(tags='vekalet okul')
        self.assertEqual(len(self.archive.documents('ISTANBUL')), 1)
        self.assertEqual(len(self.archive.documents('öğrenci')), 1)
        self.assertEqual(len(self.archive.documents('B-2026-001')), 1)
        self.assertEqual(len(self.archive.documents(kind='Karar')), 0)
        self.assertEqual(len(self.archive.documents(from_date='2026-10-09')), 0)

    def test_review_hide_restore_preserves_originals(self):
        identity = self.add()
        self.archive.mark_reviewed(identity)
        self.assertEqual(self.archive.documents()[0]['status'], 'Kontrol edildi')
        self.archive.archive_document(identity)
        self.assertEqual(self.archive.documents(), [])
        self.assertEqual(len(self.archive.documents(include_archived=True)), 1)
        self.assertTrue(self.archive.document_path(identity)[0].exists())
        self.archive.archive_document(identity, False)
        self.assertEqual(len(self.archive.documents()), 1)

    def test_loan_return_and_double_checkout(self):
        self.archive.loan(self.matter, 'Örnek görevli', '2026-10-20')
        self.assertEqual(self.archive.matters()[0]['borrower'], 'Örnek görevli')
        with self.assertRaises(sqlite3.IntegrityError):
            self.archive.loan(self.matter, 'Diğer kişi')
        self.archive.return_matter(self.matter)
        self.assertIsNone(self.archive.matters()[0]['borrower'])
        self.assertEqual(self.archive.verify(), [])

    def test_backup_restore_all_records_originals_and_audit(self):
        identity = self.add()
        target = self.base / 'backup.zip'
        self.archive.backup(target)
        restored = LawArchive.restore(target, self.base / 'restored')
        self.assertEqual(restored.verify(), [])
        self.assertEqual(restored.document_path(identity)[0].read_bytes(), b'%PDF-demo-original')
        self.assertEqual(restored.matters()[0]['physical_location'], 'Dolap A / Raf 2')
        self.assertTrue(restored.history())

    def test_restore_never_overwrites_existing_archive(self):
        self.add()
        backup = self.base / 'backup.zip'
        self.archive.backup(backup)
        with self.assertRaises(ValueError):
            LawArchive.restore(backup, self.archive.root)
        self.assertEqual(len(self.archive.documents()), 1)

    def test_tampered_backup_is_rejected_before_destination_changes(self):
        self.add()
        backup = self.base / 'backup.zip'
        self.archive.backup(backup)
        bad = self.base / 'bad.zip'
        with zipfile.ZipFile(backup) as source, zipfile.ZipFile(bad, 'w') as target:
            for name in source.namelist():
                target.writestr(name, b'altered' if name.startswith('objects/') else source.read(name))
        destination = self.base / 'restore-target'
        with self.assertRaises(ValueError):
            LawArchive.restore(bad, destination)
        self.assertFalse(destination.exists())

    def test_corrupt_original_and_audit_are_detected(self):
        identity = self.add()
        path, _ = self.archive.document_path(identity)
        os.chmod(path, 0o600)
        path.write_bytes(b'corrupted')
        with sqlite3.connect(self.archive.database) as db:
            db.execute('UPDATE audit SET payload=? WHERE id=1', ('altered',))
        errors = self.archive.verify()
        self.assertTrue(any('Belge' in e for e in errors))
        self.assertTrue(any('zinciri' in e for e in errors))

    def test_cancelled_import_creates_no_document_record(self):
        job = Islem()
        job.durdur()
        with self.assertRaises(IslemIptal):
            self.add(job=job)
        self.assertFalse(self.archive.documents())

    def test_raw_scan_pages_survive_backup_restore(self):
        raw = self.base / 'raw.png'
        raw.write_bytes(b'original scanner pixels')
        identity = self.add(originals=[raw])
        raw.unlink()
        pages = self.archive.source_pages(identity)
        self.assertEqual(len(pages), 1)
        saved = self.archive.blobs / pages[0]['sha256'][:2] / pages[0]['sha256']
        self.assertEqual(saved.read_bytes(), b'original scanner pixels')
        backup = self.base / 'backup.zip'
        self.archive.backup(backup)
        restored = LawArchive.restore(backup, self.base / 'restored')
        self.assertEqual(len(restored.source_pages(identity)), 1)
        self.assertEqual(restored.verify(), [])

    def test_missing_required_fields_and_invalid_dates(self):
        with self.assertRaises(ValueError):
            self.archive.create_client(' ')
        with self.assertRaises(ValueError):
            self.archive.add_document(self.matter, self.source, 'X', document_date='not-a-date')
        self.archive.update_client(self.client, name='Yeni Müvekkil')
        self.assertEqual(self.archive.clients()[0]['name'], 'Yeni Müvekkil')


if __name__ == '__main__':
    unittest.main()
