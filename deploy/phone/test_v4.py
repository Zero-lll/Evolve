"""Offline replay of V4 cloud worker with the original V3.6 algorithms."""
from datetime import date, timedelta
import sys
import unittest
from package_v4 import modules, stage, root

modules()
sys.path[:0] = [str(stage), str(root/'deploy/phone/v4')]
from worker import analyze, propose, process
import json

TODAY = date(2026, 12, 19)

def day(i):
    return str(TODAY+timedelta(days=i))

def entry(n, value, kind=0, offset=-1):
    return dict(id=n, day=day(offset), text=value, kind=kind)

class Agent(unittest.TestCase):
    def setUp(self):
        self.j = dict(entries=[], plan={day(i):dict(title="深蹲40公斤3组8次",minutes=35) for i in [-1,0,1]})

    def plan(self, text):
        return propose(self.j,TODAY,text,*analyze(self.j,TODAY))

    def test_multiple_dates(self):
        result=self.plan("今天只有15分钟，明天没时间")
        changes=result["options"]["C1"]["changes"]
        self.assertEqual(set(changes),{day(i) for i in range(4)})
        self.assertIsNone(changes[day(0)])
        self.assertEqual(changes[day(2)],self.j["plan"][day(0)])
        self.assertNotIn("深蹲",str(result["menu"]))

    def test_no_move(self):
        self.assertEqual(self.plan("今天只有15分钟，别挪")["menu"]["C1"][0],"SHORTEN")
        for s in ["今天可能只有10分钟","今天只有15分钟，不要改","今天不限时"]:
            self.assertFalse(self.plan(s)["menu"])

    def test_observed(self):
        self.j["entries"]=[entry(1,"深蹲40公斤2组8次"), entry(2,"深蹲40公斤1组8次")]
        self.assertEqual(analyze(self.j,TODAY)[0]["history"][0]["matched"],3)
        for text in ["深蹲30公斤1组8次","深蹲40公斤1组7次"]:
            self.j["entries"][1]=entry(2,text)
            self.assertEqual(analyze(self.j,TODAY)[0]["history"][0]["matched"],2)

    def test_feedback(self):
        self.j["entries"]=[entry(i,"加班没练",1,-7*i) for i in (1,2,3)]
        self.assertTrue(self.plan("")["menu"])
        self.j["entries"].append(entry(4,"深蹲40公斤3组8次",0,-7))
        self.assertFalse(self.plan("")["menu"])

    def test_correction(self):
        self.j["entries"]=[entry(1,"以前喜欢早上，现在更喜欢晚上",2)]
        def ask():
            return json.loads(process(json.dumps(dict(action="ask",text="我喜欢几点练",journal=self.j,today=str(TODAY)))))["answer"]
        self.assertIn("晚上",ask())
        self.assertNotIn("以前",ask())
        self.j["entries"]=[]
        self.assertNotIn("晚上",ask())

if __name__=="__main__":
    unittest.main()
