# ひろさき議会索引（hirosaki-council-note）

弘前市議会の公式公開情報（本会議録・議員名簿・議決結果など）をもとに、**暮らしのテーマやキーワードから本会議の一般質問と市の答弁を探し、定例会・臨時会の議決結果を調べられる非公式Webサイト**です。

> 本サイトは弘前市・弘前市議会の公式サイトではありません。

---

## 編集方針

1. **優劣をつけない・評価しない**：発言回数・文字数のランキング、採点、「活発／消極的」「優秀／問題」といった評価的表現は一切入れません。
2. **中立に並べる**：特定会派・議員の応援や批判を行わず、事実にもとづく「質問の要点」と「市の答弁の要点（最初の答弁）」をフラットに並べます。
3. **一次ソースへつなぐ**：すべてのカードに弘前市議会の公式会議録へのリンクを併記します。

詳しい運用・要約ルールは [docs/summarization_guide.md](docs/summarization_guide.md) および [PROJECT_SPEC.md](PROJECT_SPEC.md) を参照してください。

---

## ディレクトリ構成

- `site/` — そのまま静的ホスティングできるWebサイト本体（`index.html`, `about.html`, `styles.css`, `app.js`, `data/*.json`）
- `config/` — 暮らしのテーマ定義（`themes.json`）、選挙時年齢データ（`councilor_election_ages.json`）、賛否の確認結果（`split_votes.json`）
- `schemas/` — 一般質問要約の JSON Schema（`general-question-summaries.schema.json`）
- `scripts/` — 取得・構造化・バッチ出力・検証・サイトビルド用 Python スクリプト
- `data/` — 構造化済み会議録・要約バッチ・統合済み要約JSON
- `cache/` — 取得済み生レスポンスのローカルキャッシュ（`.gitignore` 対象）

---

## ローカル実行・更新手順

### 1. 環境構築（初回のみ）

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. ローカルプレビュー

```powershell
py -m http.server 8765 -d site
# ブラウザで http://127.0.0.1:8765/ を開く
```

### 3. 定例会データの取得・バッチ出力・サイト更新

```powershell
# 1) 本会議録の取得・構造化（2秒間隔・ローカルキャッシュ付き）
.\.venv\Scripts\python.exe scripts/fetch_sessions.py --preset latest-year

# 2) 未要約分のバッチ書き出し（例：令和8年第1回定例会）
.\.venv\Scripts\python.exe scripts/export_summary_batches.py --input data/sessions/r8_teireikai1_gq.json --out-dir data/batches/r8_teireikai1 --batch-size 5

# 3) 要約JSONを data/summaries_inbox/ へ配置後、検証・統合
.\.venv\Scripts\python.exe scripts/merge_summaries.py

# 4) 議員名簿の更新と site/data/ ビルド
.\.venv\Scripts\python.exe scripts/fetch_councilors.py
.\.venv\Scripts\python.exe scripts/build_site_data.py

# 5) 公開前の会議録リンク Code= 確認（変更があれば --update で一括更新）
.\.venv\Scripts\python.exe scripts/check_minutes_code.py
```

---

### 4. 議決結果の更新（定例会・臨時会）

1. [本会議開催状況](https://www.city.hirosaki.aomori.jp/gikai/teireikai.html)で議決結果PDFを確認し、`scripts/fetch_votes.py` の `SESSIONS` に新しい順で登録します。市議会だよりの発行前は `dayori_issue` と `dayori_url` を省略できます。
2. [市議会だより](https://www.city.hirosaki.aomori.jp/gikai/gikaidayori.html)の賛否表や会議録で確認した会議だけを `config/split_votes.json` に登録します。`split_titles` は賛成・反対の両方がある件名のみを含めます。除斥・退席・欠席だけでは反対に数えません。該当なしは空配列（`is_split: false`）、未確認の会議は未登録（`is_split: null`）とします。件名が一致しない場合や同一会議内で複数候補がある場合、ビルドは停止します。
3. 下記を実行し、会議ごとの件数・区分・議決結果を公式PDFと照合します。同じURLのPDFが差し替えられた場合は `cache/votes/` の該当ファイルを削除して再取得します。

```powershell
.\.venv\Scripts\python.exe scripts/fetch_votes.py
.\.venv\Scripts\python.exe scripts/build_site_data.py
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

一般質問の `latest-year` は会議録が公開済みの直近4定例会です。次の会議録の公開時に `scripts/fetch_sessions.py` の対象を入れ替えてください。統合時には `data/sessions/*_gq.json` の全質問と要約を照合し、不明・重複・欠落したIDや会議情報の不一致をエラーにします。

---

## 公開（デプロイ）

`site/` はビルド不要の純粋な静的ファイル構成です。

- **GitHub Pages**：リポジトリ設定の Pages で Source を **GitHub Actions** にすると、`.github/workflows/deploy-pages.yml` により `main` への push で自動公開されます。
- **Cloudflare Pages**：ビルドコマンド空欄、出力ディレクトリを `site` に指定するだけで公開できます。
