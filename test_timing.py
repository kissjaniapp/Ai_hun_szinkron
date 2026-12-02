import unittest
from timing import speech_window, tempo_plan, equivalent_candidates

class TimingTests(unittest.TestCase):
    def test_natural(self):
        self.assertEqual(tempo_plan(1,2,3),(1,1))
    def test_borrow_silence(self):
        self.assertEqual(tempo_plan(3,2,4),(1,3))
    def test_mild_speed(self):
        self.assertEqual(tempo_plan(2.4,2,2),(1.2,2))
    def test_overflow_preserved(self):
        speed, duration = tempo_plan(8,2,3)
        self.assertEqual(speed,1.65)
        self.assertGreater(duration,3)
    def test_next_boundary(self):
        self.assertEqual(speech_window(0,2,4,240000),(48000,94080))
    def test_alternatives(self):
        self.assertEqual(equivalent_candidates("Hosszú mondat",["Rövid","Rövid",""]),["Rövid"])

if __name__ == "__main__":
    unittest.main()
