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

上の例では売買差益14から往復の直接費4を引き、決済益10になる。移動平均原価で部分決済、空売り、反転を扱い、許容差内の同率首位をすべて返す。利益は決済約定単位。数量は入力の十進表記で集計する。未清算の数量がわずかでも残れば、金額の許容差にかかわらず未確認とする。税、配当、借株・資金調達費や未記録の約定は別に照合する。判定時点や約定価格、損益などに矛盾があれば `REJECTED`、独立した価格の欠落、未清算、正の決済なし等なら `UNKNOWN`。いずれの場合も参考順位を採用根拠にしない。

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
