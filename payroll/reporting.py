"""Report fields of a payment (a benefit on a payroll), indexed for the OpenSearch dashboards. Kept apart from
documents.py so the rules can be tested.

Location and payee rules come from social_protection.reporting, so payments group by place, gender and age
the same way as the household enrolment index.
"""
from django.apps import apps

from individual.models import GroupIndividual
from social_protection.reporting import location_levels, worker_fields

from payroll.models import BenefitConsumptionStatus


def _named(item):
    return {"code": getattr(item, "code", None), "name": getattr(item, "name", None)} if item else None


def _number(value):
    return float(value) if value is not None else None


def _household(individual):
    """The payee's household (active membership), for its place and form number; None for individual phases."""
    membership = (GroupIndividual.objects.filter(individual=individual, is_deleted=False, group__is_deleted=False)
                  .select_related("group__location").order_by("id").first())
    return membership.group if membership else None


def _form_number(group, individual):
    if group is None or not apps.is_installed("household_validation"):
        return group.code if group else None
    from household_validation.identity import get_household_form_number

    return get_household_form_number(group, individual) or group.code


def payment_fields(payroll_benefit):
    """Everything the payment document indexes. Paid means reconciled; the payee's age is taken on the payroll
    date, so it doesn't change between reindexes."""
    payroll = payroll_benefit.payroll
    benefit = payroll_benefit.benefit
    plan = payroll.payment_plan
    cycle = payroll.payment_cycle
    individual = benefit.individual
    household = _household(individual)
    place = (household.location if household else None) or individual.location
    on = payroll.date_created.date() if payroll.date_created else None
    amount, fee = _number(benefit.amount), _number(benefit.withdrawal_fee)
    return {
        "benefit_plan": _named(plan.benefit_plan) if plan else None,
        "payment_plan": _named(plan),
        "payment_cycle": {
            "code": cycle.code, "name": cycle.name or cycle.code, "start_date": cycle.start_date,
            "end_date": cycle.end_date,
        } if cycle else None,
        "payroll": {
            "name": payroll.name, "status": payroll.status, "type": payroll.payroll_type,
            "district": _named(payroll.district), "date_created": payroll.date_created,
        },
        "location": location_levels(place),
        "household": {"code": household.code, "form_number": _form_number(household, individual)}
        if household else None,
        "payee": worker_fields(individual, on),
        "status": benefit.status,
        "paid": benefit.status == BenefitConsumptionStatus.RECONCILED,
        "payment_status": "Paid" if benefit.status == BenefitConsumptionStatus.RECONCILED else "Not paid",
        "amount": amount,
        "withdrawal_fee": fee,
        # What the payee receives: the amount plus the provider's withdrawal fee, as the payroll pays it
        "amount_to_pay": amount + fee if amount is not None and fee is not None else None,
        "provider": {
            "code": benefit.withdrawal_provider.code, "name": benefit.withdrawal_provider.name,
            "type": benefit.withdrawal_provider.provider_type,
        } if benefit.withdrawal_provider_id else None,
        "date_due": benefit.date_due,
    }
