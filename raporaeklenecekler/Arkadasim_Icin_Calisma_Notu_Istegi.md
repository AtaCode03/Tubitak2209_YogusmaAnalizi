# Arkadaşım için çalışma notu isteği

Hocanın karşısına çıkmadan önce bu projeyi baştan sona anlatabileceğimiz Türkçe bir çalışma notu hazırlar mısın? GitHub deposunu ve raporaeklenecekler klasörünü okuyarak ilerle. Her iddiayı dosya veya tabloyla ilişkilendir. Önce kısa anlatım, sonra ayrıntı, en sonda hocanın sorabileceği sorular ve cevaplar olsun.

## Proje
- Amaç, yoğuşma riskinin neden oluştuğu, çiğ noktası, bağıl nem, yüzey ve ortam sıcaklığı, DPU = yüzey sıcaklığı - çiğ noktası. DPU sıfıra yaklaştığında ne olur, negatif değer ne anlama gelir? Risk ölçütü ile fiziksel damlacık gözlemi arasındaki farkı anlat.
- ESP32, SHT31, DS18B20, bağlantılar, 3D stand, örnekleme ve seri veri akışı, SQLite, Streamlit, canlı izleme ve kayıt oynatma. Kartların ve müdahale kayıtlarının kullanımını açıkla.
- Eşik, doğrusal eğim ve Random Forest nasıl çalışır? Girdiler, geçmiş pencere, 5/10/15 dk tahmin ufku, 150 sn karar adımları, eğitim ve doğrulama ayrımını kod ve yapılandırmadan kontrol et. Tahmin ufku ile geçmiş pencerenin farkını örnekle anlat.

## Veri kaynakları ve deneyler
- Mendeley Data v2 kaydını incele https://data.mendeley.com/datasets/h4sghvyjyt/2 DOI 10.17632/h4sghvyjyt.2 . Almanya yakınında 50 tonluk ticari elma soğuk odası, 2024/25 kışı, dört test, her testte 10–17 kutuda STS35 ve SHT45 sensör çiftleri, havalandırma süresi ve soğutma set değeri değişimleri, iki testte kontrollü atmosfer. Hangi değişkenler ölçülmüş, çiğ noktası nasıl hesaplanıyor, CC BY 4.0 atfı nasıl verilir? T1–T4/T5 ayrımını projedeki belgelerden doğrula. Ticari depo ile kendi deney kutusu verilerini ayır.
- T4 ayar seçimi sonuçlarını Adim_06_T4_parametre_aramasi.json ve Deney_Kutusu/Bulgular.md üzerinden açıkla. Bağımsız T5 testinin yapılmadığını belirt. Üç yöntemin TP, TN, FP, FN, doğruluk, kesinlik, duyarlılık, F1 ve erken uyarı süresi kavramlarını formüller ve küçük örneklerle anlat.
- Deney kutusu #5–7 kontrol, #9/10/12 kapak, #13–15 ılık ürün. İlk dört ön deneme, #8 ve #11 ölçümsüz. Müdahaleler, DPU değişimleri, kayıt süreleri ve kesintileri tablolarla açıkla. #12'de 70 sn negatif bölüm ve -2,89 °C minimumun kaydın bitişiyle kesildiğini, 120 sn olayın doğrulanmadığını belirt.
- Kesifsel_Duyarlilik_0sn_15dk klasöründeki Deney_Sonuclari.md ve tahmin_metrikleri.csv dosyalarını kullan. 15 dk takip ve 0 sn negatiflik sonradan yapılan keşifsel değerlendirmedir. 5 dk eşik %100 ve RF %100, 10 dk eşik %92,3 ve RF %80, F1 her ikisinde 0, 15 dk eşik %100 ama yalnız 2 etiketli karar. Doğrusal eğimde etiketli karar yok. Örnek sayıları farklı, pozitif uyarı yok ve bazı metrikler tanımsız. Bunları bağımsız başarı veya yöntem üstünlüğü diye sunma. 120 sn ana ölçütünü ayrı tut.
- Başvuruyla gerçekleşen çalışmanın farklarını ve sınırlılıkları anlaşılır biçimde açıkla. Uydurma sonuç veya kayıtsız müdahale ekleme.

## Sunum
3–5 dakikalık anlatım metni, demo sırası, önemli dosyalar, 15 olası hoca sorusu ve kısa cevapları hazırla. Kaynakça ve veri lisansını ekle. Sayılar için ilgili tabloya bağlantı ver.
