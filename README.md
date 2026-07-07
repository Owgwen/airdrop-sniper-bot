# 🚀 Airdrop Sniper Bot

Auto-sweep bot untuk wallet yang compromised. Monitor 6 EVM chain, sedot native + semua ERC-20 token ke wallet aman sebelum hacker sempat nyolong.

## ✨ Fitur

- **6 Chain Support**: Ethereum, Base, Arbitrum, Optimism, Polygon, BSC
- **Native Sweep**: ETH/BNB/MATIC masuk → langsung disedot (prioritas #1)
- **ERC-20 Token Sweep**: Semua token otomatis disedot via Blockscout API
- **Dust Classification**: Auto pisah token legit vs scam/dust
- **Gas Boost 300%**: 4x realtime gas price → menang mempool race vs hacker
- **Telegram Notif**: Notif setiap sweep + 5 command (`pending`, `sweep all`, `skip dust`, `sweep <symbol>`, `status`)
- **Auto Retry**: Sweep gagal → retry cycle depan
- **TX Verification**: Cek balance = 0 setelah sweep
- **Nonce Safe**: Pending nonce + 2s delay antar TX
- **24/7 systemd**: Auto-start, auto-restart kalau crash

## 📋 Cara Kerja

```
Setiap 10 detik:
1. Cek Telegram command
2. For each chain:
   a. Cek native balance
   b. Native masuk? → SEDOT LANGSUNG
   c. Scan token via Blockscout
   d. Token + gas ada? → sedot langsung
   e. Token + gas gaada? → queue pending + classify dust/legit
   f. Notif Telegram
```

## 🔧 Setup

### 1. Install dependencies

```bash
python3 -m venv ~/airdrop-bot-env
source ~/airdrop-bot-env/bin/activate
pip install web3 requests
```

### 2. Edit config

Edit `airdrop_bot.py`:

```python
TELEGRAM_TOKEN = "your_bot_token"
CHAT_ID = "your_chat_id"
WALLET_LAMA = "0x..."  # wallet compromised
WALLET_BARU = "0x..."  # wallet aman
PRIVATE_KEY = "0x..."  # private key wallet lama
```

### 3. Deploy sebagai systemd service

```bash
sudo cp airdrop-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable airdrop-bot
sudo systemctl start airdrop-bot
```

### 4. Cek status

```bash
sudo systemctl status airdrop-bot
sudo journalctl -u airdrop-bot -f
```

## 📱 Telegram Commands

Kirim message ke bot Telegram:

| Command | Fungsi |
|---|---|
| `pending` | List semua token pending |
| `sweep all` | Sedot semua pending (cek gas per chain) |
| `skip dust` | Buang semua dust dari pending |
| `sweep <symbol>` | Sedot token spesifik |
| `status` | Stats bot (swept, pending, legit, dust) |

## ⛽ Gas Strategy

Bot bayar **4x realtime gas price** (300% boost) untuk menang mempool race.

| Gwei Market | Bot Bayar | ETH Cost (21000 gas) |
|---|---|---|
| 3 gwei | 12 gwei | 0.000252 ETH |
| 30 gwei | 120 gwei | 0.00252 ETH |
| 100 gwei | 400 gwei | 0.0084 ETH |

EIP-1559 Type 2 transaction:
- `maxFeePerGas` = 4x realtime
- `maxPriorityFeePerGas` = 2 gwei

## 🧹 Dust Classification

| Kriteria | Klasifikasi |
|---|---|
| `reputation = "spam"` | DUST |
| Holders < 100 | DUST |
| No price data | DUST |
| Value < $0.01 | DUST |
| Lainnya | LEGIT |

DUST → auto-skip. LEGIT → keep pending + notif Telegram.

## 🔗 Chain Support

| Chain | Native | Token Scan |
|---|---|---|
| Ethereum | ✅ | ✅ Blockscout |
| Base | ✅ | ✅ Blockscout |
| Arbitrum | ✅ | ✅ Blockscout |
| Optimism | ✅ | ✅ Blockscout |
| Polygon | ✅ | ✅ Blockscout |
| BSC | ✅ | ❌ (optional, no free API) |

BSC native only. Untuk token BSC scan, butuh BSCScan API key (daftar gratis di bscscan.com).

## 🛡️ Safety Features

- **Native retry**: Sweep gagal → ga update last_native → retry next cycle
- **Token retry**: Sweep gagal → ga mark swept → retry (cooldown 60s)
- **TX verification**: Cek balanceOf = 0 setelah broadcast
- **Gas check**: `sweep all` cek balance > 0.001 per chain
- **Nonce pending**: `get_transaction_count('pending')` → no conflict
- **Gas estimate**: `estimate_gas()` + 20% buffer, max 200k
- **Blockscout pagination**: Loop sampai 500 token
- **systemd auto-restart**: Crash → restart 15 detik

## 📁 Files

| File | Fungsi |
|---|---|
| `airdrop_bot.py` | Script utama |
| `airdrop-bot.service` | systemd service file |

## ⚙️ Config Parameters

| Parameter | Default | Fungsi |
|---|---|---|
| `MIN_RESERVE` | 0.0005 | Sisa native buat gas |
| `CHECK_INTERVAL` | 10 | Detik antar scan |
| `GAS_BOOST_PERCENT` | 300 | % diatas realtime gas |
| `GAS_PRIORITY_GWEI` | 2 | Priority tip (gwei) |
| `SWEEP_COOLDOWN` | 60 | Detik cooldown per token |

## 📝 License

MIT
