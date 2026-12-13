import sys
import os

vendor_path = os.path.join(os.path.dirname(__file__), "vendor")
if vendor_path not in sys.path:
    sys.path.insert(0, vendor_path)

import makefun_bot

_mint_first_price = {}
_mint_entry_price = {}
_mint_bought = set()
_total_buys_count = 0


def get_slot(state):
    if hasattr(state, "slot"):
        return state.slot
    return getattr(state, "current_slot", 0)


def calculate_price(curve):
    v_quote = getattr(curve, "virtual_quote_reserves", 0)
    v_token = getattr(curve, "virtual_token_reserves", 0)
    if v_token <= 0:
        return 0.0
    return v_quote / v_token


def on_batch(state, batch):
    global _total_buys_count
    orders = []
    current_slot = get_slot(state)
    positions = state.positions
    curves = state.curves

    sorted_mints = sorted(curves.keys())

    # 1. Manage Exits
    for mint in sorted_mints:
        if mint not in positions:
            continue
        pos = positions[mint]
        curve = curves.get(mint)
        if not curve:
            continue

        token_amt = getattr(pos, "token_amount", 0)
        if token_amt <= 0:
            continue

        current_price = calculate_price(curve)
        entry_price = _mint_entry_price.get(mint, current_price)
        pnl_ratio = current_price / max(1e-9, entry_price)

        buy_slot = getattr(pos, "created_slot", current_slot)
        age = current_slot - buy_slot

        r_quote = getattr(curve, "real_quote_reserves", 0)

        should_sell = False
        if pnl_ratio >= 1.30:
            should_sell = True
        elif pnl_ratio <= 0.88:
            should_sell = True
        elif age > 400:
            should_sell = True
        elif r_quote >= 75 * 10**9:
            should_sell = True

        if should_sell and len(orders) < 16:
            orders.append(
                {
                    "side": "sell",
                    "mint": mint,
                    "token_amount": token_amt,
                    "max_slippage_bps": 800,
                }
            )

    # 2. Manage Entries
    open_count = state.committed_position_count()
    if open_count >= 5 or _total_buys_count >= 40:
        return orders

    for mint in sorted_mints:
        if mint in positions:
            continue
        if mint in _mint_bought:
            continue
        if open_count + len([o for o in orders if o["side"] == "buy"]) >= 5:
            break
        if len(orders) >= 16:
            break
        if _total_buys_count >= 40:
            break

        curve = curves.get(mint)
        if not curve or getattr(curve, "complete", False):
            continue

        current_price = calculate_price(curve)
        if mint not in _mint_first_price:
            _mint_first_price[mint] = current_price

        first_price = _mint_first_price[mint]
        r_quote = getattr(curve, "real_quote_reserves", 0)
        trades_count = getattr(curve, "trades", 0)

        # Conditions check
        if not (3 * 10**9 <= r_quote <= 60 * 10**9):
            continue
        if trades_count < 15:
            continue
        if first_price <= 0 or (current_price / first_price) < 1.25:
            continue

        max_buy = state.max_buy_lamports(mint)
        target_size = min(max_buy, 100_000_000)
        if target_size < 20_000_000:
            continue

        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": target_size,
                "max_slippage_bps": 800,
            }
        )
        _mint_bought.add(mint)
        _mint_entry_price[mint] = current_price
        _total_buys_count += 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
