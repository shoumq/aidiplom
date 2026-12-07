export default defineNuxtConfig({
  compatibilityDate: '2025-05-15',
  devtools: { enabled: false },
  modules: ['@nuxt/icon'],
  css: ['~/assets/css/main.css', '~/assets/css/dialogs.css', '~/assets/css/legal.css'],
  icon: {
    mode: 'svg',
    localApiEndpoint: '/_nuxt_icon', // The reverse proxy sends /api/ to FastAPI.
    clientBundle: { scan: { globInclude: ['**/*.vue'] } },
    serverBundle: { collections: ['lucide'] }
  },
  runtimeConfig: { apiUpstream: 'http://127.0.0.1:8000', public: {
    apiBase: process.env.NUXT_PUBLIC_API_BASE || '/api',
    operatorName: process.env.NUXT_PUBLIC_OPERATOR_NAME || '[Укажите ФИО ИП/самозанятого или название организации]',
    operatorEmail: process.env.NUXT_PUBLIC_OPERATOR_EMAIL || '[Укажите email оператора]',
    operatorAddress: process.env.NUXT_PUBLIC_OPERATOR_ADDRESS || '[Укажите адрес оператора]'
  } },
  app: { head: { htmlAttrs: { lang: 'ru' }, viewport: 'width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content', title: 'Авторская — Writer Agent', meta: [{ name: 'description', content: 'Редакторская среда для учебных и авторских работ' }], link: [{ rel: 'icon', type: 'image/png', href: '/avtorskaya-mark.png' }] } }
})
