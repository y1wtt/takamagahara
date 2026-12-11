# suzunaan.internal の権威 DNS

A12 の Docker Compose は `10.254.254.254:53`、Kubernetes の Service は `10.20.0.2:53` で UDP と TCP の問い合わせを受ける。両環境で同じイメージを使う。再帰問い合わせは LAN の DNS プロキシが担当する。

## IX2215 の条件付き転送

```text
url-list suzunaan-dns permit domain suzunaan.internal
url-list suzunaan-dns permit domain *.suzunaan.internal
proxy-dns server 10.254.254.254 url-list suzunaan-dns priority 200
proxy-dns server 10.20.0.2 url-list suzunaan-dns priority 190
```

通常の LAN リゾルバーに `ca.suzunaan.internal`、`argocd.suzunaan.internal`、`headlamp.suzunaan.internal` と外部ドメインを問い合わせる。切り替えを検証する場合は、A12 の DNS コンテナを一時停止し、IX2215 のキャッシュにない内部レコードを引いてから DNS コンテナを再開する。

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
