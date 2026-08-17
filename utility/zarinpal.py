# ================================ zarinpal.py ================================
from django.conf import settings
import requests

if settings.SANDBOX:
    ZP_API_REQUEST = "https://sandbox.zarinpal.com/pg/v4/payment/request.json"
    ZP_API_VERIFY = "https://sandbox.zarinpal.com/pg/v4/payment/verify.json"
    ZP_API_STARTPAY = "https://sandbox.zarinpal.com/pg/StartPay/"
else:
    ZP_API_REQUEST = "https://api.zarinpal.com/pg/v4/payment/request.json"
    ZP_API_VERIFY = "https://api.zarinpal.com/pg/v4/payment/verify.json"
    ZP_API_STARTPAY = "https://www.zarinpal.com/pg/StartPay/"


def _error_message(result, fallback):
    errors = result.get("errors")
    if not errors:
        return fallback
    if isinstance(errors, dict):
        return errors.get("message", fallback)
    return str(errors)  # defensive: v4 can return a list for some validation errors


def send_request(*, amount, description: str, callback_url: str, phone: str = '') -> dict:
    """
    Sending payment request to ZarinPal

    :param amount: Payment in Rials. may be int or Decimal — cast to int here, right at the API boundary.
    :param description: a short description of the payment for logs.
    :param callback_url: verify's url address
    :param phone: phone number of customer
    :return: a dict; never redirects — the caller (Temp_purchase) decides what to do.
    """
    data = {
        "merchant_id": settings.MERCHANT,
        "amount": int(amount),
        "description": description,
        "callback_url": callback_url,
        "metadata": {"mobile": phone} if phone else {},
    }

    try:
        response = requests.post(ZP_API_REQUEST, json=data, timeout=10)
    except requests.exceptions.Timeout:
        return {"status": False, "code": "timeout", "message": "زمان اتصال به زرین پال به پایان رسید."}
    except requests.exceptions.ConnectionError:
        return {"status": False, "code": "connection_error", "message": "امکان برقراری اتصال با زرین پال وجود نداشت."}

    try:
        result = response.json()
    except ValueError:
        return {"status": False, "code": "invalid_json", "message": "زرین پال یک پاسخ JSON نامعتبر برگرداند."}

    if response.status_code != 200:
        return {"status": False, "code": response.status_code,
                "message": _error_message(result, "درخواست به زرین پال ناموفق بود.")}

    if result.get("errors"):
        errors = result["errors"]
        return {"status": False,
                "code": errors.get("code") if isinstance(errors, dict) else None,
                "message": _error_message(result, "زرین پال یک خطا برگرداند.")}

    data_response = result.get("data", {})
    if data_response.get("code") == 100:
        authority = data_response["authority"]
        return {"status": True, "url": ZP_API_STARTPAY + authority, "authority": authority}

    return {"status": False, "code": data_response.get("code"),
            "message": data_response.get("message", "پاسخ ناشناخته‌ای از زرین پال دریافت شد.")}


def verify(*, authority: str, amount):
    """
    amount must be the exact value originally sent — from Payment.gateway_amount, never recalculated.
    code 100 = verified now. code 101 = already verified in an earlier call — both are success;
    the caller's Payment/Order status checks decide whether it still needs to be applied.
    """
    data = {
        "merchant_id": settings.MERCHANT,
        "amount": int(amount),
        "authority": authority,
    }

    try:
        response = requests.post(ZP_API_VERIFY, json=data, timeout=10)
    except requests.exceptions.Timeout:
        return {"status": False, "code": "timeout", "message": "زمان اتصال به زرین پال به پایان رسید."}
    except requests.exceptions.ConnectionError:
        return {"status": False, "code": "connection_error", "message": "امکان برقراری اتصال با زرین پال وجود نداشت."}

    try:
        result = response.json()
    except ValueError:
        return {"status": False, "code": "invalid_json", "message": "زرین پال یک پاسخ JSON نامعتبر برگرداند."}

    if response.status_code != 200:
        return {"status": False, "code": response.status_code,
                "message": _error_message(result, "درخواست تأیید پرداخت ناموفق بود.")}

    if result.get("errors"):
        errors = result["errors"]
        return {"status": False,
                "code": errors.get("code") if isinstance(errors, dict) else None,
                "message": _error_message(result, "زرین پال یک خطا برگرداند.")}

    data_response = result.get("data", {})
    code = data_response.get("code")
    if code in (100, 101):
        return {"status": True, "code": code, "ref_id": data_response.get("ref_id")}

    return {"status": False, "code": code, "message": data_response.get("message", "تأیید پرداخت ناموفق بود.")}