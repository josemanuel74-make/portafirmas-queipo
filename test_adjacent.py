from unittest import TestCase
from fenicia_slots import adjacent_stamp, params


class AdjacentTest(TestCase):
    def setUp(self):
        self.a = dict(page=4, x=234, y=299, h=9, director=False, name=['DOCENTE'])
        self.b = dict(self.a, x=329)

    def test_adjacent(self):
        box = adjacent_stamp([self.b,self.a], self.b)
        self.assertEqual(box['copies'],2)
        self.assertIn('LowerLeftX=234\n',params(box))
        self.assertIn('UpperRightX=415\n',params(box))
        self.assertEqual(params(box).count('signaturePage='),1)
        self.assertNotIn('copies',self.a)

    def test_no_overlap(self):
        for change in (dict(page=3),dict(y=298),dict(h=7),dict(x=424),
                       dict(name=['OTRA']),dict(director=True)):
            self.assertIs(adjacent_stamp([self.a,dict(self.b,**change)],self.a),self.a)
        third = dict(self.a, name=['OTRA'], x=300)
        self.assertIs(adjacent_stamp([self.a,self.b,third],self.a),self.a)
