# MongoDB Benchmark

MongoDB'ye belge ekleme, güncelleme ve silme sürelerini ve ekleme sırasında grup büyüklüğünün etkisini ölçen betikler. Okuma ölçülmüyor.

**Betikler var olan veriye dokunmaz.** Her koşu `benchmark_<tarih>_<rastgele>` adında geçici bir veritabanı açar, yalnız ona yazar ve sonunda yalnız onu siler. Ctrl-C ile durdurulursa önce süren yazmanın bitmesini bekler, sonra yine siler. Her ölçümden sonra kaç belgenin gerçekten eklendiği, güncellendiği ve silindiği kontrol edilir. Sayı tutmazsa betik hata verir ve sonuç yazmaz.

Beklemesinin nedeni şu: yarıda kesilen bir yazma sunucuda sürer, silinen veritabanını da yeniden oluşturur. İkinci Ctrl-C beklemeden çıkar. O zaman, betik başka bir yolla sonlandırılırsa ya da bağlantı koparsa geçici veritabanı sunucuda kalabilir. Adı koşunun başında ekrana yazılır.

## Kurulum

Çalışan bir MongoDB ve Python 3.11 ya da yenisi gerekir. MongoDB yoksa Docker ile geçici bir tane açılabilir:

```bash
docker run --rm -d --name benchmark-mongo -p 127.0.0.1:27017:27017 mongo:8.0
```

```bash
git clone https://github.com/gorkem-cetinkaya/mongodb-benchmark.git
cd mongodb-benchmark
python3 -m venv bm-env
source bm-env/bin/activate   # Windows: .\bm-env\Scripts\activate
pip install -r requirements.txt
```

## Kullanım

1. Örnek belgeleri üretin. Varsayılan 1.000, 10.000 ve 100.000 belge. Aynı sayı her zaman aynı belgeleri verir.
   ```bash
   python generate_data.py
   ```
2. Ekleme, güncelleme ve silme sürelerini ölçün.
   ```bash
   python benchmark.py
   ```
3. Farklı grup büyüklüklerini karşılaştırın.
   ```bash
   python batch_benchmark.py
   ```

`benchmark.py` her ölçümü beş kez, `batch_benchmark.py` sekiz kez yapar. Sekiz turda sıra her seferinde kayar, böylece her grup büyüklüğü her sırada iki kez ölçülür. İlk yazma ısınma sayılır ve ölçüme girmez.

Ortanca, en kısa ve en uzun süre `results/` klasörüne yazılır. Yanında MongoDB sürümü, yazma onayı, tekrar sayısı, turların sırası, kaç çağrı yapıldığı ve ölçülen verinin özeti (SHA-256) durur. Adreste istenen yazma onayı ile sunucunun varsayılanı ayrı yazılır, varsayılan okunamıyorsa “bilinmiyor” yazar. Bağlantı adresi yazılmaz.

10.000'den az belgeyle büyük gruplar arasındaki fark ölçülemez: 2.000 belge 5.000'lik grupta da 10.000'lik grupta da tek çağrıda gider.

Büyük sayılar isteğe bağlı. On milyon belge için dosya yaklaşık 2 GB tutar:

```bash
python generate_data.py --sizes 1000000 10000000
python benchmark.py --sizes 1000000 10000000 --repeat 1
```

Başka bir sunucu için `--uri`, tekrar sayısı için `--repeat` kullanılır.

## İlk ölçümün sonuçları

Bu tablolar betiklerin ilk sürümüyle alındı: yerel bir MongoDB'de tek koşu. Ortam bilgisi kaydedilmedi, işlenen belge sayısı doğrulanmadı. Süreler bu yüzden başka ölçümlerle değil, yalnız kendi aralarında karşılaştırılabilir.

| Kayıt Sayısı | Insert Süre (sn) | Update Süre (sn) | Delete Süre (sn) |
| -----------: | ---------------: | ---------------: | ---------------: |
|        1 000 |           0.0082 |           0.0089 |           0.0072 |
|       10 000 |           0.0449 |           0.0313 |           0.0198 |
|      100 000 |           0.4144 |           0.3317 |           0.1830 |
|    1 000 000 |           5.4621 |           2.9566 |           1.8106 |
|   10 000 000 |          90.9152 |          31.5511 |          19.7777 |

100.000 belge, farklı grup büyüklükleri:

| Batch Boyutu | Süre (sn) |
| -----------: | --------: |
|          100 |    0.6562 |
|        1 000 |    0.4115 |
|        5 000 |    0.4135 |
|       10 000 |    0.4301 |

1.000 ve 5.000 belgelik gruplar arasındaki fark 0,002 saniye. Tek koşudan hangisinin daha iyi olduğu çıkmaz.

Ham süreler `benchmark_results.json` ve `batch_benchmark_results.json` dosyalarında, grafikler [REPORT.md](./REPORT.md) içinde.

## Testler

Testler Docker ister. Kendi MongoDB 8.0 sunucularını boş bir portta açar ve sonunda kapatırlar. Sizin MongoDB'nize bağlanmazlar, onlara bir adres de verilemez.

Bu sunucuya önce birinin verisi olabilecek üç şey konur: eski sürümün sildiği koleksiyon, aynı veritabanında başka bir koleksiyon ve içi boş ama indeksi olan bir koleksiyon. Her testten sonra, betik başarılı da olsa yarıda da kalsa, sunucudaki bütün belgeler ve indeksler öncekiyle karşılaştırılır. Bir test sunucuya bir yazmayı bekletir ve Ctrl-C'yi tam o sırada gönderir. Bir başkası sonucun yazılmasını yarıda keser ve geride bozuk bir dosya kalmadığına bakar. GitHub aynı testleri her gönderimde çalıştırır.

```bash
python -m unittest discover tests
```

## Lisans

Kod [MIT lisansı](./LICENSE) ile kullanılabilir.
