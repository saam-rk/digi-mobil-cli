"""Mi DIGI API routes (``/v2``) used by the CLI and the ones it is forbidden to call."""

from __future__ import annotations

PREFIX = "/v2"

# Read-only
USER_INFO = "/getUserInfo"
USER_CONTRACTS = "/getUserContracts"
PACKAGES_BY_CONTRACT = "/getUserPackagesByContract"
POSTPAID_MOBILE = "/postpaid-mobiles/{package_id}"
PREPAID_MOBILE = "/prepaid-mobiles/{package_id}"
CONTRACT_INVOICES = "/contract/{contract_id}/invoices"
LAST_INVOICE = "/getLastInvoice"
ESTIMATED_INVOICE = "/contracts/{contract_id}/estimated-invoice"
LAST_RECHARGE = "/getLastRecharge"
TOPUP_HISTORY = "/getTopupHistory"
SERVICES_STATUS = "/getPackageServicesStatus"
COMMERCIAL_CALLS_BLOCK = "/mobiles/{msisdn}/commercial-calls-block"
CALLS_118 = "/getCallsTo118NumberStatus"
PUK = "/getPukNumberByMsisdn"
FIBER = "/fibers/{package_id}"
FIBER_ROUTER = "/fibers/{package_id}/router"
NOTIFICATIONS = "/user-notifications"

# Routes that `digi raw` never lets you call: login, impersonation, administration,
# payments and GETs with side effects (they send emails/SMS, close the session…).
BLOCKED_FRAGMENTS = (
    "login",
    "logout",
    "impersonate",
    "biometric",
    "2fa",
    "modifylanguageentry",
    "deleteuser",
    "forgotuserpassword",
    "recoverpassword",
    "recoveryuser",
    "sendemailregister",
    "sendsmsregister",
    "checksmsregister",
    "sendchangephonecontactsms",
    "sendchangeclientemail",
    "sendrecoveryusercode",
    "generatestoretoken",
    "generatetpv",
    "topupstatus",
    "topupfinish",
    "getmigrationcode",
    "registeruser",
    "activateuser",
    "esim",
    "changeiban",
    "changeuserpassword",
)


def is_blocked(path: str) -> bool:
    p = path.lower().replace("-", "").replace("_", "")
    return any(frag in p for frag in BLOCKED_FRAGMENTS)
