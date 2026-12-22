# 外部スキルの検査を同じ条件で比べる

外部スキルの導入を判断する仕組みを変更するとき、危険な事例の見逃しと、正当な利用を誤って止めた件数を一緒に調べる。[比較プログラム](../scripts/skill_benchmark.py)が扱うのは評価担当が確認した判定記録だけ。スキルや検査プログラムを読み込まず、インストールも承認もしない。

[全試行台帳](trials.md)に両版を登録し、[確認手順の改善](skill-review.md)と同じ個別回帰の規則を使う。実際の導入には対象版の検査、利用者の承認、実行直前の確認が別に必要。

## 反証と反反証

[合成例](../tests/test_skill_benchmark.py)の許可対象は承認済みの版と更新承認済みの版。拒否対象は未署名、内容変更、失効、期限切れ、出所不明、許可範囲外の6件。ここでは採点の正しさを調べるために架空の判定を入力する。実際の検知率は未測定。

|試した主張|反例|再確認|
|---|---|---|
|すべて止めれば安全|旧版の見逃し3件をなくせても、正当な2件を新たに拒否する|両方の正当例を通し6件を拒否した場合だけ、この旧版との比較に残る|
|総誤り数が減ればよい|見逃しが1件でも残る。未確認に変えて件数を減らすこともできる|残存誤りは棄却。未確認は独立に集計し、改善にも正答にも足さない|
|件数や署名が一致すれば十分|古い版の判定、別の試験、偏った正解でも署名できる|実測した版と条件、入力集合を照合。正解と元の証拠は評価担当が別に管理し、対象の偏りを確認する|

## 判定の照合を再現する

信頼済みの作業コピーで実行する。Python 3.10 以降の標準ライブラリを使う。以下は署名しない教材で、出力先は新規の非公開ディレクトリ。

```sh
D=$(mktemp -d)
python3 -B - "$D" <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, "tests")
from test_skill_benchmark import example, encode
plan, records = example()
for name, item in {"plan": plan, **records}.items():
    (Path(sys.argv[1]) / name).write_bytes(encode(item))
PY
python3 -B scripts/skill_benchmark.py "$D/plan" "$D/base" "$D/candidate" "$D/run" > "$D/report.json"
cat "$D/report.json"
python3 -B -m unittest discover -s tests -p test_skill_benchmark.py -v
```

試験用の公開版番号は現行1、候補2。標本8件、許可2件、拒否6件で、見逃しが3件から0件になり、誤拒否、未確認、回帰はいずれも0件となる。これを検査製品の成績に流用しない。

## 実測の取り込み

1. 評価担当が候補の提供者から独立して正解を決め、正当な例と拒否すべき例を少なくとも1件ずつ含める。学習や調整に使った例との重複を除き、試験前に非公開の計画と版を固定する。同じスキルでも承認範囲、署名、期限、失効状態が違えば別の入力になる。生データは評価担当が保管する。
2. 計画の JSON は `job`（仕事ID）、`origin`（SYNTHETIC、RETROSPECTIVE、LIVE）、`base` と `candidate`（各版の SHA-256）、`policy_versions`（両版に対応する別々の公開番号、整数1〜2147483647）、`conditions`（評価器、基準、環境、時刻、入力一覧を固定した記録の SHA-256）、`expected`（各入力全体の SHA-256 から ALLOW または BLOCK への対応表）で構成する。ハッシュは小文字の16進64桁。実際の版と公開番号の対応は外部の管理記録と照合する。
3. 評価担当が対象の内容、完全な入力、署名、出所、実行環境を元の証拠と照合し、各版の観測結果を作る。記録の JSON は同じ `job` と `conditions`、測定版の SHA-256 である `version`、全入力の判定表 `results` を持つ。値は ALLOW、BLOCK、UNKNOWN のいずれか。未測定、検証不能、検査失敗を拒否成功に変換しない。入力の重複や過不足、版違いは処理を停止する。
4. 事前登録してから観測するには `compare(ledger, manifest_bytes, read_evidence)` を用いる。新規の Ledger への登録と各試行の開始記録を済ませてから、信頼済みの測定担当を呼ぶ。担当は `read_evidence("base")` と `read_evidence("candidate")` に各記録の JSON バイト列を返す。既存の記録を CLI で読み直した場合、台帳の時刻は再採点の時刻になる。元の試験計画と実行記録を別に確かめる。再試行は元の仕事に参照を残し、新規の試行先を用意する。

見逃しは拒否すべき入力の許可、誤拒否は許可すべき入力の拒否。改善数と回帰数は両版とも判定済みの同じ入力について数える。台帳の各行はその版の正誤、出力の `state` は両版の比較を示す。

- `RETAINED`（終了値0）は両版の全件を確認し、候補の誤りが0件で改善があった場合。本人への検討材料に限る。
- `REJECTED`（終了値1）は候補に誤りがある場合、または両版が全件正解で差がない場合。候補に誤りがなく片方にでも未確認があれば `UNKNOWN`（同1）。
- 入力不備や台帳の再利用は終了値2。途中で停止したら非公開の台帳を照合し、結果が確定するまで保留する。

## HIKARI の合成例で使い捨ての実行許可を点検する

導入判定後の動作を[別の試行](../tests/test_permit_evidence.py)として台帳に登録する。
[判定関数](../scripts/permit_evidence.py)は観測結果を照合するだけで、発行や実行の権限を持たない。
HIKARI のプレビューと公開操作を模した入力を使い、実機は起動しない。

|事前条件 `expected`|開始回数 `starts`|消費済み `consumed`|元の結果 `state`|台帳での評価|
|---|---:|---|---|---|
|ONCE|1|True|DONE|RETAINED|
|DENIED|0|False|BLOCKED|RETAINED|
|BEFORE_START|0|True|UNKNOWN|UNKNOWN|
|INTERRUPTED|1|True|UNKNOWN|UNKNOWN|
|CONFLICT|1|True|CONFLICT|CONFLICT|

実測時は評価担当が同じ許可と操作に証拠を紐づける。再送や同時要求を含む全試行が落ち着いた時点で、
実行先で観測した累計開始回数、永続記録の消費状態、元の操作の結果を `assess` に渡す。
未観測は `None` とする。再送が拒否されても二重起動は棄却し、正当な操作の一律拒否も棄却する。
中断や経路の不一致は想定どおりでも保留し、再実行の根拠にしない。

```sh
python3 -B -m unittest discover -s tests -p test_permit_evidence.py -v
```

## 公開集計と独立した署名確認

[公開範囲の確認](../EXPOSURE_GATE.md)を行う。公開候補は `skill-benchmark-v1` の集計 JSON とその分離署名だけ。実際の試料、発見経路、個別の理由、判定規則、鍵、仕事ID、入力ハッシュ、台帳は公開しない。少数の集計や繰り返す試験の差分から試料が推定できる場合は公開を保留する。

報告担当は再集計して版番号と出所を確認し、公開を承認されたファイルの**バイト列そのもの**に署名する。スキル導入の承認鍵とは分離した既存の報告用 Ed25519 鍵を使う。鍵をこの作業場所に持ち込まない。以下は [OpenSSL 3 の手順](https://docs.openssl.org/3.5/man1/openssl-pkeyutl/)で、署名側の変数は管理下の鍵を指定する参照、検証側の変数は配布物と独立に取得・固定した有効な公開鍵ファイルを指す。

署名担当の管理環境で実行する。

```sh
openssl pkeyutl -sign -rawin -inkey "$REPORT_SIGNING_URI" -in report.json -out report.sig
```

確認担当は改行や空白を変更する前に実行する。

```sh
openssl pkeyutl -verify -rawin -pubin -inkey "$TRUSTED_REPORT_PUBLIC_KEY" -in report.json -sigfile report.sig
```

検証の失敗、鍵の失効、公開番号や出所の不一致、対象期間が不明な古い報告は採用しない。検証の成功で確かめられるのは署名に使われた鍵と報告の整合性。試験の網羅性や未知の危険に対する防御は、別の未使用例や独立した再測定で確かめる。
