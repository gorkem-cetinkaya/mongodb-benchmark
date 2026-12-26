"""İki ölçümün ortak parçaları: geçici veritabanı, veri dosyaları, ortam bilgisi."""
import argparse
import hashlib
import json
import os
import platform
import signal
import statistics
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path

import pymongo


class Invalid(Exception):
    """Ölçülen sürenin anlamı yok: belge sayısı tutmadı ya da veri dosyası bozuk."""


def check(what, found, expected):
    if found != expected:
        raise Invalid(f"{what}: {expected:,} belge bekleniyordu, {found:,} çıktı")


def positive(text):
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError(f"1 ya da daha büyük bir tam sayı olmalı, {text} değil")
    return int(text)


def options(description, sizes, repeat):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--sizes", type=positive, nargs="+", default=sizes, metavar="N",
                        help=f"belge sayıları (varsayılan: {' '.join(map(str, sizes))})")
    parser.add_argument("--repeat", type=positive, default=repeat,
                        help=f"her ölçüm kaç kez yapılsın (varsayılan: {repeat})")
    parser.add_argument("--uri", default="mongodb://127.0.0.1:27017", help="MongoDB adresi (varsayılan: bu bilgisayar)")
    return parser


class Interrupt:
    """
    Ctrl-C süren bir yazmayı kesmez, bitmesini bekler. Kesilen bir yazma sunucuda sürer: veritabanı
    silindikten sonra tamamlanır ve onu yeniden oluşturur. İkinci Ctrl-C beklemez.
    """

    asked = at_once = False

    def __call__(self, signal_number, frame):
        if self.asked:
            self.at_once = True
            raise KeyboardInterrupt
        self.asked = True
        print("Süren işlem bitince duracak. Beklemeden çıkmak için yeniden Ctrl-C.", file=sys.stderr, flush=True)

    def check(self):
        if self.asked:
            raise KeyboardInterrupt


interrupt = Interrupt()


def timed(operation, *arguments):
    """Süresi ölçülen her çağrı buradan geçer. Durma isteğine çağrıdan önce ve sonra bakılır, saat dururken."""
    interrupt.check()
    start = time.perf_counter()
    result = operation(*arguments)
    seconds = time.perf_counter() - start
    interrupt.check()
    return result, seconds


@contextmanager
def temporary_database(uri):
    """Yalnız bu koşuya ait bir veritabanı açar ve sonunda yalnız onu siler. Var olan hiçbir şeye dokunmaz."""
    client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=5000)
    if not client.write_concern.acknowledged:
        sys.exit("Bu adres yazma onayı istemiyor (w=0). Onaylanmayan yazmalar sayılamaz, ölçüm yapılmadı.")
    name = f"benchmark_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}"
    if name in client.list_database_names():
        sys.exit(f"{name} adında bir veritabanı zaten var. Hiçbir şey değiştirilmedi.")
    print(f"Geçici veritabanı: {name}", flush=True)
    before = signal.signal(signal.SIGINT, interrupt)
    unanswered = removed = False
    try:
        yield client[name]
    except pymongo.errors.ConnectionFailure:
        unanswered = True  # yanıtı gelmeyen bir yazma sunucuda sürüyor olabilir
        raise
    finally:
        try:
            client.drop_database(name)
            removed = name not in client.list_database_names()
        finally:
            if not removed or unanswered or interrupt.at_once:
                print(f"{name} sunucuda kalmış olabilir.", file=sys.stderr)
            signal.signal(signal.SIGINT, before)
            client.close()


def data_file(n):
    return Path(f"data_{n}.jsonl")


digests = {}


def batches(n, batch_size):
    """Veri dosyasını gruplar hâlinde okur, bütün belgeleri belleğe almaz. Özet, ölçülen baytların kendisinden çıkar."""
    path, digest, number = data_file(n), hashlib.sha256(), 0
    with path.open("rb") as file:
        while lines := list(islice(file, batch_size)):
            batch = []
            for number, line in enumerate(lines, number + 1):
                digest.update(line)
                try:
                    batch.append(json.loads(line))
                except ValueError:
                    raise Invalid(f"{path}, {number}. satır JSON değil") from None
            yield batch
    if digests.setdefault(path.name, digest.hexdigest()) != digest.hexdigest():
        raise Invalid(f"{path} ölçüm sürerken değişti")


def insert(collection, n, batch_size):
    """Yalnız insert_many çağrılarının süresi. Dosyayı okumak bu süreye girmez."""
    seconds, inserted = 0.0, 0
    for batch in batches(n, batch_size):
        result, elapsed = timed(collection.insert_many, batch)
        seconds += elapsed
        inserted += len(result.inserted_ids)
    check("Eklenen", inserted, n)
    check("Koleksiyondaki", collection.count_documents({}), n)
    return seconds


def summary(times):
    return {"median": statistics.median(times), "min": min(times), "max": max(times), "times": times}


def ask(client, command):
    """Sunucunun kendisi hakkında söylediği. Bunun için yetki gerekebilir, yetki yoksa ölçüm boşa gitmez."""
    try:
        return client.admin.command(command)
    except pymongo.errors.OperationFailure:
        return {}


UNKNOWN = "bilinmiyor"


def write_concern(client):
    """Bir yazmanın ne zaman tamamlanmış sayıldığı süreyi doğrudan değiştirir. Okunamayan ayar tahmin edilmez."""
    hello = client.admin.command("hello")
    alone = "setName" not in hello and hello.get("msg") != "isdbgrid"
    return {
        "asked_in_address": client.write_concern.document or None,
        # Tek başına çalışan bir sunucunun varsayılanı değiştirilemez, sorulamaz da.
        "server_default": {"w": 1} if alone else ask(client, "getDefaultRWConcern").get("defaultWriteConcern", UNKNOWN),
    }


def environment(client):
    return {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mongodb": client.server_info()["version"],
        "storage_engine": ask(client, "serverStatus").get("storageEngine", {}).get("name", UNKNOWN),
        "write_concern": write_concern(client),
        "indexes": "yalnız _id",
        "client": f"{platform.system()} {platform.release()} {platform.machine()}",
        "python": platform.python_version(),
        "pymongo": pymongo.version,
    }


def save(kind, db, opts, result):
    """Sonucu koşunun kendi adıyla yazar. Bağlantı adresi yazılmaz, içinde parola olabilir."""
    interrupt.check()
    content = {"environment": environment(db.client), "data_sha256": digests, "repeat": opts.repeat, **result}
    folder = Path("results")
    folder.mkdir(exist_ok=True)
    path = folder / f"{kind}-{db.name.removeprefix('benchmark_')}.json"
    # Yarım kalan bir dosya sonuç gibi görünmesin diye adını en son alır.
    unfinished = path.with_suffix(".json.part")
    try:
        unfinished.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if path.exists():
            raise FileExistsError(f"{path} zaten var")
        os.replace(unfinished, path)
    finally:
        unfinished.unlink(missing_ok=True)
    print(f"\nSonuçlar: {path}")


def run(main):
    try:
        main()
    except FileNotFoundError as error:
        sys.exit(f"{error.filename} yok. Önce: python generate_data.py")
    except (Invalid, OSError, pymongo.errors.PyMongoError) as error:
        sys.exit(f"HATA: {error}")
    except KeyboardInterrupt:
        sys.exit("Durduruldu, sonuç yazılmadı.")
