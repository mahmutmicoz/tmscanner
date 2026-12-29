# İş: Adalet Eimza çökmesi

Güncelleme: 2026-10-11 (Europe/Istanbul).
Branch: master. Son commit: bcf285b03b4e3561a3691c4d7d72243186564900.
PR: bilinmiyor; bu oturumda yeniden sorgulanmadı.

## Hedef / kapsam / tamamlanma ölçütü

Ubuntu'da Adalet Eimza yardımcı sürecinin çökmesini teşhis etmek ve uygulamaya
özel, geri alınabilir uyumluluk düzeltmesini doğrulamak. Tamamlanma için kullanıcı
onaylı başlatma ayarı ve yeniden başlatma sonrası kart okuma/çökme kontrolü gerekir.
Belge imzalama, PIN girişi veya sertifika/anahtar değişikliği kapsamda değildir.

## Kanıt ve uygulanan çalışma

Ubuntu 26.04.1, PC/SC 2.4.1, Adalet Eimza 1.0.13. PC/SC servisi ve ana tepsi
uygulaması çalışıyor. Yardımcı kart kontrolü sonucu üretiyor; kapanışta
`libakisp11.so → libpcsclite_real.so.1 / SCardReleaseContext` yolunda native
SIGSEGV oluşuyor ve süreç SIGABRT ile sonlanıyor. Eski kayıt da aynı yolu gösteriyor.

Bu oturumun izole testleri, PIN ve imzalama olmadan:
- Standart başlatma: sonuç dosyası üretildi, süreç -6 ile kapandı.
- Yalnız PC/SC kütüphanesini önden yükleme: aynı -6 sonucu.
- `LD_PRELOAD=/lib/libakisp11.so`: çıkış 0.
- AKIS yöntemi üç tekrar daha denendi: her seferinde 1 okuyucu, 1 sertifika ve çıkış 0.

Geçici kişisel sertifika çıktıları tutulmadı; hafızaya kimlik/sertifika verisi yazılmadı.
`tools/adalet-eimza-safe` hazır ve `sh -n` kontrolü geçti. Sistem kütüphaneleri
ve TMScanner kodu değiştirilmedi.

## Engel / yetki / sıradaki adım

Kalıcı kullanıcı başlatıcısı, `90-akis-preload.conf` servis ek ayarı ve servis
restart işlemi otomatik güvenlik incelemesince reddedildi: güvenlik duyarlı e-imza
uygulamasına kalıcı LD_PRELOAD ayarı için açık kullanıcı onayı gerekiyor.
İşlem yürütülmedi; hedef üç kullanıcı dosyasının oluşmadığı doğrulandı.
Mevcut `pcsc-fix.conf` korunmalı. Kullanıcıdan açık onay istendi; henüz yanıt yok.

Onay gelirse mevcut dosya çakışmalarını tekrar kontrol et; uygulamaya özel
başlatıcı/drop-in oluştur; yalnız ilgili kullanıcı servisini yeniden başlat.
Kart kontrolü ve süreç sağlığını doğrula. İmzalama başarısı kullanıcı tarafından
portal üzerinde doğrulanmalı; henüz imzalama testi yapılmadı.

## Git / yayın

Yeni araç ve hafıza değişiklikleri stage/commit/push edilmedi. Önceki uygulama
çalışma ağacı korunuyor. PR ve yayın yok; canlı/kalıcı sistem ayarı uygulanmadı.
