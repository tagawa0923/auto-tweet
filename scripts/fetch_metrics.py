"""X（@packingsim_info）の直近投稿の指標を取得してJSONに保存する。

運用:
  - .github/workflows/x-metrics.yml が週1回（月曜09:30 JSTごろ）実行する。
  - 認証は投稿と同じOAuth 2.0リフレッシュトークン方式を流用する
    （scripts/auto_post.py の refresh_x_oauth2_token。GitHub Secrets:
    X_CLIENT_ID / X_CLIENT_SECRET / X_REFRESH_TOKEN）。
  - 取得経路は GET /2/users/me → GET /2/users/{id}/tweets
    （tweet.fields=public_metrics）。自分の投稿をこの経路で読むと
    Owned Reads（1件$0.001）が適用される。投稿IDでの単体lookupは
    通常の読み取り料金（1件$0.005）になるため使わない。
  - 結果は analytics/metrics-<日付>.json と analytics/latest.json に保存し、
    ワークフローがcommit/pushする。週ごとのスナップショットを残すので、
    前週との差分（表示回数の伸び等）はファイル比較で分かる。

必要なOAuthスコープ:
  tweet.read / users.read（＋投稿用の tweet.write / offline.access）。
  スコープが不足していると403になる。その場合は再認可が必要
  （手順は docs/metrics-workflow-setup.md）。
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auto_post import TOKEN_FILE, refresh_x_oauth2_token  # noqa: E402
import requests  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ANALYTICS_DIR = ROOT / "analytics"
JST = timezone(timedelta(hours=9))
API_BASE = "https://api.x.com/2"
# 直近何日分の投稿を対象にするか（週次チェックで前週分も見られるよう28日）
LOOKBACK_DAYS = int(os.environ.get("METRICS_LOOKBACK_DAYS", "28"))
# 1回の実行で取得する投稿数の上限（課金は返ってきた投稿1件ごと）
MAX_POSTS = int(os.environ.get("METRICS_MAX_POSTS", "50"))


class XApiError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"X API error ({status}): {body}")
        self.status = status
        self.body = body


def api_get(access_token: str, path: str, params: dict) -> dict:
    res = requests.get(
        f"{API_BASE}{path}",
        headers={"Authorization": f"Bearer {access_token}"},
        params=params,
        timeout=30,
    )
    if res.status_code != 200:
        raise XApiError(res.status_code, res.text)
    return res.json()


def fetch_metrics(access_token: str) -> dict:
    me = api_get(
        access_token,
        "/users/me",
        {"user.fields": "public_metrics,username"},
    )["data"]

    start_time = (
        datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    posts = []
    pagination_token = None
    while len(posts) < MAX_POSTS:
        params = {
            "max_results": min(100, MAX_POSTS - len(posts)),
            "exclude": "retweets,replies",
            "start_time": start_time,
            "tweet.fields": "created_at,public_metrics",
        }
        if pagination_token:
            params["pagination_token"] = pagination_token
        page = api_get(access_token, f"/users/{me['id']}/tweets", params)
        for tweet in page.get("data", []):
            metrics = tweet.get("public_metrics", {})
            posts.append(
                {
                    "tweet_id": tweet["id"],
                    "url": f"https://x.com/{me['username']}/status/{tweet['id']}",
                    "created_at": tweet.get("created_at"),
                    "text": tweet.get("text"),
                    "metrics": {
                        "impressions": metrics.get("impression_count"),
                        "likes": metrics.get("like_count"),
                        "reposts": metrics.get("retweet_count"),
                        "replies": metrics.get("reply_count"),
                        "quotes": metrics.get("quote_count"),
                        "bookmarks": metrics.get("bookmark_count"),
                    },
                }
            )
        pagination_token = page.get("meta", {}).get("next_token")
        if not pagination_token:
            break

    return {
        "fetched_at": datetime.now(JST).isoformat(),
        "account": {
            "id": me["id"],
            "username": me["username"],
            "followers": me.get("public_metrics", {}).get("followers_count"),
            "following": me.get("public_metrics", {}).get("following_count"),
            "tweet_count": me.get("public_metrics", {}).get("tweet_count"),
        },
        "lookback_days": LOOKBACK_DAYS,
        "posts": posts,
    }


def main() -> int:
    client_id = os.environ.get("X_CLIENT_ID")
    client_secret = os.environ.get("X_CLIENT_SECRET")
    refresh_token = os.environ.get("X_REFRESH_TOKEN")
    if not all([client_id, refresh_token]):
        print("Error: X_CLIENT_ID, X_REFRESH_TOKEN のいずれかが未設定です。", file=sys.stderr)
        return 1

    # OAuth 2.0 トークンを更新し、次回用リフレッシュトークンを即座に保存
    # （ワークフローの後続ステップがGitHub Secretsへ書き戻す）
    access_token, new_refresh_token = refresh_x_oauth2_token(
        client_id, client_secret, refresh_token
    )
    with open(ROOT / TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(new_refresh_token)
    print("OAuth 2.0 トークンの更新に成功しました。")

    try:
        result = fetch_metrics(access_token)
    except XApiError as e:
        print(f"Error: 指標取得に失敗しました: {e}", file=sys.stderr)
        if e.status in (401, 403):
            print(
                "認証またはスコープ不足の可能性があります。"
                "この取得には tweet.read / users.read スコープが必要です。"
                "不足している場合は再認可して X_REFRESH_TOKEN を更新してください"
                "（手順: docs/metrics-workflow-setup.md）。",
                file=sys.stderr,
            )
        return 1

    ANALYTICS_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(JST).strftime("%Y-%m-%d")
    payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    (ANALYTICS_DIR / f"metrics-{today}.json").write_text(payload, encoding="utf-8")
    (ANALYTICS_DIR / "latest.json").write_text(payload, encoding="utf-8")

    account = result["account"]
    print(
        f"取得完了: @{account['username']} フォロワー{account['followers']}人、"
        f"直近{LOOKBACK_DAYS}日の投稿{len(result['posts'])}件"
        f"（analytics/metrics-{today}.json）"
    )
    for post in result["posts"]:
        m = post["metrics"]
        print(
            f"- {post['created_at']} 表示{m['impressions']} "
            f"いいね{m['likes']} リポスト{m['reposts']} 返信{m['replies']} "
            f"{post['url']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
