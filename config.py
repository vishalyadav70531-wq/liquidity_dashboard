"""
config.py

config.txt se credentials padhta hai (ek line me ek value, isi order me):
    1. API_KEY
    2. API_SECRET
    3. USER_ID
    4. PASSWORD
    5. TOTP_KEY

Kahin bhi use karna ho to bas import kar lo:
    from config import API_KEY, API_SECRET, USER_ID, PASSWORD, TOTP_KEY
"""

import os

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.txt")

with open(CONFIG_FILE, "r") as f:
    creds = [line.strip() for line in f if line.strip()]

if len(creds) < 5:
    raise ValueError(
        "config.txt me kam se kam 5 lines honi chahiye "
        "(api_key, api_secret, user_id, password, totp_key). "
        f"Mili sirf {len(creds)}."
    )

API_KEY = creds[0]
API_SECRET = creds[1]
USER_ID = creds[2]
PASSWORD = creds[3]
TOTP_KEY = creds[4]
