# Tahmin süresi ve geçmiş penceresi

Arayüzde seçilen 5, 10 veya 15 dakikalık tahmin süresi üç yöntem için ortaktır. Örneğin 10 dakika seçilirse her yöntem sonraki 10 dakikada risk olayı başlayıp başlamayacağını değerlendirir.

Geçmiş penceresi ayrı bir parametredir ve T4 doğrulamasında yöntem bazında seçilir. 10 dakikalık ayarlarda doğrusal eğim 15 dakikalık, Random Forest 5 dakikalık geçmiş kullanır. Eşik yöntemi güncel DPU değerini kullanır.

Kartlarda gösterilen 10 dakika ileriye yönelik tahmin süresidir. Geçmiş penceresinin dolmasını beklemek risk olmadığı anlamına gelmez.

Başvuruya göre risk olayı, DPU değerinin en az 120 saniyeye yayılan geçerli bir ölçüm dizisi boyunca negatif kalmasıdır. #12 deneyinde 22:36:21–22:37:31 TR arasındaki 70 saniyelik negatif bölüm bu koşulu karşılamaz.
