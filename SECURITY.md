# セキュリティ方針

## 脆弱性の報告

未修正の脆弱性や資格情報の漏えいを発見した場合は、公開Issueへ機密情報を書かず、
GitHubのPrivate vulnerability reportingから報告してください。機能要望や機密性のない
不具合は通常のIssueで報告できます。

## 運用上の注意

このイメージはネットワーク診断を目的としており、任意の接続先へ通信できるツールを
多数含みます。Web診断ポータルをインターネットへ直接公開しないでください。管理用
ネットワーク、NetworkPolicy、Routeまたはリバースプロキシの追加認証でアクセス元を
制限し、十分に長い`NETTOOL_WEB_TOKEN`を使用してください。

`tcpdump`を使用するPodだけに`NET_RAW`と`NET_ADMIN`を付与してください。通常の疎通
確認だけなら`openshift/20-restricted-deployment-patch.yaml`を適用し、追加capabilityを
削除してください。`privileged: true`、ホストルートのマウント、不要な`hostNetwork`は
使用しないでください。

診断入力にはDBパスワード、LDAP bindパスワード、Redisパスワード、SNMP communityなどが
含まれることがあります。実行結果、シェル履歴、Podログ、ブラウザ開発者ツールの取扱いに
注意してください。本ツールはパスワードを監査ログへ記録しない設計ですが、接続先サービス
側のログまでは制御しません。

## サポート対象

原則として最新Releaseのみを対象とします。ベースOS、`oc`、`kubectl`、Pythonライブラリ、
組込みGoバイナリに修正が公開された場合は、新しいイメージへ更新してください。
