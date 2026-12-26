"""
Betikleri dışarıdan, gerçek bir MongoDB ile dener.

Testler kendi MongoDB'lerini Docker'da açar ve sonunda kapatır. Adres verilemez: var olan bir sunucuya
hiç bağlanmazlar, bu yüzden oradaki bir şeyi de silemezler.
"""
import json
import resource
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import pymongo

ROOT = Path(__file__).resolve().parent.parent
# Testler bir yazmayı sunucuda bekletebilsin diye. Kapalı bir sunucuda bu ayar olmaz.
SERVER = ["mongo:8.0", "--setParameter", "enableTestCommands=1"]
URI = None


def docker(*arguments):
    return subprocess.run(["docker", *arguments], check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def setUpModule():
    global URI
    container = docker("run", "--rm", "--detach", "--publish", "127.0.0.1::27017", *SERVER)
    unittest.addModuleCleanup(docker, "rm", "--force", container)
    URI = f"mongodb://{docker('port', container, '27017/tcp')}"
    with pymongo.MongoClient(URI, serverSelectionTimeoutMS=60_000) as client:
        # Birinin var olan verisi. Betiklerin ilk sürümü bunlardan birincisini siliyordu.
        client["benchmark"]["test_collection"].insert_one({"owner": "someone else"})
        client["benchmark"]["other"].insert_one({"owner": "someone else"})
        client["benchmark"]["empty"].create_index("name", unique=True)
        client["shop"]["orders"].insert_many([{"_id": number} for number in range(3)])


def everything(client):
    """Sunucudaki bütün belgeler ve indeksler. İçi boş bir koleksiyon da birinin olabilir."""
    return {
        f"{database}.{name}": (list(client[database][name].find().sort("_id")), client[database][name].index_information())
        for database in client.list_database_names() if database not in ("admin", "config", "local")
        for name in client[database].list_collection_names()
    }


class Benchmark(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.client = pymongo.MongoClient(URI, serverSelectionTimeoutMS=5000)
        self.addCleanup(self.client.close)

        # Her testten sonra, başarılı ya da başarısız, sunucuda ne varsa aynen duruyor olmalı.
        before = everything(self.client)
        self.assertEqual(set(before), {"benchmark.test_collection", "benchmark.other", "benchmark.empty", "shop.orders"})
        self.addCleanup(self.compare_with, before)

    def compare_with(self, before):
        after = everything(self.client)
        for name in self.client.list_database_names():
            if name.startswith("benchmark_"):
                self.client.drop_database(name)  # ancak bir test başarısızsa kalır, sonrakileri de bozmasın
        self.assertEqual(after, before)

    def command(self, name, *arguments):
        return [sys.executable, ROOT / name, *arguments]

    def script(self, name, *arguments, **options):
        return subprocess.run(self.command(name, *arguments), cwd=self.folder, capture_output=True, text=True, **options)

    def start(self, name, *arguments):
        """Betiği arkada başlatır. Test nasıl biterse bitsin betik de kapanır."""
        run = self.enterContext(subprocess.Popen(self.command(name, *arguments), cwd=self.folder,
                                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        self.addCleanup(run.kill)
        return run

    def wait_for_database(self, name, run=None):
        deadline = time.monotonic() + 30
        while name not in self.client.list_database_names():
            self.assertTrue(run is None or run.poll() is None, "betik erken bitti")
            self.assertLess(time.monotonic(), deadline, f"{name} hiç oluşmadı")
            time.sleep(0.02)

    def hold_the_next_insert(self, milliseconds):
        """Sunucu sıradaki eklemeyi bu kadar bekletir. Dönen işlev, ekleme sunucuya varınca biter."""
        def fail_point(**settings):
            return self.client.admin.command("configureFailPoint", "failCommand", **settings)

        arrived = fail_point(mode={"times": 1}, data={"failCommands": ["insert"], "blockConnection": True,
                                                      "blockTimeMS": milliseconds})["count"] + 1
        self.addCleanup(fail_point, mode="off")
        return lambda: self.client.admin.command("waitForFailPoint", "failCommand", timesEntered=arrived, maxTimeMS=30_000)

    def results(self):
        return [json.loads(path.read_text()) for path in sorted(self.folder.glob("results/*.json"))]

    def test_measures_and_cleans_up(self):
        self.assertEqual(self.script("generate_data.py", "--sizes", "1000", "2001").returncode, 0)
        run = self.script("benchmark.py", "--uri", URI, "--sizes", "1000", "2001", "--repeat", "3")
        self.assertEqual(run.returncode, 0, run.stderr)
        run = self.script("batch_benchmark.py", "--uri", URI, "--sizes", "2001", "--repeat", "4")
        self.assertEqual(run.returncode, 0, run.stderr)

        batch, operations = self.results()
        self.assertEqual([(line["batch_size"], line["largest_batch"], line["calls"]) for line in batch["results"]],
                         [(100, 100, 21), (1_000, 1_000, 3), (5_000, 2001, 1), (10_000, 2001, 1)])
        # Dört turda her büyüklük her sırada bir kez
        self.assertEqual([sorted(place) for place in zip(*batch["order"])], [[100, 1_000, 5_000, 10_000]] * 4)
        for name in ("insert", "update", "delete"):
            self.assertEqual([line["count"] for line in operations["results"][name]], [1000, 2001])
            for line in operations["results"][name]:
                self.assertEqual(len(line["times"]), operations["repeat"])
                self.assertLessEqual(line["min"], line["median"])
                self.assertLessEqual(line["median"], line["max"])
        self.assertEqual(set(operations["data_sha256"]), {"data_1000.jsonl", "data_2001.jsonl"})
        self.assertEqual(operations["environment"]["mongodb"], self.client.server_info()["version"])

    def test_two_runs_never_share_a_file(self):
        self.script("generate_data.py", "--sizes", "10")
        for _ in range(3):
            self.assertEqual(self.script("benchmark.py", "--uri", URI, "--sizes", "10", "--repeat", "1").returncode, 0)
        self.assertEqual(len(self.results()), 3)

    def test_records_the_write_concern_and_not_the_address(self):
        self.script("generate_data.py", "--sizes", "10")
        address = f"{URI}/?w=1&journal=true&appName=secret"
        run = self.script("benchmark.py", "--uri", address, "--sizes", "10", "--repeat", "1")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.results()[0]["environment"]["write_concern"],
                         {"asked_in_address": {"w": 1, "j": True}, "server_default": {"w": 1}})
        self.assertNotIn("secret", json.dumps(self.results()))

    def test_never_guesses_a_write_concern(self):
        def recorded(default):
            client = mock.Mock()
            client.write_concern.document = {}
            client.admin.command.side_effect = [{"setName": "rs0"}, default]
            return self.common().write_concern(client)

        default = {"w": "majority", "j": True, "wtimeout": 5000}
        self.assertEqual(recorded({"defaultWriteConcern": default}), {"asked_in_address": None, "server_default": default})
        refused = pymongo.errors.OperationFailure("not authorized", 13)
        self.assertEqual(recorded(refused), {"asked_in_address": None, "server_default": "bilinmiyor"})

    def test_refuses_what_it_cant_count(self):
        for name in ("generate_data.py", "benchmark.py", "batch_benchmark.py"):
            for number in ("0", "-5", "many"):
                self.assertIn("1 ya da daha büyük", self.script(name, "--sizes", number).stderr)
        self.assertIn("1 ya da daha büyük", self.script("benchmark.py", "--repeat", "0").stderr)
        self.assertIn("w=0", self.script("benchmark.py", "--uri", f"{URI}/?w=0").stderr)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_refuses_a_file_with_the_wrong_number_of_documents(self):
        # Adı 1.000 diyen ama içinde iki belge olan dosya
        (self.folder / "data_1000.jsonl").write_text('{"field0": 1}\n{"field0": 2}\n')
        run = self.script("benchmark.py", "--uri", URI, "--sizes", "1000")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("1,000 belge bekleniyordu, 2 çıktı", run.stderr)
        self.assertEqual(self.results(), [])

    def test_names_the_line_it_cant_read(self):
        (self.folder / "data_3.jsonl").write_text('{"field0": 1}\n{"field0": \n{"field0": 3}\n')
        run = self.script("benchmark.py", "--uri", URI, "--sizes", "3")
        self.assertEqual((run.returncode, run.stderr), (1, "HATA: data_3.jsonl, 2. satır JSON değil\n"))

    def test_refuses_a_file_that_changes_meanwhile(self):
        self.script("generate_data.py", "--sizes", "1000")
        held = self.hold_the_next_insert(500)  # ısınma, dosyanın ilk okunuşu
        run = self.start("benchmark.py", "--uri", URI, "--sizes", "1000")
        held()
        (self.folder / "data_1000.jsonl").write_text('{"field0": 1}\n' * 1000)
        self.assertIn("ölçüm sürerken değişti", run.communicate(timeout=30)[1])
        self.assertEqual(self.results(), [])

    def test_leaves_no_half_written_result(self):
        self.script("generate_data.py", "--sizes", "10")
        measure = ["benchmark.py", "--uri", URI, "--sizes", "10", "--repeat", "1"]
        self.assertEqual(self.script(*measure).returncode, 0)
        before = {path: path.read_bytes() for path in self.folder.glob("results/*")}
        # Sonuç yazılırken disk doluyor: bu betiğin dosyaları en çok 350 bayt olabilir.
        run = self.script(*measure, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (350, 350)))
        self.assertEqual(run.returncode, 1)
        self.assertIn("HATA", run.stderr)
        self.assertEqual({path: path.read_bytes() for path in self.folder.glob("results/*")}, before)

    def test_says_what_is_missing(self):
        run = self.script("benchmark.py", "--uri", URI)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("python generate_data.py", run.stderr)
        run = self.script("benchmark.py", "--uri", "mongodb://127.0.0.1:1")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("HATA", run.stderr)

    def test_cleans_up_when_it_is_stopped(self):
        self.script("generate_data.py", "--sizes", "1000")
        run = self.start("benchmark.py", "--uri", URI, "--sizes", "1000", "--repeat", "10000")
        self.wait_for_database(run.stdout.readline().split()[-1], run)
        run.send_signal(signal.SIGINT)
        errors = run.communicate(timeout=30)[1]
        self.assertEqual(run.returncode, 1)
        self.assertTrue(errors.endswith("Durduruldu, sonuç yazılmadı.\n"), errors)
        self.assertNotIn("kalmış olabilir", errors)
        self.assertEqual(self.results(), [])

    def test_waits_for_a_write_that_is_under_way(self):
        self.script("generate_data.py", "--sizes", "1000")
        held = self.hold_the_next_insert(1_000)
        run = self.start("benchmark.py", "--uri", URI, "--sizes", "1000")
        held()
        run.send_signal(signal.SIGINT)
        run.communicate(timeout=30)
        self.assertEqual(run.returncode, 1)
        # Betik beklemeseydi yazma şimdi tamamlanır ve silinen veritabanını yeniden oluştururdu.
        # Sunucu her testin sonunda karşılaştırılıyor, o karşılaştırma bunu görürdü.
        time.sleep(1.5)

    def test_a_second_ctrl_c_doesnt_wait_and_says_what_may_be_left(self):
        self.script("generate_data.py", "--sizes", "1000")
        held = self.hold_the_next_insert(3_000)
        run = self.start("benchmark.py", "--uri", URI, "--sizes", "1000")
        name = run.stdout.readline().split()[-1]
        held()
        run.send_signal(signal.SIGINT)
        self.assertIn("yeniden Ctrl-C", run.stderr.readline())
        self.assertIsNone(run.poll())
        run.send_signal(signal.SIGINT)
        errors = run.communicate(timeout=2)[1]
        self.assertIn(f"{name} sunucuda kalmış olabilir", errors)
        self.wait_for_database(name)  # gerçekten de kaldı
        self.client.drop_database(name)

    def test_says_which_database_it_couldnt_remove(self):
        lost = pymongo.errors.AutoReconnect("connection lost")
        with mock.patch("sys.stderr") as errors, mock.patch.object(pymongo.MongoClient, "drop_database", side_effect=lost):
            with self.assertRaises(pymongo.errors.AutoReconnect):
                with self.common().temporary_database(URI) as db:
                    name = db.name  # hiçbir şey yazılmadığı için sunucuda da yok
        self.assertIn(f"{name} sunucuda kalmış olabilir", "".join(call.args[0] for call in errors.write.call_args_list))

    def common(self):
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        import common
        return common


if __name__ == "__main__":
    unittest.main()
