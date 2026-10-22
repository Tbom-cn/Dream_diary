/**
 * 公开介绍页（/how-it-works）的正文数据：讲清「记录越久，越懂你」背后的语义记忆机制。
 *
 * 内容与后端实现保持一致（见 backend/app/services/rag.py）：
 * 每条梦境正文生成向量写入 dream_embeddings，解读时只在该用户自己的历史梦境中检索，
 * 按「语义相似度 × 新近度」混合重排取前若干条注入解读上下文。
 *
 * 同一份 FAQ 文案同时用于页面可见内容与 FAQPage 结构化数据（页面组件负责渲染与写入）。
 */

/** 正文块：普通段落或无序列表 */
export type ContentBlock =
  | { type: 'p'; text: string }
  | { type: 'ul'; items: string[] }

/** 一个带标题的章节 */
export interface ContentSection {
  heading: string
  blocks: ContentBlock[]
}

/** FAQ 条目（可见文案与结构化数据同源） */
export interface FaqItem {
  question: string
  answer: string
}

/** 某一语言下的完整页面内容 */
export interface HowItWorksDoc {
  title: string
  /** 最后更新日期，展示用（YYYY-MM-DD） */
  updatedAt: string
  intro: string
  sections: ContentSection[]
  faqTitle: string
  faq: FaqItem[]
  ctaTitle: string
  ctaText: string
  ctaButton: string
}

/** 与 i18n 的语言代码保持一致 */
export type ContentLanguage = 'en-US' | 'zh-CN' | 'ja-JP'

export const HOW_IT_WORKS: Record<ContentLanguage, HowItWorksDoc> = {
  'en-US': {
    title: 'How the semantic memory works',
    updatedAt: '2026-10-17',
    intro:
      'Most dream apps interpret one dream at a time. Dream Diary is built the other way around: every dream you record becomes part of a personal semantic memory, and each new reading starts by looking back at what you have already written. The longer you keep the diary, the more connections it can draw. This page explains what actually happens, step by step.',
    sections: [
      {
        heading: 'Why a single dream is not enough',
        blocks: [
          {
            type: 'p',
            text: 'A dream read in isolation can only be interpreted from general symbolism — the same waterfall, the same exam hall, the same lost train for everyone. That is why one-off interpretations often feel plausible but generic.',
          },
          {
            type: 'p',
            text: 'Your own recurring images are the interesting part. A bridge that keeps appearing after arguments, a house that changes shape across years, an exam dream that returns every time a deadline approaches. Those patterns only exist in the relationship between your entries — which is exactly what semantic memory is for.',
          },
        ],
      },
      {
        heading: 'Every dream becomes a vector',
        blocks: [
          {
            type: 'p',
            text: 'When you save a dream, Dream Diary runs a background task that converts it into an embedding — a numeric vector that represents the meaning of the text, not just its keywords. Two dreams that talk about the same feeling with completely different words end up close to each other in that vector space.',
          },
          {
            type: 'ul',
            items: [
              'The vector is generated from your dream text: title, description and any fragments you recorded.',
              'It is stored next to the dream, so re-generating a reading does not require you to re-enter anything.',
              'Saving is never blocked by this step — embedding happens in the background after your entry is safe.',
            ],
          },
        ],
      },
      {
        heading: 'Retrieval stays inside your own journal',
        blocks: [
          {
            type: 'p',
            text: 'When a new interpretation is generated, the new dream is turned into a query vector and compared against your previous entries — and nothing else. The search is scoped to your account: other users\u2019 dreams are never used as context, and the community feed is a separate feature that plays no part in your readings.',
          },
          {
            type: 'p',
            text: 'A small number of the closest matching entries are then injected into the interpretation prompt, each one labelled with the source dream it came from. That label is deliberate: it lets the reading point back to a specific entry instead of inventing a vague "you often dream about..." claim.',
          },
        ],
      },
      {
        heading: 'Ranking: meaning first, then recency',
        blocks: [
          {
            type: 'p',
            text: 'Matching purely on similarity tends to resurface the same old entries forever. So Dream Diary blends two signals into a single score:',
          },
          {
            type: 'ul',
            items: [
              'Semantic similarity — how close the meaning of a past dream is to the one you just recorded.',
              'Recency — how recent that past dream is, so your current life phase keeps influencing the reading.',
            ],
          },
          {
            type: 'p',
            text: 'Similarity carries the larger weight; recency breaks ties and keeps the reading anchored in the present. The result is a short context window of the most relevant entries, which the interpreter then reads alongside your new dream.',
          },
        ],
      },
      {
        heading: 'Why it gets better the longer you record',
        blocks: [
          {
            type: 'p',
            text: 'The mechanism is the same on day one and day three hundred — what changes is the material it can search. With five entries there is little to connect. With fifty, a reading can notice that this week\u2019s anxiety dream echoes something from two months ago, and it can say so with a source.',
          },
          {
            type: 'p',
            text: 'That is the whole product idea: not a smarter oracle, but a memory that grows with you. Missing mornings cost you nothing permanent — the connection is still there to be found when you write the next entry.',
          },
        ],
      },
      {
        heading: 'Your data, your control',
        blocks: [
          {
            type: 'p',
            text: 'Semantic memory only works if you trust it with real dreams, so the storage model is deliberately boring: your entries and their vectors stay attached to your account, and you can export or delete everything from the dashboard at any time.',
          },
          {
            type: 'ul',
            items: [
              'Export your data as JSON whenever you want a copy.',
              'Delete your account and your community posts are removed and share links stop working immediately.',
              'Snippets taken from past dreams are drawn from a privacy-filtered summary, and personal details are kept out of shared cards.',
            ],
          },
        ],
      },
      {
        heading: 'What this is, and what it is not',
        blocks: [
          {
            type: 'p',
            text: 'Semantic memory makes interpretations more personal and better grounded. It does not make them factual. A reading is a reflection aid for self-exploration, not medical, psychological, legal or financial advice, and it makes no prediction about your future.',
          },
          {
            type: 'p',
            text: 'If the embedding service is ever unavailable, the reading still generates — it simply falls back to a lighter context built from your recent entries, and returns to full semantic memory once the service is back.',
          },
        ],
      },
    ],
    faqTitle: 'Frequently asked questions',
    faq: [
      {
        question: 'Are other people\u2019s dreams used in my interpretation?',
        answer:
          'No. Retrieval is scoped to your own account, so the context used in a reading comes only from dreams you recorded. The community feed is a separate, opt-in feature and is never used as interpretation context.',
      },
      {
        question: 'How many dreams do I need before it becomes useful?',
        answer:
          'There is no threshold you have to reach — each entry helps a little. The effect is subtle with a handful of dreams and becomes clearly noticeable once you have a few dozen, because that is when recurring images and themes start to have something to match against.',
      },
      {
        question: 'Do you use my dreams to train AI models?',
        answer:
          'No. Your dreams are used to generate an interpretation for you. The vectors are stored with your own entries so that future readings can retrieve them; they are not pooled into a public or shared dataset.',
      },
      {
        question: 'What happens if I delete a dream or my account?',
        answer:
          'Deleted dreams are excluded from retrieval immediately, so they stop influencing new readings. Deleting your account removes your community posts and disables share links right away, and your data is permanently erased after a short support window.',
      },
      {
        question: 'Is an interpretation a diagnosis or a prediction?',
        answer:
          'Neither. Read it as a structured second perspective on what you wrote. It is for self-exploration and entertainment, and it is not medical, psychological, legal or financial advice.',
      },
    ],
    ctaTitle: 'Start building the memory',
    ctaText:
      'Every entry you add makes the next reading a little more yours. Start with tonight\u2019s dream.',
    ctaButton: 'Get Started Free',
  },
  'zh-CN': {
    title: '语义记忆是怎么工作的',
    updatedAt: '2026-10-17',
    intro:
      '大多数解梦工具一次只解读一个梦。Dream Diary 反过来做：你记录的每一条梦境都会进入一份属于你自己的语义记忆，而每一次新的解读，都从回看你写过的东西开始。记得越久，它能串起的关联就越多。下面逐步说明它实际是怎么运作的。',
    sections: [
      {
        heading: '为什么单个梦境不够用',
        blocks: [
          {
            type: 'p',
            text: '孤立地看一个梦，只能套用通用的象征体系——同样的瀑布、同样的考场、同样的错过的列车，对每个人都一样。这就是一次性解梦经常「听起来有理却很泛」的原因。',
          },
          {
            type: 'p',
            text: '真正有意思的是你自己的重复意象：争吵之后反复出现的桥、多年间不断变形的房子、每次临近截止就回来的考试梦。这些规律只存在于你的记录之间——而这正是语义记忆要解决的问题。',
          },
        ],
      },
      {
        heading: '每条梦境都会变成向量',
        blocks: [
          {
            type: 'p',
            text: '当你保存一条梦境，系统会在后台把它转换成向量（embedding）：一个表示文字含义、而不只是关键词的数值序列。两个用完全不同措辞讲述同一种感受的梦，会在这个向量空间中彼此靠得很近。',
          },
          {
            type: 'ul',
            items: [
              '向量由你的梦境文本生成：标题、描述以及你记录的片段。',
              '向量与梦境一同保存，所以重新生成解读不需要你重新输入任何内容。',
              '保存流程不会被这一步阻塞——你的记录先安全落库，向量在后台生成。',
            ],
          },
        ],
      },
      {
        heading: '检索范围只在你自己的日记里',
        blocks: [
          {
            type: 'p',
            text: '生成新的解读时，这条新梦境会转成查询向量，只和你的历史记录做比较，不涉及其他内容。检索严格限定在你的账户内：他人的梦境永远不会作为上下文，社区信息流是另一项独立功能，不参与你的解读。',
          },
          {
            type: 'p',
            text: '最接近的若干条记录会被注入解读上下文，并且每条都标注来源梦境。这个标注是刻意的：让解读能指向某一条具体记录，而不是含糊地说一句「你经常梦到……」。',
          },
        ],
      },
      {
        heading: '排序：先看含义，再看新旧',
        blocks: [
          {
            type: 'p',
            text: '只按相似度匹配，会永远反复翻出同样的老记录。所以 Dream Diary 把两个信号合成一个分数：',
          },
          {
            type: 'ul',
            items: [
              '语义相似度——历史梦境的含义与你刚记录的这一条有多接近。',
              '新近度——这条历史记录有多近，让你当前所处的阶段持续影响解读。',
            ],
          },
          {
            type: 'p',
            text: '相似度占更大权重，新近度用于打破平局、让解读贴近现在。最终得到的是一个由最相关记录组成的短上下文窗口，解读时与你的新梦境一起阅读。',
          },
        ],
      },
      {
        heading: '为什么记录越久越懂你',
        blocks: [
          {
            type: 'p',
            text: '机制在第一天和第三百天完全一样，不同的是它能检索到的素材。只有五条记录时，几乎无从关联；积累到几十条，解读就能发现这周的焦虑梦与两个月前的某个梦境彼此呼应，并且能说出出处。',
          },
          {
            type: 'p',
            text: '这就是整个产品设想：不是更聪明的卜算，而是一份随你成长、也跟着长大的记忆。漏掉几个早晨不会造成永久损失——下次写下时，那层关联依然会被找出来。',
          },
        ],
      },
      {
        heading: '你的数据，你的掌控',
        blocks: [
          {
            type: 'p',
            text: '语义记忆只有在你愿意写下真实梦境时才成立，所以存储方式刻意做得很朴素：你的记录与向量只挂在你的账户下，随时可以在控制台导出或删除全部数据。',
          },
          {
            type: 'ul',
            items: [
              '想留副本时，可以随时把数据导出为 JSON。',
              '删除账户后，社区内容会立即下架，分享链接同时失效。',
              '取自历史梦境的片段来自经过隐私处理的摘要，且个人信息不会被放进分享卡片。',
            ],
          },
        ],
      },
      {
        heading: '它是什么，不是什么',
        blocks: [
          {
            type: 'p',
            text: '语义记忆让解读更贴近你、更有出处，但不会让它变成事实。解读是自我探索的参照，不是医疗、心理、法律或财务建议，也不对未来作任何预测。',
          },
          {
            type: 'p',
            text: '如果嵌入服务临时不可用，解读依然会正常生成——只是临时回退为由近期记录组成的较轻上下文，服务恢复后即回到完整的语义记忆。',
          },
        ],
      },
    ],
    faqTitle: '常见问题',
    faq: [
      {
        question: '我的解读会用到别人的梦境吗？',
        answer:
          '不会。检索严格限定在你自己的账户内，解读所用的上下文只来自你记录过的梦境。社区信息流是独立的可选功能，从不作为解读依据。',
      },
      {
        question: '要记录多少条才有用？',
        answer:
          '没有必须先达到的门槛，每条记录都在起作用。只有几条时效果不明显；积累到几十条后就能明显感觉到——这时重复出现的意象与主题才开始有东西可以匹配。',
      },
      {
        question: '我的梦境会被用来训练 AI 模型吗？',
        answer:
          '不会。你的梦境只用于为你生成解读；向量与你的记录一同存储，供后续解读检索使用，不会被汇入公共或共享的数据集。',
      },
      {
        question: '删除梦境或账户之后会怎样？',
        answer:
          '删除的梦境会立即被排除在检索之外，不再影响新的解读。删除账户会同步移除你的社区内容并使分享链接立即失效，数据在短暂的支持保留期后被永久清除。',
      },
      {
        question: '解读是诊断或预言吗？',
        answer:
          '都不是。请把它当作对你所写内容的一个结构化视角。它用于自我探索与娱乐，不构成医疗、心理、法律或财务建议。',
      },
    ],
    ctaTitle: '开始积累这份记忆',
    ctaText: '你写下的每一条，都会让下一次解读更像是在讲你自己。就从今晚的梦开始。',
    ctaButton: '免费开始',
  },
  'ja-JP': {
    title: '意味的記憶の仕組み',
    updatedAt: '2026-10-17',
    intro:
      '多くの夢アプリは1つの夢を単体で解釈します。Dream Diary は逆の設計です。記録した夢はすべてあなた個人の意味的記憶の一部になり、新しい解釈はまず過去に書いた内容を振り返ることから始まります。記録が長いほど、つなげられる関連も増えていきます。ここでは実際の流れを順に説明します。',
    sections: [
      {
        heading: '1つの夢だけでは足りない理由',
        blocks: [
          {
            type: 'p',
            text: '夢を単体で読むと、一般的な象徴の当てはめしかできません。同じ滝、同じ試験会場、同じ乗り遅れた電車——誰にとっても同じ解釈になります。単発の解釈が「もっともらしいのに一般的」に感じられるのはそのためです。',
          },
          {
            type: 'p',
            text: '面白いのはあなた自身の繰り返すイメージです。言い争いのあとに現れる橋、年ごとに形を変える家、締め切りが近づくたびに戻ってくる試験の夢。こうしたパターンは記録同士の関係の中にしか存在せず、まさにそのために意味的記憶があります。',
          },
        ],
      },
      {
        heading: 'すべての夢がベクトルになる',
        blocks: [
          {
            type: 'p',
            text: '夢を保存すると、バックグラウンド処理がそれを埋め込み（embedding）に変換します。これはキーワードではなく文章の意味を表す数値の並びです。まったく違う言葉で同じ感覚を語る2つの夢は、このベクトル空間では近くに並びます。',
          },
          {
            type: 'ul',
            items: [
              'ベクトルは夢のテキスト（タイトル・本文・記録した断片）から生成されます。',
              'ベクトルは夢と一緒に保存されるため、解釈を再生成しても入力し直す必要はありません。',
              '保存はこの処理で止まりません。記録が先に安全に保存され、ベクトルは後から生成されます。',
            ],
          },
        ],
      },
      {
        heading: '検索対象は自分の日記の中だけ',
        blocks: [
          {
            type: 'p',
            text: '新しい解釈を生成するとき、その夢はクエリベクトルに変換され、あなたの過去の記録とのみ比較されます。検索はアカウント単位に限定され、他の利用者の夢が文脈として使われることはありません。コミュニティ機能は独立しており、解釈には関与しません。',
          },
          {
            type: 'p',
            text: 'もっとも近い記録がいくつか解釈の文脈に渡され、それぞれに出典の夢が付きます。この出典表示は意図的なもので、解釈が「よく夢に見ますね」と曖昧に言うのではなく、特定の記録を指せるようにしています。',
          },
        ],
      },
      {
        heading: '並べ替え：意味を優先し、新しさで整える',
        blocks: [
          {
            type: 'p',
            text: '類似度だけで照合すると、同じ古い記録が延々と浮上します。そこで Dream Diary は2つの信号を1つのスコアに統合します。',
          },
          {
            type: 'ul',
            items: [
              '意味的類似度——過去の夢の意味が、いま記録した夢にどれだけ近いか。',
              '新しさ——その過去の夢がどれだけ最近か。現在の生活段階を解釈に反映させます。',
            ],
          },
          {
            type: 'p',
            text: '類似度の比重が大きく、新しさが同点を崩して解釈を現在に引き寄せます。結果として、最も関連する記録だけの短い文脈が作られ、新しい夢と一緒に読まれます。',
          },
        ],
      },
      {
        heading: '記録が長いほど理解が深まる理由',
        blocks: [
          {
            type: 'p',
            text: '仕組みは初日も300日目も同じです。変わるのは検索できる材料の量です。記録が5件ではほとんどつながりませんが、数十件になると、今週の不安な夢が2か月前の記憶と呼応していることを、出典付きで指摘できるようになります。',
          },
          {
            type: 'p',
            text: 'これが製品の考え方です。より賢い占いではなく、あなたと一緒に育つ記憶です。数日記録できなくても失われるものはありません。次に書いたとき、そのつながりはちゃんと見つかります。',
          },
        ],
      },
      {
        heading: 'あなたのデータはあなたのもの',
        blocks: [
          {
            type: 'p',
            text: '意味的記憶は、本物の夢を預けられてこそ機能します。そのため保存の仕組みはあえて地味にしています。記録とベクトルはあなたのアカウントに紐づき、ダッシュボードからいつでもすべてを書き出し・削除できます。',
          },
          {
            type: 'ul',
            items: [
              '必要なときはいつでもデータを JSON で書き出せます。',
              'アカウントを削除するとコミュニティ投稿は即座に削除され、共有リンクも無効になります。',
              '過去の夢から引用する断片はプライバシー処理済みの要約から取得され、個人情報は共有カードに含まれません。',
            ],
          },
        ],
      },
      {
        heading: 'できること、できないこと',
        blocks: [
          {
            type: 'p',
            text: '意味的記憶は解釈をより個人的で根拠のあるものにしますが、事実にするわけではありません。解釈は自己探索のための視点であり、医療・心理・法律・金融の助言ではなく、将来を予測するものでもありません。',
          },
          {
            type: 'p',
            text: '埋め込みサービスが一時的に利用できない場合でも解釈は生成されます。そのときは直近の記録による軽い文脈に一時的に切り替わり、復旧すると通常の意味的記憶に戻ります。',
          },
        ],
      },
    ],
    faqTitle: 'よくある質問',
    faq: [
      {
        question: '自分の解釈に他の人の夢が使われますか？',
        answer:
          'いいえ。検索はあなた自身のアカウントに限定されており、解釈に使われる文脈はあなたが記録した夢だけです。コミュニティは任意の独立機能で、解釈の材料にはなりません。',
      },
      {
        question: 'どれくらい記録すると役に立ちますか？',
        answer:
          '必ず到達すべき件数はありません。1件ごとに少しずつ効いてきます。数件では効果は控えめですが、数十件になるとはっきり感じられます。繰り返すイメージやテーマを照合できる材料が揃うためです。',
      },
      {
        question: '夢は AI モデルの学習に使われますか？',
        answer:
          'いいえ。あなたの夢は、あなたへの解釈を生成するためにのみ使われます。ベクトルは今後の解釈で参照できるよう記録と一緒に保存され、公開・共有データセットにまとめられることはありません。',
      },
      {
        question: '夢やアカウントを削除したらどうなりますか？',
        answer:
          '削除した夢は即座に検索対象から外れ、新しい解釈に影響しなくなります。アカウント削除ではコミュニティ投稿が削除され共有リンクも即時に無効となり、短期のサポート保留期間の後にデータは完全に消去されます。',
      },
      {
        question: '解釈は診断や予言ですか？',
        answer:
          'どちらでもありません。書いた内容に対する構造化された別の視点として読んでください。自己探索と娯楽のためのもので、医療・心理・法律・金融の助言ではありません。',
      },
    ],
    ctaTitle: '記憶を積み上げ始めよう',
    ctaText: '1件書くたびに、次の解釈は少しずつあなた自身のものになります。今夜の夢から始めてみましょう。',
    ctaButton: '無料で始める',
  },
}
