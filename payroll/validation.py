import datetime

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from core.validation import BaseModelValidation
from payroll.models import PaymentPoint, Payroll, PayrollBill, BenefitConsumption


class PaymentPointValidation(BaseModelValidation):
    OBJECT_TYPE = PaymentPoint

    @classmethod
    def validate_create(cls, user, **data):
        super().validate_create(user, **data)

    @classmethod
    def validate_update(cls, user, **data):
        super().validate_update(user, **data)

    @classmethod
    def validate_delete(cls, user, **data):
        super().validate_delete(user, **data)


class PayrollValidation(BaseModelValidation):
    OBJECT_TYPE = Payroll

    @classmethod
    def validate_create(cls, user, **data):
        errors = validate_payroll(data)
        if errors:
            raise ValidationError(errors)
        super().validate_create(user, **data)


class BenefitConsumptionValidation(BaseModelValidation):
    OBJECT_TYPE = BenefitConsumption

    @classmethod
    def validate_create(cls, user, **data):
        super().validate_create(user, **data)


def validate_payroll(data):
    return [
        *are_bills_in_data(data),
        *validate_one_payroll_per_bill(data),
        *validate_payroll_unique_name(data, uuid=None),
        *validate_not_empty_field(data, 'name')
    ]


def validate_payment_cycle_within_payment_plan(payment_plan, payment_cycle):
    """A payroll's cycle must fall inside its payment plan's validity.

    The payroll takes its dates from the cycle, so this is what keeps a payroll
    from covering a period the plan is not valid for. A plan without an end
    date is open-ended.
    """
    plan_from = _as_date(payment_plan.date_valid_from)
    plan_to = _as_date(payment_plan.date_valid_to)
    starts_too_early = plan_from and _as_date(payment_cycle.start_date) < plan_from
    ends_too_late = plan_to and _as_date(payment_cycle.end_date) > plan_to
    if not (starts_too_early or ends_too_late):
        return []
    plan_validity = f"{plan_from} to {plan_to}" if plan_to else f"from {plan_from}"
    return [{"message": _(
        "Payment cycle %(cycle)s (%(start)s to %(end)s) is outside the payment plan's validity "
        "(%(validity)s). Choose a cycle within the plan's validity."
    ) % {
        "cycle": getattr(payment_cycle, "name", None) or payment_cycle.code,
        "start": _as_date(payment_cycle.start_date),
        "end": _as_date(payment_cycle.end_date),
        "validity": plan_validity,
    }}]


def validate_payroll_dates_within_payment_cycle(date_valid_from, date_valid_to, payment_cycle):
    """A payroll's period must lie within its payment cycle and must not end before it starts."""
    date_from, date_to = _as_date(date_valid_from), _as_date(date_valid_to)
    cycle_start, cycle_end = _as_date(payment_cycle.start_date), _as_date(payment_cycle.end_date)
    cycle = getattr(payment_cycle, "name", None) or payment_cycle.code
    errors = []
    if date_from < cycle_start:
        errors.append({"message": _(
            "The payroll start date %(date)s is before the start of payment cycle %(cycle)s (%(start)s)."
        ) % {"date": date_from, "cycle": cycle, "start": cycle_start}})
    if date_to > cycle_end:
        errors.append({"message": _(
            "The payroll end date %(date)s is after the end of payment cycle %(cycle)s (%(end)s)."
        ) % {"date": date_to, "cycle": cycle, "end": cycle_end}})
    if date_to < date_from:
        errors.append({"message": _("The payroll end date must be on or after its start date.")})
    return errors


def _as_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, str):
        return datetime.date.fromisoformat(value[:10])
    return value


def are_bills_in_data(data):
    bills = data.get('bills', None)
    if not bills:
        return [{"message": _("payroll.validation.payroll.no_bills_for_filter_criteria")}]
    return []


def validate_one_payroll_per_bill(data):
    bills = data.get('bills', [])
    query = PayrollBill.objects.filter(bill__in=bills, is_deleted=False)
    if query.exists():
        payroll_bill_ids = list(query.values_list('id', flat=True))
        return [{"message": _("payroll.validation.payroll.bill_already_assigned") % {
            "bill_ids": payroll_bill_ids,
        }}]
    return []


def validate_payroll_unique_name(data, uuid=None):
    name = data.get("name")
    instance = Payroll.objects.filter(name=name, is_deleted=False).first()
    if instance and instance.uuid != uuid:
        return [{"message": _("payroll.validation.payroll.name_exists" % {  # noqa: F504
            'name': name
        })}]
    return []


def validate_not_empty_field(data, field):
    string = data.get('name')
    if not string:
        return [{"message": _("payroll.validation.field_empty") % {
            'field': field
        }}]
    return []
