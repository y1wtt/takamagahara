# Suzunaan の内部 ACME

A12 の `ca.suzunaan.internal` で step-ca が稼働する。Argo CD の `ingress-pki` Application が cert-manager の ClusterIssuer と Argo CD、Headlamp、Hubble UI の Certificate を管理する。HTTP-01 は共有 Cilium Ingress VIP の TCP 80 で検証する。

A12 の `~/.local/share/suzunaan-step-ca/` には中間 CA の秘密鍵と解錠ファイル、公開証明書、ACME データベースを保管する。同じディレクトリにある秘密情報を含むバックアップは暗号化する。ルート CA 鍵は Windows の緊急用 SSH 復旧ファイルと同じ場所に、YubiKey で解錠する別の JSON として保管する。

```sh
docker compose -f suzunaan/pki/a12/compose.yaml ps
curl --cacert ~/.local/share/suzunaan-step-ca/root.crt https://ca.suzunaan.internal/health
kubectl get clusterissuer suzunaan-ingress
kubectl get certificate -A -o 'custom-columns=NS:.metadata.namespace,NAME:.metadata.name,REVISION:.status.revision,RENEWAL:.status.renewalTime,EXPIRES:.status.notAfter'
```

管理端末の信頼ストアにルート CA の公開証明書を登録する。Argo CD は TLS パススルーで `argocd-server-tls` を配信し、Headlamp の TLS は Cilium Ingress で終端する。検証時は Secret 内の公開証明書と、各 HTTPS エンドポイントが返す証明書のシリアル番号を照合する。
