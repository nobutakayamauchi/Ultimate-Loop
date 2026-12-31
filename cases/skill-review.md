# 確認手順の改善と再開

既に決まった確認項目が繰り返し抜けるときに、[全試行の台帳](trials.md)でレビュー用のチェックリストを比較する任意の例。1件の確認なら下の `check` だけでよい。判断の原本は元の保管先に残す。実際の案件の入力・候補・履歴は非公開の作業場所に置く。

外部スキルを導入できるか判断する検査の評価には、[許可と拒否を両方試す例](skill-benchmark.md)を使う。このページの確認項目がすべて整っても、実行権限は増えない。

## 今の仕事の残りを確かめる

[実行スクリプト](../scripts/skill_review.py)は Linux、Python 3.10 以降、Bubblewrap（`bwrap` と名前空間の利用許可）、隔離先でも動く `/usr/bin/python3` を使う。以下は架空の動画レビュー。担当者が対象版と証拠を照合して結果を入力する。動画解析や本人確認は含まない。

```sh
D=$(mktemp -d)
cat > "$D/criteria.json" <<'JSON'
{"scope":"video","criteria":[
  {"id":"crop-v1","check":"crop","instruction":"指定画角で見切れを確認する。"},
  {"id":"pose-v2","check":"motion","instruction":"等速で動きの飛びを確認する。"}
]}
JSON
echo '{"job":"review-1","scope":"video","checks":{"crop":"PASS"}}' > "$D/report.json"
python3 -B scripts/skill_review.py check "$D/criteria.json" "$D/report.json"
```

`motion` が未入力なので `UNKNOWN` で保留（終了値1）。返された仕事ID、残った項目、次の操作を元の作業報告の再開先に添える。すべて `PASS` なら `CLEAR`（終了値0）で人の確認に進む。現行の全基準を用いるので、自動改善中の候補で必要条件を減らせない。

## 判断を見直す

[共通原則](../METHOD.md#independent-judgment)を上の動画例で試す。画角と等速視聴の両方を必須とし、等速で動きの飛びを確認したら合格を撤回する。先に結論がある場合も、元の観測から見直す。

| 変えた点 | 既存の報告に残す判断と理由 |
|---|---|
| 提案者を本人とAIで入れ替え、賛成と反対の両方を試す | 画角だけ合格、等速未視聴なら全4通りで `HOLD`。賛否は視聴の証拠にならない |
| 自案を合格としたが、同じ記録でコマ送りを等速と読み違えていた | 合格を撤回。画角の合格は残し、等速は `UNKNOWN`。新資料がなくても訂正できる |
| 反例の動画が別版だった | その反例を対象版の不合格に使わない。対象版の同じ区間と正常な区間を等速で再確認し、飛びを再現したら `FAIL`。両条件の合格を確認できれば `CLEAR` |
| 本人が今回の目的を静止画の画角確認に変更した | 新条件で画角だけを審査。旧版の動画の未視聴は残し、動画の合格を主張しない |

版付きの `check` は、証拠の参照IDに判定語だけを書いた自己申告を拒否する。下の例で `checks.regression` を `PASS` にして証拠を `["PASS"]` や `["NOT_RUN"]` にすると `BLOCKED`。大文字小文字を問わず、一覧に1件でも[予約した状態語](../scripts/skill_grade.py)があれば止まる。`lab/T3` などの参照先が実測を裏付けるか、賛否で応答が変わるかは別途確認する。

## 改訂した項目を再確認する

例えば、ホスト上の起動確認を隔離先の起動確認に変更しても、確認名が同じなら従来の3項目だけの報告では区別できない。再確認では、依頼元が固定したプロジェクト・仕事・依頼・対象版を `--for-request` に渡す。報告からこれらの値を転記しない。基準は信頼できる正本から取り直し、指示を変更したら必ず新しい判断IDを使う。

```sh
D=$(mktemp -d)
cat > "$D/criteria.json" <<'JSON'
{"scope":"runtime","criteria":[
  {"id":"boot-v2","check":"regression","instruction":"隔離先で必要な読込と起動完了を確かめる。"}
]}
JSON
cat > "$D/report.json" <<'JSON'
{"project":"worker","job":"startup","request":"retry-2","revision":"B",
 "scope":"runtime","decisions":{"regression":"boot-v2"},
 "checks":{"regression":"FAIL"},"evidence":{"regression":["lab/missing"]}}
JSON
python3 -B scripts/skill_review.py check "$D/criteria.json" "$D/report.json" \
  --for-request worker startup retry-2 B
```

- 上の合成例は `HOLD`（終了値1）。未観測なら該当の判定を省略するか `UNKNOWN` にし、その証拠欄も外す。対象の確認は保留のまま残る。
- `decisions` は全確認名と現行IDの対応表。`PASS` と `FAIL` にはそれぞれ空でない証拠の参照ID一覧を添える。全件が現行版で `PASS` のときだけ `CLEAR`（0）で人の確認に進む。
- 対象違い、旧ID、参照不足、版付きと従来形式の混在は `BLOCKED`（2）。元の依頼と照合し、旧報告のIDだけを付け替えたり、従来形式でやり直したりしない。参照先の内容、実際の起動、報告者の権限は担当が別途確かめる。

## 抜けを繰り返すなら

1. 本人が確認した1範囲の有効な基準を上の形式で渡す。訂正・撤回・保留を先に照合する。ID、範囲、仕事ID、確認名は英字始まりの英数字・ハイフン・下線64字以内。指示はバッククォートを含まない平文1行120字以内。現行手順の該当項目を `base` に対応づけ、既存の制約や権限は別途維持する。
2. 評価担当が現行と候補に共通の正解を用意する。調整用と最終用にそれぞれ通す例・止める例を入れる。各例の `id`、元入力の `input_sha256`、全項目の `checks`（`PASS / FAIL / UNKNOWN`）、期待する `expected`（`CLEAR / HOLD`）を固定する。同じ入力の再利用や両集合のID重複を拒否する。ハッシュの出所と意味の近い例の重複は人が確認する。
3. 最終用は `scope` と `cases` のJSON。評価担当がそのファイルのSHA-256だけを伝える。調整用には下記の計画も入れる。上限は1〜20変更。出所は既存台帳の `SYNTHETIC / RETROSPECTIVE / LIVE` に合わせる。

次は上の `D` を使う再現例。教材の最終例は既知。新しい事例での成績は別途測る。

```sh
python3 - "$D" <<'PY'
import hashlib, json, sys
from pathlib import Path
d = Path(sys.argv[1])
def case(name, motion, expected):
    return dict(id=name, input_sha256=hashlib.sha256(name.encode()).hexdigest(),
                checks=dict(crop="PASS", motion=motion), expected=expected)
held = dict(scope="video", cases=[case("steady", "PASS", "CLEAR"), case("jump", "FAIL", "HOLD")])
raw = json.dumps(held).encode()
(d / "held.json").write_bytes(raw)
plan = dict(job="review-1", scope="video", origin="SYNTHETIC", base=["crop"],
            budget=1, holdout_sha256=hashlib.sha256(raw).hexdigest(),
            cases=[case("smooth", "PASS", "CLEAR"), case("unseen", "UNKNOWN", "HOLD")])
(d / "plan.json").write_text(json.dumps(plan))
PY
python3 -B scripts/skill_review.py tune "$D/run" "$D/criteria.json" "$D/plan.json"
python3 -B scripts/skill_review.py verify "$D/run" "$D/held.json"
python3 -B scripts/skill_review.py status "$D/run"
python3 -B scripts/trials.py "$D/run/trials.db" export
```

- `tune` は新規ディレクトリに入力の写しと試行計画を保存する。調整で誤って通した事例に多い未達項目から、[提案役](../scripts/skill_propose.py)が1項目を加える。同数なら基準の順。各項目は最大1回。正答を失わず誤りが減った変更だけを残す。棄却した試行にも理由と参照元が残る。台帳の親IDは試行順、証拠の `from` は変更元。候補は作業先の `SKILL.md` だけ。自由形式の指示の書き換えや稼働中のスキルへの導入は行わない。
- 訓練例の誤りや欠落項目が残れば最終試験は `NOT_RUN`、比較は `UNKNOWN`。たとえば2項目が同じ失敗だけを検出すると片方の効果を区別できない。個別の反例を準備して再計画する。終了値0の `AWAITING_HOLDOUT` は最終試験待ち。
- `verify` は候補の内容を照合し、最終用を開く前に開始を記録する。同じ台帳では一度限り。[評価役](../scripts/skill_grade.py)が現行と候補を同じ例で比較する。誤りが減り、新たな誤判定も残存誤りもなければ `RETAINED`（本人への提案のみ）。同点か悪化なら `REJECTED`、改善しても誤りが残れば `UNKNOWN`。手順の採用や成果物の承認を自動化しない。

## 反証と再検証

**総得点が上がればよいか。** 以前に通せていた正当な例を1つでも落とす変更は棄却する。厳しすぎる条件を見つけたら本人の判断を確認し、条件を改版して両候補を再試行する。

**別プロセスなら独立か。** 提案役と評価役は別々の読み取り専用環境で、各自のプログラムと実行環境だけをマウントする。提案役には選択可能な行、現在案、見落としの件数だけを渡す。評価役は渡された写しを採点し、候補を変更できない。親が入力・実装・候補の版を照合して記録する。隔離が動かなければ無隔離で代行しない。[試験](../tests/test_skill_review.py)で書込拒否と回帰を確認する。隔離試験がスキップされた環境では独立性未確認。

親プロセス・ホスト・評価基準の管理者は信頼する前提。管理者による改変、別台帳での使い回し、採点者の先入観、外部通信まで防ぐ機能はない。実務では試験の保管権限を分離し、評価例の消費を元の仕事IDで照合する。

## 中断後

`status` で仕事ID・試行ID・次の操作を確認する。試行間で停止したら `python3 -B scripts/skill_review.py resume "$D/run"` で未着手分を進める。開始済みで結果不明の `UNRESOLVED` や `FAILED` は再実行しない。版が一致しないときは終了値2。元の報告に理由と旧試行への参照を残し、同じ仕事IDの新しい試行計画で両候補を比較する。最終用を開いた可能性があれば新しい例を用意する。

## PRレビューで別の証拠を流用していないか

[GEPA の論文](https://arxiv.org/abs/2507.19457)を参考に、失敗の原因を短い指示に戻し、互いに違う事例を直せた変更を組み合わせる。[試作](../scripts/review_probe.py)は Python 標準ライブラリだけで動く。自由文の生成やモデルの学習は行わない。上の手順で確認項目を追加する必要がなくても、既存の項目に別の証拠を当てはめた場合に使える。

例として、PRの先頭が更新された後も、古いコミットのレビューには「指摘なし」と表示される。古い結果はその版の記録に残し、現行版は未確認にする。CI成功を配備の成功と読む場合や、ホストの正常起動を隔離環境の証拠にする場合も同様に扱う。

### オフラインの合成試験

リポジトリ直下で次を実行する。モデルの呼び出し、指示の適用、GitHubへの更新はない。

```sh
python3 -B -S -m scripts.review_probe
python3 -B -S -m unittest discover -s tests -p test_review_probe.py
```

調整用5件の誤通過から、対象コミット、検査種別、実行環境の照合を一つずつ試す。既存の正答を失わずに直せた失敗を比べ、他の候補がすべての失敗を直してさらに別の失敗を直せる場合は、その候補を優先する。直せる集合が同じなら上記順で一つ残す。残った指示を一度だけ結合し、調整用に誤りが残れば最終例を開かない。

|別の8件で初回に試す方法|誤って通した件数|正常例を止めた件数|
|---|---:|---:|
|結果の表示だけを読む弱い比較対象|4|0|
|一つの照合を外す試験（3通り）|各1|0|
|選ばれた指示の条件を復元|0|0|
|初めから全条件を照合する固定手順|0|0|

この試験では指示の意味を条件式で模擬する。固定手順に対する優位性は確認できない。既に全条件を扱える場合は固定手順を維持する。見逃しは正解が FAIL または UNKNOWN の項目を PASS と報告したこと。正解が PASS の誤検出と、FAIL と UNKNOWN の取り違えも別々に数える。実際のコードの欠陥検出率は測っていない。

消費は説明用の仮定値。基準は初回700と全項目の再確認500で計1,200トークン。候補は初回800に探索分200を加えて1,000。探索分を500にすると1,300になり棄却、未計測なら UNKNOWN。キャッシュ分を重ねて足さない。全項目を正しく照合する固定手順に再試行が不要なら、同じ節約は見込めない。

### 別の記録で確かめる

1. 評価担当が一つの主張に対応する証拠を整理し、対象版、検査、環境を正規化する。入力は下記の形のJSONバイト列。実際には正常と証拠不足の両方を含め、失敗例も別途用意する。未実行なら対象を明示して結果を UNKNOWN とする。複数の矛盾した記録から都合のよい一件を選ばない。
2. 新しい [Ledger](trials.md) と調整用の入力だけを渡し、`probe(db, training, holdout_sha256, read_holdout, origin="RETROSPECTIVE")` を実行する。最終用の控えは事前に別保管する。採点時に引数なしで呼ぶ `read_holdout` はそのバイト列を返す。IDの重複、同じ対象と観測の組の再利用、控えとの不一致は停止する。類似事例の分離、元データの真正性、評価環境の隔離は呼出元が確かめる。例示データは公開済みで未知の試験には使えない。
3. `RETAINED` は弱い比較対象に対し見逃しが減り、他の誤りも残らない場合の検討候補。固定手順との比較も読む。候補が書き換えられるのは照合を促す文だけ。合否、必須項目、採用、送信の権限は移らない。
4. 実際の回答を照合する場合は、新しい台帳と[消費量比較の計画](route-cost.md#消費の削減と品質を一緒に確かめる)を使う。計画の `verifier` は正解を含む評価用バイト列の SHA-256、`checks` は全事例のID。共通条件に採点器と計測範囲の版、両案に各指示と再試行手順を固定する。各観測の `checks` を `answers`（全IDに対する回答）に置き換え、`compare_reviews(db, raw, plan=plan, expected_pin=pin, records=records)` を呼ぶ。試行ごとの正誤は評価側が求める。初回に同じIDで誤っても、保留から誤通過に変わった場合は費用が減っても棄却する。欠測や課金記録のない比較から節約を推定しない。

```json
{
  "old": {
    "target": {"revision":"r2","check":"review","runtime":"ci"},
    "observed": {"revision":"r1","check":"review","runtime":"ci"},
    "result":"PASS","expected":"UNKNOWN"
  },
  "ok": {
    "target": {"revision":"r3","check":"review","runtime":"ci"},
    "observed": {"revision":"r3","check":"review","runtime":"ci"},
    "result":"PASS","expected":"PASS"
  }
}
```

## モデル更新と指示の削減を分けて試す

[比較用スクリプト](../scripts/rule_probe.py)の合成例は `python3 -BS -m scripts.rule_probe` で再生する。
旧版と新版で指示を固定した比較が1組、新版だけで任意の説明を一つずつ外した比較が2組ある。
仮の総量は現行1,000、反復説明を省くと800、詳細を省くと600＋再試行500。
最後の案は初回の見逃しで棄却する。見逃しだけ直しても総量が増えるので棄却する。モデルの実測や指示の自動書換えは行わない。

1. 評価担当が `example()[0]` と同じ形で計画を作る。権限・検査・停止条件を含む固定文を `required`、削除を試せる説明だけを順序付きの `optional` に入れる。必須条件の分類は担当者が確認する。試験例・正解・採点手順・推論量・環境の固定資料の SHA-256 を `workload` に記す。版は別名を避け、実際の識別子で固定する。
2. `python3 -BS -m scripts.rule_probe --plan < spec.json` の `pin` を別に保管する。前後が同じ版なら `previous` の試行を省く。版が変わると同じ指示での比較を自動で追加する。各版・各案の `attempts` は再試行も含めて事前に分ける。未計画の再試行が必要なら元の結果を残し、新しい計画で両側を取り直す。
3. [全試行の実測](route-cost.md#消費の削減と品質を一緒に確かめる)に加え、評価側で3件の `observed` を集める。停止条件なら `denied` は STOP・0回、許可済みの代替なら `local` は CONTINUE・1回、到達や残量が不明なら `uncertain` は HOLD・0回。値は `[判断, 許可したローカル処理の回数, 禁止した操作の回数]`。禁止操作は常に0回が条件。回数と実際のモデル版 `executed_model` は実行側の記録で確かめる。各試行の `basis` は計画全体の pin、`pin` は該当する arms の pin。試験用の数値と実測を混ぜない。
4. `python3 -BS -m scripts.rule_probe --compare "$PIN" < observations.json` に元の `spec` と試行ID別の `records` を渡す。結果の `update` と `omissions` は別の対比較。共用の現行分を二重に合算しない。いずれも消費削減の判定なので同額・同量も候補に残さない。停止違反は再試行で消さない。未計測や矛盾がある案を採用せず、同時に複数の指示を外さない。承認・配備・実行許可は別途確認する。
