/**
 * 《隐私政策》正文（中 / 英 / 日三语）。
 *
 * 写作口径同样与后端实现保持一致：
 * - 账号信息（邮箱、Argon2 密码哈希、昵称、语言、时区）、同意记录、年龄声明；
 * - 登录会话中保存 IP 与 User-Agent（仅存于 auth_sessions，无独立登录日志表）；
 * - 埋点事件 user_id 在注销后置空、以匿名形式保留汇总统计；llm_calls 不保存正文；
 * - 梦境文本/音频/向量会发送至第三方 LLM / ASR / embeddings 服务，可能跨境；
 * - 订阅与支付信息经第三方支付服务商处理，不存储完整卡号或支付密码；
 * - 注销后 30 天冷静期，届满由每日 UTC 03:00 定时任务物理清除。
 */
import type { LegalDocSet } from './index'

export const PRIVACY: LegalDocSet = {
  'zh-CN': {
    title: '隐私政策',
    updatedAt: '2026-10-17',
    summary:
      '本政策说明 Dream Diary（https://dream.colorisland.net）在你使用本服务时会收集哪些信息、如何使用与共享、如何存储与保护，以及你对自己的信息享有哪些权利。请与《用户服务协议》一并阅读。',
    sections: [
      {
        heading: '概述',
        blocks: [
          {
            type: 'p',
            text:
              '本服务由个人独立开发并运营，非公司实体。我们重视你的隐私，并尽量只收集提供服务所必需的信息。',
          },
          {
            type: 'p',
            text:
              '本政策适用于本服务的所有用户，备有多种语言版本，若各语言版本之间存在歧义或冲突，以中文版本为准。',
          },
          {
            type: 'p',
            text: '本服务面向 18 周岁及以上用户，不面向儿童。',
          },
        ],
      },
      {
        heading: '我们收集哪些信息',
        blocks: [
          {
            type: 'ul',
            items: [
              '账号信息：电子邮箱、密码（仅以 Argon2 哈希形式存储）、账号昵称（可选）、界面语言与所在时区、注册时间，以及对《用户服务协议》《隐私政策》与年龄声明的同意记录（同意时间与版本）。',
              '你提交的内容：梦境文字、语音记录及其转写文本，以及你主动上传的其他内容（如有）。',
              'AI 解读结果：解读文本、情绪与强度、标签、摘要、追问与回答、所使用的模型名称与生成状态。',
              '社区互动：分享状态、点赞、评论、收藏与举报记录，以及你的匿名别名。',
              '订阅与支付信息：订阅方案、订阅状态与到期时间，以及支付服务商返回的交易标识、金额与支付时间。我们不存储你的完整银行卡号或支付密码。',
              '账号安全信息：登录会话标识、会话创建与过期时间、登录时的 IP 地址与浏览器 User-Agent。这些信息仅用于会话管理与安全防护，我们不会另行单独记录你的登录历史。',
              '使用与统计信息：功能使用事件（如记录、解读、分享）与解读配额使用情况。统计事件在你注销账号后会去除与账号的关联。',
            ],
          },
          {
            type: 'p',
            text:
              '我们不会收集你的通讯录、相册（除你主动上传）、精确地理位置、设备通讯标识或第三方广告标识。',
          },
        ],
      },
      {
        heading: '我们如何使用这些信息',
        blocks: [
          {
            type: 'ul',
            items: [
              '提供与维护服务：创建账号、记录与展示梦境、生成 AI 解读、提供社区功能。',
              '计费与订阅管理：处理订阅的开通、续费、对账与退款，以及开具相应记录。',
              '安全与风控：防止滥用、实施限流、识别异常登录、处理举报。',
              '沟通：发送邮箱验证邮件、账号安全提醒与服务通知。',
              '改进服务：以汇总或匿名方式了解功能使用情况。',
            ],
          },
          {
            type: 'p',
            text: '我们不会将你的个人信息出售给第三方，也不会将其用于投放第三方广告。',
          },
        ],
      },
      {
        heading: 'AI 处理与第三方共享',
        blocks: [
          {
            type: 'p',
            text:
              '本服务的 AI 能力由第三方服务商提供，包括大语言模型（生成解读与追问回答）、语音识别（将语音转写为文字）与向量化（用于检索相关参考资料）。为实现这些功能，你的梦境文本、语音或其转写结果以及相关内容会被传输至这些第三方服务商进行处理。',
          },
          {
            type: 'p',
            text:
              '具体服务商取决于我们当时的配置，可能包括但不限于：OpenAI、火山引擎（豆包 / 方舟）、DeepSeek、Moonshot（Kimi）、阿里云通义千问，以及其他提供 OpenAI 兼容接口的服务商。',
          },
          {
            type: 'p',
            text:
              '我们不会将你的电子邮箱、账号昵称等可直接识别身份的信息随梦境内容一并发送给上述服务商，但梦境文本本身可能包含你自行写入的个人信息，请谨慎填写。',
          },
          {
            type: 'p',
            text:
              '除以下情形外，我们不会向第三方共享你的个人信息：为提供服务而必须的受托处理（如上述 AI 服务商、支付服务商、邮件发送服务、服务器与存储服务商）；你主动选择公开的社区内容；法律法规要求或主管机关依法要求；为保护用户或公众安全所必需。',
          },
        ],
      },
      {
        heading: '存储位置与跨境传输',
        blocks: [
          {
            type: 'p',
            text:
              '本服务的数据存储于我们租用的服务器（具体位置取决于部署配置，可能位于中国境内或境外）。在使用第三方 AI 服务商处理数据时，可能发生数据跨境传输，例如传输至位于美国或中国的服务商。',
          },
          {
            type: 'p',
            text:
              '我们会采取合同与技术措施，要求服务商按约定处理数据；但不同国家或地区的数据保护法律水平可能存在差异。请你在充分了解本政策后再决定是否使用本服务。',
          },
        ],
      },
      {
        heading: '数据安全',
        blocks: [
          {
            type: 'ul',
            items: [
              '密码使用 Argon2 哈希存储，我们无法还原你的明文密码；',
              '登录凭证（refresh token）仅以哈希形式存储；',
              '站点通过 HTTPS 加密传输；',
              '管理操作留有审计记录，管理员访问受权限控制；',
              '我们采取访问控制与脱敏等措施降低风险。',
            ],
          },
          {
            type: 'p',
            text:
              '但互联网上不存在绝对安全。若发生可能影响你权益的数据安全事件，我们会在合理时间内通过站内提示或邮件告知你。',
          },
        ],
      },
      {
        heading: '数据保留期限',
        blocks: [
          {
            type: 'ul',
            items: [
              '账号数据：在你注销账号后保留 30 天冷静期（用于恢复账号与处理争议），冷静期届满后由定时任务清除。',
              '梦境与解读内容：随账号一并删除；若你单独删除某条内容，将按功能设计即时删除。',
              '同意与年龄声明记录：为留存合规证据，可能在你注销后以最小化形式保留必要期限。',
              '订阅与交易记录：为记账、税务与争议处理，在法定期限内保留。',
              '统计事件：账号注销后去除与账号的关联，以匿名形式保留用于汇总统计。',
              'AI 调用记录：我们记录调用状态、耗时与模型名称等元信息，不记录或长期保存梦境正文。',
            ],
          },
          {
            type: 'p',
            text:
              '受备份、日志或法律要求的限制，部分数据在被删除后可能于备份中短暂存在，我们会在合理期限内使其不可恢复。',
          },
        ],
      },
      {
        heading: '你的权利',
        blocks: [
          {
            type: 'ul',
            items: [
              '访问与导出：在账户设置中下载你的全部数据（JSON 格式）。',
              '更正：修改账号昵称等信息。',
              '删除：删除单条内容，或注销整个账号。',
              '撤回同意：你可以撤回对隐私政策的同意，但这将导致你无法继续使用本服务。',
              '反对与投诉：你可以通过本页面所列邮箱反对特定处理或提出投诉。',
            ],
          },
          {
            type: 'p',
            text:
              '我们将在合理期限内响应你的请求。若你所在国家或地区的法律赋予你更多权利，我们同样尊重并尽量配合。',
          },
        ],
      },
      {
        heading: '未成年人',
        blocks: [
          {
            type: 'p',
            text:
              '本服务仅面向年满 18 周岁的用户。我们不会在明知的情况下收集未成年人的个人信息。若发现账号由未成年人注册，我们将删除该账号及相关数据。',
          },
        ],
      },
      {
        heading: '本地存储与 Cookie',
        blocks: [
          {
            type: 'p',
            text:
              '本服务使用浏览器本地存储（localStorage）保存你的登录凭证、主题偏好、界面语言与社区匿名标识，用于维持登录状态与个性化体验。我们当前不使用第三方广告或行为追踪 Cookie。',
          },
          {
            type: 'p',
            text:
              '你可以通过清除浏览器数据删除这些本地存储，但这会导致你需要重新登录。',
          },
        ],
      },
      {
        heading: '政策更新',
        blocks: [
          {
            type: 'p',
            text:
              '我们可能不时更新本政策。更新后会在本页面更新版本与"最后更新"日期，重大变更会通过站内提示或邮件等合理方式通知你。',
          },
          {
            type: 'p',
            text:
              '变更生效后你继续使用本服务，即视为接受更新后的政策。',
          },
        ],
      },
    ],
  },

  'en-US': {
    title: 'Privacy Policy',
    updatedAt: '2026-10-17',
    summary:
      'This policy explains what information Dream Diary (https://dream.colorisland.net) collects when you use the Service, how it is used and shared, how it is stored and protected, and what rights you have over your information. Please read it together with the Terms of Service.',
    sections: [
      {
        heading: 'Overview',
        blocks: [
          {
            type: 'p',
            text:
              'The Service is independently developed and operated by an individual and is not a corporate entity. We value your privacy and try to collect only the information necessary to provide the Service.',
          },
          {
            type: 'p',
            text:
              'This policy applies to all users of the Service. It is available in multiple languages; in case of any ambiguity or conflict between language versions, the Chinese version prevails.',
          },
          {
            type: 'p',
            text: 'The Service is intended for users aged 18 and over and is not directed at children.',
          },
        ],
      },
      {
        heading: 'What We Collect',
        blocks: [
          {
            type: 'ul',
            items: [
              'Account information: email address, password (stored only as an Argon2 hash), optional display name, interface language and time zone, registration time, and records of your consent to the Terms of Service, this Privacy Policy and the age declaration (consent time and version).',
              'Content you submit: dream text, voice recordings and their transcripts, and any other content you choose to upload.',
              'AI interpretation results: interpretation text, emotion and intensity, tags, summaries, follow-up questions and answers, the model name used, and generation status.',
              'Community interactions: sharing status, likes, comments, favourites and reports, together with your anonymous alias.',
              'Subscription and payment information: your subscription plan, status and renewal date, together with the transaction identifier, amount and payment time returned by the payment provider. We do not store your full card number or payment password.',
              'Account security information: session identifiers, session creation and expiry times, and the IP address and browser User-Agent at sign-in. This information is used only for session management and security; we do not keep a separate login history.',
              'Usage and statistics: feature usage events (such as recording, interpretation, sharing) and quota usage. After you delete your account, these events are stripped of their association with your account.',
            ],
          },
          {
            type: 'p',
            text:
              'We do not collect your contacts, photo library (other than files you upload), precise location, device identifiers or third-party advertising identifiers.',
          },
        ],
      },
      {
        heading: 'How We Use It',
        blocks: [
          {
            type: 'ul',
            items: [
              'To provide and maintain the Service: creating accounts, recording and displaying dreams, generating AI interpretations, and providing community features.',
              'Billing and subscription management: handling subscription sign-up, renewal, reconciliation and refunds, and issuing relevant records.',
              'Security and abuse prevention: preventing abuse, enforcing rate limits, detecting abnormal sign-ins and handling reports.',
              'Communication: sending verification emails, account security alerts and service notices.',
              'Improving the Service: understanding usage in aggregate or anonymised form.',
            ],
          },
          {
            type: 'p',
            text:
              'We do not sell your personal information to third parties and do not use it for third-party advertising.',
          },
        ],
      },
      {
        heading: 'AI Processing and Third-Party Sharing',
        blocks: [
          {
            type: 'p',
            text:
              'The AI features of the Service are provided by third-party providers, including large language models (to generate interpretations and answer follow-up questions), speech recognition (to transcribe voice) and embeddings (to retrieve relevant reference material). To deliver these features, your dream text, voice recording or its transcript and related content are transmitted to these providers for processing.',
          },
          {
            type: 'p',
            text:
              'The specific providers depend on our configuration at the time and may include, without limitation: OpenAI, Volcano Engine (Doubao / Ark), DeepSeek, Moonshot (Kimi), Alibaba Cloud Qwen, and other providers offering OpenAI-compatible APIs.',
          },
          {
            type: 'p',
            text:
              'We do not send directly identifying information such as your email address or display name to these providers along with your dream content. However, the dream text itself may contain personal information you choose to write, so please be careful.',
          },
          {
            type: 'p',
            text:
              'We do not share your personal information with third parties except: where necessary to provide the Service through processors (such as the AI providers, payment providers, email delivery services, and server and storage providers); where you choose to make community content public; where required by law or by a competent authority; or where necessary to protect the safety of users or the public.',
          },
        ],
      },
      {
        heading: 'Storage Location and Cross-Border Transfers',
        blocks: [
          {
            type: 'p',
            text:
              'Data is stored on servers we rent (the location depends on the deployment configuration and may be inside or outside China). Processing by third-party AI providers may involve cross-border transfers, for example to providers located in the United States or China.',
          },
          {
            type: 'p',
            text:
              'We take contractual and technical measures to require providers to process data as agreed; however, the level of data protection law may differ between countries and regions. Please decide whether to use the Service after reading this policy carefully.',
          },
        ],
      },
      {
        heading: 'Data Security',
        blocks: [
          {
            type: 'ul',
            items: [
              'Passwords are stored using Argon2 hashing; we cannot recover your plaintext password.',
              'Refresh tokens are stored only in hashed form.',
              'The site transmits data over HTTPS.',
              'Administrative actions are audit-logged and admin access is permission-controlled.',
              'We apply access controls and masking to reduce risk.',
            ],
          },
          {
            type: 'p',
            text:
              'No system on the internet is perfectly secure. If a data security incident occurs that may affect your rights, we will inform you within a reasonable time through an in-site notice or email.',
          },
        ],
      },
      {
        heading: 'How Long We Keep Data',
        blocks: [
          {
            type: 'ul',
            items: [
              'Account data: kept for a 30-day cooling-off period after you delete your account (to allow recovery and to handle disputes), then removed by a scheduled task.',
              'Dreams and interpretations: deleted together with your account; if you delete an individual item, it is deleted immediately as designed.',
              'Consent and age-declaration records: for compliance evidence, these may be retained in minimised form for a necessary period after deletion.',
              'Subscription and transaction records: retained for the period required by law for accounting, tax and dispute-handling purposes.',
              'Usage events: after account deletion, they are stripped of their link to your account and retained anonymously for aggregate statistics.',
              'AI call records: we record metadata such as status, latency and model name; we do not record or retain dream text.',
            ],
          },
          {
            type: 'p',
            text:
              'Subject to backups, logs or legal requirements, some data may briefly persist in backups after deletion; we will make it irrecoverable within a reasonable period.',
          },
        ],
      },
      {
        heading: 'Your Rights',
        blocks: [
          {
            type: 'ul',
            items: [
              'Access and export: download all of your data (in JSON) from your account settings.',
              'Correction: edit your display name and similar information.',
              'Deletion: delete an individual item, or delete your entire account.',
              'Withdrawal of consent: you may withdraw consent to this Privacy Policy, but this will prevent you from continuing to use the Service.',
              'Objection and complaints: you may object to specific processing or lodge a complaint using the email address listed on this page.',
            ],
          },
          {
            type: 'p',
            text:
              'We will respond to your request within a reasonable period. If the law of your country or region grants you additional rights, we respect them and will cooperate as far as we can.',
          },
        ],
      },
      {
        heading: 'Minors',
        blocks: [
          {
            type: 'p',
            text:
              'The Service is intended only for users aged 18 and over. We do not knowingly collect personal information from minors. If we discover that an account was registered by a minor, we will delete that account and the related data.',
          },
        ],
      },
      {
        heading: 'Local Storage and Cookies',
        blocks: [
          {
            type: 'p',
            text:
              'The Service uses browser local storage (localStorage) to save your sign-in credentials, theme preference, interface language and community alias in order to maintain your session and personalise your experience. We currently do not use third-party advertising or behavioural tracking cookies.',
          },
          {
            type: 'p',
            text:
              'You can remove this local storage by clearing your browser data, but this will require you to sign in again.',
          },
        ],
      },
      {
        heading: 'Updates to This Policy',
        blocks: [
          {
            type: 'p',
            text:
              'We may update this policy from time to time. When we do, we will update the version and the "last updated" date on this page, and will notify you of material changes through reasonable means such as an in-site notice or email.',
          },
          {
            type: 'p',
            text:
              'If you continue to use the Service after the changes take effect, you are deemed to accept the updated policy.',
          },
        ],
      },
    ],
  },

  'ja-JP': {
    title: 'プライバシーポリシー',
    updatedAt: '2026-10-17',
    summary:
      '本ポリシーは、Dream Diary（https://dream.colorisland.net）が本サービスの利用に際してどのような情報を収集し、どのように利用・共有し、どのように保存・保護するか、またあなたが自身の情報についてどのような権利を持つかを説明します。利用規約とあわせてお読みください。',
    sections: [
      {
        heading: '概要',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスは個人が独自に開発・運営しており、法人ではありません。当方はあなたのプライバシーを尊重し、サービスの提供に必要な情報のみを収集するよう努めます。',
          },
          {
            type: 'p',
            text:
              '本ポリシーは本サービスのすべての利用者に適用されます。複数の言語で提供され、各言語版の間に曖昧さや矛盾がある場合は中国語版が優先します。',
          },
          {
            type: 'p',
            text: '本サービスは 18 歳以上の利用者を対象とし、児童を対象としていません。',
          },
        ],
      },
      {
        heading: '収集する情報',
        blocks: [
          {
            type: 'ul',
            items: [
              'アカウント情報：メールアドレス、パスワード（Argon2 ハッシュとしてのみ保存）、表示名（任意）、表示言語とタイムゾーン、登録日時、および利用規約・本ポリシー・年齢申告への同意記録（同意日時とバージョン）。',
              '投稿されたコンテンツ：夢のテキスト、音声記録とその文字起こし、およびあなたが任意でアップロードしたその他のコンテンツ。',
              'AI 解釈の結果：解釈テキスト、感情と強度、タグ、要約、追加の質問と回答、使用したモデル名、生成ステータス。',
              'コミュニティでの交流：共有状態、「いいね」、コメント、お気に入り、通報の記録、および匿名の別名。',
              'サブスクリプションと支払い情報：購読プラン、購読状態と更新日時、および決済事業者から返される取引識別子、金額、支払日時。当方はあなたの完全なカード番号や決済パスワードを保存しません。',
              'アカウントのセキュリティ情報：セッション識別子、セッションの作成・有効期限、ログイン時の IP アドレスとブラウザの User-Agent。これらはセッション管理と安全確保の目的にのみ使用し、ログイン履歴を別途記録することはありません。',
              '利用・統計情報：機能の利用イベント（記録・解釈・共有など）と解釈枠の利用状況。退会後、これらのイベントはアカウントとの関連を除去します。',
            ],
          },
          {
            type: 'p',
            text:
              '当方は、連絡先、写真ライブラリ（あなたが自らアップロードしたものを除く）、正確な位置情報、端末識別子、第三者の広告識別子を収集しません。',
          },
        ],
      },
      {
        heading: '情報の利用目的',
        blocks: [
          {
            type: 'ul',
            items: [
              'サービスの提供と維持：アカウント作成、夢の記録と表示、AI 解釈の生成、コミュニティ機能の提供。',
              '請求と購読の管理：購読の開始、更新、照合、返金の処理、および関連する記録の発行。',
              '安全と不正対策：濫用の防止、レート制限の実施、異常ログインの検知、通報の処理。',
              '連絡：認証メール、アカウントの安全に関する通知、サービスに関するお知らせの送信。',
              'サービスの改善：集計または匿名化された形での利用状況の把握。',
            ],
          },
          {
            type: 'p',
            text:
              '当方は、あなたの個人情報を第三者に販売せず、第三者広告に利用しません。',
          },
        ],
      },
      {
        heading: 'AI 処理と第三者への共有',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスの AI 機能は第三者のサービス提供者によって実現されます。これには大規模言語モデル（解釈の生成と追加質問への回答）、音声認識（音声の文字起こし）、およびベクトル化（関連資料の検索）が含まれます。これらの機能の提供のため、あなたの夢のテキスト、音声またはその文字起こし、および関連コンテンツがこれらの提供者に送信され処理されます。',
          },
          {
            type: 'p',
            text:
              '具体的な提供者はその時点の構成により異なり、以下に限られません：OpenAI、Volcano Engine（豆包 / Ark）、DeepSeek、Moonshot（Kimi）、Alibaba Cloud Qwen、その他 OpenAI 互換 API を提供する事業者。',
          },
          {
            type: 'p',
            text:
              '当方は、メールアドレスや表示名など直接的に個人を識別する情報を、夢の内容とともにこれらの提供者へ送信しません。ただし夢のテキスト自体にあなたが記載した個人情報が含まれる可能性があるため、記入にはご注意ください。',
          },
          {
            type: 'p',
            text:
              '当方は、次の場合を除き、あなたの個人情報を第三者と共有しません：サービスの提供に必要な委託処理（上記の AI 提供者、決済事業者、メール配信サービス、サーバー・ストレージ事業者など）、あなたが自ら公開を選んだコミュニティの内容、法令または所管官庁の適法な要求、利用者や公衆の安全を保護するために必要な場合。',
          },
        ],
      },
      {
        heading: '保存場所と越境移転',
        blocks: [
          {
            type: 'p',
            text:
              'データは当方が借りているサーバーに保存されます（場所は構成により異なり、中国国内または国外の場合があります）。第三者の AI 提供者による処理では、米国や中国に所在する提供者への移転など、越境移転が生じることがあります。',
          },
          {
            type: 'p',
            text:
              '当方は、提供者に契約上・技術上の措置により合意に従った処理を求めます。ただし、国や地域によってデータ保護法制の水準は異なる場合があります。本ポリシーを十分にご理解のうえ、本サービスの利用をご判断ください。',
          },
        ],
      },
      {
        heading: 'データの安全性',
        blocks: [
          {
            type: 'ul',
            items: [
              'パスワードは Argon2 ハッシュで保存され、当方は平文を復元できません。',
              '更新トークン（refresh token）はハッシュ形式でのみ保存されます。',
              'サイトは HTTPS で暗号化して通信します。',
              '管理操作は監査記録として残り、管理者のアクセスは権限により制御されます。',
              '当方はアクセス制御やマスキングなどの措置によりリスクを低減します。',
            ],
          },
          {
            type: 'p',
            text:
              'ただし、インターネット上に絶対的な安全はありません。あなたの権利に影響しうるデータセキュリティ事案が発生した場合、当方は合理的な期間内にサイト内通知またはメールでお知らせします。',
          },
        ],
      },
      {
        heading: '保存期間',
        blocks: [
          {
            type: 'ul',
            items: [
              'アカウントデータ：退会後 30 日間のクーリングオフ期間（復元および紛争対応のため）保持し、期間の満了後に定期処理で削除します。',
              '夢と解釈の内容：アカウントとともに削除されます。個別に削除した場合は、機能の設計どおり直ちに削除されます。',
              '同意と年齢申告の記録：コンプライアンス上の証拠として、退会後も必要期間、最小化した形で保持する場合があります。',
              '購読と取引の記録：会計・税務・紛争処理のため、法令で定められた期間保持します。',
              '利用イベント：退会後、アカウントとの関連を除去し、匿名の形で集計統計のために保持します。',
              'AI 呼び出し記録：状態・所要時間・モデル名などのメタ情報を記録し、夢の本文は記録・長期保存しません。',
            ],
          },
          {
            type: 'p',
            text:
              'バックアップ、ログ、法令上の要求により、削除後も一部のデータがバックアップに一時的に残る場合がありますが、合理的な期間内に復元不可能な状態にします。',
          },
        ],
      },
      {
        heading: 'あなたの権利',
        blocks: [
          {
            type: 'ul',
            items: [
              'アクセスとエクスポート：アカウント設定からあなたの全データ（JSON 形式）をダウンロードできます。',
              '訂正：表示名などの情報を変更できます。',
              '削除：個別の内容を削除するか、アカウント全体を退会できます。',
              '同意の撤回：本ポリシーへの同意を撤回できますが、その場合本サービスを継続利用できなくなります。',
              '異議と苦情：本ページに記載のメールアドレスから、特定の処理に異議を述べたり苦情を申し立てることができます。',
            ],
          },
          {
            type: 'p',
            text:
              '当方は合理的な期間内にご要望に対応します。あなたの国や地域の法律がより多くの権利を認めている場合も、当方はそれを尊重し可能な限り協力します。',
          },
        ],
      },
      {
        heading: '未成年者',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスは 18 歳以上の利用者のみを対象としています。当方は、未成年者の個人情報を故意に収集することはありません。未成年者が登録したアカウントを発見した場合、当該アカウントと関連データを削除します。',
          },
        ],
      },
      {
        heading: 'ローカルストレージと Cookie',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスは、ログイン状態の維持と体験の個別化のため、ブラウザのローカルストレージ（localStorage）にログイン情報、テーマ設定、表示言語、コミュニティの匿名識別子を保存します。現時点で、第三者の広告や行動追跡の Cookie は使用していません。',
          },
          {
            type: 'p',
            text:
              'ブラウザのデータを消去することでこれらを削除できますが、その場合は再度ログインが必要になります。',
          },
        ],
      },
      {
        heading: 'ポリシーの更新',
        blocks: [
          {
            type: 'p',
            text:
              '当方は本ポリシーを随時更新することがあります。更新した場合は本ページのバージョンと「最終更新」日を更新し、重要な変更はサイト内通知やメールなど合理的な方法でお知らせします。',
          },
          {
            type: 'p',
            text:
              '変更の発効後も本サービスを利用し続けた場合、更新後のポリシーに同意したものとみなします。',
          },
        ],
      },
    ],
  },
}
