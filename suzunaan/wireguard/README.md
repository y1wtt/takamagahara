# WireGuard

Argo CD で単一の Pod と Cilium LoadBalancer を管理する。LinuxServer イメージの
wg、ip、nft を直接実行し、許可した IPv4 宛先のみ Pod 内で送信元 NAT する。
worker には WireGuard、nftables NAT、Pod 内の IPv4 転送が必要。
NET_ADMIN を追加する。hostNetwork と SYS_MODULE は使わない。

## 初期設定

wireguard 名前空間を作り、OpenBao の TLS 検証用に公開 CA を
ConfigMap openbao-ca の ca.crt に設定する。CA 更新時も同期する。
既存の Kubernetes 認証と KV v2 を使い、管理端末で以下を実行する。
```bash
set -eo pipefail
bao policy write eso-wireguard - <<'EOF'
path "suzunaan/data/wireguard/server" { capabilities = ["read"] }
path "auth/token/lookup-self" { capabilities = ["read"] }
path "auth/token/revoke-self" { capabilities = ["update"] }
EOF
bao write auth/kubernetes/role/eso-wireguard \
  bound_service_account_names=openbao-reader bound_service_account_namespaces=wireguard \
  audience=openbao token_policies=eso-wireguard token_no_default_policy=true \
  token_ttl=10m token_max_ttl=20m
```

OpenBao の suzunaan/wireguard/server に次の 3 フィールドを一緒に保存する。
実値や QR コード、端末名、接続先、鍵はリポジトリやログに残さない。

- privateKey は wg genkey で生成するサーバー秘密鍵。
- peers は [Interface] の行で始まる wg setconf 形式のテキスト。
  端末ごとに [Peer] に PublicKey と固有の AllowedIPs (/32) を指定する。
  クライアント秘密鍵は端末内だけに保管する。
- lan は転送を許可する IPv4 アドレスまたは CIDR のカンマ区切りリスト。

## 運用

親 Application が main を同期する。External Secrets が 1 分周期で同期し、
Secret ボリュームの更新後にコンテナが再起動する。全端末で短い切断が発生する。
端末を失効させるには OpenBao の peers から該当ブロックを削除し反映を確認する。
緊急時はルーターの転送を止める。

```sh
kubectl -n wireguard get externalsecret,secretstore,pod,svc
kubectl -n wireguard rollout status deployment/wireguard
```

ルーターで VIP の BGP 経路を確認し、UDP 51820 を同じポートへ転送する。
端末の Endpoint は DNS only の DDNS A レコードとこのポートを使う。
Address は登録した /32、AllowedIPs は lan に合わせる。DNS は LAN の
再帰リゾルバー、MTU は 1380、PersistentKeepalive は 25 秒を推奨する。
携帯回線から内部 DNS と LAN 宛ての疎通、通常の Web 通信の送信元 IP が
接続前と変わらないことを確認する。

## 将来案

クラスタ停止時には別ホストの独立した復旧用 VPN に手動で切り替える案がある。
今回はクラスタ側の通常用 VPN だけを配置する。
