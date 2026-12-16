from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import TestCase

from core.test_helpers import create_test_interactive_user
from individual.models import Individual
from payroll.models import BenefitConsumption, Payroll, PayrollBenefitConsumption, PayrollStatus
from payroll.report_sync import (
    payroll_payments_reported, payroll_report_action, queue_payroll_payments, sync_payroll_payments,
)


class PayrollReportSyncTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_test_interactive_user(username="reportsync")
        cls.payroll = Payroll(name="Sync payroll")
        cls.payroll.save(user=cls.user)
        payee = Individual(first_name="Ann", last_name="Phiri", dob=date(1990, 1, 1), json_ext={})
        payee.save(user=cls.user)
        benefit = BenefitConsumption(individual=payee, code="SYNC1", amount=Decimal("100"))
        benefit.save(user=cls.user)
        cls.payment = PayrollBenefitConsumption(payroll=cls.payroll, benefit=benefit)
        cls.payment.save(user=cls.user)

    @staticmethod
    def _document():
        document = MagicMock()
        document.is_sync_disabled.return_value = False
        document.get_queryset.return_value = PayrollBenefitConsumption.objects.all()
        return document

    def test_reported_payrolls(self):
        self.assertTrue(payroll_payments_reported(Payroll(status=PayrollStatus.PENDING_APPROVAL)))
        self.assertTrue(payroll_payments_reported(Payroll(status=PayrollStatus.RECONCILED)))
        self.assertFalse(payroll_payments_reported(Payroll(status=PayrollStatus.REJECTED)))
        self.assertFalse(payroll_payments_reported(Payroll(is_deleted=True)))
        self.assertFalse(payroll_payments_reported(Payroll(payroll_type=Payroll.PayrollType.CONSOLIDATED)))
        self.assertFalse(payroll_payments_reported(None))

    def test_rejected_and_deleted_wage_sheets_are_removed_on_save(self):
        consolidated = Payroll.PayrollType.CONSOLIDATED
        self.assertEqual(payroll_report_action(Payroll(payroll_type=consolidated), 'index'), 'index')
        self.assertEqual(payroll_report_action(
            Payroll(payroll_type=consolidated, status=PayrollStatus.REJECTED), 'index'), 'delete')
        self.assertEqual(payroll_report_action(Payroll(payroll_type=consolidated, is_deleted=True), 'index'), 'delete')
        self.assertEqual(payroll_report_action(Payroll(status=PayrollStatus.REJECTED), 'delete'), 'delete')

    def test_a_reported_payroll_is_indexed_in_the_worker(self):
        document = self._document()
        sync_payroll_payments(self.payroll.id, document)

        queryset, action = document.update.call_args.args
        self.assertEqual((list(queryset), action), ([self.payment], 'index'))
        self.assertTrue(document.update.call_args.kwargs['from_celery'])

    def test_a_rejected_payroll_is_removed_from_the_index(self):
        Payroll.objects.filter(pk=self.payroll.pk).update(status=PayrollStatus.REJECTED)
        document = self._document()
        sync_payroll_payments(self.payroll.id, document)

        document.update.assert_not_called()
        document.search.return_value.filter.assert_called_once_with('ids', values=[str(self.payment.id)])
        document.search.return_value.filter.return_value.delete.assert_called_once()

    def test_nothing_happens_when_sync_is_disabled(self):
        document = self._document()
        document.is_sync_disabled.return_value = True
        sync_payroll_payments(self.payroll.id, document)

        document.update.assert_not_called()
        document.search.assert_not_called()

    def test_the_rebuild_is_queued_after_the_commit(self):
        with patch('payroll.tasks.index_payroll_payments.delay') as delay:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                queue_payroll_payments(self.payroll)
                delay.assert_not_called()
        self.assertEqual(len(callbacks), 1)
        delay.assert_called_once_with(str(self.payroll.id))

    def test_a_broker_failure_does_not_fail_the_save(self):
        with patch('payroll.tasks.index_payroll_payments.delay', side_effect=OSError("broker down")):
            with self.captureOnCommitCallbacks(execute=True):
                queue_payroll_payments(self.payroll)
