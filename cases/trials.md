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

## 決定から受入条件と作業を照合する

[GitHub Spec Kit](https://github.github.io/spec-kit/quickstart.html) の仕様・計画・作業の整合性確認を、既存の記録で行う。仕様を起こすのは実装が必要と判断した範囲だけ。採用保留や現状維持の判断から作業を自動生成しない。

1. 決定の参照先と版、目的、対象外を既存の依頼票に残す。実装前に、各受入条件にIDを付け、入力・操作・期待結果を固定する。例では決定 D7 の第2版で、帳票の出力ボタンを使えることが目的。帳票形式の変更は対象外。
2. 既存の計画から、各条件に対応する作業と試行を引く。逆に各作業がどの決定を満たすかも確認し、根拠のない作業は切り離す。既存の仕様やPRで追える場合はその参照で足りる。
3. 必要なら候補・条件・出所ごとに、仕様から抜いた `criteria` と、作業側から抜いた `links`（受入条件、作業ID、試行ID）の一時的な照合用JSONを作る。作業一覧から両方を作ると欠落を検出できない。

**反証**　試行IDの一覧と結果が一致すれば、別の照合は不要に見える。

**反反証**　下の架空例で、通常幅の C1（出力ボタンが見える）だけを作業 T1 に割り当てる。幅390pxの C2（ボタンを押して帳票を1枚取得できる）を作業ごと忘れても、試行一覧の `check` は成功する。

```sh
D=$(mktemp -d)
printf '%s\n' A1 > "$D/ids"
cat > "$D/scope.json" <<'JSON'
{"candidate":"A","conditions":"D7@2","origin":"SYNTHETIC",
 "criteria":["C1","C2"],"links":[["C1","T1","A1"]]}
JSON
python3 scripts/trials.py "$D/run.db" plan A1 A D7@2 C1 --origin SYNTHETIC
python3 scripts/trials.py "$D/run.db" start A1
python3 scripts/trials.py "$D/run.db" finish A1 RETAINED "visible" "fixture/1"
python3 scripts/trials.py "$D/run.db" check "$D/ids"
python3 scripts/trials.py "$D/run.db" coverage "$D/scope.json"
```

最後の `coverage` は終了値1で `unassigned` に C2 を示す。対応が決まったら、同じ依頼票で作業・試行を追記し、実行前に予定IDと台帳も更新する。1試行のリンクは1つ。1作業で複数条件を確かめる場合は試行を分ける。条件自体が変わった場合は[比較の改版手順](../AGENTS.md#when-a-comparison-changes-mid-run)に従う。

- `missing` は未登録の試行、`mismatch` は候補・条件・出所・受入条件のいずれかが文字列で一致しない試行。各IDは版が固定された仕様を指すこと。
- `unmeasured` は予定、未決着、保留などの状態を保つ。`observed` は記録上の残存・棄却を区別する。未割当・未登録・不一致・未測定がすべて空なら終了値0で、全件棄却でも成立する。
- 作業IDの実在、仕様の妥当性、証拠の内容までは保証しない。リンク外の試行や再試行も含めた一覧は従来の `check` で別途照合する。必須条件の証拠が欠けたままなら判断を `UNKNOWN` に保つ。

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
