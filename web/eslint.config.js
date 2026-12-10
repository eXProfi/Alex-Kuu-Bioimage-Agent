/**
 * ESLint flat config for the Studio web client, its end-to-end tests and tooling.
 *
 * `pnpm lint` runs it with --max-warnings 0, so warnings fail the build and CI
 * the same way errors do. typescript-eslint parses through the TypeScript 6
 * compiler API (see .pnpmfile.cjs); type checking stays with `tsc -b` (TypeScript 7).
 */

import js from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import { defineConfig, globalIgnores } from 'eslint/config';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default defineConfig([
  globalIgnores(['dist/', 'coverage/', 'test-results/', 'playwright-report/', 'blob-report/']),
  {
    name: 'bia/typescript',
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2023 },
    rules: {
      // Unused bindings fail; a leading underscore marks an intentionally ignored one.
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_', caughtErrorsIgnorePattern: '^_' },
      ],
    },
  },
  {
    name: 'bia/client',
    files: ['src/**/*.{ts,tsx}'],
    extends: [reactHooks.configs.flat.recommended],
    languageOptions: { globals: globals.browser },
  },
  {
    name: 'bia/node',
    files: ['e2e/**/*.ts', '*.config.{ts,js}', 'scripts/**/*.mjs'],
    languageOptions: { globals: globals.node },
  },
  {
    name: 'bia/scripts',
    files: ['scripts/**/*.mjs', '*.config.js', '.pnpmfile.cjs'],
    extends: [js.configs.recommended],
  },
  {
    name: 'bia/commonjs',
    files: ['.pnpmfile.cjs'],
    languageOptions: { sourceType: 'commonjs', globals: globals.node },
  },
]);
