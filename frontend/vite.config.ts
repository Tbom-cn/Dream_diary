import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath, URL } from 'node:url'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

// https://vite.dev/config/

/** 构建指纹：每次构建生成一次，同时注入客户端与 dist/version.json，用于线上新版本探测 */
const BUILD_ID = new Date().toISOString()

/** 构建结束后把 BUILD_ID 写入 dist/version.json（已打开的页面据此发现服务器发布了新版本） */
function versionFile(): Plugin {
  return {
    name: 'write-version-json',
    closeBundle() {
      const outDir = fileURLToPath(new URL('./dist', import.meta.url))
      mkdirSync(outDir, { recursive: true })
      writeFileSync(join(outDir, 'version.json'), JSON.stringify({ buildId: BUILD_ID }))
    },
  }
}

export default defineConfig({
  plugins: [react(), versionFile()],
  define: {
    __BUILD_ID__: JSON.stringify(BUILD_ID),
  },
  resolve: {
    alias: {
      // @ 路径别名指向 src
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    proxy: {
      // 后端 FastAPI 默认运行在 8000 端口
      '/api': 'http://localhost:8000',
      // 邮箱验证落地页挂在根路径 /verify-email（不在 /api/v1 下），dev 需单独代理（对齐 backend/app/main.py）
      '/verify-email': 'http://localhost:8000',
    },
  },
})
