# Devir: Git ile taşınabilir proje hafızası

Tarih: 2026-10-08 (Europe/Istanbul).
Branch: `master`; HEAD: `bcf285b03b4e3561a3691c4d7d72243186564900`.
PR: doğrulanamadı; GitHub API bağlantı hatası.

## Yapılan

Yeni `AGENTS.md`, `docs/ai/current-state.md`, `decisions.md`, dört ayrı iş kaydı
ve bu devir özeti oluşturuldu. Mevcut AGENTS.md/hafıza bulunmadığı doğrulandı.
Çalışma kuralları kullanıcı talimatlarından tekrarları birleştirerek kaydedildi.

## Doğrulanan mevcut durum

Kaynak v3.0.0, commit v2.2.0; çalışma ağacı kirli, başlangıç index'i boş.
Büro arşivi ve tarama/OCR modülleri var; çok kullanıcılı sunucu/rol sistemi ve
UDF→PDF yok. Yerel v3.0.0 paketi var; uygulama kodu ile paket ağacındaki temel
kaynaklar karşılaştırıldı. Önceki oturumdaki test kanıtları tarihsel olarak ayrıldı.

## Bu oturumun doğrulaması

Dosya okuma, Git/ortam/PR erişim kontrolü, Markdown bağlantıları, Git ignore
uygunluğu, yeni belgelerde satır sonu/boşluk kontrolü ve `git diff --check`.
8 yeni kural/hafıza dosyası ve bütün yerel bağlantılar geçti. Index boş kaldı;
mevcut uygulama diff özeti başlangıçla aynı (6 dosya, 1826 ekleme / 700 silme). Uygulama testleri yeniden çalıştırılmadı.
Uygulama kodu, canlı ortam ve başlangıç kullanıcı değişiklikleri değiştirilmedi.

## Git / yayın / sonraki adım

Hafıza dosyaları untracked; `git add`, commit, push, PR veya yayın yapılmadı.
Git ile diğer bilgisayara ulaşmaları için kullanıcı yetkisiyle seçici commit/push
halen gerekli. Başlangıç uygulama değişikliklerini hafıza commit'ine katma.

Devirde önce [durum dizinini](../current-state.md), [kararları](../decisions.md) ve
ilgili iş kayıtlarını mevcut branch/kod ile karşılaştır. Sonraki uygulama işi
ayrıca yetkilendirilmelidir; bu oturumda yalnız hafıza kurulumuna izin verildi.
