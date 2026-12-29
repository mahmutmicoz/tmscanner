# Devir: Adalet Eimza / AKIS uyumluluk teşhisi

2026-10-11. master / bcf285b03b4e3561a3691c4d7d72243186564900.
PR durumu bilinmiyor. Önceki uygulama değişiklikleri korundu.

Kart kontrol yardımcısı kapanırken PC/SC/AKIS native çağrısında çöküyor;
ana servis çalışmaya devam ediyor. AKIS kütüphanesini önce yüklemek dört
geçici denemede çıkış 0 üretti; son üçü okuyucu ve sertifika okumasını da doğruladı.
PIN veya imzalama yapılmadı. Kişisel test çıktıları saklanmadı.

Hazır araç: `tools/adalet-eimza-safe`. Ayrıntılar:
[iş kaydı](../tasks/adalet-eimza.md).

Kalıcı kullanıcı başlatıcısı/drop-in/restart otomatik güvenlik incelemesince
reddedildi; açık kullanıcı onayı bekleniyor. Reddi dolaylı uygulamayla aşma.
Mevcut uygulama servisi ve kullanıcı `pcsc-fix.conf` ayarı değiştirilmedi.
Onaydan sonra hedef dosyaların varlığını tekrar kontrol et, ilgili uygulamaya
özel ayarı uygula ve süreç sağlığını doğrula. Portalda imzalama kontrolü kullanıcıya ait.

Değişiklikler Git'e eklenmedi; commit/push/yayın yok. TMScanner kodu değiştirilmedi.
