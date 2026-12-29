# Devir: A4 sayfa ölçüsü ve sistem dosya penceresi (2026-11-20)

- Branch `master`, HEAD `bcf285b`; değişiklikler commit edilmedi, push/yayın yok.
- Değişen: `document_tools.py` (`a4_sigdir`), yeni `native_dialog.py`,
  `tmscanner.py` / `document_ui.py` / `law_archive_ui.py` içe aktarma satırı,
  `install.sh`, `tests/test_document_tools.py` (4 test).
- Doğrulama: 72 test OK; gerçek 1 DPI UYAP TIFF → A4 PDF. Ayrıntı:
  [Tarama ve OCR](../tasks/scanning-ocr.md).
- Kalan: kullanıcının zenity kaydet/aç pencerelerini denemesi; istenirse
  `deb_build/` ve paket sürümünün güncellenmesi; commit için kullanıcı onayı.

## Ek: sürükle-bırak ve gizli geçici klasörler

- Yeni `surukle_birak.py`; `install.sh` apt listesine `tkdnd` eklendi.
- 75 test OK. tkdnd bu bilgisayarda kurulu değil (kullanıcı `sudo apt install tkdnd`).
- Commit/push yok.

## Ek: modern web arayüzü (1. aşama)

- `tmscanner_web.py`, `web/static/*`, `tests/test_web.py`; ayrıntı:
  [Web arayüz](../tasks/web-ui.md). 82 test OK. Commit/push yok.
