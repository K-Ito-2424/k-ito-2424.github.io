# researchmap 業績データ

公開元: https://researchmap.jp/kazuhiro-it

`data/researchmap.json` は researchmap の公開情報から自動同期します。
分類・順序・著者表記・年月の精度は公開元に合わせています。
researchmap にある重複した著者表記も、そのまま収録しています。

## 自動同期

`.github/workflows/publish.yaml` が毎日 06:17 JST（UTC 21:17）に公式公開API
`https://api.researchmap.jp/kazuhiro-it` を取得します。
GitHub Actions の混雑により開始時刻が遅れる場合があります。
Actions の「Deploy Hugo site」→「Run workflow」でも即時確認できます。

- 公開区分の情報のみを取得します。ログインや外部APIキーは不要です。
- 取得件数が総件数に届かない場合は、APIの `start` / `limit` を使って続きを取得します。
- 内容が変わった場合のみビルドし、成功後にデータを main にコミットして同じ実行内で GitHub Pages に公開します。
- 内容が同じなら日付だけのコミットや再公開は行いません。「最終反映日」は内容が変わった日です。
- 通信失敗・メンテナンス・件数不一致・重複・想定外の応答では停止し、公開済みのデータは保持します。
- 取得エラー時は Actions の実行が失敗になります。ログから原因を確認できます。

GitHub の標準 `GITHUB_TOKEN` で変更を保存します。このトークンによる push は追加の公開実行を
起動しないため、データ変更のビルドとデプロイを同じワークフローで行います。
公開リポジトリで60日間活動がないと GitHub が定期実行を無効化することがあるため、
停止した場合は Actions からワークフローを再び有効にしてください。

自動反映対象は業績・活動一覧、一覧内の経歴・学歴、トップページの最新論文です。
トップページの所属・肩書き・連絡先や自己紹介文は自動変更しません。

## ビルド

Hugo Extended 0.123.3 を使用します。GitHub Pages のワークフローも同じバージョンに固定しています。
Hugo Blox Bootstrap v5.9.7 が指定する Core v0.3.1 / SEO v0.2.2 と組み合わせています。

```sh
hugo --minify
```

## 表示先

- `/publication/`: 論文11件、MISC15件。
- `/achievements/`: 上記に加え受賞9件、講演2件、研究助成1件、社会貢献活動2件、経歴1件、学歴3件。
- トップページ: 論文の先頭3件。所属・連絡先はプロフィールと表示テンプレートにも反映。

全項目に researchmap の詳細ページへのリンクがあります。
既存の `content/publication/` の個別ページ・PDF・引用データは維持しています。
新しい一覧は JSON を表示元とし、既存個別ページのメタデータは自動で書き換えません。

## ローカルから再取得する場合

```sh
python3 scripts/import_researchmap.py --fetch
python3 -m unittest discover -s tests -v
```

公開ポータルを HTML として保存し、次のコマンドで取り込みます。

```sh
python3 scripts/import_researchmap.py /path/to/portal.html --date YYYY-MM-DD
```

標準ライブラリのみで動作します。公開区分のレコードのみを取り込みます。
画面の総件数と取得件数が合わない場合や必要な分類がない場合は、既存 JSON を更新せず停止します。
手動HTML取り込みでは全件を含むHTMLが必要です。オンライン取得は公式公開APIを使用します。
HTMLの通常ページは GitHub サーバーから HTTP 403 になるため、自動取得には使用しません。
所属・連絡先の変更時は `content/authors/admin/_index.md` と
`layouts/partials/blocks/about.biography.html` も確認してください。
