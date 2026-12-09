from datetime import date, datetime
from types import SimpleNamespace

from django.test import SimpleTestCase

from payroll.validation import validate_payment_cycle_within_payment_plan


def _plan(valid_from, valid_to=None):
    return SimpleNamespace(date_valid_from=valid_from, date_valid_to=valid_to)


def _cycle(start, end):
    return SimpleNamespace(name="December round", code="202612001", start_date=start, end_date=end)


class PaymentCycleWithinPaymentPlanTest(SimpleTestCase):
    def test_cycle_inside_open_ended_plan_is_valid(self):
        errors = validate_payment_cycle_within_payment_plan(
            _plan(datetime(2026, 10, 1, 9, 30)), _cycle(date(2026, 10, 1), date(2026, 12, 31))
        )
        self.assertEqual(errors, [])

    def test_cycle_matching_plan_bounds_is_valid(self):
        errors = validate_payment_cycle_within_payment_plan(
            _plan(datetime(2026, 10, 1), datetime(2026, 12, 31)), _cycle(date(2026, 10, 1), date(2026, 12, 31))
        )
        self.assertEqual(errors, [])

    def test_cycle_starting_before_plan_is_invalid(self):
        errors = validate_payment_cycle_within_payment_plan(
            _plan(datetime(2026, 10, 1)), _cycle(date(2026, 9, 30), date(2026, 10, 31))
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("December round", errors[0]["message"])
        self.assertIn("from 2026-10-01", errors[0]["message"])

    def test_cycle_ending_after_plan_is_invalid(self):
        errors = validate_payment_cycle_within_payment_plan(
            _plan(datetime(2026, 10, 1), datetime(2026, 11, 30)), _cycle(date(2026, 11, 1), date(2026, 12, 1))
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("2026-10-01 to 2026-11-30", errors[0]["message"])
