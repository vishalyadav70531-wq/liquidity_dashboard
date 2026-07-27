"""
kite_auth.py

Automated Kite login: user_id + password + TOTP se access_token
generate karta hai -- koi manual browser step / request_token paste
nahi karna padta. AWS par unattended cron/systemd run ke liye zaroori.
"""

import logging
import re
from urllib.parse import parse_qs, urlparse

import pyotp
import requests
from kiteconnect import KiteConnect

logger = logging.getLogger(__name__)


def get_access_token(
    api_key: str, api_secret: str, user_id: str, password: str, totp_key: str
) -> str:
    session = requests.Session()

    # Step 1: user_id + password
    r = session.post(
        "https://kite.zerodha.com/api/login",
        data={"user_id": user_id, "password": password},
    )
    r.raise_for_status()
    request_id = r.json()["data"]["request_id"]

    # Step 2: TOTP (2FA)
    totp = pyotp.TOTP(totp_key).now()
    r = session.post(
        "https://kite.zerodha.com/api/twofa",
        data={
            "user_id": user_id,
            "request_id": request_id,
            "twofa_value": totp,
            "twofa_type": "totp",
            "skip_session": True,
        },
    )
    r.raise_for_status()

    # Step 3: Kite Connect redirect chain -> request_token
    kite = KiteConnect(api_key=api_key)
    try:
        resp = session.get(kite.login_url())
        request_token = parse_qs(urlparse(resp.url).query)["request_token"][0]
    except Exception as exc:
        # redirect_url shaayad reachable na ho -- error text se hi
        # request_token nikaal lete hain (requests iski URL exception
        # message me chhod deta hai)
        match = re.search(r"request_token=([A-Za-z0-9]+)", str(exc))
        if not match:
            raise RuntimeError(f"request_token nahi mila: {exc}") from exc
        request_token = match.group(1)

    logger.info("Kite login step complete, generating session...")
    session_data = kite.generate_session(
        request_token=request_token, api_secret=api_secret
    )
    return session_data["access_token"]
