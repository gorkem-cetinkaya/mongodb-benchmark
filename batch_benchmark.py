"""Aynı belgeleri farklı büyüklükte gruplarla ekler ve süreleri karşılaştırır."""
import math

from common import insert, options, run, save, summary, temporary_database

BATCH_SIZES = [100, 1_000, 5_000, 10_000]


def order(turn):
    """Her turda sıra bir kayar, yoksa sonraki gruplar hep ısınmış bir sunucuyla yarışır."""
    first = turn % len(BATCH_SIZES)
    return BATCH_SIZES[first:] + BATCH_SIZES[:first]


def main():
    # Sekiz turda her grup büyüklüğü her sırada iki kez ölçülür.
    opts = options(__doc__, sizes=[100_000], repeat=2 * len(BATCH_SIZES)).parse_args()
    orders = [order(turn) for turn in range(opts.repeat)]
    with temporary_database(opts.uri) as db:
        insert(db["warmup"], opts.sizes[0], BATCH_SIZES[0])

        results = []
        for n in opts.sizes:
            times = {size: [] for size in BATCH_SIZES}
            for turn, sizes in enumerate(orders):
                for size in sizes:
                    collection = db[f"documents_{n}_{size}_{turn}"]
                    times[size].append(insert(collection, n, size))
                    collection.drop()
            print(f"\n{n:,} belge, {opts.repeat} ölçüm")
            for size, values in times.items():
                # 2.000 belge için 5.000 ve 10.000'lik gruplar aynı tek çağrıdır. Bu sayılar onu gösterir.
                line = {"count": n, "batch_size": size, "largest_batch": min(size, n), "calls": math.ceil(n / size),
                        **summary(values)}
                line["throughput_ops_per_s"] = round(n / line["median"])
                results.append(line)
                print(f"  {size:>6} belgelik gruplar, {line['calls']} çağrı: ortanca {line['median']:.4f} sn, "
                      f"en az {min(values):.4f}, en çok {max(values):.4f}, saniyede {line['throughput_ops_per_s']:,} belge")
        save("batch-benchmark", db, opts, {"order": orders, "results": results})


if __name__ == "__main__":
    run(main)
