# Emela 公式ベンチマーク再設計：調査・実測・設計メモ

`emela/benchmark/`（Bencher 継続計測スイート）を刷新するための調査記録と設計案。Gemini による他言語スイート・方法論・コンパイラー最適化パスのホワイトボックス調査と、Claude（`Opus 5.6`）による Bencher 実データ分析・`run.py` 監査・Emela プロトタイプ実測を統合した。

事実の区別として、実測・一次コード確認済みは `[実測]`、見積もりは `[推定]` と記す。

## 要点（2 ステップの方針）

1. **Step 1（PR 1: ハーネス修正と指標整備）**: 現行 `run.py` / `bench.yml` には、native の `peak-memory` が Python 親 RSS で塗りつぶされる欠陥、JS の `artifact-size` が全体の約 97% を落とす欠陥、GitHub Actions の CPU 機種差が Bencher グラフを 38% 揺らす欠陥がある。問題追加より先にハーネスと指標定義を直す。
2. **Step 2（PR 2: スイート再構成 — 既存 3 問の見直し・刷新を含む）**: Emela はまだ v0 期（`benchmark/` 追加自体も 2026/12/27 `#1347`）のため、既存 3 問（`n-body`・`fannkuch-redux`・`binary-trees`）を「長期アンカー」として固定せず、v0 のうちに欠陥や偏りを解消した理想のスイートへ組み直す（旧版は並行期間を置いて退役）。CI の Measure ステップは現行約 50 秒から約 3 分以内に収める `[推定]`。

## 現行ハーネスと既存問題の実測監査

### ハーネス（`run.py` / `bench.yml`）の重大欠陥

- **native 全系列の `peak-memory` が壊れている `[実測]`**: Bencher 上で `empty`・`n-body`・`fannkuch-redux`・`binary-trees`（12/14/16）がいずれも 18.9〜19.2 MB を報告している。原因は `run.py` が Python 親プロセスから `os.wait4` を呼ぶため、fork 時に継承した Python 親の RSS がそのまま下限になっていること。親プロセスに 200 MB 乗せる実験で全 native が 216,652 KB に上昇し、`/usr/bin/time -f %M` 経由では `empty` 1,612 KB・`binary-trees` 16 で 5,764 KB になった。`empty/emela-wasm` も同様にマスクされている。修正には macOS でも動く小さなランチャープロセスが必要。
- **JS の `artifact-size` が生成コードの約 97% を見落としている `[実測]`**: `run.py` は `main.mjs` 単体しか測らないため、`binary-trees` は 3,775 B と報告されるが、出力ディレクトリの全 `.mjs` 合計は 116,337 B だった。既存の `artifact-size` はユーザーコード側として残すか、合計サイズを別 measure 名で追加する。
- **GitHub Actions の CPU 機種差が時間を支配している `[実測]`**: `Cargo.lock` のみ異なる直近 5 push（artifact-size 完全一致の実質 A/A 実行）を比較したところ、同一機種同士（Run 1 vs 4、Run 3 vs 5）は `latency` 中央値差 1.0〜2.0%・`vs-c` 差 0.5〜1.6%（最大 2.7%）に収まる一方、別機種間（Run 1 vs 3）では `latency` 差 37.7%・`vs-c` 差 11.0%（最大 23.5%）に達した。直近 40 回の `n-body` native も 101〜207 ms の間で少なくとも 4 階層に分かれている。`run.py` は CPU 名を取得しているのに Bencher の `--testbed` に含めていないため、異機種の結果が 1 本のグラフに混在している。

### ハーネスのその他の課題

- **起動時間差引の不一致**: `empty` は `fn main() {}` だが、全問題は `with Process()` を使い、追加ハンドラーとスケジューラーをリンクする（`#1322`）。`empty` は残しつつ、`with Process()` を使う第 2 ベースラインを足すのが望ましい。
- **未送信の重要指標**: `build-time`（計測済みだが BMF 未出力）、C と JS の対照レイテンシ、`emela-js` 向けの `vs-js`（JS codegen 改善には `vs-c` より直接的）、全サイズでの比率（現在は最大サイズのみのため、サイズ追加で過去比較が壊れる）、決定論的な `-DEMELA_ALLOC_STATS`（`emela-alloc-total`、通常ビルド無影響・ノイズ 0%）。
- **CI で無駄に走っている `c-fast`**: CI で毎回ビルド・実行されるが Bencher には送られていない。CI で `c-fast` を省けば、割り当て回数計測用の native 第 2 ビルド（1 問約 6 秒）のコストを相殺できる。

### 既存 3 問＋`empty` の評価とホワイトボックス分析

| 問題 | 測れているもの | 実測で分かった弱点・バイアス | 扱い |
| --- | --- | --- | --- |
| `n-body` | `Float`・小レコード配列 | `sqrt` の都合で WASM 欠落。配列 5 要素のみ。C 版は静的配列 `static body bodies[5]` への直接ポインタ更新で `malloc`・境界チェックゼロ | 維持（`Float.sqrt` 実装後に WASM 有効化。`-v2` 不要） |
| `fannkuch-redux` | `Array[Int]`・境界チェック | 配列 8〜10 要素のみ。完全一意ではなく `n=8` で 35,282 回配列コピーが発生 `[実測]` | 維持（大配列は別問題で補う） |
| `binary-trees` | 単純木割当・再帰 | サイズ 12 で C は `malloc` 674,478 回だが、Emela は `Node(Empty, Empty)` が 1 個の静的オブジェクトに畳まれ 334,510 回しか確保しない `[実測]`。`vs-c ≈ 0.17〜0.23` の一部は仕事量差 | 維持＋README に仕事量差を明記 |
| `empty` | 最小起動・ベースサイズ | `with Process()` のコストが映らない | 維持＋`with Process()` ベースラインを追加 |

**ホワイトボックス分析（既存 3 問が踏めていないコンパイラー最適化パス）`[実測]`**: `emela-core/src/opt/`・`emela-lir/src/opt/`・`emela-codegen-js/` を総点検したところ、既存 3 問は `handlers`、`suspension`、`spec_ho`、`fusion/*`、`reduce/escape`、`loop/split`、`closure_sra`、`cell_fields`/`cell_sra`、`tail_suspend`、`devirt`、`enum_sra`、`reuse`（`binary-trees` は構築と破棄のみで更新再利用がない）、`owned_append`、JS の `$eq`/`$scmp`/`{ __proto__: ev }` をほとんど踏めていない。また `emela_runtime.c` の小オブジェクト用フリーリスト `em_bins` は `munmap`/`madvise` を持たず、ピーク後に解放されたメモリーが OS に戻らない構造になっている `[実測]`。

## Emela が測るべき要素の網羅整理

### 用途別のボトルネック観点

- **フロントエンド / UI（Calyx 等）**: 60〜120fps（8〜16 ms）のフレーム予算と初回ロード制約。大量リストの部分更新・ソート・フィルタ、仮想ツリー差分（`enum`・`String` 比較・イベントクロージャー）、高頻度イベントでの `with`/`handler`/`State`/`Task` 起動と GC 停止、リアクティブ依存グラフ、JS バンドルサイズ。
- **Web バックエンド / エッジ（Workers 等）**: 純粋 CPU より**メモリー（アイドル時常駐 RSS・ピーク後の戻り・同時待機タスクのフットプリント・128 MB 上限）**が先に効きやすい。速度面では単一スレッドのイベントループを詰まらせる入口/出口処理（パース・検証・文字列生成）、高 RPS での固定コスト、認証/ハッシュ/バイナリ、O(n²) の崖。
- **CLI / LSP / コンパイラー・バッチ / ETL**: テキスト走査、AST、大規模 `Map`、エラー回復、差分再計算、定数メモリーのストリーミング（`Generator`）、多モジュール時のコンパイル時間。
- **ゲーム / 競技プログラミング / WASM プラグイン**: キャッシュ局所性（大配列・インライン化）、フレーム内一時割当と解放スパイク、境界チェックと `Option` 非ボックス化、小値型の多値返し、`.wasm` サイズと線形メモリー。

### 測定軸マトリクスと重要な補正

| 軸 | 測りたい内容 | 落とし穴・設計上の注意 |
| --- | --- | --- |
| RC（一意 vs 共有） | `rc == 1` の in-place 再利用と `rc >= 2` の共有混在（Koka の `rbtree` と `rbtree-ck` の対比） | 一意だけのスイートはコピー崖を隠す |
| 大配列ランダムアクセス | 数万要素への `Array.get`/`set`、境界チェック、in-place 保証 | 既存は 5〜10 要素のみ |
| 局所 `State` | DP・Union-Find・パーサーカーソル等で人間が素直に書きたい `scoped with s = State(...)` | 現状は `State[Array]` が O(N²)（後述） |
| 型付きエラー | `fail` / `escape` / `!` / `?` の**正常系（透過）**と**異常系（回復）**の両方 | 正常系だけ・異常系だけに偏らせない |
| エフェクト | 静的 `handler`・`dyn handler`・`suspend`・`fail`/`escape`（abortive）の 4 軸 | Emela には `resume` 構文がなく one-shot 固定のため、`effect-handlers-bench` の `resume_nontail` やマルチショット（`nqueens`/`triples`/`tree_explore`）は当てはまらない |
| 協調並行・中断 | `Tasks`・`Queue`・`Semaphore`・`Generator`・`for`（`break` 含む） | WASM は 1 関数あたり 1024 状態上限（`#1351`）に注意 |
| クロージャー・多相 | 捕捉付き `List.fold`/`map`/イベントハンドラー、総称、`trait`/`derive` | `spec_ho` 上限や JS の多態 IC 劣化 |
| テキスト・`Bytes` | `split`・`trim`・`Int.parse`・3 項以上補間・`Bytes` 走査と変換 | 書記素クラスタ（`String.length`/`chars`）は C 側に Unicode テーブルが必要になるため、C 対照問題へは入れにくい |
| `Map` / `Set` | `Int` キーと `String`/`derive Ord` キー、構造共有、Zipf 的ホットキー偏り | 一様乱数だけだと実アプリのキャッシュ挙動とズレる |
| 数値・ビット演算 | `Int`・`Float`・`Int64`/`UInt` ビット演算 | JS の `BigInt` 境界コスト |
| メモリー | ピーク RSS・割り当て回数（決定論的）・将来的なピーク後残留 | 終了時 `ru_maxrss` だけではピーク後の戻りは見えない |
| 静的・起動コスト | 起動時間（`empty`＋`with Process()`）、出力サイズ（ユーザー＋合計）、コンパイル時間 | JS のランタイム込みサイズと native の `cc` 比率 |

## プロトタイプ実測から得た設計ルール

Claude が Emela 0.30.0（全 3 ターゲット）でプロトタイプを動かして確認した一次事実（試作コードは `.claude/bench-research/`）。

### 1. 協調並行＋エフェクト（`task-pipeline` プロトタイプ）`[実測]`

`dyn handler` 2 つ（`State` 上）・`fail`/`escape`・`for` ジェネレーター・8 タスク・有界 `Queue` の組み合わせは、**native / js / wasm 全 3 ターゲットで完走**した。

| Jobs | native | js | wasm | native 割り当て数 |
| --- | --- | --- | --- | --- |
| 50,000 | 58 ms | 280 ms | 138 ms | 3,135,858（約 63/job、2 回完全一致） |
| 200,000 | 229 ms | 1,025 ms | 627 ms | — |

- **正しさ検証の教訓**: Emela 3 ターゲット間の出力一致だけではバグを見逃した（ワーカーを join せずキュー残余を落としたバグで 3 ターゲットとも同じ誤答を出した）。逐次 JS 版との突き合わせで発覚。
- **C / JS と出力を揃えるルール**: 却下判定が実行中の残高（処理順）に依存するとスケジューリング順の差で出力が食い違う。**ジョブ単体のデータだけで合否を決め、集計は可換演算（合計・XOR 等）にする**ことで、C に Emela スケジューラーを模倣させずに完全一致させられる。

### 2. 局所 `State[Array[Int]]`（Union-Find プロトタイプ）`[実測]`

経路半減の Union-Find を自然な `State[Array[Int]]` で書くと、現状は全ターゲットで O(N²)（更新ごとに配列コピー）になる。

| 書き方 | サイズ | native | js | `Array` 割り当て数 |
| --- | --- | --- | --- | --- |
| `State[Array[Int]]` | 10,000 | 97 ms | 444 ms | 26,653 |
| `State[Array[Int]]` | 40,000 | 1,976 ms | 9,416 ms | — |
| `loop` で `Array` 渡し | 10,000 | — | — | 1 |
| `loop` で `Array` 渡し | 40,000 | 9 ms | 7,350 ms | — |

- `loop` 渡しでも、JS はヘルパー関数が `(Array, Int)` を返すと爆発する（7,350 ms）。
- **設計ルール**: **配列長を中規模に固定して操作回数でスケールさせる**と、現在のコンパイラーでもタイムアウトせず完走し、将来の `State[Array]` 最適化・JS 改善の伸びをそのまま追える。

### 3. 乱数生成器と再現性

- 剰余 $2^{20}$ で 1 ステップ 2 回引く簡易 LCG は 524,288 ステップで周期に入り、800,000 回実行が壊れた `[実測]`。**32-bit 符号付き整数に収まる Park–Miller（Schrage 法）** を使う。

## 他言語・学術・産業界の知見（20+ スイート総括）

| 出典 | Emela に活かせる知見 |
| --- | --- |
| **Koka / Perceus / Lean 4 / Roc / Swift** | 一意所有（`rbtree`）と共有所有混在（`rbtree-ck`）を対で測る。Swift の ARC retain/release 計測や Roc の一意所有崩れ検知と同じく、RC 言語は割り当て回数の決定論的監視が効く |
| **`effect-handlers-bench` / Effekt / Flix / OCaml Eio** | `counter` / `counter10`（多段ハンドラー）・`parsing_dollars`・`product_early`（早期脱出）が参考。`Skynet` / `Thread-Ring` / `Chameneos-Redux` は協調スケジューラーの定番 |
| **Are We Fast Yet?（Stefan Marr）** | `Richards`（タスクスケジューラ）・`DeltaBlue`（UI 制約解消）・`Havlak`（CFG・`Map`/`Set`）・`CD`（空間衝突）。Emela はイディオム優先なので `vs-c` は純粋なコード生成比較ではなく「抽象化コスト込み」と位置づける |
| **GHC `nofib` / OCaml `Sandmark`** | `imaginary` / `spectral` / `real` の 3 階層。ワーキングセットを反復中に概ね一定に保つ。コード配置で変化が隠れる点に注意 |
| **Speedometer 3 / JetStream 2・3 / `js-framework-benchmark`** | フロントエンドでは大量リストの作成・部分更新・行スワップ・選択、仮想ツリー差分、初回/最悪/平均イテレーションの分離が効く |
| **V8 Web Tooling Benchmark / Oxc / Biome** | 小さすぎるベンチマークは L1i キャッシュ・単態 IC・インライン予算に収まりきって実アプリの多態性やコード肥大化退行を隠す。テキスト処理は正常系とエラー回復の両方を測る |
| **`rebar` / `simdjson`** | 短文字列のハーネス支配を避ける。ASCII と非 ASCII UTF-8 で分岐が異なるため両方を含める |
| **`ecs_bench_suite` / Flecs / `mimalloc-bench`** | 密反復 vs 断片化反復 vs 構造変更（`add_remove`）。`cfrac`/`espresso` のようなフェーズ切替後のメモリー残留（retention）観点 |
| **Clojure / Haskell `containers` / `im-rs`** | 永続木・HAMT の構造共有コスト。Zipf 分布 vs 一様分布で L1/L2/L3 キャッシュ挙動が大きく変わる |
| **`rustc-perf` / Go `Sweet` / `Sightglass` / DaCapo / Renaissance** | `Sightglass`・SPEC・DaCapo は PCA で冗長なベンチマークを削り直交セットを作る。`rustc-perf` は過去の IQR から有意差閾値を決める。`Sweet` は少数実アプリ＋毎回新プロセス |
| **SunSpider / Octane / Benchmarks Game の反面教師** | Goodhart の法則（ベンチマーク特化ハック・定常状態偏重）。手書きの非イディオマティックなチューニングを避ける |
| **Mytkowicz (ASPLOS'09) / Kalibera & Jones (ISMM'13) / GitHub Actions 計測** | 環境変数やリンク順だけで 10% 以上ブレる。共有ランナーでは時間だけで退行判定せず、**割り当て回数（`-DEMELA_ALLOC_STATS`）や Cachegrind 命令数（native、最小サイズで 0.6〜0.9 秒 `[実測]`）** のような決定論的指標を併用する。等比スケーリング（`N, 2N`）で O(N) → O(N²) 退行をノイズ越しに検知できる。WASM fuel は CPU 時間と逆転する事例（fuel 0.68x で CPU 1.25〜1.34x）があるため要注意 |

## v0 視点での見直し（保守的バイアスの除去）

`emela/benchmark/` が追加されたのはまだ数日前（2026/12/27 `#1347`）の v0 期であり、既存の履歴も CPU 機種混在・`peak-memory` の親 RSS 汚染・JS `artifact-size` の 97% 欠落を抱えている。成熟した言語（Rust / Go / Java）の保守的な運用をそのまま持ち込むと v0 期に不要な負債を固定してしまうため、次の前提をすべて見直す。

1. **壊れた指標は別名を増やさず直接直す**: `peak-memory` や JS `artifact-size`（全 `.mjs` 合計）を、5 日分の壊れた履歴のために不格好な別名へ逃がさず、正しい定義で上書き修正する。
2. **既存 3 問の並行運用に縛られない**: 欠陥のある既存問題（WASM 欠落の `n-body`、10 要素のみの `fannkuch-redux`、C と割当数が 2 倍ズレる `binary-trees`）を何週間も並行実行して CI を倍にするより、v0 のうちに理想の問題群へスパッと置き換えてしまってよい。
3. **`run.py` 自体の前提（「全問 C 対照必須」等）も聖域にしない**: `run.py` はまだ約 215 行。`Std.Json`（`derive Encode, Decode`）や Unicode 書記素のように「Emela の実アプリでは重要だが外部ライブラリなしの C 対照が非現実的」な領域を測るため、JS 対照のみ（または Emela 3 ターゲット間比較＋決定論的 `allocations`）を許容する設計も選択肢に入れる。
4. **`empty` / `c-fast` / `SIZES` も最初から一番綺麗な形に書き直す**: `empty` と `with Process()` の整理、CI での `c-fast` 廃止、全サイズ比率、`--testbed` への CPU 機種組み込みを、過去フォーマットへの配慮なしにクリーンに設計し直す。

## 2 ステップ実行計画

### Step 1（PR 1: ハーネス修正・指標整備・ルール補完）

v0 期の今のうちに、5 日分の壊れた履歴に縛られず一番クリーンな定義へ直接直す。

1. **`peak-memory` の直接修正**: 小さなポータブルランチャー経由で子プロセスの実 RSS を測り、`peak-memory` をそのまま正しい値へ直す。
2. **JS `artifact-size` の直接修正**: 全ターゲットで「実行に必要な出力の合計サイズ（JS は出力ディレクトリの全 `.mjs` 合計、WASM は `main.wasm`、native は `main`）」へ統一する（必要ならユーザーコード単体サイズを補助指標で持つ）。
3. **Bencher `--testbed` に CPU モデルを含める**: 共有ランナーの機種差（38%）によるグラフ汚染を止める。
4. **C 対照あり / JS 対照のみの両対応**: `c/main.c` がある問題だけ C をビルドして `vs-c` を出し、ない問題（`Std.Json`・Unicode 書記素などの標準ライブラリ枠）は JS 対照（`vs-js`）＋ Emela 3 ターゲット比較＋決定論的 `allocations` で測る。
5. **決定論的指標と不足メトリクスの追加**:
   - `allocations`（native の `-DEMELA_ALLOC_STATS` 別ビルド、通常計測とは分離）
   - `build-time`（既に計測済みの値を BMF へ送信）
   - C / JS 対照レイテンシ、`vs-js`、全サイズでの `vs-c` / `vs-js`
   - 起動・最小サイズ基準（`empty` と `with Process()` の整理）
   - CI では `c-fast` を省略して割り当て計測ビルドの時間を回収する
6. **`benchmark/README.md` への追記**: C 対照あり枠と JS 対照のみ枠の位置づけ、将来の安定運用に向けたバージョニング・退役ルール、ツールチェーンバージョン（Node / wasmtime / cc / ランナーイメージ）変更の記録を明記する。
7. **アラート閾値の運用**: まず 100% 決定論的な `allocations` と `artifact-size` のみ監視対象とし、時間は CPU 機種ごとの履歴が溜まってから IQR ベースで判断する。

### Step 2（PR 2: スイート再構成 — 既存 3 問の刷新を含む）

既存 3 問の欠陥（`n-body` の WASM 欠落、`fannkuch-redux` の 10 要素限定、`binary-trees` の C との割当数 2 倍ズレ）を引きずらず、v0 のうちに全ターゲット完走する理想の複合スイートへ組み直す。1 問あたり等比 2 サイズ・全言語 1 パス合計 3.5 秒以内（全 5〜6 問で Measure ステップ約 2.5〜3.5 分 `[推定]`）を目安にする。入力はサイズ引数からプログラム内で決定的に生成する。

| 問題名（候補） | 対照 | Emela 実装（素直な書き方） | 主に測る軸 |
| --- | --- | --- | --- |
| `text-report` | C / JS（または Unicode 書記素込みで JS のみ） | 非 ASCII 含むログ行生成 → `split`・`Int.parse`（`escape`）→ `Map[String, _]` 集計 → ソート → 文字列補間 → `Bytes` チェックサム | テキスト・`Bytes`・`Map[String]`・エラー・クロージャー |
| `expr-eval` | C / JS | 字句・構文解析（`fail`・`(ast, pos)` タプル）→ 定数畳み込み（元の木を保持し**一意 RC と共有 RC の両方**を通す）→ `Map` 環境評価 | 一意/共有 RC 再利用・AST・タプル返し・エラー・`Map` |
| `ui-diff` | C / JS | `State`＋大量リスト部分更新・フィルタ・ソート＋`enum VNode` キー付き差分＋イベントクロージャー | フロントエンド（Calyx）負荷・`enum`・`String` 比較＆補間 |
| `task-pipeline` | C / JS | `dyn handler`×2・`State`・`fail`/`escape`・`for` ジェネレーター・8 タスク・有界 `Queue`・`UInt`/`Int64` ハッシュ（ジョブ単体判定＋可換集計） | `dyn handler`・`Tasks`/`Queue`/`for`・同時待機メモリー・ビット演算 |
| `disjoint-set` / `grid-sim` | C / JS | 局所 `State[Array]` で大配列ランダムアクセス（Union-Find または `d2 < r2` で `sqrt` 不要の 2D 粒子衝突＋空間格子で `Float`・レコード配列も回収） | 大配列ランダムアクセス・局所 `State`・`Float`・レコード配列 |
| `json-pipeline`（JS 対照枠） | JS のみ | `Std.Json`＋`derive Encode, Decode`＋`Map` 集計（JS は `JSON.parse`/`JSON.stringify`） | Web バックエンドのど真ん中・`Std.Json`・`Dynamic` |

- **反過適合ルール**: ① 必ず Emela 版を「普通のユーザー・AI が自然に書く形」で先に書き、コンパイラー都合で歪めない（遅ければそのまま残して Issue 化）、② サイズは必ず `argv` から受け取り全結果を出力に効かせる、③ C・JS と出力完全一致を検証、④ 最適化を当てたときは CI 外で近傍バリエーション（分岐追加・共有混在・別ヘルパー形）も検証する。
