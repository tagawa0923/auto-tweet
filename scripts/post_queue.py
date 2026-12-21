"""承認済み投稿キュー（posts/queue/*.txt）をXに投稿する。

運用:
  - Muse（または田川さん）が承認済み文面を posts/queue/<日時>.txt として
    mainにpushすると、.github/workflows/post-queue.yml が起動してこの
    スクリプトを実行する。
  - 投稿に成功したファイルだけ、結果を posts/posted/<同名>.json に記録して
    キューファイルを削除する（ワークフローがその変更をcommit/pushする）。
  - 投稿に失敗したファイルはキューに残るので、文面は失われない。
    ただし失敗したファイルより後ろのキューは処理されない（順序保証のため）。
    原因を直して再実行（workflow_dispatch または再push）すれば続きから投稿される。
  - 認証は既存のOAuth 2.0リフレッシュトークン方式を流用する
    （scripts/auto_post.py の refresh_x_oauth2_token）。
"""
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auto_post import TOKEN_FILE, refresh_x_oauth2_token  # noqa: E402
import tweepy  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUEUE_DIR = ROOT / "posts" / "queue"
POSTED_DIR = ROOT / "posts" / "posted"
JST = timezone(timedelta(hours=9))


def post_text(access_token: str, text: str) -> str:
    """Xに投稿してTweet IDを返す。失敗時は例外を送出する。"""
    client = tweepy.Client(bearer_token=access_token)
    res = client.create_tweet(text=text, user_auth=False)
    return str(res.data["id"])


def main() -> int:
    queue_files = sorted(QUEUE_DIR.glob("*.txt")) if QUEUE_DIR.exists() else []
    if not queue_files:
        print("キューに投稿ファイルがありません。何もしません。")
        return 0

    client_id = os.environ.get("X_CLIENT_ID")
    client_secret = os.environ.get("X_CLIENT_SECRET", "")
    refresh_token = os.environ.get("X_REFRESH_TOKEN")
    if not all([client_id, refresh_token]):
        print("Error: X_CLIENT_ID, X_REFRESH_TOKEN のいずれかが未設定です。", file=sys.stderr)
        return 1

    # 先に全ファイルの文面を検証する（空ファイルで途中停止しないため）
    texts = {}
    for path in queue_files:
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            print(f"Error: {path.name} が空です。キューに残したまま停止します。", file=sys.stderr)
            return 1
        texts[path] = text

    # OAuth 2.0 トークンを更新し、次回用リフレッシュトークンを即座に保存
    # （ワークフローの後続ステップがGitHub Secretsへ書き戻す）
    access_token, new_refresh_token = refresh_x_oauth2_token(
        client_id, client_secret, refresh_token
    )
    with open(ROOT / TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(new_refresh_token)
    print("OAuth 2.0 トークンの更新に成功しました。")

    POSTED_DIR.mkdir(parents=True, exist_ok=True)
    for path in queue_files:
        text = texts[path]
        print(f"=== 投稿: {path.name} ===")
        print(text)
        print("======================")
        try:
            tweet_id = post_text(access_token, text)
        except Exception as e:
            # 失敗したファイルはキューに残す。成功済み分の記録は
            # ワークフローが if: always() でcommitする。
            print(f"Error: {path.name} の投稿に失敗しました: {e}", file=sys.stderr)
            print("キューに残したまま停止します。原因を直して再実行してください。", file=sys.stderr)
            return 1

        # 投稿成功を確認してから記録→キュー削除の順で処理する
        record = {
            "tweet_id": tweet_id,
            "url": f"https://x.com/packingsim_info/status/{tweet_id}",
            "posted_at": datetime.now(JST).isoformat(),
            "source_file": f"posts/queue/{path.name}",
            "text": text,
        }
        record_path = POSTED_DIR / (path.stem + ".json")
        record_path.write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        path.unlink()
        print(f"投稿完了! Tweet ID: {tweet_id}（記録: posts/posted/{record_path.name}）")

    return 0


if __name__ == "__main__":
    sys.exit(main())
