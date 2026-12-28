# auto-tweet

PackingSim（@packingsim_info）のX投稿用リポジトリ。

## 承認投稿（現在の通常運用）

下書きを提示して承認を得た文面だけを投稿する方式。

1. 承認済み文面を `posts/queue/<日時>.txt`（例: `posts/queue/20261223-1830.txt`）としてmainにpushする。ファイルの中身は投稿文そのまま（URL・ハッシュタグ含む）。
2. `.github/workflows/post-queue.yml` が起動し、`scripts/post_queue.py` がキュー内の `.txt` をファイル名順に投稿する。
3. 投稿に成功した分は `posts/posted/<同名>.json` にTweet ID・投稿日時・文面が記録され、キューファイルは削除される（ワークフローが自動でcommit/push）。
4. 投稿に失敗したファイルはキューに残る。原因（文字数超過など）を直して、GitHub Actionsの「Post Approved Queue to X」を手動実行（workflow_dispatch）するか、ファイルを直して再pushする。

注意:
- キューファイル名は投稿順になるので、日時形式で命名する。
- 空の `.txt` があると全体が停止する（投稿はされない）。
- 認証はOAuth 2.0リフレッシュトークン方式（GitHub Secrets: `X_CLIENT_ID` / `X_CLIENT_SECRET` / `X_REFRESH_TOKEN`）。トークンは実行のたびに自動ローテーションされ、Secretsへ書き戻される。

## 毎日自動投稿（停止中）

`scripts/auto_post.py` はシミュレーション結果からGeminiで文面を生成して投稿する旧方式。毎日12:15 JSTのスケジュール実行は2026-12-21に停止した（`.github/workflows/auto-post.yml` の `schedule` トリガーを削除）。手動実行（workflow_dispatch）は残してあるので、再開・テスト時はActions画面から実行できる。

## X指標取得（週1回）

`.github/workflows/x-metrics.yml` が毎週月曜09:30 JSTごろに `scripts/fetch_metrics.py` を実行し、直近28日の投稿の表示回数・いいね・リポスト・返信等を `analytics/metrics-<日付>.json` と `analytics/latest.json` に保存する。認証は投稿と同じOAuth 2.0リフレッシュトークン方式。費用はOwned Reads適用時で1件/bin/bash.001程度。セットアップと403（読み取りスコープ不足）時の再認可手順は `docs/metrics-workflow-setup.md` を参照。
