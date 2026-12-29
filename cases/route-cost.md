# AI連携の費用と代替経路を比べる

同じ仕事を別経路で処理すると、必要な情報を期限までに得られるか。費用差を出すのは、両方が権限・品質・鮮度・利用枠・残予算の条件を満たす場合だけ。片方が未確認でも、もう片方の評価は残す。経路選択、契約変更、送信、支払いの権限は与えない。

## 合成例を再現する

Python 3.10 以降の標準ライブラリで動く。[既存の試行台帳](trials.md)に両案を先に登録する。以下は同じ合成通知を5分以内に把握する仕事を仮定した、1日分の見積もり。候補の情報源は独立して保有する架空のデータで、外部の受信箱は使わない。

```sh
python3 -B - <<'PY'
from hashlib import sha256
from scripts.route_cost import compare
from scripts.trials import Ledger

basis = sha256(b"synthetic-inbox-v1/5min/2027-04-01/2000000").hexdigest()
checks = dict(basis=basis, equivalent=True, permitted=True, fresh=True)
base = dict(checks, adapter="mail.search", kind="workspace-mcp", day="2027-04-01",
            tier="scaled", product="gmail", used=0, calls={"search_threads": 288})
candidate = dict(checks, adapter="other.source", kind="estimate",
                 units=1, cost_microusd=0, quota_ok=True)
db = Ledger(":memory:")
try:
    print(compare(db, basis=basis, budget_microusd=2_000_000, origin="SYNTHETIC",
                  base=base, candidate=candidate))
finally:
    db.close()
PY
python3 -B -m unittest discover -s tests -p test_route_cost.py -v
```

現行は2,880単位で1,440,000マイクロ米ドル（1.44米ドル）。候補は外部利用料ゼロと仮定し、差額 `delta_microusd` は候補から現行を引いた −1,440,000。現行を Standard に変え、同じ事前使用量と条件で再試算すると差額は **0**。安い経路に乗り換える根拠はこの条件では消える。どちらも実請求、削減実績、事業需要の証拠にはならない。

## 反証と再検証

|仮説|反証に使う条件|条件を戻した対照例|
|---|---|---|
|無料なら何回でも検索できる|Standard で1分間隔だと1,440検索で14,400単位。利用制限を見込み `BLOCKED`、追加課金は0|5分間隔なら288検索で2,880単位。既使用2,120までなら収まる。2,121で再び超過|
|有料でも最初の5,000単位は無料|Scaled では最初の検索1回が10単位、5,000マイクロ米ドル。残予算4,999で除外|5,000で条件を満たす。Standard の日次枠は差し引かない|
|安い代替経路は優先できる|鮮度不足や許諾なしは `BLOCKED`。同等性が未確認なら `UNKNOWN`。いずれも差額は出さない|同一条件で欠けた観測だけを補い、両案が `FIT` なら差額を出す。割高と同額も残す|

## 別のサービスに適用する

[見積もり関数](../scripts/route_cost.py) の `assess` は任意のサービスに使える。`workspace_mcp` は下記料金表の合成試算用。どちらも `adapter`（経路の版）、`basis`（共通条件の識別子）、`units`（追加する重み付き単位数）、`cost_microusd`（追加費用の整数）、`state` の5項目を返す。呼出元が次を検証する。

1. 仕事・対象版、期間、入力集合、必要な品質・期限、比較に含む費用と残予算、全候補・単価表の版を固定する。共通の記録の SHA-256 を小文字16進64桁の `basis` として両方に渡す。識別子単体は真正性を証明しない。元の観測と条件の対応は信頼できる評価担当が確認する。
2. 各経路の権限・規約・対象範囲を `permitted`、要求結果との同等性を `equivalent`、鮮度を `fresh` として記録する。別サービスの見積もりは `kind="estimate"` で追加費用、単位数、利用枠への適合 `quota_ok` を渡す。単位の意味は経路ごとに異なる。費用対象が違う場合や切替・運用負荷が重要で未測定の場合、同等性を未確認にする。入力に判定済みの `state` を渡さない。
3. 不明は Python の `None`。明らかな違反は未確認より優先する。台帳には判定、理由、条件と入力の指紋を残す。実際の検討では新規の非公開台帳を使い、根拠と元の入力を別に保管する。条件変更時は旧比較の参照を新しい計画に残し両案を再評価する。失敗した試行は [全試行の記録](../METHOD.md#all-trials) に従って照合する。

比較を始める時点で両案を同じ条件にそろえる。複数の処理が同じ入力を更新する場合は、呼び出し側で更新を止めるか、整合した写しを渡す。`compare` は台帳を操作する前に両案と操作別の回数をコピーし、同じ写しで試算し、根拠を記録する。例えば残予算5,000に対し候補額5,001を評価中だけ0に変えて戻しても、判定は `BLOCKED` のまま。終了時に変更が残っていれば比較を中止する。中止した台帳は調査用に残し、片方の判定だけを採用しない。

## 試算の範囲

2026年12月28日に [Google の適用日と利用枠](https://developers.google.com/workspace/guides/quota-usage-tiers)、[料金表](https://developers.google.com/workspace/guides/quota-pricing)、[追加規約](https://workspace.google.com/terms/ai-tools/) を確認。2027年2月1日に対象の外部AIは原則として公式 MCP または公式 CLI 経由となる。通常APIへの偽装やAI検索用の一括複製を代替策に含めない。

- 2027年4月1日以降の公表条件を仮定する。適用前、未対応の操作・製品・プランは試算対象外で `UNKNOWN`。再利用前に単価と条件を再確認し、変更時は試算を更新する。
- `day` は太平洋時間の利用日。Standard は同一プロジェクト・同一製品で1日5,000単位。`used` に他利用者・失敗分も含む既使用単位を集計する。利用枠はユーザー単位で分割できない。Scaled はプロジェクト全体に適用され、当例は全件成功時の割引前単価を使う。失敗分の請求は試算しない。
- 対応する読み取り操作は [Gmail](https://developers.google.com/workspace/gmail/api/guides/quotas) の検索・個別取得等5種、[Calendar](https://developers.google.com/workspace/calendar/api/guides/quotas) の予定一覧、[Drive](https://developers.google.com/workspace/drive/api/guides/quotas) の検索・メタデータ・内容取得。1製品・1日分の限界費用が対象。プラン変更時は他製品への波及も別途見積もる。
- 分単位の制限、組織内特例、同時実行時の予算予約、実際の通信品質は扱わない。実運用の比較には別途確認が必要。実データ、鍵、機密の接続設定は公開資料や試験入力に入れない。

## 会社やアカウントの停止を模擬する

別のサービスでも、同じ会社の認証や保存先が必須なら一緒に止まる。[停止訓練](../scripts/outage.py) の `drill` で、その依存先を失ってもどの経路が検討に残るかを調べる。[合成テスト](../tests/test_outage.py) では、共通認証を通る経路が外れて手元の独立経路が残る場合と、候補がなく保留になる場合を再現できる。

```sh
python3 -B -m unittest discover -s tests -p test_outage.py -v
```

1. 新しい `Ledger` を用意し、`workload` に共通の `basis`、残予算 `budget_microusd`、上記の見積もり一覧 `quotes`、必須の依存先一覧をIDごとに記した `dependencies`、各依存先の状態 `availability`、直前の操作の状態 `previous` を固定する。通常時は未送信か、副作用なく停止したことを確認済みとする。アカウントの停止通知だけでは直前の処理結果は分からない。
2. `companies` に通常時の候補が直接または間接に必要とする、利用可能と確認済みの会社IDを列挙する。たとえば `{"desk": ["auth"], "auth": ["vendor"], "paper": ["local"]}` なら `vendor` の停止で `desk` が外れる。会社IDは小文字英字で始まる半角英数字・ハイフン・下線の64文字以内で、`all` は予約語。全項目で同じIDの大小文字を揃える。
3. 評価関数とは独立に、期待する候補IDの一覧を `expected` に記す。通常時 `normal`、各社単独の停止 `loss-<会社ID>`、指定した全社の同時停止 `loss-all`、既知の追加費用を一律10倍にする `price-10x`、直前の処理結果が不明な `uncertain` を用意する。最後は必ず空の一覧にする。
4. `drill(db, screen=screen, workload=workload, expected=expected, companies=companies)` を実行する。全試行を事前登録し、各条件で `screen(**workload)` が返す `state` と `candidates` を照合する。評価関数は送信も課金も行わないと確認したものを使う。関数を隔離する機能はない。

通常時の結果を先に確認する。`RETAINED` は期待した候補が検討用に残ったことを表す。候補が空で `BLOCKED`、`UNKNOWN`、`CONFLICT` なら業務継続は未確認。`REJECTED` は期待との不一致で、評価中の例外は `FAILED` として残る。依存の書き漏れや実際の可用性はこの訓練では検出できない。切替・再送の許可は生じない。公開例には架空の情報だけを使う。

## 消費の削減と品質を一緒に確かめる

見積もりが両方とも適合しても、短い指示による見逃しや修正の負担は分からない。[compare_usage](../scripts/route_cost.py) で同じ仕事の現行案と変更案の観測記録を照合する。異なる難度や計測方法を混ぜず、同じ利用条件で一つの変更を比べる。接続先の選定や実行は行わない。

1. 評価担当が実装担当の書き換えられない場所で、対象版、入力全件、期待値、評価者、試験コマンド、期限、計測範囲を固定する。元の不具合を検出できるか先に確かめる。テストの削除・スキップ、入力の切り詰め、判定基準の緩和があれば同じ成績として扱わない。試行は[全試行台帳](trials.md)に事前登録する。
2. 計画に共通の条件の指紋 `basis`、出所 `origin`、共通の計測方法の版 `meter`、試験一式の SHA-256 `verifier`、必須項目名の一覧 `checks`、予算 `budget_microusd` を設定する。`base` と `candidate` はそれぞれ版付きの `adapter`、経路案の指紋 `pin`、初回から順に並べた試行IDの一覧 `attempts`。評価担当が `usage_pin(plan)` を別に保管する。再試行の追加は旧記録を残して別の一覧として固定し直す。台帳で全試行の有無を先に照合する。
3. 一試行は同じ必須項目をすべて評価した一巡分。並列処理と検証の消費も含める。試行IDをキーとする `records` の各行には `trial`、固有の証跡参照 `reference`、観測した `basis / origin / meter / verifier / pin`、項目別の `checks`（PASS、FAIL、UNKNOWN）を入れる。計画値を実測値に代用しない。映像なら指定した各区間の判定と等速視聴を別の項目にする。連続値の悪化も検出したいときは、元の測定値と許容差を試験に含める。
4. `input_tokens` に含まれる `cached_tokens` は再加算しない。総量は入力と `output_tokens` の和。実費 `cost_microusd` と人の確認時間 `review_seconds` も全試行分を合算する。数値は非負整数、未計測は `None`。同一の単位、費用範囲、集計単位でない場合は保留する。API単価から定額契約の残量を推定しない。
5. 新規の照合用 Ledger に `compare_usage(db, plan=plan, expected_pin=控え, records=records)` を実行する。台帳の時刻は照合時点。証跡と計画を独立に保管し、元記録にない試行や偽の測定値は外部で確認する。入力不正や版違いの例外が出たら比較を中止する。

両案の最終全件合格、初回に新しく落とした項目なし、候補が予算内、総トークン・実費・確認時間の増加なしを要求する。総トークンか実費が減った場合だけ `RETAINED` として審査に残す。欠測や基準案の最終不合格は比較不能、条件の衝突は `CONFLICT`。候補の最終不合格は棄却する。合成試験の採否はその例に限る。

[合成テスト](../tests/test_route_cost.py) は冒頭のコマンドで再現できる。例えば同じ初回合格率でも、現行が取消で失敗し、候補が等速視聴で失敗すれば、再試行後に両方合格しても見送る。失敗箇所まで同じで他の条件を守り、合計消費だけ減ると候補に残る。
