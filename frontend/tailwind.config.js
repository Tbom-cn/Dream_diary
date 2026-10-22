/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // 主色阶：引用 CSS 变量，由 [data-theme] 控制暖金 / 冷紫切换
        // rgb(var(--color-primary-N) / <alpha-value>) 格式支持 Tailwind 透明度修饰符如 bg-primary-500/50
        primary: {
          DEFAULT: 'rgb(var(--color-primary-500) / <alpha-value>)',
          50: 'rgb(var(--color-primary-50) / <alpha-value>)',
          100: 'rgb(var(--color-primary-100) / <alpha-value>)',
          200: 'rgb(var(--color-primary-200) / <alpha-value>)',
          300: 'rgb(var(--color-primary-300) / <alpha-value>)',
          400: 'rgb(var(--color-primary-400) / <alpha-value>)',
          500: 'rgb(var(--color-primary-500) / <alpha-value>)',
          600: 'rgb(var(--color-primary-600) / <alpha-value>)',
          700: 'rgb(var(--color-primary-700) / <alpha-value>)',
          800: 'rgb(var(--color-primary-800) / <alpha-value>)',
          900: 'rgb(var(--color-primary-900) / <alpha-value>)',
        },
        // 暖橙点缀：两个主题下保持一致
        secondary: {
          DEFAULT: 'rgb(var(--color-secondary-400) / <alpha-value>)',
          50: 'rgb(var(--color-secondary-50) / <alpha-value>)',
          100: 'rgb(var(--color-secondary-100) / <alpha-value>)',
          200: 'rgb(var(--color-secondary-200) / <alpha-value>)',
          300: 'rgb(var(--color-secondary-300) / <alpha-value>)',
          400: 'rgb(var(--color-secondary-400) / <alpha-value>)',
          500: 'rgb(var(--color-secondary-500) / <alpha-value>)',
          600: 'rgb(var(--color-secondary-600) / <alpha-value>)',
          700: 'rgb(var(--color-secondary-700) / <alpha-value>)',
        },
        // 文本色
        ink: {
          DEFAULT: '#333333',
          light: '#666666',
        },
        // 背景色：同样引用 CSS 变量，随主题切换
        surface: {
          DEFAULT: '#ffffff',
          light: 'rgb(var(--color-surface-light) / <alpha-value>)',
          dark: 'rgb(var(--color-surface-dark) / <alpha-value>)',
        },
        // 状态色
        success: {
          DEFAULT: '#4caf50',
          dark: '#388e3c',
          light: '#c8e6c9',
        },
        warning: {
          DEFAULT: '#ff9800',
          dark: '#f57c00',
          light: '#ffe0b2',
        },
        error: {
          DEFAULT: '#f44336',
          dark: '#d32f2f',
          light: '#ffcdd2',
        },
      },
      borderRadius: {
        DEFAULT: '8px',
      },
      boxShadow: {
        soft: '0 4px 6px rgba(0, 0, 0, 0.1)',
        'soft-lg': '0 8px 20px rgba(0, 0, 0, 0.15)',
      },
    },
  },
  plugins: [],
}