/**
 * 《用户服务协议》正文（中 / 英 / 日三语）。
 *
 * 写作口径与站点实际实现保持一致（依据后端代码核实）：
 * - 本服务为个人独立开发运营，非公司主体；
 * - 注册须年满 18 周岁并完成邮箱验证；
 * - AI 解读调用第三方大语言模型，梦境文本会被发送至第三方处理；
 * - 匿名分享后，社区公开展示「经敏感信息掩码后的梦境正文」及标题、AI 摘要、
 *   情绪与强度、标签、匿名别名、时间与互动数据（对应后端 build_blurred_content）；
 * - 解读配额：每日 3 次 / 每月 30 次；LLM 用户级限流每分钟 12 次模型请求（非解梦次数）；
 * - 提供付费订阅方案，通过第三方支付服务商计费；
 * - 注销后进入 30 天冷静期，届满由定时任务清除。
 */
import type { LegalDocSet } from './index'

export const TERMS: LegalDocSet = {
  'zh-CN': {
    title: '用户服务协议',
    updatedAt: '2026-10-17',
    summary:
      '本协议是你与 Dream Diary（梦境日记，站点地址 https://dream.colorisland.net）之间就使用本网站及相关服务达成的约定。请在注册前完整阅读：在注册流程中勾选同意，即表示你已阅读、理解并接受本协议的全部条款。',
    sections: [
      {
        heading: '关于本协议与服务提供方',
        blocks: [
          {
            type: 'p',
            text:
              'Dream Diary（下称"本服务"或"我们"）是一个由个人独立开发并运营的梦境记录与 AI 解读网站，站点地址为 https://dream.colorisland.net。我们不是公司，也未在任何司法辖区注册为法人实体。',
          },
          {
            type: 'p',
            text:
              '本服务面向全球用户开放，你可以在注册时选择界面语言。本协议备有多种语言版本，若各语言版本之间存在歧义或冲突，以中文版本为准。',
          },
          {
            type: 'p',
            text:
              '使用本服务须年满 18 周岁。注册时你需就此作出声明。若你未满 18 周岁，请勿注册或使用本服务。',
          },
        ],
      },
      {
        heading: '服务内容与性质',
        blocks: [
          {
            type: 'p',
            text: '本服务提供梦境记录、语音转写、AI 自动解读、梦境数据统计以及匿名社区分享等功能：',
          },
          {
            type: 'ul',
            items: [
              '梦境记录：以文字或语音记录你的梦境内容，语音将被转写为文字。',
              'AI 解读：调用第三方大语言模型，基于你提供的梦境文本生成心理学视角的解读文本、情绪与主题标签，并支持你就解读继续追问。',
              '社区分享：你可选择将梦境以匿名形式分享至社区广场，供其他用户浏览与互动。',
            ],
          },
          {
            type: 'p',
            text:
              '重要提示：AI 生成的解读由自动化算法产生，仅供自我探索与娱乐参考，不构成医疗、心理、精神健康、法律、财务或任何专业诊断与建议。请勿依据解读内容作出健康、财务或法律方面的决定。若你正经历严重的心理困扰或危机，请立即联系当地紧急服务或专业机构。',
          },
          {
            type: 'p',
            text:
              'AI 输出可能不准确、不完整或存在偏差。我们不对解读内容的准确性、适用性或完整性作出任何保证。',
          },
        ],
      },
      {
        heading: '账号与安全',
        blocks: [
          {
            type: 'ul',
            items: [
              '注册需提供有效电子邮箱、设置符合强度要求的密码，并完成邮箱验证。',
              '你应妥善保管账号与密码，不得与他人共享账号。',
              '通过你的账号进行的一切操作视为你本人所为，除非你能证明账号被他人盗用且你已及时通知我们。',
              '如发现账号被盗用或存在安全隐患，请立即通过本页面所列邮箱联系我们。',
            ],
          },
          {
            type: 'p',
            text:
              '我们可能因安全、维护或合规需要，对账号采取限制措施（例如限流、临时冻结或要求重置密码）。',
          },
        ],
      },
      {
        heading: '用户内容与授权',
        blocks: [
          {
            type: 'p',
            text:
              '你通过本服务提交的梦境文本、语音、图片及其他内容（下称"用户内容"）的所有权归你所有。',
          },
          {
            type: 'p',
            text:
              '为向你提供服务，你授予我们一项非独占、免费、可在必要的第三方受托范围内转授的许可，用于：存储与展示用户内容；调用第三方 AI 服务生成解读；在你选择分享时以匿名形式在社区展示；进行必要的安全审核与故障排查。该许可仅限于运营与改进本服务之目的。',
          },
          {
            type: 'p',
            text:
              '请勿在梦境内容中填写身份证号、银行卡号、精确住址、他人隐私等敏感个人信息。即便我们采取脱敏措施，也无法保证完全消除识别风险。',
          },
        ],
      },
      {
        heading: '匿名分享与社区规范',
        blocks: [
          {
            type: 'p',
            text:
              '你可以自愿将梦境以匿名形式分享至社区。为便于你了解公开范围，分享后以下信息将公开展示给其他用户：',
          },
          {
            type: 'ul',
            items: [
              '经敏感信息掩码处理后的梦境正文（移动端可能以模糊效果呈现，但仍可通过交互查看）；',
              '梦境标题、AI 摘要、情绪与强度、标签；',
              '匿名别名（形式为"匿名梦友 #NNNN"，每 30 天自动轮换）；',
              '分享时间，以及点赞、评论、收藏等互动数据。',
            ],
          },
          {
            type: 'p',
            text:
              '你的电子邮箱、账号昵称、IP 地址等身份信息不会因分享而公开。分享与取消分享均由你自行控制。',
          },
          {
            type: 'p',
            text: '你应遵守以下社区规范：',
          },
          {
            type: 'ul',
            items: [
              '不得发布违法、色情、暴力、仇恨、骚扰、教唆自杀或自伤、或侵犯他人合法权益的内容；',
              '不得发布他人的隐私信息或未经授权的内容；',
              '不得发布广告、垃圾信息或恶意链接；',
              '不得利用自动化手段批量抓取、刷量或干扰社区秩序。',
            ],
          },
          {
            type: 'p',
            text:
              '若某条分享被其他用户举报达到一定阈值（当前为 3 次），系统会自动将其从社区下架。我们保留在收到举报或投诉后审核并删除内容、限制或终止账号的权利。',
          },
        ],
      },
      {
        heading: '使用配额与合理使用',
        blocks: [
          {
            type: 'ul',
            items: [
              '每个账号每日可发起 3 次 AI 解读，每月 30 次；',
              '大语言模型调用存在用户级频率限制（当前为每分钟 12 次模型请求）。该限制按模型请求次数计算：一次梦境解读通常包含多次模型调用，因此你在该分钟内可发起的解读次数会少于 12 次；',
              '我们可能为保障服务稳定而调整上述配额与限制。',
            ],
          },
          {
            type: 'p',
            text: '你不得通过多账号、脚本或其他方式规避配额与限流。',
          },
        ],
      },
      {
        heading: '付费订阅与计费',
        blocks: [
          {
            type: 'p',
            text:
              '本服务提供付费订阅方案，你可以自愿选择订阅以获得更多功能或更高配额。订阅的价格、包含的功能与配额以订阅页面的实时展示为准。',
          },
          {
            type: 'ul',
            items: [
              '订阅通过第三方支付服务商完成，我们不直接存储你的完整银行卡号或支付密码；',
              '除你主动确认外，我们不会为你开通订阅或产生扣费；订阅默认按所选周期自动续费，你可在订阅管理页面随时取消，取消后当前计费周期届满前仍可继续使用；',
              '订阅费用一经支付，除适用法律另有规定（例如你所在地区赋予的撤销权或退款权）外不予退还；',
              '我们可能调整订阅价格或方案内容，调整将提前通知并在下一个计费周期生效；',
              '若你注销账号，已生效的订阅不会自动终止，请你先行取消订阅，以避免后续扣费。',
            ],
          },
          {
            type: 'p',
            text:
              '若你对已支付费用存在异议，请首先通过本页面所列邮箱与我们联系，我们将尽快核查处理。',
          },
        ],
      },
      {
        heading: '知识产权',
        blocks: [
          {
            type: 'p',
            text:
              '本服务的软件、界面设计、商标、文案（用户内容除外）等知识产权归我们或相应权利人所有。',
          },
          {
            type: 'p',
            text:
              '在遵守本协议的前提下，你可以在个人非商业场景中使用本服务，并使用你自行记录的梦境内容与为其生成的解读。',
          },
          {
            type: 'p',
            text:
              '未经许可，不得复制、修改、分发、出售或以其他方式商业利用本服务的任何部分。',
          },
        ],
      },
      {
        heading: '服务变更、中断与终止',
        blocks: [
          {
            type: 'ul',
            items: [
              '我们可能随时新增、修改或下线部分功能。',
              '本服务可能因维护、升级、网络故障、第三方服务中断或不可抗力而暂时或长期中断。',
              '你可以随时在账户设置中申请注销账号：注销后进入 30 天冷静期，冷静期内你可通过重新登录恢复账号；冷静期届满后，我们将按《隐私政策》约定的方式删除或匿名化相关数据。',
              '若你严重违反本协议，我们可限制或终止你对本服务的访问。',
            ],
          },
        ],
      },
      {
        heading: '免责声明',
        blocks: [
          {
            type: 'p',
            text:
              '本服务按"现状"与"现有"基础提供。在适用法律允许的最大范围内，我们不对服务的可用性、连续性、及时性、无错误或无有害成分作出保证。',
          },
          {
            type: 'p',
            text:
              '我们不保证 AI 解读内容准确、完整或适用于任何特定目的；你基于解读所作的任何决定及其后果，由你自行承担。',
          },
          {
            type: 'p',
            text:
              '梦境内容属于你个人的主观记录，我们不保证其真实性，也不对其引发的第三方主张负责。',
          },
        ],
      },
      {
        heading: '责任限制',
        blocks: [
          {
            type: 'p',
            text:
              '在适用法律允许的最大范围内，对于因使用或无法使用本服务而产生的任何间接、附带、特殊、后果性或惩罚性损害（包括但不限于数据丢失、名誉损害、预期利益损失），我们均不承担责任。',
          },
          {
            type: 'p',
            text:
              '我们对你的全部责任合计不超过你在过去 12 个月内就本服务实际支付的费用（若你在该期间未支付任何费用，则为 0）。',
          },
          {
            type: 'p',
            text:
              '本条不排除或限制依法律强制性规定不可排除的责任，例如因我们故意或重大过失造成的人身损害。',
          },
        ],
      },
      {
        heading: '协议变更',
        blocks: [
          {
            type: 'p',
            text:
              '我们可能不时修订本协议。修订后我们会在本页面更新版本与"最后更新"日期；重大变更会通过站内提示或邮件等合理方式通知你。',
          },
          {
            type: 'p',
            text:
              '变更生效后你继续使用本服务，即视为接受修订后的协议；若你不同意，请停止使用并可以申请注销账号。',
          },
        ],
      },
      {
        heading: '适用法律与争议解决',
        blocks: [
          {
            type: 'p',
            text:
              '本协议不指定某一特定国家的法律为唯一适用法律。在不违反强制适用规定的前提下，本协议的解释与履行以本服务运营者所在地法律为依据；本条不排除你所在国家或地区消费者保护法律中对你强制适用的规定。',
          },
          {
            type: 'p',
            text:
              '因本协议产生的争议，双方应首先友好协商解决；协商不成的，可提交运营者所在地有管辖权的司法机构处理。本条不影响你依法向本地消费者保护机构投诉的权利。',
          },
        ],
      },
    ],
  },

  'en-US': {
    title: 'Terms of Service',
    updatedAt: '2026-10-17',
    summary:
      'This agreement governs your use of Dream Diary (https://dream.colorisland.net) and its related services. Please read it in full before registering: by checking the consent box during registration, you confirm that you have read, understood and accepted all of these terms.',
    sections: [
      {
        heading: 'About These Terms and the Service Provider',
        blocks: [
          {
            type: 'p',
            text:
              'Dream Diary (the "Service", "we" or "us") is a dream journaling and AI interpretation website independently developed and operated by an individual, available at https://dream.colorisland.net. We are not a company and are not registered as a legal entity in any jurisdiction.',
          },
          {
            type: 'p',
            text:
              'The Service is open to users worldwide, and you may choose the interface language when registering. These Terms are provided in multiple languages; in case of any ambiguity or conflict between language versions, the Chinese version prevails.',
          },
          {
            type: 'p',
            text:
              'You must be at least 18 years old to use the Service, and you are required to declare this when registering. If you are under 18, please do not register for or use the Service.',
          },
        ],
      },
      {
        heading: 'What the Service Does',
        blocks: [
          {
            type: 'p',
            text:
              'The Service provides dream recording, voice transcription, automated AI interpretation, dream statistics, and anonymous community sharing:',
          },
          {
            type: 'ul',
            items: [
              'Dream recording: you record your dreams by text or voice, and voice recordings are transcribed into text.',
              'AI interpretation: we call third-party large language models to generate a psychological-style reading of the dream text you provide, along with emotion and theme labels, and to answer your follow-up questions.',
              'Community sharing: you may voluntarily share a dream anonymously to the community feed for other users to view and interact with.',
            ],
          },
          {
            type: 'p',
            text:
              'Important: AI-generated interpretations are produced by automated algorithms and are provided for self-reflection and entertainment only. They do not constitute medical, psychological, mental-health, legal, financial or any other professional diagnosis or advice. Do not make health, financial or legal decisions based on them. If you are experiencing serious distress or a crisis, contact your local emergency services or a qualified professional immediately.',
          },
          {
            type: 'p',
            text:
              'AI output may be inaccurate, incomplete or biased. We make no warranty as to the accuracy, suitability or completeness of any interpretation.',
          },
        ],
      },
      {
        heading: 'Accounts and Security',
        blocks: [
          {
            type: 'ul',
            items: [
              'Registration requires a valid email address, a password meeting our strength requirements, and completion of email verification.',
              'You are responsible for keeping your account and password secure and must not share your account with others.',
              'All activity carried out through your account is deemed to be yours, unless you can show that the account was used by another person without your authorisation and that you notified us promptly.',
              'If you suspect your account has been compromised, contact us immediately at the email address listed at the end of this page.',
            ],
          },
          {
            type: 'p',
            text:
              'We may restrict an account where necessary for security, maintenance or compliance reasons (for example, rate limiting, temporary suspension or requiring a password reset).',
          },
        ],
      },
      {
        heading: 'Your Content and the Licence You Grant',
        blocks: [
          {
            type: 'p',
            text:
              'You retain ownership of the dream text, voice recordings, images and other content you submit through the Service ("Your Content").',
          },
          {
            type: 'p',
            text:
              'To provide the Service to you, you grant us a non-exclusive, royalty-free licence, sublicensable only to the extent necessary to engage third-party processors, to: store and display Your Content; call third-party AI services to generate interpretations; display it anonymously in the community when you choose to share it; and perform security review and troubleshooting. This licence is limited to operating and improving the Service.',
          },
          {
            type: 'p',
            text:
              'Please do not include sensitive personal information such as identity numbers, bank card numbers, precise addresses or other people\'s private data in your dream content. Even where we apply masking measures, we cannot guarantee that all identification risk is eliminated.',
          },
        ],
      },
      {
        heading: 'Anonymous Sharing and Community Rules',
        blocks: [
          {
            type: 'p',
            text:
              'You may voluntarily share a dream anonymously to the community. So that you understand what becomes public, the following information is displayed to other users after you share:',
          },
          {
            type: 'ul',
            items: [
              'the dream text after sensitive information has been masked (on mobile it may appear blurred, but can still be viewed through interaction);',
              'the dream title, AI summary, emotion and intensity, and tags;',
              'an anonymous alias (in the form "Anonymous Dreamer #NNNN", automatically rotated every 30 days);',
              'the sharing time and interaction data such as likes, comments and favourites.',
            ],
          },
          {
            type: 'p',
            text:
              'Your email address, display name, IP address and similar identifying information are not made public by sharing. You control whether to share and to stop sharing.',
          },
          {
            type: 'p',
            text: 'You agree to comply with the following community rules:',
          },
          {
            type: 'ul',
            items: [
              'Do not post unlawful, pornographic, violent, hateful, harassing content, content that encourages suicide or self-harm, or content that infringes the rights of others.',
              'Do not post other people\'s private information or unauthorised content.',
              'Do not post advertisements, spam or malicious links.',
              'Do not use automated means to scrape, inflate engagement or otherwise disrupt the community.',
            ],
          },
          {
            type: 'p',
            text:
              'If a shared post is reported by other users and reaches a certain threshold (currently 3 reports), the system will automatically remove it from the community. We reserve the right to review and remove content, and to restrict or terminate accounts, upon reports or complaints.',
          },
        ],
      },
      {
        heading: 'Usage Quotas and Fair Use',
        blocks: [
          {
            type: 'ul',
            items: [
              'Each account may run 3 AI interpretations per day and 30 per month;',
              'large language model calls are subject to a per-user rate limit (currently 12 model requests per minute). This limit counts model requests: a single dream interpretation usually involves several model calls, so the number of interpretations you can start within that minute will be fewer than 12;',
              'we may adjust these quotas and limits to keep the Service stable.',
            ],
          },
          {
            type: 'p',
            text:
              'You must not circumvent quotas or rate limits through multiple accounts, scripts or other means.',
          },
        ],
      },
      {
        heading: 'Paid Subscriptions and Billing',
        blocks: [
          {
            type: 'p',
            text:
              'The Service offers paid subscription plans. You may voluntarily subscribe to obtain additional features or higher quotas. The price, included features and quotas are those shown on the subscription page at the relevant time.',
          },
          {
            type: 'ul',
            items: [
              'Subscriptions are processed through third-party payment providers; we do not directly store your full card number or payment password.',
              'We will not start a subscription or charge you unless you actively confirm it. Subscriptions renew automatically for the period you selected, and you can cancel at any time on the subscription management page; after cancellation you may continue to use the subscription until the end of the current billing period.',
              'Except where applicable law provides otherwise (for example a right of withdrawal or refund in your region), subscription fees are non-refundable once paid.',
              'We may change subscription prices or plan contents; we will give advance notice and the change will take effect from the next billing period.',
              'If you delete your account, an active subscription does not terminate automatically; please cancel it first to avoid further charges.',
            ],
          },
          {
            type: 'p',
            text:
              'If you have a question about a charge you have paid, please contact us first at the email address listed on this page and we will look into it promptly.',
          },
        ],
      },
      {
        heading: 'Intellectual Property',
        blocks: [
          {
            type: 'p',
            text:
              'The software, interface design, trademarks and text of the Service (excluding Your Content) are owned by us or the relevant rights holders.',
          },
          {
            type: 'p',
            text:
              'Subject to these Terms, you may use the Service for personal, non-commercial purposes, together with the dreams you record and the interpretations generated for them.',
          },
          {
            type: 'p',
            text:
              'You may not copy, modify, distribute, sell or otherwise commercially exploit any part of the Service without permission.',
          },
        ],
      },
      {
        heading: 'Changes, Interruption and Termination',
        blocks: [
          {
            type: 'ul',
            items: [
              'We may add, change or discontinue features at any time.',
              'The Service may be interrupted temporarily or permanently due to maintenance, upgrades, network failures, third-party outages or force majeure.',
              'You may request account deletion at any time in your account settings. After deletion your account enters a 30-day cooling-off period during which you can restore it by signing in again; once the period ends, we will delete or anonymise the relevant data as described in the Privacy Policy.',
              'If you seriously breach these Terms, we may restrict or terminate your access to the Service.',
            ],
          },
        ],
      },
      {
        heading: 'Disclaimer',
        blocks: [
          {
            type: 'p',
            text:
              'The Service is provided on an "as is" and "as available" basis. To the maximum extent permitted by applicable law, we do not warrant that the Service will be available, uninterrupted, timely, error-free or free of harmful components.',
          },
          {
            type: 'p',
            text:
              'We do not warrant that AI interpretations are accurate, complete or fit for any particular purpose; you assume all risk for any decision you make based on them.',
          },
          {
            type: 'p',
            text:
              'Dream content is your own subjective record; we do not warrant its truthfulness and are not responsible for third-party claims arising from it.',
          },
        ],
      },
      {
        heading: 'Limitation of Liability',
        blocks: [
          {
            type: 'p',
            text:
              'To the maximum extent permitted by applicable law, we are not liable for any indirect, incidental, special, consequential or punitive damages arising from your use of, or inability to use, the Service (including but not limited to loss of data, reputational harm or loss of expected profits).',
          },
          {
            type: 'p',
            text:
              'Our total aggregate liability to you will not exceed the amount you actually paid for the Service in the preceding 12 months (if you paid nothing during that period, this amount is zero).',
          },
          {
            type: 'p',
            text:
              'Nothing in this section excludes or limits liability that cannot be excluded under mandatory law, such as liability for personal injury caused by our wilful misconduct or gross negligence.',
          },
        ],
      },
      {
        heading: 'Changes to These Terms',
        blocks: [
          {
            type: 'p',
            text:
              'We may revise these Terms from time to time. When we do, we will update the version and the "last updated" date on this page, and will notify you of material changes through reasonable means such as an in-site notice or email.',
          },
          {
            type: 'p',
            text:
              'If you continue to use the Service after the changes take effect, you are deemed to accept the revised Terms; if you do not agree, please stop using the Service and you may request account deletion.',
          },
        ],
      },
      {
        heading: 'Governing Law and Dispute Resolution',
        blocks: [
          {
            type: 'p',
            text:
              'These Terms do not designate the law of any single country as exclusively applicable. To the extent not overridden by mandatory rules, the interpretation and performance of these Terms are governed by the laws of the operator\'s place of residence; nothing in this section excludes mandatory consumer-protection provisions of your own country or region.',
          },
          {
            type: 'p',
            text:
              'Disputes arising from these Terms should first be resolved through good-faith negotiation; if that fails, they may be submitted to a competent judicial body at the operator\'s place of residence. This does not affect your right to complain to your local consumer-protection authority.',
          },
        ],
      },
    ],
  },

  'ja-JP': {
    title: '利用規約',
    updatedAt: '2026-10-17',
    summary:
      '本規約は、あなたと Dream Diary（夢日記、サイトアドレス https://dream.colorisland.net）との間の、本サイトおよび関連サービスの利用に関する取り決めです。登録の前に全文をお読みください。登録時に同意のチェックを入れることは、本規約のすべての条項を読み、理解し、同意したことを意味します。',
    sections: [
      {
        heading: '本規約およびサービス提供者について',
        blocks: [
          {
            type: 'p',
            text:
              'Dream Diary（以下「本サービス」または「当方」）は、個人が独自に開発・運営する夢の記録と AI 解釈のウェブサイトであり、サイトアドレスは https://dream.colorisland.net です。当方は会社ではなく、いかなる法域においても法人として登記されていません。',
          },
          {
            type: 'p',
            text:
              '本サービスは世界中の利用者に公開されており、登録時に表示言語を選択できます。本規約は複数の言語で提供されます。各言語版の間に曖昧さや矛盾がある場合は、中国語版が優先します。',
          },
          {
            type: 'p',
            text:
              '本サービスの利用には 18 歳以上であることが必要であり、登録時にその旨を申告していただきます。18 歳未満の方は登録・利用しないでください。',
          },
        ],
      },
      {
        heading: 'サービスの内容と性質',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスは、夢の記録、音声の文字起こし、AI による自動解釈、夢データの統計、および匿名コミュニティでの共有といった機能を提供します。',
          },
          {
            type: 'ul',
            items: [
              '夢の記録：テキストまたは音声で夢の内容を記録します。音声はテキストに変換されます。',
              'AI 解釈：第三者の大規模言語モデルを呼び出し、あなたが提供した夢のテキストに基づいて心理学的な観点の解釈、感情・テーマのタグを生成し、追加の質問にも回答します。',
              'コミュニティ共有：夢を匿名でコミュニティに共有し、他の利用者が閲覧・交流できるようにすることができます。',
            ],
          },
          {
            type: 'p',
            text:
              '重要：AI が生成する解釈は自動アルゴリズムによるもので、自己理解と娯楽の参考に限られます。医療・心理・精神保健・法律・財務その他の専門的な診断や助言を構成するものではありません。解釈に基づいて健康・財務・法律上の判断を行わないでください。深刻な心の不調や危機にある場合は、直ちに現地の緊急窓口または専門機関に連絡してください。',
          },
          {
            type: 'p',
            text:
              'AI の出力は不正確・不完全・偏りを含む可能性があります。当方は解釈内容の正確性・適合性・完全性について保証しません。',
          },
        ],
      },
      {
        heading: 'アカウントとセキュリティ',
        blocks: [
          {
            type: 'ul',
            items: [
              '登録には有効なメールアドレス、強度要件を満たすパスワードの設定、およびメール認証の完了が必要です。',
              'アカウントとパスワードは適切に管理し、他人と共有しないでください。',
              'あなたのアカウントを通じて行われた行為はすべてあなた自身によるものとみなします。ただし、第三者による不正利用を証明し、かつあなたが速やかに当方へ通知した場合はこの限りではありません。',
              '不正利用やセキュリティ上の懸念がある場合は、本ページ末尾のメールアドレスまで直ちにご連絡ください。',
            ],
          },
          {
            type: 'p',
            text:
              '当方は、セキュリティ・保守・コンプライアンス上の必要に応じて、アカウントに制限（レート制限、一時停止、パスワード再設定の要求など）を課すことがあります。',
          },
        ],
      },
      {
        heading: 'ユーザーコンテンツと許諾',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスを通じて投稿された夢のテキスト、音声、画像その他のコンテンツ（以下「ユーザーコンテンツ」）の所有権はあなたに帰属します。',
          },
          {
            type: 'p',
            text:
              '本サービスを提供するため、あなたは当方に対し、非独占的・無償で、必要な第三者への委託の範囲に限り再許諾可能な利用許諾を付与します。その目的は、ユーザーコンテンツの保存と表示、第三者 AI サービスを呼び出しての解釈生成、あなたが共有を選んだ場合のコミュニティでの匿名表示、および必要な安全審査と障害対応です。この許諾は本サービスの運用と改善の目的に限定されます。',
          },
          {
            type: 'p',
            text:
              '夢の内容に、身分証明番号、銀行カード番号、正確な住所、他人のプライバシーなどの機微な個人情報を記載しないでください。当方がマスキング措置を講じても、識別リスクを完全に排除できるものではありません。',
          },
        ],
      },
      {
        heading: '匿名共有とコミュニティ規範',
        blocks: [
          {
            type: 'p',
            text:
              'あなたは任意で夢を匿名でコミュニティに共有できます。公開範囲を把握していただくため、共有後に以下の情報が他の利用者に表示されます。',
          },
          {
            type: 'ul',
            items: [
              '機微な情報をマスキングした後の夢の本文（モバイルではぼかして表示される場合がありますが、操作により閲覧できます）。',
              '夢のタイトル、AI 要約、感情と強度、タグ。',
              '匿名の別名（「匿名夢友 #NNNN」の形式で、30 日ごとに自動で切り替わります）。',
              '共有した日時、および「いいね」・コメント・お気に入りなどの交流データ。',
            ],
          },
          {
            type: 'p',
            text:
              'メールアドレス、表示名、IP アドレスなどの識別情報が共有によって公開されることはありません。共有するかどうか、共有をやめるかどうかはあなたが管理できます。',
          },
          {
            type: 'p',
            text: '以下のコミュニティ規範を遵守してください。',
          },
          {
            type: 'ul',
            items: [
              '違法、わいせつ、暴力、ヘイト、嫌がらせ、自殺・自傷の教唆、または他者の権利を侵害する内容を投稿しないこと。',
              '他人のプライバシー情報や無断のコンテンツを投稿しないこと。',
              '広告、スパム、悪意あるリンクを投稿しないこと。',
              '自動化手段による大量取得、不正な水増し、その他コミュニティの秩序を乱す行為を行わないこと。',
            ],
          },
          {
            type: 'p',
            text:
              '共有された投稿が他の利用者の通報により一定のしきい値（現在は 3 回）に達した場合、システムは自動的にコミュニティから取り下げます。当方は、通報や苦情を受けた場合に内容を審査・削除し、アカウントを制限または停止する権利を留保します。',
          },
        ],
      },
      {
        heading: '利用枠と適正利用',
        blocks: [
          {
            type: 'ul',
            items: [
              '1 アカウントにつき、AI 解釈は 1 日 3 回、1 か月 30 回まで利用できます。',
              '大規模言語モデルの呼び出しには、利用者単位のレート制限（現在は 1 分あたり 12 回のモデルリクエスト）があります。この制限はモデルリクエストの回数で計算されるため、1 回の夢の解釈には通常複数回のモデル呼び出しが伴い、その 1 分間に開始できる解釈の回数は 12 回より少なくなります。',
              '当方は、サービスの安定のためにこれらの枠と制限を調整することがあります。',
            ],
          },
          {
            type: 'p',
            text:
              '複数アカウント、スクリプトその他の方法で利用枠やレート制限を回避してはなりません。',
          },
        ],
      },
      {
        heading: '有料サブスクリプションと課金',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスは有料のサブスクリプションプランを提供します。より多くの機能や高い利用枠を得るために、任意で購読できます。価格、含まれる機能と利用枠は、購読ページにその時点で表示される内容によります。',
          },
          {
            type: 'ul',
            items: [
              '購読は第三者の決済事業者を通じて行われ、当方はあなたの完全なカード番号や決済パスワードを直接保存しません。',
              'あなたが自ら確認しない限り、当方が購読を開始したり課金したりすることはありません。購読は選択した期間で自動更新され、購読管理ページからいつでも解約できます。解約後も現在の請求期間の満了までは利用できます。',
              '購読料は、適用法に別段の定めがある場合（あなたの地域における撤回権や返金権など）を除き、支払い後の返金はいたしません。',
              '当方は購読価格やプラン内容を変更することがあります。変更は事前に通知し、次の請求期間から効力を生じます。',
              'アカウントを退会しても、有効な購読は自動的に終了しません。以後の課金を避けるため、先に解約してください。',
            ],
          },
          {
            type: 'p',
            text:
              '支払った料金についてご不明な点がある場合は、まず本ページに記載のメールアドレスまでご連絡ください。当方が速やかに確認いたします。',
          },
        ],
      },
      {
        heading: '知的財産権',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスのソフトウェア、インターフェースデザイン、商標、文章（ユーザーコンテンツを除く）などの知的財産権は、当方または正当な権利者に帰属します。',
          },
          {
            type: 'p',
            text:
              '本規約を守ることを条件に、あなたは個人的・非商業的な範囲で本サービスを利用し、自身が記録した夢の内容およびそれに対して生成された解釈を使用できます。',
          },
          {
            type: 'p',
            text:
              '許可なく、本サービスのいかなる部分も複製、改変、配布、販売その他の商業的利用をしてはなりません。',
          },
        ],
      },
      {
        heading: 'サービスの変更・中断・終了',
        blocks: [
          {
            type: 'ul',
            items: [
              '当方はいつでも機能を追加・変更・終了することがあります。',
              '本サービスは、保守、更新、ネットワーク障害、第三者サービスの停止、不可抗力などにより、一時的または長期的に中断されることがあります。',
              'あなたはいつでもアカウント設定から退会を申請できます。退会後は 30 日間のクーリングオフ期間に入り、その間は再ログインでアカウントを復元できます。期間の満了後、当方はプライバシーポリシーに定める方法で関連データを削除または匿名化します。',
              'あなたが本規約に重大に違反した場合、当方は本サービスへのアクセスを制限または終了することがあります。',
            ],
          },
        ],
      },
      {
        heading: '免責事項',
        blocks: [
          {
            type: 'p',
            text:
              '本サービスは「現状有姿」かつ「提供可能な範囲」で提供されます。適用法の許す最大限の範囲で、当方は本サービスの可用性、継続性、適時性、エラーの不存在、有害な要素の不存在について保証しません。',
          },
          {
            type: 'p',
            text:
              'AI 解釈が正確・完全であること、または特定の目的に適合することを保証しません。解釈に基づいてあなたが行った判断とその結果は、あなた自身が負担します。',
          },
          {
            type: 'p',
            text:
              '夢の内容はあなた自身の主観的な記録です。当方はその真実性を保証せず、それに起因する第三者の主張についても責任を負いません。',
          },
        ],
      },
      {
        heading: '責任の制限',
        blocks: [
          {
            type: 'p',
            text:
              '適用法の許す最大限の範囲で、当方は、本サービスの利用または利用不能から生じる間接的、付随的、特別、結果的または懲罰的な損害（データの喪失、名誉の毀損、逸失利益を含みますがこれらに限りません）について責任を負いません。',
          },
          {
            type: 'p',
            text:
              '当方のあなたに対する責任の総額は、過去 12 か月にあなたが本サービスに対して実際に支払った金額を超えないものとします（その期間に何も支払っていない場合は 0 です）。',
          },
          {
            type: 'p',
            text:
              '本条は、当方の故意または重大な過失による人身の損害など、強行法規により排除できない責任を排除または制限するものではありません。',
          },
        ],
      },
      {
        heading: '本規約の変更',
        blocks: [
          {
            type: 'p',
            text:
              '当方は本規約を随時改定することがあります。改定した場合は、本ページのバージョンと「最終更新」日を更新し、重要な変更についてはサイト内通知やメールなど合理的な方法でお知らせします。',
          },
          {
            type: 'p',
            text:
              '変更の発効後も本サービスを利用し続けた場合、改定後の規約に同意したものとみなします。同意しない場合は利用を中止し、退会を申請することができます。',
          },
        ],
      },
      {
        heading: '準拠法と紛争解決',
        blocks: [
          {
            type: 'p',
            text:
              '本規約は、特定の国の法律を唯一の準拠法として指定するものではありません。強行規定に反しない範囲で、本規約の解釈および履行は本サービスの運営者の所在地の法律に依拠しますが、本条はあなたの国や地域の消費者保護法における強行的な適用規定を排除するものではありません。',
          },
          {
            type: 'p',
            text:
              '本規約から生じる紛争は、まず誠実に協議して解決するものとします。協議が調わない場合は、運営者の所在地の管轄を有する司法機関に付託することができます。本条は、あなたが現地の消費者保護機関に苦情を申し立てる権利に影響しません。',
          },
        ],
      },
    ],
  },
}
