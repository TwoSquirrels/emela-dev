# Emela 性能調査・計測メモ

このファイルは、Emela の全ターゲット（JS / WASM / native）を対象とした性能改善の現在地、判断軸、実コード観察、設計調査の結論、棄却した仮説の教訓をまとめた作業メモである。

## 現在の最適化方針（v0 期）

- **「素直な書き方がそのまま最適解になる」土台を優先する**: マイクロベンチマークの倍率自体より、不自然な迂回（`Array.set` を避けて `List`、`Int64` を避けて `(Int, Int)` ペア、`String.append` を避けて逆順 `List` → `reverse` 等）を書かずに済む状態を作る。
- **v0 だからこそ「中身の互換性を保てないレベル」の刷新に踏み込む**: v1 で ABI やランタイム表現が固まった後では触りにくい値表現・呼び出し規約レベルの改善を優先する。一方、まだ流動期のため `skills/emela-write/SKILL.md` や仕様（`[diag]`）絡みの新規 `emela lint` に個別最適化の事情を急いで書き足すことは避ける。
- **大型 PR を待ちすぎず衝突上等で進める**: 上流の `#1641` のように大きい PR が開いている時期でも、価値の高い改善は 2 ワークツリー並列で先に進め、マージ後にリベースで吸収する（競合しうる PR 番号は PR 本文に明記する）。

## 計測環境とベンチマーク資産

- 実用クロス言語ベンチマーク: [realworld-bench/](realworld-bench/)（4 つの実用シナリオを Emela・Rust・Go・Kotlin・TS・Python・Gleam・MoonBit の 8 言語・18 ランタイムで比較。レポート: [reports/v0.30.0-realworld-crosslang.md](reports/v0.30.0-realworld-crosslang.md)）
- ベンチマーク本体: [bench/src/main.emel](bench/src/main.emel)（15 種の同期・純粋計算系ワークロードを 1 バイナリーに収録。引数で種目と反復回数を受け取るため `ceval` で畳まれない）
- バージョン比較ランナー: [bench/compare_versions.py](bench/compare_versions.py)（新旧 2 つの `emela` CLI で交互実行・起動時間差引・出力サイズ・`-DEMELA_ALLOC_STATS` を一括計測）
- 起動時間差引ランナー: [bench/profile_all.py](bench/profile_all.py)（`time.monotonic_ns()` を使用。WSL2 は Wall Clock が約 30 秒おきに数秒前後するため常に Monotonic Clock で計測する）
- 深掘りプロファイラー: [bench/deep_profile.py](bench/deep_profile.py)（native の `-DEMELA_ALLOC_STATS` ヒープ割り当て統計と Node.js の `--cpu-prof` ホットスポット集計）
- ツール環境: `node` v26.15.1、`bun` 1.5.0・`hyperfine` 2.0.0・`wasmtime` 52.0.1（[mise.toml](mise.toml)）、`rustc` / `cargo` 1.98.0、`gcc` 14.2.0、`clang` 18.1.3、Intel Core 7 240H（WSL2）
- コンパイル時間メモ（release、`bench/` 464 行＋std）: `check` 114 ms、`build --target js` 165 ms、`build --target wasm` 205 ms、`build --target native` 6,065 ms（約 96% が `gcc` による `emela_runtime.c` コンパイル）。

## 現在の進捗（2026/12/31）

### Open PR（Ready、`#1641`・`#1766` 込み `252dc5eb5` ベース）

- **`#1777`（`emela-2/`、`perf/lir-multi-value-return`、Resolves `#1609`）**: LIR 複数結果基盤（`Function::results`・`Term::Return(Vec<Operand>)`・`Stmt::Let::dsts`）＋ `multi_return` パス（既定上限 2 語）。`#1641` 上で WASM 参照入りレコード 2.17x、`bytes_codec` 割り当て −17%（1.08x / 1.09x）、mostly-`None` 木探索 8,002 → 2、コードサイズ縮小（C −0.07% / WASM −0.14% / ベンチバイナリー −1.0%）。CI・CodeRabbit・独立 Gemini レビューすべて緑、`MERGEABLE` でレビュー待ち。

### 上流の直近状況

- 統合最適化 PR `#1641` および scheduler 最適化 `#1766`（`cell_fields`・`tail_suspend`・`EnumDef::is_mutable`）が `upstream/main` へマージ済み。
- **v0.30.0（Alice）リリース済み**（2026/12/31、`3c45233eb`）。`v0.29.3` → `v0.30.0` の全体比較（15 種目＋実用 4 シナリオ）は [reports/v0.30.0-runtime-perf.md](reports/v0.30.0-runtime-perf.md) に、実用 4 シナリオの 8 言語比較は [reports/v0.30.0-realworld-crosslang.md](reports/v0.30.0-realworld-crosslang.md) に記録済み。`v0.30.0` 後、IR 構成の整理・見直し期間に入る予定。
- 次の設計潮流: UI（Calyx / antiwebui-emelx）絡みで、`Task` 起動コスト（`Task.race` の 3 fiber → 1 fiber 化や未使用 `suspend fn` によるファイバー生成問題）、`spec#194`（`newable-handler`: 動的に増やせる `State` や O(1) 可変コレクションの道）、RC ＋ 部分的循環参照 GC（静的解析での対象絞り込み）が活発に議論されている。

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
- `#1446`・`#1448`、`spec#101`

## 実コード観察から見えたイディオムのギャップと優先順位

`emela-selfhost`（16,598 行、v0.20.1 ベース）と現行仕様の `x/`（13,134 行）を横断観察して得た知見。既存コードの統計だけを見ると「昔遅かったから避けられた書き方」が過小評価される生存者バイアスが働くため、**改善候補を探すときは「既存コードの頻出形」と「不自然な迂回の痕跡から逆算される本来素直に書きたい形」の両方を見る**。

- **タプル返し `(val, next_state)`（ほぼ全件が参照込み・過半数が `fails` 付き）が骨格**: テスト除外で `emela-selfhost` 154 件・`x/` 80 件のうち、全スカラーのタプルはそれぞれ 2 件・1 件のみ（スカラー限定アンボックスはほぼ当たらない）。過半数が `fails` 付き（`selfhost` 84/129、`x/` 45/72）。現行スタイルでは `..st)` 更新（`x/` で 2 件）より小さなレコードの再構築が主流。
- **テキスト走査が `List[String]`（1 文字 = 1 `String`）になりがち**: `x/json`・`x/toml`・`x/yaml` がいずれも `s.code_points().filter_map(String.from_code_point)` から始めており、C では 1 文字ごとにリストセル＋`String`＋`Some` が発生。YAML の `is_indicator` のように 1 文字ごとに `"…".chars().any(…)` を再評価する形もある。
- **過去の性能への思い込みによる不自然な迂回**: `x/jwt` は JS の `Array.set` コピー回避で多倍長整数を `List` で持ち、`x/hash` は JS の `BigInt` 回避で `Int64` を `(Int, Int)` ペアに割って約 60% の時間をペア生成に費やしている。文字列構築も O(n²) 警戒で逆順 `List` 積み → `List.reverse` → `concat` が主流だった。
- **AI が自然と踏みやすい崖**: ループ内での `acc.append([x])`（O(n²)、`Request.add_header` や `x/sql` に既出）、前置補間 `"#{x},#{acc}"`（O(n²)）、ループ内 `List.get(i)` / `List.length`、タプル再構築を伴う非末尾再帰（`span` 等、スタック消費）。
- **`Array` より `List`（特に捕捉付きラムダの `List.fold`）が圧倒的**: `selfhost` で `List.*` 580 回（`List.fold` 149、`List.reverse` 122、`List.flatten` 87、`List.append` 81、`List.map` 74）。`Option` と `fail` / `escape` / `with` も現行 `x/` では極めて高密度（`None` 333 / `Some` 285 / `with` 237 / `fail` 193 / `escape` 116）。

### 今後の優先候補

1. **`Option.or` の最終融合後展開 ＋ `#1641` の残りの穴埋め**: Core が融合則の後に `Option.or` を展開すれば、`#1777` と組み合わせて `map_int` 10 万個・`map_str` 5 万個の `Some` セルがそのまま消える（手元確認済み）。あわせて `#1641` の WASM 過剰除外（`mixed_excluded`）や `reuse::by_value` 不整合も解消候補。
2. **高階関数特化の拡張**: `#1641`（`spec_ho`）の 32 個固定上限の撤廃と `fails` / `suspend` ラムダ対応（クロージャー経由のボックス化を外し、多値返しの効果も増幅する）。
3. **テキスト走査の軽量化と JS `decode_valid_utf8_range`**: 1 文字 ASCII 文字列の共有、`code_points().filter_map(from_code_point)` 融合、定数 `"…".chars()` 畳み込み、JS 一時 `subarray` 範囲デコード（128 B 11x / 1 KiB 9x）。
4. **型付き `Json.encode` / `Json.decode` 直接生成**: 正常系だけ `Dynamic`・`Map` を迂回し、異常時のみ既存経路へフォールバック。
5. **実アプリ型マクロベンチマーク整備**: `x/toml` / `x/yaml` パース、DB 行の `Decode`、`fails` 付き `(Core, State)` 引き回しを測れる基盤を用意する。
- 逆に期待ほど実アプリに効きにくいもの: 数値系以外のさらなる `Array` 境界チェック/SIMD、スカラー限定アンボックス、`String` マッチの switch 化（C は長さ先頭比較で既に軽い）、native/WASM での単なる `List.reverse` 削減（TRMC の主価値はスタック安全性・JS・可読性）。

## 設計調査の結論メモ

- **`#1609`（多値返し ABI）vs `#1641`**: `#1641` は RC 後のバックエンドで型単位レイアウトを決めるため、`Option[T]`・クロージャー併用型（`List.fold` の `(Ctx, Code)` 等）・WASM レコード・`reuse::by_value` との不整合が構造的に残る。RC 前の LIR で N 結果を一級市民にする設計は、`#1641` の穴を埋めるだけでなく v0.30 後の IR 再設計の基準にもなる。
- **`Bytes` ゼロコピー・スライス化（`spec#161`）**: C / WASM では `Bytes` と `String` が同じ `EM_KIND_STRING` のため、`Bytes` だけビュー化すると `decode_valid_utf8`（現在 `dup` のみ）がコピーに退行して逆効果になる。また 1 MiB バッファの小さなスライスが元バッファをピン留めする問題（Java 7u6 が廃止した理由と同じ）もある。C / WASM のビューは IR 再設計で `String` と一体検討すべき。JS では一時 `subarray` による `decode_valid_utf8_range` がピン留め無し・spec 依存無しで 9〜11 倍と即効性が高い。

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
