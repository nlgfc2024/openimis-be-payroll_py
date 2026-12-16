from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase

from payroll.apps import PayrollConfig
from payroll.services import CsvReconciliationService, PayrollService


class PrimaryRecipientFilterTests(SimpleTestCase):
    @patch("payroll.services.apps.get_model")
    def test_single_project_payroll_uses_its_project_catchment(self, get_model):
        project = SimpleNamespace(micro_catchment=SimpleNamespace(name="Project Catchment"))
        get_model.return_value.objects.filter.return_value.select_related.return_value.first.return_value = project
        payroll = SimpleNamespace(
            json_ext={"filter_criteria": {"project_ids": ["project-id"]}},
        )

        result = CsvReconciliationService(None)._get_payroll_micro_catchment(payroll)

        self.assertEqual(result, "Project Catchment")
        get_model.return_value.objects.filter.assert_called_once_with(
            id="project-id", is_deleted=False,
        )

    def test_multi_project_payroll_has_no_single_project_catchment(self):
        payroll = SimpleNamespace(
            json_ext={"filter_criteria": {"project_ids": ["project-a", "project-b"]}},
        )

        self.assertIsNone(CsvReconciliationService(None)._get_payroll_micro_catchment(payroll))

    @patch("payroll.services.get_calculation_object")
    def test_group_payroll_passes_explicit_household_enrollments_to_calculation(self, calculation_object):
        calculation = MagicMock()
        calculation_object.return_value = calculation
        payment_plan = SimpleNamespace(calculation="calculation-id")
        payroll = SimpleNamespace(id="payroll-id")
        payment_cycle = SimpleNamespace(id="cycle-id")
        enrollments = MagicMock()
        service = PayrollService(SimpleNamespace(id="user-id"))

        service._generate_benefits(
            payment_plan,
            "2026-10-01",
            "2026-10-31",
            payroll,
            payment_cycle,
            enrollments_queryset=enrollments,
        )

        calculation.calculate_if_active_for_object.assert_called_once_with(
            payment_plan,
            user_id="user-id",
            start_date="2026-10-01",
            end_date="2026-10-31",
            payroll=payroll,
            payment_cycle=payment_cycle,
            enrollments_queryset=enrollments,
        )

    @patch("payroll.services.apps.get_model")
    @patch("payroll.services.Beneficiary.objects.filter")
    def test_project_payroll_requires_a_payable_individual_and_project_enrollment(self, beneficiary_filter, _get_model):
        initial_queryset = MagicMock()
        project_queryset = MagicMock()
        beneficiary_filter.return_value = initial_queryset
        initial_queryset.filter.return_value = project_queryset
        project_queryset.distinct.return_value = project_queryset

        payment_plan = SimpleNamespace(benefit_plan=SimpleNamespace(id="benefit-plan-id"))
        PayrollService(None)._select_beneficiary_based_on_criteria({
            "json_ext": {"filter_criteria": {"project_ids": ["project-id"]}},
        }, payment_plan)

        # PRIMARY recipients, or individuals who belong to no household.
        initial_queryset.filter.assert_called_once()
        self.assertEqual(len(initial_queryset.filter.call_args.args), 1)
        self.assertEqual(initial_queryset.filter.call_args.kwargs, {})
        project_queryset.filter.assert_called_once_with(
            project_enrollments__project__id__in=["project-id"],
            project_enrollments__is_deleted=False,
        )

    @patch("payroll.services.apps.get_model")
    def test_group_payroll_uses_existing_primary_recipient_membership(self, get_model):
        enrollments = MagicMock()
        enrollments.distinct.return_value = enrollments
        get_model.return_value.objects.filter.return_value = enrollments
        payment_plan = SimpleNamespace(benefit_plan=SimpleNamespace(id="benefit-plan-id"))

        result = PayrollService(None)._select_group_enrollments_based_on_criteria(
            {"json_ext": {}}, payment_plan,
        )

        self.assertIs(result, enrollments)
        get_model.assert_called_once_with(
            "project_social_protection", "GroupBeneficiaryProjectEnrollment",
        )
        get_model.return_value.objects.filter.assert_called_once()
        call = get_model.return_value.objects.filter.call_args
        self.assertEqual(call.kwargs, dict(
            group_beneficiary__benefit_plan_id="benefit-plan-id",
            group_beneficiary__status="ACTIVE",
            group_beneficiary__is_deleted=False,
            group_beneficiary__group__groupindividuals__recipient_type="PRIMARY",
            group_beneficiary__group__groupindividuals__is_deleted=False,
            project__is_deleted=False,
            is_deleted=False,
        ))
        # COMPLETED projects, or TRAINING projects when the project module has them.
        self.assertIn(("project__status", "COMPLETED"), call.args[0].children)

    @patch("payroll.services.BenefitConsumption.objects.filter")
    def test_payment_details_are_snapshotted_once_on_generated_benefits(self, benefit_filter):
        benefit = SimpleNamespace(
            json_ext={"extra_info": {"provider_note": "keep"}},
            individual=SimpleNamespace(json_ext={
                "gender": "Female",
                "account_number": "00123456",
                "account_name": "Ada Lovelace",
                "bank": "Example Bank",
                "payment_provider_code": "example-bank",
            }),
            save=MagicMock(),
        )
        benefit_filter.return_value.select_related.return_value = [benefit]
        payroll = SimpleNamespace(id="payroll-id")
        user = SimpleNamespace(id="user-id")
        service = PayrollService(user)

        service._snapshot_kyc_payment_details(payroll)
        self.assertEqual(benefit.json_ext, {
            "extra_info": {"provider_note": "keep"},
            "kyc_payment_details": {
                "gender": "Female",
                "account_number": "00123456",
                "account_name": "Ada Lovelace",
                "bank": "Example Bank",
                "payment_provider_code": "example-bank",
            },
        })

        benefit.individual.json_ext["account_number"] = "99999999"
        service._snapshot_kyc_payment_details(payroll)
        self.assertEqual(
            benefit.json_ext["kyc_payment_details"]["account_number"],
            "00123456",
        )
        self.assertEqual(benefit.save.call_count, 1)

    @patch("payroll.services.BenefitConsumption.objects.filter")
    def test_payment_snapshot_handles_a_benefit_without_an_individual(self, benefit_filter):
        benefit = SimpleNamespace(json_ext=None, individual=None, save=MagicMock())
        benefit_filter.return_value.select_related.return_value = [benefit]

        PayrollService(SimpleNamespace(id="user-id"))._snapshot_kyc_payment_details(
            SimpleNamespace(id="payroll-id")
        )

        self.assertEqual(benefit.json_ext, {
            "kyc_payment_details": {
                "gender": None,
                "account_number": None,
                "account_name": None,
                "bank": None,
                "payment_provider_code": None,
            },
        })
        benefit.save.assert_called_once()

    @patch("payroll.services.PayrollBenefitConsumption.objects.filter")
    @patch("payroll.services.BenefitAttachment.objects.filter")
    @patch("payroll.services.apps.get_model")
    def test_group_benefits_are_reassigned_to_the_primary_recipient(
        self, get_model, attachment_filter, payroll_benefit_filter,
    ):
        enrollments = MagicMock()
        enrollments.values_list.return_value = [("beneficiary-id", "group-id")]
        get_model.return_value.objects.filter.return_value.values_list.return_value = [
            ("group-id", "recipient-id"),
        ]
        benefit = SimpleNamespace(id="benefit-id", individual_id="worker-id", save=MagicMock())
        attachment = SimpleNamespace(
            benefit=benefit,
            benefit_id="benefit-id",
            bill=SimpleNamespace(subject_id="beneficiary-id"),
        )
        attachment_filter.return_value.select_related.return_value = [attachment]
        payroll_benefit_filter.return_value.values_list.return_value = ["benefit-id"]

        PayrollService(SimpleNamespace(id="user-id"))._assign_group_benefits_to_primary_recipients(
            SimpleNamespace(id="payroll-id"), enrollments,
        )

        self.assertEqual(benefit.individual_id, "recipient-id")
        benefit.save.assert_called_once()

    @patch.object(PayrollConfig, "group_benefit_payee", "PRIMARY_WORKER")
    @patch("payroll.services.PayrollBenefitConsumption.objects.filter")
    @patch("payroll.services.BenefitAttachment.objects.filter")
    @patch("payroll.services.authoritative_primary_worker_memberships")
    def test_group_benefits_are_reassigned_to_the_primary_worker_when_configured(
        self, memberships, attachment_filter, payroll_benefit_filter,
    ):
        enrollments = MagicMock()
        enrollments.values_list.return_value = [("beneficiary-id", "group-id")]
        memberships.return_value.filter.return_value.values_list.return_value = [("group-id", "worker-id")]
        benefit = SimpleNamespace(id="benefit-id", individual_id="head-id", save=MagicMock())
        attachment_filter.return_value.select_related.return_value = [SimpleNamespace(
            benefit=benefit, benefit_id="benefit-id", bill=SimpleNamespace(subject_id="beneficiary-id"),
        )]
        payroll_benefit_filter.return_value.values_list.return_value = ["benefit-id"]

        PayrollService(SimpleNamespace(id="user-id"))._assign_group_benefits_to_primary_recipients(
            SimpleNamespace(id="payroll-id"), enrollments,
        )

        self.assertEqual(benefit.individual_id, "worker-id")

    @patch.object(PayrollConfig, "group_benefit_payee", "PRIMARY_WORKER")
    @patch("payroll.services.authoritative_primary_worker_memberships")
    def test_a_household_without_one_primary_worker_fails_the_payroll_naming_it(self, memberships):
        enrollments = MagicMock()
        enrollments.values_list.return_value = [("one-worker", "group-1"), ("two-workers", "group-2")]
        memberships.return_value.filter.return_value.values_list.return_value = [
            ("group-1", "worker-1"), ("group-2", "worker-2"), ("group-2", "worker-3"),
        ]

        with self.assertRaisesMessage(ValidationError, "Households without one: two-workers."):
            PayrollService(SimpleNamespace(id="user-id"))._assign_group_benefits_to_primary_recipients(
                SimpleNamespace(id="payroll-id"), enrollments,
            )

    @patch("payroll.services.BenefitConsumption.objects.filter")
    def test_reconciliation_export_uses_saved_payroll_benefits(self, benefit_filter):
        queryset = MagicMock()
        queryset.distinct.return_value = queryset
        queryset.exists.return_value = True
        benefit_filter.return_value = queryset
        payroll = SimpleNamespace(id="payroll-id")

        result = CsvReconciliationService(None)._get_benefit_consumption_qs(payroll)

        self.assertIs(result, queryset)
        benefit_filter.assert_called_once_with(
            payrollbenefitconsumption__payroll=payroll,
            is_deleted=False,
        )


class LeftOutRecordTests(SimpleTestCase):
    """The payroll keeps who its calculation left out, and why."""

    def generate(self, result, json_ext=None):
        payroll = MagicMock(id="payroll-id", json_ext=json_ext)
        calculation = MagicMock()
        calculation.calculate_if_active_for_object.return_value = result
        with patch("payroll.services.get_calculation_object", return_value=calculation):
            PayrollService(SimpleNamespace(id="user-id", login_name="officer"))._generate_benefits(
                SimpleNamespace(calculation="calculation-id"), "2026-10-01", "2026-10-31", payroll,
                SimpleNamespace(id="cycle-id"), enrollments_queryset=MagicMock(),
            )
        return payroll

    def test_the_left_out_entries_are_kept_with_the_filter_criteria(self):
        item = {"enrollment_id": "e1", "beneficiary": "Jane Banda", "project": "Road A",
                "reason": "tranche one is not reconciled yet"}
        payroll = self.generate({"message": "done", "left_out": [item]}, {"filter_criteria": {"project_ids": ["p"]}})
        self.assertEqual(payroll.json_ext, {
            "filter_criteria": {"project_ids": ["p"]},
            "left_out": {"count": 1, "items": [item]},
        })
        payroll.save.assert_called_once_with(username="officer")

    def test_only_the_first_entries_are_kept_but_all_are_counted(self):
        items = [{"enrollment_id": str(number)} for number in range(1005)]
        payroll = self.generate({"left_out": items})
        self.assertEqual(payroll.json_ext["left_out"]["count"], 1005)
        self.assertEqual(payroll.json_ext["left_out"]["items"], items[:1000])

    def test_a_payroll_with_nobody_left_out_is_not_changed(self):
        for result in ({"message": "done", "left_out": []}, "done", None):
            with self.subTest(result=result):
                payroll = self.generate(result, {"filter_criteria": {}})
                self.assertEqual(payroll.json_ext, {"filter_criteria": {}})
                payroll.save.assert_not_called()


class FailedInvoicesPayrollLeftOutTests(TestCase):
    """A payroll created from failed invoices starts as a copy of its source, json_ext
    included, but must not keep the source's list of who was left out."""

    def test_the_source_left_out_list_is_not_copied(self):
        payroll = MagicMock(id="new-payroll-id")
        json_ext = {
            "filter_criteria": {"project_ids": ["p"]},
            "left_out": {"count": 1, "items": [{"enrollment_id": "e1"}]},
        }
        service = PayrollService(SimpleNamespace(id="user-id", login_name="officer"))
        with patch.multiple(
            PayrollService,
            _get_payment_plan=MagicMock(),
            _get_payment_cycle=MagicMock(),
            _apply_payment_cycle_dates=MagicMock(),
            _get_project_names=MagicMock(return_value=[]),
            _get_dates_parameter=MagicMock(return_value=(None, None)),
            _save_payroll=MagicMock(return_value=(payroll, {"success": True})),
            _generate_benefits=MagicMock(),
            _move_benefit_consumptions=MagicMock(),
            create_accept_payroll_task=MagicMock(),
        ):
            result = service.create({
                "name": "Recovered payroll",
                "json_ext": json_ext,
                "from_failed_invoices_payroll_id": "source-payroll-id",
            })

            self.assertEqual(result, {"success": True})
            saved = PayrollService._save_payroll.call_args.args[0]
            self.assertEqual(saved["json_ext"], {"filter_criteria": {"project_ids": ["p"]}})
            PayrollService._move_benefit_consumptions.assert_called_once_with(payroll, "source-payroll-id")
            PayrollService._generate_benefits.assert_not_called()
