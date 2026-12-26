# MongoDB Benchmark Raporu

## 1. Giriş

Bu raporda, MongoDB üzerinde 10 alanlı örnek belgelerle (`field0`…`field9`) **insert**, **update** ve **delete** işlemlerinin farklı ölçeklerdeki (1 000; 10 000; 100 000; 1 000 000; 10 000 000 kayıt) performansını ölçtük. Ayrıca batch size etkisini değerlendirdik.

## 2. Test Metodolojisi

1. **Veri Üretimi**

   * Python + Faker ile `data_{n}.json` dosyaları oluşturuldu.
2. **Benchmark Script’leri**

   * `benchmark.py`: insert / update / delete süreleri, `benchmark_results.json`’a yazıldı.
   * `batch_benchmark.py`: 100, 1000, 5000, 10000 batch boyutlarında insert throughput testleri, `batch_benchmark_results.json`’a yazıldı.
   * `insert` 1 000 belgelik gruplarla, `update` ve `delete` ise bütün belgelere tek komutla (`update_many`, `delete_many`) uygulandı.
3. **Ölçüm Koşulları**

   * Testler yerel bir MongoDB üzerinde, varsayılan ayarlarla yapıldı ve her ölçüm bir kez alındı.
   * Makine ve MongoDB sürümü kaydedilmedi. Bu yüzden süreler başka sonuçlarla değil, kendi aralarında karşılaştırılmalı.
4. **Değerlendirme Kriterleri**

   * Süre (sn)
   * Throughput (işlem/sn)
   * Sürenin belge sayısıyla nasıl büyüdüğü (log-log doğrunun eğimi α)

## 3. Ekleme, Güncelleme ve Silme

### 3.1. Insert Benchmark

![Insert Benchmark (log-log)](images/insert_loglog.png)
**Şekil 1.** Kayıt sayısına göre insert süresi (log-log).

| Kayıt Sayısı | Süre (sn) |
| -----------: | --------: |
|        1 000 |    0.0082 |
|       10 000 |    0.0449 |
|      100 000 |    0.4144 |
|    1 000 000 |    5.4621 |
|   10 000 000 |   90.9152 |

### 3.2. Update Benchmark

![Update Benchmark (log-log)](images/update_loglog.png)
**Şekil 2.** Kayıt sayısına göre update süresi (log-log).

| Kayıt Sayısı | Süre (sn) |
| -----------: | --------: |
|        1 000 |    0.0089 |
|       10 000 |    0.0313 |
|      100 000 |    0.3317 |
|    1 000 000 |    2.9566 |
|   10 000 000 |   31.5511 |

### 3.3. Delete Benchmark

![Delete Benchmark (log-log)](images/delete_loglog.png)
**Şekil 3.** Kayıt sayısına göre delete süresi (log-log).

| Kayıt Sayısı | Süre (sn) |
| -----------: | --------: |
|        1 000 |    0.0072 |
|       10 000 |    0.0198 |
|      100 000 |    0.1830 |
|    1 000 000 |    1.8106 |
|   10 000 000 |   19.7777 |

### 3.4. Üç İşlemin Karşılaştırması

![Insert/Update/Delete Karşılaştırma (log-log)](images/crud_compare.png)
**Şekil 4.** Tek grafikte Insert, Update ve Delete sürelerinin log-log karşılaştırması.

### 3.5. Throughput (ops/s)

![Throughput vs Kayıt Sayısı](images/throughput.png)
**Şekil 5.** Kayıt sayısına göre her işlem türünün saniyedeki ortalama işlem hacmi.

### 3.6. Bar Chart ile Süre Karşılaştırması

![Insert/Update/Delete çubuk grafiği (lineer)](images/crud_barchart.png)
**Şekil 6.** Lineer eksende sürelerin yan yana çubuk grafiği.

## 4. Batch Size Etkisi

### 4.1. Süre vs Batch Boyutu

![Batch Boyutuna Göre Süre](images/batch_time.png)
**Şekil 7.** 100–10 000 arası batch boyutlarında 100 000 kayıt ekleme süresi (log-x).

| Batch Boyutu | Süre (sn) |
| -----------: | --------: |
|          100 |    0.6562 |
|        1 000 |    0.4115 |
|        5 000 |    0.4135 |
|       10 000 |    0.4301 |

### 4.2. Throughput vs Batch Boyutu

![Batch Boyutuna Göre Throughput](images/batch_throughput.png)
**Şekil 8.** 100 000 kayıt ekleme sırasında batch boyutunun throughput’a etkisi (log-x).

## 5. Büyüme Hızı

Sürelerin log-log grafiğine çizilen doğrunun eğimi α. Eğim 1 ise belge sayısı on katına çıkınca süre de on katına çıkar. Bu eğimler beş tekil ölçümden hesaplandı, algoritmanın karmaşıklığını kanıtlamaz.

| Operasyon | Eğim α |
| --------: | -----: |
|    Insert |   1.02 |
|    Update |   0.91 |
|    Delete |   0.88 |

## 6. Sonuç ve Öneriler

* 100.000 belgeye kadar üç işlem de yarım saniyenin altında, on milyon belgede 20 ile 91 saniye arasında sürdü.
* 10.000 belgeden başlayarak en hızlı işlem silme, en yavaş işlem ekleme oldu.
* 100 belgelik gruplar belirgin biçimde daha yavaştı (0,66 saniye). 1.000, 5.000 ve 10.000 belgelik gruplar birbirine çok yakın (0,41 ile 0,43 saniye). Tek koşudan aralarında en iyisi seçilemez.
* Paralel yazma, farklı indeksler ve WriteConcern ayarları ölçülmedi.
