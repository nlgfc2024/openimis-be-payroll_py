from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from contribution_plan.models import PaymentPlan
from core.test_helpers import create_test_interactive_user
from individual.models import Group, GroupIndividual, Individual
from location.models import Location
from payment_cycle.models import PaymentCycle
from payroll.models import (
    BenefitConsumption, BenefitConsumptionStatus, PaymentProvider, Payroll, PayrollBenefitConsumption, PayrollStatus,
)
from payroll.reporting import payment_fields, payroll_fields
from social_protection.models import BenefitPlan, BeneficiaryStatus, GroupBeneficiary


class PaymentReportFieldsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_test_interactive_user(username="reportspayments")
        location = None
        for location_type in ["R", "D", "W", "V"]:
            location = Location.objects.create(type=location_type, code=f"PAY-{location_type}",
                                               name=f"Payment {location_type}", parent=location, audit_user_id=-1)
        phase = cls.phase = BenefitPlan(code="PAYPH", name="Payment phase", type="GROUP")
        phase.save(user=cls.user)
        plan = PaymentPlan(code="PAY-PP", name="Payment plan", periodicity=1, calculation=uuid4(),
                           benefit_plan_type=ContentType.objects.get_for_model(BenefitPlan),
                           benefit_plan_id=str(phase.id))
        plan.save(user=cls.user)
        cycle = PaymentCycle(code="CY1", name="December cycle", start_date=date(2026, 12, 1),
                             end_date=date(2026, 12, 31))
        cycle.save(user=cls.user)
        cls.payroll = Payroll(name="December payroll", payment_plan=plan, payment_cycle=cycle,
                              district=location.parent.parent.parent)
        cls.payroll.save(user=cls.user)

        cls.payee = Individual(first_name="Ann", last_name="Phiri", dob=date(1990, 1, 1),
                               json_ext={"gender": "Female", "national_id": "NID9"})
        cls.payee.save(user=cls.user)
        household = Group(code="PAYHH", location=location)
        household.save(user=cls.user)
        GroupIndividual(group=household, individual=cls.payee).save(user=cls.user)
        Group.objects.filter(pk=household.pk).update(json_ext={"form_number": "F-77"})

        cls.provider = PaymentProvider(code="NBM", name="National Bank")
        cls.provider.save(user=cls.user)
        cls.benefit = BenefitConsumption(individual=cls.payee, code="BC1", amount=Decimal("50000"),
                                         withdrawal_fee=Decimal("1500"), withdrawal_provider=cls.provider,
                                         status=BenefitConsumptionStatus.RECONCILED)
        cls.benefit.save(user=cls.user)
        cls.payment = PayrollBenefitConsumption(payroll=cls.payroll, benefit=cls.benefit)
        cls.payment.save(user=cls.user)

    def test_payment_fields(self):
        fields = payment_fields(self.payment)

        self.assertEqual(fields["benefit_plan"], {"code": "PAYPH", "name": "Payment phase"})
        self.assertEqual((fields["payment_cycle"]["name"], fields["payment_cycle"]["start_date"]),
                         ("December cycle", date(2026, 12, 1)))
        self.assertEqual(fields["payroll"]["district"], {"code": "PAY-R", "name": "Payment R"})
        self.assertEqual((fields["location"]["district"]["code"], fields["location"]["village"]["code"]),
                         ("PAY-R", "PAY-V"))
        self.assertEqual(fields["household"], {"code": "PAYHH", "form_number": "F-77"})
        self.assertEqual(fields["payee"]["gender"], "Female")
        self.assertFalse({"first_name", "last_name", "dob", "national_id"} & set(fields["payee"]))
        self.assertEqual((fields["paid"], fields["amount"], fields["withdrawal_fee"], fields["amount_to_pay"]),
                         (True, 50000.0, 1500.0, 51500.0))
        self.assertEqual(fields["provider"], {"code": "NBM", "name": "National Bank", "type": "BANK"})

    def test_the_household_is_the_one_enrolled_in_the_payroll_phase(self):
        enrolled = Group(code="PHASEHH", location=self.payee.location)
        enrolled.save(user=self.user)
        GroupIndividual(group=enrolled, individual=self.payee).save(user=self.user)
        GroupBeneficiary(group=enrolled, benefit_plan=self.phase, status=BeneficiaryStatus.ACTIVE).save(user=self.user)

        self.assertEqual(payment_fields(self.payment)["household"]["code"], "PHASEHH")

    def test_a_payment_not_reconciled_is_not_paid(self):
        BenefitConsumption.objects.filter(pk=self.benefit.pk).update(status=BenefitConsumptionStatus.ACCEPTED,
                                                                     withdrawal_fee=None)
        self.payment.benefit.refresh_from_db()

        fields = payment_fields(self.payment)

        self.assertEqual((fields["paid"], fields["payment_status"]), (False, "Not paid"))
        self.assertEqual((fields["withdrawal_fee"], fields["amount_to_pay"]), (None, None))

    def test_a_consolidated_payroll_is_a_district_wage_sheet(self):
        Payroll.objects.filter(pk=self.payroll.pk).update(payroll_type=Payroll.PayrollType.CONSOLIDATED,
                                                          status=PayrollStatus.APPROVE_FOR_PAYMENT)
        self.payroll.refresh_from_db()

        fields = payroll_fields(self.payroll)

        self.assertEqual((fields["payroll_type"], fields["approved"]), ("CONSOLIDATED", True))
        self.assertEqual(fields["benefit_plan"], {"code": "PAYPH", "name": "Payment phase"})
        self.assertEqual(fields["location"]["district"], {"code": "PAY-R", "name": "Payment R"})
        self.assertIsNone(fields["location"]["ta"])

    def test_a_payroll_is_approved_until_reconciled_but_not_while_pending_or_rejected(self):
        for status, approved in ((PayrollStatus.PENDING_APPROVAL, False), (PayrollStatus.REJECTED, False),
                                 (PayrollStatus.RECONCILED, True)):
            Payroll.objects.filter(pk=self.payroll.pk).update(status=status)
            self.payroll.refresh_from_db()

            self.assertEqual(payroll_fields(self.payroll)["approved"], approved, status)
