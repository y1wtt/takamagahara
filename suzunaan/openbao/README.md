# Suzunaan OpenBao

OpenBao は `openbao` 名前空間で稼働し、Ceph の PVC に Raft データを保存する。API はクラスタ内の `https://openbao.openbao.svc:8200` で待ち受ける。

LAN 内の管理 UI は `https://openbao.suzunaan.internal/` から開く。Cilium Ingress は TLS を OpenBao にパススルーし、OpenBao は Suzunaan CA の証明書を自動で再読み込みする。

## アンシール

初期 root トークンとアンシール鍵は、初期化した Windows ユーザーの `%LOCALAPPDATA%\OpenBao\Suzunaan\bootstrap.dpapi` に保管する。Windows DPAPI の CurrentUser で暗号化しているため、復号には同じ Windows ユーザーの DPAPI 環境が必要。OpenBao の Pod が再起動したら、管理端末からアンシールする。

```powershell
wsl -d Debian --exec kubectl -n openbao port-forward --address=127.0.0.1 pod/openbao-0 18200:8200
```

別の PowerShell から実行する。

```powershell
./suzunaan/openbao/bootstrap.ps1 -Action Unseal
```

## アプリケーションの Secret

OpenBao の KV v2 マウント `suzunaan` に `<名前空間>/<Secret 名>` で保存する。External Secrets Operator が名前空間ごとのサービスアカウントで OpenBao に認証し、対応する Kubernetes Secret を同期する。対象は [managed-secrets.yaml](sync/managed-secrets.yaml) に定義する。cert-manager や Rook などのコントローラーが生成・更新する Secret は引き続き各コントローラーが管理する。

既存値を移行するときは `bootstrap.ps1 -Action Import` で OpenBao に登録する。既存の OpenBao の値と Kubernetes の値が異なる場合は処理を中断する。初回移行後は OpenBao 側で更新し、ExternalSecret の `Ready` を確認する。環境変数として Secret を読む Pod には、次の起動時に更新値が反映される。

Minecraft 用の Bot を対象の Discord サーバーに招待したら、同じポートフォワードを使って `bootstrap.ps1 -Action Discord` を実行する。Guild ID と Bot トークンは画面に表示せず入力し、Bot がそのサーバーにアクセスできることを確認してから OpenBao に保存する。
