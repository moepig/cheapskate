# GitHub Actions

PR と main への push では CI が変更を検査する。リリース時は Release が公開の要否を判定し、公開候補に対して CI と共通のテストを実行する。

## 他リポジトリからの起動

外部の定期処理は、cheapskate の Actions 書き込み権限を使って [release.yml](../../../.github/workflows/release.yml) に workflow_dispatch を送る。ブランチは main で、起動時のコミットを検査する。定期実行の時刻は呼び出し元で管理する。

| mode | 処理 |
| --- | --- |
| check | 前回の安定版と比較して候補版と理由を返す。公開用のテスト、ビルド、配布は実行しない |
| weekly | 同じ判定で配布に影響する互換性のある依存更新があれば、次の patch をテストして公開する。公開直前に main が進んでいれば見送る |

呼び出し元は実行 ID で終了状態を確認し、成功した試行の成果物を取得する。初回の成果物名は release-result-1 で、再実行時は末尾が試行番号になる。保存期間は 14 日間である。result.json は mode、sha、previous、version、decision、reason、url を含む。candidate は候補、published は公開完了を表す。manual の場合は変更をレビューし、skipped の場合は reason で見送りの理由を確認する。

## リポジトリ内の呼び出し関係

外部からの起動と開発者による手動実行は Release に合流する。新規のバージョンタグを push した場合も Release が起動する。採番と公開先は [リリースと依存の更新](release.md) を参照する。

```mermaid
flowchart TD
    change["PR または main への push"] --> ci["ci.yml"]
    ci --> tests["test.yml"]
    ci --> snapshot["release-snapshot"]
    event["main での実行または新規タグ"] --> release["release.yml"]
    release --> plan["release-plan.yml"]
    plan -->|"check または公開対象なし"| result["result.json"]
    plan -->|"check 以外で公開候補あり"| publish["release-publish.yml"]
    publish --> tests
    tests -->|"リリース時のみ、全検査成功後"| build["CLI とイメージのビルド"]
    build --> ship["GitHub Release と GHCR への公開"]
    ship --> result
```

### CI とテスト

[ci.yml](../../../.github/workflows/ci.yml) は pull_request と main への push で起動する。同じ ref に対する新しい実行が始まると古い CI を中止する。[test.yml](../../../.github/workflows/test.yml) は workflow_call で呼び出す。CI と Release publish が同じ検査を使う。

| PR の必須チェック | 内容 |
| --- | --- |
| test / lint | リリース処理の Python テストと make lint。CLI の macOS、Windows 向けクロスコンパイルを含む |
| test / unit | make unit による単体テスト |
| test / integration | AWS エミュレーターを使った結合テスト |
| test / image | 両方の Lambda イメージをビルドして Runtime Interface Emulator で検査 |
| test / goreleaser | GoReleaser の設定検証 |
| release-snapshot | 配布用のビルドに影響する PR で全ターゲットと両イメージを試作 |

[テスト](test.md) は Ubuntu 上で実行する。結合テストとイメージテストはランナーの Docker を使い、実 AWS の認証情報を必要としない。ジョブ名を変更する場合は、必須チェックの設定も合わせて変更する。

### リリースのスナップショット

release-snapshot は ci.yml のジョブである。PR が .goreleaser.yaml、build/、ルートの Dockerfile、go.mod、go.sum のいずれかを変更した場合だけ、GoReleaser の --snapshot でイメージまでビルドする。GHCR には送信しない。main への push や対象外の PR でもジョブは結果を報告し、ビルドのステップだけを省略する。

### 判定と公開

[release-plan.yml](../../../.github/workflows/release-plan.yml) は workflow_call で呼び出され、タグ、GitHub Releases、PR と配布対象の差分を調べる。[比較対象](../../../.github/release/impact.py) は reconciler、webconsole、cheapskate-cli の依存、Go ツールチェーン、配布用 Dockerfile である。

[release-publish.yml](../../../.github/workflows/release-publish.yml) は公開候補があり mode が check 以外の場合に workflow_call で呼び出される。テスト後に GoReleaser でバイナリとアーカイブを作り、[イメージ作成処理](../../../.github/release/images.py) で OCI アーカイブを作る。読み取り権限でビルドした配布物を公開ジョブに渡す。

## トークンの権限と Action の固定

公開ジョブは GITHUB_TOKEN の contents と packages への書き込み権限を使い、[タグ、添付ファイルとイメージの照合](../../../.github/release/publish.py) を行う。公開後の latest ジョブは packages への書き込み権限を使い、最新の安定版であることとダイジェストの一致を確認してから latest を更新する。

外部 Action は完全なコミット SHA で固定し、行末のコメントに対応する版を記録する。更新時は配布元で SHA とリリースの対応を確認する。ローカルのワークフローは相対パスで呼び出し、呼び出し元と同じコミットの定義を使う。
