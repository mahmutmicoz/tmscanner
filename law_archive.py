"""Single-office client/matter/document archive with managed originals and backups."""
from contextlib import contextmanager
from datetime import date, datetime
import getpass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import threading
import uuid
import zipfile

SCHEMA_VERSION = 1


class DuplicateDocument(ValueError):
    def __init__(self, document_id):
        super().__init__('Bu içerik bu dosyada zaten kayıtlı.')
        self.document_id = document_id


def fold(text):
    return str(text or '').casefold().replace('\u0307', '').replace('ı', 'i')


def digest(path):
    value = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def now():
    return datetime.now().astimezone().isoformat(timespec='microseconds')


def valid_date(value):
    if value:
        date.fromisoformat(value)
    return value or ''


class LawArchive:
    def __init__(self, root, actor=None):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.blobs = self.root / 'objects'
        self.blobs.mkdir(mode=0o700, exist_ok=True)
        self.database = self.root / 'office.sqlite3'
        self.actor = actor or getpass.getuser()
        self.lock = threading.RLock()
        with self.connect() as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError('Arşiv daha yeni bir yazılım sürümüyle oluşturulmuş.')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS clients (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, identity_no TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS matters (
                    id TEXT PRIMARY KEY, client_id TEXT NOT NULL REFERENCES clients(id),
                    reference TEXT NOT NULL UNIQUE, title TEXT NOT NULL, kind TEXT NOT NULL DEFAULT '',
                    authority TEXT NOT NULL DEFAULT '', official_no TEXT NOT NULL DEFAULT '',
                    opponent TEXT NOT NULL DEFAULT '', physical_location TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Açık', notes TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, matter_id TEXT NOT NULL REFERENCES matters(id), title TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT '', document_date TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Kontrol bekliyor', notes TEXT NOT NULL DEFAULT '', created TEXT NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)));
                CREATE TABLE IF NOT EXISTS revisions (
                    id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                    number INTEGER NOT NULL, sha256 TEXT NOT NULL, original_name TEXT NOT NULL,
                    media_type TEXT NOT NULL, size INTEGER NOT NULL, ocr_text TEXT NOT NULL DEFAULT '',
                    created TEXT NOT NULL, UNIQUE(document_id,number));
                CREATE INDEX IF NOT EXISTS revisions_hash ON revisions(sha256);
                CREATE TABLE IF NOT EXISTS source_pages (
                    document_id TEXT NOT NULL, revision INTEGER NOT NULL, position INTEGER NOT NULL,
                    sha256 TEXT NOT NULL, original_name TEXT NOT NULL, size INTEGER NOT NULL,
                    PRIMARY KEY(document_id,revision,position),
                    FOREIGN KEY(document_id,revision) REFERENCES revisions(document_id,number));
                CREATE INDEX IF NOT EXISTS documents_matter ON documents(matter_id);
                CREATE TABLE IF NOT EXISTS loans (
                    id TEXT PRIMARY KEY, matter_id TEXT NOT NULL REFERENCES matters(id), borrower TEXT NOT NULL,
                    due_date TEXT NOT NULL DEFAULT '', handed_at TEXT NOT NULL, returned_at TEXT);
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_loan ON loans(matter_id) WHERE returned_at IS NULL;
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, previous_hash TEXT NOT NULL,
                    hash TEXT NOT NULL);
                PRAGMA user_version=1;
            ''')
        try:
            os.chmod(self.database, 0o600)
        except OSError:
            pass

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA journal_mode=WAL')
        db.create_function('fold', 1, fold, deterministic=True)
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        with self.lock, self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            yield db

    def log(self, db, action, object_id, details=None):
        previous = db.execute('SELECT hash FROM audit ORDER BY id DESC LIMIT 1').fetchone()
        previous = previous[0] if previous else ''
        payload = json.dumps({'time': now(), 'actor': self.actor, 'action': action,
            'object_id': object_id, 'details': details or {}}, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        value = hashlib.sha256((previous + payload).encode('utf-8')).hexdigest()
        db.execute('INSERT INTO audit(payload,previous_hash,hash) VALUES (?,?,?)', (payload, previous, value))

    def create_client(self, name, identity_no='', phone='', email='', address='', notes=''):
        if not name.strip():
            raise ValueError('Müvekkil adı zorunlu.')
        identity = uuid.uuid4().hex
        with self.transaction() as db:
            db.execute('INSERT INTO clients VALUES (?,?,?,?,?,?,?,?)',
                       (identity, name.strip(), identity_no, phone, email, address, notes, now()))
            self.log(db, 'client.created', identity)
        return identity

    def clients(self, query=''):
        with self.connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM clients WHERE instr(fold(name || " " || identity_no || " " || phone),fold(?)) > 0 ORDER BY name', (query,))]

    def update_client(self, identity, **values):
        self._update('clients', identity, values, {'name', 'identity_no', 'phone', 'email', 'address', 'notes'})

    def update_matter(self, identity, **values):
        self._update('matters', identity, values, {'reference', 'title', 'kind', 'authority', 'official_no', 'opponent', 'physical_location', 'status', 'notes'})

    def _update(self, table, identity, values, allowed):
        if not values or set(values) - allowed:
            raise ValueError('Geçersiz güncelleme alanı.')
        for key in ('name', 'reference', 'title'):
            if key in values and not values[key].strip():
                raise ValueError('Zorunlu alan boş bırakılamaz.')
        with self.transaction() as db:
            result = db.execute('UPDATE ' + table + ' SET ' + ','.join(key + '=?' for key in values) + ' WHERE id=?', (*values.values(), identity))
            if not result.rowcount:
                raise ValueError('Kayıt bulunamadı.')
            self.log(db, table + '.updated', identity, {'fields': sorted(values)})

    def create_matter(self, client_id, reference, title, kind='', authority='', official_no='',
                      opponent='', physical_location='', notes=''):
        if not reference.strip() or not title.strip():
            raise ValueError('Büro dosya numarası ve konu zorunlu.')
        identity = uuid.uuid4().hex
        with self.transaction() as db:
            db.execute('INSERT INTO matters VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                (identity, client_id, reference.strip(), title.strip(), kind, authority, official_no,
                 opponent, physical_location, 'Açık', notes, now()))
            self.log(db, 'matter.created', identity)
        return identity

    def matters(self, query=''):
        with self.connect() as db:
            return [dict(row) for row in db.execute('''SELECT m.*, c.name client_name,
                (SELECT borrower FROM loans WHERE matter_id=m.id AND returned_at IS NULL) borrower
                FROM matters m JOIN clients c ON c.id=m.client_id
                WHERE instr(fold(m.reference || ' ' || m.title || ' ' || c.name || ' ' || m.authority || ' ' || m.official_no),fold(?)) > 0
                ORDER BY m.created DESC''', (query,))]

    def store(self, source, job=None):
        """Copy a captured byte stream; content address never depends on its filename."""
        source = Path(source)
        if not source.is_file():
            raise ValueError('Belge dosyası bulunamadı.')
        value = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as f:
            temporary = Path(f.name)
            try:
                with open(source, 'rb') as original:
                    for block in iter(lambda: original.read(1024 * 1024), b''):
                        if job:
                            job.kontrol()
                        f.write(block)
                        value.update(block)
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
        sha = value.hexdigest()
        destination = self.blobs / sha[:2] / sha
        destination.parent.mkdir(mode=0o700, exist_ok=True)
        try:
            if destination.exists():
                if digest(destination) != sha:
                    raise ValueError('Depodaki belgenin bütünlüğü bozulmuş; kayıt durduruldu.')
            else:
                os.replace(temporary, destination)
                os.chmod(destination, 0o444)
            return sha, destination.stat().st_size
        finally:
            temporary.unlink(missing_ok=True)

    def _revision(self, db, document_id, source, sha, size, text):
        number = db.execute('SELECT COALESCE(MAX(number),0)+1 FROM revisions WHERE document_id=?', (document_id,)).fetchone()[0]
        db.execute('INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?,?)',
            (uuid.uuid4().hex, document_id, number, sha, Path(source).name, Path(source).suffix.lower(), size, text, now()))
        return number

    def add_document(self, matter_id, source, title, kind='', document_date='', tags='', text='', notes='', reviewed=False, job=None, originals=()):
        if not title.strip():
            raise ValueError('Belge başlığı zorunlu.')
        valid_date(document_date)
        sha, size = self.store(source, job)
        pages = [(path, *self.store(path, job)) for path in originals]
        identity = uuid.uuid4().hex
        with self.transaction() as db:
            existing = db.execute('SELECT d.id FROM documents d JOIN revisions r ON r.document_id=d.id WHERE d.matter_id=? AND r.sha256=? AND d.archived=0 LIMIT 1', (matter_id, sha)).fetchone()
            if existing:
                raise DuplicateDocument(existing[0])
            db.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,0)',
                (identity, matter_id, title.strip(), kind, document_date, tags, 'Kontrol edildi' if reviewed else 'Kontrol bekliyor', notes, now()))
            self._revision(db, identity, source, sha, size, text)
            for position, (path, page_hash, page_size) in enumerate(pages, 1):
                db.execute('INSERT INTO source_pages VALUES (?,?,?,?,?,?)', (identity, 1, position, page_hash, Path(path).name, page_size))
            self.log(db, 'document.created', identity, {'sha256': sha, 'matter_id': matter_id})
        return identity

    def new_revision(self, document_id, source, text='', job=None):
        sha, size = self.store(source, job)
        with self.transaction() as db:
            row = db.execute('SELECT * FROM documents WHERE id=?', (document_id,)).fetchone()
            if not row:
                raise ValueError('Belge bulunamadı.')
            previous = db.execute('SELECT sha256 FROM revisions WHERE document_id=? ORDER BY number DESC LIMIT 1', (document_id,)).fetchone()
            if previous[0] == sha:
                raise DuplicateDocument(document_id)
            number = self._revision(db, document_id, source, sha, size, text)
            db.execute('UPDATE documents SET status="Kontrol bekliyor" WHERE id=?', (document_id,))
            self.log(db, 'document.revised', document_id, {'revision': number, 'sha256': sha})
        return number

    def documents(self, query='', matter_id=None, kind='', from_date='', to_date='', include_archived=False):
        clauses = ['1=1'] if include_archived else ['d.archived=0']
        values = []
        for clause, value in [('d.matter_id=?', matter_id), ('d.kind=?', kind), ('d.document_date>=?', from_date), ('d.document_date<=?', to_date)]:
            if value:
                clauses.append(clause)
                values.append(value)
        clauses.append("instr(fold(d.title || ' ' || d.tags || ' ' || r.ocr_text || ' ' || m.reference || ' ' || m.title || ' ' || c.name || ' ' || m.official_no || ' ' || m.authority),fold(?)) > 0")
        values.append(query)
        with self.connect() as db:
            return [dict(row) for row in db.execute('''SELECT d.*, m.reference, m.authority, m.official_no,
                m.physical_location, c.name client_name, r.number revision, r.sha256, r.original_name,
                r.media_type, r.size, r.ocr_text FROM documents d JOIN matters m ON m.id=d.matter_id
                JOIN clients c ON c.id=m.client_id JOIN revisions r ON r.document_id=d.id
                AND r.number=(SELECT MAX(number) FROM revisions WHERE document_id=d.id)
                WHERE ''' + ' AND '.join(clauses) + ' ORDER BY d.created DESC', values)]

    def revisions(self, document_id):
        with self.connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM revisions WHERE document_id=? ORDER BY number DESC', (document_id,))]

    def source_pages(self, document_id):
        with self.connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM source_pages WHERE document_id=? ORDER BY revision,position', (document_id,))]

    def checkout_source(self, document_id, position, folder, revision=1):
        with self.transaction() as db:
            row = db.execute('SELECT * FROM source_pages WHERE document_id=? AND revision=? AND position=?', (document_id, revision, position)).fetchone()
            if not row:
                raise ValueError('Arşivlenen tarama sayfası bulunamadı.')
            path = self.blobs / row['sha256'][:2] / row['sha256']
            if not path.is_file() or digest(path) != row['sha256']:
                raise ValueError('Tarama sayfasının bütünlüğü bozulmuş.')
            destination = Path(folder) / Path(row['original_name']).name
            shutil.copyfile(path, destination)
            self.log(db, 'document.source.opened', document_id, {'position': position, 'revision': revision})
            return destination

    def document_path(self, document_id, revision=None):
        with self.transaction() as db:
            row = db.execute('SELECT * FROM revisions WHERE document_id=? ' + ('AND number=?' if revision else 'ORDER BY number DESC LIMIT 1'),
                             (document_id, revision) if revision else (document_id,)).fetchone()
            if not row:
                raise ValueError('Belge sürümü bulunamadı.')
            path = self.blobs / row['sha256'][:2] / row['sha256']
            if not path.is_file() or digest(path) != row['sha256']:
                raise ValueError('Belge eksik veya içerik bütünlüğü bozulmuş.')
            self.log(db, 'document.opened', document_id, {'revision': row['number']})
            return path, row['original_name']

    def checkout(self, document_id, folder, revision=None):
        path, filename = self.document_path(document_id, revision)
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / Path(filename).name
        shutil.copyfile(path, destination)
        return destination

    def mark_reviewed(self, document_id, reviewed=True):
        with self.transaction() as db:
            result = db.execute('UPDATE documents SET status=? WHERE id=?', ('Kontrol edildi' if reviewed else 'Kontrol bekliyor', document_id))
            if not result.rowcount:
                raise ValueError('Belge bulunamadı.')
            self.log(db, 'document.reviewed', document_id, {'reviewed': reviewed})

    def archive_document(self, document_id, archived=True):
        with self.transaction() as db:
            result = db.execute('UPDATE documents SET archived=? WHERE id=?', (int(archived), document_id))
            if not result.rowcount:
                raise ValueError('Belge bulunamadı.')
            self.log(db, 'document.hidden' if archived else 'document.restored', document_id)

    def loan(self, matter_id, borrower, due_date=''):
        if not borrower.strip():
            raise ValueError('Teslim alan kişi zorunlu.')
        valid_date(due_date)
        identity = uuid.uuid4().hex
        with self.transaction() as db:
            db.execute('INSERT INTO loans VALUES (?,?,?,?,?,NULL)', (identity, matter_id, borrower.strip(), due_date, now()))
            self.log(db, 'matter.loaned', matter_id, {'loan_id': identity, 'borrower': borrower})
        return identity

    def return_matter(self, matter_id):
        with self.transaction() as db:
            row = db.execute('SELECT id FROM loans WHERE matter_id=? AND returned_at IS NULL', (matter_id,)).fetchone()
            if not row:
                raise ValueError('Bu dosya için açık teslim kaydı yok.')
            db.execute('UPDATE loans SET returned_at=? WHERE id=?', (now(), row[0]))
            self.log(db, 'matter.returned', matter_id, {'loan_id': row[0]})

    def history(self):
        with self.connect() as db:
            return [dict(json.loads(row['payload']), id=row['id']) for row in db.execute('SELECT * FROM audit ORDER BY id DESC')]

    def verify(self):
        errors = []
        with self.connect() as db:
            previous = ''
            for row in db.execute('SELECT * FROM audit ORDER BY id'):
                expected = hashlib.sha256((previous + row['payload']).encode('utf-8')).hexdigest()
                if row['previous_hash'] != previous or row['hash'] != expected:
                    errors.append('İşlem kaydı zinciri bozuk: ' + str(row['id']))
                previous = row['hash']
            hashes = [row[0] for row in db.execute('SELECT sha256 FROM revisions UNION SELECT sha256 FROM source_pages')]
            for sha in hashes:
                path = self.blobs / sha[:2] / sha
                if not path.is_file() or digest(path) != sha:
                    errors.append('Belge bütünlüğü bozuk: ' + sha)
        return errors

    def backup(self, target, job=None):
        target = Path(target).resolve()
        if Path(os.path.commonpath((target, self.root))) == self.root:
            raise ValueError('Yedeği arşiv deposunun dışında bir konuma kaydedin.')
        with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
            snapshot = Path(temporary) / 'office.sqlite3'
            with self.lock, self.connect() as db:
                with sqlite3.connect(snapshot) as dest:
                    db.backup(dest)
            with sqlite3.connect(snapshot) as db:
                hashes = [row[0] for row in db.execute('SELECT sha256 FROM revisions UNION SELECT sha256 FROM source_pages')]
            manifest = {'version': SCHEMA_VERSION, 'files': {'office.sqlite3': digest(snapshot)}}
            prepared = Path(temporary) / 'backup.zip'
            with zipfile.ZipFile(prepared, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.write(snapshot, 'office.sqlite3')
                for sha in hashes:
                    if job:
                        job.kontrol()
                    source = self.blobs / sha[:2] / sha
                    if not source.is_file() or digest(source) != sha:
                        raise ValueError('Belge bozuk; yedekleme durduruldu.')
                    name = 'objects/' + sha[:2] + '/' + sha
                    manifest['files'][name] = sha
                    archive.write(source, name)
                archive.writestr('manifest.json', json.dumps(manifest))
            os.chmod(prepared, 0o600)
            os.replace(prepared, target)
        with self.transaction() as db:
            self.log(db, 'backup.created', '', {'filename': target.name})
        return target

    @classmethod
    def restore(cls, source, target, job=None):
        target = Path(target).expanduser().resolve()
        if target.exists() and any(target.iterdir()):
            raise ValueError('Geri yükleme için boş bir klasör seçin; mevcut arşiv değiştirilmez.')
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
            stage = Path(temporary) / 'restored'
            stage.mkdir(mode=0o700)
            with zipfile.ZipFile(source) as archive:
                manifest = json.loads(archive.read('manifest.json'))
                if manifest.get('version') != SCHEMA_VERSION:
                    raise ValueError('Desteklenmeyen yedek sürümü.')
                for name, expected in manifest['files'].items():
                    if job:
                        job.kontrol()
                    parts = PurePosixPath(name)
                    if parts.is_absolute() or '..' in parts.parts or '\\' in name:
                        raise ValueError('Geçersiz yedek yolu.')
                    if name != 'office.sqlite3' and not (len(parts.parts) == 3 and parts.parts[0] == 'objects' and re_hash(expected) and parts.parts[1:] == (expected[:2], expected)):
                        raise ValueError('Geçersiz yedek içeriği.')
                    destination = stage / name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as src, open(destination, 'wb') as dst:
                        for block in iter(lambda: src.read(1024 * 1024), b''):
                            if job:
                                job.kontrol()
                            dst.write(block)
                    if digest(destination) != expected:
                        raise ValueError('Yedek bütünlük doğrulaması başarısız.')
                    os.chmod(destination, 0o600 if name == 'office.sqlite3' else 0o444)
            if not (stage / 'office.sqlite3').is_file():
                raise ValueError('Yedek veri tabanı eksik.')
            restored = cls(stage)
            errors = restored.verify()
            if errors:
                raise ValueError('Yedek doğrulanamadı: ' + errors[0])
            if target.exists():
                target.rmdir()
            os.replace(stage, target)
        return cls(target)


def re_hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)
