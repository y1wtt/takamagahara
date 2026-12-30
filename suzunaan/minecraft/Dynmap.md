# Dynmap の公開と初回描画

公開先は https://minecraft.y1wtt.net/ （TCP 443）。ログインなしで地上・洞窟・ネザー・エンドとオンラインプレイヤーの位置を表示する。チャットの読み書きは無効。公開用 Traefik が TLS を終端し、Pod 内の HAProxy が GET と HEAD だけを 127.0.0.1:8123 に転送する。

## 公開経路

1. ゲームと同じ `minecraft.y1wtt.net` → `ddns.y1wtt.net` の既存 CNAME を使う。Cloudflare は DNS only のままにする。Java 版と統合版の転送先は引き続き `10.20.0.4` とし、TCP 443 だけを `10.20.0.6` に転送する。
2. `kubectl -n public-ingress get svc public-ingress` の EXTERNAL-IP が `10.20.0.6` であることを確認する。管理用 Ingress の `10.20.0.1` と WireGuard 用の `10.20.0.5` は転送先に使わない。
3. IX2215 の PPPoE 側で TCP 443 の既存転送とルーター自身の HTTPS 管理ポートとの競合がないことを確認してから設定する。

```text
show running-config interface GigaEthernet0.1
interface GigaEthernet0.1
  ip napt static 10.20.0.6 tcp 443
exit
```

cert-manager が Let's Encrypt の DNS-01 で発行・更新する。cert-manager 名前空間の Secret `cloudflare-minecraft-dns01` は [OpenBao と External Secrets](../openbao/README.md) が DDNS と共通の保存先から自動同期する。必要な権限は y1wtt.net ゾーンの Zone Read と DNS Edit。値は Git に保存しない。`kubectl -n minecraft get certificate dynmap` で Ready を確認する。TCP 80 と 8123 の転送は不要。外部回線でページと地図を確認してから IX2215 で `write memory` を実行する。

別ドメインを追加するときは `ingressClassName: public` と明示的な host、対応する TLS Secret を指定する。別の名前空間を公開する場合は public-ingress.yaml の監視対象と public-ingress-routes の RoleBinding を追加する。letsencrypt-minecraft の DNS-01 対象は minecraft.y1wtt.net に限定している。

## 初回描画

`kubectl -n minecraft logs deployment/minecraft -c paper` で初期化を確認し、サーバーコンソールで次を実行する。既存チャンクの全描画は初回のみ。実際のワールド名は `dmap worldlist` で確認する。

```text
dmap worldlist
dynmap fullrender world
dynmap fullrender world_nether
dynmap fullrender world_the_end
dynmap stats
```

無人時は Paper が 60 秒で休止するため、描画が止まった場合はプレイヤーの参加後に進捗を確認する。負荷が高いときは `dynmap pause full` で全描画を停止し、`dynmap pause none` で再開する。

タイルはワールドとは別の PVC `dynmap` に保存する。LocalPV の要求量 30Gi はディスク使用量の上限を保証しない。ノードの空き容量も確認する。
