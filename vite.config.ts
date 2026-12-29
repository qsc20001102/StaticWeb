import vue from '@vitejs/plugin-vue'
import {defineConfig} from 'vite'
export default defineConfig({root:'apps/admin',plugins:[vue()],server:{host:'127.0.0.1',proxy:{'/api':'http://127.0.0.1:8001'}}})
