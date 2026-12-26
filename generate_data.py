"""Ölçümlerde kullanılan örnek belgeleri üretir: her satırda 10 alanlı bir JSON belgesi."""
import argparse
import json
import os
import time

from faker import Faker

from common import positive


def document(fake):
    return {f"field{i}": fake.random_int(0, 1_000_000) if i % 2 == 0 else fake.word() for i in range(10)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=positive, nargs="+", default=[1_000, 10_000, 100_000], metavar="N",
                        help="belge sayıları (varsayılan: 1000 10000 100000)")
    opts = parser.parse_args()

    for n in opts.sizes:
        fake = Faker()
        fake.seed_instance(n)  # aynı sayı her zaman aynı belgeleri verir
        filename, start = f"data_{n}.jsonl", time.perf_counter()
        # Yarıda kalan bir dosya tam bir dosya gibi görünmesin diye adını en son alır.
        with open(filename + ".part", "w", encoding="utf-8") as file:
            for _ in range(n):
                file.write(json.dumps(document(fake), ensure_ascii=False) + "\n")
        os.replace(filename + ".part", filename)
        print(f"{filename}: {n:,} belge, {time.perf_counter() - start:.2f} sn")


if __name__ == "__main__":
    main()
