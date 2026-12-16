from django.apps import apps
from django.conf import settings

is_unit_test_env = getattr(settings, 'IS_UNIT_TEST_ENV', False)

# Check if the 'opensearch_reports' app is in INSTALLED_APPS
if 'opensearch_reports' in apps.app_configs and not is_unit_test_env:
    from opensearch_reports.service import BaseSyncDocument
    from django_opensearch_dsl import fields as opensearch_fields
    from django_opensearch_dsl.registries import registry
    from payroll.models import (
        Payroll,
        PayrollBenefitConsumption,
        BenefitConsumption,
        BenefitAttachment
    )
    from payment_cycle.models import PaymentCycle
    from contribution_plan.models import PaymentPlan
    from individual.models import Individual
    from invoice.models import Bill
    from payroll.reporting import payroll_fields
    from payroll.report_sync import payroll_report_action

    def _code_and_name():
        return opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(), 'name': opensearch_fields.KeywordField(),
        })

    @registry.register_document
    class PayrollDocument(BaseSyncDocument):
        DASHBOARD_NAME = 'Payment'

        name = opensearch_fields.KeywordField()
        status = opensearch_fields.KeywordField()
        payment_method = opensearch_fields.KeywordField()
        date_created = opensearch_fields.DateField()
        payment_plan = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(),
            'name': opensearch_fields.KeywordField(),
        })
        payment_cycle = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(),
            'name': opensearch_fields.KeywordField(),
            'status': opensearch_fields.KeywordField(),
            'start_date': opensearch_fields.DateField(),
            'end_date': opensearch_fields.DateField(),
        })
        # Report fields: Phase, type and district, as named in the other report indexes, so the same filters apply
        benefit_plan = _code_and_name()
        payroll_type = opensearch_fields.KeywordField()
        location = opensearch_fields.ObjectField(properties={
            level: _code_and_name() for level in ('district', 'ta', 'gvh', 'village')
        })
        approved = opensearch_fields.BooleanField()

        class Index:
            name = 'payroll'
            settings = {
                'number_of_shards': 1,
                'number_of_replicas': 0
            }
            auto_refresh = True

        class Django:
            model = Payroll
            fields = [
                'id'
            ]
            related_models = [PaymentPlan, PaymentCycle]
            queryset_pagination = 5000

        def get_queryset(self, *args, **kwargs):
            return super().get_queryset(*args, **kwargs).filter(is_deleted=False).exclude(
                status=PayrollStatus.REJECTED).select_related('payment_plan', 'payment_cycle', 'district')

        def _get_actions(self, object_list, action):
            for payroll in object_list:
                yield from super()._get_actions([payroll], payroll_report_action(payroll, action))

        def bulk(self, actions, using=None, from_celery=False, **kwargs):
            # Removing a payroll that was never indexed isn't an error
            kwargs.setdefault('ignore_status', (404,))
            return super().bulk(actions, using=using, from_celery=from_celery, **kwargs)

        def get_instances_from_related(self, related_instance):
            if isinstance(related_instance, PaymentPlan):
                return Payroll.objects.filter(payment_plan=related_instance)
            elif isinstance(related_instance, PaymentCycle):
                return Payroll.objects.filter(payment_cycle=related_instance)

        def _report_fields(self, instance):
            # One computation per document, shared by the prepare_* methods
            cached = getattr(instance, '_report_fields', None)
            if cached is None:
                cached = instance._report_fields = payroll_fields(instance)
            return cached

        def prepare_benefit_plan(self, instance):
            return self._report_fields(instance)['benefit_plan']

        def prepare_payroll_type(self, instance):
            return self._report_fields(instance)['payroll_type']

        def prepare_location(self, instance):
            return self._report_fields(instance)['location']

        def prepare_approved(self, instance):
            return self._report_fields(instance)['approved']

    @registry.register_document
    class BenefitConsumptionDocument(BaseSyncDocument):
        DASHBOARD_NAME = 'Payment'

        photo = opensearch_fields.KeywordField()
        code = opensearch_fields.KeywordField()
        date_due = opensearch_fields.DateField()
        date_created = opensearch_fields.DateField()
        amount = opensearch_fields.KeywordField()
        type = opensearch_fields.KeywordField()
        status = opensearch_fields.KeywordField()
        json_ext = opensearch_fields.ObjectField()
        individual = opensearch_fields.ObjectField(properties={
            'first_name': opensearch_fields.KeywordField(),
            'last_name': opensearch_fields.KeywordField(),
            'dob': opensearch_fields.DateField(),
        })

        class Index:
            name = 'benefit_consumption'
            settings = {
                'number_of_shards': 1,
                'number_of_replicas': 0
            }
            auto_refresh = True

        class Django:
            model = BenefitConsumption
            related_models = [Individual]
            fields = [
                'id'
            ]
            queryset_pagination = 5000

        def get_instances_from_related(self, related_instance):
            if isinstance(related_instance, Individual):
                return BenefitConsumption.objects.filter(individual=related_instance)

    @registry.register_document
    class PayrollBenefitConsumptionDocument(BaseSyncDocument):
        DASHBOARD_NAME = 'Payment'

        payroll = opensearch_fields.ObjectField(properties={
            'name': opensearch_fields.KeywordField(),
            'status': opensearch_fields.KeywordField(),
            'payment_method': opensearch_fields.KeywordField(),
            'date_created': opensearch_fields.DateField(),
            'payment_plan': opensearch_fields.ObjectField(properties={
                'code': opensearch_fields.KeywordField(),
                'name': opensearch_fields.KeywordField(),
            }),
            'payment_cycle': opensearch_fields.ObjectField(properties={
                'code': opensearch_fields.KeywordField(),
                'status': opensearch_fields.KeywordField(),
                'start_date': opensearch_fields.DateField(),
                'end_date': opensearch_fields.DateField(),
            })
        })
        benefit = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(),
            'status': opensearch_fields.KeywordField(),
            'type': opensearch_fields.KeywordField(),
            'amount': opensearch_fields.KeywordField(),
            'photo': opensearch_fields.KeywordField(),
            'date_due': opensearch_fields.DateField(),
            'individual': opensearch_fields.ObjectField(
                properties={
                    'first_name': opensearch_fields.KeywordField(),
                    'last_name': opensearch_fields.KeywordField(),
                    'dob': opensearch_fields.DateField(),
                }
            )
        })

        class Index:
            name = 'payroll_benefit_consumption'
            settings = {
                'number_of_shards': 1,
                'number_of_replicas': 0
            }
            auto_refresh = True

        class Django:
            model = PayrollBenefitConsumption
            related_models = [Payroll, BenefitConsumption]
            fields = [
                'id'
            ]
            queryset_pagination = 5000

        def get_instances_from_related(self, related_instance):
            if isinstance(related_instance, Payroll):
                return PayrollBenefitConsumption.objects.filter(payroll=related_instance)
            elif isinstance(related_instance, BenefitConsumption):
                return PayrollBenefitConsumption.objects.filter(benefit=related_instance)

    @registry.register_document
    class BenefitAttachmentDocument(BaseSyncDocument):
        DASHBOARD_NAME = 'Invoice'

        bill = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(),
            'code_ext': opensearch_fields.KeywordField(),
            'code_tp': opensearch_fields.KeywordField(),
            'status': opensearch_fields.KeywordField(),
            'currency_code': opensearch_fields.KeywordField(),
            'note': opensearch_fields.KeywordField(),
            'terms': opensearch_fields.KeywordField(),
            'date_created': opensearch_fields.DateField(),
            'date_due': opensearch_fields.DateField(),
            'date_payed': opensearch_fields.DateField(),
            'amount_total': opensearch_fields.KeywordField(),
        })
        benefit = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(),
            'status': opensearch_fields.KeywordField(),
            'type': opensearch_fields.KeywordField(),
            'amount': opensearch_fields.KeywordField(),
            'photo': opensearch_fields.KeywordField(),
            'date_due': opensearch_fields.DateField(),
            'individual': opensearch_fields.ObjectField(properties={
                'first_name': opensearch_fields.KeywordField(),
                'last_name': opensearch_fields.KeywordField(),
                'dob': opensearch_fields.DateField(),
            })
        })
        payroll = opensearch_fields.NestedField(properties={
            'name': opensearch_fields.KeywordField(),
            'status': opensearch_fields.KeywordField(),
            'payment_method': opensearch_fields.KeywordField(),
            'date_created': opensearch_fields.DateField(),
            'payment_plan': opensearch_fields.ObjectField(properties={
                'code': opensearch_fields.KeywordField(),
                'name': opensearch_fields.KeywordField(),
            }),
            'payment_cycle': opensearch_fields.ObjectField(properties={
                'code': opensearch_fields.KeywordField(),
                'status': opensearch_fields.KeywordField(),
                'start_date': opensearch_fields.DateField(),
                'end_date': opensearch_fields.DateField(),
            })
        })

        class Index:
            name = 'benefit_attachment'
            settings = {
                'number_of_shards': 1,
                'number_of_replicas': 0
            }
            auto_refresh = True

        class Django:
            model = BenefitAttachment
            related_models = [Payroll, Bill, BenefitConsumption]
            fields = [
                'id'
            ]
            queryset_pagination = 5000

        def get_instances_from_related(self, related_instance):
            if isinstance(related_instance, Payroll):
                return BenefitAttachment.objects.filter(
                    benefit__payrollbenefitconsumption__payroll=related_instance
                )
            elif isinstance(related_instance, Bill):
                return BenefitAttachment.objects.filter(bill=related_instance)
            elif isinstance(related_instance, BenefitConsumption):
                return BenefitAttachment.objects.filter(benefit=related_instance)

    import logging

    from kombu.exceptions import OperationalError as BrokerOperationalError
    from django.db.models.signals import post_save
    from django.dispatch import receiver
    from django_opensearch_dsl.apps import DODConfig
    from opensearchpy.exceptions import OpenSearchException
    from payroll.models import PayrollStatus
    from payroll.report_sync import payroll_payments_reported, queue_payroll_payments
    from payroll.reporting import payment_fields

    logger = logging.getLogger(__name__)

    def _named():
        return opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(), 'name': opensearch_fields.KeywordField(),
        })

    @registry.register_document
    class PaymentDocument(BaseSyncDocument):
        """A payment on a standard payroll, for the PWP reports: Phase, cycle, place, payee, amounts and whether
        it was paid. Consolidated payrolls repeat their source payrolls' payments, and rejected payrolls are
        regenerated, so both are left out. A payroll save rebuilds its payments in Celery (report_sync)."""
        DASHBOARD_NAME = 'Payment'

        benefit_plan = _named()
        payment_plan = _named()
        payment_cycle = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(), 'name': opensearch_fields.KeywordField(),
            'start_date': opensearch_fields.DateField(), 'end_date': opensearch_fields.DateField(),
        })
        payroll = opensearch_fields.ObjectField(properties={
            'name': opensearch_fields.KeywordField(), 'status': opensearch_fields.KeywordField(),
            'type': opensearch_fields.KeywordField(), 'district': _named(),
            'date_created': opensearch_fields.DateField(),
        })
        location = opensearch_fields.ObjectField(properties={
            'district': _named(), 'ta': _named(), 'gvh': _named(), 'village': _named(),
        })
        household = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(), 'form_number': opensearch_fields.KeywordField(),
        })
        payee = opensearch_fields.ObjectField(properties={
            'gender': opensearch_fields.KeywordField(),
            'age': opensearch_fields.IntegerField(),
            'age_group': opensearch_fields.KeywordField(),
            'has_kyc': opensearch_fields.BooleanField(),
            'payment_provider_code': opensearch_fields.KeywordField(),
        })
        status = opensearch_fields.KeywordField()
        paid = opensearch_fields.BooleanField()
        payment_status = opensearch_fields.KeywordField()
        amount = opensearch_fields.FloatField()
        withdrawal_fee = opensearch_fields.FloatField()
        amount_to_pay = opensearch_fields.FloatField()
        provider = opensearch_fields.ObjectField(properties={
            'code': opensearch_fields.KeywordField(), 'name': opensearch_fields.KeywordField(),
            'type': opensearch_fields.KeywordField(),
        })
        date_due = opensearch_fields.DateField()

        class Index:
            name = 'payment'
            settings = {'number_of_shards': 1, 'number_of_replicas': 0}
            auto_refresh = True

        class Django:
            model = PayrollBenefitConsumption
            related_models = [BenefitConsumption]
            fields = ['id']
            queryset_pagination = 5000

        def get_queryset(self, *args, **kwargs):
            return super().get_queryset(*args, **kwargs).filter(
                is_deleted=False, payroll__is_deleted=False, benefit__is_deleted=False,
                payroll__payroll_type=Payroll.PayrollType.STANDARD,
            ).exclude(payroll__status=PayrollStatus.REJECTED).select_related(
                'payroll__payment_plan', 'payroll__payment_cycle', 'payroll__district',
                'benefit__individual__location', 'benefit__withdrawal_provider',
            )

        def bulk(self, actions, using=None, from_celery=False, **kwargs):
            try:
                return super().bulk(actions, using=using, from_celery=from_celery, **kwargs)
            except (BrokerOperationalError, OpenSearchException, ConnectionError, TimeoutError, OSError):
                # Indexing must not roll back the database change
                logger.warning("Unable to queue payment OpenSearch synchronization; the database change will "
                               "still be committed.", exc_info=True)
                return None

        def should_index_object(self, obj):
            return not obj.is_deleted and payroll_payments_reported(obj.payroll)

        def get_instances_from_related(self, related_instance):
            if isinstance(related_instance, BenefitConsumption):
                return PayrollBenefitConsumption.objects.filter(benefit=related_instance)

        def _report_fields(self, instance):
            # One computation per document, shared by the prepare_* methods
            cached = getattr(instance, '_report_fields', None)
            if cached is None:
                cached = instance._report_fields = payment_fields(instance)
            return cached

    def _prepare(field):
        return lambda self, instance: self._report_fields(instance)[field]

    for _field in ('benefit_plan', 'payment_plan', 'payment_cycle', 'payroll', 'location', 'household', 'payee',
                   'status', 'paid', 'payment_status', 'amount', 'withdrawal_fee', 'amount_to_pay', 'provider',
                   'date_due'):
        setattr(PaymentDocument, f'prepare_{_field}', _prepare(_field))

    @receiver(post_save, sender=Payroll, dispatch_uid='payroll_report_payments')
    def queue_report_payments(sender, instance, **kwargs):
        if DODConfig.autosync_enabled() and instance.payroll_type == Payroll.PayrollType.STANDARD:
            queue_payroll_payments(instance)
