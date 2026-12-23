# Mevcut deneylerin keşifsel değerlendirmesi

Dokuz senaryo kaydındaki tahminler, herhangi bir negatif DPU başlangıcını olay kabul eden alternatif tanımla değerlendirildi. İşlem sonrası takip için 15 dakika seçeneği ayrıca incelendi. Bu seçimler deneyler sonrasında yapıldı. Ana başvurudaki 120 saniyelik olay ölçütü değişmedi.

| Ufuk | Yöntem | N | TP | TN | FP | FN | Doğruluk | F1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 5 dk | Güvenlik paylı eşik | 12 | 0 | 12 | 0 | 0 | %100,0 | — |
| 5 dk | Doğrusal eğim | 0 | 0 | 0 | 0 | 0 | — | — |
| 5 dk | Random Forest | 8 | 0 | 8 | 0 | 0 | %100,0 | — |
| 10 dk | Güvenlik paylı eşik | 13 | 0 | 12 | 0 | 1 | %92,3 | 0.0 |
| 10 dk | Doğrusal eğim | 0 | 0 | 0 | 0 | 0 | — | — |
| 10 dk | Random Forest | 5 | 0 | 4 | 0 | 1 | %80,0 | 0.0 |
| 15 dk | Güvenlik paylı eşik | 2 | 0 | 2 | 0 | 0 | %100,0 | — |
| 15 dk | Doğrusal eğim | 0 | 0 | 0 | 0 | 0 | — | — |
| 15 dk | Random Forest | 0 | 0 | 0 | 0 | 0 | — | — |

N, gelecekteki tahmin aralığı kesintisiz gözlenebilen kayıtlı karar sayısıdır. Yöntemlerin N değerleri farklıdır. Sonuçlar doğrudan üstünlük karşılaştırması sağlamaz. Boş paydalı metrikler çizgiyle gösterilir. Pozitif tahmin olmadığı için kesinlik hesaplanamaz. 10 dakikada görülen bir negatif başlangıç, 120 saniyelik olayın doğrulandığı anlamına gelmez.

Senaryo bazlı değerler ve etiketsiz takip sayıları için tahmin_metrikleri.csv dosyasına bakınız.
