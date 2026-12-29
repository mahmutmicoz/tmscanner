# Hukuk Büro Arşivi ve Tarama Altyapısı — v3.0

Bu sürüm, mevcut TMScanner ile çalışan tek bilgisayarlı büro arşividir.
Belgeler yerel olarak işlenir. Büro arşivleme akışı buluta yükleme yapmaz.

## İlk kullanım

1. `python3 tmscanner.py` ile uygulamayı açın.
2. **Belge → Hukuk büro arşivi** menüsüne girin.
3. **Yeni müvekkil** ile kişi veya kurum kartını oluşturun.
4. **Yeni dosya** ile müvekkile bağlı büro dosyasını oluşturun: büro dosya
   numarası, konu, mahkeme/kurum, esas/takip numarası, karşı taraf ve fiziksel yer.
5. Tarama ekranında belgeleri tarayın, sayfaları düzenleyin ve OCR sonucunu kontrol edin.
6. Arşiv penceresinde **Taramayı arşivle** ile ilgili dosyayı, belge türünü,
   tarihini, etiketlerini ve kontrol durumunu seçin.
7. **Dosyadan belge ekle** ile mevcut PDF, TIFF, görsel, TXT veya diğer orijinal
   dosyaları da arşivleyebilirsiniz. PDF ve görsellerden metin çıkarılabilir;
   diğer biçimler orijinal dosya olarak saklanır. UDF saklama, UDF→PDF dönüşümü değildir.
8. Arama alanında müvekkil adı, büro dosya numarası, konu, esas/takip numarası,
   etiket veya OCR metnini arayın; dosya/tür/tarih filtrelerini kullanın.

## Dosya ve belge işlemleri

- Müvekkil ve büro dosyası kartları düzenlenebilir.
- Belge için **Kontrol edildi** işareti, kullanıcı kontrolünün kaydıdır;
  OCR doğruluğunu otomatik olarak garanti etmez.
- **Yeni sürüm ekle** önceki dosyanın üstüne yazmaz. Eski sürümler **Sürümler**
  ekranından açılır.
- **Listeden kaldır / geri getir** belgeyi listeden gizler; dosyalar ve sürümler
  depoda kalır. **Kaldırılan kayıtları göster** ile geri getirilebilir.
- **Arşivlenen tarama sayfaları**, arşivleme anındaki sayfa görüntülerine erişir.
  Sonradan tarama önizlemesini temizlemek bu kayıtları silmez.
- Dış görüntüleyiciye verilen dosya bir görüntüleme kopyasıdır. Depodaki asıl
  içerik doğrudan düzenlemeye açılmaz.
- Fiziksel dosya için **Teslim et / İade al** işlemleri, dosyanın kimde olduğunu
  gösterir. Beklenen iade tarihi isteğe bağlıdır; mahkeme süre hesaplaması değildir.
- **İşlem geçmişi**, kayıt/sürüm/kontrol/teslim/iade ve açma işlemlerini kaydeder.
- **Eski tarama kayıtlarını aktar**, eski `arsiv.sqlite3` kayıtlarını seçili
  büro dosyasına kopyalar. Eski kayıtlar değiştirilmez; bulunamayan ve mükerrer
  kaynaklar ayrıca raporlanır.

## Depolama

Varsayılan kök: `~/Documents/TMScanner/BuroArsivi`

```text
BuroArsivi/
  office.sqlite3       Müvekkil, dosya, belge, sürüm, teslim ve işlem kayıtları
  objects/ab/<sha256>  İçeriğine göre adreslenen belge kopyaları
```

Belge kaydı dosya adına veya kaynak dosyanın konumuna bağlı değildir. Aynı
isimli farklı belgeler saklanabilir. Aynı içerik aynı büro dosyasında tekrar
kaydedilirse mükerrer kayıt olarak bildirilir. Aynı içerik başka dosyaya ayrıca
bağlanabilir. Depodaki dosyalar okunur izinle oluşturulur ve içerik özeti açılışta
kontrol edilir; bu uygulama seviyesinde korumadır, WORM depolama değildir.

**Arşiv klasörü** ile başka bir kök seçilebilir; seçim kullanıcı ayarlarında
saklanır. Test veya ayrı kurulum için `TMSCANNER_OFFICE_ARCHIVE` ortam değişkeni
arşiv yolunu belirler. Ayarlar `~/.config/tmscanner/office.json` içindedir.

## Yedekleme ve geri yükleme

**Yedek al**, tutarlı bir SQLite görüntüsünü ve bu görüntünün işaret ettiği
belgeleri aynı ZIP içinde saklar. Dosya içerik özetleri yedekte bulunur. Yedek,
aktif arşiv deposunun dışında bir konuma kaydedilmelidir.

**Yedeği geri yükle**, boş bir hedef klasöre geri yükler. Veri tabanı ve belge
bütünlüğü doğrulanmadan hedefe geçirilmez. Mevcut bir arşivin üzerine yazmaz.
Geri yükleme sonrasında uygulama yeni kökü kullanır.

Yedek alınmış olması geri yükleme denemesinin yerine geçmez. İlk pilotta birkaç
örnek dosyayla yedek alıp ayrı klasöre geri yükleyin, belgeleri açıp arayın.

## Bu sürümün sınırı

Bu, yerel büro arşivinin ilk çalışan altyapısıdır. Uygulama hesabı/parola, rol
bazlı yetki, web sunucusu, çok kullanıcılı erişim, EBYS/UYAP entegrasyonu ve
LDAP bulunmaz. İşlemler işletim sistemi kullanıcı adıyla etiketlenir; bu bir
kimlik doğrulama sistemi değildir. Kayıt zinciri ve içerik özetleri bozulmaları
saptamaya yardım eder; sistem yöneticisine karşı değiştirilemez kayıt garantisi
vermez. Yedekler şifrelenmiş değildir. Kurumsal uygunluk veya mevzuat uyumluluğu
iddiası yoktur.

## Testler ve geliştirici API'si

```bash
python3 -m unittest discover -s tests -p test_law_archive.py -v
xvfb-run -a python3 -m unittest discover -s tests -v
```

```python
from law_archive import LawArchive

archive = LawArchive('/path/to/office-archive')
client = archive.create_client('Örnek Müvekkil')
matter = archive.create_matter(client, 'B-2026-001', 'Örnek dosya')
document = archive.add_document(matter, '/path/to/belge.pdf', 'Dilekçe', kind='Dilekçe')
results = archive.documents('dilekçe')
archive.backup('/path/outside-office/backup.zip')
```

`law_archive.py` veri ve depo katmanıdır; `law_archive_ui.py` masaüstü iş akışıdır.
Tarama/OCR bileşenleri mevcut modüllerde korunmuştur. Merkez sunucu ve yetki
katmanı daha sonra bu işlevlere açık bir servis sınırı üzerinden bağlanabilir.
