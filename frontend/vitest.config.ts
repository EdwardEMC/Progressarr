import { defineConfig, mergeConfig } from 'vitest/config'

import viteConfig from './vite.config.ts'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      include: ['tests/**/*.spec.ts'],
      setupFiles: ['./tests/setup.ts'],
      restoreMocks: true,
      unstubGlobals: true,

      coverage: {
        provider: 'v8',
        include: ['src/**/*.{ts,vue}'],
        // Entry point and type-only modules have nothing to execute.
        exclude: ['src/main.ts', 'src/interfaces/**', 'src/types/**'],
        reporter: ['text', 'html'],
        // CI fails if coverage drops below these.
        thresholds: {
          statements: 85,
          branches: 80,
          functions: 85,
          lines: 85,
        },
      },
    },
  }),
)
