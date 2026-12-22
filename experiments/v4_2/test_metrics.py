import unittest
from outcomes import example,replay
from scoring import distance


class Measures(unittest.TestCase):
    def test_stable_denominator(self):
        x=example()
        self.assertEqual((x['original'],x['adjusted'],x['denominator']),(1,2,5))
        self.assertEqual((x['unknown'],x['reduced'],x['removed']),(2,1,1))
        self.assertEqual(x['events']['undone'],1)

    def test_removing_or_reducing_a_task_never_inflates_original(self):
        for value in (None,[10,1,1]):
            x=replay({'a':[60,8,3]},[('p','a','shown',None),('p','a','accepted',value),
                ('p','a','result',[10,1,1])])
            self.assertEqual((x['original'],x['denominator']),(0,1))

    def test_invalid_events(self):
        for events in [[('p','a','accepted',None)],[('p','a','shown',None)]*2,
                       [('p','a','shown',None),('p','b','expired',None)]]:
            with self.assertRaises(ValueError):
                replay(dict.fromkeys('ab',[60,8,3]),events)
        self.assertEqual(replay({},[])['denominator'],0)

    def test_character_distance(self):
        self.assertEqual(distance('六十','十六'),2)
        self.assertEqual(distance('卧推','我推'),1)
        self.assertEqual(distance('',''),0)

if __name__=='__main__':
    unittest.main()
