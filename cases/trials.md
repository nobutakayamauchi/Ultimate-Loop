# 全試行を残す　ETFを題材にした架空例

[Memory rule](../METHOD.md#all-trials) を実行する手順。ここに出る数値と識別子はすべてテスト用。実際の市場データや運用成績は含まない。

## 何を一件とするか

候補と条件を決めて一つの問いを確かめるたびに試行IDを発行する。条件変更、同じ条件での再実行、訂正にも新しいIDと親IDを付ける。観測した月の数、測定項目の数、重複した失敗の原因数は、試行数と分ける。候補を増やす場合は、追加理由と変更前の範囲を残して比較計画を改版する。

1. 実行前に対象一覧、目的、入力と実装の版、比較条件、合格基準、保管先を固定する。全試行を登録し、実行開始を先に記録する。
2. 結果、理由、観測値の参照先、必要なら再開条件を追記する。原因が分からない時は不明点と次に調べる証拠を書く。判定不能と数値ゼロを分ける。
3. 引き継ぎ前に当初の一覧とIDを照合し、欠落、予定外、未決着を確認する。結果が欠けたときは全件検証済みとしない。全件棄却も有効な結果とする。
4. WATCHで条件が変われば親IDから再開する。判断を変更した人と根拠は別の決定記録に残す。試行が成功しても採用の権限は移らない。

|区分|残す事実・例|
|---|---|
|PLANNED / UNRESOLVED|登録のみ／開始後の結果が欠落。実行記録を調べる|
|RETAINED / REJECTED|基準を満たし比較に残した／どの基準をどれだけ外したか|
|FAILED|入力読込や評価処理が失敗。候補の性能は未判定|
|BLOCKED / NOT_RUN|必要資料待ち／予算や打ち切りで実行しなかった理由|
|NOT_APPLICABLE|評価対象が異なる。適切な評価軸を記録|
|UNKNOWN / CONFLICT|証拠不足／資料間の食い違いと解消方法|

これらは記録用の分類であり、既存のゲートの適用区分、試験結果、METEORの判定をそれぞれ別に保持する。

## 14候補を照合する

[テスト](../tests/test_trials.py) では、架空の12系列の変化量を順に −5 から +6 として、0を超えた6件を残し、0以下の6件を棄却する。銘柄選別器は該当なしで棄却、注文執行器は費用の資料待ちとする。合計は残存6、棄却7、保留1。異なる評価軸の2件は収益順位に入れない。実際の目的・基準は案件ごとに決める。

**反証**　代表的な失敗だけを残せば、記録の手間は減る。
**再検討**　同じ誤りが何度起きたか、どれだけ設定を変えた後の成功か、候補が途中で脱落したかを復元できない。各IDに短い記録を残し、共通の証拠や原因分析は参照で再利用する。既存の記録が十分なら同じデータを別に複製する必要はない。

## 再現例

[Python標準ライブラリの記録例](../scripts/trials.py) を使う場合は、案件ごとに新しい保存先を用意する。以下はリポジトリのルートから実行する。利用中の台帳に同じIDを追加するとエラーになる。

```sh
D=$(mktemp -d)
printf '%s\n' A1 A2 > "$D/ids"
python3 scripts/trials.py "$D/run.db" plan A1 filter "toy v1" "matches > 0" --origin SYNTHETIC
python3 scripts/trials.py "$D/run.db" plan A2 filter "toy v2" "matches > 0" --origin SYNTHETIC --parent A1
python3 scripts/trials.py "$D/run.db" start A1
python3 scripts/trials.py "$D/run.db" finish A1 REJECTED "0 matches" "toy/v1"
python3 scripts/trials.py "$D/run.db" start A2
python3 scripts/trials.py "$D/run.db" finish A2 RETAINED "2 matches" "toy/v2"
python3 scripts/trials.py "$D/run.db" check "$D/ids"
python3 scripts/trials.py "$D/run.db" export
python3 -B -m unittest discover -s tests
```

`start` は記録処理の開始を表し、対象の実行を証明しない。Pythonからは `Ledger.run(id, check)` で評価を囲むと、例外の型を記録して呼び出し元に返す。強制終了時は未決着が残る。記録済みの事実は上書きせず、復元できなければ理由を付けて UNKNOWN とする。

`check` は1行1IDの別管理の一覧と照合する。未登録・予定外・未決着があれば終了値1。実行予定に載らなかった試行や証拠の正しさは検出できない。`export` はJSON Lines形式。時刻はUTCの記録時刻。過去資料の復元には `--origin RETROSPECTIVE` を使い、元の期間は条件欄に明記する。

SQLiteの制約は通常の操作による重複・更新・削除を防ぐ。管理者による変更やファイル紛失に備え、権限管理、独立した一覧、バックアップを用意する。非公開の台帳やエクスポートは公開リポジトリの外に置く。
