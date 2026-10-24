/** 应用级常量配置 */
import { Platform } from 'react-native'

/** 后端 API 基础地址：iOS 模拟器用 localhost，真机用服务器域名 */
const DEV_API_HOST = Platform.select({
  ios: 'http://192.168.110.20:8000/',
  android: 'http://10.0.2.2:8000',
  default: 'http://192.168.110.20:8000/',
})

/** 生产环境 API 地址：与后端同域，接口路径为 `${域名}/api/v1` */
const PROD_API_HOST = 'https://dream.colorisland.net'

export const API_BASE_URL = __DEV__ ? DEV_API_HOST : PROD_API_HOST
export const API_PREFIX = '/api/v1'

/** 支持的 UI 语言 */
export const SUPPORTED_LANGUAGES = [
  { code: 'en-US', label: 'English' },
  { code: 'zh-CN', label: '中文' },
  { code: 'ja-JP', label: '日本語' },
] as const

/** 情绪预设颜色映射 */
export const EMOTION_COLORS: Record<string, string> = {
  happy: '#FBBF24',
  anxious: '#A78BFA',
  confused: '#818CF8',
  sad: '#60A5FA',
  fearful: '#94A3B8',
  calm: '#34D399',
  excited: '#F472B6',
  angry: '#EF4444',
  surprised: '#FB923C',
  lonely: '#9CA3AF',
  loved: '#EC4899',
  grateful: '#10B981',
  surreal: '#8B5CF6',
  helpless: '#6B7280',
  curious: '#2DD4BF',
  proud: '#F59E0B',
  guilty: '#78716C',
  numb: '#A8A29E',
  ashamed: '#DC2626',
  disgusted: '#84CC16',
  jealous: '#22C55E',
  awe: '#C084FC',
  detached: '#64748B',
  determined: '#F97316',
}

/** 情绪名称本地化映射 */
export const EMOTION_LABELS: Record<string, Record<string, string>> = {
  'zh-CN': {
    happy: '开心', anxious: '焦虑', confused: '困惑', sad: '悲伤',
    fearful: '恐惧', calm: '平静', excited: '兴奋', angry: '愤怒',
    surprised: '惊讶', lonely: '孤独', loved: '被爱', grateful: '感恩',
    surreal: '超现实', helpless: '无助', curious: '好奇', proud: '自豪',
    guilty: '内疚', numb: '麻木', ashamed: '羞愧', disgusted: '厌恶',
    jealous: '嫉妒', awe: '敬畏', detached: '疏离', determined: '坚定',
  },
  'en-US': {
    happy: 'Happy', anxious: 'Anxious', confused: 'Confused', sad: 'Sad',
    fearful: 'Fearful', calm: 'Calm', excited: 'Excited', angry: 'Angry',
    surprised: 'Surprised', lonely: 'Lonely', loved: 'Loved', grateful: 'Grateful',
    surreal: 'Surreal', helpless: 'Helpless', curious: 'Curious', proud: 'Proud',
    guilty: 'Guilty', numb: 'Numb', ashamed: 'Ashamed', disgusted: 'Disgusted',
    jealous: 'Jealous', awe: 'Awe', detached: 'Detached', determined: 'Determined',
  },
  'ja-JP': {
    happy: '嬉しい', anxious: '不安', confused: '混乱', sad: '悲しい',
    fearful: '恐怖', calm: '穏やか', excited: '興奮', angry: '怒り',
    surprised: '驚き', lonely: '孤独', loved: '愛されて', grateful: '感謝',
    surreal: '超現実', helpless: '無力', curious: '好奇心', proud: '誇り',
    guilty: '罪悪感', numb: '無感覚', ashamed: '恥', disgusted: '嫌悪',
    jealous: '嫉妬', awe: '畏敬', detached: '疎外', determined: '決意',
  },
}

/** 解读轨道标签 */
export const LENS_TRACK_LABELS: Record<string, Record<string, string>> = {
  'zh-CN': {
    psychology: '心理学', neuroscience: '神经科学',
    symbolic: '象征命理', metaphysical: '玄学',
  },
  'en-US': {
    psychology: 'Psychology', neuroscience: 'Neuroscience',
    symbolic: 'Symbolic', metaphysical: 'Metaphysical',
  },
  'ja-JP': {
    psychology: '心理学', neuroscience: '神経科学',
    symbolic: '象徴・運命', metaphysical: '形而上学',
  },
}