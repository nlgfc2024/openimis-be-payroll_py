"""Report fields of a payment (a benefit on a payroll), indexed for the OpenSearch dashboards. Kept apart from
documents.py so the rules can be tested.

Location and payee rules come from social_protection.reporting, so payments group by place, gender and age
the same way as the household enrolment index.
"""

from django.db.models import Exists, OuterRef

from individual.models import GroupIndividual
from social_protection.models import GroupBeneficiary
from social_protection.reporting import household_form_number, location_levels, worker_fields

from payroll.models import BenefitConsumptionStatus, PayrollStatus

# A payroll counts as approved once approved for payment, and stays so when reconciled
APPROVED_PAYROLL_STATUSES = (PayrollStatus.APPROVE_FOR_PAYMENT, PayrollStatus.RECONCILED)


def _named(item):
    return {"code": getattr(item, "code", None), "name": getattr(item, "name", None)} if item else None


def _number(value):
    return float(value) if value is not None else None


def _household(individual, benefit_plan_id):
    """The payee's household for its place and form number: the one enrolled in the payroll's Phase, else the
    first active membership; None for individual phases."""
    enrolled = GroupBeneficiary.objects.filter(group=OuterRef("group"), benefit_plan_id=benefit_plan_id,
                                               is_deleted=False)
    membership = (GroupIndividual.objects.filter(individual=individual, is_deleted=False, group__is_deleted=False)
                  .select_related("group__location").order_by(Exists(enrolled).desc(), "id").first())
    return membership.group if membership else None


def payment_fields(payroll_benefit):
    """Everything the payment document indexes. Paid means reconciled; the payee's age is taken on the payroll
    date, so it doesn't change between reindexes."""
    payroll = payroll_benefit.payroll
    benefit = payroll_benefit.benefit
    plan = payroll.payment_plan
    cycle = payroll.payment_cycle
    individual = benefit.individual
    household = _household(individual, plan.benefit_plan_id if plan else None)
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
        "household": {"code": household.code, "form_number": household_form_number(household, individual)}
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


def payroll_fields(payroll):
    """Report fields of a payroll. On PWP the consolidated payrolls are the district wage sheets: submitted when
    created, approved once approved for payment."""
    plan = payroll.payment_plan
    return {
        "benefit_plan": _named(plan.benefit_plan) if plan else None,
        "payroll_type": payroll.payroll_type,
        "location": location_levels(payroll.district),
        "approved": payroll.status in APPROVED_PAYROLL_STATUSES,
    }
