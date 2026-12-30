# Suzunaan OpenBao

OpenBao は `openbao` 名前空間で稼働し、Ceph の PVC に Raft データを保存する。API はクラスタ内の `https://openbao.openbao.svc:8200` で待ち受ける。

LAN 内の管理 UI は `https://openbao.suzunaan.internal/` から開く。Cilium Ingress は TLS を OpenBao にパススルーし、OpenBao は Suzunaan CA の証明書を自動で再読み込みする。

UI のログイン方法で **OIDC** を選ぶと Suzunaan の Ory で認証できる。`suzunaan-admin` ロールは Ory の `suzunaan:admins` グループに限定され、OpenBao の `suzunaan` にあるアプリ用 Secret の閲覧と更新を許可する。

## アンシール

初期 root トークンとアンシール鍵は、初期化した Windows ユーザーの `%LOCALAPPDATA%\OpenBao\Suzunaan\bootstrap.dpapi` に保管する。Windows DPAPI の CurrentUser で暗号化しているため、復号には同じ Windows ユーザーの DPAPI 環境が必要。OpenBao の Pod が再起動したら、管理端末からアンシールする。

```powershell
wsl -d Debian --exec kubectl -n openbao port-forward --address=127.0.0.1 pod/openbao-0 18200:8200
```

別の PowerShell から実行する。

```powershell
./suzunaan/openbao/bootstrap.ps1 -Action Unseal
```

OIDC の初期設定を再実行する場合は、同じ OpenBao のポートフォワードと、次の Hydra 管理 API へのポートフォワードを使う。

```powershell
wsl -d Debian --exec kubectl -n ory port-forward --address=127.0.0.1 deployment/hydra 18445:4445
```

別の PowerShell で `./suzunaan/openbao/bootstrap.ps1 -Action Oidc` を実行する。OIDC クライアントの資格情報は OpenBao の `suzunaan/openbao/ory-oidc` に保存される。

## アプリケーションの Secret

OpenBao の KV v2 マウント `suzunaan` に `<名前空間>/<Secret 名>` で保存する。External Secrets Operator が名前空間ごとのサービスアカウントで OpenBao に認証し、対応する Kubernetes Secret を同期する。対象は [managed-secrets.yaml](sync/managed-secrets.yaml) に定義する。cert-manager や Rook などのコントローラーが生成・更新する Secret は引き続き各コントローラーが管理する。

既存値を移行するときは `bootstrap.ps1 -Action Import` で OpenBao に登録する。既存の OpenBao の値と Kubernetes の値が異なる場合は処理を中断する。初回移行後は OpenBao 側で更新し、ExternalSecret の `Ready` を確認する。環境変数として Secret を読む Pod には、次の起動時に更新値が反映される。

Minecraft 用の Bot を対象の Discord サーバーに招待したら、同じポートフォワードを使って `bootstrap.ps1 -Action Discord` を実行する。Guild ID と Bot トークンは画面に表示せず入力し、Bot がそのサーバーにアクセスできることを確認してから OpenBao に保存する。

## cert-manager の Cloudflare DNS-01

DDNS と証明書発行で使うトークンの更新先は OpenBao の KV v2 `suzunaan/cloudflare-ddns/credentials`。更新時は `domain` を `ddns.y1wtt.net` のまま保持して `token` を更新する。両方の ExternalSecret が同期したことを確認してから旧トークンを失効させる。

初回構築時は上記の OpenBao ポートフォワードを用意し、`./suzunaan/openbao/bootstrap.ps1 -Action CertManagerDns01` を実行する。認証ロール `eso-cert-manager-dns01` は cert-manager 名前空間の openbao-reader に限定し、KV の読み取りはこのパスだけ許可する。OpenBao の認可単位はパスなので、このロールは同じレコードの domain も読める。別の秘密情報は同じレコードに追加しない。

Argo CD の openbao-secret-sync が [同期設定](sync/cert-manager-dns01.yaml) を反映する。External Secrets は毎分 token だけを既存の Secret に同期する。同期元や ExternalSecret が削除されても Secret は保持される。通常のローテーションで bootstrap の再実行は不要。

```sh
kubectl -n cert-manager get secretstore openbao
kubectl -n cert-manager get externalsecret cloudflare-minecraft-dns01
kubectl -n cloudflare-ddns get externalsecret credentials
kubectl -n minecraft get certificate dynmap
```
