# Güncel durum dizini

Güncelleme: **2026-11-20** (Europe/Istanbul). Bu dosya iş kayıtlarına yönlendirir.

## Doğrulanan çalışma durumu

- Proje: `brother-tarayici` / TMScanner.
- Bu bilgisayardaki kök: `/home/mahmut/Belgeler/brother-tarayici`.
  Başka bilgisayarda bu yolu varsayma; `git rev-parse --show-toplevel` ile doğrula.
- Ortam: Bash; Ubuntu 26.04.1 LTS; Linux 7.0.0-38-generic x86_64; Python 3.14.4. Bu oturum
  workspace-write sandbox içindedir; ağ erişimi kısıtlıdır.
- Branch: `master`.
- Son commit: `bcf285b03b4e3561a3691c4d7d72243186564900` — 2026-06-29,
  `v2.2.0: Dosya Ekle (JPG/TIFF/PNG içe aktar) + toplu PDF/TIFF kaydet`.
- Remote: `origin`, GitHub `mahmutmicoz/tmscanner`.
- Çalışma ağacındaki kaynak sürümü: **3.0.0**. HEAD'deki v2.2.0 ile aynı değildir.
- Başlangıçta index boştu; uygulama geliştirmeleri değiştirilmiş/untracked durumdaydı.
- PR: bilinmiyor. `gh pr list --repo mahmutmicoz/tmscanner --head master --state all`
  sorgusu GitHub API bağlantı hatası verdi; bu sonuç PR olmadığı anlamına gelmez.

## İşler

| İş | Durum | Kayıt |
|---|---|---|
| Git ile taşınabilir proje hafızası | Belgeler oluşturuldu, doğrulama tamamlandı; commit/push yapılmadı | [Proje hafızası](tasks/project-memory.md) |
| Hukuk bürosu arşivi ve tarama altyapısı | Yerel v3.0.0 uygulanmış; sürüm commit edilmemiş | [Büro arşivi](tasks/office-archive.md) |
| Tarama, OCR ve önizleme geliştirmeleri | Çalışma ağacında uygulanmış; 2026-11-20 A4 ve sistem dosya penceresi eklendi | [Tarama ve OCR](tasks/scanning-ocr.md) |
| Modern HTML5/Bootstrap 5 arayüz | 1. aşama uygulandı, 82 test OK; commit yok | [Web arayüz](tasks/web-ui.md) |
| Adalet Eimza çökmesi | Geçici çözüm doğrulandı; kalıcı ayar için kullanıcı onayı bekleniyor | [Eimza sorunu](tasks/adalet-eimza.md) |
| UYAP UDF açma / PDF dönüşümü | Araştırılmış; dönüşüm uygulanmamış | [UDF desteği](tasks/udf-support.md) |

Kararlar: [decisions.md](decisions.md).
Son devir: [2026-11-20 — A4 ve dosya penceresi](handoffs/2026-11-20-a4-dosya-penceresi.md).

## Bu oturumun sınırı

Adalet Eimza 1.0.13 / AKIS kart kontrol süreci incelendi. Geçici, PIN/imzalama
olmayan testlerde AKIS kütüphanesini önden yükleme çözümü doğrulandı.
`tools/adalet-eimza-safe` hazırlandı. TMScanner uygulama kodu değiştirilmedi.
Kalıcı kullanıcı başlatıcısı/servis ayarı ve yeniden başlatma otomatik güvenlik
incelemesi tarafından açık kullanıcı yetkisi bulunmadığı için reddedildi;
kalıcı ayar uygulanmadı, mevcut servis değiştirilmedi. Kullanıcı onayı bekleniyor.

## Sonraki somut adım

Açık onay gelirse yalnız Adalet Eimza kullanıcı başlatıcısı ve servis ek ayarını
uygula, mevcut `pcsc-fix.conf` dosyasını koru. Servisi yeniden başlatıp kart kontrolü
ve çökme yokluğunu doğrula. PIN girme veya belge imzalama kullanıcıya aittir.
Stage/commit/push veya uygulama yayını yapılmadı. Diğer iş kayıtlarını koru.
