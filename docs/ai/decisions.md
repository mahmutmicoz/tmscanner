# Kararlar

Güncelleme: 2026-10-08. Kayıtlar mevcut konuşma ve kodla karşılaştırılmıştır.

| Karar | Gerekçe / kanıt |
|---|---|
| Hafıza dizini ve ayrı iş kayıtları | Kullanıcının birden fazla bilgisayardan ve geçmiş olmadan devir isteği; işler birbirini ezmemeli. |
| Bu oturum yalnız belgelendirme | Güncel kullanıcı açıkça uygulama kodu ve canlı ortam değişikliğini yasakladı. |
| Mevcut uygulama değişiklikleri korunacak | Başlangıç çalışma ağacı kirli ve index boş; dosyaların tümünün sahipliği tek tek doğrulanmadı. |
| Commit/push/yayın yapılmayacak | Bu oturum için açık yetki verilmedi. Dosyalar commit edilene kadar diğer bilgisayara Git ile ulaşmış sayılmaz. |
| Masaüstü Python/Tkinter tarama istemcisi korunuyor | `tmscanner.py`, `document_ui.py`; mevcut çalışma ve test altyapısı bu yapıda. |
| Tarama Linux SANE/eSCL; ADF öncelikli | `otomatik_tara`; besleyici boşsa cam kullanılır. Camda belge varlığına ilişkin sensör bilgisi yok. |
| OCR yerel, Türkçe best modeli ve kontrol işaretleri | `ocr_engine.py`, `ocr_models/`; hassas metin dış servise gönderilmiyor. Renkli damga azaltma seçeneği renkli yazıyı dışarıda bırakabilir; doğruluk garantisi yok. |
| Önizleme sayfa çıkarma, arşiv kaydı kaldırmadan ayrılıyor | Önizlemede çıkarılan sayfa aktif çıktılardan düşer ve geri alınır. Arşivde kaldırılan kayıt gizlenir; sürümler depoda kalır. |
| İlk büro arşivi tek bilgisayar ve SQLite | `law_archive.py`, `law_archive_ui.py`; hızlı yerel pilot. Ortak sunucu/rol sistemi uygulanmış gibi sunulmayacak. |
| Orijinaller ayrı içerik adresli depoda | UUID kayıtlar, SHA-256 nesneler ve sürümler; dış görüntüleyici kopya açar. Uygulama koruması WORM/e-imza doğrulaması değildir. |
| Yedek tutarlı DB görüntüsü ve nesnelerden oluşur | `backup` / `restore`; geri yükleme boş hedefe yapılır ve bütünlük doğrulanır. Yedek şifreleme yok. |
| Bulut yükleme kullanıcı eylemiyle rclone üzerinden | Drive/OneDrive/Dropbox arayüzü var; gerçek hesap/yükleme testleri doğrulanmadı. Büro arşivleme akışı otomatik buluta yüklemez. |
| UDF saklama dönüşüm anlamına gelmez | Genel dosya arşivleme var; UYAP belge düzeni/PDF dönüşüm motoru yok. |

Merkezî sunucu, kimlik/rol yönetimi, web istemcisi ve kurum entegrasyonları yalnız
sonraki aşama olarak konuşuldu. Teknoloji ve tamamlanma takvimi henüz kararlaştırılmadı.

## 2026-10-11 — Adalet Eimza

AKIS kütüphanesini yalnız Adalet Eimza sürecinde önden yükleme geçici testlerde
çözüme işaret etti. Global sistem kütüphanelerini düşürme/değiştirme yapılmayacak.
Kalıcı uygulama ayarı otomatik güvenlik incelemesi tarafından reddedildi;
açık kullanıcı onayı bekleniyor. Mevcut kullanıcı ayarları korunacak.
