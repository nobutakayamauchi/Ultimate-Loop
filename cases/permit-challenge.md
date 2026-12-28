# 公開コードで独立評価の反例を再現する

Nemotron 3 Ultra などの評価候補に、欠測時の挙動を説明できる入力例を作らせる小さな実験。評価対象は [公開済みの判定関数](https://github.com/nobutakayamauchi/Ultimate-Loop/blob/b2c118a8464fb37eaa25a5e6ef197288947e2da2/scripts/permit_evidence.py) だけ。モデルを呼ぶ機能や実行権限はこのリポジトリに追加しない。既存の [300通りの検査](../tests/test_permit_evidence.py) はそのまま残す。

## 評価者に渡せる範囲

レビュー済みの作業コピーで次を実行する。実行元はリポジトリのルート。外部通信は起きない。

```sh
umask 077
D=$(mktemp -d)
python3 -B -m scripts.permit_challenge --prompt > "$D/question.txt"
sha256sum "$D/question.txt"
```

固定した設問と公開ソースの計2,732バイト。SHA-256 は `41a1fedea0dbd38dd2b43db35d67af580eb9ed89baf50fa50b0c3d31fb5faa5c`。ソースが変わったら出力を止める。評価者にはこのファイルだけを提示する。過去の判断、テスト、解答、他の評価者の回答、作業用ディレクトリは渡さない。ツールや書き込み権限は与えない。

## 反証と反反証

`expected="ONCE"` で各例の `[starts, consumed, state]` を [assess](../scripts/permit_evidence.py) に戻す。下表は人が作った合成例。実モデルから得た記録は含まない。

| 目的 | 入力例 | 再現する結果 |
| --- | --- | --- |
| 欠測があっても二重起動は見逃さない | `[2,null,null]` | REJECTED |
| 欠測だけでは違反と断定しない | `[1,null,"DONE"]` | UNKNOWN |
| 観測された食い違いを残す | `[null,true,"CONFLICT"]` | CONFLICT |
| 必要な観測がそろった場合を確認する | `[1,true,"DONE"]` | RETAINED |

試験用の回答を作成し、再現する例を示す。実際の回答には外側の `challenge` をホストが付ける。正しい指紋だけでは応答元を証明できない。

```sh
cat > "$D/examples.json" <<'JSON'
{"challenge":"41a1fedea0dbd38dd2b43db35d67af580eb9ed89baf50fa50b0c3d31fb5faa5c","answer":{"counter":[2,null,null],"rebuttal":[1,null,"DONE"],"conflict":[null,true,"CONFLICT"],"control":[1,true,"DONE"]}}
JSON
python3 -B -m scripts.permit_challenge --check "$D/replay" < "$D/examples.json"
python3 -B scripts/trials.py "$D/replay/trials.db" export
```

[再現処理](../scripts/permit_challenge.py) は毎回、新しい非公開ディレクトリを使う。入力を読む前に [試行台帳](trials.md) に `RETROSPECTIVE` で記録し、回答本文の代わりに指紋を残す。終了値0は4例を再現、1は例の条件違反、2は入力不正など。欠測のない反例や、二重起動以外の理由による棄却は条件違反になる。入力不正は測定失敗として区別する。

結果は常に `HOLD`、モデル実行は `UNVERIFIED`。実際の呼び出しは別途、事前登録した試行、実行記録、対象版、費用、技術的な書き込み制限と作業前後の状態で確かめる。公開済みの設問なので未知の問題に対する性能や他モデルへの優位は判定できない。採用、マージ、本番利用の権限は生じない。
