/**
 * 时间显示工具。
 *
 * 后端所有业务时间统一以 naive UTC 存储，JSON 序列化后不带时区后缀
 * （如 "2026-10-08T04:30:00"）。直接交给 `new Date(...)` 会被当作「本地时间」
 * 解析，导致显示偏差（东八区会少 8 小时）。此处统一在缺失时区信息时补 "Z"，
 * 声明为 UTC，再按浏览器本地时区与当前界面语言格式化。
 */
import i18n from '@/i18n'

/** 解析服务端时间：无时区后缀（Z 或 ±hh:mm）时按 UTC 处理 */
export function parseServerTime(iso: string): Date {
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(iso)
  return new Date(hasZone ? iso : `${iso}Z`)
}

/** 按浏览器本地时区、当前界面语言格式化日期时间（解析失败时回退原始字符串） */
export function formatDateTime(iso: string): string {
  const date = parseServerTime(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString(i18n.language, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}
