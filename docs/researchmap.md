# researchmap 業績データ

公開元: https://researchmap.jp/kazuhiro-it

`data/researchmap.json` は 2026-11-30 に確認した公開情報のスナップショットです。
自動同期ではありません。分類・順序・著者表記・年月の精度は公開元に合わせています。
researchmap にある重複した著者表記も、そのまま収録しています。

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

## 手動で再取得する場合

公開ポータルを HTML として保存し、次のコマンドで取り込みます。

```sh
python3 scripts/import_researchmap.py /path/to/portal.html --date YYYY-MM-DD
```

標準ライブラリのみで動作します。公開区分のレコードのみを取り込みます。
画面の総件数と取得件数が合わない場合や必要な分類がない場合は、既存 JSON を更新せず停止します。
業績が増えてトップページに全件出なくなった場合は、分類別の全件取得への対応が必要です。
所属・連絡先の変更時は `content/authors/admin/_index.md` と
`layouts/partials/blocks/about.biography.html` も確認してください。
