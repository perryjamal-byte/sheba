#!/usr/bin/env python3
"""Cancel all open spot orders on Coinbase and show perp account balance."""
import os
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

import ccxt

api_key    = os.getenv("COINBASE_API_KEY", "")
api_secret = os.getenv("COINBASE_API_SECRET", "").replace("\\n", "\n")

if not api_key:
    print("ERROR: COINBASE_API_KEY not set")
    sys.exit(1)

# ── Cancel open SPOT orders ────────────────────────────────
print("Connecting to Coinbase SPOT...")
spot = ccxt.coinbase({
    "apiKey": api_key, "secret": api_secret,
    "enableRateLimit": True,
    "options": {"defaultType": "spot"},
})
spot.load_markets()

try:
    spot_bal = spot.fetch_balance()
    usdc_spot = float(spot_bal.get("USDC", {}).get("free", 0))
    btc_spot  = float(spot_bal.get("BTC",  {}).get("total", 0))
    print(f"Spot balance — USDC: ${usdc_spot:.2f} | BTC: {btc_spot:.6f}")
except Exception as e:
    print(f"Spot balance error: {e}")

try:
    open_orders = spot.fetch_open_orders()
    if not open_orders:
        print("No open spot orders.")
    else:
        print(f"\nFound {len(open_orders)} open spot orders:")
        for o in open_orders:
            print(f"  {o['id']} | {o['symbol']} {o['side']} {o['amount']} @ ${o['price']}")

        confirm = input("\nCancel ALL open spot orders? (yes/no): ").strip().lower()
        if confirm == "yes":
            cancelled = 0
            for o in open_orders:
                try:
                    spot.cancel_order(o["id"], o["symbol"])
                    print(f"  ✅ Cancelled {o['id']}")
                    cancelled += 1
                except Exception as e:
                    print(f"  ❌ Failed to cancel {o['id']}: {e}")
            print(f"\nCancelled {cancelled}/{len(open_orders)} orders.")
        else:
            print("Cancelled — no orders removed.")
except Exception as e:
    print(f"Open orders error: {e}")

# ── Show PERP account ──────────────────────────────────────
print("\n" + "─"*40)
print("Connecting to Coinbase PERP (swap)...")
try:
    perp = ccxt.coinbase({
        "apiKey": api_key, "secret": api_secret,
        "enableRateLimit": True,
        "options": {"defaultType": "swap"},
    })
    perp.load_markets()
    perp_bal = perp.fetch_balance({"type": "swap"})
    usdc_perp = float(perp_bal.get("USDC", {}).get("free", 0))
    total_perp = float(perp_bal.get("USDC", {}).get("total", 0))
    print(f"Perp balance — Free USDC: ${usdc_perp:.2f} | Total: ${total_perp:.2f}")

    perp_positions = perp.fetch_positions()
    open_pos = [p for p in perp_positions if float(p.get("contracts", 0) or 0) != 0]
    if open_pos:
        print(f"\n{len(open_pos)} open perp positions:")
        for p in open_pos:
            print(f"  {p['symbol']} | {p['side']} | qty={p['contracts']} | PnL=${p.get('unrealizedPnl', 0):.2f}")
    else:
        print("No open perp positions.")
except Exception as e:
    print(f"Perp account error: {e}")
