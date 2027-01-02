# Emela 性能調査・計測メモ

このファイルは、Emela の全ターゲット（JS / WASM / native）を対象とした性能改善の現在地、判断軸、実コード観察、設計調査の結論、棄却した仮説の教訓をまとめた作業メモである。

## 現在の最適化方針（v0 期）

- **「素直な書き方がそのまま最適解になる」土台を優先する**: マイクロベンチマークの倍率自体より、不自然な迂回（`Array.set` を避けて `List`、`Int64` を避けて `(Int, Int)` ペア、`String.append` を避けて逆順 `List` → `reverse` 等）を書かずに済む状態を作る。
- **v0 だからこそ「中身の互換性を保てないレベル」の刷新に踏み込む**: v1 で ABI やランタイム表現が固まった後では触りにくい値表現・呼び出し規約レベルの改善を優先する。一方、まだ流動期のため `skills/emela-write/SKILL.md` や仕様（`[diag]`）絡みの新規 `emela lint` に個別最適化の事情を急いで書き足すことは避ける。
- **大型 PR を待ちすぎず衝突上等で進める**: 上流の `#1641` のように大きい PR が開いている時期でも、価値の高い改善は 2 ワークツリー並列で先に進め、マージ後にリベースで吸収する（競合しうる PR 番号は PR 本文に明記する）。なお直近マージ PR（bot 除く 72 本）の 22% が 1,000 行超、`perf` PR も中央値 766 行・最大 3.2 万行と大きめの PR が普通なので、サイズを恐れて不自然に細切れにせず責務のまとまりで切る。
- **用途別に「本当に速度・メモリーで困る場所」を見極める**:
  - **フロントエンド / UI（Calyx 等）**: 60〜120fps（8〜16 ms）のフレーム予算と初回ロード制約があり、純粋な実行速度・割り当て（GC 停止によるコマ落ち）・JS バンドルサイズに最もシビア。主なボトルネックは ① 大量リストの構築・部分更新・フィルタ/ソート、② 仮想ツリーの再構築・差分計算（`enum`・`List`・`String` 比較・イベントクロージャー大量生成）、③ 高頻度イベント（入力・スクロール・ドラッグ等）ごとの `with`/`handler`/`State`/`Task` 起動コストと一時割り当て、④ リアクティブ依存グラフ（Signal 伝播・`Map`/`Set`・`dyn handler`）、⑤ 初回ロードの JS バンドルサイズ・ツリーシェイク、⑥ インクリメンタル検索や入力処理での `String`（書記素）操作。
  - **Web バックエンド / エッジ（Workers 等）**: 普通の CRUD は大半が I/O 待ちのため、純粋な CPU 速度より**メモリー使用量（OOM / Workers 128 MB 上限 / 小メモリコンテナの密度）**が先に効きやすい。特に ① アイドル時の常駐メモリー（ベースライン RSS と、高負荷ピーク後に解放されて戻るか）、② 多数同時接続・待機中の `Task` / ファイバー 1 本あたりの常駐メモリー、③ ペイロード変換や不変データ更新（中間 `List`・`Dynamic`・`Bytes.to_list`・非一意コピー）による一時ピーク RSS、④ 元バッファのピン留めやリークが重要。速度面では ⑤ 単一スレッドのイベントループを詰まらせる入口・出口処理、⑥ 高 RPS でのリクエストあたり固定コスト（`with`/`handler`/`Task` 起動）、⑦ 認証・ハッシュ・バイナリ処理、⑧ O(n²) 等のオーダー劣化の崖が効く。
  - **CLI / 開発ツール（パーサー・フォーマッター・Linter 等）**: テキスト走査・AST・`Map`・文字列構築が体感待ち時間に直結する。
  - **ゲーム / リアルタイムシミュレーション（60〜120fps）**: 平均速度以上にフレーム時間の上限（p99 / コマ落ち無し）が厳格。① キャッシュ局所性（ECS / SoA 連続配置・インライン化、`Float` が f64 のみによる帯域 2 倍）、② 毎フレームの一時データ割り当て・解放（フレームアリーナ不在による大量 RC `alloc`/`drop` や連鎖解放スパイク、JS の GC 停止）、③ 大量 `Array.get`/`set` での in-place 更新保証・境界チェック・`Option` 非ボックス化、④ `Vec3`/`AABB` 等の小値型の多値返し・非ボックス受け渡し、⑤ 描画・音声等の C/GPU 境界への連続バッファ受け渡し（現状 `Array` の `@external` 非対応 E5204）がネックになる。
  - **その他の汎用用途**: ① **バッチ / ETL・ログ集計**（`Generator` 等による定数メモリーのストリーミング、`Map` 大規模集計）、② **常駐デーモン / LSP / デスクトップアプリ**（差分再計算・長時間稼働でのリークゼロ・古い解析 `Task` のキャンセル）、③ **WASM プラグイン / サンドボックス拡張**（`.wasm` サイズ・インスタンス化時間・線形メモリー最小化）、④ **競技プログラミング / アルゴリズム**（DP やグラフ探索での `Array` in-place 更新・末尾再帰・高速標準入力）、⑤ **スクリプト / 自動化**（`emela run` のコンパイル＋起動時間）、⑥ **プロトコル中継 / ブローカー**（`Bytes` 走査・`Queue`/`Semaphore` バックプレッシャー・同時接続メモリー）。
- **公式ベンチマーク設計の軸（CI 時間・過適合回避 × AI による原因切り分け）**: 原因の特定自体はプロファイラーと生成コードを AI に読ませれば十分できるため、1 機能 1 問のマイクロベンチを量産して CI 時間や過適合リスクを増やすより、少数の自然な複合ミニアプリに重要要素を同居させる方針を優先する。

## 計測環境とベンチマーク資産

- 公式継続ベンチマーク: `emela/benchmark/`（2026/12/27 `#1347` で追加。`main` push ごとに `.github/workflows/bench.yml` が `run.py --bmf bmf.json` を回して Bencher へ送信）。現時点は `empty` / `binary-trees` / `fannkuch-redux` / `n-body` の 4 問（C・JS・Emela 対照、全問約 1 分）のみで、実用処理や `effect` / `handler` / `Task` 系は未収録。
  - **現行ハーネス（`run.py` / `bench.yml`）の重大欠陥（2027/01/01 実測確認、詳細調査・2 ステップ再設計計画: [reports/benchmark-redesign-research.md](reports/benchmark-redesign-research.md)）**: ① native 全系列の `peak-memory` が Python 親プロセスの RSS（約 19 MB）を継承して塗りつぶされている（実体は `empty` 1.6 MB・`binary-trees 16` 5.8 MB）、② JS の `artifact-size` が `main.mjs` 単体（全体の約 3%、3.8 KB）しか測らずランタイム等（計 116 KB）を落としている、③ GitHub Actions 共有ランナーの CPU 機種差で同一コードの A/A 比較でも `latency` 38%・`vs-c` 最大 23.5% ブレる（`--testbed` に CPU 機種を含めていないため混在）。④ `build-time`・C/JS 対照・`vs-js`・全サイズ比率・`with Process()` ベースライン・決定論的 `-DEMELA_ALLOC_STATS` が未送信。⑤ `binary-trees` は Emela の `Node(Empty, Empty)` 静的共有で C より割当数が半減している。⑥ `emela_runtime.c` の `em_bins` は `munmap`/`madvise` を持たずピーク後メモリーを保持し続ける。
- 実用クロス言語ベンチマーク: [realworld-bench/](realworld-bench/)（4 つの実用シナリオを Emela・Rust・Go・Kotlin・TS・Python・Gleam・MoonBit の 8 言語・18 ランタイムで比較。レポート: [reports/v0.30.0-realworld-crosslang.md](reports/v0.30.0-realworld-crosslang.md)）
- ベンチマーク本体: [bench/src/main.emel](bench/src/main.emel)（15 種の同期・純粋計算系ワークロードを 1 バイナリーに収録。引数で種目と反復回数を受け取るため `ceval` で畳まれない）
- バージョン比較ランナー: [bench/compare_versions.py](bench/compare_versions.py)（新旧 2 つの `emela` CLI で交互実行・起動時間差引・出力サイズ・`-DEMELA_ALLOC_STATS` を一括計測）
- 起動時間差引ランナー: [bench/profile_all.py](bench/profile_all.py)（`time.monotonic_ns()` を使用。WSL2 は Wall Clock が約 30 秒おきに数秒前後するため常に Monotonic Clock で計測する）
- 深掘りプロファイラー: [bench/deep_profile.py](bench/deep_profile.py)（native の `-DEMELA_ALLOC_STATS` ヒープ割り当て統計と Node.js の `--cpu-prof` ホットスポット集計）
- ツール環境: `node` v26.15.1、`bun` 1.5.0・`hyperfine` 2.0.0・`wasmtime` 52.0.1（[mise.toml](mise.toml)）、`rustc` / `cargo` 1.98.0、`gcc` 14.2.0、`clang` 18.1.3、Intel Core 7 240H（WSL2）
- コンパイル時間メモ（release、`bench/` 464 行＋std）: `check` 114 ms、`build --target js` 165 ms、`build --target wasm` 205 ms、`build --target native` 6,065 ms（約 96% が `gcc` による `emela_runtime.c` コンパイル）。

## 現在の進捗（2027/01/03）

### 進行中の作業方針（Emela 本体 PR 一時休止 → `emela-lang/x` 優先）

- **`emela-lang/emela` 本体への新規 PR は一時休止中**: ライセンス改訂（`#1810`・`#1816`: `Apache-2.0 WITH LLVM-exception` ＋ `Apache-2.0 OR 0BSD` ＋ Unicode-3.0 扱い）と collaborator 追加が整うまで待つ方針。再開後に [fork PR #3](https://github.com/TwoSquirrels/emela/pull/3) の上流提出・ベンチマーク Step 2・023 `Ways` 二分木のプロファイル等を再開する。
- **`emela-lang/x` の 2 worktree 体制で `x/math` を進める**:
  - `x/`（`main` `4ebc86c`、`origin` = `git@github.com:TwoSquirrels/emela-x.git`、`upstream` = `https://github.com/emela-lang/x.git`）と `x-2/`（`4ebc86c`、detached HEAD）をセットアップ済み（`.gitignore` にも `/x-2/` 追加済み）。
  - **次の実装予定（それぞれ別 PR）**: `x/math/README.md` の「今後」に明記されている 4 領域（① `hypot`、② 剰余 `fmod` / `remainder`、③ 誤差関数 `erf` / `erfc`、④ ガンマ関数 `tgamma` / `lgamma`）をまず `x/`（`hypot`）と `x-2/`（剰余）から 2 並列で進める。
  - **`x/math` の品質基準**: 純粋 Emela の IEEE 754 binary64 演算だけで書き、JS / WASM / native（`-O3` 込み）でビット単位完全一致を保証する。FreeBSD `msun`（`e_hypot.c` 等）由来で各ファイル先頭に著作権表示を載せ、MPFR / mpmath 高精度基準値との ulp 誤差・特別値（±0・±∞・NaN・非正規化数）をテストする。
  - **その後の `x` 優先順**: 整数系 `gcd` / `lcm` / `isqrt`（`Math.Numeric` の `Integral` trait＋ジェネリクス案、`x#82` 反応待ち）→ `deque`（2 本 `List`、`x#84`）・`heap`（Leftist/Pairing ヒープ、`x#83`）・`prng`（`x#86`）→ `bigint`（`spec#131` の JS in-place `Array` と `spec#208` の `leading_zeros` 整備後の方が二度手間が少ない、`x#85`）。

### Open PR（Ready、`#1641`・`#1766` 込み `252dc5eb5` ベース）

- **`#1777`（`emela-2/`、`perf/lir-multi-value-return`、Resolves `#1609`）**: LIR 複数結果基盤（`Function::results`・`Term::Return(Vec<Operand>)`・`Stmt::Let::dsts`）＋ `multi_return` パス（既定上限 2 語）。`#1641` 上で WASM 参照入りレコード 2.17x、`bytes_codec` 割り当て −17%（1.08x / 1.09x）、mostly-`None` 木探索 8,002 → 2、コードサイズ縮小（C −0.07% / WASM −0.14% / ベンチバイナリー −1.0%）。CI・CodeRabbit・独立 Gemini レビューすべて緑、`MERGEABLE` でレビュー待ち。
- **[fork PR #3](https://github.com/TwoSquirrels/emela/pull/3)（`emela/`、`bench/problems-and-policy`、Draft）**: ベンチマークハーネス修正（`launch.c` による `peak-memory` 親 RSS 汚染修正、JS 全 `.mjs` 合計 `artifact-size`、CPU モデル別 Bencher `--testbed`、`-DEMELA_ALLOC_STATS` の `allocations`、`build-time`・C/JS 対照・`vs-js`・`empty-process`・C なし問題対応・`benchmark/README.md` 更新）。上流のライセンス改訂・collaborator 追加後に上流へ提出予定。

### 上流の直近状況

- 統合最適化 PR `#1641` および scheduler 最適化 `#1766`（`cell_fields`・`tail_suspend`・`EnumDef::is_mutable`）が `upstream/main` へマージ済み。
- **v0.30.0（Alice）リリース済み**（2026/12/31、`3c45233eb`）。`v0.29.3` → `v0.30.0` の全体比較（15 種目＋実用 4 シナリオ）は [reports/v0.30.0-runtime-perf.md](reports/v0.30.0-runtime-perf.md) に、実用 4 シナリオの 8 言語比較は [reports/v0.30.0-realworld-crosslang.md](reports/v0.30.0-realworld-crosslang.md) に記録済み。`v0.30.0` 後、IR 構成の整理・見直し期間に入る予定。
- **既存 `emela-lang/spec` 提案（重複起票回避メモ）**: `spec#44`/`#47`（`Float.sqrt`・数学マイルストーン）、`spec#45`（IEEE ビット列）、`spec#131`（`Array.generate` / `Array.swap` / JS in-place）、`spec#159`（`Array.update` + ネスト O(1)）、`spec#160`/`#166`（optimization remarks）、`spec#162`（`Float.fma`）、`spec#163`（`Std.Array2d`）、`spec#165`（`Std.HashMap`/`HashSet`）、`spec#194`（`newable-handler`）。
- **設計メモ: `Option` / `None` とニッチ最適化**: `None` 自体は全 3 ターゲットで既に静的シングルトンで確保ゼロ（C `EM_NONE`、JS `$None`、WASM 静的 `None`）。実際に確保が残るのは `Some(x)` 側で、参照型 `Option[Ref]` はニッチ最適化（`None = NULL`、`Some(ptr) = ptr`）で `#1777` 無しでも 1 語化でき、スカラー型 `Option[Int]` やタプル `(A, B)` は `#1777` の多値返しでゼロ確保化できる（独立・補完関係）。JS は空リスト `[]` が `null` のため `None = null` は衝突し、`$None` シングルトンを番兵にする（`#1741`）。
- 次の設計潮流: UI（Calyx / antiwebui-emelx）絡みで、`Task` 起動コスト（`Task.race` の 3 fiber → 1 fiber 化や未使用 `suspend fn` によるファイバー生成問題）、`spec#194`、RC ＋ 部分的循環参照 GC（静的解析での対象絞り込み）が活発に議論されている。

### マージ済み PR（12 本）

| PR | 内容 | 主な効果 |
| --- | --- | --- |
| `#1223` | JS `$scmp` ゼロアロケーション化 | Node `map_str` 3.01x / `array_sort_str` 1.67x、Bun 1.95x / 1.62x |
| `#1311` | `Std.Json` / `Std.Dynamic.Number` UTF-8 `Bytes` 直接走査 ＋ JS 16B ASCII 高速パス | `json_roundtrip` 3.0〜6.5x、API ペイロード 3.7〜17.5x、割り当て -85〜95% |
| `#1345` | Core IR `loop::split_vars` 直積型（タプル・レコード）一般化 ＋ `loop_inits` 借用解除 | JS レコードループ 4〜5x、`(Array, Int)` 全ターゲット大幅高速化 |
| `#1377` | `Std.Map.union` WBT `split` / `link` 結合化 | 互いに素 178〜424x、大＋小 34〜113x、割り当て -70〜99% |
| `#1431` | LIR 参照フィールド SRA ＋ フィールド読み出し巻き上げ（`field_reads.rs`） | Record `Array.set` 51〜111x、`list_ops` 1.49〜1.88x、割り当て -51% |
| `#1473` | `effect.rs` の `Expr::Concat` 非組み込み `Show` 修正 | `#1471` 修正 |
| `#1607` | JS フィールドなしコンストラクター・`[]`・enum の `$eq` 回避 | テスト群の `$eq` 呼出約 85% 置換、enum 比較 Node 16x / Bun 17x |
| `#1608` | Core IR `fails` 透過 4 規則（`δ` 単相化前のみ・`β`・`escape` 消去・O(n log n) `sink`） | `recover` 1.79〜2.00x、`index` 1.10〜2.89x、全体サイズ縮小 |
| `#1615` | 決定可能な `escape` 本体内のガード節 `Never` 枝持ち上げ | ガード節連続・小検証関数 Node/WASM 1.13〜1.18x、サイズ縮小 |
| `#1620` | JS `linear_arrays` の `let`・分岐・出口 `let` 拡張（`InPlace::Flag` 保護） | `#1447` 解決、40k 回 `Array.set` ループ O(n²) → O(n)（Node 10,400x / Bun 12,500x） |
| `#1624` | LIR 共有解析 `owned_append` ＋ native / WASM の 2 項 `String.append`・3 項以上 `Concat` in-place 成長 | 200k 回 3 項補間: C 36.7 s → 11.2 ms（3,280x）、WASM 8.7 s → 20.8 ms（420x） |
| `#1776` | `Std.Bytes` hex・Base64 変換の配列化 ＋ 非公開 `Bytes.from_array`（上限超過時 `panic`） | `#1641` 上で `bytes_codec` 3.3〜8.3x、native 割り当て −99.96%、ピークメモリー 1/2〜1/4、全ターゲットサイズ縮小 |

### 起票済み Open Issue

- `#1609`: LIR 参照込み直積型・`Option` の非ボックス多値返し（`#1777` で実装・レビュー待ち）
- `#1610`: コンストラクター末尾自己再帰の 1 パスループ化（TRMC）
- `#1739`: JS ローカルに閉じたタプル・レコードの割り当て削減（JS 向け SRA）
- `#1740`: JS 関数・ループ内で閉じた `Int64` の 32-bit 整数ペア化（`BigInt` 回避）
- `#1741`: JS `Option[T]`・フィールドなし enum の非ボックス表現
- `#1807`: ドキュメント全般（`docs/`・`README.md` 等）の作業メモ混入・事実矛盾・古い記述の棚卸し報告
- `#1446`・`#1448`、`spec#101`、`spec#198`（文字列・数値変換 API 整理）、`spec#199`（ビルドキャッシュ・分割コンパイルと `[target.native.cc]` 仕様整理）、`spec#203`（`Std.Command` 拡張相談）、`spec#205`（`List` 不足 API 整理）、`spec#206`（`Std.Array` 不足 API 整理）、`spec#207`（`Std.Map` / `Std.Set` 不足 API 整理）、`spec#208`（数値型 `core` 不足 API 整理）、`x#82`（`math` 拡充）・`x#83`（`heap`）・`x#84`（`deque`）・`x#85`（`bigint`）・`x#86`（`prng`）

## 実コード観察から見えたイディオムのギャップと優先順位

`emela-selfhost`（16,598 行、v0.20.1 ベース）と現行仕様の `x/`（13,134 行）を横断観察して得た知見。既存コードの統計だけを見ると「昔遅かったから避けられた書き方」が過小評価される生存者バイアスが働くため、**改善候補を探すときは「既存コードの頻出形」と「不自然な迂回の痕跡から逆算される本来素直に書きたい形」の両方を見る**。

- **タプル返し `(val, next_state)`（ほぼ全件が参照込み・過半数が `fails` 付き）が骨格**: テスト除外で `emela-selfhost` 154 件・`x/` 80 件のうち、全スカラーのタプルはそれぞれ 2 件・1 件のみ（スカラー限定アンボックスはほぼ当たらない）。過半数が `fails` 付き（`selfhost` 84/129、`x/` 45/72）。現行スタイルでは `..st)` 更新（`x/` で 2 件）より小さなレコードの再構築が主流。
- **テキスト走査が `List[String]`（1 文字 = 1 `String`）になりがち**: `x/json`・`x/toml`・`x/yaml` がいずれも `s.code_points().filter_map(String.from_code_point)` から始めており、C では 1 文字ごとにリストセル＋`String`＋`Some` が発生。YAML の `is_indicator` のように 1 文字ごとに `"…".chars().any(…)` を再評価する形もある。
- **過去の性能への思い込みによる不自然な迂回**: `x/jwt` は JS の `Array.set` コピー回避で多倍長整数を `List` で持ち、`x/hash` は JS の `BigInt` 回避で `Int64` を `(Int, Int)` ペアに割って約 60% の時間をペア生成に費やしている。文字列構築も O(n²) 警戒で逆順 `List` 積み → `List.reverse` → `concat` が主流だった。
- **AI が自然と踏みやすい崖**: ループ内での `acc.append([x])`（O(n²)、`Request.add_header` や `x/sql` に既出）、前置補間 `"#{x},#{acc}"`（O(n²)）、ループ内 `List.get(i)` / `List.length`、タプル再構築を伴う非末尾再帰（`span` 等、スタック消費）。
- **`Array` より `List`（特に捕捉付きラムダの `List.fold`）が圧倒的**: `selfhost` で `List.*` 580 回（`List.fold` 149、`List.reverse` 122、`List.flatten` 87、`List.append` 81、`List.map` 74）。`Option` と `fail` / `escape` / `with` も現行 `x/` では極めて高密度（`None` 333 / `Some` 285 / `with` 237 / `fail` 193 / `escape` 116）。
- **アルゴリズム記述で「本来素直に書きたい形」（生存者バイアスを外した目標）**: 状態変数が多い複雑なアルゴリズム（DP・Dijkstra・Union-Find・パーサーカーソル等）は `loop` での多引数バケツリレーより **局所 `scoped with` + `State`** の方が見通しがよく、単純な反復＋早期終了は **`for` + `Seq`（`break` 付き）** が素直。現状の都合でこれらを避けさせるのではなく、「ローカルに閉じた `State`（特に `State[Array[T]]` の `update`）を in-place ローカル変数へ落とす」「純粋な `for` / `Seq` をファイバー生成なしの通常ループへ融合する」ことを最適化の目標に据える。
- **典型 90 問（001〜030、v0.30.0）からの実戦フィードバック（詳細・構文/標準ライブラリ/診断の論点含む: [reports/v0.30.0-typical90-feedback.md](reports/v0.30.0-typical90-feedback.md)）**:
  - **native の実用速度と `Array.set` in-place**: 全 30 問が最大入力で 1 秒以内に完走（多くが `g++ -O2` 並み〜上回る）。`List.fold` 累積値・タプル・`opaque type`（`Dsu`）・更新直前読み出し・入れ子 `loop` で native の in-place 更新が効いており、004 では `State` を使う `dyn handler`（`Scanner`）の約 400 万回呼び出しも 1 秒未満に収まった。
  - **JS の `Array.set` 全体コピーによる O(n²) の崖**: 003（10 万頂点の隣接リスト構築＋BFS）で native 0.10〜0.15 s に対し JS **36.67 s**。`List.fold` の累積値や BFS タプル `(next, dist)` 経由の `Array.set` が現行 `linear_arrays` から漏れて毎回全体コピーになっている。既定ターゲットが JS のため影響が大きい。
  - **小さな `enum` 木の大量作り替え（023 `Ways` 二分木）**: native で配列版 0.84〜1.07 s に対し `enum` 木版 A が 19.64 s・版 C が **26.87 s**（約 20〜30 倍）。`skip` / `merge` / `place` での Perceus `reuse` 不発・補助関数 `vacant` / `king` による RC 増減・中間ノード生成が疑われており、実コードの好再現ケース（現行 `binary-trees` が木変換の `reuse` を測れていない裏付けでもある）。
  - **in-place 更新の可視性不足**: `Array[Array[Int]]` や `State[Array[T]]`、クロージャー捕捉で in-place になるかコードから分からないため、利用者が自衛で 1 次元平坦化やタプル引き回しへ逃げざるを得ない。
  - **その他プロファイル候補**: 009 偏角ソート（`Array.sort_by(Float.compare)` の関数値呼び出し）、030 ふるい（1,000 万要素への `Array.get` の `Option` / 境界検査）、017 Fenwick Tree（10 万タプルソート）。

### 今後の優先候補（v0.30.0 直後・新 IR 設計中を踏まえた整理）

**いま注力すべき領域（新 IR と衝突せず、v0 期にやる価値が高い）**:
1. **公式 `emela/benchmark/problems/` の拡充（実用＋`effect` / `handler` / `Task`）**: 既存 4 問は数値計算・再帰木のみで、Emela 最大の売りである `effect` / `with` / `dyn handler` / `Tasks` / `Queue` や実用データ処理が Bencher に一切映っていない。新 IR・Calyx・JS 最適化の共通の物差しを先に置く。
2. **JS ターゲットの値表現・実行モデル刷新（`emela-codegen-js`、新 IR 非干渉・Calyx 主戦場）**:
   - `realworld-bench` の Node / Bun プロファイル（2026/12/31 計測）で一次事実を確認済み：
     - `json_pipeline`: Node GC 37.5% / Bun は `Std_Map`（27.6%）＋ `Std.Dynamic.Number.to_int` の `BigInt`（約 20%、Node でも約 10%。32-bit `Int` 変換なのに `Int64` 経由）が主因。
     - `log_analyzer`: `$strsplit` 37.4%・GC 19.2%・`$iparse` 7.9%・`$trimRe` 7.7%。
     - `ast_eval`: `$bytesSlice`＋`$bytesDecodeValidUtf8` 27.4%（一時 `subarray` でコピー・ピン留め回避可）・`$bytesGet` 7.0%・`$eq` 5.9%。
     - `frame_codec`: `$bytesGetOr` 19.9%・`$bytesToList` 18.8%（native 割り当ての約 86% も `Bytes.to_list`）。
   - `#1739`（JS ローカル SRA）は既に Core IR の `project` + `loop::split_vars` が大半を解消済み（4 シナリオの `main.mjs` で `= [` は 7 箇所のみ。残るのは関数戻り値タプル `return [` 32 箇所、`Some` 42 箇所）。
   - `#1741`（JS `Option[T]` 非ボックス表現）は、`None` を `undefined` にすると `Option[()]` と衝突するが、既存 `$None` オブジェクト参照を sentinel にすれば `Option[()]` と衝突せず除外対象を `Option[Option[T]]` と型変数に絞れる。
   - **JS 起動ハーネス・ランタイムの到達ベース削減**: `main` が `suspend` / `fail` / `Args` 等を使わない単純プログラムでも、`Generator` スケジューラー・`uncaughtException` / `beforeExit`・`$Fail`・`emela.args` 等が一括出力される（最小 `print_line` が minify 後でも約 3.9 KB）。到達する機能だけ出すことで出力サイズ・起動時間・Workers バンドルサイズを削れる。
   - **仕様の厳密さ vs ターゲット素の API への落としやすさ（要考察・広めの問い）**: たとえば最小の `Console.print_line` が JS の `console.log` ではなく `EPIPE` 検出・同期書き込みラッパーになるように、ターゲット横断の厳密な仕様やエッジケース保証を各ターゲットのランタイムで吸収すると、生成コードのサイズ・読みやすさ・性能に継続的なコストがかかる。個別の `Std.Console` に閉じず、ランタイム・標準ライブラリ全体として「どの厳密さを仕様で保証し、どこを素のホスト API や設計側で折り合いをつけるか」を広い視野で見直す余地がある。
3. **`effect` / `handler` / `Task` の実行コスト削減**: JS の `with` 毎の `{ __proto__: ev }` 割り当て・ジェネレーター駆動、Calyx で問題化している `Task.race` の 3 fiber 生成や未使用 `suspend fn` によるファイバー化を、ベンチマーク実測とセットで解消する。
4. **小粒・即効の副菜枠（本丸と混同せず隙間で出荷）**: Core IR `Bytes.to_list` 融合（`Builtin::BytesToList` は登録済み、`bytes_fold` / `bytes_map_array` / `bytes_map`）、`Std.Dynamic.Number.to_int` の `Int` 化。

**新 IR 着地後に回すもの**:
- **`Option.or` の最終融合後展開 ＋ `#1641` の残りの穴埋め**（`#1777` と組み合わせて `map_int` / `map_str` の `Some` 削減）。
- **高階関数特化（`spec_ho`）の 32 個上限撤廃・`fails` / `suspend` ラムダ対応**。
- **型付き `Json.encode` / `Json.decode` 直接生成**（正常系だけ `Dynamic`・`Map` を迂回）。
- 逆に期待ほど実アプリに効きにくいもの: 数値系以外のさらなる `Array` 境界チェック/SIMD、スカラー限定アンボックス、`String` マッチの switch 化（C は長さ先頭比較で既に軽い）、native/WASM での単なる `List.reverse` 削減（TRMC の主価値はスタック安全性・JS・可読性）。

## 設計調査の結論メモ

- **`#1609`（多値返し ABI）vs `#1641`**: `#1641` は RC 後のバックエンドで型単位レイアウトを決めるため、`Option[T]`・クロージャー併用型（`List.fold` の `(Ctx, Code)` 等）・WASM レコード・`reuse::by_value` との不整合が構造的に残る。RC 前の LIR で N 結果を一級市民にする設計は、`#1641` の穴を埋めるだけでなく v0.30 後の IR 再設計の基準にもなる。
- **`Bytes` ゼロコピー・スライス化（`spec#161`）**: C / WASM では `Bytes` と `String` が同じ `EM_KIND_STRING` のため、`Bytes` だけビュー化すると `decode_valid_utf8`（現在 `dup` のみ）がコピーに退行して逆効果になる。また 1 MiB バッファの小さなスライスが元バッファをピン留めする問題（Java 7u6 が廃止した理由と同じ）もある。C / WASM のビューは IR 再設計で `String` と一体検討すべき。JS では一時 `subarray` による `decode_valid_utf8_range` がピン留め無し・spec 依存無しで 9〜11 倍と即効性が高い。
- **手続き間唯一所有（Core IR 共通化 vs LIR）— 保留メモ**: Core IR 側で手続き間の静的唯一所有（`Fresh` / `Unique` / `Shared` 要約＋不動点）を持てば、JS でも `linear_arrays` を超えて関数跨ぎの `Array.set`・レコード・`List`・`Map` の in-place 更新をゼロオーバーヘッドで解禁できる（同一型・同一コンストラクター再利用に限定し、Old Space ライトバリア退行は実測確認）。ただし LIR 側にも未実装設計メモ（`docs/ir-optimization-unique-design.md`、OQ8 で JS を別トラック扱い）があるため、二重実装を避けるために着手前に新 IR 側とすり合わせる（`#1807` と優先タスクが片づくまで保留）。

## 他言語（新興・AI 向け言語）から得た参考知見（一次確認済み）

`iyi`（`iyilang/iyi`）・`anomalyco/blood`（`blood-lang.org`）・`Lisette`（`ivov/lisette`）・`Dewdrop`（`dewdrop.sh`）・`jkindrix/blood`・`Nax`（旧 Nature）の一次資料を確認し、Emela に活かせそうな要素と反面教師を整理したメモ。

- **決定論的アロケーション上限テスト（`anomalyco/blood` `@budget(max_heap_allocs: 0)`）**: 実行時間ベンチマークの CI 揺れと無縁に、Perceus RC の in-place 再利用崩れや意図しないヒープ確保をテスト失敗（トラップ）として即検知できる。Emela 既存の `EMELA_LEAK_CHECK` / `-DEMELA_ALLOC_STATS` の延長で特に相性がよい。
- **エフェクト駆動のカオステスト（`iyi test --chaos=SEED`）とモデル検査・ミューテーション検査（`anomalyco/blood` `pkg/verify` / `verify.breaks`）**: Emela の協調的 `Std.Task` はスケジューラー差し替えでシード付き実行順揺らしを入れやすく、不変データ中心のため有限状態 BFS や空虚テスト検知とも相性がよい。
- **分割コンパイル・純粋テストキャッシュ（`iyi` `.iyimod` インターフェース分離・`test --affected`、`anomalyco/blood` 定義単位ストア）**: Emela は `uses` からホスト副作用なしの純粋テストを静的に 100% 判定でき、公開境界の型・`fails`・`uses` ハッシュによる early cutoff は `spec#199` やセルフホスト後のテスト高速化に直結する。`Lisette` のプロジェクト横断・パッケージ単位遅延デコード stdlib キャッシュも参考になる。
- **AI 向け診断・高密度コンテキスト・リポジトリ衛生（`iyi` `check -f json` の `suggested_edit` / `mod context --json`、`jkindrix/blood` `KNOWN_LIMITATIONS.md` / `GAP-*` / `./tools/health.sh`）**: Emela 既存の `emela compiler` JSON への `suggested_edit` 追加、`emela doc` の公開シグネチャ＋エフェクト行だけの高密度出力、および `#1807` 再発防止のドキュメント乖離自動検知として低コストに取り入れられる。
- **中長期・検証系（`Dewdrop` `proof_opt_bridge`、`Lisette` `bindgen`）**: 検証済み事実（区間・配列長等）をオプティマイザへ橋渡しして境界チェック等を削る設計や、FFI 境界の自動生成＋補足オーバーライドは中長期の参考になる。
- **反面教師**: `jkindrix/blood` の `setjmp`/`longjmp` エフェクト実装（8 バイト超の値が `resume` を跨げずジェネレーターも詰む → Emela の状態機械/CPS 路線を維持）、`Nax` の `.n`（GC）/ `.x`（手動 `deinit`）二重モード（エコシステム分断 → Perceus 単一モデルを維持）。

## 棄却・見送りした仮説と教訓

- **C ランタイム `em_alloc` インライン化・`em_desc` `ref_mask` 圧縮**: `-flto` 上限でも 0.97〜1.13x 止まり、インライン化は `.text` +6〜7% で 2% 基準超過かつ `vm_match` 0.86x 退行。`ref_mask` は `bytes_codec` 0.86x・`json_roundtrip` 0.93x 退行。
- **JS `$Fail` 側チャネル退避**: オラクル実測で Node 0.99x・Bun 0.99x（効果ゼロ）。V8 / JSC は稀な `instanceof $Fail` を既に最適化できている。
- **JS `$arrayMapRange` の `new Array(n)` → `[]`＋`push`（HOLEY 回避）**: オラクル実測で Node 0.82x・Bun 0.75x と大幅退行。再割り当てコストが HOLEY コストを上回る。
- **JS `$arraySize` / `$arrayLoadUnchecked` 単体インライン化**: V8 / JSC が既にクロスモジュールでインライン化しており 1.00〜1.06x 止まり。
- **LIR `opt::sink`（ガード非参照束縛の分岐内押し出し、[fork PR #2](https://github.com/TwoSquirrels/emela/pull/2)）**: `map_int` 1.19〜1.31x だが、本質は `insert_rc` の即時 `dup` と読み取り専用ループの非ボローに対する対症療法のため見送り。
- **LIR 読み取り専用ループ変数のボロー化（[fork PR #1](https://github.com/TwoSquirrels/emela/pull/1)）**: 無条件ボロー化すると唯一所有リストの LIFO セル再利用（`em_bins[2]`）と子要素の `rc == 1` が失われて `list_ops` が 0.79〜0.83x に退行するという重要な知見を得た。収益条件付きで 1.04〜1.10x 止まりのため見送り。

## 最新ベースライン（`v0.29.3` → `main` `2c0b94271`、2026/12/31 計測）

詳細は再現手順付きの [reports/v0.30.0-runtime-perf.md](reports/v0.30.0-runtime-perf.md) を参照。

- **汎用 11 ワークロード幾何平均**: native **2.32x**、WASM **2.33x**、Node.js **1.52x**、Bun **1.63x**（出力サイズ: native −6.4% / WASM −10.4% / JS −11.9%）。
- **特に大きい改善**: `json_roundtrip`（native 15.32x、割り当て −94.3%）、`bytes_codec`（native 15.32x、割り当て −99.97%）、`list_ops`（native 3.16x / WASM 3.39x、割り当て −80.4%）、`array_chain_fold`（Node 4.58x / Bun 3.28x、割り当て −99.7%）。
- **重点 4 パターン**: `string_concat_loop`（native 522.72x / WASM 52.15x）、`array_set_loop`（Bun 23.04x / Node 5.56x）、`map_union`（native 41.18x / WASM 16.93x）、`record_array_update`（native 12.89x / Bun 15.86x、割り当て −99.995%）。
- **実用 4 シナリオ `v0.29.3` → `v0.30.0`（[reports/v0.30.0-runtime-perf.md](reports/v0.30.0-runtime-perf.md)）**: 定常処理時間の幾何平均で native **4.65x**・WASM **3.28x**・Node.js **2.52x**・Bun **2.93x**（`json_pipeline` native 17.60x / 割り当て −95.9%、`frame_codec` native 4.94x / 割り当て −85.7%、`log_analyzer` 2.60x、`ast_eval` 2.08x）。
- **8 言語実用比較（[reports/v0.30.0-realworld-crosslang.md](reports/v0.30.0-realworld-crosslang.md)）**: Emela native は `json_pipeline` 8.28 ms・`log_analyzer` 14.67 ms・`ast_eval` 15.47 ms で Go / Rust / MoonBit native の 1.0〜1.6 倍帯・Kotlin 以上（バイナリー 350.5 KiB 最小）。一方、`frame_codec`（29.77 ms、Go/Rust 比 6.0〜7.2 倍）は `Std.Bytes` に `fold` がなく `Bytes.to_list |> List.fold` になったコスト、JS ターゲット（TS 比 Node 1.4〜8.6 倍 / Bun 1.5〜21.3 倍）は `#1739`・`#1741` の伸びしろが明確に表れた。
