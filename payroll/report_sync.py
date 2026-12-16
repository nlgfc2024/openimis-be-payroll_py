"""Keeps the payment report index in step with payroll changes. Rebuilding every payment of a payroll is too slow
to do while the payroll is saved (approval, reconciliation), so it runs in a Celery worker after the commit."""
import logging

from django.db import transaction

from payroll.models import Payroll, PayrollBenefitConsumption, PayrollStatus

logger = logging.getLogger(__name__)

# Search ids per delete request
DELETE_CHUNK = 10000


def payroll_reported(payroll):
    """A payroll is reported unless it was rejected or deleted, so a regenerated one isn't counted twice."""
    return payroll is not None and not payroll.is_deleted and payroll.status != PayrollStatus.REJECTED


def payroll_report_action(payroll, action):
    """A payroll rejected or deleted on save is removed from the index, not left as it was."""
    return 'delete' if action == 'index' and not payroll_reported(payroll) else action


def payroll_payments_reported(payroll):
    """Payments of a reported standard payroll. Consolidated payrolls repeat their source payrolls' payments."""
    return payroll_reported(payroll) and payroll.payroll_type == Payroll.PayrollType.STANDARD


def queue_payroll_payments(payroll):
    """Queue the rebuild of the payroll's payments once the change is committed."""
    def send():
        from payroll.tasks import index_payroll_payments
        try:
            index_payroll_payments.delay(str(payroll.id))
        except Exception:  # noqa: BLE001 - indexing must not fail the request
            logger.warning("Unable to queue the payment report sync of payroll %s.", payroll.id, exc_info=True)

    transaction.on_commit(send)


def sync_payroll_payments(payroll_id, document):
    """Index the payroll's payments, or remove them from the index when they aren't reported."""
    if document.is_sync_disabled():
        return
    payroll = Payroll.objects.filter(id=payroll_id).first()
    if payroll_payments_reported(payroll):
        document.update(document.get_queryset().filter(payroll_id=payroll_id), 'index', from_celery=True)
        return
    ids = [str(pk) for pk in PayrollBenefitConsumption.objects.filter(payroll_id=payroll_id)
           .values_list('id', flat=True)]
    for start in range(0, len(ids), DELETE_CHUNK):
        document.search().filter('ids', values=ids[start:start + DELETE_CHUNK]).delete()
