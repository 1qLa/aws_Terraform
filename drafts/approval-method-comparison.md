# 承認者の決め方の比較（Cognito グループ方式と IAM 権限方式）

作成日: 2026-12-07
位置づけ: 実装は Cognito グループ方式のみ。IAM 権限方式は、実装せず、比較の考察として扱う（2026-12-07 に本人が決定）。設計図は `architecture/drift-notifier-mcp-extension.drawio` の2ページ目。

## 2つの方式

| 項目 | Cognito グループ方式（実装済み） | IAM 権限方式（設計のみ） |
| --- | --- | --- |
| 判定の根拠 | 役職を表すグループの優先順位（leads=10、developers=20。数字が小さいほど上位） | 承認者の IAM ポリシーが、その変更の操作を許しているか |
| 判定の仕組み | 承認者の優先順位が、申告者より高ければ承認できる。最上位のグループ同士は、別の人なら承認できる。本人は承認できない | 変更に必要な IAM アクション（例: `ec2:AuthorizeSecurityGroupIngress`）を、承認者の IAM ARN で、対象の SG に実行できるかを `SimulatePrincipalPolicy` で調べる |
| 台帳に追加で持つもの | なし（変更の内容と、申告・承認の記録） | 変更に必要な IAM アクションの一覧（検知時に、イベントから導く） |
| Lambda に必要な権限 | DynamoDB の読み書きのみ | 上に加えて `iam:SimulatePrincipalPolicy`（必要なら `iam:GetContextKeysForPrincipalPolicy`） |
| 運用の手間 | ユーザーをグループに入れる。役職が変われば、グループを付け替える | IAM ポリシーを直すと、承認できる人が自動的に変わる。ただし、変更の種類ごとに、必要なアクションを対応づける保守が要る |
| 説明のしやすさ | 「上司が承認する」と説明でき、直感的 | 「その操作をできる人が承認する」。最小権限の考え方に近い |
| 実装の複雑さ | 低い。優先順位の比較だけ | 高い。アクションの導出、条件キーの与え方、結果の解釈が要る |

## IAM 権限方式の注意点（公式の記載）

- 結果は、実際の環境と異なることがある。公式は「The policy simulator results can differ from your live AWS environment.」と書き、実環境での確認を勧めている。
- 条件キーは、プリンシパルや組織に関するものを除き、呼び出す側が与える必要がある。与えない値は、条件を満たさず、拒否と判定される（"If a value does not satisfy a condition, the action is denied."）。
- 他の主体の権限を明かす API のため、呼び出せる人を絞るよう、公式が勧めている。承認の Lambda に、この権限を持たせることになる。
- リソースポリシーの評価は、IAM ユーザーだけが対象で、IAM ロールでは対応していない。SG の変更は、アイデンティティベースのポリシーで決まるため、影響は小さい見込み。
- 返る結果は、許可・拒否の2値。どのポリシーの、どの文が理由かは、SCP では示されない。

## 研究への含意

- Cognito グループ方式は、「だれが決める権限を持つか」を、組織の序列として明示できる。一方、実際の IAM 権限とは、独立して管理される。グループの付け忘れで、権限のない人が承認者になりうる。
- IAM 権限方式は、「実際にその変更をできる人」を根拠にでき、権限の実態と、承認者のずれが小さい。一方、承認の判定が、IAM の評価結果という、説明しにくいものに依存する。
- 本研究では、承認の責任（申告者より上位の人が確認する）を示すことが目的のため、序列が明示できる Cognito グループ方式を採用した。IAM 権限方式は、将来の拡張として位置づける。

## 出典（確認日 2026-12-07）

- https://docs.aws.amazon.com/IAM/latest/APIReference/API_SimulatePrincipalPolicy.html
- https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_testing-policies.html
- https://docs.aws.amazon.com/IAM/latest/UserGuide/permissions-required_policy-simulator.html
