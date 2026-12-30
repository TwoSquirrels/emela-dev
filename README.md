# emela-dev

[Emela](https://github.com/emela-lang/emela) の性能調査・開発作業に使う **TwoSquirrels 個人用の開発ワークスペース** です。バックアップ・環境移行・作業メモの保管を目的としています。

## 含まれるもの

- [AGENTS.md](AGENTS.md) — 開発ワークスペースの前提・手順・PR 点検項目のメモ
- [perf-notes.md](perf-notes.md) — ベンチマーク計測結果・最適化候補・進捗メモ
- [bench/](bench/) — 全ターゲット（native / WASM / Node / Bun）比較用ベンチマークとプロファイルスクリプト
- [mise.toml](mise.toml) — ツールバージョン管理（`bun`・`hyperfine`・`wasmtime`）
- [setup.sh](setup.sh) — 関連リポジトリーの clone と worktree 作成スクリプト

クローンした各リポジトリー（`emela/`・`emela-2/`・`spec/`・`x/`）および非公開メモ（`private/`）は `.gitignore` で除外しています。

## セットアップ

```sh
./setup.sh
mise install
```

## ライセンス

[MIT License](LICENSE)
