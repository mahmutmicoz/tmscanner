# İş: Modern HTML5 / Bootstrap 5 arayüz

- Güncelleme: 2026-11-20.
- Branch: `master`; HEAD `bcf285b`; commit edilmedi. PR yok/doğrulanmadı.
- Hedef: Tk arayüzü yerine modern UX. 1. aşama ana iş akışı; Büro Arşivi, kırpma ve
  diğer ileri araçlar Tk "Klasik görünüm"de kalıyor (yeni arayüzden açılabilir).
- Tamamlanma ölçütü (1. aşama): tarama, dosya ekleme/sürükle-bırak, sayfa
  sıralama/döndürme/çıkarma/geri alma, önizleme-zoom, PDF/TIFF/PNG/JPEG/TXT dışa
  aktarma, OCR metni, yazdırma; kullanıcı sahada onaylar.

## Uygulanan

- `tmscanner_web.py`: stdlib `ThreadingHTTPServer`, yalnız 127.0.0.1, rastgele port,
  açılış anahtarı (`X-Token` / `?t=`) ve Host denetimi. Mevcut `tarayici_bul`,
  `otomatik_tara`, `turkce_ocr`, `belge_kaydet`, `pdf_ice_aktar`,
  `gorselleri_ice_aktar` yeniden kullanılır. Arka plan işleri + `Islem` ile iptal.
  Oturum `.tmscanner-web-session.json` (Tk oturumundan ayrı), klasör `.biriken_*`.
  Kaydet/aç pencereleri sunucuda zenity ile. Chrome `--app` ayrı profille
  (`~/.config/tmscanner-web/browser`); pencere kapanınca / ping kesilince kapanır.
- `web/static/`: `index.html`, `app.css`, `app.js`; Bootstrap 5.3.3, Bootstrap
  Icons 1.11.3, SortableJS 1.15.2 `web/static/vendor/` altında (çevrimdışı).
  Açık/koyu tema, sürükle-bırak (tkdnd gerekmez), klavye kısayolları.
- `~/.local/share/applications/tmscanner.desktop` yeni arayüzü açar; "Klasik
  görünüm" eylemi Tk'yi açar. Eski dosyanın yedeği oturum scratchpad'indeydi.
- `install.sh`: `tmscanner_web.py`, `surukle_birak.py`, `web/` kopyalanır
  (`/usr/bin/tmscanner` hâlâ Tk'yi açar).

## Doğrulama (2026-11-20, bu çalışma ağacı)

- `python3 -m unittest discover -s tests` → 82 test OK (7 yeni `tests/test_web.py`).
- Headless Chrome ekran görüntüsü (açık/koyu) sentetik sayfalarla kontrol edildi.
- Gerçek masaüstünde başlatıldı; sunucu + Chrome penceresi süreçleri doğrulandı.
  Gerçek tarama, yazdırma ve zenity pencereleri yeni arayüzden denenmedi.

## Sonraki adım

Kullanıcı geri bildirimi; ardından 2. aşama (Büro Arşivi, kırpma/düzenleme,
kimlik yan yana, bulut) için kapsam onayı. Commit için kullanıcı onayı.
