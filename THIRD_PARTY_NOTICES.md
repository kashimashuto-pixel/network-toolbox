# サードパーティーソフトウェア

このプロジェクトが独自に作成したソースコードはApache License 2.0で提供します。
コンテナイメージに含まれるサードパーティーソフトウェアには、それぞれのライセンスが
適用されます。本プロジェクトのライセンスで上書きされるものではありません。

主な直接利用コンポーネントは次のとおりです。

| コンポーネント | 提供元 | 主なライセンス |
|---|---|---|
| Alpine Linuxおよびapkパッケージ | https://www.alpinelinux.org/ | パッケージごとに異なる |
| grpcurl | https://github.com/fullstorydev/grpcurl | MIT License |
| libnfs／libnfs-python | https://github.com/sahlberg/libnfs / https://github.com/sahlberg/libnfs-python | LGPL-2.1 |
| nfs-utils | https://linux-nfs.org/ | GPL-2.0-only |
| kubectl／Kubernetes | https://github.com/kubernetes/kubernetes | Apache License 2.0 |
| oc／OpenShift Client | https://github.com/openshift/oc | Apache License 2.0 |
| Pythonパッケージ | Python Package Index上の各プロジェクト | パッケージごとに異なる |

インストール済みapkパッケージのライセンスは、コンテナ内で次のように確認できます。

```sh
apk info -a
```

Releaseに添付するCycloneDX SBOMには、検出できたコンポーネント名、バージョン、
ライセンス、package URLを収録します。ライセンス全文とソースコードの入手条件は、
各提供元の配布物および上記リンクを参照してください。
