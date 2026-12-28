# X指標取得ワークフローのセットアップ

週1回（月曜09:30 JSTごろ）、直近28日の投稿の表示回数・いいね・リポスト・返信等を
X APIで取得し、`analytics/metrics-<日付>.json` と `analytics/latest.json` に保存します。
スクリプトは `scripts/fetch_metrics.py` です。

## 費用

- 自分の投稿を `GET /2/users/{id}/tweets` で読む場合は Owned Reads で1件$0.001。
  週1回・直近28日分（投稿が週3件なら約12件）で、月あたり数セント程度です。
- Owned Reads が適用されない場合は通常の読み取り料金1件$0.005でも、月$0.25程度です。
- 課金は「返ってきた投稿1件ごと」なので、取得上限は50件にしています
  （環境変数 `METRICS_MAX_POSTS` / `METRICS_LOOKBACK_DAYS` で変更可）。

## 田川さんの作業: ワークフローファイルの手動追加

連携アプリに workflows 権限がないため、`.github/workflows/x-metrics.yml` だけ
手動で追加してください。マージ前でもマージ後でも構いませんが、
**このファイルを追加するまで指標取得は動きません**。

1. GitHubで tagawa0923/auto-tweet を開く
2. 「Add file」→「Create new file」
3. ファイル名に `.github/workflows/x-metrics.yml` と入力
4. 下の内容を貼り付けて「Commit changes」

```yaml
name: Fetch X Metrics

# 週1回、直近投稿の表示回数・いいね等を取得して analytics/ に保存する。
# 月曜09:30 JST（=00:30 UTC）。週次反応チェック（月曜09:50ごろ）の直前。
# GitHub Actionsのscheduleは遅延することがある。
on:
  schedule:
    - cron: '30 0 * * 1'
  workflow_dispatch: # 手動実行用（初回確認など）

permissions:
  contents: write

# 投稿ワークフローと同じグループにして直列化する。
# OAuthリフレッシュトークンは実行のたびにローテーションされるため、
# 投稿と同時実行すると古いトークンで上書きし合う恐れがある。
concurrency:
  group: post-queue
  cancel-in-progress: false

jobs:
  fetch-metrics:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
          cache: 'pip'

      - name: Install dependencies
        run: pip install -r requirements.txt

      - name: Fetch X metrics
        env:
          X_CLIENT_ID: ${{ secrets.X_CLIENT_ID }}
          X_CLIENT_SECRET: ${{ secrets.X_CLIENT_SECRET }}
          X_REFRESH_TOKEN: ${{ secrets.X_REFRESH_TOKEN }}
        run: python scripts/fetch_metrics.py

      - name: Update rotated X_REFRESH_TOKEN in GitHub Secrets
        if: always()
        env:
          GH_TOKEN: ${{ secrets.GH_PAT }}
        run: |
          if [ -f .new_refresh_token ]; then
            gh secret set X_REFRESH_TOKEN < .new_refresh_token
            rm -f .new_refresh_token
            echo "次回用の X_REFRESH_TOKEN を自動更新しました。"
          fi

      - name: Commit metrics snapshot
        if: always()
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add analytics/
          if git diff --cached --quiet; then
            echo "記録する変更はありません。"
            exit 0
          fi
          git commit -m "chore: record X metrics snapshot [skip ci]"
          for i in 1 2 3; do
            if git push; then
              exit 0
            fi
            echo "pushに失敗しました。rebaseして再試行します ($i/3)。"
            git pull --rebase origin main
          done
          echo "Error: 指標記録のpushに失敗しました。手動で確認してください。" >&2
          exit 1
```

## 初回確認

追加後、Actionsタブ →「Fetch X Metrics」→「Run workflow」で手動実行してください。
成功すると `analytics/latest.json` がcommitされ、ログに投稿ごとの表示回数等が出ます。

## 403が出た場合（読み取りスコープ不足）

現在のトークンに `tweet.read` / `users.read` スコープがあるかは未確認です。
不足していると指標取得だけ403になります（投稿は今までどおり動きます）。
その場合は再認可が必要です。

1. X Developer Consoleでアプリの User authentication settings を開き、
   App permissions が「Read and write」になっているか確認する
2. OAuth 2.0の認可URLで、スコープ
   `tweet.read tweet.write users.read offline.access` を指定して再認可し、
   新しいリフレッシュトークンを取得する
3. GitHubの Settings → Secrets and variables → Actions で
   `X_REFRESH_TOKEN` を新しい値に更新する
4. 「Fetch X Metrics」を手動実行して成功を確認する

注意: 再認可で発行されたリフレッシュトークンが最新になるため、
更新前に投稿ワークフローが走ると古いトークンで上書きされる恐れがあります。
再認可〜Secret更新は続けて行ってください。
