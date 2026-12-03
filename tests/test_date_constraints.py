import unittest
from datetime import date
from agent.date_constraints import extract_deadline, constrain_schedule, schedule_notice

class DateConstraintTests(unittest.TestCase):
    today = date(2026, 12, 4)

    def test_before_sunday(self):
        end = extract_deadline('Finish all pending tasks before Sunday', self.today)
        self.assertEqual(end, date(2026, 12, 5))
        args = constrain_schedule({'start_date':'2026-12-04','days':4,'daily_hours':4}, end, self.today)
        self.assertEqual(args['days'], 2)
        self.assertEqual(args['daily_hours'], 4)

    def test_by_sunday_inclusive(self):
        end = extract_deadline('Finish by Sunday', self.today)
        self.assertEqual(constrain_schedule({'start_date':'2026-12-04','days':9}, end, self.today)['days'], 3)

    def test_shorter_duration_not_extended(self):
        end = extract_deadline('Finish before Sunday', self.today)
        self.assertEqual(constrain_schedule({'days':1}, end, self.today)['days'], 1)

    def test_no_available_days(self):
        end = extract_deadline('Finish before today', self.today)
        with self.assertRaises(ValueError):
            constrain_schedule({}, end, self.today)

    def test_explicit_date(self):
        self.assertEqual(extract_deadline('Finish before 2026-12-06', self.today), date(2026,12,5))

    def test_unallocated_warning(self):
        data = {'start_date':'2026-12-04','days':2,'schedule':[{'date':'2026-12-04'},{'date':'2026-12-05'}], 'unallocated':[{'task_id':1}]}
        message = schedule_notice(data,date(2026,12,5))
        self.assertIn('Saturday, 2026-12-05',message)
        self.assertIn('does not fit',message)
        self.assertIn('not been extended',message)

    def test_unconstrained_request(self):
        self.assertIsNone(extract_deadline('List tasks',self.today))
        self.assertEqual(constrain_schedule({'days':7},None,self.today),{'days':7})

if __name__ == '__main__':
    unittest.main()
