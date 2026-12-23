# Keşifsel tahmin metrikleri

İşlem sonrası takip için 15 dakika alternatifi değerlendirilmiştir. Tahmin etiketinde herhangi bir negatif DPU başlangıcı kullanılmıştır (0 sn). Bu eşik deneyler sonrasında seçilmiştir. Başvurudaki 120 saniyelik risk tanımı korunur.

Metrikler kayıtlı kararlar üzerinden, tahmin anında DPU pozitifken ve tüm tahmin ufku kesintisiz gözlenebildiğinde hesaplanır. Süresi eksik takipler etiketsizdir. Yöntemlerin örnek sayıları farklı olabilir. Bu tablo bağımsız veya eşleştirilmiş yöntem karşılaştırması değildir. Dokuz deneme grubu 5, 6, 7, 9, 10, 12, 13, 14 ve 15 numaralı kayıtları içerir. Tüm kayıtlar ön denemeleri de içerir. Boş metrik paydanın sıfır olduğunu gösterir.

Yeniden üretme: `python -m offline.report_exploratory_metrics`
