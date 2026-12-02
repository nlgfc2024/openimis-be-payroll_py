import logging

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from rest_framework import status, views
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from core.utils import DefaultStorageFileHandler
from core.views import check_user_rights
from payroll.apps import PayrollConfig
from payroll.models import Payroll, CsvReconciliationUpload
from payroll.payments_registry import PaymentMethodStorage
from payroll.services import CsvReconciliationService
from payroll.benefit_plan_access import get_authorized_payroll

logger = logging.getLogger(__name__)


@api_view(["POST"])
@permission_classes([check_user_rights(PayrollConfig.gql_payroll_create_perms, )])
def send_callback_to_openimis(request):
    try:
        user = request.user
        payroll_id, response_from_gateway, rejected_bills = \
            _resolve_send_callback_to_imis_args(request)
        payroll = get_authorized_payroll(user, payroll_id)
        strategy = PaymentMethodStorage.get_chosen_payment_method(payroll.payment_method)
        if strategy:
            # save the reponse from gateway in openIMIS
            strategy.acknowledge_of_reponse_view(
                payroll,
                response_from_gateway,
                user,
                rejected_bills
            )
        return Response({'success': True, 'error': None}, status=201)
    except ValueError as exc:
        logger.error("Error while sending callback to openIMIS", exc_info=exc)
        return Response({'success': False, 'error': str(exc)}, status=400)
    except PermissionDenied as exc:
        return Response({'success': False, 'error': str(exc)}, status=403)
    except Exception as exc:
        logger.error("Unexpected error while sending callback to openIMIS", exc_info=exc)
        return Response({'success': False, 'error': str(exc)}, status=500)


def _resolve_send_callback_to_imis_args(request):
    payroll_id = request.data.get('payroll_id')
    response_from_gateway = request.data.get('response_from_gateway')
    rejected_bills = request.data.get('rejected_bills')
    if not payroll_id:
        raise ValueError('Payroll Id not provided')
    if not response_from_gateway:
        raise ValueError('Response from gateway not provided')
    if rejected_bills is None:
        raise ValueError('Rejected Bills not provided')

    return payroll_id, response_from_gateway, rejected_bills


class CSVReconciliationAPIView(views.APIView):
    permission_classes = [check_user_rights(PayrollConfig.gql_csv_reconciliation_create_perms, )]

    def get(self, request):
        try:
            payroll_id = request.GET.get('payroll_id')
            get_blank = request.GET.get('blank')
            get_blank_bool = get_blank.lower() == 'true'

            if get_blank_bool:
                service = CsvReconciliationService(request.user)
                in_memory_file = service.download_reconciliation(payroll_id)
                response = Response(headers={'Content-Disposition': 'attachment; filename="reconciliation.xlsx"'},
                                    content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                response.content = in_memory_file.getvalue()
                return response
            else:
                upload_id = request.GET.get("upload_id")
                file_name = request.GET.get("payroll_file_name")
                get_authorized_payroll(request.user, payroll_id)
                upload = CsvReconciliationUpload.objects.filter(
                    id=upload_id, payroll_id=payroll_id, is_deleted=False,
                ).first() if upload_id else None
                path = upload.storage_key if upload and upload.storage_key else (
                    PayrollConfig.get_payroll_payment_file_path(payroll_id, file_name)
                )
                file_handler = DefaultStorageFileHandler(path)
                if upload:
                    file_name = file_name or upload.file_name
                    service = CsvReconciliationService(request.user)
                    review_file = service.download_upload_review(
                        upload, file_handler.get_file_content(),
                    )
                    response = Response(
                        headers={"Content-Disposition": f'attachment; filename="{file_name.rsplit(".", 1)[0]}_review.csv"'},
                        content_type="text/csv",
                    )
                    response.content = review_file.getvalue()
                    return response
                return file_handler.get_file_response_csv(file_name)
        except (ValueError, ValidationError) as exc:
            logger.error("Error while generating CSV reconciliation", exc_info=exc)
            return Response({'success': False, 'error': str(exc)}, status=400)
        except PermissionDenied as exc:
            return Response({'success': False, 'error': str(exc)}, status=403)
        except FileNotFoundError as exc:
            logger.error("File not found", exc_info=exc)
            return Response({'success': False, 'error': str(exc)}, status=404)
        except Exception as exc:
            logger.error("Error while generating CSV reconciliation", exc_info=exc)
            return Response({'success': False, 'error': str(exc)}, status=500)

    @transaction.atomic
    def post(self, request):
        upload = CsvReconciliationUpload()
        payroll_id = request.GET.get('payroll_id')
        try:
            file = request.FILES.get("file")
            if not file:
                raise ValueError("No CSV file was provided")
            authorized_payroll = get_authorized_payroll(request.user, payroll_id)
            upload.save(username=request.user.login_name)
            target_file_path = PayrollConfig.get_payroll_payment_file_path(
                payroll_id, f"{upload.id}_{file.name}",
            )
            upload.file_name = file.name
            upload.storage_key = target_file_path
            file_handler = DefaultStorageFileHandler(target_file_path)
            file_handler.check_file_path()
            # Keep the submitted source before validation so a user can
            # download the reviewed/error file even when validation fails.
            file_handler.save_file(file)
            service = CsvReconciliationService(request.user)
            _, errors, summary = service.upload_reconciliation(payroll_id, file, upload)
            upload.save(username=request.user.login_name)
            return Response({
                "success": True,
                "error": errors,
                "upload_id": str(upload.id),
                "status": upload.status,
                "summary": summary,
            }, status=201)
        except PermissionDenied as exc:
            return Response({
                "success": False, "error": str(exc), "upload_id": None,
            }, status=status.HTTP_403_FORBIDDEN)
        except (ValueError, ValidationError) as exc:
            logger.info("CSV reconciliation upload rejected: %s", exc)
            error = {"code": "validation_error", "message": str(exc)}
            if upload.id:
                upload.error = error
                upload.payroll = locals().get("authorized_payroll")
                upload.status = CsvReconciliationUpload.Status.FAIL
                upload.json_ext = {"extra_info": CsvReconciliationService._upload_summary(upload)}
                upload.save(username=request.user.login_name)
            return Response({
                "success": False,
                "error": error,
                "upload_id": str(upload.id),
                "status": upload.status,
                "summary": CsvReconciliationService._upload_summary(upload),
            }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.error("Error while uploading CSV reconciliation", exc_info=exc)
            error = {
                "code": "upload_processing_failed",
                "message": "The reconciliation file could not be processed. Please correct the file and upload it again.",
            }
            if upload.id:
                upload.error = error
                upload.payroll = locals().get("authorized_payroll")
                upload.status = CsvReconciliationUpload.Status.FAIL
                upload.json_ext = {'extra_info': CsvReconciliationService._upload_summary(upload)}
                upload.save(username=request.user.login_name)
            return Response({
                'success': False,
                'error': error,
                'upload_id': str(upload.id),
                'status': upload.status,
                'summary': CsvReconciliationService._upload_summary(upload),
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
