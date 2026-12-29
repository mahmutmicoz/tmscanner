# İş: Hukuk bürosu arşivi ve tarama altyapısı

- Güncelleme: 2026-10-08.
- Branch: `master`; son commit: `bcf285b03b4e3561a3691c4d7d72243186564900`.
- PR: bilinmiyor; bu oturum GitHub API'ye erişemedi.
- Aktif hedef/kapsam: mevcut masaüstü tarama uygulamasıyla çalışan tek bilgisayarlı
  büro arşivi. Kaynak sürümü v3.0.0; kurumsal çok kullanıcılı sistem değil.
- Tamamlanma ölçütü: müvekkil/dosya kaydı → tarama → arşivleme → arama/açma;
  orijinal/sürüm koruma ve doğrulanmış yedek geri yükleme, sentetik testlerle gösterilmeli.

## Uygulanan ve mevcut kodla doğrulanan

`law_archive.py`: müvekkiller, dosyalar, belgeler, sürümler, kaynak sayfalar,
mükerrer içerik kontrolü, kalite işareti, teslim/iade, işlem kayıtları,
içerik bütünlüğü, ZIP yedekleme ve boş hedefe geri yükleme.

`law_archive_ui.py`: bu işlevlerin masaüstü ekranları, taramadan PDF arşivleme,
PDF/görselden metin çıkarma, eski tarama kayıtlarını seçili dosyaya aktarım.
`document_ui.py` içindeki büro arşivi menüsüyle açılır.

Rehber: [HUKUK_BURO_ARSIVI.md](../../HUKUK_BURO_ARSIVI.md).
Başlatma: `python3 tmscanner.py`; menü: **Belge → Hukuk büro arşivi**.

## Test kanıtı

**Tarihsel, bu oturumda yeniden çalıştırılmadı:** 2026-10-08 önceki konuşma/tool
çıktılarında `DISPLAY=:97 python3 -m unittest discover -s tests -v` ile 68 test
geçti. Sonrasında arşiv nesne izinleri düzeltildi; 14 arşiv çekirdek testi yeniden
geçti. Son ekran stili değişiklikleri için 4 arşiv arayüz testi geçti. Bunlar mevcut
hafıza kurulumunun güncel test sonucu değildir.

Bu oturum: modüller, rehber, sürüm, paket kontrol dosyası ve paket ağacındaki
kaynak eşitliği okuma/karşılaştırma ile doğrulandı. `tmscanner_3.0.0_all.deb` yerel
olarak var; paket üretimi kurulmuş/yayınlanmış sürüm anlamına gelmez.

## Kalanlar ve engeller

- Gerçek büro belgeleriyle operatör pilotu ve yedek geri yükleme kabulü kayıtlı değil.
- Hesap/parola, rol yetkileri, ortak sunucu/web, LDAP/EBYS/UYAP entegrasyonu yok.
- WORM depolama ve şifreli yedek yok; hash/audit zinciri bu güvencelerle eşdeğer değil.
- Uygulama değişiklikleri commit edilmemiş. Tüm başlangıç değişikliklerinin
  sahipliği dosya bazında doğrulanmadı; kullanıcı belgeleri/legacy kod korunmalı.

## Commit edilmemiş değişiklikler

Bu geliştirmeler çalışma ağacında: `tmscanner.py`, `document_ui.py`,
`document_tools.py`, `law_archive.py`, `law_archive_ui.py`, `ocr_engine.py`,
`ocr_models/`, `tests/`, `install.sh`, `README.md`, `docs/HUKUK_BURO_ARSIVI.md`,
`debian/control`, `deb_build/` içindeki kontrol ve uygulama dosyaları.
`duzeltilmis.pdf` ve `tarayici.py` başlangıçta untracked; bu işe aitliği varsayılmıyor.
`.deb` dosyaları `.gitignore` nedeniyle Git ile taşınmaz.

## Yayın ve sonraki adım

Commit/PR/push/yeni bilgisayara aktarım veya canlı kurulum bu oturumda yapılmadı.
Önceki oturumdaki testler sentetik verilerleydi; canlı kabul kanıtı yok.

Yetkilendirilmiş sonraki uygulama işi: güncel kodda testleri geçici arşiv/Xvfb ile
çalıştırıp müvekkil → dosya → tarama → arşiv → yedek/geri yükleme kabul senaryosunu
kayıt altına almak. Bu hafıza işi sırasında uygulanmayacak.
