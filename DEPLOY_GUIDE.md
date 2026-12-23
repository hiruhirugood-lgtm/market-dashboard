# GitHub Pages 公開 ＆ 自動更新（GitHub Actions）最短手順

このダッシュボードは、**ローカルPCでの直開き（`file://`）**と**GitHub Pages でのスマホ・PC公開（自動更新付き）**の両方に対応しています。

---

## 1. GitHub リポジトリを作成する
1. GitHub にログインし、**New repository** をクリックします。
2. 任意のリポジトリ名（例：`market-dashboard`）を入力します。
3. **Public** を推奨します（無料枠で GitHub Pages と Actions を無制限利用できます）。
4. `Create repository` をクリックします（README 等は追加しなくてOKです）。

---

## 2. 初回プッシュ（PowerShell / Git Bash）
`c:\Antigravity\market_dashboard` フォルダ内で以下を実行します（`<ユーザー名>` と `<リポジトリ名>` は置き換えてください）。

```powershell
git init
git branch -M main
git add .
git commit -m "feat: initial market dashboard"
git remote add origin https://github.com/<ユーザー名>/<リポジトリ名>.git
git push -u origin main
```

---

## 3. GitHub Pages を有効化する
1. GitHub リポジトリの **Settings** → 左メニュー **Pages** を開きます。
2. **Build and deployment** の **Source** で `Deploy from a branch` を選択します。
3. **Branch** で `main` / `/ (root)` を選択して **Save** をクリックします。
4. 1〜2分ほどで `https://<ユーザー名>.github.io/<リポジトリ名>/` に公開されます。

※ `.nojekyll` ファイルを同梱しているため、Jekyll ビルドをスキップして高速に配信されます。

---

## 4. GitHub Actions（毎時自動データ更新）を確認する
1. リポジトリの **Settings** → **Actions** → **General** を開きます。
2. **Workflow permissions** で **`Read and write permissions`** が選択されていることを確認し、変更した場合は **Save** をクリックします。
3. 上部タブ **Actions** → 左の **Update Market Data** を選択します。
4. **Run workflow** → **Run workflow** を押して、初回テスト実行が緑色（成功）になることを確認します。
   - 以降は **毎時5分（JST / UTC+9基準で表示）** に自動で `market_data.js` が更新・コミットされます。
   - 差分がない場合はコミットをスキップするため、履歴が無駄に増えません。

---

## 5. スマホの「ホーム画面に追加」
公開された URL（`https://<ユーザー名>.github.io/<リポジトリ名>/`）をスマホで開いて追加すると、ネイティブアプリのように全画面で起動できます。

- **iPhone（Safari）**：下部の共有ボタン（□↑）→ **「ホーム画面に追加」** → **「追加」**
- **Android（Chrome）**：右上のメニュー（⋮）→ **「ホーム画面に追加」** または **「アプリをインストール」**

---

## 補足：ローカルでの利用
- 引き続き `update.bat` をダブルクリックして `market_data.js` を更新し、`index.html` をダブルクリックするだけでサーバー不要のまま動作します。
- `http://` / `https://`（GitHub Pages 等）で開いたときのみ `market_data.js?v=<タイムスタンプ>` でキャッシュを回避し、`file://` では従来通り `./market_data.js` をCORSエラーなしで読み込みます。
