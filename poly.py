"""
╔══════════════════════════════════════════════════════════════════╗
║   POLYMARKET BOT — REAL/DEMO + LIVE/6h/12h/20h WINDOW           ║
║   Filter 40–60% | Auto Buy | Auto Claim | Laporan Harian        ║
║   Tombol: MULAI, STOP, STATUS, PNL, RIWAYAT, EXPORT, RESET      ║
╚══════════════════════════════════════════════════════════════════╝
"""

import asyncio
import csv
import io
import json
import logging
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

import httpx
from dotenv import load_dotenv

load_dotenv()

# ═══════════════════════════════════════════════════════════════
#  CONFIG
# ═══════════════════════════════════════════════════════════════

TELEGRAM_BOT_TOKEN        = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID          = "1311484460"
GROQ_API_KEY              = os.getenv("GROQ_API_KEY", "")   # cadangan kalau kunci kelompok di bawah kosong
# Kunci Groq per kelompok kategori. Isi di .env, atau tempel kunci di antara tanda kutip kedua.
GROQ_KEY_SPORT            = os.getenv("GROQ_KEY_SPORT", "")             # Sport
GROQ_KEY_ESPORT           = os.getenv("GROQ_KEY_ESPORT", "")            # Esport
GROQ_KEY_EKONOMI_FINANCE  = os.getenv("GROQ_KEY_EKONOMI_FINANCE", "")   # Ekonomi + Finance
GROQ_KEY_CRYPTO_CUACA     = os.getenv("GROQ_KEY_CRYPTO_CUACA", "") or os.getenv("GROQ_KEY_BITCOIN_CUACA", "")  # Crypto + Cuaca
GROQ_MODEL                = "qwen/qwen3.8-27b"
POLYMARKET_WALLET_KEY     = os.getenv("POLYMARKET_WALLET_KEY", "")
POLYMARKET_FUNDER_ADDRESS = os.getenv("POLYMARKET_FUNDER_ADDRESS", "")

BOT_IMAGE_URL = "https://i.ibb.co/KpS4ZD3R/file-0000000096888211b59a5bc34420ef0c.png"

LIVE_HOURS       = 2
HOURS_TO_CLOSE   = 6
FALLBACK_1_HOURS = 12
FALLBACK_2_HOURS = 20
TOP_MARKETS      = 100  # poly3: batas ambil per kategori

# Esports (CS2) — diambil lewat /events, waktu pakai gameStartTime
ESPORTS_SERIES_IDS = [
    "10309",  # Dota 2
    "10310",  # CS2
    "10311",  # LoL
    "10369",  # Valorant
    "10426",  # Mobile Legends
    "10429",  # LoL Wild Rift
    "10430",  # Overwatch
    "10431",  # PUBG
    "10432",  # Rainbow Six Siege
]
ESPORTS_TAG_ID = "100639"  # tag umum esports

SPORTS_KEYWORDS = [
    # Olahraga tanpa draw (aman)
    "nfl", "nba", "nhl", "mlb",
    "basketball", "baseball", "hockey", "tennis",
    "ufc", "mma", "boxing",
    "playoffs", "superbowl", "super bowl",
    "championship", "final",
    # Esports / Gaming — mobile
    "mobile legends", "mlbb", "pubg mobile", "free fire", "freefire",
    "clash royale", "clash of clans", "honor of kings", "arena of valor",
    # Esports / Gaming — PC
    "valorant", "dota 2", "dota2", "cs2", "csgo", "counter-strike",
    "league of legends", "lol", "overwatch", "apex legends",
    "rainbow six", "rocket league", "starcraft", "fortnite", "pubg pc",
    # Esports / Gaming — console
    "nba 2k", "madden", "efootball",
    # Esports general
    "esports", "esport", "gaming tournament",
    "grand final", "major tournament", "lan event",
]

# ── Keyword yang DILARANG di question ─────────────────────────
SKIP_MARKET_KEYWORDS = [
    # Sepak bola
    "soccer", "football", "premier league", "la liga", "serie a",
    "bundesliga", "champions league", "world cup", "mls", "ligue 1",
    "goal", "goals", "offsides",
    # F1 / Motorsport
    "f1", "formula 1", "formula one", "fastest lap", "grand prix",
    "qualifying", "pole position", "podium", "nascar", "race",
    # Golf
    "golf", "pga", "masters",
    # Sub-market / pilihan ganda
    "map 1", "map 2", "map 3", "map 4", "map 5",
    "first half", "second half", "halftime", "1h ", "2h ",
    "first blood", "most kills", "first tower", "first baron",
    "first dragon", "ace", "pentakill",
    "both teams to score", "both teams",
    "leading at half", "leading at quarter",
    "score first", "first goal",
    "over/under", "o/u", "total corners", "total rounds",
    "draw", "tie", "seri", "imbang", "drawn",
    "win map", "win round", "win half",
    "practice", "qualify",
    # Sub-market tambahan (hanya ambil pertandingan utama tim vs tim)
    "game 1", "game 2", "game 3", "game 4", "game 5",
    "handicap", "total maps", "games total",
    "spread", "total",
]

# ── Kategori bot ───────────────────────────────────────────────
SPORT_ONLY_KEYWORDS = [
    "nfl", "nba", "nhl", "mlb",
    "basketball", "baseball", "hockey", "tennis",
    "ufc", "mma", "boxing",
    "playoffs", "superbowl", "super bowl",
    "championship", "final",
]
ESPORT_KEYWORDS = [k for k in SPORTS_KEYWORDS if k not in SPORT_ONLY_KEYWORDS]

# Dicocokkan per KATA UTUH (regex), supaya "rain" tidak kena "Ukraine"
CATEGORY_WORDS = {
    "cuaca": [
        "temperature", "weather", "rainfall", "precipitation", "snowfall",
        "hurricane", "tropical storm", "celsius", "fahrenheit",
    ],
    "ekonomi": [
        "fed", "fomc", "interest rate", "interest rates", "rate cut",
        "rate hike", "cpi", "inflation", "gdp", "unemployment",
        "jobs report", "nonfarm payrolls", "recession", "powell",
    ],
    "finance": [
        "stock", "stocks", "s&p", "s&p 500", "spx", "nasdaq", "dow",
        "dow jones", "russell", "gold", "silver", "oil", "crude", "wti",
        "brent", "treasury", "ipo", "earnings", "market cap",
        "nvda", "tsla", "aapl", "msft", "googl", "amzn",
    ],
    "crypto": [
        "bitcoin", "btc", "ethereum", "eth", "ether", "solana", "sol",
        "xrp", "dogecoin", "doge", "crypto", "cryptocurrency",
    ],
}
CATEGORY_REGEX = {
    name: re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", re.I)
    for name, words in CATEGORY_WORDS.items()
}

CAT_NAMES = {
    "sport":        "🏆 Sport",
    "esport":       "🎮 Esport",
    "cuaca":        "🌦️ Cuaca",
    "ekonomi":      "🏛️ Ekonomi",
    "finance":      "📈 Finance",
    "crypto":       "🪙 Crypto",
    "esport_sport": "🎮🏆 Esport + Sport (bergantian)",
    "all":          "🌐 Semua Kategori (bergantian)",
}
CAT_ROTATION = {
    "esport_sport": ["esport", "sport"],
    "all":          ["sport", "esport", "ekonomi", "crypto", "finance", "cuaca"],
}

# ── poly3: scan tanpa siklus ───────────────────────────────────
BATCH_MARKETS      = 100   # maksimal market per batch (per kategori)
BATCH_HOURS        = 10    # hanya market di bawah 10 jam
MARKET_DELAY_DETIK = 8     # jeda sebelum tiap analisis
SKIP_ROTASI        = 3     # market yang sudah dianalisis dilewati 3 putaran penuh
MANAGE_EVERY_DETIK = 300   # cek posisi / claim / laporan tiap 5 menit
SINGLE_REST_MENIT  = 30    # istirahat antar batch kalau hanya 1 kategori dipilih
TREND_BINANCE      = True  # Up/Down kripto (BTC/ETH/SOL) dianalisis lewat Binance + Chainlink; Up/Down lain dibuang
TREND_MIN_EDGE     = 0.08  # selisih minimum peluang hitungan vs harga ask (+0.04 kalau tanpa Chainlink)
TREND_DRIFT_K      = 0.05  # bobot indikator tren pada peluang (kecil)
BINANCE_BASE       = "https://data-api.binance.vision"
CHAINLINK_WS       = "wss://ws-live-data.polymarket.com"
TREND_LOG_FILE     = "trend_log.csv"   # log keputusan trend (tidak ke layar)
CRYPTO_MAX_JAM     = 2     # kategori Crypto: hanya market yang berakhir <= 2 jam
GROQ_SISA_TOKEN_MIN = 1500   # jeda otomatis kalau sisa token/menit Groq di bawah ini
LEVEL_RECHECK_MENIT = 15   # market "di atas/bawah $X" yang sudah ditanyakan ke Groq tidak ditanya lagi selama ini
MAX_BET_CRYPTO     = 2.0   # taruhan maksimal per posisi di kategori Crypto (walau confidence tinggi)
MAX_BET_LAIN       = 3.0   # taruhan maksimal per posisi di kategori lain
# Bobot tren besar (1h/4h) menurut durasi window (menit); window pendek tidak memakainya
TREND_HTF_WEIGHT   = {5: 0.0, 15: 0.10, 30: 0.20, 60: 0.35, 240: 0.50}

# Pemetaan kunci per kelompok (kuncinya diisi di blok config paling atas)
GROQ_KEYS_BY_GROUP = {
    "sport":    GROQ_KEY_SPORT,
    "esport":   GROQ_KEY_ESPORT,
    "ekofin":   GROQ_KEY_EKONOMI_FINANCE,
    "bitcuaca": GROQ_KEY_CRYPTO_CUACA,
}
CAT_KEY_GROUP = {
    "sport": "sport", "esport": "esport",
    "ekonomi": "ekofin", "finance": "ekofin",
    "crypto": "bitcuaca", "cuaca": "bitcuaca",
}


def _groq_key(cat) -> str:
    return GROQ_KEYS_BY_GROUP.get(CAT_KEY_GROUP.get(cat, ""), "") or GROQ_API_KEY


# Tag Polymarket per kategori (cuaca belum pakai tag, masih lewat keyword)
CATEGORY_TAG_IDS = {
    "ekonomi": ["100328"],            # economy
    "finance": ["120", "102849"],     # finance, sp-500
    "crypto":  ["21"],                # crypto
}

# ── Max spread ─────────────────────────────────────────────────
MAX_SPREAD_PCT = 5.0  # skip kalau spread > 5%

MIN_ODDS = 0.40
MAX_ODDS = 0.60

MIN_CONFIDENCE      = 65
# Dynamic bet size berdasarkan confidence
# 65-74% → $1, 75-79% → $2, 80%+ → $3

def get_bet_amount(conf: int) -> float:
    if conf >= 80:
        return 3.0
    elif conf >= 75:
        return 2.0
    else:
        return 1.0
EXIT_UPPER          = 0.99
SCAN_INTERVAL_MENIT = 5
MIN_USDC_BALANCE    = 5.0

MAX_OPEN_POSITIONS     = 30
ENABLE_SELL            = True
ENABLE_AUTO_SELL       = False  # False = tahan sampai resolve & claim, tidak jual di 0.99
MAX_DAILY_LOSSES       = 10
ALERT_BALANCE_DROP_PCT = 20

VIRTUAL_START_BALANCE = 10.0

POSITIONS_FILE       = "positions.json"
DAILY_STATS_FILE     = "daily_stats.json"
VIRTUAL_BALANCE_FILE = "virtual_balance.json"
BOT_STATE_FILE       = "bot_state.json"
LAST_REPORT_FILE     = "last_report.json"
HISTORY_FILE         = "history.json"
GAMMA_API            = "https://gamma-api.polymarket.com"
CLOB_API             = "https://clob.polymarket.com"
POLYGONSCAN_TX       = "https://polygonscan.com/tx/"
WIB                  = timezone(timedelta(hours=7))

# ═══════════════════════════════════════════════════════════════
#  LOGGING
# ═══════════════════════════════════════════════════════════════

class ImportantOnlyFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        if "HTTP Request:" in msg and "HTTP/1.1 200" in msg:
            return False
        if "HTTP Request:" in msg and "HTTP/2 200" in msg:
            return False
        return True

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler("bot.log"), logging.StreamHandler()],
)
logger = logging.getLogger(__name__)
for handler in logging.getLogger().handlers:
    handler.addFilter(ImportantOnlyFilter())

# ═══════════════════════════════════════════════════════════════
#  STATE & STORAGE
# ═══════════════════════════════════════════════════════════════

def _load_json(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def load_state() -> dict:
    return _load_json(BOT_STATE_FILE, {"mode": None, "active": False})


def save_state(state: dict):
    _save_json(BOT_STATE_FILE, state)


def load_virtual_balance() -> float:
    data = _load_json(VIRTUAL_BALANCE_FILE, {"balance": VIRTUAL_START_BALANCE,
                                             "start": VIRTUAL_START_BALANCE})
    return float(data.get("balance", VIRTUAL_START_BALANCE))


def save_virtual_balance(balance: float, start: float = None):
    data = _load_json(VIRTUAL_BALANCE_FILE, {"balance": VIRTUAL_START_BALANCE,
                                             "start": VIRTUAL_START_BALANCE})
    if start is not None:
        data["start"] = start
    data["balance"] = round(balance, 4)
    _save_json(VIRTUAL_BALANCE_FILE, data)


def reset_virtual_balance():
    _save_json(VIRTUAL_BALANCE_FILE, {"balance": VIRTUAL_START_BALANCE,
                                      "start": VIRTUAL_START_BALANCE})


def load_positions() -> dict:
    return _load_json(POSITIONS_FILE, {})


def save_positions(data: dict):
    _save_json(POSITIONS_FILE, data)


def already_held(market_id: str) -> bool:
    return market_id in load_positions()


def _extract_team_keys(question: str) -> list[str]:
    SKIP_WORDS = {
        "the", "vs", "vs.", "at", "in", "on", "by", "to", "of", "a", "an",
        "and", "or", "for", "with", "draw", "win", "both", "teams", "score",
        "halftime", "half", "first", "second", "spread", "leading", "will",
        "1h", "2h", "ld", "ft", "ml", "over", "under", "point", "points",
        # nama game esports, bulan, dan kata umum (bukan nama tim)
        "counter", "strike", "valorant", "dota", "overwatch", "pubg", "league", "legends",
        "january", "february", "march", "april", "may", "june", "july", "august",
        "september", "october", "november", "december",
        "winner", "match", "game", "bo1", "bo3", "bo5",
    }
    q = re.sub(r"\([^)]*\)", " ", question.lower())
    words = q.replace("?", "").replace(":", "").replace("-", " ").split()
    return [w for w in words if len(w) >= 3 and not w.isdigit() and w not in SKIP_WORDS]


def team_already_held(question: str) -> bool:
    positions = load_positions()
    new_keys  = set(_extract_team_keys(question))
    if not new_keys:
        return False
    for pos in positions.values():
        existing_keys = set(_extract_team_keys(pos.get("question", "")))
        if len(new_keys & existing_keys) >= 2:
            return True
    return False


def record_buy(market: dict, outcome: str, token_id: str, amount: float, fill_price: float):
    pos = load_positions()
    pos[market["id"]] = {
        "question":    market["question"],
        "outcome":     outcome,
        "token_id":    token_id,
        "entry_price": fill_price,
        "shares":      round(amount / fill_price, 4) if fill_price > 0 else 0,
        "cost_usd":    amount,
        "opened_at":   datetime.now(timezone.utc).isoformat(),
        "end_date":    market.get("end_date", ""),
    }
    save_positions(pos)


def load_history() -> list:
    return _load_json(HISTORY_FILE, [])


def record_history(pos: dict, exit_price: float, pnl: float, reason: str):
    history = load_history()
    now_wib = datetime.now(WIB)
    cost    = float(pos.get("cost_usd", 0))
    pct     = (pnl / cost * 100) if cost > 0 else 0
    history.append({
        "tanggal":     now_wib.strftime("%Y-%m-%d"),
        "bulan":       now_wib.strftime("%B"),
        "waktu_buka":  pos.get("opened_at", ""),
        "waktu_tutup": datetime.now(timezone.utc).isoformat(),
        "question":    pos.get("question", ""),
        "outcome":     pos.get("outcome", ""),
        "entry_price": float(pos.get("entry_price", 0)),
        "exit_price":  round(exit_price, 4),
        "cost_usd":    cost,
        "pnl_usd":     round(pnl, 4),
        "pnl_pct":     round(pct, 2),
        "hasil":       reason,
    })
    _save_json(HISTORY_FILE, history)


def close_position(market_id: str, realized_pnl: float = 0.0,
                   exit_price: float = 0.0, reason: str = "CLOSE"):
    pos  = load_positions()
    data = pos.pop(market_id, None)
    save_positions(pos)
    update_daily_stats(realized_pnl, is_loss=(reason == "KALAH"))
    if data:
        record_history(data, exit_price, realized_pnl, reason)


def load_daily_stats() -> dict:
    today = datetime.now(WIB).strftime("%Y-%m-%d")
    data  = _load_json(DAILY_STATS_FILE, {
        "date": today, "realized_pnl": 0.0, "trades": 0,
        "losses": 0, "start_balance_real": None,
    })
    if data.get("date") != today:
        return {
            "date": today, "realized_pnl": 0.0, "trades": 0,
            "losses": 0, "start_balance_real": None,
        }
    return data


def update_daily_stats(pnl_delta: float, is_loss: bool = False):
    stats = load_daily_stats()
    stats["realized_pnl"] = stats.get("realized_pnl", 0.0) + pnl_delta
    stats["trades"]        = stats.get("trades", 0) + 1
    if is_loss:
        stats["losses"] = stats.get("losses", 0) + 1
    _save_json(DAILY_STATS_FILE, stats)


def daily_loss_exceeded() -> bool:
    stats = load_daily_stats()
    return stats.get("losses", 0) >= MAX_DAILY_LOSSES


def can_open_new_position() -> bool:
    return len(load_positions()) < MAX_OPEN_POSITIONS


def is_demo() -> bool:
    return load_state().get("mode") == "DEMO"


# ═══════════════════════════════════════════════════════════════
#  TELEGRAM
# ═══════════════════════════════════════════════════════════════

async def tg_api(method: str, payload: dict) -> dict:
    if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN.startswith("ISI_"):
        return {}
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}",
                json=payload,
            )
            return r.json()
    except Exception as e:
        logger.error(f"❌ Telegram {method} error: {e}")
        return {}


async def tg_send(text: str, keyboard: list = None) -> bool:
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text,
               "parse_mode": "HTML", "disable_web_page_preview": True}
    if keyboard:
        payload["reply_markup"] = json.dumps({"inline_keyboard": keyboard})
    r = await tg_api("sendMessage", payload)
    return bool(r.get("ok"))


async def tg_send_photo(caption: str, keyboard: list = None) -> bool:
    payload = {
        "chat_id":    TELEGRAM_CHAT_ID,
        "photo":      BOT_IMAGE_URL,
        "caption":    caption,
        "parse_mode": "HTML",
    }
    if keyboard:
        payload["reply_markup"] = json.dumps({"inline_keyboard": keyboard})
    r = await tg_api("sendPhoto", payload)
    if not r.get("ok"):
        return await tg_send(caption, keyboard)
    return True


async def tg_answer_callback(cb_id: str, text: str = ""):
    await tg_api("answerCallbackQuery", {"callback_query_id": cb_id, "text": text})


async def tg_send_document(filename: str, content: bytes, caption: str = ""):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            await c.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument",
                data={"chat_id": TELEGRAM_CHAT_ID, "caption": caption},
                files={"document": (filename, content, "text/csv")},
            )
    except Exception as e:
        logger.error(f"❌ tg_send_document error: {e}")


# ── Keyboard builders ──────────────────────────────────────────

def kb_mode_select():
    return [
        [{"text": "💵 DANA REAL", "callback_data": "mode_REAL"},
         {"text": "🎮 DANA DEMO", "callback_data": "mode_DEMO"}],
    ]


def kb_main():
    return [
        [{"text": "▶️ START BOT", "callback_data": "start"},
         {"text": "⏸️ STOP",       "callback_data": "stop"}],
        [{"text": "📊 STATUS",     "callback_data": "status"},
         {"text": "📈 PNL",        "callback_data": "pnl"}],
        [{"text": "📜 RIWAYAT",    "callback_data": "history"}],
        [{"text": "📥 CSV POSISI", "callback_data": "export"},
         {"text": "📥 CSV TREND",  "callback_data": "export_trend"}],
        [{"text": "🔄 RESET",      "callback_data": "reset"},
         {"text": "🔀 GANTI MODE", "callback_data": "change_mode"}],
    ]


def kb_category():
    return [
        [{"text": "🏆 Sport",   "callback_data": "cat_sport"},
         {"text": "🎮 Esport",  "callback_data": "cat_esport"}],
        [{"text": "🌦️ Cuaca",   "callback_data": "cat_cuaca"},
         {"text": "🏛️ Ekonomi", "callback_data": "cat_ekonomi"}],
        [{"text": "📈 Finance", "callback_data": "cat_finance"},
         {"text": "🪙 Crypto",   "callback_data": "cat_crypto"}],
        [{"text": "🎮🏆 Esport + Sport (bergantian)", "callback_data": "cat_esport_sport"}],
        [{"text": "🌐 Semua Kategori (bergantian)",  "callback_data": "cat_all"}],
        [{"text": "⬅️ KEMBALI", "callback_data": "back"}],
    ]


def kb_after_start():
    return [
        [{"text": "🔀 GANTI KATEGORI", "callback_data": "start"},
         {"text": "⏸️ STOP",           "callback_data": "stop"}],
        [{"text": "⬅️ KEMBALI",        "callback_data": "back"}],
    ]


# ═══════════════════════════════════════════════════════════════
#  TELEGRAM CALLBACK HANDLER
#  FIX: Semua response pakai tg_send (pesan baru), tidak ada
#       tg_edit sama sekali karena pesan awal adalah foto
#       dan editMessageText tidak bisa edit pesan foto → 400
# ═══════════════════════════════════════════════════════════════

async def handle_callback(data: str, cb_id: str, message_id: int):
    state = load_state()

    if data == "change_mode":
        save_state({"mode": None, "active": False})
        await tg_answer_callback(cb_id, "Pilih mode")
        await tg_send(
            "🔀 <b>GANTI MODE</b>\n\nPilih mode dana:",
            kb_mode_select()
        )
        return

    if data.startswith("mode_"):
        mode = data.split("_", 1)[1]
        if mode == "REAL":
            if not POLYMARKET_WALLET_KEY or POLYMARKET_WALLET_KEY.startswith("ISI_") \
               or not POLYMARKET_FUNDER_ADDRESS or POLYMARKET_FUNDER_ADDRESS.startswith("ISI_"):
                await tg_answer_callback(cb_id, "⚠️ Wallet belum diisi")
                await tg_send(
                    "⚠️ Mode REAL butuh <code>POLYMARKET_WALLET_KEY</code> "
                    "dan <code>POLYMARKET_FUNDER_ADDRESS</code>.\nPakai DEMO dulu."
                )
                return
            save_state({"mode": "REAL", "active": False})
            await tg_answer_callback(cb_id, "✅ Mode REAL dipilih")
            # FIX: kirim pesan BARU dengan kb_main, tidak edit pesan foto
            await tg_send(
                "✅ Mode: 💵 <b>DANA REAL</b>\n\n"
                "Pilih aksi:",
                kb_main()
            )
        else:
            save_state({"mode": "DEMO", "active": False})
            bal = load_virtual_balance()
            await tg_answer_callback(cb_id, "✅ Mode DEMO dipilih")
            # FIX: kirim pesan BARU dengan kb_main, tidak edit pesan foto
            await tg_send(
                f"✅ Mode: 🎮 <b>DANA DEMO</b>\n"
                f"Saldo fiktif: <b>${bal:.2f}</b>\n\n"
                "Pilih aksi:",
                kb_main()
            )
        return

    if data == "start":
        # START BOT → tampilkan pilihan kategori (belum menjalankan bot)
        if not state.get("mode"):
            await tg_answer_callback(cb_id, "⚠️ Pilih mode dulu")
            await tg_send("⚠️ Pilih mode dulu:", kb_mode_select())
            return
        await tg_answer_callback(cb_id, "Pilih kategori")
        await tg_send(
            "📂 <b>PILIH KATEGORI</b>\n\n"
            "Esport + Sport dan Semua Kategori berganti tiap siklus.",
            kb_category()
        )
        return

    if data == "back":
        await tg_answer_callback(cb_id, "Kembali")
        await tg_send("↩️ <b>MENU UTAMA</b>\n\nPilih aksi:", kb_main())
        return

    if data.startswith("cat_"):
        key = data[4:]
        if key not in CAT_NAMES:
            await tg_answer_callback(cb_id, "⚠️ Kategori tidak dikenal")
            return
        if not state.get("mode"):
            await tg_answer_callback(cb_id, "⚠️ Pilih mode dulu")
            await tg_send("⚠️ Pilih mode dulu:", kb_mode_select())
            return
        was_active = bool(state.get("active"))
        if state.get("mode") == "REAL" and not was_active:
            ok, msg = await validate_wallet()
            if not ok:
                await tg_answer_callback(cb_id, "❌ Wallet error")
                await tg_send(f"❌ <b>Gagal koneksi wallet:</b>\n{msg}")
                return
        state["category"]  = key
        state["cycle_idx"] = 0
        state["active"]    = True
        save_state(state)
        await tg_answer_callback(cb_id, "✅ Kategori dipilih")
        title = "🔀 <b>KATEGORI DIGANTI</b>" if was_active else "🤖 <b>BOT DIMULAI</b>"
        await tg_send_photo(
            f"{title}\n"
            f"Scan & auto buy aktif.\n"
            f"Mode: <b>{state['mode']}</b> | Min confidence: {MIN_CONFIDENCE}%\n"
            f"Kategori: <b>{CAT_NAMES[key]}</b>",
            kb_after_start()
        )
        return

    if data == "stop":
        state["active"] = False
        save_state(state)
        await tg_answer_callback(cb_id, "⏸️ Bot dihentikan")
        await tg_send(
            "⏸️ <b>BOT DIHENTIKAN</b>\nPosisi tetap tersimpan.",
            kb_main()
        )
        return

    if data == "status":
        await tg_answer_callback(cb_id, "📊 Status")
        await tg_send_photo(await build_status_text())
        return

    if data == "pnl":
        await tg_answer_callback(cb_id, "📈 Laporan PnL")
        await tg_send_photo(await build_pnl_text())
        return

    if data == "history":
        await tg_answer_callback(cb_id, "📜 Riwayat")
        await tg_send_photo(build_history_text())
        return

    if data == "export":
        await tg_answer_callback(cb_id, "📥 Membuat CSV...")
        await export_csv()
        return

    if data == "export_trend":
        await tg_answer_callback(cb_id, "📥 Membuat CSV trend...")
        await export_trend_csv()
        return

    if data == "reset":
        if state.get("mode") == "DEMO":
            reset_virtual_balance()
            save_positions({})
            _save_json(HISTORY_FILE, [])
            _save_json(DAILY_STATS_FILE, {
                "date": datetime.now(WIB).strftime("%Y-%m-%d"),
                "realized_pnl": 0.0, "trades": 0, "losses": 0,
                "start_balance_real": None,
            })
            await tg_answer_callback(cb_id, "✅ Reset selesai")
            await tg_send(
                f"🔄 <b>RESET DEMO</b>\nSaldo kembali ${VIRTUAL_START_BALANCE:.2f}, "
                "semua posisi & riwayat dihapus.",
                kb_main()
            )
        else:
            await tg_answer_callback(cb_id, "⚠️ Reset hanya untuk DEMO")
            await tg_send("⚠️ Reset hanya tersedia di mode DEMO.", kb_main())
        return


# ── Build teks laporan ─────────────────────────────────────────

async def build_status_text() -> str:
    state     = load_state()
    mode      = state.get("mode") or "-"
    active    = "🟢 AKTIF" if state.get("active") else "🔴 STOP"
    positions = load_positions()
    history   = load_history()
    daily     = load_daily_stats()

    lines = [
        "📊 <b>STATUS BOT</b>",
        f"Mode: <b>{mode}</b> | {active}",
        f"Posisi terbuka: {len(positions)}/{MAX_OPEN_POSITIONS}",
        f"Total trade: {len(history)}",
        f"Kalah hari ini: {daily.get('losses', 0)}/{MAX_DAILY_LOSSES}",
    ]
    if mode == "DEMO":
        bal = load_virtual_balance()
        lines.append(f"Saldo fiktif: <b>${bal:.2f}</b>")
    elif mode == "REAL":
        bal = get_usdc_balance()
        lines.append(f"Saldo pUSD: <b>${bal:.2f}</b>")

    for mid, p in positions.items():
        end_dt = p.get("end_date", "")
        sisa   = ""
        if end_dt:
            try:
                end_utc = datetime.fromisoformat(end_dt.replace("Z", "+00:00"))
                delta   = end_utc - datetime.now(timezone.utc)
                if delta.total_seconds() > 0:
                    h, m = divmod(int(delta.total_seconds() / 60), 60)
                    sisa = f" ⏳{h}j{m}m"
            except Exception:
                pass
        lines.append(
            f"• {p['question'][:50]} — {p['outcome']} @ {p['entry_price']:.2f}{sisa}"
        )
    return "\n".join(lines)


async def build_pnl_text() -> str:
    state     = load_state()
    mode      = state.get("mode") or "-"
    positions = load_positions()
    daily     = load_daily_stats()
    lines = [
        "📈 <b>LAPORAN PNL</b>",
        datetime.now(WIB).strftime("%d %b %Y, %H:%M WIB"),
        f"Mode: <b>{mode}</b>", "",
    ]
    if mode == "DEMO":
        bal   = load_virtual_balance()
        start = _load_json(VIRTUAL_BALANCE_FILE, {}).get("start", VIRTUAL_START_BALANCE)
        pnl   = bal - start
        pct   = (pnl / start * 100) if start > 0 else 0
        status = ("TERPUTAR ✅" if pnl > 0
                  else "HABIS ❌" if bal < 1
                  else "MENURUN ⚠️" if pnl < 0
                  else "STAGNAN")
        lines += [
            f"💰 Modal awal : ${start:.2f}",
            f"💵 Saldo skrg : <b>${bal:.2f}</b>",
            f"📊 PnL total  : <b>{pnl:+.2f} ({pct:+.1f}%)</b>",
            f"📉 Status     : {status}", "",
        ]
    elif mode == "REAL":
        bal       = get_usdc_balance()
        start_bal = daily.get("start_balance_real") or bal
        pnl_today = bal - start_bal
        pct_today = (pnl_today / start_bal * 100) if start_bal > 0 else 0
        lines += [
            f"💵 Saldo pUSD : <b>${bal:.2f}</b>",
            f"📊 PnL hari ini: <b>{pnl_today:+.2f} ({pct_today:+.1f}%)</b>", "",
        ]

    if positions:
        lines.append("🔓 <b>Posisi terbuka:</b>")
        for p in positions.values():
            end_dt = p.get("end_date", "")
            sisa   = ""
            if end_dt:
                try:
                    end_utc = datetime.fromisoformat(end_dt.replace("Z", "+00:00"))
                    delta   = end_utc - datetime.now(timezone.utc)
                    if delta.total_seconds() > 0:
                        h, m = divmod(int(delta.total_seconds() / 60), 60)
                        sisa = f" ⏳{h}j{m}m"
                except Exception:
                    pass
            lines.append(
                f"• {p['question'][:50]} — {p['outcome']} @ {p['entry_price']:.2f}{sisa}"
            )

    lines += [
        "",
        f"📅 PnL hari ini  : ${daily.get('realized_pnl', 0):+.2f}",
        f"🔢 Trade hari ini: {daily.get('trades', 0)}",
        f"❌ Kalah hari ini: {daily.get('losses', 0)}/{MAX_DAILY_LOSSES}",
    ]
    return "\n".join(lines)


def build_history_text(limit: int = 10) -> str:
    history = load_history()
    if not history:
        return "📜 <b>RIWAYAT POSISI</b>\n\nBelum ada riwayat trade."

    total     = len(history)
    menang    = sum(1 for h in history if h.get("hasil") == "MENANG")
    kalah     = sum(1 for h in history if h.get("hasil") == "KALAH")
    exit_     = sum(1 for h in history if h.get("hasil") == "EXIT")
    wr        = (menang / total * 100) if total > 0 else 0
    total_pnl = sum(h.get("pnl_usd", 0) for h in history)

    lines = [
        "📜 <b>RIWAYAT POSISI</b>",
        f"Total: {total} trade | Win Rate: <b>{wr:.1f}%</b>",
        f"✅ {menang} menang | ❌ {kalah} kalah | 🔄 {exit_} exit",
        f"PnL keseluruhan: <b>${total_pnl:+.2f}</b>",
        "",
        "— 10 Terakhir —",
    ]
    for h in history[-limit:][::-1]:
        emoji = "✅" if h["hasil"] == "MENANG" else "❌" if h["hasil"] == "KALAH" else "🔄"
        lines.append(
            f"{emoji} {h['tanggal']} | {h['outcome']} | "
            f"${h['pnl_usd']:+.2f} ({h['pnl_pct']:+.1f}%)\n"
            f"   {h['question'][:50]}"
        )
    return "\n".join(lines)


async def export_csv():
    history = load_history()
    if not history:
        await tg_send("📥 Belum ada riwayat untuk di-export.")
        return
    buf    = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Tanggal", "Bulan", "Pertanyaan", "Outcome",
        "Entry Price", "Exit Price", "Modal ($)",
        "PnL ($)", "PnL (%)", "Hasil",
        "Waktu Buka (UTC)", "Waktu Tutup (UTC)",
    ])
    for h in history:
        writer.writerow([
            h.get("tanggal", ""), h.get("bulan", ""),
            h.get("question", ""), h.get("outcome", ""),
            h.get("entry_price", ""), h.get("exit_price", ""),
            h.get("cost_usd", ""), h.get("pnl_usd", ""),
            h.get("pnl_pct", ""), h.get("hasil", ""),
            h.get("waktu_buka", ""), h.get("waktu_tutup", ""),
        ])
    total_pnl = sum(h.get("pnl_usd", 0) for h in history)
    filename  = f"polymarket_history_{datetime.now(WIB).strftime('%Y%m%d_%H%M')}.csv"
    content   = buf.getvalue().encode("utf-8-sig")
    caption   = f"📥 <b>Export Riwayat</b>\n{len(history)} trade | PnL total: ${total_pnl:+.2f}"
    await tg_send_document(filename, content, caption)


async def export_trend_csv():
    """CSV trend kripto: (1) log keputusan Binance/Chainlink, (2) hasil posisi Up/Down kripto."""
    stamp = datetime.now(WIB).strftime("%Y%m%d_%H%M")
    kirim = False
    try:
        if os.path.exists(TREND_LOG_FILE):
            with open(TREND_LOG_FILE, "rb") as f:
                raw = f.read()
            recs  = list(csv.DictReader(io.StringIO(raw.decode("utf-8", errors="replace"))))
            if recs:
                n_buy = sum(1 for r in recs if r.get("decision") == "buy")
                n_ya  = sum(1 for r in recs if r.get("decision") == "order" and r.get("bought") == "ya")
                await tg_send_document(
                    f"trend_log_{stamp}.csv", raw,
                    f"📥 <b>Log Trend</b>\n{len(recs)} baris | disetujui Groq: {n_buy} | terbeli: {n_ya}")
                kirim = True
    except Exception as e:
        logger.error(f"❌ export trend error: {e}")
    hist = [h for h in load_history()
            if "up or down" in h.get("question", "").lower() and _trend_asset(h.get("question", ""))]
    if hist:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Tanggal", "Pertanyaan", "Outcome", "Entry Price", "Exit Price",
                    "Modal ($)", "PnL ($)", "PnL (%)", "Hasil", "Waktu Buka (UTC)", "Waktu Tutup (UTC)"])
        for h in hist:
            w.writerow([h.get("tanggal", ""), h.get("question", ""), h.get("outcome", ""),
                        h.get("entry_price", ""), h.get("exit_price", ""), h.get("cost_usd", ""),
                        h.get("pnl_usd", ""), h.get("pnl_pct", ""), h.get("hasil", ""),
                        h.get("waktu_buka", ""), h.get("waktu_tutup", "")])
        menang = sum(1 for h in hist if h.get("hasil") == "MENANG")
        kalah  = sum(1 for h in hist if h.get("hasil") == "KALAH")
        pnl    = sum(h.get("pnl_usd", 0) for h in hist)
        await tg_send_document(
            f"trend_hasil_{stamp}.csv", buf.getvalue().encode("utf-8-sig"),
            f"📥 <b>Hasil Trend Kripto</b>\n{len(hist)} trade | menang {menang} | kalah {kalah} | PnL: ${pnl:+.2f}")
        kirim = True
    if not kirim:
        await tg_send("📥 Belum ada data trend untuk di-export.")


# ═══════════════════════════════════════════════════════════════
#  TELEGRAM POLL LOOP
# ═══════════════════════════════════════════════════════════════

async def telegram_poll_loop():
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            await c.get(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates",
                params={"offset": -1, "timeout": 0}
            )
        logger.info("✅ Drop pending updates selesai")
    except Exception as e:
        logger.warning(f"⚠️ Drop updates error: {e}")

    offset      = 0
    retry_delay = 1

    while True:
        try:
            if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN.startswith("ISI_"):
                await asyncio.sleep(30)
                continue

            async with httpx.AsyncClient(timeout=35) as c:
                r = await c.get(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates",
                    params={"offset": offset, "timeout": 25,
                            "allowed_updates": json.dumps(["callback_query", "message"])},
                )

            if r.status_code == 429:
                retry_after = int(r.headers.get("Retry-After", retry_delay))
                logger.warning(f"⚠️ TG 429 rate limit — tunggu {retry_after}s")
                await asyncio.sleep(retry_after)
                retry_delay = min(retry_delay * 2, 60)
                continue

            if r.status_code in (502, 503, 504):
                logger.warning(f"⚠️ TG gateway error {r.status_code} — tunggu 5s")
                await asyncio.sleep(5)
                continue

            retry_delay = 1
            data = r.json()

            if not data.get("ok") and data.get("error_code") == 409:
                logger.warning("⚠️ 409 Conflict: ada instance lain, tunggu 10s")
                await asyncio.sleep(10)
                continue

            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                if "callback_query" in upd:
                    cb = upd["callback_query"]
                    await handle_callback(
                        cb["data"], cb["id"], cb["message"]["message_id"]
                    )
                elif "message" in upd:
                    txt = (upd["message"].get("text") or "").strip()
                    if txt == "/start":
                        await tg_send_photo(
                            "🤖 <b>BOT POLYMARKET</b>\n\nPilih mode dana:",
                            kb_mode_select()
                        )
                    elif txt == "/menu":
                        await tg_send("🎛️ Menu utama:", kb_main())

        except Exception as e:
            logger.warning(f"⚠️ TG poll error: {e}")
            await asyncio.sleep(5)
        await asyncio.sleep(1)


# ═══════════════════════════════════════════════════════════════
#  POLYMARKET CLIENT
# ═══════════════════════════════════════════════════════════════

def _get_poly_client():
    """Buat client SDK baru polymarket."""
    from polymarket import SecureClient, PRODUCTION
    return SecureClient.create(
        private_key=POLYMARKET_WALLET_KEY,
        wallet=POLYMARKET_FUNDER_ADDRESS or None,
        environment=PRODUCTION,
    )


async def validate_wallet() -> tuple[bool, str]:
    if not POLYMARKET_WALLET_KEY or not POLYMARKET_FUNDER_ADDRESS:
        return False, "POLYMARKET_WALLET_KEY atau FUNDER_ADDRESS kosong"
    try:
        bal = get_usdc_balance()
        if bal >= 0:
            return True, f"Saldo pUSD: ${bal:.2f}"
        return False, "Gagal ambil saldo"
    except Exception as e:
        return False, str(e)


def _iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_sports_market(question: str) -> bool:
    q = question.lower()
    return any(kw in q for kw in SPORTS_KEYWORDS)


def _in_category(question: str, cat: str) -> bool:
    if cat == "sport":
        q = question.lower()
        return any(kw in q for kw in SPORT_ONLY_KEYWORDS)
    if cat == "esport":
        q = question.lower()
        return any(kw in q for kw in ESPORT_KEYWORDS)
    rx = CATEGORY_REGEX.get(cat)
    return bool(rx and rx.search(question))


_ANALYZED: dict[str, int] = {}
_ROTATION_NO = 0


def _recently_analyzed(market_id: str) -> bool:
    r = _ANALYZED.get(market_id)
    return r is not None and (_ROTATION_NO - r) <= SKIP_ROTASI


def _mark_analyzed(market_id: str):
    _ANALYZED[market_id] = _ROTATION_NO


def _next_category() -> str | None:
    """Kategori untuk siklus ini; untuk mode bergantian, nomor siklus maju satu."""
    state = load_state()
    sel = state.get("category")
    if not sel:
        return None
    rot = CAT_ROTATION.get(sel)
    if not rot:
        return sel if sel in CAT_NAMES else None
    idx = int(state.get("cycle_idx", 0))
    state["cycle_idx"] = idx + 1
    save_state(state)
    return rot[idx % len(rot)]


def _parse_game_time(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        ).astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


async def _fetch_esports_markets(hours: float) -> list[dict]:
    """Ambil market esports yang gameStartTime-nya dalam `hours` jam ke depan."""
    now        = datetime.now(timezone.utc)
    limit_time = now + timedelta(hours=hours)
    found: dict[str, dict] = {}
    failed = False
    async with httpx.AsyncClient(timeout=30) as c:
        for series_id in ESPORTS_SERIES_IDS:
            try:
                offset = 0
                while offset <= 1000:  # batas pengaman
                    r = await c.get(f"{GAMMA_API}/events", params={
                        "series_id": series_id,
                        "tag_id":    ESPORTS_TAG_ID,
                        "active":    "true",
                        "closed":    "false",
                        "limit":     100,
                        "offset":    offset,
                    })
                    r.raise_for_status()
                    data = r.json()
                    if not data:
                        break
                    for event in data:
                        for market in event.get("markets") or []:
                            if market.get("closed"):
                                continue
                            mtype = market.get("sportsMarketType")
                            if mtype and str(mtype).lower() != "moneyline":
                                continue
                            game_time = _parse_game_time(market.get("gameStartTime"))
                            if game_time is None:
                                continue
                            if now <= game_time <= limit_time:
                                found[str(market.get("id"))] = market
                    if len(data) < 100:
                        break
                    offset += 100
            except Exception:
                failed = True
    if failed:
        logger.error("❌ Gagal scan")
    return list(found.values())


async def _fetch_tag_markets(tag_ids: list[str], hours: float) -> list[dict]:
    """Ambil market dari event ber-tag tertentu yang berakhir dalam `hours` jam."""
    now        = datetime.now(timezone.utc)
    limit_time = now + timedelta(hours=hours)
    found: dict[str, dict] = {}
    failed = False
    async with httpx.AsyncClient(timeout=30) as c:
        for tag_id in tag_ids:
            try:
                offset = 0
                while offset <= 1000:  # batas pengaman
                    r = await c.get(f"{GAMMA_API}/events", params={
                        "tag_id":       tag_id,
                        "active":       "true",
                        "closed":       "false",
                        "end_date_min": _iso_z(now),
                        "end_date_max": _iso_z(limit_time),
                        "limit":        100,
                        "offset":       offset,
                    })
                    r.raise_for_status()
                    data = r.json()
                    if not data:
                        break
                    for event in data:
                        for market in event.get("markets") or []:
                            if market.get("closed"):
                                continue
                            end = _parse_game_time(market.get("endDate"))
                            if end is None or not (now <= end <= limit_time):
                                continue
                            found[str(market.get("id"))] = market
                    if len(data) < 100:
                        break
                    offset += 100
            except Exception:
                failed = True
    if failed:
        logger.error("❌ Gagal scan")
    return list(found.values())


async def _fetch_markets_in_window(hours: float, sports_only: bool = False,
                                   category: str | None = None) -> list[dict]:
    now   = datetime.now(timezone.utc)
    limit = min(TOP_MARKETS * 10, 200) if (sports_only or category) else min(TOP_MARKETS * 3, 100)
    params = {
        "active":       "true",
        "closed":       "false",
        "end_date_min": _iso_z(now),
        "end_date_max": _iso_z(now + timedelta(hours=hours)),
        "limit":        limit,
        "_sort":        "volume24hr",
        "_order":       "desc",
    }
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(f"{GAMMA_API}/markets", params=params)
        r.raise_for_status()
        markets = r.json()

    if category:
        markets = [m for m in markets if _in_category(m.get("question", ""), category)]
        if category == "esport":
            esports = await _fetch_esports_markets(hours)
            esp_ids = {str(m.get("id")) for m in esports}
            markets = esports + [m for m in markets if str(m.get("id")) not in esp_ids]
        tag_ids = CATEGORY_TAG_IDS.get(category)
        if tag_ids:
            tagged  = await _fetch_tag_markets(tag_ids, hours)
            tag_set = {str(m.get("id")) for m in tagged}
            markets = tagged + [m for m in markets if str(m.get("id")) not in tag_set]

    elif sports_only:
        markets = [m for m in markets if _is_sports_market(m.get("question", ""))]
        logger.info(f"🔍 Filter sports: {len(markets)} market lolos")

        # Tambahkan market esports (CS2) berdasarkan gameStartTime
        esports  = await _fetch_esports_markets(hours)
        esp_ids  = {str(m.get("id")) for m in esports}
        markets  = esports + [m for m in markets if str(m.get("id")) not in esp_ids]

    return markets


def _parse_market(m: dict) -> dict | None:
    try:
        raw    = m.get("outcomePrices", "[]")
        prices = json.loads(raw) if isinstance(raw, str) else raw
        # Hanya ambil market binary (2 pilihan YES/NO) — hapus yang 3+ pilihan
        if not prices or len(prices) != 2:
            return None

        # Hapus market yang mengandung keyword terlarang
        question = m.get("question", "").lower()
        if any(kw in question for kw in SKIP_MARKET_KEYWORDS):
            return None

        yes = float(prices[0])
        if not (MIN_ODDS <= yes <= MAX_ODDS):
            return None
        outs = m.get("outcomes", "[]")
        if isinstance(outs, str):
            try:
                outs = json.loads(outs)
            except (ValueError, TypeError):
                outs = []
        tokens = m.get("clobTokenIds", "[]")
        if isinstance(tokens, str):
            tokens = json.loads(tokens)
        if not tokens or len(tokens) < 2:
            return None
        return {
            "id":        str(m.get("id")),
            "question":  m.get("question", ""),
            "category":  m.get("category", ""),
            "yes_price": yes,
            "no_price":  float(prices[1]),
            "volume":    float(m.get("volume", 0) or 0),
            "end_date":  m.get("endDate", ""),
            "token_yes": tokens[0],
            "token_no":  tokens[1],
            "outcomes":  [str(x) for x in outs] if isinstance(outs, list) else [],
        }
    except (ValueError, IndexError, TypeError, json.JSONDecodeError):
        return None


async def get_top_markets() -> tuple[list[dict], str]:
    try:
        cat = _next_category()
        if cat:
            nama = CAT_NAMES[cat]
            for hours, label in [
                (LIVE_HOURS,       f"⚡ {nama} ≤ {LIVE_HOURS} jam"),
                (HOURS_TO_CLOSE,   f"{nama} ≤ {HOURS_TO_CLOSE} jam"),
                (FALLBACK_1_HOURS, f"{nama} ≤ {FALLBACK_1_HOURS} jam"),
                (FALLBACK_2_HOURS, f"{nama} ≤ {FALLBACK_2_HOURS} jam"),
            ]:
                markets = await _fetch_markets_in_window(hours, category=cat)
                result  = [p for p in (_parse_market(m) for m in markets) if p and not _recently_analyzed(p["id"])][:TOP_MARKETS]
                if result:
                    for p in result:
                        p["kategori"] = cat
                    logger.info(f"✅ {len(result)} market ditemukan ({label})")
                    return result, label
            return [], nama

        for hours, label in [
            (LIVE_HOURS,       f"⚡ Live ≤ {LIVE_HOURS} jam"),
            (HOURS_TO_CLOSE,   f"🏆 Olahraga ≤ {HOURS_TO_CLOSE} jam"),
            (FALLBACK_1_HOURS, f"🏆 Olahraga ≤ {FALLBACK_1_HOURS} jam"),
            (FALLBACK_2_HOURS, f"🏆 Olahraga ≤ {FALLBACK_2_HOURS} jam"),
        ]:
            markets = await _fetch_markets_in_window(hours, sports_only=True)
            result  = [p for p in (_parse_market(m) for m in markets) if p and not _recently_analyzed(p["id"])][:TOP_MARKETS]
            if result:
                logger.info(f"✅ {len(result)} market ditemukan ({label})")
                return result, label

        markets = await _fetch_markets_in_window(FALLBACK_2_HOURS, sports_only=False)
        result  = [p for p in (_parse_market(m) for m in markets) if p and not _recently_analyzed(p["id"])][:TOP_MARKETS]
        if result:
            label = f"🌐 Semua kategori ≤ {FALLBACK_2_HOURS} jam"
            logger.info(f"⚠️ Fallback: {len(result)} market")
            return result, label

        return [], "0 market"
    except Exception as e:
        logger.error("❌ Gagal scan")
        return [], "error"


async def get_market_status(market_id: str) -> dict | None:
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get(f"{GAMMA_API}/markets/{market_id}")
            r.raise_for_status()
            return r.json()
    except Exception as e:
        logger.warning(f"⚠️ Market status error {market_id}: {e}")
        return None


def get_usdc_balance() -> float:
    try:
        PUSD_CONTRACT = "0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB"
        padded = POLYMARKET_FUNDER_ADDRESS.lower().replace("0x", "").zfill(64)
        data   = "0x70a08231" + padded
        payload = {
            "jsonrpc": "2.0", "id": 1,
            "method":  "eth_call",
            "params":  [{"to": PUSD_CONTRACT, "data": data}, "latest"],
        }
        import httpx as _h
        rpc_list = [
            "https://rpc.ankr.com/polygon",
            "https://polygon-bor-rpc.publicnode.com",
            "https://1rpc.io/matic",
        ]
        for rpc in rpc_list:
            try:
                r   = _h.post(rpc, json=payload, timeout=10)
                raw = r.json().get("result")
                if raw:
                    return round(int(raw, 16) / 1e6, 4)
            except Exception:
                continue
        return 0.0
    except Exception as e:
        logger.error(f"❌ Balance error: {e}")
        return 0.0


def get_best_bid(token_id: str) -> float | None:
    try:
        import httpx as _h
        r = _h.get(f"{CLOB_API}/price",
                   params={"token_id": token_id, "side": "SELL"}, timeout=10)
        return float(r.json().get("price", 0))
    except Exception as e:
        logger.error(f"❌ get_best_bid error: {e}")
        return None


def get_book_prices(token_id: str, amount_usd: float | None = None) -> dict | None:
    """Ask/bid asli dari order book + estimasi harga isi untuk `amount_usd`."""
    try:
        import httpx as _h
        r = _h.get(f"{CLOB_API}/book", params={"token_id": token_id}, timeout=10)
        r.raise_for_status()
        book = r.json()
        asks = sorted((float(x["price"]), float(x["size"])) for x in book.get("asks") or [])
        bids = sorted(((float(x["price"]), float(x["size"])) for x in book.get("bids") or []),
                      reverse=True)
        if not asks:
            return None
        out = {"ask": asks[0][0], "bid": bids[0][0] if bids else 0.0,
               "worst": None, "avg": None}
        if amount_usd:
            remaining, spent, shares, worst = float(amount_usd), 0.0, 0.0, None
            for price, size in asks:
                take = min(remaining, price * size)
                if take <= 0:
                    continue
                spent    += take
                shares   += take / price
                remaining -= take
                worst     = price
                if remaining <= 1e-9:
                    break
            if remaining <= 1e-6 and shares > 0:
                out["worst"] = worst
                out["avg"]   = spent / shares
        return out
    except Exception as e:
        logger.error(f"❌ get_best_ask error: {e}")
        return None


def get_best_ask(token_id: str) -> float | None:
    info = get_book_prices(token_id)
    return info["ask"] if info else None


def _fill_price(res: dict, fallback: float) -> float:
    """Harga isi sebenarnya (dibayar / share diterima); fallback ke estimasi."""
    try:
        o = res.get("order")
        making = float(getattr(o, "making_amount", 0) or 0)
        taking = float(getattr(o, "taking_amount", 0) or 0)
        if making > 0 and taking > 0 and 0 < making / taking < 1:
            return making / taking
    except Exception:
        pass
    return fallback


# ═══════════════════════════════════════════════════════════════
#  ORDER: pakai SDK baru polymarket
# ═══════════════════════════════════════════════════════════════

def buy_outcome(token_id: str, amount_usd: float) -> dict:
    if is_demo():
        return {"success": True, "dry_run": True,
                "order": {"note": f"DEMO: beli ${amount_usd:.2f}"}}
    try:
        amount_usd = round(amount_usd, 2)
        if amount_usd < 1.0:
            return {"success": False, "error": "Minimal $1 per order"}

        # Cek spread dulu sebelum beli
        info = get_book_prices(token_id)
        ask  = info["ask"] if info else 0
        bid  = info["bid"] if info else 0

        if ask > 0 and bid > 0:
            spread_pct = (ask - bid) / ask * 100
            if spread_pct > MAX_SPREAD_PCT:
                logger.info(f"⏭️ Skip spread terlalu besar: {spread_pct:.1f}% > {MAX_SPREAD_PCT}%")
                return {"success": False, "error": f"Spread {spread_pct:.1f}% terlalu besar"}

        client = _get_poly_client()
        result = client.place_market_order(
            token_id=token_id,
            side="BUY",
            amount=amount_usd,
            order_type="FOK",
        )
        logger.info(f"📋 buy response: {result}")

        # Cek making_amount > 0 — kalau 0 artinya tidak ada likuiditas
        if result.ok:
            if hasattr(result, "making_amount") and float(result.making_amount) == 0:
                logger.warning(f"⚠️ Order delayed/no fill — making_amount=0, skip catat posisi")
                return {"success": False, "error": "Order tidak terisi (no fill)"}
            tx = result.transactions_hashes[0] if result.transactions_hashes else ""
            return {"success": True, "order": result, "tx_hash": tx}
        return {"success": False, "error": str(result)}

    except Exception as e:
        err = str(e)
        if "liquidity" in err.lower():
            logger.info(f"⏭️ Skip no liquidity: {token_id[:20]}...")
        else:
            logger.error(f"❌ buy_outcome error: {e}")
        return {"success": False, "error": err}


def sell_outcome(token_id: str, shares: float) -> dict:
    if is_demo():
        return {"success": True, "dry_run": True,
                "order": {"note": f"DEMO: jual {shares:.4f} share"}}
    try:
        if shares <= 0:
            return {"success": False, "error": "Shares tidak valid"}

        client = _get_poly_client()
        # SDK baru: pakai shares parameter (jumlah kontrak yang dipegang)
        result = client.place_market_order(
            token_id=token_id,
            side="SELL",
            shares=round(shares, 2),
            order_type="FOK",
        )
        logger.info(f"📋 sell response: {result}")

        if result.ok:
            tx = result.transactions_hashes[0] if result.transactions_hashes else ""
            return {"success": True, "order": result, "tx_hash": tx}
        return {"success": False, "error": str(result)}

    except Exception as e:
        err = str(e)
        if "liquidity" in err.lower():
            logger.info(f"⏭️ Sell skip — no liquidity, tunggu market resolve")
        else:
            logger.error(f"❌ sell_outcome error: {e}")
        return {"success": False, "error": err}


_REDEEM_LOGGED: set = set()


def _redeem_ok(resp) -> bool:
    if resp is None:
        return False
    if isinstance(resp, dict):
        if resp.get("success") is False or resp.get("error") or resp.get("errorMsg"):
            return False
    return True


def _redeem_tx(resp) -> str:
    if isinstance(resp, dict):
        return str(resp.get("transactionHash") or resp.get("tx_hash") or resp.get("txHash") or "")
    for attr in ("transaction_hash", "tx_hash", "transactionHash"):
        v = getattr(resp, attr, None)
        if v:
            return str(v)
    return ""


def redeem_position(market_id: str, condition_id: str) -> dict:
    if is_demo():
        return {"success": True, "dry_run": True, "note": "DEMO: claim disimulasikan"}
    if not condition_id:
        return {"success": False, "error": "conditionId kosong"}
    import inspect
    errors = []

    # 1) SDK baru (polymarket): cari method redeem yang cocok
    client = None
    try:
        client = _get_poly_client()
        for name in ("redeem", "redeem_positions", "redeem_position"):
            fn = getattr(client, name, None)
            if not callable(fn):
                continue
            params = inspect.signature(fn).parameters
            if "condition_id" in params:
                kw = {"condition_id": condition_id}
            elif "conditionId" in params:
                kw = {"conditionId": condition_id}
            else:
                errors.append(f"{name}{inspect.signature(fn)}")
                continue
            others = [n for n, q in params.items()
                      if n not in kw and q.default is q.empty
                      and q.kind in (q.POSITIONAL_OR_KEYWORD, q.KEYWORD_ONLY)]
            if others:
                errors.append(f"{name}{inspect.signature(fn)}")
                continue
            resp = fn(**kw)
            if _redeem_ok(resp):
                logger.info(f"📋 redeem response: {resp}")
                return {"success": True, "resp": resp, "tx_hash": _redeem_tx(resp)}
            errors.append(f"{name}: {resp}")
    except Exception as e:
        errors.append(f"sdk: {e}")

    # 2) py_clob_client lama (kalau tersedia)
    try:
        from py_clob_client.client import ClobClient
        from py_clob_client.constants import POLYGON
        old = ClobClient(
            host=CLOB_API,
            key=POLYMARKET_WALLET_KEY,
            chain_id=POLYGON,
            signature_type=1,
            funder=POLYMARKET_FUNDER_ADDRESS or None,
        )
        old.set_api_creds(old.create_or_derive_api_creds())
        if hasattr(old, "redeem"):
            resp = old.redeem(condition_id=condition_id)
            if _redeem_ok(resp):
                logger.info(f"📋 redeem response: {resp}")
                return {"success": True, "resp": resp, "tx_hash": _redeem_tx(resp)}
            errors.append(f"clob: {resp}")
    except Exception as e:
        errors.append(f"clob: {e}")

    if not errors and client is not None:
        names = [n for n in dir(client) if "redeem" in n.lower() or "claim" in n.lower()]
        errors.append(f"tidak ada method redeem di SDK (mirip: {names})")
    err = "; ".join(errors)[:300] or "redeem gagal"
    if condition_id not in _REDEEM_LOGGED:   # log sekali per market
        _REDEEM_LOGGED.add(condition_id)
        logger.error(f"❌ redeem gagal: {err}")
    return {"success": False, "error": err}


def _polygonscan_link(tx_hash) -> str:
    if tx_hash:
        h = str(tx_hash)
        if h and h != "None":
            return f"\n🔗 <a href='{POLYGONSCAN_TX}{h}'>Lihat di Polygonscan</a>"
    return ""


# ═══════════════════════════════════════════════════════════════
#  FIX GROQ: prompt lebih tegas + regex robust
# ═══════════════════════════════════════════════════════════════

async def get_news(query: str, max_items: int = 4) -> str:
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as c:
            r = await c.get("https://news.google.com/rss/search",
                            params={"q": query[:100], "hl": "en-US",
                                    "gl": "US", "ceid": "US:en"})
            r.raise_for_status()
            root = ET.fromstring(r.text)
        items = root.findall(".//item")[:max_items]
        if not items:
            return "Tidak ada berita terkait"
        return "\n".join(f"- {(it.findtext('title') or '').strip()}" for it in items)
    except Exception as e:
        logger.warning(f"⚠️ News error: {e}")
        return "Berita tidak tersedia"


_GROQ_PACE: dict = {}     # kunci -> waktu paling cepat panggilan berikutnya
_GROQ_BLOCK: dict = {}    # kunci -> diblokir sampai (kemungkinan batas harian habis)
_LIM_NOTICE: dict = {}
_RESET_RX = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?")


def _parse_reset(v) -> float:
    """'2m59.56s' / '7.66s' / '10ms' -> detik."""
    if not v:
        return 0.0
    mm = _RESET_RX.fullmatch(str(v).strip())
    if not mm:
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    h, mi, se, ms = (float(x) if x else 0.0 for x in mm.groups())
    return h * 3600 + mi * 60 + se + ms / 1000


def _groq_note(key, headers):
    """Baca sisa kuota dari header respons; atur jeda kalau hampir habis."""
    try:
        rem_tok = int(headers.get("x-ratelimit-remaining-tokens", -1))
        rem_req = int(headers.get("x-ratelimit-remaining-requests", -1))
    except (TypeError, ValueError, AttributeError):
        return
    wait = 0.0
    if 0 <= rem_tok < GROQ_SISA_TOKEN_MIN:
        wait = max(wait, _parse_reset(headers.get("x-ratelimit-reset-tokens")))
    if 0 <= rem_req < 2:
        wait = max(wait, _parse_reset(headers.get("x-ratelimit-reset-requests")))
    if wait > 0:
        _GROQ_PACE[key] = _time.time() + min(wait, 120)


async def _groq_post(c, key, payload):
    """Panggil Groq: jeda adaptif dari header, coba ulang saat 429, berhenti kalau kuota harian habis."""
    if _time.time() < _GROQ_BLOCK.get(key, 0):
        raise RuntimeError("429 kuota Groq habis (diblokir sementara)")
    t = _GROQ_PACE.get(key, 0) - _time.time()
    if t > 0:
        await asyncio.sleep(min(t, 120))
    r = None
    for attempt in range(3):
        r = await c.post("https://api.groq.com/openai/v1/chat/completions",
                         headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                         json=payload)
        _groq_note(key, r.headers)
        if r.status_code == 429:
            try:
                wait = float(r.headers.get("retry-after", 10))
            except (TypeError, ValueError):
                wait = 10
            if wait > 120:       # kemungkinan batas harian: jangan menunggu, blokir sementara
                _GROQ_BLOCK[key] = _time.time() + min(wait, 3600)
                break
            if attempt < 2:
                await asyncio.sleep(min(max(wait, 1), 65))
                continue
        break
    return r


async def _price_gate(m: dict) -> bool:
    """Cek harga dulu, baru tanya Groq: minimal satu sisi (YES/NO) punya ask di MIN_ODDS..MAX_ODDS."""
    res = await asyncio.gather(
        *(asyncio.to_thread(get_book_prices, m.get(k)) for k in ("token_yes", "token_no")),
        return_exceptions=True)
    ok = False
    for key, bk in zip(("yes_price", "no_price"), res):
        if isinstance(bk, dict):
            m[key] = bk["ask"]          # harga asli untuk prompt Groq
            if MIN_ODDS <= bk["ask"] <= MAX_ODDS:
                ok = True
    return ok


async def analyze_market(market: dict) -> dict:
    news   = (await get_news(market["question"]))[:450]
    kat_nama = CAT_NAMES.get(market.get("kategori"), "Umum")
    prompt = f"""Kamu adalah analis prediction market profesional.

KATEGORI: {kat_nama}

PERTANYAAN: {market['question']}
BERAKHIR: {market.get('end_date') or '?'}
HARGA YES: {market['yes_price']:.2%} | HARGA NO: {market['no_price']:.2%}

BERITA (bisa kosong):
{news}

CARA ANALISIS:
1. Analisis KONTEKS pertanyaan — siapa/apa yang lebih mungkin menang/terjadi berdasarkan pengetahuan tim, pemain, liga, data cuaca, data ekonomi, harga aset, atau tren sesuai kategori
2. Harga pasar adalah PETUNJUK saja, bukan penentu utama — cari value bet (beli yang underpriced)
3. Contoh: Cruz Azul tim kuat main kandang → pilih YES meski YES hanya 44¢
4. Contoh: Pemain biasa diminta cetak 3 gol → pilih NO meski NO sudah 80¢
5. Berita hanya bonus — kalau tidak ada berita, analisis dari nama tim/pemain/konteks
6. Pilih outcome yang PALING MUNGKIN terjadi, bukan yang harganya paling tinggi
7. SKIP hanya kalau benar-benar tidak bisa diprediksi (50/50 murni tanpa info apapun)

Balas HANYA satu baris JSON valid, tanpa teks lain, tanpa backtick:
{{"signal":"BUY_YES","confidence":75,"recommended_outcome":"YES","reasoning":"alasan max 8 kata"}}"""

    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await _groq_post(c, _groq_key(market.get('kategori')), {
                "model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1, "max_tokens": 200})
            r.raise_for_status()
            raw = r.json()["choices"][0]["message"]["content"].strip()

        # FIX: hapus thinking tags, lalu cari JSON
        raw = re.sub(r'<think>.*?</think>', '', raw, flags=re.DOTALL).strip()
        json_match = re.search(r'\{.*?\}', raw, re.DOTALL)
        if not json_match:
            logger.warning(f"⚠️ Groq no JSON: {raw[:100]}")
            return {"signal": "SKIP", "confidence": 0,
                    "recommended_outcome": "SKIP", "recommended_token": None}

        result  = json.loads(json_match.group())
        outcome = result.get("recommended_outcome", "SKIP")
        conf    = int(result.get("confidence", 0) or 0)

        # FIX: paksa SKIP kalau confidence di zona abu-abu 50-59
        if conf < MIN_CONFIDENCE:
            outcome = "SKIP"
            result["signal"] = "SKIP"

        logger.info(f"🧠 Groq: {outcome} | conf={conf}% | {result.get('reasoning','')[:60]}")

        result["recommended_token"] = (
            market["token_yes"] if outcome == "YES"
            else market["token_no"] if outcome == "NO"
            else None
        )
        return result

    except Exception as e:
        if "429" in str(e):
            logger.error("❌ Groq 429 (batas permintaan)")
        else:
            logger.error(f"❌ Groq error: {e}")
        return {"signal": "SKIP", "confidence": 0,
                "recommended_outcome": "SKIP", "recommended_token": None,
                "error": True, "limited": "429" in str(e)}


# ═══════════════════════════════════════════════════════════════
#  POSITION MANAGEMENT
# ═══════════════════════════════════════════════════════════════

async def manage_open_positions() -> int:
    if not ENABLE_SELL:
        return 0
    positions = load_positions()
    if not positions:
        return 0
    sold = 0
    demo = is_demo()
    notif_data = _load_json("notif_cache.json", {})

    for market_id, pos in list(positions.items()):
        token_id = pos["token_id"]
        cost     = float(pos.get("cost_usd", 1.0))

        status          = await get_market_status(market_id)
        resolved        = False
        winning_outcome = None
        if status:
            closed = status.get("closed") or status.get("umaResolutionStatus") == "resolved"
            if closed:
                try:
                    raw_prices = status.get("outcomePrices", "[]")
                    prices     = json.loads(raw_prices) if isinstance(raw_prices, str) else raw_prices
                    final_yes  = float(prices[0])
                except Exception:
                    final_yes  = None
                # Dianggap selesai hanya kalau pemenang jelas (>=0.99 / <=0.01).
                # Kalau belum jelas (belum resolve / dibatalkan), tunggu — jangan dianggap kalah.
                if final_yes is not None and final_yes >= 0.99:
                    winning_outcome = "YES"
                    resolved = True
                elif final_yes is not None and final_yes <= 0.01:
                    winning_outcome = "NO"
                    resolved = True

        if resolved:
            won    = (winning_outcome == pos["outcome"])
            shares = float(pos["shares"])
            if won:
                if demo:
                    gain = shares * 1.0
                    bal  = load_virtual_balance() + gain
                    save_virtual_balance(bal)
                    close_position(market_id, realized_pnl=gain - cost,
                                   exit_price=1.0, reason="MENANG")
                    sold += 1
                    await tg_send_photo(
                        f"🎉 <b>MENANG (DEMO)</b>\n{pos['question'][:80]}\n"
                        f"+${gain:.2f} → saldo ${bal:.2f}"
                    )
                else:
                    res = redeem_position(market_id, status.get("conditionId", ""))
                    if res.get("success"):
                        gain    = shares * 1.0
                        tx_link = _polygonscan_link(res.get("tx_hash", ""))
                        close_position(market_id, realized_pnl=gain - cost,
                                       exit_price=1.0, reason="MENANG")
                        sold += 1
                        # Hapus cache notif kalau berhasil
                        notif_data.pop(f"notif_claim_{market_id}", None)
                        _save_json("notif_cache.json", notif_data)
                        await tg_send_photo(
                            f"🎉 <b>CLAIM BERHASIL</b>\n"
                            f"{pos['question'][:80]}\n+${gain:.2f}{tx_link}"
                        )
                    else:
                        # Notif gagal claim HANYA SEKALI
                        notif_key = f"notif_claim_{market_id}"
                        if notif_key not in notif_data:
                            await tg_send(
                                f"⚠️ <b>Claim gagal — lakukan manual</b>\n"
                                f"{pos['question'][:80]}\n"
                                f"Setelah claim manual di Polymarket, posisi akan terhapus otomatis."
                            )
                            notif_data[notif_key] = True
                            _save_json("notif_cache.json", notif_data)

                        # Cek apakah posisi sudah di-claim manual
                        # Kalau market sudah closed tapi posisi tidak ada lagi di Polymarket → hapus
                        try:
                            poly_client = _get_poly_client()
                            open_pos    = list(poly_client.list_positions())
                            open_ids    = [str(p.asset_id) for p in open_pos]
                            if token_id not in open_ids:
                                close_position(market_id, realized_pnl=0.0,
                                               exit_price=1.0, reason="MENANG")
                                notif_data.pop(notif_key, None)
                                _save_json("notif_cache.json", notif_data)
                                await tg_send(
                                    f"✅ Posisi sudah di-claim manual, dihapus dari tracking.\n"
                                    f"{pos['question'][:60]}"
                                )
                        except Exception as e:
                            logger.warning(f"⚠️ Cek posisi manual gagal: {e}")
            else:
                close_position(market_id, realized_pnl=-cost,
                               exit_price=0.0, reason="KALAH")
                await tg_send_photo(
                    f"❌ <b>KALAH</b>\n{pos['question'][:80]}\n"
                    f"-${cost:.2f}"
                )
            continue

        # Exit atas 0.99 (dimatikan kalau ENABLE_AUTO_SELL = False)
        if not ENABLE_AUTO_SELL:
            continue
        bid = get_best_bid(token_id)
        if bid is not None and bid >= EXIT_UPPER:
            shares = float(pos["shares"])
            if demo:
                gain = shares * bid
                bal  = load_virtual_balance() + gain
                save_virtual_balance(bal)
                close_position(market_id, realized_pnl=gain - cost,
                               exit_price=bid, reason="EXIT")
                sold += 1
                await tg_send_photo(
                    f"✅ <b>EXIT 0.99 (DEMO)</b>\n{pos['question'][:80]}\n"
                    f"+${gain - cost:+.2f} → saldo ${bal:.2f}"
                )
            else:
                res = sell_outcome(token_id, shares)
                if res.get("success"):
                    gain    = shares * bid
                    tx_link = _polygonscan_link(res.get("tx_hash", ""))
                    close_position(market_id, realized_pnl=gain - cost,
                                   exit_price=bid, reason="EXIT")
                    sold += 1
                    notif_data.pop(f"notif_sell_{market_id}", None)
                    _save_json("notif_cache.json", notif_data)
                    await tg_send_photo(
                        f"✅ <b>JUAL 0.99</b>\n{pos['question'][:80]}\n"
                        f"+${gain - cost:+.2f}{tx_link}"
                    )
                else:
                    # Notif gagal jual HANYA SEKALI
                    notif_key = f"notif_sell_{market_id}"
                    if notif_key not in notif_data:
                        await tg_send(
                            f"⚠️ Gagal jual otomatis (no liquidity)\n"
                            f"{pos['question'][:60]}\nTunggu market resolve."
                        )
                        notif_data[notif_key] = True
                        _save_json("notif_cache.json", notif_data)
    return sold


# ═══════════════════════════════════════════════════════════════
#  LAPORAN & ALERT
# ═══════════════════════════════════════════════════════════════

async def maybe_send_hourly_report():
    now = datetime.now(WIB)
    if now.minute > 5:
        return
    key  = now.strftime("%Y-%m-%d-%H")
    last = _load_json(LAST_REPORT_FILE, {"last": "", "midnight": ""})
    if last.get("last") == key:
        return
    last["last"] = key
    _save_json(LAST_REPORT_FILE, last)
    await tg_send_photo(await build_pnl_text())


async def maybe_send_midnight_report():
    now = datetime.now(WIB)
    if now.hour != 0 or now.minute > 5:
        return
    key  = now.strftime("%Y-%m-%d-midnight")
    last = _load_json(LAST_REPORT_FILE, {"last": "", "midnight": ""})
    if last.get("midnight") == key:
        return
    last["midnight"] = key
    _save_json(LAST_REPORT_FILE, last)

    history   = load_history()
    today_str = now.strftime("%Y-%m-%d")
    today_h   = [h for h in history if h.get("tanggal") == today_str]
    if not today_h:
        return
    menang    = sum(1 for h in today_h if h.get("hasil") == "MENANG")
    kalah     = sum(1 for h in today_h if h.get("hasil") == "KALAH")
    pnl_today = sum(h.get("pnl_usd", 0) for h in today_h)
    wr        = (menang / len(today_h) * 100) if today_h else 0
    await tg_send_photo(
        f"🌙 <b>LAPORAN HARIAN — {today_str}</b>\n"
        f"Trade: {len(today_h)} | ✅ {menang} menang | ❌ {kalah} kalah\n"
        f"Win Rate: {wr:.1f}% | PnL: <b>${pnl_today:+.2f}</b>"
    )


async def check_real_balance_alert():
    if is_demo():
        return
    stats = load_daily_stats()
    bal   = get_usdc_balance()

    if not stats.get("start_balance_real"):
        stats["start_balance_real"] = bal
        _save_json(DAILY_STATS_FILE, stats)
        return

    start    = stats["start_balance_real"]
    drop_pct = ((start - bal) / start * 100) if start > 0 else 0
    if drop_pct >= ALERT_BALANCE_DROP_PCT:
        await tg_send(
            f"🚨 <b>ALERT SALDO TURUN {drop_pct:.1f}%</b>\n"
            f"Awal: ${start:.2f} → Sekarang: ${bal:.2f}"
        )
    if bal < MIN_USDC_BALANCE:
        await tg_send(f"⚠️ <b>SALDO RENDAH: ${bal:.2f}</b>")


# ═══════════════════════════════════════════════════════════════
#  CYCLE
# ═══════════════════════════════════════════════════════════════

async def run_cycle():
    state = load_state()
    if not state.get("active"):
        return

    if daily_loss_exceeded():
        await tg_send(
            f"🛑 <b>DAILY LOSS LIMIT</b>\n"
            f"Sudah kalah {MAX_DAILY_LOSSES}x hari ini. Bot stop otomatis."
        )
        state["active"] = False
        save_state(state)
        return

    await check_real_balance_alert()
    await manage_open_positions()
    markets, label = await get_top_markets()
    if not markets:
        logger.info(f"💤 Tidak ada market — {label}")
        return

    demo = is_demo()
    for m in markets:
        if already_held(m["id"]):
            _mark_analyzed(m["id"])
            continue
        if team_already_held(m["question"]):
            _mark_analyzed(m["id"])
            continue
        if not can_open_new_position():
            break

        await asyncio.sleep(3)  # delay agar Google News / Groq tidak 429
        analysis = await analyze_market(m)
        if not analysis.get("error"):
            _mark_analyzed(m["id"])
        sig      = analysis.get("signal", "SKIP")
        conf     = int(analysis.get("confidence", 0) or 0)
        if sig == "SKIP" or conf < MIN_CONFIDENCE:
            continue
        token = analysis.get("recommended_token")
        if not token:
            continue

        # Cek harga aktual dari CLOB sebelum beli
        ask = get_best_ask(token)
        if ask is None:
            logger.info(f"⏭️ Skip — gagal ambil harga ask")
            continue

        # Validasi harga aktual dalam range 40-60%
        if not (MIN_ODDS <= ask <= MAX_ODDS):
            logger.info(f"⏭️ Skip — harga aktual {ask:.2f} di luar range {MIN_ODDS}-{MAX_ODDS}")
            continue

        amount = get_bet_amount(conf)

        # Estimasi harga isi dari order book (jangan beli kalau menyapu di atas batas)
        book = get_book_prices(token, amount)
        if not book or book["worst"] is None:
            logger.info("⏭️ Skip — likuiditas order book kurang")
            continue
        if book["worst"] > MAX_ODDS:
            logger.info(f"⏭️ Skip — estimasi isi {book['worst']:.2f} di atas {MAX_ODDS}")
            continue

        if demo:
            bal = load_virtual_balance()
            if bal < amount:
                await tg_send(f"⚠️ Saldo DEMO habis (${bal:.2f}). Reset via tombol.")
                return
        else:
            bal = get_usdc_balance()
            if bal < amount:
                await tg_send(f"⚠️ pUSD tidak cukup: ${bal:.2f} (butuh ${amount:.2f})")
                return

        res = buy_outcome(token, amount)
        if res.get("success"):
            fill = _fill_price(res, book["avg"])
            if demo:
                save_virtual_balance(load_virtual_balance() - amount)
            record_buy(m, analysis["recommended_outcome"], token, amount, fill)
            tx_link = _polygonscan_link(res.get("tx_hash", "")) if not demo else ""
            await tg_send_photo(
                f"🛒 <b>BELI {'DEMO' if demo else 'REAL'}</b> [{label}]\n"
                f"📌 {m['question'][:90]}\n"
                f"🎯 {analysis['recommended_outcome']} @ {fill:.2f} — ${amount:.2f}\n"
                f"📊 Confidence: {conf}%\n"
                f"🧠 {analysis.get('reasoning', '-')}{tx_link}"
            )
        else:
            logger.error("❌ Gagal beli")
        await asyncio.sleep(2)


# ═══════════════════════════════════════════════════════════════
#  POLY3: BATCH PER KATEGORI (tanpa siklus)
# ═══════════════════════════════════════════════════════════════

_last_manage = 0.0


async def _housekeeping(force: bool = False) -> bool:
    """Cek posisi, claim, saldo, laporan tiap MANAGE_EVERY_DETIK. False = bot harus berhenti."""
    global _last_manage
    import time as _t
    now = _t.time()
    if not force and now - _last_manage < MANAGE_EVERY_DETIK:
        return True
    _last_manage = now
    state = load_state()
    if not state.get("active"):
        return False
    if daily_loss_exceeded():
        await tg_send(
            f"🛑 <b>DAILY LOSS LIMIT</b>\n"
            f"Sudah kalah {MAX_DAILY_LOSSES}x hari ini. Bot stop otomatis."
        )
        state["active"] = False
        save_state(state)
        return False
    await check_real_balance_alert()
    await manage_open_positions()
    await maybe_send_hourly_report()
    await maybe_send_midnight_report()
    return True


async def _sleep_active(seconds: float, sel=None):
    """Tidur sambil tetap cek posisi; berhenti lebih awal kalau bot stop / kategori diganti."""
    end = asyncio.get_event_loop().time() + seconds
    while asyncio.get_event_loop().time() < end:
        st = load_state()
        if not st.get("active") or (sel is not None and st.get("category") != sel):
            return
        if not await _housekeeping():
            return
        await asyncio.sleep(min(5, max(0.1, end - asyncio.get_event_loop().time())))


# ═══════════════════════════════════════════════════════════════
#  TREND KRIPTO: BINANCE + CHAINLINK  (market "Up or Down")
#  Alur: hitung dulu dari data harga langsung -> Groq menyetujui.
#  Selain BTC/ETH/SOL (emas, minyak, gas, dll) market "Up or Down" dibuang.
# ═══════════════════════════════════════════════════════════════

import math
import time as _time
from collections import deque

_TREND_ASSETS = [
    (re.compile(r"\b(?:bitcoin|btc)\b", re.I),  "BTCUSDT", "btc/usd"),
    (re.compile(r"\b(?:ethereum|eth)\b", re.I), "ETHUSDT", "eth/usd"),
    (re.compile(r"\b(?:solana|sol)\b", re.I),   "SOLUSDT", "sol/usd"),
    (re.compile(r"\bbnb\b", re.I),                "BNBUSDT", "bnb/usd"),
    (re.compile(r"\b(?:dogecoin|doge)\b", re.I),  "DOGEUSDT", "doge/usd"),
    (re.compile(r"\b(?:xrp|ripple)\b", re.I),     "XRPUSDT", "xrp/usd"),
    (re.compile(r"(?i:hyperliquid)|\bHYPE\b"),    "HYPEUSDT", "hype/usd"),
    (re.compile(r"(?i:zcash)|\bZEC\b"),           "ZECUSDT", "zec/usd"),
]
_TIME_RANGE   = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)\s*-\s*(\d{1,2})(?::(\d{2}))?\s*([ap]m)", re.I)
_TIME_SINGLE  = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)\s*et\b", re.I)
_TREND_WINDOWS = {5, 15, 30, 60}   # window > 2 jam tidak dipakai


def _trend_asset(question: str):
    for rx, sym, cl in _TREND_ASSETS:
        if rx.search(question or ""):
            return sym, cl
    return None


_LEVEL_RX = re.compile(
    r"\b(above|over|higher than|greater than|below|under|lower than|less than)\b"
    r"[^0-9$]{0,12}\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([km]\b)?", re.I)
_PATH_WORDS = re.compile(r"\b(?:reach|hit|touch|dip|fall|drop|crash|rise|surge|climb)\b", re.I)


def _parse_level(question: str):
    """('above'|'below', target) dari judul seperti 'Bitcoin above $47,400 on ...'. None kalau tidak jelas."""
    if _PATH_WORDS.search(question or ""):     # market 'menyentuh' bergantung jalur harga: tidak ditangani
        return None
    mm = _LEVEL_RX.search(question or "")
    if not mm:
        return None
    try:
        num = float(mm.group(2).replace(",", ""))
    except ValueError:
        return None
    suf = (mm.group(3) or "").lower()
    num *= 1000 if suf == "k" else 1e6 if suf == "m" else 1
    if num <= 0:
        return None
    word = mm.group(1).lower()
    return ("above" if word in ("above", "over", "higher than", "greater than") else "below"), num


def _level_ok(market: dict) -> bool:
    q = market.get("question", "")
    outs = [str(x).strip().lower() for x in (market.get("outcomes") or [])]
    return bool(_trend_asset(q) and _parse_level(q) and len(outs) == 2
                and set(outs) == {"yes", "no"} and _parse_game_time(market.get("end_date")))


def _trend_kind(market: dict):
    """None = market biasa | 'trend' = Up/Down kripto | 'level' = kripto di atas/bawah $X | 'drop' = Up/Down lain."""
    q = market.get("question", "")
    if "up or down" in q.lower():
        return "trend" if (TREND_BINANCE and _trend_asset(q)) else "drop"
    if TREND_BINANCE and _level_ok(market):
        return "level"
    return None


def _to_min(h, m, ap) -> int:
    h = int(h) % 12
    if ap.lower() == "pm":
        h += 12
    return h * 60 + int(m or 0)


def _window_minutes(question: str):
    """Durasi window dari judul, mis. '6:00AM-6:15AM' = 15. None kalau tidak terbaca."""
    r = _TIME_RANGE.search(question or "")
    if r:
        d = (_to_min(r.group(4), r.group(5), r.group(6)) - _to_min(r.group(1), r.group(2), r.group(3))) % 1440
        return d if d in _TREND_WINDOWS else None
    if _TIME_SINGLE.search(question or ""):
        return 60
    return None


# ── Indikator ────────────────────────────────────────────────

def _sgn(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def _ema_series(values, period):
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    e = sum(values[:period]) / period
    out = [e]
    for v in values[period:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def _ema_last(values, period):
    s = _ema_series(values, period)
    return s[-1] if s else None


def _rsi(values, period=14):
    if len(values) <= period:
        return None
    ch = [values[i] - values[i - 1] for i in range(1, len(values))]
    g = [max(x, 0) for x in ch]
    l = [max(-x, 0) for x in ch]
    ag = sum(g[:period]) / period
    al = sum(l[:period]) / period
    for i in range(period, len(g)):
        ag = (ag * (period - 1) + g[i]) / period
        al = (al * (period - 1) + l[i]) / period
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def _macd_hist(values):
    e12 = _ema_series(values, 12)
    e26 = _ema_series(values, 26)
    if not e26 or len(e12) < len(e26):
        return None
    off = len(e12) - len(e26)
    line = [e12[off + i] - e26[i] for i in range(len(e26))]
    sig = _ema_series(line, 9)
    if not sig:
        return None
    return line[-1] - sig[-1]


def _adx_wilder(candles, period=14):
    if len(candles) < period * 2 + 1:
        return None
    pdm, mdm, trs = [], [], []
    for i in range(1, len(candles)):
        c, p = candles[i], candles[i - 1]
        up, dn = c["high"] - p["high"], p["low"] - c["low"]
        pdm.append(up if up > dn and up > 0 else 0)
        mdm.append(dn if dn > up and dn > 0 else 0)
        trs.append(max(c["high"] - c["low"], abs(c["high"] - p["close"]), abs(c["low"] - p["close"])))
    atr, pp, mm = sum(trs[:period]), sum(pdm[:period]), sum(mdm[:period])
    dxs = []
    for i in range(period, len(trs) + 1):
        if i > period:
            atr = atr - atr / period + trs[i - 1]
            pp  = pp - pp / period + pdm[i - 1]
            mm  = mm - mm / period + mdm[i - 1]
        if atr == 0:
            dxs.append(0.0)
            continue
        pdi, mdi = 100 * pp / atr, 100 * mm / atr
        dxs.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0)
    if len(dxs) < period:
        return None
    a = sum(dxs[:period]) / period
    for d in dxs[period:]:
        a = (a * (period - 1) + d) / period
    return a


def _ewma_vol(closes, lam=0.94):
    """Volatilitas per menit (log-return) dari candle 1 menit."""
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))
            if closes[i - 1] > 0 and closes[i] > 0]
    if len(rets) < 20:
        return None
    var = sum(r * r for r in rets[:20]) / 20
    for r in rets[20:]:
        var = lam * var + (1 - lam) * r * r
    return math.sqrt(var)


def _book_imbalance(depth) -> float:
    try:
        bv = sum(float(p) * float(q) for p, q in depth["bids"])
        av = sum(float(p) * float(q) for p, q in depth["asks"])
    except Exception:
        return 0.0
    t = bv + av
    return (bv - av) / t * 100 if t else 0.0


def _candles(raw, now_ms):
    out = []
    for x in raw or []:
        try:
            if int(x[6]) > now_ms:      # candle yang belum selesai dibuang
                continue
            out.append({"t": int(x[0]), "open": float(x[1]), "high": float(x[2]),
                        "low": float(x[3]), "close": float(x[4]),
                        "vol": float(x[5]), "taker": float(x[9])})
        except (ValueError, IndexError, TypeError):
            continue
    return out


def _trend_score(c1, c5, c15, depth):
    """Skor tren -1..+1 dan ringkasan indikator."""
    votes = []
    for c in (c1, c5, c15):
        cl = [x["close"] for x in c]
        e9, e21 = _ema_last(cl, 9), _ema_last(cl, 21)
        if e9 is not None and e21 is not None:
            votes.append(_sgn(e9 - e21))
    ema_mean = sum(votes) / len(votes) if votes else 0.0
    mh = _macd_hist([x["close"] for x in c5])
    macd_vote = _sgn(mh) if mh is not None else 0
    adx5 = _adx_wilder(c5)
    f = _clip(((adx5 or 0) - 15) / 20, 0, 1)
    r14 = _rsi([x["close"] for x in c1], 14)
    rsi_term = _clip(((r14 if r14 is not None else 50) - 50) / 25, -1, 1)
    last = c1[-10:]
    vol = sum(x["vol"] for x in last)
    taker = (sum(x["taker"] for x in last) / vol) if vol > 0 else 0.5
    taker_term = _clip((taker - 0.5) * 4, -1, 1)
    imb = _book_imbalance(depth)
    book_term = _clip(imb / 50, -1, 1)
    score = _clip(f * (0.5 * ema_mean + 0.2 * macd_vote)
                  + 0.15 * taker_term + 0.10 * book_term + 0.05 * rsi_term, -1, 1)
    info = {"ema": ema_mean, "macd": macd_vote, "adx": adx5, "rsi": r14,
            "taker": taker, "imb": imb}
    return score, info


def _prob_up(p_open, p_now, minutes_left, sigma_min, score) -> float:
    t  = max(minutes_left, 0.25)
    sd = max(sigma_min * math.sqrt(t), 1e-6)
    z  = math.log(p_now / p_open) / sd + TREND_DRIFT_K * score * math.sqrt(t)
    return _clip(0.5 * (1 + math.erf(z / math.sqrt(2))), 0.02, 0.98)


# ── Chainlink (lewat aliran data publik Polymarket) ──────────

_CL_TICKS: dict = {}
_CL_STATE = {"connected": False, "last_msg": 0.0, "warned": 0.0}


def _cl_ingest(symbol, ts, price):
    if not symbol:
        return
    try:
        symbol = str(symbol).lower()
        price  = float(price)
        ts     = float(ts)
    except (TypeError, ValueError):
        return
    if price <= 0:
        return
    if ts < 1e12:
        ts *= 1000
    dq = _CL_TICKS.get(symbol)
    if dq is None:
        dq = _CL_TICKS[symbol] = deque(maxlen=12000)
    dq.append((int(ts), price))


def _cl_on_message(raw):
    try:
        msg = json.loads(raw)
    except (TypeError, ValueError):
        return
    if not isinstance(msg, dict):
        return
    payload = msg.get("payload")
    if not isinstance(payload, dict):
        return
    sym  = payload.get("symbol")
    data = payload.get("data")
    if isinstance(data, list):
        for d in data:
            if isinstance(d, dict):
                _cl_ingest(sym, d.get("timestamp"), d.get("value", d.get("price")))
        return
    ts = payload.get("timestamp") or msg.get("timestamp") or _time.time() * 1000
    _cl_ingest(sym, ts, payload.get("value", payload.get("price")))


def _cl_open(symbol, start_ms, tol_ms=20000):
    best, bd = None, None
    for ts, p in list(_CL_TICKS.get(symbol, ())):
        d = abs(ts - start_ms)
        if d <= tol_ms and (bd is None or d < bd):
            best, bd = p, d
    return best


def _cl_last(symbol, max_age_ms=30000):
    dq = _CL_TICKS.get(symbol)
    if not dq:
        return None
    ts, p = dq[-1]
    return p if _time.time() * 1000 - ts <= max_age_ms else None


async def chainlink_listener():
    try:
        import websockets
    except ImportError:
        logger.info("ℹ️ websockets belum terpasang — trend memakai harga Binance")
        return
    delay = 5
    while True:
        try:
            async with websockets.connect(CHAINLINK_WS, ping_interval=20,
                                          ping_timeout=20, open_timeout=15) as ws:
                await ws.send(json.dumps({"action": "subscribe", "subscriptions": [
                    {"topic": "crypto_prices_chainlink", "type": "*", "filters": ""}]}))
                delay = 5
                _CL_STATE["connected"] = True
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=90)
                    _CL_STATE["last_msg"] = _time.time()
                    _cl_on_message(raw)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            _CL_STATE["connected"] = False
            now = _time.time()
            if now - _CL_STATE["warned"] > 1800:
                _CL_STATE["warned"] = now
                logger.error(f"❌ Chainlink socket putus: {str(e)[:80]}")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 120)


# ── Binance (data publik, tanpa kunci) ───────────────────────

_BIN_CACHE: dict = {}
_BIN_BLOCK_UNTIL = 0.0


def _bin_get(path, params, ttl=15):
    global _BIN_BLOCK_UNTIL
    now = _time.time()
    key = (path, tuple(sorted(params.items())))
    hit = _BIN_CACHE.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    if now < _BIN_BLOCK_UNTIL:
        return None
    try:
        r = httpx.get(BINANCE_BASE + path, params=params, timeout=10,
                      headers={"User-Agent": "poly-bot/1.0"})
        if r.status_code in (418, 429):
            try:
                wait = int(r.headers.get("retry-after", 60))
            except (TypeError, ValueError):
                wait = 60
            _BIN_BLOCK_UNTIL = now + min(max(wait, 10), 600)
            return None
        r.raise_for_status()
        data = r.json()
    except Exception:
        return None
    _BIN_CACHE[key] = (now, data)
    if len(_BIN_CACHE) > 300:
        for k in [k for k, v in _BIN_CACHE.items() if now - v[0] > 300]:
            _BIN_CACHE.pop(k, None)
    return data


_BIN_OFF = {"t": 0.0, "ms": 0}


def _bin_offset() -> int:
    """Selisih jam Binance - jam perangkat (ms), diperbarui tiap 5 menit."""
    now = _time.time()
    if now - _BIN_OFF["t"] < 300 or now < _BIN_BLOCK_UNTIL:
        return _BIN_OFF["ms"]
    try:
        a = _time.time() * 1000
        r = httpx.get(BINANCE_BASE + "/api/v3/time", timeout=10,
                      headers={"User-Agent": "poly-bot/1.0"})
        b_ = _time.time() * 1000
        r.raise_for_status()
        off = int(float(r.json()["serverTime"]) - (a + b_) / 2)
        if abs(off) <= 600000:
            _BIN_OFF["ms"] = off
        _BIN_OFF["t"] = now
    except Exception:
        _BIN_OFF["t"] = now - 240        # coba lagi sebentar lagi
    return _BIN_OFF["ms"]


_BIN_BAD: dict = {}


def _gather_binance(symbol, start_ms):
    now_t = _time.time()
    if _BIN_BAD.get(symbol, 0) > now_t or now_t < _BIN_BLOCK_UNTIL:
        return None
    if _bin_get("/api/v3/ticker/price", {"symbol": symbol}, 3) is None:
        if _time.time() >= _BIN_BLOCK_UNTIL:       # simbol tidak ada di Binance / sedang bermasalah
            _BIN_BAD[symbol] = _time.time() + 600
        return None
    k1    = _bin_get("/api/v3/klines", {"symbol": symbol, "interval": "1m", "limit": 150}, 15)
    k5    = _bin_get("/api/v3/klines", {"symbol": symbol, "interval": "5m", "limit": 120}, 30)
    k15   = _bin_get("/api/v3/klines", {"symbol": symbol, "interval": "15m", "limit": 100}, 60)
    depth = _bin_get("/api/v3/depth", {"symbol": symbol, "limit": 20}, 10)
    price = _bin_get("/api/v3/ticker/price", {"symbol": symbol}, 3)
    kopen = (_bin_get("/api/v3/klines", {"symbol": symbol, "interval": "1m",
                                         "startTime": start_ms, "limit": 1}, 300)
             if start_ms is not None else None)
    k60   = _bin_get("/api/v3/klines", {"symbol": symbol, "interval": "1h", "limit": 100}, 300)
    k240  = _bin_get("/api/v3/klines", {"symbol": symbol, "interval": "4h", "limit": 100}, 900)
    if not (isinstance(k1, list) and isinstance(k5, list)
            and isinstance(k15, list) and isinstance(price, dict)):
        return None
    return {"k1": k1, "k5": k5, "k15": k15, "k60": k60, "k240": k240,
            "depth": depth, "price": price, "kopen": kopen}


# ── Log keputusan ke CSV (tidak ke layar) ────────────────────

_TREND_COLS = ["utc", "asset", "market_id", "question", "source", "minutes_left",
               "open", "now", "move_pct", "sigma_min", "score", "p_up", "side",
               "listed", "edge", "groq", "conf", "decision", "ask", "bought", "htf", "data", "tipe"]
_TREND_HDR_OK = False


def _trend_log(row: dict):
    global _TREND_HDR_OK
    try:
        if not _TREND_HDR_OK:
            _TREND_HDR_OK = True
            if os.path.exists(TREND_LOG_FILE):
                with open(TREND_LOG_FILE, encoding="utf-8") as f:
                    first = f.readline().strip()
                if first != ",".join(_TREND_COLS):   # format lama: simpan terpisah
                    os.replace(TREND_LOG_FILE,
                               f"trend_log_lama_{int(_time.time())}.csv")
        new = not os.path.exists(TREND_LOG_FILE)
        with open(TREND_LOG_FILE, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=_TREND_COLS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow(row)
    except Exception:
        pass


def _htf_score(c60, c240):
    """Skor tren besar -1..+1 dari 1h dan 4h, plus label teks."""
    parts = {}
    for name, c in (("1h", c60), ("4h", c240)):
        cl = [x["close"] for x in c]
        e9, e21, e50 = _ema_last(cl, 9), _ema_last(cl, 21), _ema_last(cl, 50)
        if e9 is None or e21 is None or e50 is None:
            continue
        parts[name] = (_sgn(e9 - e21) + _sgn(e21 - e50)) / 2
    if not parts:
        return None, "tidak tersedia"
    ema_part = sum(parts.values()) / len(parts)
    cl60 = [x["close"] for x in c60]
    mh = _macd_hist(cl60) if len(cl60) >= 40 else None
    macd_vote = _sgn(mh) if mh is not None else 0
    adx1 = _adx_wilder(c60) if len(c60) >= 29 else None
    f = _clip(((adx1 if adx1 is not None else 15) - 15) / 20, 0, 1)
    score = _clip(0.7 * ema_part + 0.3 * macd_vote, -1, 1) * (0.5 + 0.5 * f)
    lab = lambda v: "naik" if v > 0.25 else "turun" if v < -0.25 else "netral"
    return score, ", ".join(f"{k} {lab(v)}" for k, v in parts.items())


def _data_quality(c1, c5, c15, b, now_ms):
    """Pemeriksaan data Binance (terpotong / usang / tidak konsisten). Return (alasan_buruk|None, ringkasan)."""
    age1 = (now_ms - (c1[-1]["t"] + 60000)) / 1000
    i0   = len(c1) - 60            # menit yang hilang di 60 candle 1m terakhir
    gaps = max(0, round((c1[-1]["t"] - c1[i0]["t"]) / 60000) - 59)
    txt  = f"{len(c1)}/{len(c5)}/{len(c15)}|age{age1:.0f}s|gap{gaps}"
    bad  = None
    if age1 > 150:
        bad = "skip_stale"
    elif gaps > 3:
        bad = "skip_gap"
    else:
        try:
            if abs(float(b["price"]["price"]) / c1[-1]["close"] - 1) > 0.01:
                bad = "skip_price"
        except (ValueError, KeyError, TypeError, ZeroDivisionError):
            bad = "skip_price"
    return bad, txt


def _htf_weight(minutes: float) -> float:
    if minutes <= 15:
        return 0.0
    if minutes <= 30:
        return 0.10
    if minutes <= 60:
        return 0.20
    if minutes <= 120:
        return 0.35
    return 0.50


def _level_minutes_left(m: dict):
    end = _parse_game_time(m.get("end_date"))
    if end is None:
        return None
    left = (end - datetime.now(timezone.utc)).total_seconds() / 60
    return left if left >= 1.0 else None


def _trend_asset_busy(sym: str) -> bool:
    """True kalau masih ada posisi Up/Down aset ini yang window-nya belum berakhir."""
    now = datetime.now(timezone.utc)
    for pos in load_positions().values():
        q = pos.get("question", "")
        if "up or down" not in q.lower() and not _parse_level(q):
            continue
        a = _trend_asset(q)
        if not a or a[0] != sym:
            continue
        end = _parse_game_time(pos.get("end_date"))
        if end is not None and end > now:
            return True
    return False


def _trend_minutes_left(m: dict):
    """Sisa menit kalau window sedang berjalan; None kalau belum mulai / selesai / judul tidak terbaca."""
    dur = _window_minutes(m.get("question", ""))
    end = _parse_game_time(m.get("end_date"))
    if not dur or end is None:
        return None
    now   = datetime.now(timezone.utc)
    start = end - timedelta(minutes=dur)
    if not (start <= now < end):
        return None
    left = (end - now).total_seconds() / 60
    return left if left >= 1.0 else None


def _trend_order_log(m: dict, ask, status: str):
    asset = _trend_asset(m.get("question", ""))
    _trend_log({"utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                "asset": asset[0] if asset else "", "market_id": m.get("id"),
                "tipe": "level" if _trend_kind(m) == "level" else "updown",
                "question": m.get("question", "")[:80], "decision": "order",
                "ask": ask, "bought": status})


# ── Analisis market kripto "di atas/bawah $X" ────────────────
# Dua cara: (1) hitungan dari harga langsung Binance + indikator, (2) berita; Groq menyetujui.

_LEVEL_SEEN: dict = {}


async def analyze_level(m: dict) -> dict:
    skip = {"signal": "SKIP", "confidence": 0,
            "recommended_outcome": "SKIP", "recommended_token": None}
    try:
        q     = m.get("question", "")
        asset = _trend_asset(q)
        lv    = _parse_level(q)
        end   = _parse_game_time(m.get("end_date"))
        outs  = [str(x).strip().lower() for x in (m.get("outcomes") or [])]
        if not asset or not lv or end is None or len(outs) != 2 or set(outs) != {"yes", "no"}:
            return skip
        mid  = str(m.get("id"))
        seen = _LEVEL_SEEN.get(mid)
        if seen and _time.time() - seen < LEVEL_RECHECK_MENIT * 60:
            return skip
        sym, _cl = asset
        direction, strike = lv
        off_ms = await asyncio.to_thread(_bin_offset)
        now    = datetime.now(timezone.utc) + timedelta(milliseconds=off_ms)
        minutes_left = (end - now).total_seconds() / 60
        if minutes_left < 1.0:
            return skip
        now_ms = int(now.timestamp() * 1000)

        b = await asyncio.to_thread(_gather_binance, sym, None)
        if not b:
            return skip
        c1, c5, c15 = _candles(b["k1"], now_ms), _candles(b["k5"], now_ms), _candles(b["k15"], now_ms)
        if len(c1) < 60 or len(c5) < 40 or len(c15) < 25:
            return skip
        bad, data_txt = _data_quality(c1, c5, c15, b, now_ms)
        row = {"utc": now.strftime("%Y-%m-%d %H:%M:%S"), "asset": sym, "tipe": "level",
               "market_id": m.get("id"), "question": q[:80], "source": "binance",
               "minutes_left": round(minutes_left, 1), "open": strike, "data": data_txt}
        if bad:
            _trend_log(dict(row, decision=bad))
            return skip
        sigma = _ewma_vol([x["close"] for x in c1[-120:]])
        if not sigma:
            return skip
        if minutes_left >= 60:
            s5 = _ewma_vol([x["close"] for x in c5[-100:]])
            if s5:
                sigma = max(sigma, s5 / math.sqrt(5))
        p_now = float(b["price"]["price"])
        if p_now <= 0 or abs(math.log(p_now / strike)) > 0.5:   # target tidak masuk akal: salah baca judul
            return skip

        score, info = _trend_score(c1, c5, c15, b.get("depth"))
        w_htf = _htf_weight(minutes_left)
        htf, htf_txt = None, "tidak tersedia"
        if w_htf > 0:
            c60  = _candles(b.get("k60"), now_ms)
            c240 = _candles(b.get("k240"), now_ms)
            if len(c60) >= 55:
                htf, htf_txt = _htf_score(c60, c240 if len(c240) >= 55 else [])
        if htf is not None:
            score = _clip((1 - w_htf) * score + w_htf * htf, -1, 1)

        t   = max(minutes_left, 0.25)
        sd  = max(sigma * math.sqrt(t), 1e-6)
        z   = math.log(p_now / strike) / sd + TREND_DRIFT_K * score * math.sqrt(t)
        p_above = _clip(0.5 * (1 + math.erf(z / math.sqrt(2))), 0.02, 0.98)
        p_yes   = p_above if direction == "above" else 1 - p_above
        yes_idx = outs.index("yes")
        if p_yes >= 0.5:
            side_idx, p_side, side_name = yes_idx, p_yes, "YES"
        else:
            side_idx, p_side, side_name = 1 - yes_idx, 1 - p_yes, "NO"
        token  = m["token_yes"] if side_idx == 0 else m["token_no"]
        label  = "YES" if side_idx == 0 else "NO"
        listed = m["yes_price"] if side_idx == 0 else m["no_price"]
        min_edge = TREND_MIN_EDGE + 0.04     # sumber penentu hasil belum terverifikasi
        bk = await asyncio.to_thread(get_book_prices, token)
        ask_real = bk["ask"] if bk else None
        edge = p_side - (ask_real if ask_real is not None else listed)
        dist_pct = (p_now / strike - 1) * 100
        row.update({"now": p_now, "move_pct": round(dist_pct, 4), "sigma_min": round(sigma, 6),
                    "score": round(score, 3), "p_up": round(p_yes, 3), "side": side_name,
                    "listed": listed, "edge": round(edge, 3),
                    "ask": round(ask_real, 3) if ask_real is not None else "",
                    "htf": round(htf, 3) if htf is not None else ""})
        base = dict(skip, p_side=p_side, min_edge=min_edge)
        if ask_real is None:
            _trend_log(dict(row, decision="skip_nobook"))
            return base
        if not (MIN_ODDS <= ask_real <= MAX_ODDS):
            _trend_log(dict(row, decision="skip_odds"))
            return base
        if edge < min_edge - 0.02:
            _trend_log(dict(row, decision="skip_edge"))
            return base

        # Cara kedua: berita (hanya dipanggil kalau hitungan harga lolos)
        try:
            news = (await get_news(q))[:500]
        except Exception:
            news = "tidak tersedia"
        if htf is None:
            htf_rel = ""
        elif abs(htf) < 0.15:
            htf_rel = " (netral terhadap usulan)"
        else:
            yes_dir = (1 if direction == "above" else -1) * (1 if side_name == "YES" else -1)
            htf_rel = " (searah dengan usulan)" if _sgn(htf) == yes_dir else " (bertentangan dengan usulan)"
        rsi_txt = f"{info['rsi']:.0f}" if info["rsi"] is not None else "-"
        adx_txt = f"{info['adx']:.0f}" if info["adx"] is not None else "-"
        arah = "di ATAS" if direction == "above" else "di BAWAH"
        prompt = f"""Kamu validator keputusan trading. Bot sudah menghitung peluang dari data harga langsung dan indikator.

MARKET: {q}
Pertanyaan: apakah harga akan {arah} {strike:,.2f} saat market berakhir?
Aset: {sym} | Harga sekarang (Binance): {p_now:,.4f} | Jarak ke target: {dist_pct:+.2f}%
Sisa waktu: {minutes_left:.0f} menit | Volatilitas 1m: {sigma*100:.4f}%
Peluang YES (model): {p_yes:.0%}
Usulan: beli {side_name} @ {ask_real:.2f} (selisih peluang {edge:+.0%})
Indikator: tren EMA (1m/5m/15m) {info['ema']:+.2f} | MACD 5m {info['macd']:+d} | ADX 5m {adx_txt} | RSI14 1m {rsi_txt} | taker beli {info['taker']:.0%} | order book {info['imb']:+.0f}%
Tren besar: {htf_txt}{htf_rel}
Berita terbaru (bisa usang):
{news}

Setujui hanya jika data harga dan berita tidak bertentangan dengan usulan. Kalau berita bertentangan dengan data harga langsung, percayai data harga. Tolak jika jarak ke target terlalu tipis atau waktu terlalu mepet.
Balas HANYA satu baris JSON: {{"approve":true,"confidence":70,"reason":"maks 8 kata"}}"""

        await asyncio.sleep(MARKET_DELAY_DETIK)
        async with httpx.AsyncClient(timeout=30) as c:
            r = await _groq_post(c, _groq_key(m.get('kategori')), {
                "model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1, "max_tokens": 200})
            r.raise_for_status()
            raw = r.json()["choices"][0]["message"]["content"].strip()
        _LEVEL_SEEN[mid] = _time.time()
        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        jm  = re.search(r"\{.*?\}", raw, re.DOTALL)
        if not jm:
            _trend_log(dict(row, decision="groq_no_json"))
            return base
        res     = json.loads(jm.group())
        approve = str(res.get("approve")).lower() in ("true", "1", "yes")
        conf    = int(res.get("confidence", 0) or 0)
        reason  = str(res.get("reason", ""))[:60]
        ok      = approve and conf >= MIN_CONFIDENCE
        _trend_log(dict(row, groq="approve" if approve else "reject", conf=conf,
                        decision="buy" if ok else "skip_groq"))
        if not ok:
            return base
        return {"signal": "BUY_YES" if label == "YES" else "BUY_NO",
                "confidence": conf, "recommended_outcome": label,
                "recommended_token": token, "p_side": p_side, "min_edge": min_edge,
                "reasoning": (f"{sym[:3]} {p_now:,.0f} vs target {strike:,.0f} ({direction}), sisa {minutes_left:.0f}m, "
                              f"P={p_side:.0%}, edge {edge:+.0%}. {reason}")}
    except Exception as e:
        if "429" in str(e):
            logger.error("❌ Groq 429 (batas permintaan)")
        return {"signal": "SKIP", "confidence": 0, "recommended_outcome": "SKIP",
                "recommended_token": None, "error": True, "limited": "429" in str(e)}


# ── Analisis satu market Up/Down kripto ──────────────────────

async def analyze_trend(m: dict) -> dict:
    skip = {"signal": "SKIP", "confidence": 0,
            "recommended_outcome": "SKIP", "recommended_token": None}
    try:
        q     = m.get("question", "")
        asset = _trend_asset(q)
        dur   = _window_minutes(q)
        end   = _parse_game_time(m.get("end_date"))
        outs  = [str(x).strip().lower() for x in (m.get("outcomes") or [])]
        if not asset or not dur or end is None:
            return skip
        if end.second != 0 or end.minute % 5 != 0:
            return skip
        if len(outs) != 2 or "up" not in outs or "down" not in outs:
            return skip
        sym, clsym = asset
        start = end - timedelta(minutes=dur)
        off_ms = await asyncio.to_thread(_bin_offset)
        now   = datetime.now(timezone.utc) + timedelta(milliseconds=off_ms)
        if not (start <= now < end):        # belum mulai / sudah berakhir
            return skip
        minutes_left = (end - now).total_seconds() / 60
        if minutes_left < 1.0:              # terlalu mepet
            return skip
        start_ms, now_ms = int(start.timestamp() * 1000), int(now.timestamp() * 1000)

        b = await asyncio.to_thread(_gather_binance, sym, start_ms)
        if not b:
            return skip
        c1, c5, c15 = _candles(b["k1"], now_ms), _candles(b["k5"], now_ms), _candles(b["k15"], now_ms)
        if len(c1) < 60 or len(c5) < 40 or len(c15) < 25:
            return skip
        bad, data_txt = _data_quality(c1, c5, c15, b, now_ms)
        if bad:
            _trend_log({"utc": now.strftime("%Y-%m-%d %H:%M:%S"), "asset": sym,
                        "market_id": m.get("id"), "question": q[:80],
                        "decision": bad, "data": data_txt})
            return skip
        sigma = _ewma_vol([x["close"] for x in c1[-120:]])
        if not sigma:
            return skip
        if dur >= 60:    # window panjang: pakai volatilitas yang lebih besar (lebih hati-hati)
            s5 = _ewma_vol([x["close"] for x in c5[-100:]])
            if s5:
                sigma = max(sigma, s5 / math.sqrt(5))

        # Harga buka & sekarang harus dari sumber yang sama
        p_open = p_now = None
        source = "binance"
        co, cn = _cl_open(clsym, start_ms), _cl_last(clsym)
        if co and cn:
            p_open, p_now, source = co, cn, "chainlink"
        else:
            ko = b.get("kopen")
            try:
                if isinstance(ko, list) and ko and int(ko[0][0]) == start_ms:
                    p_open = float(ko[0][1])
                    p_now  = float(b["price"]["price"])
            except (ValueError, IndexError, TypeError, KeyError):
                p_open = p_now = None
        if not p_open or not p_now or p_open <= 0 or p_now <= 0:
            return skip

        score, info = _trend_score(c1, c5, c15, b.get("depth"))
        w_htf = TREND_HTF_WEIGHT.get(dur, 0.0)
        htf, htf_txt = None, "tidak tersedia"
        if w_htf > 0:
            c60  = _candles(b.get("k60"), now_ms)
            c240 = _candles(b.get("k240"), now_ms)
            if len(c60) >= 55:
                htf, htf_txt = _htf_score(c60, c240 if len(c240) >= 55 else [])
        if htf is not None:
            score = _clip((1 - w_htf) * score + w_htf * htf, -1, 1)
        p_up   = _prob_up(p_open, p_now, minutes_left, sigma, score)
        up_idx = outs.index("up")
        if p_up >= 0.5:
            side_idx, p_side = up_idx, p_up
        else:
            side_idx, p_side = 1 - up_idx, 1 - p_up
        token  = m["token_yes"] if side_idx == 0 else m["token_no"]
        label  = "YES" if side_idx == 0 else "NO"
        listed = m["yes_price"] if side_idx == 0 else m["no_price"]
        side_name = "Up" if side_idx == up_idx else "Down"
        min_edge = TREND_MIN_EDGE + (0.04 if source == "binance" else 0.0)
        move_pct = (p_now / p_open - 1) * 100
        # Harga ask asli dari order book (harga di data market bisa sudah usang)
        bk = await asyncio.to_thread(get_book_prices, token)
        ask_real = bk["ask"] if bk else None
        edge = p_side - (ask_real if ask_real is not None else listed)

        row = {"utc": now.strftime("%Y-%m-%d %H:%M:%S"), "asset": sym, "tipe": "updown",
               "market_id": m.get("id"), "question": q[:80], "source": source,
               "minutes_left": round(minutes_left, 1), "open": p_open, "now": p_now,
               "move_pct": round(move_pct, 4), "sigma_min": round(sigma, 6),
               "score": round(score, 3), "p_up": round(p_up, 3), "side": side_name,
               "listed": listed, "edge": round(edge, 3)}

        base = dict(skip, p_side=p_side, min_edge=min_edge)
        row["ask"] = round(ask_real, 3) if ask_real is not None else ""
        row["htf"] = round(htf, 3) if htf is not None else ""
        row["data"] = data_txt
        if ask_real is None:
            _trend_log(dict(row, decision="skip_nobook"))
            return base
        if not (MIN_ODDS <= ask_real <= MAX_ODDS):
            _trend_log(dict(row, decision="skip_odds"))
            return base
        if edge < min_edge - 0.02:          # jauh di bawah ambang: tidak perlu Groq
            _trend_log(dict(row, decision="skip_edge"))
            return base

        if htf is None:
            htf_rel = ""
        elif abs(htf) < 0.15:
            htf_rel = " (netral terhadap usulan)"
        elif _sgn(htf) == (1 if side_name == "Up" else -1):
            htf_rel = " (searah dengan usulan)"
        else:
            htf_rel = " (bertentangan dengan usulan)"
        rsi_txt  = f"{info['rsi']:.0f}" if info["rsi"] is not None else "-"
        adx_txt  = f"{info['adx']:.0f}" if info["adx"] is not None else "-"
        prompt = f"""Kamu validator keputusan trading. Bot sudah menghitung peluang dari data harga langsung.

MARKET: {q}
Aset: {sym} | Sumber harga: {source}
Harga buka window: {p_open:,.4f} | Harga sekarang: {p_now:,.4f} ({move_pct:+.3f}%)
Sisa waktu: {minutes_left:.1f} menit dari {dur} menit | Volatilitas 1m: {sigma*100:.4f}%
Peluang NAIK (model): {p_up:.0%}
Usulan: beli {side_name} @ {ask_real:.2f} (selisih peluang {edge:+.0%})
Indikator: tren EMA (1m/5m/15m) {info['ema']:+.2f} | MACD 5m {info['macd']:+d} | ADX 5m {adx_txt} | RSI14 1m {rsi_txt} | taker beli {info['taker']:.0%} | order book {info['imb']:+.0f}%
Tren besar: {htf_txt}{htf_rel}

Setujui hanya jika data konsisten mendukung usulan. Tolak jika sinyal saling bertentangan, tren besar bertentangan dengan usulan, jarak ke harga buka terlalu tipis, atau waktu terlalu mepet.
Balas HANYA satu baris JSON: {{"approve":true,"confidence":70,"reason":"maks 8 kata"}}"""

        await asyncio.sleep(MARKET_DELAY_DETIK)
        async with httpx.AsyncClient(timeout=30) as c:
            r = await _groq_post(c, _groq_key(m.get('kategori')), {
                "model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1, "max_tokens": 200})
            r.raise_for_status()
            raw = r.json()["choices"][0]["message"]["content"].strip()
        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        jm  = re.search(r"\{.*?\}", raw, re.DOTALL)
        if not jm:
            _trend_log(dict(row, decision="groq_no_json"))
            return base
        res     = json.loads(jm.group())
        approve = str(res.get("approve")).lower() in ("true", "1", "yes")
        conf    = int(res.get("confidence", 0) or 0)
        reason  = str(res.get("reason", ""))[:60]
        ok      = approve and conf >= MIN_CONFIDENCE
        _trend_log(dict(row, groq="approve" if approve else "reject", conf=conf,
                        decision="buy" if ok else "skip_groq"))
        if not ok:
            return base
        return {"signal": "BUY_YES" if label == "YES" else "BUY_NO",
                "confidence": conf, "recommended_outcome": label,
                "recommended_token": token, "p_side": p_side, "min_edge": min_edge,
                "reasoning": (f"{sym[:3]} {source}: {move_pct:+.3f}% dari buka, sisa {minutes_left:.0f}m, "
                              f"P={p_side:.0%}, edge {edge:+.0%}. {reason}")}
    except Exception as e:
        if "429" in str(e):
            logger.error("❌ Groq 429 (batas permintaan)")
        return {"signal": "SKIP", "confidence": 0, "recommended_outcome": "SKIP",
                "recommended_token": None, "error": True, "limited": "429" in str(e)}


async def run_batch(cat: str, sel: str) -> int:
    """Satu batch: analisis market kategori `cat` satu per satu. Return jumlah market dianalisis."""
    demo  = is_demo()
    hours = CRYPTO_MAX_JAM if cat == "crypto" else BATCH_HOURS
    label = f"{CAT_NAMES[cat]} ≤ {hours} jam"
    raw   = await _fetch_markets_in_window(hours, category=cat)
    live, rest = [], []
    for p in (_parse_market(m) for m in raw):
        if not p or _recently_analyzed(p["id"]):
            continue
        kd = _trend_kind(p)
        if kd == "drop":
            continue
        if kd in ("trend", "level"):
            left = _trend_minutes_left(p) if kd == "trend" else _level_minutes_left(p)
            if left is None:      # belum mulai / sudah lewat / judul tak terbaca
                continue
            live.append((left, p))
        else:
            rest.append(p)
    live.sort(key=lambda t: t[0])
    batch = ([p for _, p in live] + rest)[:BATCH_MARKETS]
    if not batch:
        logger.info(f"💤 Tidak ada market — {label}")
        return 0
    logger.info(f"✅ {len(batch)} market ({label})")

    analyzed       = 0
    limited_streak = 0
    for m in batch:
        m["kategori"] = cat
        if already_held(m["id"]):
            _mark_analyzed(m["id"])
            continue
        if cat in ("sport", "esport") and team_already_held(m["question"]):
            _mark_analyzed(m["id"])
            continue
        kind = _trend_kind(m)
        if kind == "drop":       # Up/Down selain kripto: tidak bisa dianalisis, dibuang
            continue
        rec = (lambda a, st, _m=m: _trend_order_log(_m, a, st)) if kind in ("trend", "level") \
            else (lambda a, st: None)
        if kind in ("trend", "level"):
            _a = _trend_asset(m["question"])
            if _a and _trend_asset_busy(_a[0]):   # satu posisi trend per aset sekaligus
                continue
        if not can_open_new_position():
            break
        if not await _housekeeping():
            return analyzed
        st = load_state()
        if not st.get("active") or st.get("category") != sel:
            return analyzed

        if kind == "trend":
            analysis = await analyze_trend(m)
        elif kind == "level":
            analysis = await analyze_level(m)
        else:
            if not await _price_gate(m):     # cek harga dulu, baru tanya Groq
                continue
            await asyncio.sleep(MARKET_DELAY_DETIK)
            analysis = await analyze_market(m)
        analyzed += 1
        if analysis.get("limited"):
            limited_streak += 1
            if limited_streak >= 3:
                if _time.time() - _LIM_NOTICE.get(cat, 0) > 1800:
                    _LIM_NOTICE[cat] = _time.time()
                    await tg_send(f"⚠️ Kunci Groq untuk {CAT_NAMES[cat]} kena batas. Sisa batch dilewati.")
                return analyzed
            continue
        limited_streak = 0
        if kind not in ("trend", "level") and not analysis.get("error"):
            _mark_analyzed(m["id"])
        sig  = analysis.get("signal", "SKIP")
        conf = int(analysis.get("confidence", 0) or 0)
        if sig == "SKIP" or conf < MIN_CONFIDENCE:
            continue
        token = analysis.get("recommended_token")
        if not token:
            continue

        ask = get_best_ask(token)
        if ask is None:
            logger.info("⏭️ Skip — gagal ambil harga ask")
            rec("", "tidak: ask kosong")
            continue
        if not (MIN_ODDS <= ask <= MAX_ODDS):
            logger.info(f"⏭️ Skip — harga aktual {ask:.2f} di luar range {MIN_ODDS}-{MAX_ODDS}")
            rec(ask, "tidak: odds")
            continue

        if analysis.get("p_side") is not None and \
                analysis["p_side"] - ask < analysis.get("min_edge", TREND_MIN_EDGE):
            rec(ask, "tidak: edge habis")   # harga ask aktual sudah menghabiskan selisih peluang
            continue

        is_crypto = cat == "crypto" or kind in ("trend", "level")
        amount = min(get_bet_amount(conf), MAX_BET_CRYPTO if is_crypto else MAX_BET_LAIN)
        book = get_book_prices(token, amount)
        if not book or book["worst"] is None:
            logger.info("⏭️ Skip — likuiditas order book kurang")
            rec(ask, "tidak: likuiditas")
            continue
        if book["worst"] > MAX_ODDS:
            logger.info(f"⏭️ Skip — estimasi isi {book['worst']:.2f} di atas {MAX_ODDS}")
            rec(ask, "tidak: isi mahal")
            continue

        if demo:
            bal = load_virtual_balance()
            if bal < amount:
                await tg_send(f"⚠️ Saldo DEMO habis (${bal:.2f}). Reset via tombol.")
                rec(ask, "tidak: saldo")
                return analyzed
        else:
            bal = get_usdc_balance()
            if bal < amount:
                await tg_send(f"⚠️ pUSD tidak cukup: ${bal:.2f} (butuh ${amount:.2f})")
                rec(ask, "tidak: saldo")
                return analyzed

        res = buy_outcome(token, amount)
        if res.get("success"):
            fill = _fill_price(res, book["avg"])
            if demo:
                save_virtual_balance(load_virtual_balance() - amount)
            record_buy(m, analysis["recommended_outcome"], token, amount, fill)
            rec(ask, "ya")
            tx_link = _polygonscan_link(res.get("tx_hash", "")) if not demo else ""
            await tg_send_photo(
                f"🛒 <b>BELI {'DEMO' if demo else 'REAL'}</b> [{label}]\n"
                f"📌 {m['question'][:90]}\n"
                f"🎯 {analysis['recommended_outcome']} @ {fill:.2f} — ${amount:.2f}\n"
                f"📊 Confidence: {conf}%\n"
                f"🧠 {analysis.get('reasoning', '-')}{tx_link}"
            )
        elif "spread" in str(res.get("error", "")).lower():
            rec(ask, "tidak: spread")      # sudah dicatat sebagai skip oleh buy_outcome
        else:
            logger.error("❌ Gagal beli")
            rec(ask, "tidak: gagal")
        await asyncio.sleep(2)
    return analyzed


# ═══════════════════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════════════════

async def main():
    global _ROTATION_NO
    if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN.startswith("ISI_"):
        raise RuntimeError("TELEGRAM_BOT_TOKEN belum diisi")
    if not (GROQ_API_KEY or any(GROQ_KEYS_BY_GROUP.values())):
        raise RuntimeError("Kunci Groq belum diisi (GROQ_API_KEY atau GROQ_KEY_*)")

    state = load_state()
    state["active"] = False
    state["mode"]   = None
    if state.get("category") == "bitcoin":     # nama lama kategori
        state["category"] = "crypto"
    save_state(state)
    logger.info("🔄 State direset — pilih mode dulu")

    asyncio.create_task(telegram_poll_loop())
    if TREND_BINANCE:
        asyncio.create_task(chainlink_listener())

    await tg_send_photo(
        "🤖 <b>BOT POLYMARKET</b>\n\nPilih mode dana:",
        kb_mode_select()
    )

    while True:
        try:
            state = load_state()
            sel   = state.get("category")
            order = CAT_ROTATION.get(sel) or ([sel] if sel in CAT_NAMES else None)
            if not state.get("active") or not order:
                await asyncio.sleep(3)
                continue

            for cat in order:
                st = load_state()
                if not st.get("active") or st.get("category") != sel:
                    break
                if not can_open_new_position():
                    await _sleep_active(60, sel)
                    continue
                n = await run_batch(cat, sel)
                if n == 0:
                    await _sleep_active(20, sel)

            _ROTATION_NO += 1
            if len(order) == 1:
                await _sleep_active(SINGLE_REST_MENIT * 60, sel)
        except Exception as e:
            logger.exception("❌ Batch error")
            await tg_send(f"⚠️ Bot error: {e}")
            await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(main())
