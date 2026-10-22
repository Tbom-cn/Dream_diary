/// <reference types="vite/client" />

/** 构建指纹（vite.config.ts 的 define 注入），与 dist/version.json 比对用于线上新版本探测 */
declare const __BUILD_ID__: string
