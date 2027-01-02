# emela-dev

[Emela](https://github.com/emela-lang/emela) の性能調査・開発作業に使う **TwoSquirrels 個人用の開発ワークスペース** です。バックアップ・環境移行・作業メモの保管を目的としています。

## レポート

- [Emela v0.29.3 から v0.30.0 へのランタイム性能比較レポート](reports/v0.30.0-runtime-perf.md) — 汎用 11 ワークロード＋重点最適化 4 パターン（native / WASM / Node.js / Bun）のバージョン間比較
- [Emela v0.30.0 の実用ワークロード性能：8 言語・18 ランタイム比較レポート](reports/v0.30.0-realworld-crosslang.md) — 4 つの実用シナリオを Emela・Rust・Go・Kotlin・TypeScript・Python・Gleam・MoonBit で比較

## 含まれるもの

- [AGENTS.md](AGENTS.md) — 開発ワークスペースの前提・手順・PR 点検項目のメモ
- [notes/](notes/) — 流動的な作業メモ（[perf.md](notes/perf.md)・[dev.md](notes/dev.md)・テーマ別の調査メモ）
- [reports/](reports/) — 外部共有用の再現手順付き性能計測レポート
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
