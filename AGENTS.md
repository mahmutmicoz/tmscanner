# Proje çalışma kuralları

Bu dosya, proje için otomatik başlangıç talimatıdır. Hafıza belgeleri kendiliğinden
okunmuş sayılmaz; aşağıdaki okuma sırasını her yeni işte uygula.

## Başlangıç

1. Proje kökünü (`pwd`, `git rev-parse --show-toplevel`), ortamı, aktif branch'i,
   son commit'i ve çalışma ağacını doğrula. Başlangıçtaki staged ve unstaged
   değişiklikleri, untracked dosyaları ayrı kaydet.
2. `docs/ai/current-state.md` ve `docs/ai/decisions.md` dosyalarını oku.
   Dizin dosyasında ilgili işe bağlanan `docs/ai/tasks/*.md` kayıtlarını ve
   ilgili son `docs/ai/handoffs/` devir özetini açıkça oku.
3. Hafızayı mevcut branch, Git durumu, kod ve erişilebilen PR durumu ile
   karşılaştır. Çelişkide güncel kanıtı esas al; belirsizliği, eksik dosyayı ve
   erişilemeyen geçmiş/PR bilgisini belirt. Başka bilgisayardan gelen dosyalar
   mevcut kodla doğrulanmadan tamamlanmış sayılmaz.
4. Aktif işi, kapsamını, kalanları ve sıradaki somut adımı kısaca belirt;
   mevcut kullanıcı yetkisi içinde çalışmaya devam et.

## Değişiklik ve yetki sınırları

- Proje hafızası kurulurken uygulama kodunu veya canlı ortamı değiştirme.
  Mevcut konuşma, kod ve Git ile doğrulanan bilgileri kaydet; bilinmeyeni uydurma.
- Başlangıçta mevcut kullanıcı değişikliklerini tespit et. Bunları silme veya
  üzerine yazma. Sahibi bilinmeyen değişiklikleri geri alma, stash etme veya
  kendi commit'ine dahil etme. İlgisiz değişiklikleri işe katma.
- Git güncellemesi öncesinde çalışma ağacını kontrol et. Çakışma veya
  commit edilmemiş değişiklik varken körlemesine pull, reset, clean ya da
  force push yapma.
- Canlıya yayın, veri silme ve geçmişi yeniden yazan Git işlemleri için açık
  kullanıcı talimatı ara. Otomatik commit, push veya yayın yetkisi varsayma.
- Sırf hafızada sonraki iş olarak yazdığı için yeni kapsamı başlatma; güncel
  kullanıcı talimatı ve önceki yetkinin devam edip etmediğini değerlendir.

## Hafızayı sürdürme

- Birden fazla aktif iş varsa her biri için `docs/ai/tasks/` altında ayrı kayıt
  tut. `current-state.md` kısa bir dizin olarak bunlara bağlansın. Bir işin
  özetiyle diğer işin durumunu silme.
- Her iş kaydında güncelleme tarihi, hedef/kapsam, branch, son commit, varsa
  PR bağlantısı (yokluğu doğrulanamadıysa belirsizlik), tamamlanma ölçütü ve
  sıradaki somut adım bulunsun.
- Planlanan, uygulanan, test edilen ve yayınlanan işleri ayır. Eski test
  sonuçlarını güncel doğrulama gibi sunma; komut, sonuç, tarih ve doğrulamanın
  hangi çalışma durumuna ait olduğunu kaydet.
- Her anlamlı çalışma sonunda ilgili iş kayıtlarını ve `current-state.md`
  dizinini güncelle; `docs/ai/handoffs/YYYY-MM-DD-kisa-konu.md` altında tarihli
  devir özeti yaz. Aynı gün farklı işler için ayrı dosya adı kullan.
- Sonda ne değiştiğini, nasıl doğrulandığını, commit/PR durumunu, canlıya yayın
  durumunu, kalanları ve sonraki adımı kaydet. Hafıza dosyalarının Git'e
  eklenme, commit ve push durumunu açıkça bildir.
- Parola, token, `.env` içeriği, gerçek belge içerikleri, kimlik/telefon/adres
  bilgileri ve gereksiz kişisel verileri hafızaya yazma. Kimlik içermeyen
  sentetik örnekler kullan; belgeleri kısa ve güncel tut.

## Projeye özgü başlangıç bilgisi

- Kaynak giriş noktası: `tmscanner.py`; kullanıcı rehberi:
  `docs/HUKUK_BURO_ARSIVI.md`. Ortam veya sürüm için hafızadan tahmin yürütme.
- Testler: `tests/`. GUI testleri çalışan ekran veya Xvfb ister. `DISPLAY`
  tanımlı olması tek başına ekranın erişilebilir olduğunu kanıtlamaz.
- İşletilen büro arşivi ve ayarlar depo dışındadır. Hafıza çalışmasında gerçek
  arşivi açma, dönüştürme veya değiştirme; yalnız kod ve sentetik test kanıtını kullan.
