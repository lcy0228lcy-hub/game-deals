"""하루 한 번 가격을 모아 site/data.json 을 만듭니다. (표준 라이브러리만 사용)"""
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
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


def steam_top_sellers():
    """Steam 한국 판매 순위 (상점 검색 화면, 비공식). (appid, 이름) 목록."""
    found = {}
    for start in (0, 100, 200):
        query = urllib.parse.urlencode({
            "filter": "topsellers", "category1": 998, "cc": "kr", "l": "koreana",
            "start": start, "count": 100, "infinite": 1})
        page = request(f"https://store.steampowered.com/search/results/?{query}")
        for row in re.findall(r"<a\s[^>]*data-ds-appid=.*?</a>", page["results_html"], re.S):
            appid = re.search(r'data-ds-appid="(\d+)"', row)  # 묶음 상품은 제외
            title = re.search(r'<span class="title">(.*?)</span>', row, re.S)
            if appid and title:
                found.setdefault(int(appid.group(1)), html.unescape(title.group(1)).strip())
    if not found:
        raise RuntimeError("Steam 판매 순위를 읽지 못했습니다")
    return list(found.items())


def pc_games(key):
    ranked = steam_top_sellers()
    steam = steam_prices([appid for appid, _ in ranked])
    ranked = [(appid, title) for appid, title in ranked if appid in steam][:LIMIT]  # 무료 게임 제외

    ids, prices = {}, {}
    if key:
        try:
            ids = itad("/lookup/id/shop/61/v1", key, [f"app/{appid}" for appid, _ in ranked])
            wanted = [i for i in ids.values() if i]
            prices = {p["id"]: p for p in itad("/games/prices/v3", key, wanted, country=COUNTRY)}
        except RuntimeError as e:  # 다른 상점을 못 읽어도 Steam 가격은 보여줌
            print("ITAD 건너뜀:", e, file=sys.stderr)

    games = []
    for appid, title in ranked:
        info = prices.get(ids.get(f"app/{appid}"), {})
        offers = [{
            "shop": d["shop"]["name"],
            "price": d["price"]["amount"],
            "regular": d["regular"]["amount"],
            "currency": d["price"]["currency"],
            "cut": d["cut"],
            "url": d["url"],
        } for d in info.get("deals", []) if d["shop"]["name"] != "Steam"]
        low = (info.get("historyLow") or {}).get("all")
        games.append({"id": f"steam-{appid}", "title": title, "platform": "PC",
                      "offers": offers + [steam[appid]], "low": low})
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
    old = [g for g in old if g["platform"] == "PC"]
    key = os.environ.get("ITAD_API_KEY")
    if not key:
        print("ITAD_API_KEY 가 없어 Steam 가격만 수집합니다", file=sys.stderr)
    games = pc_games(key)  # 실패하면 여기서 멈추고 어제 페이지가 유지됨
    if not games:
        sys.exit("수집된 게임이 없습니다")

    now = datetime.now(timezone(timedelta(hours=9)))
    OUT.write_text(json.dumps({"updated": now.strftime("%Y-%m-%d %H:%M"),
                               "games": games},
                              ensure_ascii=False), encoding="utf-8")
    print(f"{len(games)}개 게임 저장")

    webhook = os.environ.get("DISCORD_WEBHOOK")
    if webhook:
        notify(old, games, webhook)


if __name__ == "__main__":
    main()
