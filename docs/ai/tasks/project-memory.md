# İş: Proje hafızası ve çalışma güvenliği

- Güncelleme: 2026-10-08, Europe/Istanbul.
- Branch: `master`; son commit: `bcf285b03b4e3561a3691c4d7d72243186564900`.
- PR: doğrulanamadı; GitHub API bağlantı hatası.
- Hedef: Git deposunda taşınabilir, kanıta dayalı hafıza ve başlangıç/devir kuralları.
- Kapsam: yalnız `AGENTS.md` ve `docs/ai/`; uygulama/canlı ortam değişikliği yok.
- Tamamlanma ölçütü: başlangıç doğrulaması, kuralların birleştirilmesi, iş dizini,
  kararlar, ayrı iş kayıtları, tarihli devir ve son dokümantasyon kontrolü.

## Planlanan / uygulanan

Başlangıç ve üst dizinler kontrol edildi; mevcut AGENTS.md ve docs/ai hafızası
bulunmadı. Yeni AGENTS.md kullanıcı kurallarını tekrarları birleştirerek kaydeder.
Dört ayrı iş kaydı, karar kaydı, kısa durum dizini ve tarihli devir oluşturuldu.

## Doğrulama

Bu oturum: kök/branch/HEAD, Git status, boş index, remote, Python/Linux ortamı,
mevcut kod ve rehber okundu. Kaynak ve paket ağacındaki üç temel dosya `cmp`
ile aynı bulundu. PR sorgusu erişim hatası verdi.

Doküman kontrolleri: yerel Markdown bağlantıları, zorunlu dosyalar, Git ignore
uygunluğu kontrol edildi: 8 kural/hafıza dosyası ve bütün yerel bağlantılar geçti.
Satır sonu/boşluk kontrolleri geçti; `git diff --check` mevcut tracked değişikliklerde
hata vermedi. Başlangıç uygulama diff özeti aynı kaldı (6 dosya, 1826 ekleme / 700 silme). Uygulama testleri yeniden çalıştırılmadı.

## Git / yayın / kalanlar

Hafıza dosyaları yeni ve untracked; stage, commit, push, PR veya canlı yayın yapılmadı.
Başlangıç uygulama değişiklikleri korunuyor. Başka bilgisayara aktarım henüz
kanıtlanmadı; Git'e commit/push için kullanıcı talimatı gerekir.

Sonraki adım: kullanıcı yetkilendirirse yalnız bu hafıza dosyalarını seçerek
Git'e kaydetmek; ardından hedef bilgisayarda devir kontrolünü uygulamak.
