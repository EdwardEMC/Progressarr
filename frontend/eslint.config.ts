import eslint from '@eslint/js'
import tseslint from 'typescript-eslint'
import vue from 'eslint-plugin-vue'
import prettier from 'eslint-config-prettier/flat'

export default [
  {
    ignores: ['dist', 'node_modules', 'coverage'],
  },

  eslint.configs.recommended,

  // TypeScript configs must come before the Vue configs: typescript-eslint
  // sets its own parser for every file, which would otherwise replace
  // vue-eslint-parser and break parsing of .vue files.
  ...tseslint.configs.recommended,

  ...vue.configs['flat/recommended'],

  {
    files: ['**/*.vue'],
    languageOptions: {
      parserOptions: {
        // Parse <script lang="ts"> blocks with the TypeScript parser.
        parser: tseslint.parser,
        extraFileExtensions: ['.vue'],
        sourceType: 'module',
      },
    },
    rules: {
      // Undefined identifiers are already caught by vue-tsc, and this rule
      // doesn't understand TypeScript types or browser globals.
      'no-undef': 'off',
    },
  },

  {
    files: ['**/*.{ts,vue}'],
    rules: {
      'no-console': 'warn',
    },
  },

  // Must stay last: turns off every formatting rule that conflicts with
  // Prettier, which is responsible for code formatting.
  prettier,
]
