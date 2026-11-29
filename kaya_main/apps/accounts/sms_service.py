import hashlib
import logging
import secrets
from django.conf import settings
from django.core.cache import cache
from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client

logger = logging.getLogger(__name__)

OTP_TTL = 300          # 5 minutes
RESEND_COOLDOWN = 30   # 30 seconds
MAX_ATTEMPTS = 5


def _hash_otp(mobile: str, code: str) -> str:
    payload = f"{settings.SECRET_KEY}:{mobile}:{code}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _get_twilio_verify_service():
    if not (
        getattr(settings, "TWILIO_ACCOUNT_SID", None)
        and getattr(settings, "TWILIO_AUTH_TOKEN", None)
        and getattr(settings, "TWILIO_VERIFY_SERVICE_SID", None)
    ):
        return None
    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
    return client.verify.v2.services(settings.TWILIO_VERIFY_SERVICE_SID)


def get_resend_remaining(mobile: str) -> int:
    cooldown_key = f"otp:cooldown:{mobile}"
    ttl = cache.ttl(cooldown_key) if hasattr(cache, "ttl") else None
    if ttl and ttl > 0:
        return int(ttl)
    return RESEND_COOLDOWN if cache.get(cooldown_key) else 0


def send_mobile_otp(mobile: str):
    """
    Send a 6-digit OTP via Twilio Verify, with a secure local cache-backed
    fallback in DEBUG mode when Twilio is unavailable or rejects trial numbers.

    Returns: (success: bool, mode: str, detail: str | None)
    """
    cooldown_key = f"otp:cooldown:{mobile}"
    if cache.get(cooldown_key):
        return False, "cooldown", "Please wait 30 seconds before requesting another OTP."

    service = _get_twilio_verify_service()
    if service is not None:
        try:
            verification = service.verifications.create(
                to=f"+91{mobile}",
                channel="sms",
            )
            if verification.status in ("pending", "approved"):
                cache.set(cooldown_key, True, RESEND_COOLDOWN)
                return True, "twilio", None
            logger.warning("Unexpected Twilio verification status: %s", verification.status)
        except TwilioRestException as exc:
            logger.warning(
                "Twilio send OTP failed: code=%s message=%s",
                exc.code,
                exc.msg,
            )
        except Exception as exc:
            logger.warning("Twilio send OTP error: %s", exc)

    if getattr(settings, "OTP_DEV_FALLBACK", False):
        otp_code = f"{secrets.randbelow(900000) + 100000}"
        cache.set(
            f"otp:local:{mobile}",
            {"hash": _hash_otp(mobile, otp_code), "attempts": 0},
            OTP_TTL,
        )
        cache.set(cooldown_key, True, RESEND_COOLDOWN)
        logger.info("DEV OTP generated for +91%s: %s", mobile, otp_code)
        return True, "local", otp_code

    return False, "error", "Could not send OTP right now. Please try again later."


def verify_mobile_otp(mobile: str, code: str, mode: str = "twilio"):
    """
    Verify a 6-digit OTP against local cache (when mode == 'local') or Twilio Verify.
    Returns: (approved: bool, error_message: str | None)
    """
    if mode == "local":
        record = cache.get(f"otp:local:{mobile}")
        if not record:
            return False, "OTP expired or not found. Please request a new OTP."

        if record["attempts"] >= MAX_ATTEMPTS:
            cache.delete(f"otp:local:{mobile}")
            return False, "Too many incorrect attempts. Please request a new OTP."

        expected_hash = record["hash"]
        actual_hash = _hash_otp(mobile, code)
        if secrets.compare_digest(expected_hash, actual_hash):
            cache.delete(f"otp:local:{mobile}")
            cache.delete(f"otp:cooldown:{mobile}")
            return True, None

        record["attempts"] += 1
        cache.set(f"otp:local:{mobile}", record, OTP_TTL)
        remaining = MAX_ATTEMPTS - record["attempts"]
        return False, f"Incorrect OTP. {remaining} attempt(s) remaining."

    service = _get_twilio_verify_service()
    if service is None:
        return False, "OTP service is not configured."

    try:
        result = service.verification_checks.create(
            to=f"+91{mobile}",
            code=code,
        )
        if result.status == "approved":
            cache.delete(f"otp:cooldown:{mobile}")
            return True, None
        return False, "Incorrect or expired OTP."
    except TwilioRestException as exc:
        logger.warning(
            "Twilio OTP verification failed: code=%s message=%s",
            exc.code,
            exc.msg,
        )
        return False, "OTP verification failed. Check the code or request a new one."
    except Exception as exc:
        logger.warning("Twilio verification error: %s", exc)
        return False, "Unable to verify OTP right now. Please try again."
