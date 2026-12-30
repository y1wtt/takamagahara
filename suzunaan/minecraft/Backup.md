# Minecraft の復旧

Paper と同じ Pod の backup コンテナが初回と毎時00分に /data を保存する。
保存先は Ceph RBD の minecraft-backup（200Gi、Retain）。起動にもこの PVC と Secret が必要。
Dynmap の PVC はマウントせず、全階層の dynmap*（Paper が再生成した JAR を含む） と書き込み中の logs/latest.log は除外する。
save-off と save-all flush の後に読み取り、最大15分で打ち切って save-on を再試行する。
プラグイン独自の書き込みは停止しない。停止中の回は次の正時までスキップする。

既存の [OpenBao](../openbao/README.md) のポートフォワードで初回のみ
`./suzunaan/openbao/bootstrap.ps1 -Action MinecraftBackup` を実行する。
KV v2 の suzunaan/minecraft/restic の password を別途安全に保管する。
復旧時に新規生成した鍵では既存データを読めない。

## 確認

```sh
kubectl -n minecraft logs deploy/minecraft -c backup --tail=40
kubectl -n minecraft exec deploy/minecraft -c backup -- /tools/restic snapshots --latest 3
kubectl -n minecraft exec deploy/minecraft -c backup -- /tools/restic check
```

48時間分、30日分、12週分を重複を除いて保持し、毎日04時台（日本時間）に prune と check を行う。
最新の成功時刻、容量とエラーを確認する。手動実行は正時を避けて以下を使う。

```sh
kubectl -n minecraft exec deploy/minecraft -c backup -- python -c 'import sys; sys.path.insert(0,"/scripts"); import backup; backup.backup()'
```

## 復元

1. snapshots で対象 ID を確認。Argo CD の自動同期を一時停止し、Deployment を0にして終了を待つ。元 PVC を残す。
2. 同一 namespace に新しいワールド用 PVC を storage.yaml と同じクラス、十分な容量で用意。
   一時 Pod に新 PVC を /restore、minecraft-backup を /backup、Secret minecraft-restic を /credentials にマウントする。
   server.yaml の install-restic と同じイメージで UID 0 と CHOWN、FOWNER、DAC_OVERRIDE 権限を使い、以下を実行する。
3. 復元内容と所有者を確認後、一時 Pod を削除し、Deployment の data の claimName を新 PVC に変更して Git に反映。自動同期を戻し、ゲーム内で確認する。Dynmap の再描画は必要に応じて別途行う。

```sh
export RESTIC_REPOSITORY=/backup/repo RESTIC_PASSWORD_FILE=/credentials/password
restic snapshots
restic restore "${ID:?set snapshot ID}:/data" --target /restore --verify
test -s /restore/world/level.dat
```
