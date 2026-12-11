# suzunaan.internal の権威 DNS

A12 の Docker Compose は `10.254.254.254:53`、Kubernetes の Service は `10.20.0.2:53` で UDP と TCP の問い合わせを受ける。両環境で同じイメージを使う。再帰問い合わせは LAN の DNS プロキシが担当する。

## ゾーンの更新

1. [ゾーンデータ](image/data) を編集し、SOA シリアルを増やして main に反映する。
2. GitHub Actions の `Build suzunaan tinydns` が成功したら、ビルドログのイメージダイジェストを [Compose](compose.yaml) と [Deployment](kubernetes/servers.yaml) に指定する。
3. A12 の `~/takamagahara` で `git pull --ff-only` と `docker compose -f suzunaan/dns/compose.yaml up -d` を実行する。クラスタ側は Argo CD の `tinydns` Application が同期する。
4. 両方の IP でゾーンの SOA シリアルと変更したレコードを確認する。TCP は `dig +tcp` で確認する。片方が停止している間も、もう片方はローカルのゾーンデータで応答する。

```sh
for server in 10.254.254.254 10.20.0.2; do
  dig @"$server" suzunaan.internal SOA +norecurse
  dig @"$server" argocd.suzunaan.internal A +norecurse +tcp
done
```
