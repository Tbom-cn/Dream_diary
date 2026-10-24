/**
 * 记录梦境页面
 *
 * 表单主体已抽取为可复用组件 RecordForm（记录 / 编辑共用），
 * 此处仅作为 tab 页入口，默认「匿名分享到社区」。
 */
import RecordForm from '@/components/RecordForm'

export default function RecordScreen() {
  return <RecordForm />
}
