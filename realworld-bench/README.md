# realworld-bench

Emela（native / WASM / Node.js / Bun）と他言語（Rust / Go / Kotlin / TypeScript / Python / Gleam / MoonBit）で、同じ 4 つの実用シナリオを自然なコードで実装し、出力一致を検証したうえで実行性能を比較するベンチマークです。

- 仕様: [SPEC.md](SPEC.md)
- 計測レポート: [../reports/v0.30.0-realworld-crosslang.md](../reports/v0.30.0-realworld-crosslang.md)

## 再現手順

必要なツールチェーン（`rustc`/`cargo`・`go`・`java`・`node`・`python3`、および `mise.toml` の `bun`・`erlang`・`gleam`・`kotlin`・`wasmtime`、さらに `~/.moon/bin/moon`）を用意した状態で、リポジトリー直下から実行します。

```bash
python3 realworld-bench/run_all.py --rounds 5 --target-ms 350
```

- 入力データ（`realworld-bench/data/`）が存在しない場合は [gen_data.py](gen_data.py) で自動生成します。
- Kotlin 用の `gson` JAR が存在しない場合は SHA-256 検証付きで `realworld-bench/kotlin/libs/` へ自動取得します。
- 特定の言語やシナリオだけ実行する場合は `--only emela,go,rust,json_pipeline` を使えます。
- 出力一致のみ確認する場合は `--parity-only` を付けます。

### Emela のバージョン間比較

同じ 4 シナリオで新旧 2 つの `emela` バイナリーを交互計測する場合は、[compare_emela.py](compare_emela.py) を使います。

```bash
python3 realworld-bench/compare_emela.py \
  --old /path/to/emela-v0.29.3/target/release/emela \
  --new /path/to/emela-v0.30.0/target/release/emela \
  --old-label v0.29.3 --new-label v0.30.0 --rounds 5 --target-ms 350
```
