"""하루 한 번 가격을 모아 site/data.json 을 만듭니다. (표준 라이브러리만 사용)"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "site" / "data.json"
ITAD = "https://api.isthereanydeal.com"
COUNTRY = "KR"
LIMIT = 100


def request(url, body=None, tries=3):
    data = None if body is None else json.dumps(body).encode()
    headers = {"User-Agent": "kr-game-deals/1.0", "Content-Type": "application/json"}
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as res:
                raw = res.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise RuntimeError(f"HTTP {e.code}: {url.split('?')[0]}") from None
            wait = int(e.headers.get("Retry-After") or 0) or 10 * (attempt + 1)
        except urllib.error.URLError:
            wait = 5 * (attempt + 1)
        time.sleep(wait)
    raise RuntimeError(f"요청 실패: {url.split('?')[0]}")


def itad(path, key, body=None, **params):
    return request(f"{ITAD}{path}?{urllib.parse.urlencode({'key': key, **params})}", body)


def chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def steam_prices(appids):
    """Steam 상점의 한국 원화 가격 (비공식 API)."""
    result = {}
    for group in chunks(appids, 50):
        query = urllib.parse.urlencode(
            {"appids": ",".join(map(str, group)), "cc": "kr", "filters": "price_overview"},
            safe=",")
        try:
            response = request(f"https://store.steampowered.com/api/appdetails?{query}") or {}
        except RuntimeError as e:
            print("Steam 가격 건너뜀:", e, file=sys.stderr)
            continue
        for appid, item in response.items():
            data = item.get("data") if item.get("success") else None
            price = data.get("price_overview") if isinstance(data, dict) else None
            if price and price.get("currency") == "KRW":
                result[int(appid)] = {
                    "shop": "Steam",
                    "price": price["final"] // 100,
                    "regular": price["initial"] // 100,
                    "currency": "KRW",
                    "cut": price["discount_percent"],
                    "url": f"https://store.steampowered.com/app/{appid}/",
                }
    return result


def pc_games(key):
    popular = itad("/stats/most-popular/v1", key, limit=LIMIT)
    ids = [g["id"] for g in popular]
    prices = {p["id"]: p for p in itad("/games/prices/v3", key, ids, country=COUNTRY)}

    appids = {}
    for game_id in ids:
        try:
            appid = itad("/games/info/v2", key, id=game_id).get("appid")
            if appid:
                appids[game_id] = appid
        except RuntimeError as e:
            print("게임 정보 건너뜀:", e, file=sys.stderr)
    steam = steam_prices(list(appids.values()))

    games = []
    for g in popular:
        info = prices.get(g["id"], {})
        offers = [{
            "shop": d["shop"]["name"],
            "price": d["price"]["amount"],
            "regular": d["regular"]["amount"],
            "currency": d["price"]["currency"],
            "cut": d["cut"],
            "url": d["url"],
        } for d in info.get("deals", [])]
        official = steam.get(appids.get(g["id"]))
        if official:  # Steam 은 상점에서 직접 확인한 원화 가격을 우선
            offers = [o for o in offers if o["shop"] != "Steam"] + [official]
        low = (info.get("historyLow") or {}).get("all")
        games.append({"id": g["id"], "title": g["title"], "platform": "PC",
                      "offers": offers, "low": low})
    return games


def nintendo_games():
    wanted = json.loads((ROOT / "nintendo.json").read_text(encoding="utf-8"))
    by_id = {str(g["nsuid"]): g["title"] for g in wanted}
    games = []
    for group in chunks(list(by_id), 50):
        query = urllib.parse.urlencode(
            {"country": COUNTRY, "lang": "ko", "ids": ",".join(group)}, safe=",")
        response = request(f"https://api.ec.nintendo.com/v1/price?{query}")
        for p in response.get("prices", []):
            regular = p.get("regular_price")
            if not regular:
                continue
            sale = p.get("discount_price")
            now = int(float((sale or regular)["raw_value"]))
            full = int(float(regular["raw_value"]))
            nsuid = str(p["title_id"])
            games.append({
                "id": nsuid, "title": by_id[nsuid], "platform": "Switch", "low": None,
                "ends": sale.get("end_datetime") if sale else None,
                "offers": [{
                    "shop": "닌텐도 스토어", "price": now, "regular": full, "currency": "KRW",
                    "cut": round(100 * (full - now) / full) if full else 0,
                    "url": f"https://ec.nintendo.com/KR/ko/titles/{nsuid}",
                }],
            })
    return games


def best_krw(game):
    krw = [o for o in game["offers"] if o["currency"] == "KRW"]
    return min(krw, key=lambda o: o["price"]) if krw else None


def notify(old, new, webhook):
    """어제보다 최저가가 내려간 할인 게임을 디스코드로 알립니다."""
    before = {g["id"]: best_krw(g) for g in old}
    lines = []
    for g in new:
        now, prev = best_krw(g), before.get(g["id"])
        if now and prev and now["cut"] > 0 and now["price"] < prev["price"]:
            lines.append(f"**{g['title']}** ₩{now['price']:,.0f} (-{now['cut']}%, {now['shop']})\n<{now['url']}>")
    for group in chunks(lines, 8):
        request(webhook, {"content": "🎮 오늘의 가격 인하\n" + "\n".join(group),
                          "allowed_mentions": {"parse": []}})


def main():
    old = json.loads(OUT.read_text(encoding="utf-8"))["games"] if OUT.exists() else []
    games, errors = [], []

    key = os.environ.get("ITAD_API_KEY")
    sources = [("Switch", nintendo_games)]
    if key:
        sources.insert(0, ("PC", lambda: pc_games(key)))
    else:
        errors.append("PC: ITAD_API_KEY 가 없습니다")

    for platform, load in sources:
        try:
            games += load()
        except Exception as e:  # 한쪽이 실패해도 다른 쪽은 갱신
            errors.append(f"{platform}: {type(e).__name__}: {e}")
            games += [g for g in old if g["platform"] == platform]

    for message in errors:
        print(message, file=sys.stderr)
    if not games:
        sys.exit("수집된 게임이 없습니다")

    now = datetime.now(timezone(timedelta(hours=9)))
    OUT.write_text(json.dumps({"updated": now.strftime("%Y-%m-%d %H:%M"),
                               "stale": [m.split(":")[0] for m in errors], "games": games},
                              ensure_ascii=False), encoding="utf-8")
    print(f"{len(games)}개 게임 저장")

    webhook = os.environ.get("DISCORD_WEBHOOK")
    if webhook:
        notify(old, games, webhook)


if __name__ == "__main__":
    main()
