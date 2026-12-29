import ts from "typescript-eslint"
import vue from "eslint-plugin-vue"
export default [{ignores:["**/dist/**","**/generated.ts"]},...ts.configs.recommended,...vue.configs["flat/essential"],{files:["**/*.vue"],languageOptions:{parserOptions:{parser:ts.parser}}},{rules:{"@typescript-eslint/no-explicit-any":"warn","vue/multi-word-component-names":"off","@typescript-eslint/no-unused-vars":["error",{argsIgnorePattern:"^_"}]}}]
