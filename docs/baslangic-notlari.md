# 4 Aralık 2026 başlangıç notları

SENG 461 Akıllı Ders Asistanı projesi, öğrencilerin ders notlarını özetlemesine, notlara dayalı soru sormasına ve quiz ile sınava hazırlanmasına yardımcı olur. Ekip, paylaşılan yerel StudyDemo prototipinin üzerine devam etmeyi planlıyor.

## Başlangıç durumu

GitHub deposunda başlangıç noktası, Sıla’nın README’yi eklediği `2f47754` commit’i. Paylaşılan yerel StudyDemo kopyası Git geçmişi içermiyor. Prototipi hazırlayan arkadaşın özgün Git geçmişi varsa kaynak aktarımında korunacak. İlk kaynak aktarımı PR’ında prototipin katkı sahipleri ve ekibin devraldığı kapsam belirtilecek.

## Yerel testler

| Akış | 4 Aralık sonucu |
|---|---|
| Açılış, kayıt, giriş ve ders oluşturma | Ana sayfa HTTP 200 döndürdü. Test hesabı giriş yaptı ve ders oluşturdu. |
| PDF yükleme ve görüntüleme | Örnek PDF kaydedildi, metni çıkarıldı ve dosya açıldı. Geçersiz PDF reddedildi. |
| Özet ve soru-cevap | Örnek PDF ile canlı Gemini çağrıları başarılı oldu. Türkçe özet üretildi ve soru için beklenen kavram döndü. |
| Quiz ve puanlama | Beş soru oluşturuldu. Dört doğru cevap gönderildiğinde sonuç 4/5 oldu. |

Testlerde yapay bir ders notu ve ayrı bir test veritabanı kullanıldı.

## İlk dört geliştirme işi

| Sorumlu | İş ve tamamlanma ölçütü | PR hedefi |
|---|---|---|
| Rümeysa | Yazılı notu doğru derse kaydet. Boş girişi doğrula, mevcut PDF'leri aç ve iki materyal türünü yapay zekâ akışlarına bağla. | 9 Aralık |
| Sıla | PDF ve yazılı not için Türkçe özet ve soru-cevap üret. Takip sorusunu ve cevabı kaynakta bulunmayan soruyu test et. | 11 Aralık taslak, 15 Aralık inceleme |
| Ebrar | Geçersiz quiz yanıtına sınırlı yeniden deneme ekle. Soru sayısını, seçenekleri ve sonuç puanını doğrula. | 11 Aralık taslak, 14 Aralık inceleme |
| Elif | Yazılı not girişini ve görüntüleme ekranını tamamla. Boş metin ve geçersiz PDF durumlarını test et, kullanım adımlarını README'ye ekle. | 11 Aralık ekran PR'ı, 16 Aralık README PR'ı |

## Ekip takvimi

- **7 Aralık** Prototip aktarımı için başlangıç PR'ı ve dört ekip görevi.
- **7, 9, 11, 14, 16 ve 18 Aralık** Her üye kendi dalında o gün yaptığı somut değişikliği commit'ler. Rümeysa'nın hazırlık commit'i 4 Aralık'tadır.
- **18 Aralık** Temiz kurulum, PDF ve yazılı not ile demo, GitHub geçmişi kontrolü ve teslim hedefi.
- **20 Aralık** Son tarih.

İşi yapan kişi PR'ı açar. Rümeysa PR'ları inceler ve `main` dalına birleştirir. Rümeysa'nın PR'larını Sıla inceler. Gemini anahtarı yerel `.env` dosyasında tutulur.
