# API サーバーの OIDC 設定

Git の authentication.yaml が同期元。ユーザーの所属は [Ory](../ory/membership.yaml) で管理する。通常の権限変更で API サーバーの設定を更新する必要はない。

## 配布と確認

1. authentication.yaml を編集し、レビュー済みファイルの SHA-256 を sync.yaml の CONFIG_SHA256 に設定する。LF 改行を維持する。
2. Linux でリポジトリ直下から python3 -B tests/test_oidc_sync.py を実行する。PyYAML が必要。発行者、CA、対象、クレームの変更はテストも見直す。
3. Git への反映で Argo CD が変更ごとに新しい不変の ConfigMap を生成する。DaemonSet は一度に1台ずつ更新する。停止中の CP があると次のロールアウトが待機することがある。
4. kubectl -n oidc-sync get pods -o wide と kubectl -n oidc-sync logs -l app=oidc-sync --prefix で各 CP の verified とハッシュを確認する。以前の設定に戻すときは設定ファイルとハッシュを同時に戻す。

## 保護範囲

同期先は /etc/kubernetes/pki/suzunaan-oidc-authentication.yaml の1ファイル。PKI ディレクトリ全体はマウントしない。同期 Pod の ServiceAccount には API サーバーの GET /metrics のみ追加許可する。設定変更権限はクラスタ管理権限として扱う。

更新前に /var/lib/suzunaan-oidc-sync/previous.yaml に直前の設定を保存する。更新後はノード自身の API サーバーが報告する設定ハッシュを確認し、約60秒で確認できなければ旧ファイルを復元する。同期済みでも約2分ごとに確認する。ハッシュ照合はログインの成功を保証しない。

単一ファイルの bind mount では rename での置換はできない。先に切り詰めず1回で上書きし、fsync 後に読み戻す。電源断などで API サーバーが起動できない場合は、ホストから退避ファイルを確認して手動復元する。稼働中のファイルを外部から rename で置き換えた場合は同期 Pod を作り直す。

新規 CP は kubeadm join 前に ipxe-preseed の ansible/files/suzunaan-oidc-authentication.yaml を初期配置する。Pod 起動には API サーバー、ネットワーク、既存ファイルが必要なため、初期配置は引き続き必要。復帰時は Pod 起動まで前回の設定が使われる。
