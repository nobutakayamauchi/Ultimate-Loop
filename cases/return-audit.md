# 収益の検証と最終期間の隔離

[全試行の台帳](trials.md)を使う研究向けの任意の検査。実データ、約定、結果、評価担当の保管場所は公開しない。仮説、棄却済みを含む比較対象、取引日、コスト、対照、判定規則、実装版を先に固定する。選別精度や注文費用など収益以外の目的は、対応する指標で別に検査する。

| 問い | 使う検査 | 残る注意点 |
| --- | --- | --- |
| 多数の候補から選んだ影響はあるか | [補正シャープレシオ](../scripts/deflated_sharpe.py) | 試行間相関と系列依存を別に点検 |
| 最大の決済益を再現できるか | [最良取引の監査](../scripts/trade_audit.py) | 従来の最大寄与**市場**の除外再計算も残す |
| 開発側に見せなかった期間でどうなったか | [時系列の最終評価](../scripts/dated_holdout.py) | 同じ期間を再調整に使ったら、次は新しいデータを用意する |

## 事後の点検

リポジトリ直下で Python 3.10 以降を使う。例はすべて架空。実際は実行前に `Ledger.plan` で全件を登録し、各判定を `Ledger.run` または `start` と `finish` で記録する。計算に失敗した候補と成績が悪い候補を分ける。最後に別途固定した名簿で `Ledger.check` を実行する。

```sh
python3 -B - <<'PY'
from scripts.deflated_sharpe import deflated_sharpe
from scripts.trade_audit import Fill, audit_best
days = [f"2024-01-{i:02}" for i in range(1, 9)]
series = {"a": dict(zip(days, [-.01,.02,-.03,.05,.01,-.02,.04,0])),
          "b": dict(zip(days, [.01,-.04,-.01,.03,.02,.01,-.08,0])),
          "c": dict(zip(days, [.02,.01,.03,0,-.04,.01,0,0]))}
for n in (1, 3):
    print(n, deflated_sharpe(["a","b","c"], series, independent_trials=n)["a"])
fills = [Fill("buy","asset",days[0],days[1],2,10,2,0,10),
         Fill("sell","asset",days[2],days[3],-2,17,2,10,17)]
print(audit_best(fills))
PY
```

**補正シャープレシオ（DSR）。** 同じ頻度・通貨・対照で費用控除後の超過収益率を昇順に渡す。入力漏れや日付不一致は拒否する。全候補で同じ日が欠けた場合は外部の取引日一覧で照合する。[Bailey & López de Prado (2014), 式2](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) に従い、年率換算前の標本シャープレシオ、候補間の標本分散、歪度、通常の尖度（正規分布で3）、観測数を使用。上の例で独立試行数を3と仮定すると a の DSR は約0.555。

独立試行数は明示する。1はゼロ基準の確率的シャープレシオ（PSR）。複数なら最大値の近似式を使うため少数試行では特に注意する。類似候補や再試行の数をそのまま独立試行数にしない。名簿より大きい数は候補間のばらつきを固定した感度試験。DSR は将来の勝率を表さない。系列依存の検査には既存の [paired_blocks](../scripts/paired_blocks.py) などを使い、その検定の p 値を [Holm 補正](../scripts/trial_evidence.py)に渡す。DSR は渡さない。

**最良取引。** 当初の保有ゼロから清算までの全約定を順に渡す。取引ID、銘柄、判定時点、約定時点、符号付き数量、単価、直接費総額、記録上の実現損益、別途照合した想定約定単価の順。金額は同一通貨。固定料率なら `fee_rate`、金額の丸め許容差は `tolerance` で指定できる。時点は全件を取引日か、時差付きの秒単位の日時（例 `2024-01-01T09:59:58Z`）に統一する。判定と約定が同時の場合は順序不明のため厳格に棄却する。

上の例では売買差益14から往復の直接費4を引き、決済益10になる。移動平均原価で部分決済、空売り、反転を扱い、許容差内の同率首位をすべて返す。利益は決済約定単位。数量は入力の十進表記で集計する。既定では未清算数量がわずかでも残れば、金額の許容差にかかわらず未確認とする。税、配当、借株・資金調達費や未記録の約定は別に照合する。判定時点や約定価格、損益などに矛盾があれば `REJECTED`、独立した価格の欠落、未清算、正の決済なし等なら `UNKNOWN`。いずれの場合も参考順位を採用根拠にしない。

### 丸めた数量を再照合する場合

有効数字で丸めた明細に限り、出力時の桁数 `quantity_digits` と、別に記録した期末の総保有比率 `closing_gross` を組で指定できる。純額は売りと買いが相殺されるので使わない。桁数は出力仕様で事前に固定する。例えば `%.12g` は12桁。以下の全条件を満たす場合に限り、期末の残数は丸めと両立する。

- 期末の総保有比率が厳密にゼロ。
- 各銘柄の残数の絶対値が、四捨五入を仮定した各約定の最終桁の半単位の合計以下。
- 残数を銘柄別の直近約定価格で評価し、絶対額の合計が金額許容差以下。

残数は `residual_qty` に残す。約定、損益、途中の未確認を上書きしない。途中で保有がゼロになったか判別できなければ、元の高精度の明細で再確認する。

## 開発用の記録を別実装と照合する

以下は任意。評価担当の保管場所と分離し、合成例または使用済みと確認した期間に限る。取引日一覧を照合対象と独立に固定する。同じ通貨、銘柄、取引所、時間帯、調整方式、配当条件で比較し、欠測をゼロで埋めない。データ取得や発注は行わない。依存ライブラリの読込失敗やスキップは未検証として扱う。

| 検査 | 入力と確認内容 |
| --- | --- |
| [QuantStats](../scripts/return_check.py) | 費用込みの単純収益率から、初期値を含む最大下落率を正の大きさで計算する。通常シャープは同じ日の現金収益率を引いた後の平均÷標本標準偏差。年率換算せず、分散ゼロなら `None`。別実装と相対1e-10・絶対1e-12で一致しなければ停止。日次と月次の最大下落率を混同しない。DSRや最大下落率の差の検定は別。 |
| [VectorBT](../scripts/nav_replay.py) | 1戦略につき1回。保有ゼロで始め、終値判定の数量増減を次の取引日の始値で売りから約定。同一戦略の銘柄のみ資金共有。終値で評価し、`differences` は許容差を超える日別の再計算額−記録額。空売り、部分約定、滑り、分配金、分割、税、外部入出金は対象外。 |
| [OpenBB Core](../scripts/price_check.py) | `bars(days, rows, kind="etf")` に日付文字列 `date` と未調整の `open/high/low/close` を持つ行を順に渡す。株式は `kind="equity"`。日別の四本値を別の入力と比較する。価格の範囲・日程を検査し、出来高は比較しない。同じ提供元の再取得だけでは独立な価格の証明にならない。 |

Python 3.12 の検証環境で確認した直接依存の版を示す。必要なものだけを選び、実験ごとに依存関係と版を記録する。外部パッケージを同梱しない。[VectorBT の利用条件](https://github.com/polakowo/vectorbt#license)は配布・販売前に確認する。

```sh
python -m pip install quantstats==0.0.86 vectorbt==1.2.2
python -B - <<'PY'
from scripts.return_check import check_returns
from scripts.nav_replay import replay_nav
days = ["2025-01-06", "2025-01-07", "2025-01-08", "2025-01-09"]
rates = dict(zip(days, [.1, -.1, .1, -.1]))
print(check_returns(days, rates, dict.fromkeys(days, 0.)))  # loss 0.109
opens = dict(zip(days, [{"A": p} for p in (8, 10, 12, 9)]))
closes = dict(zip(days, [{"A": p} for p in (8, 11, 13, 9)]))
orders = dict(zip(days, [{"A": 1}, {"A": -1}, {}, {}]))
nav = dict(zip(days, [100, 100.90, 101.78, 101.78]))
result = replay_nav(days, opens, closes, orders, nav, cash=100, fee_rate=.01)
assert not result["differences"]
PY
```

`python -B -m unittest discover -s tests -v` で導入した機能の合成試験を確認できる。OpenBB Core は `openbb-core==2.0.1`。[追加の対照試験](../tests/test_research_controls.py)では `PyPortfolioOpt==1.6.0` で学習期間だけを使った最小分散配分が検証期間では均等配分より変動する例、`pyqlib==0.9.7` の線形回帰で検証ラベルを故意に学習へ混ぜた場合に予測が変わる例を扱う。両者は独立した合成実験で、既存候補の順位を変更しない。

## 最終期間を一度だけ使う

評価担当が、版を固定した全候補の日付別の超過収益を保管する。開発者の作業場所には原本も最終部分も置かない。以下は評価担当側で実行する合成例。Linux、Bubblewrap、名前空間の利用権限、隔離先の /usr/bin/python3 が必要。

```sh
python3 -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.dated_holdout import reserve, select, verify
days = [f"2024-01-{i:02}" for i in range(1, 11)]
data = {"a": dict(zip(days, [.01]*8 + [-.01,-.02])), "b": dict.fromkeys(days,.002)}
selector = b"""
import json, sys
valid = json.load(sys.stdin)["validation"]
print(json.dumps(max(valid, key=lambda k: sum(valid[k].values()))))
"""
with TemporaryDirectory() as parent:  # Only for this synthetic demo.
    vault = Path(parent) / "review"
    reserve(vault, data, through=dict(zip(days, days)), seen_through=days[7],
            version="toy-1", origin="SYNTHETIC", selector=selector)
    print(select(vault))
    print(verify(vault))
PY
```

1. 評価担当は実務用に永続する専用の保管場所を用意する。開発側の権限を別にし、案件ごとに同じ台帳を保持する。`version` に候補・入力・判定規則の版を、`seen_through` に過去の全試行で開発側が見た最後の日を指定する。最後の期間と重なれば登録を拒否する。
2. 日付を昇順で揃え、件数の60%と80%を切り捨てた位置で分割する。各開始日の結果が確定する最終日を全候補のうち最も遅い日で `through` に指定する。境界をまたぐ行は全候補で落とす。前日からの持ち越しや特徴量自体の先読みはシミュレータで別途点検する。
3. `select` は[既存の隔離実行](skill-review.md)を使う。確認済みの選択プログラムだけを読み取り専用で渡し、標準入力には開発用と調整用だけを渡す。返せる選択結果は登録済みのIDを1件。隔離に失敗したら停止する。
4. `verify` は開始を台帳に確定してから最終部分を読み、内容と版を照合する。返す情報は選択ID、件数、平均、出所と判定だけ。例では a の平均が −0.015 となり棄却。平均が正なら `RETAINED` だが、この単純な点検だけでは統計的優位性や採用を決められない。同じ台帳では同時実行、失敗や中断の後も再度開けない。

保管場所、ホスト、/usr、評価担当と選択プログラムの審査を信頼する。ネットワークの遮断、悪意のある管理者への対抗、別の台帳を作って同じ資料を再利用する行為の検出は対象外。開封履歴を元の案件で照合し、未使用と確認できない期間は保留する。実例を公開しない。合成試験は `python3 -B -m unittest discover -s tests -v` で実行し、隔離試験がスキップされた場合は実機での隔離を未確認とする。

## 日足や為替の値だけがある場合

[価格の照合](../scripts/price_evidence.py)は銘柄・通貨ペアごとに行う。価格は手数料を除く。日付と市場の時差、通貨、絶対許容差を先に固定する。

- `daily_evidence(day, price, ohlc)` に、同一銘柄の `price_check.bars` の出力を渡す。始値との一致、値幅内、範囲外、欠測を分ける。複数の水準に到達した日は、決済や発注の順序を変えて後続への影響も調べる。
- `fx_evidence(day, price, quotes, inverse=True)` は観測日をキーにした（レート、公表日）のレートを逆数にして比較する。直接表記なら `False`。公表日が不明なら `None` とする。同日公表でも時刻は不明。後日公表の一致は事後検算用。休日の前値採用は観測日を別に記録し、欠測を自動補完しない。

いずれも実際の約定時刻・順序・取得可能性は未確認のままにする。値幅や公表値への一致だけで `audit_best` の独立した約定価格を埋めない。

## 最大ドローダウン差を同じ日付で再標本化する

[日別の対応を保つ検算](../scripts/drawdown.py)には NumPy を使う。税・費用・通貨・倍率・共通枠を揃え、事前に固定した営業日と同じ順で各口座の単純収益率を渡す。最初の収益率は初期元本から計算する。

```python
from scripts.drawdown import paired_drawdown
days = [f"2024-03-{i:02}" for i in range(4, 9)]
a = dict(zip(days, [-.1, -.1, .2, .2, 0]))
b = dict(zip(days, [-.1, .2, -.1, .2, 0]))
result = paired_drawdown(days, a, {"b": b}, length=2, draws=9999,
                         seed=42, stationary=True)["b"]
print(result)
```

この架空例は平均が等しく、初期元本を高値に含む最大下落率は対照19%、候補10%。`delta` は対照から候補を引いた改善幅で、0.09 は9ポイント浅いことを示す。候補をまとめて渡すと全系列で抽出位置を共有する。

- `stationary=True` は各日 1/length の確率で開始位置を抽選し直す[定常ブートストラップ](https://doi.org/10.1080/01621459.1994.10476870)。`False` は固定長。どちらも末尾から先頭に循環し、元と同じ日数に揃える。
- 各回に複利の下落率を計算し直す。`q025`、`median`、`q975` は改善幅の再標本分位点。`improved` は差が 1e-12 を超える割合、`tied` は絶対差がその範囲内の割合。ブロック長と方式を変えた結果も残す。
- 再標本の範囲と割合から信頼区間・p値・将来の勝率は決められない。短期の単一路径、非定常な局面、税・清算日の反復に注意。抽出後に売買や税を再計算する機能は含まない。平均の検定や多重比較補正にはこの割合を渡さない。

### 初日と最終日に固有の費用があるとき

`paired_drawdown(..., fixed_edges=True)` は最初と最後の収益を各1回、元の位置に置き、中央の日付だけを再抽出する。ブロック長の上限は中央の日数の半分（端数切り捨て）。最初の損失から最後の清算まで高値を引き継ぐ。既定の `False` は全日を抽出対象とする。どちらの方式でも `q05` と `q95` は再標本の5・95百分位。購入日が初日と違う場合や途中にも清算がある場合は、どの費用が繰り返され得るかを別途点検する。

### 回復日を残高から確認するとき

`drawdown_episode(days, nav, initial=100)` には取引日順の残高辞書を渡す。最大下落が最初に生じた底と、そこまでの最後の同値高値を採る。元本が高値なら `peak=None`。底の後で高値以上になった最初の日を回復日とし、高値の翌日から数える。回復しなければ `censored=True` で、日数は期末までに観測した長さ。下落がなければ高値・底・回復日は全て `None`、日数0、打ち切りなし。警戒解除や残高の元本復帰とは区別する。
