# İş: Tarama, OCR ve önizleme

- Güncelleme: 2026-11-20.
- Branch: `master`; son commit: `bcf285b03b4e3561a3691c4d7d72243186564900`.
- PR: doğrulanamadı.
- Hedef/kapsam: masaüstünde tek tuş tarama, çok sayfalı dönüşüm, Türkçe OCR,
  kullanılabilir önizleme ve çıkarılan sayfaların sonraki çıktılardan dışlanması.
- Tamamlanma ölçütü: cihaz/kaynak seçimi, çıktı sayfa sırası, OCR/kopyalama,
  zoom/düzenleme/geri alma ve sayfa seçimi/çıkarma testlerle doğrulanmalı.

## Uygulanan

- `tmscanner.py`: SANE keşfi, eSCL ADF sensörü; boş besleyicide cam taraması.
  Camda evrak varlığı sensöründen doğrulanmıyor; iki kaynak doluysa ADF öncelikli.
- `document_tools.py`: PDF/TIFF/görsel işleme, PDF içe aktarma, aranabilir PDF,
  iptal, belge çıktısı, görüntü işleme, oturum kurtarma.
- `document_ui.py`: dikey küçük sayfalar, zoom/pan/sığdır, Odak modu, düzenleme,
  yazdırma, elle duplex sıralama ve kullanıcı eylemiyle rclone yüklemesi.
- `ocr_engine.py`, `ocr_models/`: yerel Türkçe model, OCR kopyası hazırlama,
  damga azaltma seçeneği ve düşük güven/uzun numara kontrol işaretleri.
- OCR metninde Ctrl+C/Ctrl+A, sağ tık ve tüm metni kopyalama var.
- Küçük sayfaya tıklama tek sayfa seçer; mavi çerçeve/✓, numaralı çıkarma düğmesi.
  Çıkarma çalışma belgesini etkiler; önceki kaydedilmiş çıktıyı yeniden yazmaz.

## 2026-11-20 — A4 sayfa ölçüsü ve sistem dosya penceresi

- Sorun: UYAP TIFF'lerinin çoğu 1 DPI bildiriyor (2480×3507 px); PDF sayfası
  metrelerce çıkıyordu. `document_tools.a4_sigdir`: A4'ten büyük sayfa A4'e
  sığdırılır (yalnız DPI meta verisi; pikseller değişmez), küçük sayfa büyütülmez.
  `belge_kaydet` tüm biçimlerde bunu kullanır.
- Sorun: Tk dosya pencerelerinde liste/tarih sıralaması yok. `native_dialog.py`:
  zenity (GTK4) ile aynı adlı `askopenfilename(s)`, `asksaveasfilename`,
  `askdirectory`; zenity yoksa/hata verirse tkinter'e döner. `tmscanner.py`,
  `document_ui.py`, `law_archive_ui.py` bunu `filedialog` adıyla içe aktarır.
  `install.sh` yeni modülü kopyalar, `zenity` bağımlılığı eklendi.
  `deb_build/` kopyaları güncellenmedi.
- Kullanıcı ortamı: GTK4 dosya penceresi `sort-column=modified`,
  `sort-order=descending` (gsettings) yapıldı.
- Doğrulama (2026-11-20, bu çalışma ağacı): `python3 -m unittest discover -s tests`
  → 72 test OK (68 önceki + 4 yeni A4 testi). Gerçek 1 DPI UYAP TIFF'i geçici
  klasöre dönüştürüldü → 2 sayfa, A4; çıktı silindi. Zenity penceresi ekranda
  denenmedi; kullanıcı denemesi bekleniyor.
- Kullanıcının ekran görüntüsündeki eski Tk penceresi: süreç değişiklikten önce
  (10:46) başlatılmıştı; yeniden başlatma gerekiyor.
- Sürükle-bırak: `surukle_birak.py` (tkdnd; sistem `tkdnd` paketi veya
  `tkinterdnd2`). Yoksa sessizce devre dışı. `TMScanner._surukle_birak` →
  `_dosyalari_ekle` (Dosya Ekle ile aynı yol), `DESTEKLENEN_UZANTILAR` süzgeci.
  Bu bilgisayarda tkdnd kurulu değil; `pip --user --break-system-packages
  tkinterdnd2` otomatik güvenlik denetimince reddedildi. Kullanıcı
  `sudo apt install tkdnd` kurmalı; gerçek sürükleme denenmedi.
- Yeni geçici oturum klasörleri `.biriken_` (gizli); `oturum_oku` eski
  `_biriken_` adlarını da kabul eder. Eski `_biriken_*` klasörleri silinmedi.
- Doğrulama (2026-11-20): 75 test OK (+3 sürükle-bırak testi).

## Testler ve sınırlar

Önceki konuşmadaki tarihsel kanıt: gerçek cihazda boş ADF→cam taraması geçti;
kağıtlı ADF sahada doğrulanmadı. 68 testlik son genel koşu büro arşiviyle birlikte
önceki oturumda geçti. Gerçek yazdırma ve gerçek bulut yükleme doğrulanmadı.
Bu oturumda uygulama/cihaz/OCR/GUI testleri çalıştırılmadı.

OCR kusursuz değil. Damga azaltma renkli metni dışarıda bırakabilir; isim ve
numaralar orijinal görüntüyle kontrol edilmeli. Model puanı doğruluk yüzdesi değildir.
Yeni bilgisayarda model, Tesseract, SANE/eSCL, Poppler, CUPS ve gerekirse rclone
kurulumu ve GUI erişimi yeniden doğrulanmalı. Hesap bağlantıları başka bilgisayarda
mevcut sayılmayacak; gizli bağlantı verileri hafızaya kopyalanmayacak.

## Git / yayın / sonraki adım

Uygulama ve test dosyaları değiştirilmiş/untracked; paketler Git'te ignore edilir.
Bu oturumda stage/commit/push/PR/canlı işlem yok.

Sonraki adım: kullanıcı yeni cihaz/çalıştırma doğrulamasını yetkilendirirse sentetik
belgelerle testleri ve ardından gerçek kağıtlı ADF senaryosunu ayrı raporlamak.
