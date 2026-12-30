# Suzunaan の OIDC グループ

所属は [membership.yaml](membership.yaml) のみで管理する。Kratos の UUID を admins または viewers に登録する。管理者を最低1人残す。ユーザーが編集できる属性は権限判定に使わない。

| ID トークンの groups | Headlamp | Argo CD | Ceph | Harbor | OpenBao |
| --- | --- | --- | --- | --- | --- |
| suzunaan:admins | cluster-admin | admin | administrator | システム管理者 | suzunaan-admin |
| suzunaan:viewers | view とノード等の参照 | readonly | read-only | 通常ユーザー | 拒否 |
| 未所属 | 拒否 | 拒否 | 拒否 | 拒否 | 拒否 |

Harbor の非公開プロジェクトへのアクセスはプロジェクト側で別途管理する。OpenBao の suzunaan-admin は既存のアプリ用 KV ポリシーを使う。Headlamp は Kubernetes 側でグループ名にさらに `ory:` を付ける。

## 所属の変更

1. リポジトリ直下で `node tests/ory-rbac.cjs` を実行する。
2. Argo CD の ory 同期後、login Pod の /membership/groups.json への反映を確認する。保存済み同意で画面がスキップされたときも新しい認可リクエストで再判定する。
3. アプリからログアウトして再認証する。既存トークンの更新だけでは所属が変わらない場合がある。即時剥奪が必要な場合は Hydra の認可、各アプリのセッション、発行済みのアプリ固有トークンも個別に失効させる。

## 初回移行と制御プレーン復旧

1. Ory のグループ発行を先に反映する。既存のクライアント ID と sub を維持する。
2. 各 API サーバーで /etc/kubernetes/pki/suzunaan-oidc-authentication.yaml の jwt 配下の claimMappings.groups を以下の設定にする。ipxe-preseed の ansible/files/suzunaan-oidc-authentication.yaml も同じ設定にする。issuer、CA、audiences、username は維持する。復帰したサーバーもロードバランサーに戻す前に確認する。

   ```yaml
   groups:
     claim: groups
     prefix: "ory:"
   ```

3. Headlamp と Argo CD のグループ割り当てを反映する。管理用クライアント証明書で接続を維持し、管理者がクラスタを管理でき、閲覧者が Secret を取得できないことを確認する。
4. [OpenBao の手順](../openbao/README.md) でローカルのポートフォワードを用意し、bootstrap.ps1 の Oidc で OpenBao、Rbac で Harbor の設定を反映する。harbor-secrets の ExternalSecret 同期後に harbor-core をローリング再起動する。
