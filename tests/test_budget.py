import concurrent.futures
import tempfile
import unittest
from pathlib import Path

from relay.budget import Budget


class BudgetTests(unittest.TestCase):
    def test_shared_cap_restart_unknowns_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"charge.db"
            ledger=Budget(path,300)
            def worker(_):
                try:
                    return Budget(path,300).reserve(100)
                except ValueError:
                    return None
            with concurrent.futures.ThreadPoolExecutor(5) as pool:
                refs=list(filter(bool,pool.map(worker,range(10))))
            self.assertEqual(len(refs),3)
            self.assertEqual(ledger.status()["pending"],300)
            ledger.settle(refs[0],10,1)
            with self.assertRaises(ValueError):
                ledger.settle(refs[0],10,1)
            with self.assertRaises(ValueError):
                Budget(path,301)
            with self.assertRaises(ValueError):
                ledger.reserve(73)
            self.assertEqual(ledger.status()["estimate"],28)
            self.assertEqual(ledger.status()["pending"],200)
