"""Offline replay of V4 cloud worker with the original V3.6 algorithms."""
from datetime import date, timedelta
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/wechat'))
from package_coach import modules, stage, root

modules()
sys.path[:0] = [str(stage), str(root/'services/coach')]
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

    def test_spoken_and_uncertain(self):
        changes=self.plan("今天没时间，后天不行")["options"]["C1"]["changes"]
        self.assertNotIn(day(2),changes)
        self.assertFalse(self.plan("今天没时间，明天可能有空")["menu"])

    def test_multiple_swaps(self):
        for i in range(2,7):
            self.j["plan"][day(i)]=dict(title=str(i),minutes=15 if i<=3 else 35)
        result=self.plan("今天只有15分钟，明天只有20分钟")
        key=result["preferred"]
        self.assertEqual(result["menu"][key][0],"SWAP")
        self.assertEqual(len(result["options"][key]["changes"]),4)

    def test_dated_sleep(self):
        self.j["entries"]=[entry(5,"昨天睡了5小时",2,0)]
        def ask(text):
            return json.loads(process(json.dumps(dict(action="ask",text=text,journal=self.j,today=str(TODAY)))))["answer"]
        self.assertIn("5",ask("昨天睡了多久"))
        self.assertNotIn("5",ask("今天睡了多久"))

    def test_reset(self):
        self.j["entries"]=[entry(i,"加班没练",1,-7*i) for i in (1,2,3)]
        self.j['learnFrom']=day(0)
        self.assertFalse(self.plan("")["menu"])

    def test_extra(self):
        self.j["entries"]=[entry(1,"深蹲40公斤2组8次"),dict(entry(2,"深蹲40公斤1组8次"),extra=True)]
        self.assertEqual(analyze(self.j,TODAY)[0]["history"][0]["matched"],2)

    def test_swap(self):
        self.j["plan"][day(1)]["minutes"]=12
        result=self.plan("今天只有15分钟")
        self.assertIn("SWAP",[m[0] for m in result["menu"].values()])

    def test_memory_limits(self):
        self.j["entries"]=[entry(1,"今天没时间，后天没时间",2,0)]
        changes=self.plan("")["options"]["C1"]["changes"]
        self.assertIn(day(3),changes)
        self.assertNotIn(day(2),changes)

    def test_feedback_is_reversible(self):
        self.j["adjustments"]=[]
        for i in range(2,6):
            self.j["entries"].append(entry(i,"深蹲40公斤3组8次",0,-i))
            self.j["plan"][day(-i)]=self.j["plan"][day(0)]
            self.j["adjustments"].append(dict(kind="SHORTEN",targets=[day(-i)]))
        result=self.plan("今天只有15分钟")
        self.assertEqual(result["menu"][result["preferred"]][0],"SHORTEN")
        self.j["entries"].pop()
        self.assertIsNone(analyze(self.j,TODAY)[0]["strategy"])

    def test_reasons(self):
        self.j["entries"]=[entry(i,"加班没练",1,-i) for i in range(1,4)]
        self.assertIn("3 个未完成日",str(analyze(self.j,TODAY)[0]["lines"]))
        self.j["entries"].append(entry(5,"完成训练",0,-1))
        self.assertIn("2 个未完成日",str(analyze(self.j,TODAY)[0]["lines"]))

    def test_same_day_threshold_and_boundary(self):
        self.j['plan']={day(0):dict(title='卧推',minutes=35)}
        for offsets,trigger in [([7,14],False),([7,7,14],False),([7,14,28],True),([7,14,29],False)]:
            self.j['entries']=[entry(i,'加班没练',1,-n) for i,n in enumerate(offsets)]
            result=self.plan('')
            self.assertEqual(bool(result['menu']),trigger)
            if trigger:
                self.assertEqual(len(result['basis']),3)
                self.assertIn('冲突',result['reason'])

    def test_correction_and_deletion_restore_evidence(self):
        self.j['entries']=[entry(i,'没时间没练',1,-7*i) for i in (1,2,3)]
        self.assertTrue(self.plan('')['menu'])
        self.j['entries'].append(entry(4,'完成卧推三组',0,-7))
        self.assertFalse(self.plan('')['menu'])
        self.j['entries'].pop()
        self.assertTrue(self.plan('')['menu'])
        self.j['entries'][0]['kind']=2
        self.assertFalse(self.plan('')['menu'])

    def test_no_permanent_preference_from_temporary_state(self):
        self.j['entries']=[entry(1,'今天喜欢晚上练',2),entry(2,'这次不想训练',2)]
        self.assertEqual(analyze(self.j,TODAY)[0]['memory'],{})

    def test_actual_not_intent_and_explicit_weight_correction(self):
        from worker import workouts
        for s,sets in [('今天卧推十六公斤不对是六十公斤三组八次',3),
                       ('今天卧推六十公斤原定三组只做两组每组八次',2)]:
            actual=workouts(s,TODAY)[0]
            self.assertEqual((actual['sets'],actual['reps'],actual['weight_kg']),(sets,8,60))
        self.assertEqual(workouts('卧推16公斤3组8次',TODAY)[0]['weight_kg'],16)

    def test_correct_weight_changes_feedback_and_candidate_order(self):
        self.j['adjustments']=[]
        for i in range(1,4):
            self.j['entries'].append(entry(i,'深蹲16公斤3组8次',0,-i))
            self.j['plan'][day(-i)]=self.j['plan'][day(0)]
        def selected():
            result=self.plan('今天只有15分钟')
            return result['menu'][result['preferred']][0]
        self.assertEqual(selected(),'SHORTEN')
        self.j['entries'][0]['text']='深蹲40公斤3组8次'
        self.assertEqual(selected(),'RESCHEDULE')

    def test_explicit_availability_overrides_history_and_pain_blocks(self):
        self.j['plan'].pop(day(1))
        self.j['entries']=[entry(i,'没练',1,-i) for i in (6,13,20)]
        r=self.plan('今天没时间，明天有40分钟')
        self.assertIn(day(1),r['options'][r['preferred']]['changes'])
        self.j['entries'].append(entry(100,'今天肩膀疼',2,0))
        self.assertFalse(self.plan('今天只有15分钟')['menu'])

    def test_recorded_refusal_blocks_proactive_replanning(self):
        self.j['entries']=[entry(101,'今天不想练，别改计划',2,0)]
        self.assertFalse(self.plan('')['menu'])
        for wording in ('今天不想练','我今天真的不想练了','今天我想休息一下'):
            self.j['entries'][0]['text']=wording
            self.assertTrue(self.plan('')['menu'],wording)
        self.j['entries'][0]['text']='我昨天不想练了'
        self.assertFalse(self.plan('')['menu'])

    def test_dictation_units_pauses_and_ambiguity(self):
        from worker import workouts
        for x,kg,sets,reps in [
            ('昨天我练了深蹲，重量是72.5公斤，一共四组，每组九次。',72.5,4,9),
            ('深蹲65公斤，每组12次，一共5组',65,5,12),
            ('深蹲六十公斤，原定四组，只做了两组，每组八次',60,2,8),
            ('今天深蹲十六公斤，不对，是六十公斤，三组，每组十次',60,3,10)]:
            got=workouts(x,TODAY)
            self.assertEqual([(f['weight_kg'],f['sets'],f['reps']) for f in got],[(kg,sets,reps)],x)
        for x in ('深蹲三组', '卧推45公斤2组', '准备深蹲45公斤3组8次', '深蹲40公斤或者50公斤3组6次'):
            self.assertFalse(workouts(x,TODAY),x)

    def test_hard_limits_and_no_solution(self):
        self.assertFalse(self.plan('今天只有15分钟，别挪，不要减组')['menu'])
        self.assertFalse(self.plan('今天不舒服，只有15分钟')['menu'])
        self.j['entries']=[entry(8,'明天没时间',2,0)]
        result=self.plan('今天没时间，明天只有60分钟')
        self.assertTrue(result['menu'])

if __name__=="__main__":
    unittest.main()
