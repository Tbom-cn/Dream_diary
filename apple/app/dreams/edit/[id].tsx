/**
 * 编辑梦境页面
 *
 * 复用记录表单组件（编辑模式），进入时拉取原梦境预填，提交走 PATCH。
 */
import { Stack, useLocalSearchParams } from 'expo-router'
import { useTranslation } from 'react-i18next'
import RecordForm from '@/components/RecordForm'

export default function EditDreamScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const { t } = useTranslation()

  return (
    <>
      <Stack.Screen
        options={{
          headerShown: true,
          title: t('dream.editTitle', '编辑梦境'),
          headerStyle: { backgroundColor: '#1a1a2e' },
          headerTintColor: '#e0e0ff',
        }}
      />
      <RecordForm editId={id} />
    </>
  )
}
