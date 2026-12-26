# リリースと依存の更新

公開する版の選び方、配布先、依存更新の条件を示す。外部からの起動とリポジトリ内での呼び出し関係、PR の必須チェックは [GitHub Actions](github-actions.md) を参照する。

## リリースの手順

1. Actions の Release で main と check を選び、前回の安定版からの差分、対象 SHA、判定理由を確認する。
2. 依存更新の条件に従って公開する場合は weekly を選ぶ。人が採番方法を決めて公開する場合は個人アカウントで patch、minor、major のいずれかを選ぶ。Bot によるこれら 3 種類の指定は拒否される。
3. 初版や版を直接指定する場合は、手順 2 の代わりに、main の履歴上のテスト済みコミットに新しいバージョンタグを付けて push する。v1.2.0-rc.1 のようなタグはプレリリースになる。
4. GitHub Release 本文のソース SHA とタグを照合する。CLI アーカイブを checksums.txt と照合し、両イメージの digest を digests.txt と比較する。

GoReleaser は GitHub Release の作成前に 2 つのイメージを登録する。最新の安定版だけに latest を付ける。公開が途中で止まった場合は、GitHub Release がなくても GHCR の版付きタグと latest を確認する。タグの SHA、実行ログ、両イメージの digest、下書きと添付ファイルを照合し、不足分だけを手動で復旧する。不一致があれば作業を止める。

## リリースの成果物

リリースの成果物は次のとおりである。

| 成果物 | 配置先 | イメージタグ |
|---|---|---|
| `cheapskate-reconciler` イメージ | `ghcr.io/moepig/cheapskate-reconciler` | バージョン、`latest` |
| `cheapskate-webconsole` イメージ | `ghcr.io/moepig/cheapskate-webconsole` | バージョン、`latest` |
| cheapskate-cli の Linux・macOS 用 tar.gz、Windows 用 ZIP、checksums.txt | GitHub リリース | — |

`latest` は試用と最新版の発見のために残す移動タグであり、デプロイには使わない。Lambda へ配置するイメージはバージョンタグ、厳密に同じ内容を再現する必要がある環境では digest で参照する。

どちらのイメージも `linux/amd64` と `linux/arm64` に対応するマルチアーキテクチャイメージである。

## リリースイメージのビルド

リリースイメージは、goreleaser がクロスコンパイルしたバイナリから buildx が組み立てる。使用するファイルは `build/Dockerfile.reconciler` と `build/Dockerfile.webconsole` である。

ローカルビルドとイメージテストは、リポジトリルートの `Dockerfile` でソースからビルドする。実行手順は[ビルド](build.md)のコンテナイメージを参照する。

> [!IMPORTANT]
> リリース用の Dockerfile とルートの `Dockerfile` は、ランタイムステージが重複している。ベースイメージ、`ENV`、Lambda Web Adapter のバージョンを変更する場合は、両方に反映すること。

## GHCR の初回公開

GHCR への push はワークフローの `GITHUB_TOKEN` (`packages: write`) で行う。設定すべきシークレットはない。

> [!IMPORTANT]
> 初回リリースの後、各 GHCR パッケージを一度だけ手作業で public に変更する必要がある。作成された直後の GHCR のパッケージは、リポジトリの可視性に関わらず private であり、認証なしの `docker pull` は失敗する。パッケージが継承するのは、紐づいたリポジトリの権限であって可視性ではないためである。リポジトリの Packages から各パッケージを public に変更すること (パッケージの設定 → Change visibility)。

2 回目以降のリリースは既存のパッケージに push するため、可視性はそのまま保たれる。

## 依存の更新

[Renovate の設定](../../../renovate.json) が依存更新 PR の条件を定める。通常の Go モジュールの patch と minor は公開から 3 日以上経過した日本時間の週末が対象である。AWS SDK for Go v2 のサービス別モジュールはまとめて更新する。脆弱性アラートに対応する更新にはこの待機期間を適用しない。

対象の外部 Go モジュールは patch と、現在の版が 1.0.0 以上の場合の minor が自動マージの対象になる。Go SDK の更新は patch に限る。Docker イメージは patch と固定済みの digest の更新が対象になる。初回の digest 固定、Docker イメージの minor、すべての major、GitHub Actions の更新は手動でレビューする。リポジトリで自動マージを許可し、最新の main に対する必須チェックの成功をマージ条件にする。

Lambda Web Adapter やベースイメージの更新では、ルートの Dockerfile と build/ 配下の配布用 Dockerfile の両方を確認する。PR をマージすると main の CI が動き、次の Release で週次公開の条件を満たすかを判定する。
