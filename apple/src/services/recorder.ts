/**
 * 录音服务：基于 expo-av 封装「梦境语音记录」所需的录音能力。
 * 只负责采集音频文件与时长，语音转文字由 ASR 接口完成（见 api/dreams.ts 的 asrApi）。
 */
import { Audio } from 'expo-av'

/** 单次录音最长时长（秒），与后端 /asr/transcribe 的 duration_sec 上限 300 保持一致 */
export const MAX_RECORDING_SECONDS = 300

/** 当前正在进行的录音实例（模块级单例，同一时刻只允许一段） */
let currentRecording: Audio.Recording | null = null

/** 申请麦克风权限，返回是否已授权 */
export async function requestMicPermission(): Promise<boolean> {
  const { granted } = await Audio.requestPermissionsAsync()
  return granted
}

/**
 * 开始录音。
 * iOS 需要先切换到录音音频模式，否则在静音键开启时录不到声音。
 */
export async function startRecording(): Promise<Audio.Recording> {
  await Audio.setAudioModeAsync({
    allowsRecordingIOS: true,
    playsInSilentModeIOS: true,
  })

  const { recording } = await Audio.Recording.createAsync(
    Audio.RecordingOptionsPresets.HIGH_QUALITY,
  )
  currentRecording = recording
  return recording
}

export interface RecordingResult {
  /** 录音文件本地路径 */
  uri: string
  /** 录音时长（秒，向上取整，至少为 1） */
  durationSec: number
}

/** 停止录音，返回文件路径与时长 */
export async function stopRecording(): Promise<RecordingResult> {
  const recording = currentRecording
  if (!recording) throw new Error('no_active_recording')
  currentRecording = null

  const status = await recording.stopAndUnloadAsync()
  await Audio.setAudioModeAsync({ allowsRecordingIOS: false, playsInSilentModeIOS: true })

  const uri = recording.getURI()
  if (!uri) throw new Error('recording_uri_missing')

  const durationSec = Math.max(1, Math.round((status?.durationMillis ?? 0) / 1000))
  return { uri, durationSec }
}

/** 取消本次录音并丢弃音频文件 */
export async function cancelRecording(): Promise<void> {
  const recording = currentRecording
  currentRecording = null
  if (!recording) return

  try {
    await recording.stopAndUnloadAsync()
  } catch {
    // 已停止 / 未开始：忽略
  }
  await Audio.setAudioModeAsync({ allowsRecordingIOS: false, playsInSilentModeIOS: true })
}

/** 是否正在录音 */
export function isRecording(): boolean {
  return currentRecording !== null
}
