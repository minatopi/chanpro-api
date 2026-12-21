
import json
import re
import os
from datetime import datetime, timezone, timedelta

from playwright.sync_api import sync_playwright


# ============================================================
# 設定
# ============================================================

PROFILE_URL = (
    "https://chanpro.jp/"
    "00-program-profile/"
    "1724731678594x659718187856833700"
)

OUTPUT_FILE = "data.json"
YESTERDAY_FILE = "data-yesterday.json"
LOG_FILE = "logs.json"

WAIT_MS = 8000
LOG_DAYS = 30


# ============================================================
# 共通
# ============================================================

def now_iso():
    return datetime.now(timezone.utc).isoformat()


def empty_data():
    return {
        "last_updated": None,
        "count": 0,
        "posts": []
    }


def empty_logs():
    return {
        "last_updated": None,
        "count": 0,
        "logs": []
    }


def load_json(path, default):

    if not os.path.exists(path):
        return default.copy()

    try:
        with open(path, "r", encoding="utf-8") as f:

            content = f.read().strip()

            if not content:
                return default.copy()

            data = json.loads(content)

            if not isinstance(data, dict):
                return default.copy()

            return data

    except Exception as e:

        print(f"JSON読み込みエラー: {path}: {e}")

        return default.copy()


def save_json(path, data):

    temp_file = path + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp_file, path)


# ============================================================
# JSONファイル初期化
# ============================================================

def initialize_files():

    files = [
        (OUTPUT_FILE, empty_data()),
        (YESTERDAY_FILE, empty_data()),
        (LOG_FILE, empty_logs())
    ]

    for path, default in files:

        if not os.path.exists(path):

            save_json(path, default)

            print(f"新規作成: {path}")

        elif os.path.getsize(path) == 0:

            save_json(path, default)

            print(f"空ファイルを初期化: {path}")


# ============================================================
# 数字解析
# ============================================================

def parse_number(text):

    if text is None:
        return None

    text = str(text).replace(",", "").strip()

    if not re.fullmatch(r"\d+", text):
        return None

    try:
        return int(text)

    except ValueError:
        return None


# ============================================================
# カード解析
# ============================================================

def parse_card(card):

    try:
        text = card.inner_text()

    except Exception as e:

        print("カード取得失敗:", e)
        return None

    print()
    print("-" * 50)
    print("CARD TEXT")
    print("-" * 50)
    print(text)

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    if not lines:
        return None

    cleaned_lines = []

    for line in lines:

        if line == "ログイン":
            continue

        if re.fullmatch(r"Lv\.\s*\d+", line):
            continue

        if line == "みなと":
            continue

        cleaned_lines.append(line)

    if not cleaned_lines:
        return None

    title = cleaned_lines[0]

    numbers = []

    for line in cleaned_lines[1:]:

        number = parse_number(line)

        if number is not None:
            numbers.append(number)

    if len(numbers) >= 2:

        like = numbers[0]
        views = numbers[1]

    elif len(numbers) == 1:

        like = 0
        views = numbers[0]

    else:

        like = 0
        views = 0

    return {
        "title": title,
        "like": like,
        "views": views
    }


# ============================================================
# カードURL
# ============================================================

def get_card_url(card):

    try:

        links = card.locator("a")

        for i in range(links.count()):

            try:

                href = links.nth(i).get_attribute("href")

                if not href:
                    continue

                href = href.strip()

                if href.startswith("/"):
                    href = "https://chanpro.jp" + href

                if href.startswith(("https://", "http://")):
                    return href

            except Exception:
                continue

    except Exception as e:

        print("URL取得エラー:", e)

    return None


# ============================================================
# プロフィール取得
# ============================================================

def scrape_profile(profile_url):

    results = []

    with sync_playwright() as p:

        print("Playwright起動")

        browser = p.chromium.launch(
            headless=True
        )

        try:

            page = browser.new_page(
                viewport={
                    "width": 1280,
                    "height": 2000
                },
                user_agent=(
                    "Mozilla/5.0 "
                    "(Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 "
                    "(KHTML, like Gecko) "
                    "Chrome/120.0.0.0 "
                    "Safari/537.36"
                )
            )

            print("プロフィールページ:", profile_url)

            page.goto(
                profile_url,
                wait_until="domcontentloaded",
                timeout=60000
            )

            print(f"{WAIT_MS / 1000:.1f}秒待機...")

            page.wait_for_timeout(WAIT_MS)

            container = page.locator(
                "div.bubble-element.Group.baTcwaH1"
            ).first

            container.wait_for(
                state="visible",
                timeout=30000
            )

            print("作品一覧コンテナ取得成功")

            cards = container.locator(
                "div.clickable-element"
            )

            card_count = cards.count()

            print("作品カード数:", card_count)

            for index in range(card_count):

                print(f"\nCARD {index + 1} / {card_count}")

                try:

                    card = cards.nth(index)

                    parsed = parse_card(card)

                    if not parsed:
                        continue

                    url = get_card_url(card)

                    parsed["url"] = url

                    parsed["key"] = (
                        url if url else parsed["title"]
                    )

                    results.append(parsed)

                    print("取得:", parsed)

                except Exception as e:

                    print("カード処理失敗:", e)

            # カードが存在するのに全件解析失敗した場合は中断
            if card_count > 0 and not results:

                raise RuntimeError(
                    "作品カードは存在しますが、全件の解析に失敗しました。"
                )

        finally:

            browser.close()

    return results


# ============================================================
# 作品識別
# ============================================================

def create_post_map(posts):

    return {
        post.get("key") or post.get("title"): post
        for post in posts
    }


# ============================================================
# 昨日データ更新
# ============================================================

def update_yesterday(old_data, today_data):

    yesterday = load_json(
        YESTERDAY_FILE,
        empty_data()
    )

    yesterday_posts = yesterday.get("posts", [])

    # 昨日のJSONが空なら今日のデータを入れる
    if not yesterday_posts:

        print("昨日データが空です。今日の情報を保存します。")

        save_json(
            YESTERDAY_FILE,
            today_data
        )

        return

    # 通常は前回のdata.jsonを保存
    save_json(
        YESTERDAY_FILE,
        old_data
    )

    print("前回データを昨日データとして保存しました。")


# ============================================================
# ログ記録
# ============================================================

def update_logs(old_posts, new_posts, has_baseline=True):

    logs_data = load_json(
        LOG_FILE,
        empty_logs()
    )

    logs = logs_data.get("logs", [])

    if not isinstance(logs, list):
        logs = []

    now = datetime.now(timezone.utc)

    old_map = create_post_map(old_posts)
    new_map = create_post_map(new_posts)

    new_logs = []

    # --------------------------------------------------------
    # 初回実行
    # --------------------------------------------------------

    if not has_baseline:

        print("比較元データがありません。初回登録として記録を開始します。")

    else:

        # ----------------------------------------------------
        # 新規作品・更新作品
        # ----------------------------------------------------

        for key, post in new_map.items():

            old = old_map.get(key)

            # 新規作品
            if old is None:

                log = {
                    "timestamp": now.isoformat(),
                    "event": "created",
                    "key": key,
                    "title": post.get("title"),
                    "url": post.get("url"),
                    "changes": []
                }

                new_logs.append(log)

                print("新規作品:", post.get("title"))

                continue

            # ------------------------------------------------
            # いいね・閲覧数の変化
            # ------------------------------------------------

            old_like = old.get("like", 0)
            old_views = old.get("views", 0)

            new_like = post.get("like", 0)
            new_views = post.get("views", 0)

            changes = []

            like_diff = new_like - old_like
            views_diff = new_views - old_views

            if like_diff != 0:

                changes.append({
                    "type": "like",
                    "before": old_like,
                    "after": new_like,
                    "change": like_diff
                })

            if views_diff != 0:

                changes.append({
                    "type": "views",
                    "before": old_views,
                    "after": new_views,
                    "change": views_diff
                })

            if changes:

                log = {
                    "timestamp": now.isoformat(),
                    "event": "updated",
                    "key": key,
                    "title": post.get("title"),
                    "url": post.get("url"),
                    "changes": changes
                }

                new_logs.append(log)

                print(
                    f"更新: {post.get('title')} "
                    f"いいね={like_diff:+} "
                    f"閲覧={views_diff:+}"
                )

        # ----------------------------------------------------
        # 削除作品
        # ----------------------------------------------------

        for key, post in old_map.items():

            if key in new_map:
                continue

            log = {
                "timestamp": now.isoformat(),
                "event": "deleted",
                "key": key,
                "title": post.get("title"),
                "url": post.get("url"),
                "changes": []
            }

            new_logs.append(log)

            print("削除作品:", post.get("title"))

    # --------------------------------------------------------
    # ログ追加
    # --------------------------------------------------------

    logs.extend(new_logs)

    # --------------------------------------------------------
    # 過去30日間だけ残す
    # --------------------------------------------------------

    cutoff = now - timedelta(days=LOG_DAYS)

    filtered_logs = []

    for log in logs:

        try:

            timestamp = datetime.fromisoformat(
                log["timestamp"].replace("Z", "+00:00")
            )

            if timestamp >= cutoff:
                filtered_logs.append(log)

        except Exception:
            continue

    # 新しい順
    filtered_logs.sort(
        key=lambda x: x["timestamp"],
        reverse=True
    )

    result = {
        "last_updated": now.isoformat(),
        "count": len(filtered_logs),
        "logs": filtered_logs
    }

    save_json(
        LOG_FILE,
        result
    )

    print()
    print("ログ保存完了")
    print("今回追加:", len(new_logs))
    print("合計:", len(filtered_logs))

    return result


# ============================================================
# 最新データ保存
# ============================================================

def save_latest(posts):

    data = {
        "last_updated": now_iso(),
        "count": len(posts),
        "posts": posts
    }

    save_json(
        OUTPUT_FILE,
        data
    )

    return data


# ============================================================
# メイン
# ============================================================

def main():

    print("=" * 70)
    print("ChanPro プロフィール作品スクレイピング")
    print("=" * 70)

    started_at = now_iso()

    print("開始:", started_at)

    # --------------------------------------------------------
    # 1. ファイル初期化
    # --------------------------------------------------------

    initialize_files()

    # --------------------------------------------------------
    # 2. 前回データ読み込み
    # --------------------------------------------------------

    old_data = load_json(
        OUTPUT_FILE,
        empty_data()
    )

    old_posts = old_data.get("posts", [])

    has_baseline = bool(old_posts)

    print("前回作品数:", len(old_posts))

    # --------------------------------------------------------
    # 3. スクレイピング
    # --------------------------------------------------------

    posts = scrape_profile(
        PROFILE_URL
    )

    # --------------------------------------------------------
    # 4. 今日のデータ作成
    # --------------------------------------------------------

    today_data = {
        "last_updated": now_iso(),
        "count": len(posts),
        "posts": posts
    }

    # --------------------------------------------------------
    # 5. 昨日データ更新
    # --------------------------------------------------------

    update_yesterday(
        old_data,
        today_data
    )

    # --------------------------------------------------------
    # 6. ログ更新
    # --------------------------------------------------------

    update_logs(
        old_posts,
        posts,
        has_baseline=has_baseline
    )

    # --------------------------------------------------------
    # 7. 最新データ保存
    # --------------------------------------------------------

    data = save_latest(posts)

    # --------------------------------------------------------
    # 8. 結果表示
    # --------------------------------------------------------

    print()
    print("=" * 70)
    print("スクレイピング完了")
    print("=" * 70)

    print("SCRAPED COUNT:", data["count"])
    print("UPDATED:", data["last_updated"])

    print()
    print("取得作品:")

    for index, post in enumerate(posts, start=1):

        print(
            f"{index}. {post['title']} "
            f"/ いいね={post['like']} "
            f"/ 閲覧={post['views']}"
        )

    print()
    print("保存ファイル:")
    print("- data.json")
    print("- data-yesterday.json")
    print("- logs.json")

    print("=" * 70)


# ============================================================
# 実行
# ============================================================

if __name__ == "__main__":
    main()
