
import asyncio
import httpx
import json
import re
import getpass
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone, timedelta

GAMMA = "https://gamma-api.polymarket.com/markets"
GROQ = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "qwen/qwen3.8-27b"

MIN_ODDS = 0.40
MAX_ODDS = 0.60
MIN_CONFIDENCE = 65
MAX_ANALYZE = 100
MAX_HOURS = 20


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def get_category(m):
    category = m.get("category")

    if category and str(category).strip():
        return str(category).strip().upper()

    events = m.get("events", [])

    if isinstance(events, list):
        for event in events:
            if isinstance(event, dict):
                cat = event.get("category")
                if cat:
                    return str(cat).strip().upper()

                tags = event.get("tags", [])
                if isinstance(tags, list):
                    for tag in tags:
                        if isinstance(tag, dict):
                            label = tag.get("label") or tag.get("name")
                            if label:
                                return str(label).strip().upper()

    return "OTHER / UNCATEGORIZED"


async def fetch_markets(client):
    now = datetime.now(timezone.utc)
    end = now + timedelta(hours=MAX_HOURS)

    params = {
        "active": "true",
        "closed": "false",
        "end_date_min": iso(now),
        "end_date_max": iso(end),
        "limit": 100,
        "offset": 0,
        "_sort": "volume24hr",
        "_order": "desc"
    }

    found = {}

    print("\n🔎 MENCARI SEMUA KATEGORI...")
    print("⏰ Waktu market: 0–20 jam")

    for page in range(5):
        params["offset"] = page * 100

        try:
            r = await client.get(GAMMA, params=params)
            r.raise_for_status()
            data = r.json()

            if not data:
                break

            for m in data:
                mid = str(m.get("id", ""))
                if mid:
                    found[mid] = m

            print(f"📥 Halaman {page+1}: {len(data)} market")

            if len(data) < 100:
                break

        except Exception as e:
            print("❌ Gamma error:", e)
            break

    return list(found.values())


def parse_market(m):
    try:
        prices = m.get("outcomePrices", [])
        tokens = m.get("clobTokenIds", [])

        if isinstance(prices, str):
            prices = json.loads(prices)

        if isinstance(tokens, str):
            tokens = json.loads(tokens)

        if len(prices) != 2 or len(tokens) < 2:
            return None

        yes = float(prices[0])
        no = float(prices[1])

        if not MIN_ODDS <= yes <= MAX_ODDS:
            return None

        end = m.get("endDate")
        if not end:
            return None

        end_dt = datetime.fromisoformat(
            end.replace("Z", "+00:00")
        )

        hours = (
            end_dt - datetime.now(timezone.utc)
        ).total_seconds() / 3600

        if not 0 <= hours <= MAX_HOURS:
            return None

        return {
            "id": str(m.get("id")),
            "question": m.get("question", ""),
            "category": get_category(m),
            "yes": yes,
            "no": no,
            "volume": float(m.get("volume24hr", 0) or 0),
            "hours": hours
        }

    except Exception:
        return None


async def get_news(client, question):
    try:
        r = await client.get(
            "https://news.google.com/rss/search",
            params={
                "q": question[:100],
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en"
            },
            timeout=15
        )
        r.raise_for_status()

        root = ET.fromstring(r.text)
        items = root.findall(".//item")[:4]

        return "\n".join(
            "- " + (x.findtext("title") or "")
            for x in items
        ) or "Tidak ada berita"

    except Exception:
        return "Berita tidak tersedia"


async def analyze(client, key, market):
    news = await get_news(client, market["question"])

    prompt = f"""
Kamu adalah analis profesional prediction market Polymarket.

Analisis semua jenis kategori:
olahraga, esports, crypto, bitcoin, politik,
ekonomi, keuangan, cuaca, teknologi, bisnis,
hiburan, dan kategori lainnya.

Jangan hanya menggunakan analisis olahraga.

MARKET:
{market['question']}

KATEGORI:
{market['category']}

WAKTU TERSISA:
{market['hours']:.2f} jam

HARGA YES:
{market['yes']}

HARGA NO:
{market['no']}

VOLUME 24 JAM:
{market['volume']}

BERITA:
{news}

ATURAN:
1. Pahami pertanyaan dan aturan resolusi market.
2. Analisis sesuai kategori market.
3. Pertimbangkan data, berita, waktu, dan konteks.
4. Jangan otomatis memilih YES atau NO.
5. Jangan mengikuti harga pasar secara membabi buta.
6. Jangan mengarang data atau berita.
7. Confidence harus mencerminkan kualitas bukti.
8. Jika informasi kurang, pilih SKIP.
9. Bedakan peluang kejadian dengan keyakinan analisis.

Balas hanya JSON valid:
{{"signal":"BUY_YES",
"confidence":75,
"recommended_outcome":"YES",
"reasoning":"alasan singkat"}}

Signal: BUY_YES, BUY_NO, atau SKIP.
"""

    try:
        r = await client.post(
            GROQ,
            headers={
                "Authorization": "Bearer " + key
            },
            json={
                "model": MODEL,
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.1,
                "max_tokens": 250
            },
            timeout=45
        )

        r.raise_for_status()

        raw = r.json()["choices"][0]["message"]["content"]

        raw = re.sub(
            r"<think>.*?</think>",
            "",
            raw,
            flags=re.DOTALL
        ).strip()

        match = re.search(r"\{.*\}", raw, re.DOTALL)

        if not match:
            return None

        result = json.loads(match.group())

        confidence = int(result.get("confidence", 0))
        outcome = result.get("recommended_outcome", "SKIP")
        signal = result.get("signal", "SKIP")

        if (
            outcome not in ("YES", "NO")
            or signal not in ("BUY_YES", "BUY_NO")
            or confidence < MIN_CONFIDENCE
        ):
            return None

        return {
            "outcome": outcome,
            "confidence": confidence,
            "reasoning": result.get("reasoning", "-")
        }

    except Exception as e:
        print("⚠️ Groq error:", str(e)[:150])
        return None


async def main():
    key = getpass.getpass("Masukkan Groq API Key: ").strip()

    if not key:
        print("API KEY KOSONG!")
        return

    async with httpx.AsyncClient(
        timeout=30,
        follow_redirects=True
    ) as client:

        raw = await fetch_markets(client)

        parsed = [
            p for p in (parse_market(m) for m in raw)
            if p
        ]

        parsed.sort(
            key=lambda x: x["volume"],
            reverse=True
        )

        print("\n========== HASIL FILTER ==========")
        print("Total market:", len(raw))
        print("Lolos filter:", len(parsed))

        candidates = parsed[:MAX_ANALYZE]

        print("Dianalisis Groq:", len(candidates))

        grouped = defaultdict(list)

        for i, market in enumerate(candidates, 1):
            print(
                f"\n[{i}/{len(candidates)}] "
                f"{market['question'][:100]}"
            )

            print("Kategori:", market["category"])
            print("⏳ Groq sedang menganalisis...")

            result = await analyze(client, key, market)

            grouped[market["category"]].append(
                (market, result)
            )

            if result:
                print(
                    "🎯", result["outcome"],
                    "| Confidence:",
                    str(result["confidence"]) + "%"
                )
            else:
                print("⏭️ SKIP / di bawah 65%")

            await asyncio.sleep(1)

        print("\n" + "=" * 50)
        print("       LANOX POLY GROQ SCANNER")
        print("=" * 50)

        total_recommendations = 0

        for category in sorted(grouped):
            print(f"\n===== {category} =====")

            items = grouped[category]

            recommendations = [
                (m, a) for m, a in items if a is not None
            ]

            recommendations.sort(
                key=lambda x: x[1]["confidence"],
                reverse=True
            )

            if not recommendations:
                print("Tidak ada rekomendasi >=65%")
                continue

            for i, (m, a) in enumerate(recommendations, 1):
                total_recommendations += 1

                print(f"\n{i}. {m['question']}")
                print("   Pilihan:", a["outcome"])
                print(
                    "   Confidence:",
                    str(a["confidence"]) + "%"
                )
                print("   YES:", round(m["yes"], 3))
                print("   NO:", round(m["no"], 3))
                print(
                    "   Sisa waktu:",
                    round(m["hours"], 2), "jam"
                )
                print("   Volume:", round(m["volume"], 2))
                print("   Alasan:", a["reasoning"])

        print("\n" + "=" * 50)
        print("TOTAL KATEGORI:", len(grouped))
        print("TOTAL MARKET:", len(raw))
        print("LOLOS FILTER:", len(parsed))
        print("DIANALISIS:", len(candidates))
        print("REKOMENDASI:", total_recommendations)
        print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
