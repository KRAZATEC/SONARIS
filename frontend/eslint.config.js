import ts from "typescript-eslint";
export default [
  { ignores: ["dist/**", "test-results/**", "playwright-report/**"] },
  ...ts.configs.recommended,
];
