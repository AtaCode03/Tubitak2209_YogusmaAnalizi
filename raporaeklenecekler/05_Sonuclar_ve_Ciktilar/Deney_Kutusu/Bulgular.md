# Deney kutusu bulguları

Durum: 23 Aralık 2026. Kaynak: `published/experiments.sqlite3` içindeki 15 deney. Tablo numaraları `Tablolar.md` dosyasına aittir.

## Rapora aktarılabilecek metin

### Özet

Üç senaryonun her birinde üçer olmak üzere dokuz deneme yapılmıştır (kontrol #5, #6, #7; kapak #9, #10, #12; ılık ürün #13, #14, #15). Sistem gerçek sensörlerle ölçüm almış, verileri kaydetmiş ve canlı tahmin üretmiştir. Altı kapak açılmasının tamamında DPU yaklaşık bir dakika içinde 3,3–16,0 °C düşmüştür. Kayıt süreleri başvuruda öngörülen süreleri karşılamadığından ve risk olayı gözlenmediğinden yöntemlerin erken uyarı başarısı değerlendirilememiştir.

### Kapsam

Başvuruda her senaryodan üç, toplam dokuz ana deneme planlanmıştı. Proje ekibi yeni deney yapmama ve raporu mevcut 15 kayıtla tamamlama kararı almıştır. Mevcut kayıtlar ana deneme koşullarını sağlamadığından deney kutusu çalışması ön deneme olarak sunulmaktadır. Bu bölümde sistemin gerçek sensörlerle çalışması ve DPU'nun kapak açılması ile ılık ürün eklenmesine verdiği tepki gösterilir; yöntemlerin erken uyarı başarısı hakkında sonuç bildirilmez. Kapsam deneyler tamamlandıktan sonra daraltılmıştır, uygunluk koşulları ve risk tanımı değiştirilmemiştir.

### Deneylerin uygunluğu

17–21 Aralık 2026 tarihlerinde 15 deney kaydı açılmıştır. İki kayıtta (#8 ve #11) hiç ölçüm yoktur. İlk dört kayıt ön denemedir. Kalan dokuz kaydın hiçbiri başvuruda ana denemeler için aranan, işlemden önce en az 15 dakika kesintisiz ölçüm ve işlemden sonra en az 20 dakika kayıt koşullarını birlikte sağlamamıştır. Kapak ve ılık ürün denemelerinde işlem öncesi kesintisiz süre en fazla 6,8 dakika, işlem sonrası süre en fazla 16,9 dakikadır. Bu nedenle senaryo başına hedeflenen üç bağımsız tekrar tamamlanamamıştır; uygun ana deneme sayısı her senaryoda sıfırdır (Tablo 1).

Kapak açık kalma süreleri 19 ile 119 saniye arasında değişmiş, 15 saniyelik hedef tutturulamamıştır. Ilık ürün denemelerinde kapağın açılış ve kapanış zamanları ile eklenen elmanın başlangıç sıcaklığı kaydedilmemiştir. #7 numaralı deney kontrol denemesidir; kayıt açılırken senaryo yanlışlıkla kapak açılması seçilmiştir ve sonuçları kontrol grubunda verilmiştir. Böylece ana deneme amacıyla üç kontrol kaydı (#5, #6 ve #7) alınmıştır, ancak en uzun kesintisiz bölümleri 16,0, 18,2 ve 17,3 dakikadır; üçü de 35 dakikalık koşulu sağlamamıştır.

### Risk olayları

Deneylerin hiçbirinde en az 120 saniyeye yayılan negatif DPU dizisi gözlenmemiştir. Tek negatif bölüm #12 deneyindedir: DPU, kapağın ikinci kez açılmasından 53 saniye sonra, 22:36:21'de (TR) sıfırın altına inmiş ve kayıttaki son ölçüme kadar 70 saniye boyunca negatif kalmıştır. En düşük değer −2,89 °C'dir. Son ölçümde DPU −1,77 °C olduğundan bu bölüm kendiliğinden sona ermemiş, kaydın bitmesiyle kesilmiştir. 120 saniyelik koşulun sağlanıp sağlanmayacağı bu veriden belirlenemez; bölüm risk olayı sayılmamıştır (Tablo 2 ve 3). Ölçüm bulunan diğer 12 deneyde DPU en düşük 4,42 °C olmuştur.

### Yöntemlerin karşılaştırılması

Eşik yöntemi 100, doğrusal eğim 14, Random Forest 41 karar üretmiştir. Bu 155 kararın tamamı "risk yok" yönündedir ve hiçbir yöntem uyarı vermemiştir. Başvurudaki ortak değerlendirme adımı, hem 15 dakikalık geçmişin dolmuş olmasını hem de tahmin süresi ile onu izleyen 120 saniyelik ölçümün eksiksiz bulunmasını gerektirir. Kayıtlar kısa olduğundan 5, 10 ve 15 dakikalık sürelerin hiçbirinde ortak adım oluşmamıştır. Bu nedenle TP, FP, FN ve TN sayıları sıfırdır; kesinlik, duyarlılık, F1, önceden uyarılan olay oranı ve erken uyarı süresi hesaplanamamıştır (Tablo 4). Sıfır yanlış alarm, yöntemlerin başarısı olarak yorumlanamaz.

Ortak koşul dışında, referans etiketi belirlenebilen 26 eşik ve 6 Random Forest kararının tamamı "risk oluşmadı" etiketiyle uyumludur. Doğrusal eğim kararlarının hiçbirinin etiketi belirlenememiştir (Tablo 5 ve 7). Bu sayılar pozitif örnek içermediği için yöntemlerin riski önceden belirleme başarısını göstermez.

#12 deneyi yöntem tasarımı açısından bir sınırı göstermektedir. Kapak açılmadan önceki son karar adımı 22:35:00'dedir ve o sırada DPU 13 °C'nin üzerindedir. DPU, bir sonraki 150 saniyelik adımdan önce sıfırın altına inmiştir. Kapak açılmasından sonraki bozulma karar adımları arasında kaldığından hiçbir yöntemin uyarı üretme fırsatı olmamıştır.

### Senaryolar

Kontrol denemelerinde DPU en düşük 6,90 °C, ılık ürün denemelerinde 4,42 °C, kapak denemelerinde −2,89 °C olmuştur. Ön denemeler dışındaki altı kapak açılmasının tamamında DPU 33–63 saniye içinde en düşük değerine inmiş, düşüş 3,27 ile 16,00 °C arasında olmuştur. Üç ılık ürün denemesinde düşüş 2,59, 2,76 ve 4,35 °C'dir. #13'teki 4,35 °C'lik düşüş üründen yaklaşık 4 dakika sonra, nedeni kayıtlardan belirlenemeyen ani bir değişimle oluştuğundan doğrudan ürüne bağlanamaz (Tablo 9, Grafik 2 ve 3). Ön denemelerden #3'te kapak açılmasının ardından düşüş görülmemiştir. Başlangıç koşulları denemeler arasında farklı olduğundan bu değerler senaryoların etkisini nicel olarak karşılaştırmak için kullanılmamıştır; Tablo 9 betimseldir. Üç senaryonun hiçbirinde başarı ölçütü hesaplanamamıştır (Tablo 6).

### Sonuç

Mevcut kayıtlar ölçüm, kayıt ve canlı tahmin akışının çalıştığını, kapak açılmasının DPU'yu yaklaşık bir dakika içinde belirgin biçimde düşürebildiğini göstermektedir. Yöntemlerin erken uyarı başarısını sınamaya yetmemektedir. Bu bulgu ana hipotezi desteklemez veya çürütmez; hipotez deney kutusunda sınanamamıştır.

## Ticari depo verisi (deney kutusundan ayrı)

Bağımsız T5 testi yapılmamıştır; depoda T5 sonucu yoktur. Başvuruda bu test, asgari müdahale süresinin beş tekrarla ölçülmesinden ve ayarların sabitlenmesinden sonra planlanmıştı. Bu adımlar yapılmadığından rapordaki yöntem karşılaştırması T4 doğrulama sonuçlarıyla sınırlıdır.

Aşağıdaki değerler T4 doğrulamasına aittir, bağımsız test sonucu değildir. Kaynak: `03_Tablolar_ve_Kanitlar/Adim_06_T4_parametre_aramasi.json`.

| Tahmin süresi (dk) | Yöntem | TP | FP | FN | Kesinlik | Duyarlılık | F1 |
|---|---|---|---|---|---|---|---|
| 5 | Güvenlik paylı eşik | 47 | 10289 | 1 | 0,005 | 0,979 | 0,009 |
| 5 | Doğrusal eğim | 8 | 426 | 40 | 0,018 | 0,167 | 0,033 |
| 5 | Random Forest | 0 | 0 | 48 | hesaplanamadı | 0,000 | 0,000 |
| 10 | Güvenlik paylı eşik | 92 | 10204 | 3 | 0,009 | 0,968 | 0,018 |
| 10 | Doğrusal eğim | 18 | 956 | 77 | 0,018 | 0,189 | 0,034 |
| 10 | Random Forest | 0 | 0 | 95 | hesaplanamadı | 0,000 | 0,000 |
| 15 | Güvenlik paylı eşik | 137 | 10116 | 6 | 0,013 | 0,958 | 0,026 |
| 15 | Doğrusal eğim | 33 | 1270 | 110 | 0,025 | 0,231 | 0,046 |
| 15 | Random Forest | 1 | 1 | 142 | 0,500 | 0,007 | 0,014 |

Ayarlar aynı T4 verisi üzerinde seçildiği için bu değerler bağımsız başarı kanıtı sayılmaz. T4'te üç yöntemin F1 skoru da düşüktür. Seçilen Random Forest modelleri 5 ve 10 dakikada hiç uyarı üretmemiştir.

## Uygulanan kurallar ve yorum kararları

- Olay, etiket, ortak adım ve yanlış alarm kuralları başvurunun 2.4.3 ve 2.10 bölümlerinden alınmıştır. Yalnız veritabanındaki tahminler kullanılmıştır; model eğitilmemiş, ayar seçilmemiştir. Kayıtlı ayarlar T4'te seçilenlerle aynıdır.
- İzin verilen boşluk, medyan ölçüm aralığının iki katıdır. Tek paket kaybı tam 20 saniyelik aralık oluşturduğundan, alış zamanındaki mikrosaniyelik oynama için %5 pay eklenmiştir. Pay kaldırıldığında etiketi belli eşik kararı 26'dan 7'ye iner; risk olayı ve ortak adım sayısı yine sıfırdır (Tablo 8).
- "Geçersiz paket" ve "ESP32 yeniden başladı" olayları ölçüm dizisini keser. "Eksik paket" ve "Veri kesintisi" olaylarının etkisi zaman boşluğuyla ölçülür.
- #1–#4'ün ön deneme, #7'nin kontrol denemesi olduğu proje ekibince 22 Aralık 2026'da doğrulanmıştır. Bu bilgi betikte `PILOTS` ve `CONFIRMED_SCENARIOS` olarak tutulur; veritabanındaki özgün senaryo değiştirilmemiştir ve Tablo 1'de ayrıca gösterilir.
- Kontrol denemelerinde başlangıç işareti olmadığından 15 + 20 = 35 dakikalık kesintisiz kayıt aranmıştır.
- Kapağın kapanması ve ürünün çıkarılması açılış ve ekleme türüyle kaydedilmiştir. Betik bunları notlardan ayırır; veritabanı değiştirilmemiştir. #10'daki üç saniye arayla girilen iki açılış tek açılış sayılmıştır.
- #6'nın ilk dakikasında ve #13'te ürün eklendikten yaklaşık 4 dakika sonra, kayıtlı bir işlemle eşleşmeyen ani DPU düşüşleri vardır. Nedenleri kayıtlardan belirlenemez.
- Bir eşik kararı (#4, 15:50:00 TR) 29 saniyelik ölçümle üretilmiştir. Başvurunun sınırı 20 saniyedir; canlı yazılım 60 saniyeye kadar izin verir. Bu karar değerlendirmeye girmemiştir.
- Asgari müdahale süresi ölçülmediğinden bu süreyi sağlayan uyarı oranı hesaplanamaz. Uyarı olmadığı için gösterim gecikmesi de hesaplanamaz.
- Sonuçlar sensörlerden hesaplanan risk koşullarını temsil eder, fiziksel damlacık oluşumunu doğrulamaz.

## Sonraki çalışmalar için öneriler

Aşağıdakiler bu raporun kapsamında yapılmayacaktır. Çalışma sürdürülürse gerekir.

1. Asgari müdahale süresini beş kez ölçüp model ve ayarları sabitlemek, bütün ana denemelerde seçilen tek tahmin süresini kullanmak.
2. İşlemden önce en az 15, sonra en az 20 dakika kesintisiz kayıt almak. Birkaç dakika pay bırakmak ortak adım sayısını artırır.
3. DPU negatifken kaydı kapatmamak.
4. Kapağı 15 saniye açık tutmak ve her denemede tek işlem uygulamak. Açılışı, kapanışı, ürün eklenmesini ve kontrol başlangıcını kendi olay türleriyle kaydetmek.
5. Eklenen elmanın sıcaklığını, buzlu şişelerin yenilendiğini ve başlangıç koşullarını deney notuna yazmak.

## Yeniden üretme

Proje kökünden:

```powershell
.\.venv\Scripts\python.exe -m offline.report_experiments
.\.venv\Scripts\python.exe -m unittest tests.test_report_experiments
```

Kod: `offline/report_experiments.py`. Betik veritabanını salt okunur açar ve çalışmadan önceki ve sonraki SHA-256 özetlerini karşılaştırır. Özet ve tutarlılık denetimleri `analiz_ozeti.json`, her karar adımı `09_karar_adimlari.csv` dosyasındadır. Bu metin elle yazılmıştır; yeni deney eklendiğinde güncellenmelidir.
