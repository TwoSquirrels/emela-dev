# Emela 開発・仕様・エコシステムメモ

このファイルは、Emela および関連リポジトリーの開発作業（`emela-lang/x` のパッケージ開発、`emela-lang/spec` への提案・相談、リポジトリー全体の進捗、他言語から得たツール・設計面の参考知見など）をセッション横断で引き継ぐための作業メモである。性能調査・ベンチマーク・最適化に関するメモは [perf.md](perf.md) に分けている。

## 現在の作業方針とワークツリー（2027/01/03）

- **`emela-lang/emela` 本体への新規 PR は一時休止中**: ライセンス改訂（`#1810`・`#1816`: `Apache-2.0 WITH LLVM-exception` ＋ `Apache-2.0 OR 0BSD` ＋ Unicode-3.0 の扱い）と collaborator 追加が整うまで待つ方針。再開後に [fork PR #3](https://github.com/TwoSquirrels/emela/pull/3)（ベンチマークハーネス修正）の上流提出や本体側の開発タスクを再開する。
- **現在の主戦場は `emela-lang/x`（2 worktree 体制）**:
  - `x/`（`main` `4ebc86c`、`origin` = `git@github.com:TwoSquirrels/emela-x.git`、`upstream` = `https://github.com/emela-lang/x.git`）と `x-2/`（`4ebc86c`、detached HEAD）をセットアップ済み（[setup.sh](../setup.sh) と [.gitignore](../.gitignore) にも反映済み）。

## `emela-lang/x` 開発計画

### `x/math` の拡充（最優先・4 本の個別 PR）

`x/math/README.md` の「今後」に明記されている 4 領域をそれぞれ独立した PR で実装する。まず `x/`（`hypot`）と `x-2/`（剰余）の 2 並列で着手する。

1. `hypot(x, y)`
2. 剰余（`fmod` / `remainder`）
3. 誤差関数（`erf` / `erfc`）
4. ガンマ関数（`tgamma` / `lgamma`）

- **品質基準**: 純粋 Emela の IEEE 754 binary64 演算だけで書き、JS / WASM / native（`EMELA_CC_ARGS="-O3"` 込み）でビット単位完全一致を保証する。FreeBSD `msun`（`e_hypot.c`・`e_fmod.c`・`e_remainder.c` 等）由来で各ファイル先頭に著作権表示を載せ、MPFR / mpmath の高精度基準値（1300〜1600 bit）との ulp 誤差（1〜2 ulp）および特別値（±0・±∞・NaN・非正規化数・オーバーフロー／アンダーフロー境界）をテストする。

### その後の `emela-lang/x` パッケージ優先順

典型 90 問（001〜030）の実戦フィードバック（[v0.30.0-typical90-feedback.md](v0.30.0-typical90-feedback.md)）と `[lib.layers]`（`core` / `std` / `x` / 外部 Pome の仕分け）を踏まえた優先順。

1. **整数系 `math`（`gcd` / `lcm` / `isqrt`）**: `Math.Numeric` に `Integral` trait＋ジェネリクスで載せる案（`x#82` の反応待ち）。
2. **`deque`（`x#84`）・`heap`（`x#83`）・`prng`（`x#86`）**: いずれも純粋 Emela で現行仕様のまま素直に実装できる（2 本 `List` の両端キュー、Leftist / Pairing ヒープ、シード付き疑似乱数）。
3. **`bigint`（`x#85`）**: `spec#131`（JS in-place `Array`）と `spec#208`（`leading_zeros` 等のビット操作）が整ってから着手する方が二度手間が少ないため後回しにする旨を Issue に明記済み。

※ `dsu`・`fenwick`・`segtree`・`mint`・`bisect`・`bitset` 等は設計の好みが分かれる用途特化ライブラリーのため、`x` ではなく独立した外部 Pome 向きと判断している。

## 起票済み Open Issue（仕様・エコシステム・ドキュメント）

### `emela-lang/spec`

- `spec#198`: 文字列・数値変換 API 整理
- `spec#199`: ビルドキャッシュ・分割コンパイルと `[target.native.cc]` 仕様整理
- `spec#203`: `Std.Command` 拡張相談（ベンチマークランナーを Python から Emela へ書き直す前提も含む）
- `spec#205`: `List` の不足 API 整理（分割・集計・変換など）
- `spec#206`: `Std.Array` の不足 API 整理（高階関数・検索・要素アクセスなど）
- `spec#207`: `Std.Map` / `Std.Set` の不足 API 整理（集合演算・順序操作など）
- `spec#208`: 数値型（`Int` / `Int64` / `UInt*` / `Float`）の不足 API 整理（ビット操作・`checked_mul`・整数 `pow` など）

### `emela-lang/x`

- `x#82`: `math` への `hypot` や整数系関数（`gcd` / `lcm` / `isqrt`）の追加
- `x#83`: 優先度付きキュー（`heap`）パッケージの追加
- `x#84`: 純粋な両端キュー（`deque`）パッケージの追加
- `x#85`: 任意精度整数（`bigint`）パッケージの追加
- `x#86`: シード付き疑似乱数（`prng`）パッケージの追加

### `emela-lang/emela`

- `#1807`: ドキュメント全般（`docs/`・`README.md` 等）の作業メモ混入・事実矛盾・古い記述の棚卸し報告

### 既存 `emela-lang/spec` 提案（重複起票回避メモ）

- `spec#44` / `#47`: `Float.sqrt`・数学マイルストーン
- `spec#45`: IEEE ビット列
- `spec#131`: `Array.generate` / `Array.swap` / JS in-place
- `spec#159`: `Array.update` ＋ ネスト O(1)
- `spec#160` / `#166`: optimization remarks
- `spec#162`: `Float.fma`
- `spec#163`: `Std.Array2d`
- `spec#165`: `Std.HashMap` / `HashSet`
- `spec#194`: `newable-handler`

## 他言語（新興・AI 向け言語）から得た参考知見（一次確認済み）

`iyi`（`iyilang/iyi`）・`anomalyco/blood`（`blood-lang.org`）・`Lisette`（`ivov/lisette`）・`Dewdrop`（`dewdrop.sh`）・`jkindrix/blood`・`Nax`（旧 Nature）の一次資料を確認し、Emela のツール・検証・言語設計に活かせそうな要素と反面教師を整理したメモ。

- **決定論的アロケーション上限テスト（`anomalyco/blood` `@budget(max_heap_allocs: 0)`）**: 実行時間ベンチマークの CI 揺れと無縁に、Perceus RC の in-place 再利用崩れや意図しないヒープ確保をテスト失敗（トラップ）として即検知できる。Emela 既存の `EMELA_LEAK_CHECK` / `-DEMELA_ALLOC_STATS` の延長で特に相性がよい。
- **エフェクト駆動のカオステスト（`iyi test --chaos=SEED`）とモデル検査・ミューテーション検査（`anomalyco/blood` `pkg/verify` / `verify.breaks`）**: Emela の協調的 `Std.Task` はスケジューラー差し替えでシード付き実行順揺らしを入れやすく、不変データ中心のため有限状態 BFS や空虚テスト検知とも相性がよい。
- **分割コンパイル・純粋テストキャッシュ（`iyi` `.iyimod` インターフェース分離・`test --affected`、`anomalyco/blood` 定義単位ストア）**: Emela は `uses` からホスト副作用なしの純粋テストを静的に 100% 判定でき、公開境界の型・`fails`・`uses` ハッシュによる early cutoff は `spec#199` やセルフホスト後のテスト高速化に直結する。`Lisette` のプロジェクト横断・パッケージ単位遅延デコード stdlib キャッシュも参考になる。
- **AI 向け診断・高密度コンテキスト・リポジトリ衛生（`iyi` `check -f json` の `suggested_edit` / `mod context --json`、`jkindrix/blood` `KNOWN_LIMITATIONS.md` / `GAP-*` / `./tools/health.sh`）**: Emela 既存の `emela compiler` JSON への `suggested_edit` 追加、`emela doc` の公開シグネチャ＋エフェクト行だけの高密度出力、および `#1807` 再発防止のドキュメント乖離自動検知として低コストに取り入れられる。
- **中長期・検証系（`Dewdrop` `proof_opt_bridge`、`Lisette` `bindgen`）**: 検証済み事実（区間・配列長等）をオプティマイザへ橋渡しして境界チェック等を削る設計や、FFI 境界の自動生成＋補足オーバーライドは中長期の参考になる。
- **反面教師**: `jkindrix/blood` の `setjmp`/`longjmp` エフェクト実装（8 バイト超の値が `resume` を跨げずジェネレーターも詰む → Emela の状態機械/CPS 路線を維持）、`Nax` の `.n`（GC）/ `.x`（手動 `deinit`）二重モード（エコシステム分断 → Perceus 単一モデルを維持）。
