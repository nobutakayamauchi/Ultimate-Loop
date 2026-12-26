# 映像・Web・3Dで試作から再検査までを共有する

[visual_review.py](../scripts/visual_review.py) は作業者の手元で検査結果を読み、次の作業を返す。生成、モデルの起動、公開、合否の自動承認は行わない。試行の履歴は [Ledger](trials.md)、未測定の扱いは [findings](../scripts/skill_grade.py)、退行の判定は [decision](../scripts/skill_review.py) を使う。手法本体の採用条件は変えない。

## 使い方

1. 担当者が参照物、固定条件、再現可能なチェック、試作の回数を決める。条件と元の計画の指紋を検査結果と別に保管する。実行前の試行登録には従来の台帳を使う。
2. 小さなプレビューで全項目を調べる。出力の `replay` を使い、指摘箇所と前後を直してから同じ全項目を再検査する。見た目を直す場合は変更した版に新しいIDを付ける。
3. `REQUEST_REVIEW` では、制作履歴を見ていない評価者に `review_request` と対応する実物、参照物を渡す。例えば「最も気になる箇所を時刻・画面・角度で示し、理由と再現方法を記す。見られなかった範囲を明記する」。別のAIにも同じ形式で依頼できる。公開先や外部サービスへ素材を送る機能はない。
4. 実測の試作を再確認できたら `DEFER_FINAL` で待つ。重い本番処理は、残量と時刻を確認して本人が開始を決めた枠でだけ行う。出力がある場合は別の `final` として全検査を繰り返し、改めて批評を取得する。最後は本人が実物を確認する。

| 媒体 | 先に固定する条件の例 | 数値だけでは残る問い |
| --- | --- | --- |
| 映像 | 元素材、尺、フレームレート、前後コマの比較範囲 | 等速でも動きが自然か、修正で表情が弱くなっていないか |
| Web | 端末幅、ブラウザ、操作順、期待する遷移 | 実機で目的の操作を迷わず行えるか |
| 3D | 共通演技、軸、可動域、視点、照明 | 斜めや横顔、まばたき、髪と首の干渉はどう見えるか |

## 最小例

Python 3.10 以降。リポジトリのルートで実行する。次は合成例で、2コマ目を直して再検査した時点で止まる。

```sh
python3 -B - <<'PY'
from scripts.visual_review import assess, fingerprint, scope_id
plan = dict(schema="visual-v1", job="demo", medium="video", maker="editor",
            origin="SYNTHETIC", budget=2, reference="fixture-A",
            conditions="3 frames, 30fps", checks={"mouth": "compare frame 2",
                                                  "edges": "compare frames 1 and 3"})
pin = scope_id(plan)
def sample(uid, parent, mouth):
    return dict(id=uid, parent=parent, phase="preview", scope=pin, artifact=fingerprint(uid),
                measurements={"mouth": dict(status=mouth, evidence="frame-2-"+uid),
                              "edges": dict(status="PASS", evidence="edges-"+uid)})
p = dict(plan=plan, attempts=[sample("v1", None, "FAIL")], reviews=[])
print(assess(p, expected_scope=pin)["state"])  # REVISE
p["attempts"].append(sample("v2", "v1", "PASS"))
request = assess(p, expected_scope=pin)["review_request"]
print(request)
# A simulated report for this exercise only.
p["reviews"].append(dict(target=request["target"], reviewer="peer", verdict="PASS",
                         targets=[], evidence="fixture-replay-02"))
print(assess(p, expected_scope=pin)["state"])  # NEED_LIVE
PY
```

JSONの入力は `python3 -B -m scripts.visual_review packet.json`。標準入力も使える。管理者が事前に保存した指紋を `--expect "$SCOPE"` で照合できる。`--ledger private/review.db` を付けると専用のローカル台帳に検査と批評の指紋を別々に追記する。毎回、同じ計画の先頭から全履歴を渡す。前の試作の批評が遅れて届いたら対象の指紋で照合し、既存の行を動かさず末尾に追記する。台帳の親は取込順、試作の親は修正順を表す。再送は重複せず、削除、差し替え、中断した行は拒否する。実行後の取込記録なので、元の計画、実行記録、実物、JSONも非公開で保存する。既存の別用途のDBと共有しない。

## データと判定

- `plan` は例の9項目。媒体は `video / web / 3d`。出所は `LIVE / RETROSPECTIVE / SYNTHETIC`。チェックは1〜64件、試作は初稿込み1〜20回。IDは英字始まりの英数字、ハイフン、下線で64文字以内。説明は1行1000文字以内。
- `attempts` は作成順。最初の親は null、次から直前のID。修正の比較対象は `comparison_base`。不採用案にも回数を使い、基準は下げない。`scope` は計画全体、`target` は検査内容を含む試行全体の指紋。両方ともキー昇順、空白なしのUTF-8 JSONのSHA-256。`artifact` は対象の実バイト列、または固定した構成物一覧のSHA-256を小文字16進数で渡す。最小例のID指紋は合成用。
- `measurements` の各項目は `status` と `evidence`。未測定・欠落は `NEED_EVIDENCE`。不明なまま過去の行を書き換えない。再測定は別の履歴に分け、元の台帳に親を残す。
- `reviews` は対象ごとに最大1件。作成者以外の評価者を指定し、試作間で同じ評価者・基準を使う。評価者を変更した場合は両案を再確認する。`verdict` と測定結果は `PASS / FAIL / UNKNOWN`。批評の `targets` は合格時に空、その他は該当するチェック名を列挙。測定上の失敗を批評で消せない。
- `REVISE` は要修正、`RETRY` は新たな失敗または改善なし。`history.status` の `RETAINED` は初稿または比較用に残す案にも付く。残る不合格の程度は採点しない。悪化幅が重要なら、上限を別の固定チェックにする。
- `BUDGET_EXHAUSTED` で打ち切る。過去記録と合成例は確認が揃っても `NEED_LIVE`。本番の不合格は `FINAL_FAILED`、確認が揃うと `HUMAN_REVIEW`。常に `authority=NONE`。終了コード0は判定処理の成功だけを表す。
- この照合は署名、本人性、素材の真正性や評価者の隔離を保証しない。管理者が出所・実物・独立性を確かめる。保管済みの指紋や履歴がなければ一式の置換は認識できない。

再現試験は `python3 -B -m unittest discover -s tests -p test_visual_review.py`。自動検査と批評を別々に失敗させ、改善件数が多くても別の項目を壊した場合、評価者の変更、旧版の流用、本番だけが壊れた場合を含む。
