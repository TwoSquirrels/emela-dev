# emela-dev

[Emela](https://github.com/emela-lang/emela) および関連リポジトリーの開発・調査に使う **TwoSquirrels 個人用の開発ワークスペース** です。バックアップ・環境移行・作業メモの保管を目的としています。

## 含まれるもの

- [AGENTS.md](AGENTS.md) — 開発ワークスペースの運用ルール・PR 点検項目
- [docs/emela-overview.md](docs/emela-overview.md) — Emela の背景・設計原則・構成の概要
- [notes/](notes/) — 流動的な作業メモ（[README.md](notes/README.md)・[perf.md](notes/perf.md)・テーマ別の調査メモ）
- [reports/](reports/) — 外部共有用のレポート（一覧は [reports/README.md](reports/README.md)）
- [bench/](bench/) — 全ターゲット（native / WASM / Node / Bun）比較用ベンチマークとプロファイルスクリプト
- [realworld-bench/](realworld-bench/) — 8 言語・18 ランタイム対応の実用ワークロード比較ベンチマーク
- [mise.toml](mise.toml) — ツールバージョン管理（`bun`・`erlang`・`gleam`・`hyperfine`・`kotlin`・`wasmtime`）
- [setup.sh](setup.sh) — 関連リポジトリーの clone と worktree 作成スクリプト

クローンした各リポジトリー（`emela/`・`emela-2/`・`spec/`・`x/`・`x-2/`）および非公開メモ（`private/`）は `.gitignore` で除外しています。

## セットアップ

```sh
./setup.sh
mise install
```

## ライセンス

[MIT License](LICENSE)
