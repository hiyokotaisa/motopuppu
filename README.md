# もとぷっぷー

オートバイの燃費計算、整備記録、車両管理を行うためのWebアプリケーションです。

## 概要

日々の給油記録から燃費を自動計算したり、メンテナンスの履歴を管理することができます。ODOメーターのリセットにも対応し、正確な総走行距離を追跡します。Misskeyアカウント (MiAuth) でログインして利用します。

## 主な機能

* Misskey MiAuthによるユーザー認証
* 車両管理（メーカー、名前、年式）、複数車両対応、デフォルト車両設定
* ODOメーターリセット記録と総走行距離の自動計算
* 給油記録（燃費自動計算、費用記録、満タンチェック含む）
* 整備記録（費用記録、カテゴリ分類）
* ダッシュボード
    * メンテナンス通知（時期接近、超過）
    * 統計サマリー（デフォルト車両の総走行距離・平均燃費、累計費用）
    * 直近の給油/整備記録（車両別フィルター付き）
    * カレンダー表示（記録表示、詳細ポップオーバー、月/週/リスト表示切替）
* メンテナンスリマインダー（サイクル設定、ダッシュボード通知、整備記録との自動連携）
* 記録の検索・フィルタリング（日付、車両、カテゴリ、キーワードによる基本的なフィルタリング）
* SNS共有機能（給油/整備記録をMisskeyへ共有）
* 車両登録台数制限（1ユーザーあたり100台）
* Favicon設定
* ファイル添付 (整備記録、計画中)
* 詳細な統計・レポート表示（グラフなど）(計画中)
* 消耗品（タイヤ、オイル）交換記録 (計画中)
* Misskey Bot 自動投稿（イベント告知・リーダーボード新記録通知・イベント前日リマインド）
* （将来的に: カスタマイズ、データエクスポート/インポートなど）

## ツーリングログの途中保存

休憩中に立ち寄りスポットやメモを残し、帰宅後に写真URLやMisskeyノートを追記する用途に対応しています。
「記録途中」と「完了」の2状態を既存ログに追加する構成で、別の下書きデータや定期実行処理は不要です。

1. ツーリング名と日付を入力し、**途中保存する**を押します。スポット・メモ・Misskeyノートは任意です。
2. トップページ上部の**記録途中のツーリング**から、**続きを記録**を選びます。何度でも追記・途中保存できます。
3. 入力が済んだら**記録を完了する**を押します。トップページの案内が消え、通常のログとして残ります。

通常UI・Beta UI・軽量ダッシュボードで利用でき、ウィジェットの非表示設定や日付・車両フィルターに関係なく
途中保存したログを表示します。車両をアーカイブした場合も再開できます。ログ一覧では「記録途中」を先に表示します。
完了済みのログは**変更を保存する**で編集でき、**記録途中に戻して保存**で再びトップページに表示できます。
不要になったログは、詳細画面の削除操作で取り消せます。

保存ボタンを押した時点の内容をサーバーに保存します。自動保存・オフライン保存・プッシュ通知は含みません。
スポットの順序も保持し、ログ・スポット・Misskeyノートはまとめて保存するため、失敗時は直前の保存内容を維持します。
メモや写真URLだけ入力したスポットは、名前の入力を促して内容の欠落を防ぎます。

導入時は、更新したコードでWebサービスを起動する前に `flask --app motopuppu db upgrade` を実行してください。
マイグレーション `1d8b6f02a4c9` が `touring_logs.is_draft` と検索用インデックスを追加します。
既存ログはすべて完了扱いとなり、トップページの案内には表示されません。

回帰確認は手動実行です。Podman-ComposeのWebコンテナに、既存の開発・本番DBとは別のPostgreSQLテストDBのURIを
`TOURING_TEST_DATABASE_URI` として設定してから、次を実行してください。

```bash
python -m unittest discover -s tests -p 'test_touring_drafts.py' -v
```

通常・Beta・軽量表示、途中保存から完了・再開までの遷移、所有者制限、保存失敗時の復元、既存ログの移行を確認します。
DBのURIが未指定の場合、DB連携試験はスキップし、フォーム検証だけ実行します。

## ラップタイムCSVインポート

走行ログのラップタイムCSVは、通常UI・Beta UIともに1ファイル最大 **150MB**
（150 × 1024 × 1024バイト）までインポートできます。

Flaskのリクエスト全体の上限は、ファイル以外のフォーム項目やmultipartの境界・ヘッダーの
余裕を含め、既定で **151MB** に設定しています。既存の環境変数 `MAX_CONTENT_LENGTH` が
設定されている場合はそちらが優先されるため、開発環境の `.env` やRenderの環境変数も
`151` 以上に変更してください。この値はアプリ全体のリクエスト上限で、
ラップタイムCSV単体の上限は150MBです。

Cloudflareを経由する場合は、アプリに届く前のアップロード制限も確認してください。
Free・Proの上限は100MBのため、150MBのファイルには、上限が対応するプラン・設定や
別のアップロード経路が必要です（[Cloudflareのアップロード制限](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/)）。

手動確認では、通常UI・Beta UIで50MB超・150MBちょうどの有効なCSVが取り込めること、
150MBを1バイト超えるCSVがサイズエラーになることを確認してください。
既存の機種選択、外れ値除外、上書き・追記も確認対象です。

大きなCSVは、アップロード済み一時ファイルから行単位で解析します。
Drogger・RaceChronoでは、1周分のGPS点群を読み終えるごとに既存の間引き・数値丸めを
適用し、元の点群を解放します。軽量化済みGPSはDB保存まで全周分を保持するため、
メモリ使用量は保存対象の点数と最も長い1周の点数にも依存します。
GPS付きCSVはラップ番号が時系列順に並ぶものを使用してください。逆順のデータは
ラップの取り違えを防ぐためエラーにします。外れ値除外時は対応するGPSも除外し、
タイム一覧とGPSのラップ番号を揃えて保存します。

回帰テストは手動で実行します。専用のPostgreSQLテストDBを用意し、コンテナ内で
`LAP_IMPORT_TEST_DATABASE_URI` にその接続URIを設定してから
`python -m unittest discover -s tests -v` を実行してください。
この環境変数が未指定の場合、DB連携試験はスキップします。

GPSビューアは、最初にラップ番号一覧を取得し、選択した周のGPSだけを読み込みます。
走行ログの詳細・サーキットダッシュボードの初期表示ではGPS本体を取得しません。
チームメンバーが走行ログ・GPSを閲覧するには、そのログのチーム共有が有効である必要があります。

JavaScriptの回帰テストはNode.js 22とjsdom 26で手動実行できます。
テスト用依存関係を一時ディレクトリにインストールして実行します。

```bash
npm install --prefix /tmp/motopuppu-js-tests --no-save jsdom@26
NODE_PATH=/tmp/motopuppu-js-tests/node_modules node --test tests/test_circuit_frontend.cjs
```

## Misskey Bot 自動投稿

公式Misskeyアカウント (`@motopuppu@misskey.io`) から、以下の情報を自動投稿する機能です。
Render Cron Job（または手動CLI実行）で毎日定時に実行されます。

### 機能一覧

#### 1. 公開イベント段階的告知

`is_public=True` の公開イベントについて、開催日までの残日数に応じた7段階の告知を投稿します。

| 通知タイミング | 残日数 | 投稿プレフィックス |
|---------------|--------|-------------------|
| 2ヶ月前 | 56〜60日前 | 📢 2ヶ月後に開催！ |
| 1ヶ月前 | 28〜30日前 | 📢 1ヶ月後に開催！ |
| 2週間前 | 13〜14日前 | 📢 2週間後に開催！ |
| 1週間前 | 6〜7日前 | 📢 来週開催！ |
| 3日前 | 2〜3日前 | 📢 まもなく開催！ |
| 前日 | 1日前 | 📢 明日開催！ |
| 当日 | 0日 | 🏁 本日開催！ |

#### 2. リーダーボード新記録通知

各サーキットのリーダーボードでコースレコード（全体1位）が更新された場合に告知を投稿します。

#### 3. イベント前日リマインド

明日(JST)開催されるイベントについて、ユーザー連携済みの「参加」ステータスの参加者へ、ダイレクト投稿（`visibility: specified`）でメンション付きリマインドを送ります。ダイレクト投稿のため公開タイムラインには流れず、非公開イベントも対象です。

### CLIコマンド

| コマンド | 説明 |
|---------|------|
| `flask post-misskey-bot` | **推奨（Cron Job用）** — 全自動投稿を一括実行（イベント告知 + リーダーボード通知 + 前日リマインド） |
| `flask post-upcoming-events` | イベント告知のみ実行 |
| `flask post-leaderboard-records` | リーダーボード新記録通知のみ実行 |
| `flask post-event-reminders` | イベント前日リマインドのみ実行 |

すべてのコマンドに `--dry-run` オプションがあり、実際に投稿せず内容をプレビューできます。

```bash
# ドライラン（プレビュー）
podman-compose exec web flask post-misskey-bot --dry-run

# 実際に投稿
podman-compose exec web flask post-misskey-bot
```

### 環境変数

| 変数名 | 必須 | 説明 |
|--------|------|------|
| `MISSKEY_BOT_API_TOKEN` | ✅ | 公式アカウントのAPIトークン (`write:notes` 権限) |
| `MISSKEY_INSTANCE_URL` | — | Misskeyインスタンス URL（デフォルト: `https://misskey.io`） |

> **APIトークンの取得方法:**
> Misskey.io に公式アカウントでログイン → **設定 → API** → `write:notes` 権限のアクセストークンを生成

### Render Cron Job 設定

本番環境では Render の Cron Job サービスとして定期実行します。

| 項目 | 設定値 |
|------|--------|
| **Docker Command** | `flask --app motopuppu post-misskey-bot` |
| **Schedule** | `0 0 * * *`（毎日 0:00 UTC = 9:00 JST） |
| **Instance Type** | Starter（最小で十分） |
| **環境変数** | `DATABASE_URI`, `SECRET_KEY`, `SECRET_CRYPTO_KEY`, `MISSKEY_BOT_API_TOKEN`, `FLASK_APP=motopuppu` |

### PostgreSQLドライバーとRenderへのデプロイ

Webサービス・Cron Jobともに **Psycopg 3** を使用します。`requirements.txt` の
`psycopg[binary]` にはPostgreSQLクライアントライブラリも含まれるため、Render側で
`libpq` を別途インストールする必要はありません。

`DATABASE_URI` は `postgresql+psycopg://user:password@host:port/dbname` の形式を推奨します。
既存の `postgresql://`、`postgres://`、復旧時に設定した `postgresql+psycopg2://` も、
アプリ起動時にPsycopg 3用のURLへ変換します。認証情報・接続先・`sslmode` などの
接続パラメーターは維持されます。この初期化はGunicorn、Flask CLI、Cron Job、
Flask-Migrateで共通です。

移行時は次の手順で反映します。

1. WebサービスとCron Jobの両方で、同じ修正済みコミットをデプロイします。
   PythonランタイムのBuild Commandは `pip install -r requirements.txt` とし、
   Docker利用時は更新したイメージをビルドします。
2. 既存の `DATABASE_URI` はそのまま利用できます。新規設定・設定整理時は、
   WebサービスとCron Jobの両方で `postgresql+psycopg://` を明示してください。
3. Webサービスの起動・DBへの読み書きを確認し、Cron Jobは
   `flask --app motopuppu post-misskey-bot --dry-run` で実際に投稿せず確認します。

この変更によるDBスキーマの変更・データ移行は不要です。
導入方法は [Psycopg公式ドキュメント](https://www.psycopg.org/psycopg3/docs/basic/install.html#binary-installation)、
SQLAlchemyでの接続方法は [Psycopg用dialectの説明](https://docs.sqlalchemy.org/en/21/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg) を参照してください。

### 重複防止の仕組み

`bot_notification_logs` テーブルに投稿記録を保存し、同じ通知を2回投稿しないようにしています。
通知タイプのキー例：
- イベント告知: `event_60days_123`（イベントID=123の2ヶ月前通知）
- リーダーボード: `leaderboard_record_456`（セッションID=456のコースレコード）

## 技術スタック

* Python 3.x (3.11以降推奨)
* Flask
* SQLAlchemy
* Flask-Migrate (データベースマイグレーション)
* PostgreSQL (本番・開発推奨) / SQLite (簡易開発用)
* Podman & Podman Compose (コンテナ開発環境推奨)
* Gunicorn (WSGIサーバー)
* Bootstrap 5
* FullCalendar.io
* requests
* python-dotenv
* python-dateutil

## 開発環境セットアップ

開発環境の構築方法は、コンテナを使用する**Podman (推奨)** と、ホストOSに直接構築する**Python仮想環境**の2通りがあります。

### Podman を利用したセットアップ (推奨)

より一貫性があり、環境分離された開発を行うために、Podman と `podman-compose` を利用したコンテナベースのセットアップを推奨します。
以下の手順で、FlaskアプリケーションとPostgreSQLデータベースのコンテナ環境を構築できます。

**1. 事前準備:**

* **Git のインストール:** お使いのシステムに Git をインストールしてください。
* **Podman / Podman Compose のインストール:**
    * **Fedora:**
        ```bash
        sudo dnf install podman podman-compose
        ```
    * **Apple Silicon Mac:**
        * Homebrew (推奨): `brew install podman podman-compose`
        * または、[Podman Desktop](https://podman.io/downloads) をインストール。
    * **その他の Linux / Windows (WSL2):** 各ディストリビューションの手順に従って `podman` と `podman-compose` をインストールしてください。(WSL2ではネットワーク関連で問題が発生する場合があります。その場合は Docker Desktop の利用も検討してください。)
* **Podman Machine (macOS のみ):**
    macOS の場合は、Podman Machine (Linux VM) を初期化・起動する必要があります。
    ```bash
    podman machine init # 初回のみ
    podman machine start
    ```
    (Podman Desktop を使用している場合は GUI から操作できます。)

**2. プロジェクトファイルの準備:**

* **リポジトリのクローン:**
    ```bash
    git clone https://github.com/hiyokotaisa/motopuppu.git
    cd motopuppu
    ```
* **設定ファイルの配置:** プロジェクトルートに以下のファイルが存在することを確認（またはリポジトリ内のサンプルから作成）してください。
    * `Dockerfile`: アプリケーションコンテナをビルドするためのファイル。（リポジトリ内のファイルを使用）
    * `compose.yml`: `db` (PostgreSQL) と `web` (Flaskアプリ) サービスを定義するファイル。（リポジトリ内のファイルを使用）
        * **注意 (Linux/Fedora):** ネイティブ Linux (特に SELinux 有効環境) で使用する場合、`compose.yml` 内の `web` サービスの `volumes` で `.` (カレントディレクトリ) をマウントする行を `- .:/app:Z` のように `:Z` フラグ付きに修正してください。macOS では `:Z` は不要です。
    * `.env`: 環境変数を定義するファイル。リポジトリに `env.example` があればそれをコピーして `.env` を作成し、最低限以下の変数を設定してください。**このファイルは `.gitignore` に追加し、リポジトリに含めないでください。**
        * `POSTGRES_PASSWORD`: PostgreSQLデータベースのパスワード（**必ず安全な値を設定**）。
        * `SECRET_KEY`: Flaskのセッション等で使用する秘密鍵（**必ずランダムな値を設定**。例: `python -c "import secrets; print(secrets.token_hex(16))"`）。
        * `MISSKEY_INSTANCE_URL`: (任意) デフォルトは `https://misskey.io`。
        * `LOCAL_DEV_USER_ID`: (後述) ローカルログインで使用するユーザーID。

**3. コンテナの起動と初期設定:**

* **コンテナのビルドとバックグラウンド起動:**
    プロジェクトルートで以下のコマンドを実行します。
    ```bash
    podman-compose up --build -d
    ```
    コンテナイメージのビルドとコンテナの起動が行われます。`db` コンテナの `healthcheck` が通るまで少し待ちます (`podman ps` で `(healthy)` 表示を確認)。

* **データベーススキーマの作成 (マイグレーション適用):**
    `web` コンテナ内で `flask db upgrade` を実行し、DBスキーマを最新にします。
    ```bash
    podman exec -it motopuppu_web_dev flask --app motopuppu db upgrade
    ```
    (`motopuppu_web_dev` は `compose.yml` で指定したコンテナ名、または `podman ps` で確認した実際のコンテナ名/ID)

* **ローカル開発用ユーザーの作成:**
    ローカルログイン機能で使用するユーザーを作成します。`web` コンテナ内で `flask shell` を起動します。
    ```bash
    podman exec -it motopuppu_web_dev flask --app motopuppu shell
    ```
    シェル内で以下を実行し、**表示されたユーザーIDをメモ**します。
    ```python
    from motopuppu.models import User
    from motopuppu import db
    u = User(misskey_user_id='local_podman_user', misskey_username='開発ユーザー') # ID/名は適宜変更可
    db.session.add(u)
    db.session.commit()
    print(f"ユーザーが作成されました。ID: {u.id}")
    exit()
    ```

* **`.env` ファイルの更新:**
    プロジェクトルートの `.env` ファイルを開き、`LOCAL_DEV_USER_ID=` に手順3でメモしたユーザーIDを設定して保存します。

* **Web コンテナの再起動:**
    `.env` の変更を反映させるために `web` サービスを再起動します。
    ```bash
    podman-compose restart web
    ```

* **アプリケーションへのアクセス:**
    Webブラウザで `http://localhost:5000` を開きます。「開発用ログイン」ボタンからログインできることを確認してください。

**4. 環境の停止:**

開発を終了する際は、以下のコマンドでコンテナを停止・削除します（データベースのデータは名前付きボリューム `pg_data` に永続化されているため消えません）。
```bash
podman-compose down
```

### (オプション) 仮想マシン(libvirt)上で実行し、ホストからアクセスする場合

1.  上記の手順で、libvirt 上の Fedora 仮想マシン内に Podman 環境を構築します。
2.  仮想マシン内で `ip addr show` コマンドを実行し、仮想マシンのIPアドレスを確認します。
3.  仮想マシン内でファイアウォールを設定し、ポート5000へのアクセスを許可します。
    ```bash
    # 仮想マシン内で実行
    sudo firewall-cmd --add-port=5000/tcp --permanent
    sudo firewall-cmd --reload
    ```
4.  ホストマシンのブラウザから `http://<仮想マシンのIPアドレス>:5000` でアクセスします。

### Python 仮想環境を利用したセットアップ (コンテナを利用しない場合)

**注意:** この方法はホストOSに直接ライブラリやデータベースをセットアップするため、環境が汚れやすい、あるいは他のプロジェクトとの依存関係の衝突が起こる可能性があります。Podmanの利用を推奨します。データベースは別途 PostgreSQL サーバーを起動するか、SQLite を利用します。

1.  **リポジトリをクローンします:**
    ```bash
    git clone [https://github.com/hiyokotaisa/motopuppu.git](https://github.com/hiyokotaisa/motopuppu.git)
    cd motopuppu
    ```
2.  **Python 仮想環境を作成し、有効化します:**
    ```bash
    python3 -m venv venv # Python 3 を明示
    # Windows
    # venv\Scripts\activate
    # macOS/Linux
    source venv/bin/activate
    ```
3.  **依存ライブラリをインストールします:**
    ```bash
    pip install -r requirements.txt
    # PostgreSQL用のPsycopg 3もrequirements.txtからインストールされます
    ```
4.  **環境変数ファイルを作成します:**
    `.env.example` (もし存在すれば) をコピーして `.env` を作成するか、新規に `.env` を作成します。
    ```bash
    # cp .env.example .env # .env.example があれば
    # nano .env # または他のエディタで .env を作成・編集
    ```
    ファイル内の指示に従って必要な値を設定してください。
    * **`SECRET_KEY`**: **必須。** Flaskのセッション等で使用する秘密鍵。`python -c "import secrets; print(secrets.token_hex(16))"` などで生成し、**必ずランダムな文字列に変更してください。**
    * **`DATABASE_URI`**: PostgreSQL などの外部データベースを使用する場合に設定します (例: `postgresql+psycopg://user:pass@host:port/dbname`)。設定しない場合は、デフォルトでプロジェクトルート下の `instance/app.db` という SQLite データベースが使用されます。
    * **`MISSKEY_INSTANCE_URL`**: (任意) MiAuthで使用するMisskeyインスタンスのURL（デフォルト: `https://misskey.io`）。
    * **`LOCAL_DEV_USER_ID`**: (任意) ローカルログインで使用するユーザーID（DB初期化後にユーザーを作成して設定）。

5.  **データベースを初期化します:**
    Flask-Migrate を使用してデータベーススキーマを管理します。
    * **（初回 or `migrations` フォルダがない場合）マイグレーション環境を初期化:**
        ```bash
        flask db init
        ```
    * **データベースにスキーマを適用 (必須):**
        アプリケーションを初めてセットアップする場合や、Gitから最新のコードを取得した場合は、以下のコマンドでデータベースの構造を最新の状態にします。
        ```bash
        flask db upgrade
        ```
    * **（モデル変更時）マイグレーションスクリプトを作成:**
        開発中に `models.py` を変更した場合は、以下のコマンドで変更を検出し、マイグレーションスクリプトを生成してから `flask db upgrade` を実行します。
        ```bash
        flask db migrate -m "変更内容の短い説明"
        flask db upgrade
        ```

## 実行 (Python 仮想環境でのローカル開発)

上記「Python 仮想環境を利用したセットアップ」を行った後、以下のコマンドで開発サーバーを起動します。

```bash
flask run
```
ブラウザで http://127.0.0.1:5000 (または表示されたアドレス) を開きます。
