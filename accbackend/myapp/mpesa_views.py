# myapp/mpesa_views.py
import json
import logging
from ipaddress import ip_address
from decimal import Decimal
from datetime import date
from urllib.parse import urlsplit
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from django.db import transaction
from importlib import import_module

try:
    _mpesa = import_module('lipa_mpesa')
    MpesaClient = _mpesa.MpesaClient
    parse_stk_callback = _mpesa.parse_stk_callback
    callback_ack = _mpesa.callback_ack
    normalize_amount = _mpesa.normalize_amount
    normalize_phone = _mpesa.normalize_phone
except (ImportError, AttributeError):
    MpesaClient = None

    def parse_stk_callback(payload):
        raise RuntimeError('The lipa_mpesa package is unavailable.')

    def normalize_amount(amount):
        raise RuntimeError('The lipa_mpesa package is unavailable.')

    def normalize_phone(phone):
        raise RuntimeError('The lipa_mpesa package is unavailable.')

    def callback_ack():
        return {'ResultCode': 0, 'ResultDesc': 'Accepted'}

from myapp.models import FeePayment, PendingMpesaPayment, Student
from myapp import services

logger = logging.getLogger(__name__)


def _callback_response():
    acknowledgement = callback_ack()
    if isinstance(acknowledgement, JsonResponse):
        return acknowledgement
    return JsonResponse(acknowledgement)


def _callback_url_error(callback_url):
    try:
        parsed = urlsplit(callback_url)
        hostname = parsed.hostname
    except ValueError:
        return 'Configure a valid public HTTPS M-Pesa callback URL.'

    if (
        parsed.scheme != 'https'
        or not hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path != '/api/mpesa/callback/'
    ):
        return (
            'Configure a public HTTPS callback URL ending in '
            '/api/mpesa/callback/.'
        )

    hostname = hostname.lower().rstrip('.')
    if hostname == 'localhost' or hostname.endswith(('.localhost', '.local')):
        return 'The M-Pesa callback URL must use a publicly reachable host, not localhost.'

    try:
        if not ip_address(hostname).is_global:
            return 'The M-Pesa callback URL must use a publicly reachable host.'
    except ValueError:
        pass

    return None


# Initialize the client using your settings
try:
    client = MpesaClient.from_django()
except Exception as exc:
    logger.warning('M-Pesa client is unavailable: %s', exc)
    client = None


@csrf_exempt
def initiate_stk_push(request):
    """
    Called by the React Parent Portal when they click 'Pay'.
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Sign in before initiating a payment.'}, status=401)

    if not client:
        return JsonResponse({'error': 'M-Pesa is not configured on the server.'}, status=503)

    callback_error = _callback_url_error(settings.MPESA.get('CALLBACK_URL', ''))
    if callback_error:
        return JsonResponse({'error': callback_error}, status=503)

    try:
        data = json.loads(request.body)
        phone = data.get('phone')
        amount = data.get('amount')
        student_id = data.get('student_id')

        if not phone or not amount or not student_id:
            return JsonResponse({'error': 'Missing phone, amount, or student_id'}, status=400)

        try:
            role = request.user.profile.role
            linked_student_id = request.user.profile.student_id
        except AttributeError:
            return JsonResponse({'error': 'Your account is not permitted to initiate payments.'}, status=403)

        if not request.user.is_superuser:
            if role in ('STUDENT', 'PARENT'):
                if linked_student_id is None or str(linked_student_id) != str(student_id):
                    return JsonResponse({'error': 'You can only pay fees for your linked student.'}, status=403)
            elif role not in ('BURSAR', 'SCHOOL_ADMIN', 'PRINCIPAL'):
                return JsonResponse({'error': 'Your account is not permitted to initiate payments.'}, status=403)

        student = Student.objects.get(pk=student_id)

        normalized_phone = normalize_phone(phone)
        normalized_amount = normalize_amount(amount)

        res = client.stk_push(
            phone=normalized_phone,
            amount=normalized_amount,
            account_reference=f"ADM{student.admission_number}",
            description="School Fees Payment"
        )

        response_code = str(getattr(res, 'response_code', '0'))
        if response_code not in ('', '0'):
            logger.warning('M-Pesa rejected STK request: %s', getattr(res, 'response_description', ''))
            return JsonResponse({
                'error': getattr(res, 'response_description', '') or 'M-Pesa rejected the payment request.'
            }, status=502)

        PendingMpesaPayment.objects.create(
            checkout_request_id=res.checkout_request_id,
            student=student,
            amount=Decimal(normalized_amount),
            phone=normalized_phone
        )

        return JsonResponse({
            'message': 'Prompt sent to phone. Please enter PIN.',
            'checkout_request_id': res.checkout_request_id
        })
    except Student.DoesNotExist:
        return JsonResponse({'error': 'Student not found.'}, status=404)
    except (ValueError, TypeError, json.JSONDecodeError) as e:
        return JsonResponse({'error': str(e) or 'Invalid payment details.'}, status=400)
    except Exception as e:
        logger.exception('M-Pesa STK initiation failed.')
        return JsonResponse({'error': str(e)}, status=400)


@csrf_exempt
def mpesa_callback(request):
    """
    Safaricom calls this URL automatically after the parent enters their PIN.
    """
    if request.method != 'POST':
        return JsonResponse({'ResultCode': 1, 'ResultDesc': 'Method not allowed'})

    try:
        # 1. Parse the callback payload
        cb = parse_stk_callback(request.body)

        if cb.is_successful:
            try:
                with transaction.atomic():
                    # 2. Find the pending payment
                    pending = PendingMpesaPayment.objects.select_for_update().get(
                        checkout_request_id=cb.checkout_request_id
                    )
                    
                    # If we already processed this, ignore it (Safaricom retries)
                    if pending.is_completed:
                        return _callback_response()

                    callback_amount = Decimal(str(cb.amount))
                    if callback_amount != pending.amount:
                        logger.error('M-Pesa callback amount does not match the pending payment.')
                        return _callback_response()

                    # 3. Create the actual FeePayment
                    payment = FeePayment.objects.create(
                        student=pending.student,
                        amount=callback_amount,
                        payment_method='MPESA',
                        transaction_reference=cb.receipt_number,
                        payment_date=date.today(),
                        description=f"M-Pesa Payment from {pending.phone}",
                        idempotency_key=cb.receipt_number or f'MPESA:{cb.checkout_request_id}',
                    )

                    # 4. Post to the General Ledger instantly
                    services.post_fee_payment(
                        fee_payment_id=payment.pk, 
                        posted_by='MPESA_SYSTEM'
                    )

                    # 5. Mark as completed
                    pending.is_completed = True
                    pending.save()

            except PendingMpesaPayment.DoesNotExist:
                logger.warning('M-Pesa callback received for unknown checkout ID.')
            except Exception:
                logger.exception('M-Pesa callback processing failed.')

    except Exception:
        logger.exception('M-Pesa callback parsing failed.')

    # ALWAYS return 200 OK to Safaricom, even on error.
    return _callback_response()