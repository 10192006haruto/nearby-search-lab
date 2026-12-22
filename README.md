# Nearby Search Lab

Google Places API (New) の `Nearby Search` をきっかけに、公開されている Protobuf の定義や地理空間検索の原理を調べた学習プロジェクトです。

## デモ

- [デモ一覧](https://10192006haruto.github.io/nearby-search-lab/)
- [近隣検索ラボ](https://10192006haruto.github.io/nearby-search-lab/nearby-search.html) — 架空店舗3,000件から検索。半径、セルサイズ、カテゴリ、順位を変えて全件走査と比較できます。
- [場所データモデル](https://10192006haruto.github.io/nearby-search-lab/place-model.html) — 公開 `.proto` 34ファイルの型と依存関係を可視化。

APIキーは不要です。デモはHTMLを直接ブラウザで開くだけでも動作します。検索ラボは平面上の固定格子を使った独自の教材で、Google Places APIの本番検索やS2ライブラリを実行していません。

## ファイル

| ファイル | 内容 |
|---|---|
| `index.html` | デモ一覧 |
| `nearby-search.html` | 近隣検索ラボ（JavaScriptを含む） |
| `place-model.html` | 生成済みの型・依存関係ビューア |
| `inspect_schema.py` | 公開Protoの変更履歴を取得・比較 |
| `model_graph.py` | 依存するProtoを再帰解析 |
| `model_viewer_template.html` | ビューアの生成用テンプレート |
| `analysis.json` | 2つの根ファイルの改訂履歴と抽出済みフィールド |
| `model.json` | 34ファイル、181型・サービス、283参照の解析結果・出典 |

## 解析ツールの使い方

Python 3.9以上、標準ライブラリのみ。初回は公開GitHubリポジトリの取得のためにネットワーク接続が必要です。

```bash
python3 inspect_schema.py --output analysis.json
python3 model_graph.py --output model.json --html place-model.html
```

キャッシュ取得後には `--offline` を指定して再解析できます。定義の対象範囲は公開されたAPI契約です。解析器は全Protobuf文法の汎用コンパイラではなく、オプションや拡張、予約番号など一部の文法は対象外です。

## 参考資料

- [Google APIs Placesの公開Proto](https://github.com/googleapis/googleapis/tree/37c1b22822d27cfc3fe13f2332128bbc9febfe5d/google/maps/places/v1)
- [Nearby Search公式資料](https://developers.google.com/maps/documentation/places/web-service/nearby-search)
- [S2 Geometry](https://github.com/google/s2geometry)
