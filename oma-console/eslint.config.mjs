import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Ask with `confirmAction`, which draws the Console's own dialog, not with the browser's confirm, alert or prompt.
  { rules: { "no-alert": "error" } },
  // Choose from a list with the design system's `Select`, not with the browser's own.
  { files: ["**/*.tsx"], rules: { "react/forbid-elements": ["error", { forbid: [{ element: "select", message: "use Select from @/components/design-system" }] }] } },
  // And pick a day or a time with its `DateField`.
  { files: ["**/*.tsx"], rules: { "no-restricted-syntax": ["error", {
    selector: "JSXOpeningElement[name.name='input'] > JSXAttribute[name.name='type'][value.value=/^(date|time|datetime-local|month|week)$/]",
    message: "Use DateField from @/components/design-system, not the browser's own picker.",
  }] } },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    "runtime/**",
    "lib/db/generated/**",
  ]),
]);

export default eslintConfig;
