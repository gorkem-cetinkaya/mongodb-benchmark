"""Ekleme, güncelleme ve silme sürelerini farklı belge sayılarında ölçer."""
from common import check, insert, options, run, save, summary, temporary_database, timed

BATCH_SIZE = 1_000


def update(collection, n):
    result, seconds = timed(collection.update_many, {}, {"$inc": {"field0": 1}})
    check("Güncelleme için bulunan", result.matched_count, n)
    check("Güncellenen", result.modified_count, n)
    return seconds


def delete(collection, n):
    result, seconds = timed(collection.delete_many, {})
    check("Silinen", result.deleted_count, n)
    check("Geriye kalan", collection.count_documents({}), 0)
    return seconds


def main():
    opts = options(__doc__, sizes=[1_000, 10_000, 100_000], repeat=5).parse_args()
    with temporary_database(opts.uri) as db:
        insert(db["warmup"], opts.sizes[0], BATCH_SIZE)  # ilk bağlantı ve ilk yazma ölçüme girmesin

        results = {"insert": [], "update": [], "delete": []}
        for n in opts.sizes:
            times = {"insert": [], "update": [], "delete": []}
            for turn in range(opts.repeat):
                collection = db[f"documents_{n}_{turn}"]
                times["insert"].append(insert(collection, n, BATCH_SIZE))
                times["update"].append(update(collection, n))
                times["delete"].append(delete(collection, n))
                collection.drop()
            print(f"\n{n:,} belge, {opts.repeat} ölçüm")
            for name, values in times.items():
                results[name].append({"count": n, **summary(values)})
                print(f"  {name:<7} ortanca {results[name][-1]['median']:.4f} sn, en az {min(values):.4f}, en çok {max(values):.4f}")
        save("benchmark", db, opts, {"batch_size": BATCH_SIZE, "results": results})


if __name__ == "__main__":
    run(main)
