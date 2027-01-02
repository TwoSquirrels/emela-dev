# Emela 開発・仕様・エコシステムメモ

このファイルは、Emela および関連リポジトリーの開発作業（`emela-lang/x` のパッケージ開発、`emela-lang/spec` への提案・相談、リポジトリー全体の進捗、他言語から得たツール・設計面の参考知見など）をセッション横断で引き継ぐための作業メモである。性能調査・ベンチマーク・最適化に関するメモは [perf.md](perf.md) に分けている。

## 現在の作業方針とワークツリー（2027/01/03）

- **`emela-lang/emela` 本体への新規 PR は一時休止中**: ライセンス改訂（`#1810`・`#1816`: `Apache-2.0 WITH LLVM-exception` ＋ `Apache-2.0 OR 0BSD` ＋ Unicode-3.0 の扱い）と collaborator 追加が整うまで待つ方針。再開後に [fork PR #3](https://github.com/TwoSquirrels/emela/pull/3)（ベンチマークハーネス修正）の上流提出や本体側の開発タスクを再開する。
- **現在の主戦場は `emela-lang/x`（2 worktree 体制）**:
  - `x/`（`main` `4ebc86c`、`origin` = `git@github.com:TwoSquirrels/emela-x.git`、`upstream` = `https://github.com/emela-lang/x.git`）と `x-2/`（`4ebc86c`、detached HEAD）をセットアップ済み（[setup.sh](../setup.sh) と [.gitignore](../.gitignore) にも反映済み）。

## `emela-lang/x` 開発計画

### `x/math` の拡充（最優先・4 本の個別 PR）

`x/math/README.md` の「今後」に明記されている 4 領域をそれぞれ独立した PR で実装する。`x#82` へ方針補足コメントを投稿済みで、`x/`（`feat/math-hypot`）と `x-2/`（`feat/math-remainder`）の 2 並列で実装中。

1. `hypot(x, y)`
   - FreeBSD `e_hypot.c` は最大誤差 1.21 ulp（Zimmermann 誤差表）で弱く、ホスト `Math.hypot` も Node 26.15.1 と Bun 1.5.0 で結果が異なるため不採用。
   - 純 Emela の Exact residual 方式（Dekker 積＋中点厳密判定＋非正規化数丸め、0.5 ulp / correctly rounded）を採用する。結果が数学的に一意に固定されるため、将来の `Float.sqrt`（`spec#44`）・`Float.to_bits`（`spec#45`）・`Float.fma`（`spec#162`）やコンパイラ最適化で出力ビットを変えずに高速化できる。
   - `spec#44` で `core` から外れた経緯を踏まえ、ベクトルノルムではなく `atan2` と対になる 2 次元スカラー関数として位置づけ、`hypot(±∞, NaN) == +∞` の例外規則を明記する（3D 向けの入れ子 `hypot(hypot(x, y), z)` は順序依存・丸め誤差が出るため推奨しない）。
2. 剰余（`remainder(x, y)`）
   - Emela の `Float %` が仕様上すでに exact な `fmod` のため `fmod` は追加せず、README で `%` の仕様を補足する。
   - IEEE 754 最近接偶数丸め剰余を `Math.remainder` として、CPython 方式（`%` の上に約 10 行・0 ulp / exact・ビット操作不要）で実装する。
   - v0.29.2 の WASM では `%` にバグがあり `emela#1385`（v0.30.0）で修正されたため、`Pome.toml` の `emela` 下限を `0.30.0` に引き上げる。
   - 浮動小数点の floored / Euclidean 剰余（`rem_euclid` 等）は負の極小値で `r == |y|` に丸まり不変条件が破綻するため見送り、整数側は `core`（`spec#208`）で扱う。
3. 誤差関数（`erf` / `erfc`）
4. ガンマ関数（`tgamma` / `lgamma`）

- **品質基準**: 純粋 Emela の IEEE 754 binary64 演算だけで書き、JS / WASM / native（`EMELA_CC_ARGS="-O3"` 込み）でビット単位完全一致を保証する。参照実装由来のコードには各ファイル先頭に著作権表示を載せ、MPFR / mpmath（1300〜1600 bit）や厳密整数検証で精度と特別値（±0・±∞・NaN・非正規化数・オーバーフロー／アンダーフロー境界）をテストする。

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

`iyi`（`iyilang/iyi`）・`anomalyco/blood`（`blood-lang.org`）・`Lyren`（`lyren-lang/lyren`、`ubugeeei` 氏中心）・`Lisette`（`ivov/lisette`）・`Dewdrop`（`dewdrop.sh`）・`jkindrix/blood`・`Nax`（旧 Nature）の一次資料を確認し、Emela のツール・検証・言語設計に活かせそうな要素と反面教師を整理したメモ。

- **コンパイルエラー品質のブラインド AI 評価・修復ベンチマーク（`Lyren` `qy/error/`・`$lyren-error-quality`）**: 実戦の誤り事例に対し、別コンテキストの軽量モデルを「修復者（1 回で迂回せず直せるか）」と「ブラインド審査員（もっともらしい誤メッセージより正しいメッセージに高得点がつくか）」に分けて診断メッセージと採点ルーブリック自体を反復改善する仕組み。「AI への最大のハーネス」を掲げる Emela の診断品質（例: `Int.MAX` の 5 連エラー解消や `help:` の有効性）を定量評価・回帰防止する手法として特に相性がよい。
- **仕様ルール ID とテスト証拠の自動対応表（`Lyren` `.x/coverage.md`・`rules.files`・`laws.lyr`）**: 仕様ルールごとに「受理ケース」「拒否ケース」「通過したステージ（parser / checker / evaluator / native）」を自動集計し、未対応・スキップ・タイムアウトを合格・拒否と混ぜず可視化しつつ下限を CI で守る仕組み。不変のセクション名を持つ Emela の `spec/` と 3 ターゲット（JS / WASM / native）テストの網羅性管理に応用しやすい。
- **「証拠の範囲」と「独立した期待値」の規律（`Lyren` `.github/ENGINEERING.md`・`37-rejected.md`）**: スナップショット再生成だけの循環検証を禁じ、ルール・実装・期待値を同時に変える場合は独立した根拠（手計算・別モデル・公開テストベクター等）を要求する原則や、却下案を理由付きで残す運用は、AI 協働開発の品質担保としてそのまま参考になる。
- **決定論的アロケーション上限テスト・資源契約（`anomalyco/blood` `@budget(max_heap_allocs: 0)`、`Lyren` `31-cost.md` `lyr cost`）**: 実行時間ベンチマークの CI 揺れと無縁に、Perceus RC の in-place 再利用崩れや意図しないヒープ確保をテスト失敗（トラップ）として即検知できる。`Lyren` の `requests`（確保回数）・`live`（ピーク）・`retained`（残存）・`stops`（中断点）を分離する整理や、未使用ランタイム宣言を lexing 前に削るトリミングも Emela のベンチマーク・出力サイズ改善の参考になる。
- **エフェクト駆動のカオステスト（`iyi test --chaos=SEED`）とモデル検査・ミューテーション検査（`anomalyco/blood` `pkg/verify` / `verify.breaks`）**: Emela の協調的 `Std.Task` はスケジューラー差し替えでシード付き実行順揺らしを入れやすく、不変データ中心のため有限状態 BFS や空虚テスト検知とも相性がよい。
- **分割コンパイル・純粋テストキャッシュ（`iyi` `.iyimod` インターフェース分離・`test --affected`、`anomalyco/blood` 定義単位ストア）**: Emela は `uses` からホスト副作用なしの純粋テストを静的に 100% 判定でき、公開境界の型・`fails`・`uses` ハッシュによる early cutoff は `spec#199` やセルフホスト後のテスト高速化に直結する。`Lisette` のプロジェクト横断・パッケージ単位遅延デコード stdlib キャッシュも参考になる。
- **AI 向け診断・高密度コンテキスト・リポジトリ衛生（`iyi` `check -f json` の `suggested_edit` / `mod context --json`、`jkindrix/blood` `KNOWN_LIMITATIONS.md` / `GAP-*` / `./tools/health.sh`）**: Emela 既存の `emela compiler` JSON への `suggested_edit` 追加、`emela doc` の公開シグネチャ＋エフェクト行だけの高密度出力、および `#1807` 再発防止のドキュメント乖離自動検知として低コストに取り入れられる。
- **中長期・検証系（`Dewdrop` `proof_opt_bridge`、`Lisette` `bindgen`）**: 検証済み事実（区間・配列長等）をオプティマイザへ橋渡しして境界チェック等を削る設計や、FFI 境界の自動生成＋補足オーバーライドは中長期の参考になる。
- **「意味を変えないリファクタリング耐性」とエフェクト過密への対策（`Lyren` レビュー: [mizchi 氏の Gist](https://gist.github.com/mizchi/f1089293fbd5214f082986dd8b902556)、2026/12/30）**: 式を変数に束縛する・条件を関数に切り出すだけで型推論や証明が崩れる問題（Emela でも無名関数束縛の型推論や `Array.set` の in-place 崩れが同根）を品質指標に含める視点、およびエフェクト列が長大化した際の「別名」「どの呼び出し由来の伝播かの可視化」「公開 API と内部関数の注釈使い分け」は Emela でもそのまま活きる。また「高度な型システムのために利用者がコンパイラーの内部事情を知る必要が出る」懸念は、Emela が `[intro.layers]` で所有権・依存型・`alloc`/`oom`/`diverge` を日常層から外している設計判断の裏付けにもなる。
- **反面教師・意図的な線引き**: `jkindrix/blood` の `setjmp`/`longjmp` エフェクト実装（8 バイト超の値が `resume` を跨げずジェネレーターも詰む → Emela の状態機械/CPS 路線を維持）、`Nax` の `.n`（GC）/ `.x`（手動 `deinit`）二重モード（エコシステム分断 → Perceus 単一モデルを維持）。また `Lyren` は所有権・借用・依存型・Cubical paths に加えて「借用がエフェクトや `fail` 境界を跨ぐ際の複雑な領域規則」まで抱えるシステム言語路線であり、Emela の `[intro.layers]`（日常層にメモリー都合や証明を押し付けない方針）とは一線を画すため、言語コアではなくツール・検証・診断評価の仕組みを取り入れるのが妥当。
