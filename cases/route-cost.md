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

## 試算の範囲

2026年12月28日に [Google の適用日と利用枠](https://developers.google.com/workspace/guides/quota-usage-tiers)、[料金表](https://developers.google.com/workspace/guides/quota-pricing)、[追加規約](https://workspace.google.com/terms/ai-tools/) を確認。2027年2月1日に対象の外部AIは原則として公式 MCP または公式 CLI 経由となる。通常APIへの偽装やAI検索用の一括複製を代替策に含めない。

- 2027年4月1日以降の公表条件を仮定する。適用前、未対応の操作・製品・プランは試算対象外で `UNKNOWN`。再利用前に単価と条件を再確認し、変更時は試算を更新する。
- `day` は太平洋時間の利用日。Standard は同一プロジェクト・同一製品で1日5,000単位。`used` に他利用者・失敗分も含む既使用単位を集計する。利用枠はユーザー単位で分割できない。Scaled はプロジェクト全体に適用され、当例は全件成功時の割引前単価を使う。失敗分の請求は試算しない。
- 対応する読み取り操作は [Gmail](https://developers.google.com/workspace/gmail/api/guides/quotas) の検索・個別取得等5種、[Calendar](https://developers.google.com/workspace/calendar/api/guides/quotas) の予定一覧、[Drive](https://developers.google.com/workspace/drive/api/guides/quotas) の検索・メタデータ・内容取得。1製品・1日分の限界費用が対象。プラン変更時は他製品への波及も別途見積もる。
- 分単位の制限、組織内特例、同時実行時の予算予約、実際の通信品質は扱わない。実運用の比較には別途確認が必要。実データ、鍵、機密の接続設定は公開資料や試験入力に入れない。
