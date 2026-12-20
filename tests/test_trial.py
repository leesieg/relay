import csv
from datetime import date
from io import StringIO
import unittest

from measure_trial import score,template


class TrialTests(unittest.TestCase):
    def setUp(self):
        s=StringIO()
        template(s,date(2026,12,25))
        self.rows=list(csv.reader(StringIO(s.getvalue())))

    def report(self):
        s=StringIO()
        csv.writer(s).writerows(self.rows)
        return score(StringIO(s.getvalue()))

    def test_missing_days_never_count_as_success_or_failure(self):
        self.assertEqual(self.report()["已观察天数"],0)
        self.assertIsNone(self.report()["无需重述或催问的成功委托占比"])
        self.rows[1][1:]=[5,4,3,1,0,1,0,2,6,3,"0.123456"]
        self.rows[7][1:]=[7,5,3,1,1,0,1,4,1,2,"0.05"]
        r=self.report()
        self.assertEqual(r["已观察天数"],2)
        self.assertEqual(r["已观察费用元"],"0.173456")
        self.assertEqual(r["无需重述或催问的成功委托占比"],"50.0%")
        self.assertFalse(r["是否满十四天"])
        for row in self.rows[1:]:
            row[1:]=[0]*11
        self.assertTrue(self.report()["是否满十四天"])
        self.assertIsNone(self.report()["无需重述或催问的成功委托占比"])

    def test_invalid_rows_do_not_silently_drop_assignments(self):
        self.rows[1][1:]=[4,2,3,1,0,1,0,2,6,3,"0.01"]
        self.assertRaises(ValueError,self.report)
        self.rows[1][3]=2
        self.rows[1][-1]=""
        self.assertRaises(ValueError,self.report)
        self.rows[1][-1]="0"
        self.rows[2][0]=self.rows[1][0]
        self.assertRaises(ValueError,self.report)
