# İş: UYAP UDF açma ve PDF dönüşümü

- Güncelleme: 2026-10-08.
- Branch: `master`; son commit: `bcf285b03b4e3561a3691c4d7d72243186564900`.
- PR: bilinmiyor.
- Hedef: kullanıcı UDF açma/PDF dönüşümü sordu; UYAP evrakı varsayımıyla araştırıldı.
- Kapsam/tamamlanma ölçütü: örnek UYAP UDF'nin metin, tablo, görsel ve sayfa
  düzenini koruyan dönüşümün kaynakla karşılaştırılarak doğrulanması.

## Durum

Araştırma yapıldı; kullanıcıdan örnek belge istendi. Bağımsız UDF okuma/dönüşüm
motoru yazılmadı. Mevcut büro arşivi UDF'yi orijinal dosya olarak saklayabilir;
bu UDF önizlemesi veya PDF dönüşümü değildir. Sistem görüntüleyicisinin UDF
ilişkilendirmesi başka bilgisayarda ayrıca doğrulanmalı.

## Kanıt / kalanlar

Bu oturumda `law_archive_ui.py` dosya türü ve metin çıkarma dalları okundu;
UDF için özel dönüştürücü bulunmadı. UDF dönüşüm testi yok. Gerçek örnek ve
belge türü açıkça doğrulanmadan biçim korunuyor sonucu verilemez. Örnek belgenin
kişisel içeriği hafızaya veya repoya yazılmamalı; sentetikleştirilmiş fixture tercih edilir.

Planlanan sıradaki adım: kullanıcı işi yeniden yetkilendirip örnek sağladığında
formatı/dönüşüm yaklaşımını doğrulamak. Bu hafıza oturumunda uygulama değişikliği yok.
Stage/commit/push/PR/yayın yok.
