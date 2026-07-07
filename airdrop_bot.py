#!/usr/bin/env python3
"""Airdrop Sniper Bot - Native + ERC-20 sweep with dust classification + Telegram confirm"""

import time
import json
import requests
from web3 import Web3

# === CONFIG ===
TELEGRAM_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"
CHAT_ID = "YOUR_CHAT_ID"
WALLET_LAMA = "0x_YOUR_OLD_WALLET"  # Web3.to_checksum_address("0x...")
WALLET_BARU = "0x_YOUR_SAFE_WALLET"  # Web3.to_checksum_address("0x...")
PRIVATE_KEY = "YOUR_PRIVATE_KEY"

CHAINS = {
    "Ethereum": {
        "rpc": "https://ethereum.publicnode.com",
        "chain_id": 1, "symbol": "ETH", "explorer": "https://etherscan.io",
        "blockscout": "https://eth.blockscout.com",
    },
    "Base": {
        "rpc": "https://base.publicnode.com",
        "chain_id": 8453, "symbol": "ETH", "explorer": "https://basescan.org",
        "blockscout": "https://base.blockscout.com",
    },
    "Arbitrum": {
        "rpc": "https://arbitrum-one.publicnode.com",
        "chain_id": 42161, "symbol": "ETH", "explorer": "https://arbiscan.io",
        "blockscout": "https://arbitrum.blockscout.com",
    },
    "Optimism": {
        "rpc": "https://mainnet.optimism.io",
        "chain_id": 10, "symbol": "ETH", "explorer": "https://optimistic.etherscan.io",
        "blockscout": "https://optimism.blockscout.com",
    },
    "Polygon": {
        "rpc": "https://polygon-bor.publicnode.com",
        "chain_id": 137, "symbol": "MATIC", "explorer": "https://polygonscan.com",
        "blockscout": "https://polygon.blockscout.com",
    },
    "BSC": {
        "rpc": "https://bsc.publicnode.com",
        "chain_id": 56, "symbol": "BNB", "explorer": "https://bscscan.com",
        "blockscout": None,
    },
}

MIN_RESERVE = 0.0005
CHECK_INTERVAL = 10
GAS_BOOST_PERCENT = 300
GAS_PRIORITY_GWEI = 2
SWEEP_COOLDOWN = 60

ERC20_ABI = [
    {"constant":True,"inputs":[{"name":"","type":"address"}],"name":"balanceOf","outputs":[{"name":"","type":"uint256"}],"type":"function"},
    {"constant":False,"inputs":[{"name":"to","type":"address"},{"name":"value","type":"uint256"}],"name":"transfer","outputs":[{"name":"","type":"bool"}],"type":"function"},
    {"constant":True,"inputs":[],"name":"symbol","outputs":[{"name":"","type":"string"}],"type":"function"},
    {"constant":True,"inputs":[],"name":"decimals","outputs":[{"name":"","type":"uint8"}],"type":"function"},
]

# === STATE ===
swept_tokens = set()
pending_tokens = {}
last_sweep = {}
last_native = {}
telegram_offset = 0


# === TELEGRAM ===

def kirim_pesan(pesan, reply_markup=None):
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = {"chat_id": CHAT_ID, "text": pesan, "parse_mode": "Markdown"}
        if reply_markup:
            data["reply_markup"] = json.dumps(reply_markup)
        requests.post(url, json=data, timeout=10)
    except Exception as e:
        print(f"[TG ERROR] {e}")


def poll_telegram():
    """Poll Telegram for user commands"""
    global telegram_offset
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates"
        params = {"offset": telegram_offset, "timeout": 1}
        r = requests.get(url, params=params, timeout=5)
        if r.status_code != 200:
            return
        data = r.json()
        if not data.get("ok"):
            return
        for update in data.get("result", []):
            telegram_offset = update["update_id"] + 1
            msg = update.get("message", {})
            text = msg.get("text", "").lower().strip()
            if not text:
                continue
            handle_command(text)
    except Exception as e:
        print(f"[POLL ERROR] {e}")


def handle_command(text):
    """Handle user commands from Telegram"""
    global pending_tokens, swept_tokens

    if text == "sweep all":
        # Group pending by chain, check gas per chain
        chains_pending = {}
        for key, p in pending_tokens.items():
            chains_pending.setdefault(p["chain"], []).append(key)

        for chain_name, keys in chains_pending.items():
            w3 = Web3(Web3.HTTPProvider(CHAINS[chain_name]["rpc"], request_kwargs={'timeout': 10}))
            if not w3.is_connected():
                kirim_pesan(f"❌ {chain_name}: RPC disconnected")
                continue
            gas_bal = cek_balance(w3, WALLET_LAMA)
            if gas_bal < 0.001:
                kirim_pesan(f"⚠️ {chain_name}: Skip (no gas, balance={gas_bal:.6f})")
                continue

            kirim_pesan(f"✅ {chain_name}: Sweeping {len(keys)} tokens...")
            for key in keys:
                p = pending_tokens[key]
                result = sedot_token(w3, chain_name, CHAINS[chain_name], p["address"])
                if result:
                    swept_tokens.add(key)
                    del pending_tokens[key]
                # If failed, keep in pending for retry

    elif text == "skip dust":
        removed = 0
        for key in list(pending_tokens.keys()):
            if pending_tokens[key].get("is_dust"):
                swept_tokens.add(key)
                del pending_tokens[key]
                removed += 1
        kirim_pesan(f"✅ Skipped {removed} dust tokens.")

    elif text.startswith("sweep "):
        target = text[6:].strip()
        for key in list(pending_tokens.keys()):
            p = pending_tokens[key]
            if target in p.get("symbol", "").lower() or target in p["address"].lower():
                w3 = Web3(Web3.HTTPProvider(CHAINS[p["chain"]]["rpc"], request_kwargs={'timeout': 10}))
                if w3.is_connected():
                    result = sedot_token(w3, p["chain"], CHAINS[p["chain"]], p["address"])
                    if result:
                        swept_tokens.add(key)
                        del pending_tokens[key]
                        kirim_pesan(f"✅ Swept {p['symbol']}")
                    else:
                        kirim_pesan(f"❌ Failed to sweep {p['symbol']}, kept in pending")
                else:
                    kirim_pesan(f"❌ {p['chain']}: RPC disconnected")
                break

    elif text == "pending":
        if not pending_tokens:
            kirim_pesan("📋 No pending tokens.")
        else:
            legit = [p for p in pending_tokens.values() if not p.get("is_dust")]
            dust = [p for p in pending_tokens.values() if p.get("is_dust")]
            msg = f"📋 *Pending: {len(pending_tokens)} tokens*\n"
            msg += f"✅ Legit: {len(legit)}\n"
            for p in legit[:10]:
                msg += f"  • {p['symbol']} ({p['chain']}) - ${p.get('value_usd', 0):.2f}\n"
            msg += f"⚠️ Dust: {len(dust)}\n"
            for p in dust[:5]:
                msg += f"  • {p['symbol']} ({p['chain']})\n"
            if len(dust) > 5:
                msg += f"  ... +{len(dust)-5} more\n"
            msg += "\nReply: `sweep all` / `skip dust` / `sweep <symbol>`"
            kirim_pesan(msg)

    elif text == "status":
        legit_count = len([p for p in pending_tokens.values() if not p.get("is_dust")])
        dust_count = len([p for p in pending_tokens.values() if p.get("is_dust")])
        kirim_pesan(
            f"📊 *Bot Status*\n"
            f"Swept: {len(swept_tokens)}\n"
            f"Pending: {len(pending_tokens)}\n"
            f"Legit: {legit_count}\n"
            f"Dust: {dust_count}\n"
        )



# === CORE FUNCTIONS ===

def cek_balance(w3, address):
    try:
        return float(w3.from_wei(w3.eth.get_balance(address), 'ether'))
    except Exception:
        return 0.0


def boosted_gas_params(w3):
    base = w3.eth.gas_price
    boosted = int(base * (1 + GAS_BOOST_PERCENT / 100))
    priority = w3.to_wei(GAS_PRIORITY_GWEI, 'gwei')
    return boosted, priority, base


def get_nonce(w3):
    """Get pending nonce to avoid conflicts when sending multiple TXs"""
    return w3.eth.get_transaction_count(WALLET_LAMA, 'pending')


def sedot_native(w3, chain_name, cfg, amount):
    try:
        boosted_gas, priority_fee, base_gas = boosted_gas_params(w3)
        base_gwei = float(w3.from_wei(base_gas, 'gwei'))
        boost_gwei = float(w3.from_wei(boosted_gas, 'gwei'))
        gas_cost = w3.from_wei(boosted_gas * 21000, 'ether')
        send_amount = amount - float(gas_cost) - MIN_RESERVE

        if send_amount <= 0:
            kirim_pesan(f"⚠️ *{chain_name}*: Native too small. Amount: {amount:.6f} | Gas: {gas_cost:.6f}")
            return None

        nonce = get_nonce(w3)
        tx = {
            'from': WALLET_LAMA, 'to': WALLET_BARU,
            'value': w3.to_wei(send_amount, 'ether'),
            'gas': 21000, 'maxFeePerGas': boosted_gas,
            'maxPriorityFeePerGas': priority_fee,
            'nonce': nonce, 'chainId': cfg['chain_id'], 'type': 2,
        }
        signed = w3.eth.account.sign_transaction(tx, PRIVATE_KEY)
        tx_hash = w3.eth.send_raw_transaction(signed.rawTransaction)
        tx_hex = tx_hash.hex()
        kirim_pesan(
            f"✅ *{chain_name} NATIVE SWEPT!*\n"
            f"Amount: `{send_amount:.6f}` {cfg['symbol']}\n"
            f"Gas: `{base_gwei:.1f}` -> `{boost_gwei:.1f}` gwei (+{GAS_BOOST_PERCENT}%)\n"
            f"TX: `{tx_hex[:20]}...{tx_hex[-16:]}`\n"
            f"[View]({cfg['explorer']}/tx/{tx_hex})"
        )
        return tx_hex
    except Exception as e:
        kirim_pesan(f"❌ *{chain_name}* native GAGAL: `{str(e)[:100]}`")
        return None


def sedot_token(w3, chain_name, cfg, token_addr):
    try:
        token = w3.eth.contract(address=token_addr, abi=ERC20_ABI)
        balance = token.functions.balanceOf(WALLET_LAMA).call()
        if balance == 0:
            return None

        try:
            symbol = token.functions.symbol().call()
        except Exception:
            symbol = "???"
        try:
            decimals = token.functions.decimals().call()
        except Exception:
            decimals = 18

        human = balance / (10 ** decimals)

        boosted_gas, priority_fee, base_gas = boosted_gas_params(w3)
        base_gwei = float(w3.from_wei(base_gas, 'gwei'))
        boost_gwei = float(w3.from_wei(boosted_gas, 'gwei'))
        nonce = get_nonce(w3)

        # Estimate gas, fallback to 100k
        try:
            gas_est = w3.eth.estimate_gas({
                'from': WALLET_LAMA, 'to': token_addr,
                'data': token.functions.transfer(WALLET_BARU, balance).build_transaction({'from': WALLET_LAMA, 'nonce': nonce, 'gas': 100000, 'maxFeePerGas': boosted_gas, 'maxPriorityFeePerGas': priority_fee, 'chainId': cfg['chain_id'], 'type': 2})['data'],
            })
            gas_limit = min(int(gas_est * 1.2), 200000)  # 20% buffer, max 200k
        except Exception:
            gas_limit = 100000

        tx_data = token.functions.transfer(WALLET_BARU, balance).build_transaction({
            'from': WALLET_LAMA, 'nonce': nonce,
            'gas': gas_limit,
            'maxFeePerGas': boosted_gas,
            'maxPriorityFeePerGas': priority_fee,
            'chainId': cfg['chain_id'], 'type': 2,
        })

        signed = w3.eth.account.sign_transaction(tx_data, PRIVATE_KEY)
        tx_hash = w3.eth.send_raw_transaction(signed.rawTransaction)
        tx_hex = tx_hash.hex()

        kirim_pesan(
            f"✅ *{chain_name} TOKEN SWEPT!*\n"
            f"Token: `{symbol}`\n"
            f"Amount: `{human}`\n"
            f"Gas: `{base_gwei:.1f}` -> `{boost_gwei:.1f}` gwei (+{GAS_BOOST_PERCENT}%)\n"
            f"TX: `{tx_hex[:20]}...{tx_hex[-16:]}`\n"
            f"[View]({cfg['explorer']}/tx/{tx_hex})"
        )
        # Small delay so pending nonce updates for next TX
        time.sleep(2)

        # Verify sweep: check if balance is now 0
        new_balance = token.functions.balanceOf(WALLET_LAMA).call()
        if new_balance > 0:
            kirim_pesan(f"⚠️ *{chain_name}* {symbol}: TX sent but balance still {new_balance / (10 ** decimals)}. May have failed.")
            return None

        return tx_hex
    except Exception as e:
        kirim_pesan(f"❌ *{chain_name}* token GAGAL: `{str(e)[:100]}`")
        return None



def classify_token(token_info):
    """Classify token as dust or legit based on Blockscout metadata"""
    reputation = token_info.get("reputation", "")
    holders = int(token_info.get("holders_count", 0) or 0)
    exchange_rate = token_info.get("exchange_rate")

    if reputation == "spam":
        return True, "spam reputation"
    if 0 < holders < 100:
        return True, f"low holders ({holders})"
    if not exchange_rate:
        return True, "no price data"
    return False, "legit"


def get_tokens_blockscout(chain_name, cfg):
    """Get all tokens + metadata via Blockscout API with pagination"""
    if not cfg.get('blockscout'):
        return []
    try:
        all_tokens = []
        page = 1
        while True:
            url = f"{cfg['blockscout']}/api/v2/addresses/{WALLET_LAMA}/tokens?page={page}"
            r = requests.get(url, timeout=10)
            if r.status_code != 200:
                break
            data = r.json()
            items = data if isinstance(data, list) else data.get("items", [])
            if not items:
                break

            for item in items:
                token_info = item.get("token", {})
                addr = token_info.get("address_hash", "")
                if not addr:
                    continue
                addr = Web3.to_checksum_address(addr)
                symbol = token_info.get("symbol", "???")
                decimals = int(token_info.get("decimals", 18) or 18)
                value_raw = item.get("value", "0")

                if not value_raw or int(value_raw) <= 0:
                    continue

                is_dust, dust_reason = classify_token(token_info)

                try:
                    rate = float(token_info.get("exchange_rate") or 0)
                except Exception:
                    rate = 0
                balance = int(value_raw) / (10 ** decimals)
                value_usd = balance * rate

                if value_usd < 0.01 and rate > 0:
                    is_dust = True
                    dust_reason = f"low value (${value_usd:.4f})"

                all_tokens.append({
                    "address": addr,
                    "symbol": symbol,
                    "decimals": decimals,
                    "is_dust": is_dust,
                    "dust_reason": dust_reason,
                    "value_usd": value_usd,
                    "rate": rate,
                })

            # Check if more pages
            next_page = data.get("next_page_params") if isinstance(data, dict) else None
            if not next_page:
                break
            page += 1
            if page > 10:  # Safety limit: 500 tokens max
                break

        return all_tokens
    except Exception as e:
        print(f"[{chain_name}] Blockscout error: {e}")
        return []



def main():
    kirim_pesan(
        "🚀 *Airdrop Sniper Bot AKTIF!*\n"
        "Mode: SWEEP ALL + DUST CLASSIFY\n"
        "1. Native masuk -> SEDOT LANGSUNG\n"
        "2. Token masuk -> cek gas -> sedot/queue\n"
        "3. Dust auto-skip, legit auto-keep\n"
        "4. Notif Telegram buat confirm\n\n"
        "Commands: `pending` / `sweep all` / `skip dust` / `sweep <symbol>` / `status`\n"
        f"Chains: {', '.join(CHAINS.keys())}\n"
        f"Interval: {CHECK_INTERVAL}s | Gas: +{GAS_BOOST_PERCENT}%"
    )

    # Init: record actual native balance to avoid false trigger on first cycle
    for chain_name, cfg in CHAINS.items():
        try:
            w3 = Web3(Web3.HTTPProvider(cfg['rpc'], request_kwargs={'timeout': 10}))
            if w3.is_connected():
                last_native[chain_name] = cek_balance(w3, WALLET_LAMA)
            else:
                last_native[chain_name] = 0
        except Exception:
            last_native[chain_name] = 0

    while True:
        poll_telegram()

        for chain_name, cfg in CHAINS.items():
            try:
                w3 = Web3(Web3.HTTPProvider(cfg['rpc'], request_kwargs={'timeout': 10}))
                if not w3.is_connected():
                    print(f"[{chain_name}] RPC disconnected, skip")
                    continue

                native_balance = cek_balance(w3, WALLET_LAMA)
                last = last_native.get(chain_name, 0)
                print(f"[{chain_name}] Native: {native_balance:.8f}")

                has_gas = native_balance > 0.001
                native_arrived = native_balance > last + 0.0000001

                # 1. NATIVE ARRIVED -> SEDOT LANGSUNG
                if native_arrived and native_balance > MIN_RESERVE:
                    print(f"[{chain_name}] NATIVE ARRIVED -> SWEEP NOW")
                    kirim_pesan(
                        f"💰 *{chain_name}*: NATIVE MASUK!\n"
                        f"Balance: `{native_balance:.6f}` {cfg['symbol']}\n"
                        f"Sedot LANGSUNG..."
                    )
                    tx_result = sedot_native(w3, chain_name, cfg, native_balance)
                    if tx_result:
                        # Success — update last_native to post-sweep balance
                        last_native[chain_name] = cek_balance(w3, WALLET_LAMA)
                    else:
                        # Failed — keep old last_native so it retries next cycle
                        print(f"[{chain_name}] Native sweep FAILED, will retry next cycle")
                    continue

                # 2. Scan tokens
                tokens = get_tokens_blockscout(chain_name, cfg)
                legit_new = []
                dust_new = []

                for t in tokens:
                    key = f"{chain_name}:{t['address']}"

                    if key in swept_tokens:
                        continue

                    now = time.time()
                    if now - last_sweep.get(key, 0) < SWEEP_COOLDOWN:
                        continue

                    if has_gas:
                        print(f"[{chain_name}] SWEEP: {t['symbol']} (dust={t['is_dust']})")
                        result = sedot_token(w3, chain_name, cfg, t['address'])
                        last_sweep[key] = now
                        if result:
                            swept_tokens.add(key)
                        # If failed, don't mark swept — will retry next cycle (cooldown applies)
                    else:
                        if key not in pending_tokens:
                            pending_tokens[key] = {
                                "chain": chain_name,
                                "address": t['address'],
                                "symbol": t['symbol'],
                                "is_dust": t['is_dust'],
                                "dust_reason": t['dust_reason'],
                                "value_usd": t['value_usd'],
                            }
                            if t['is_dust']:
                                dust_new.append(t)
                            else:
                                legit_new.append(t)

                # 3. Notify new pending
                if legit_new:
                    msg = f"🪙 *{chain_name}*: {len(legit_new)} LEGIT token pending!\n"
                    for t in legit_new[:5]:
                        msg += f"  • {t['symbol']} - ${t['value_usd']:.2f}\n"
                    msg += "\nReply `sweep <symbol>` to confirm"
                    kirim_pesan(msg)

                if dust_new:
                    msg = f"⚠️ *{chain_name}*: {len(dust_new)} DUST token queued\n"
                    for t in dust_new[:3]:
                        msg += f"  • {t['symbol']} ({t['dust_reason']})\n"
                    if len(dust_new) > 3:
                        msg += f"  ... +{len(dust_new)-3} more\n"
                    msg += "\nAuto-skip. Reply `sweep all` to include dust."
                    kirim_pesan(msg)

                last_native[chain_name] = native_balance

            except Exception as e:
                print(f"[{chain_name}] Error: {e}")

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
