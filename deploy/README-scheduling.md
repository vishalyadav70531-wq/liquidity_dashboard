# Auto-start + auto-restart scheduling

Teen cheezein automate ki hain:
1. **UP roz** — market open se pehle service khud start ho jaati hai
2. **RE-UP on crash** — agar process crash ho jaye, systemd khud restart karta hai
3. **DOWN roz** — script khud market close pe gracefully ruk jaati hai (pehle se hai)

## Setup (ek baar)

```bash
sudo cp deploy/mcx-recorder.service /etc/systemd/system/
sudo cp deploy/mcx-recorder.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mcx-recorder.timer
```

⚠️ **`mcx-recorder.service` ko khud `enable` MAT karo** — sirf `.timer`
ko enable karna hai. Timer hi service ko roz sahi time par trigger
karega.

## Verify karo timer set ho gaya

```bash
systemctl list-timers mcx-recorder.timer
```
Output me `NEXT` column me agla trigger time dikhega (Mon-Fri 08:50 AM
IST).

## Kaise kaam karta hai — poora cycle

```
08:50 AM IST (roz, Mon-Fri)
        │
        ▼
mcx-recorder.timer fires
        │
        ▼
mcx-recorder.service start (fresh Kite login, fresh access_token)
        │
        ▼
Script chalti rehti hai... jab tak:
        │
        ├─ Crash ho jaye  → systemd 15 sec baad khud restart karega
        │                   (max 5 tries / 10 min, uske baad rukega)
        │
        └─ Market close (23:30 IST)
           → script khud gracefully ruk jaati hai (exit code 0)
           → ye "crash" nahi hai, isliye systemd restart NAHI karega
           → agle din 08:50 AM timer phir se fresh start karega
```

## 10 din ka data — bina kuch kiye

Bas timer enable karo, aur chhod do. Roz apne aap:
- subah fresh login + fresh file start hogi
- raat ko clean stop hogi
- `raw_wide_matrix/` me roz ek nayi file add hoti jayegi
  (`2026-07-17_CRUDEOIL_WIDE.feather`, `2026-07-18_...`, etc.)

7-10 trading days baad poora dataset ready milega, koi manual restart
nahi karna padega.

## Manual control (kabhi bhi override kar sakte ho)

```bash
sudo systemctl start mcx-recorder     # abhi turant chalu karo
sudo systemctl stop mcx-recorder      # abhi turant band karo (graceful)
sudo systemctl status mcx-recorder    # chal raha hai ya nahi
sudo systemctl status mcx-recorder.timer   # timer ka status
journalctl -u mcx-recorder -f         # live logs
```

## Crash-restart test karna ho (optional)

```bash
sudo systemctl start mcx-recorder
sudo systemctl status mcx-recorder   # PID note karo
sudo kill -9 <PID>                   # force-crash simulate karo
sleep 20
sudo systemctl status mcx-recorder   # naya PID, "active (running)" wapas dikhna chahiye
```

## Turant test karna ho (market open ka wait kiye bina)

Timer file me time temporarily 2 minute aage set karo:
```bash
sudo systemctl edit mcx-recorder.timer
```
Isme daalo (apna abhi ka time + 2 min, 24-hour format):
```ini
[Timer]
OnCalendar=
OnCalendar=*-*-* 14:32:00 Asia/Kolkata
```
```bash
sudo systemctl daemon-reload
sudo systemctl restart mcx-recorder.timer
```
2 minute wait karo, `sudo systemctl status mcx-recorder` check karo.
Test ke baad override hatane ke liye:
```bash
sudo systemctl revert mcx-recorder.timer
sudo systemctl daemon-reload
sudo systemctl restart mcx-recorder.timer
```
