/**
 * 设备推送 token 相关 API
 */
import { request, API_PREFIX } from './client'

export interface PushTokenRegisterPayload {
  token: string
  platform: 'ios' | 'android'
  device_id?: string | null
  app_version?: string | null
}

export interface PushTokenRegisterResult {
  status: string
}

export const devicesApi = {
  /** 注册（或更新）本设备的 Expo push token */
  registerPushToken: (payload: PushTokenRegisterPayload) =>
    request<PushTokenRegisterResult>(`${API_PREFIX}/devices/push-token`, {
      method: 'POST',
      body: payload,
      auth: true,
    }),

  /** 注销 token（登出时调用） */
  unregisterPushToken: (token: string) =>
    request<void>(`${API_PREFIX}/devices/push-token?token=${encodeURIComponent(token)}`, {
      method: 'DELETE',
      auth: true,
    }),
}
