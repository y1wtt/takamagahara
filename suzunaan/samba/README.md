# Suzunaan Samba の復元とファイル名変換

`\\10.20.0.3\ceph` は Samba 4.25.2 の単一 Pod で提供する。本番共有は同じ Rook Ceph プール上の別 RBD に作成した 8 TiB の ZFS PVC `samba-data-zfs` を使う。旧 ext4 PVC `samba-data` は切り戻し用に保持する。共有へのアクセスは従来どおり `y1wtt` に限定し、SMB3 暗号化を必須とする。デプロイは Argo CD が管理する。

## ゴミ箱から復元

エクスプローラーのアドレス欄に `\\10.20.0.3\ceph\.recycle\y1wtt` と入力し、削除前と同じ相対パスから対象ファイルをコピーする。元の場所に同名ファイルがあれば別名で復元して内容を確認する。同じ場所から同名ファイルを繰り返し削除すると、後のファイルには `Copy #1 of ...` のような名前が付く。ゴミ箱は隠しフォルダーとして扱う。

各ユーザーのフォルダーはその Unix ユーザーが所有し、モードは `0700` とする。ユーザーを追加する場合は共有の許可リストとあわせて、そのユーザーのゴミ箱を起動処理で作成する。共有の `.recycle` 以下を通常のファイル置き場として使わない。

SMB 経由の通常のファイル削除が対象。空ディレクトリやゴミ箱内のファイルの削除、Linux 側からの削除、ファイル内容の上書きはゴミ箱の対象外となる。Samba 4.25.2 の recycle は移動先の作成やリネームに失敗すると元ファイルを削除する場合がある。容量・権限不足や、元とゴミ箱で同じパスにファイルとディレクトリが混在するケースに注意する。[Samba 4.25.2 vfs_recycle 実装](https://github.com/samba-team/samba/blob/samba-4.25.2/source3/modules/vfs_recycle.c)

ゴミ箱には自動削除を設定していない。保持の目安は30日とし、導入後に容量と復元頻度を確認する。自動化する場合は Samba Pod と同じ PVC 上で、各ユーザーのゴミ箱直下だけを対象にする。まず `find /share/.recycle/y1wtt -xdev -type f -links 1 -ctime +30 -print` で候補を確認する。ext4 ではゴミ箱への移動時に ctime が更新される。移動後のメタデータ変更でも更新されるため、30日は最終状態変更からの目安となる。通常のファイルの mtime は復元用に保持する。

## Windows と Linux のファイル名

VFS は `recycle catia` の順に読み込む。CATIA による名前変換は、ゴミ箱への移動とそこからの読み出しにも適用される。

Linux の `" * : < > ? \ |` は、SMB ではそれぞれ U+F022、U+F02A、U+F03A、U+F03C、U+F03E、U+F03F、U+F05C、U+F07C に対応する。クライアントから開くときは逆変換する。Windows のフォントによっては代替文字の表示が異なるので、エクスプローラーに表示された名前を選択する。Linux の名前と内容はそのまま保持される。POSIX の区切り文字 `/`、Windows の予約デバイス名、末尾のドットや空白、大小文字だけが異なる名前は、この設定では変換対象外となる。[vfs_catia マニュアル](https://www.samba.org/samba/docs/current/man-html/vfs_catia.8.html)

代替文字は予約済みとして扱い、Linux 側の新規ファイル名には使わない。既存の Linux 名に代替文字が含まれると、SMB では別の名前に解決されたり開けなくなったりする。2026年12月16日の読み取り専用走査では、共有内142,992件に代替文字を含む名前はなかった。切り替えまでに Linux 側からファイルを追加した場合は再確認する。該当名が見つかった場合は利用者と改名先を決めてから切り替える。

## 同期と確認

1. Argo CD の `samba` を同期する。単一 Pod の再作成時は SMB 接続が切れる。ConfigMap 内の `smb.conf` は subPath マウントなので、今後書き換える際は Deployment の `suzunaan.internal/samba-config` 注釈も更新する。

   ```sh
   kubectl -n samba rollout status deployment/samba
   kubectl -n samba exec deployment/samba -- testparm -s /etc/samba/smb.conf
   ```

2. 共有の検証専用フォルダーで、同じファイルを異なる内容で2回削除する。ゴミ箱で元の相対パスと2世代の内容を確認し、コピーで復元する。
3. サーバー側の同じ検証フォルダーに `name:sample?.txt` を作成する。Windows で一覧と読み出し、Linux で元の名前を確認する。

## ZFS の運用と切り戻し

`samba-prod-rbd/share` で `compression=lz4`、`longname=on`、`acltype=posix` を使用する。各ワーカーで OpenZFS 2.4 以降を用意する。単一 Pod の起動時に ZFS をインポートし、Samba の終了後にアンマウントしてエクスポートする。再配置でインポートに失敗した場合は、旧 Pod と RBD の接続が完全に解放されていることを確認する。

切り替えは SMB の受付停止、読み取り専用の旧 PVC からの最終差分同期、再照合、ZFS での共有起動の順で行う。切り替え直前の ZFS スナップショットは同期前の移行先データを保持する。切り戻し時は SMB の書き込みを止め、ZFS 側で発生した更新を整理してから、旧 PVC と元の共有パスの構成に戻す。長い名前を含む新規ファイルは ext4 の名前長制限に注意する。
