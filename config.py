"""
config.py

Reads credentials from config.txt (one value per line, in the following order):
    1. API_KEY
    2. API_SECRET
    3. USER_ID
    4. PASSWORD
    5. TOTP_KEY

To use these credentials anywhere in the project, simply import them:
    from config import API_KEY, API_SECRET, USER_ID, PASSWORD, TOTP_KEY
"""

import os

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.txt")

with open(CONFIG_FILE, "r") as f:
    creds = [line.strip() for line in f if line.strip()]

if len(creds) < 5:
    raise ValueError(
        "config.txt must contain at least 5 lines "
        "(api_key, api_secret, user_id, password, totp_key). "
        f"Only {len(creds)} found."
    )

API_KEY = creds[0]
API_SECRET = creds[1]
USER_ID = creds[2]
PASSWORD = creds[3]
TOTP_KEY = creds[4]
