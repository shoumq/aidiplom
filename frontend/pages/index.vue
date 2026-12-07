<script setup lang="ts">
import MarkdownIt from 'markdown-it'
import type { Chat, ChatSummary, Order, Settings, User } from '~/types'

const writer = useWriterApi()
const md = new MarkdownIt({ html: false, linkify: true, breaks: true })
const chats = ref<ChatSummary[]>([])
const current = ref<Chat | null>(null)
const meta = ref<any>(null)
const prompt = ref('')
const busy = ref('')
const downloading = ref(false)
const error = ref('')
const mobilePanel = ref<'chats' | 'editor' | 'settings'>('editor')
const shell = ref<HTMLElement | null>(null)
const historyTrigger = ref<HTMLButtonElement | null>(null)
const settingsTrigger = ref<HTMLButtonElement | null>(null)
const historyClose = ref<HTMLButtonElement | null>(null)
const settingsClose = ref<HTMLButtonElement | null>(null)
const composerInput = ref<HTMLTextAreaElement | null>(null)
const manuscript = ref<HTMLElement | null>(null)
const historyDrawer = ref(false)
const settingsDrawer = ref(false)
const sessionLoading = ref(true)
const quoting = computed(() => busy.value === 'Рассчитываю стоимость')
const revision = ref({ index: 0, instruction: '' })
const linksText = ref('')
const user = ref<User | null>(null)
const authMode = ref<'login' | 'register'>('login')
const authForm = reactive({ email: '', password: '', privacyAccepted: false, offerAccepted: false, referralCode: '' })
const authDialog = ref<HTMLDialogElement | null>(null)
const guideDialog = ref<HTMLDialogElement | null>(null)
const checkoutDialog = ref<HTMLDialogElement | null>(null)
const authError = ref('')
const offerAccepted = ref(false)
const applyCredit = ref(true)
const sectionIndex = ref<number | undefined>()
const route = useRoute()
const authBusy = ref(false)
const checkout = ref<{ order: Order; prompt: string; settings: Settings; appliedCredit?: number } | null>(null)
const checkoutPaid = computed(() => !!checkout.value && ['paid', 'generating', 'completed'].includes(checkout.value.order.status))
const initialSettings: Settings = { model: 'claude-sonnet-5.5', work_type: 'Эссе', language: 'русский', words: 800, total_words: 8000, style: '', style_sample: '', extra: '', rewrite_level: 90, use_search: true, links: [], plan_mode: 'auto', given_plan: '', user_data: '', live_style_enabled: true, live_style: '' }
const settings = reactive<Settings>({ ...initialSettings })
const isLong = computed(() => ['Курсовая работа', 'Дипломная работа'].includes(settings.work_type))
const writtenCount = computed(() => Object.keys(current.value?.lw?.written || {}).length)
const writable = computed(() => current.value?.lw?.plan?.filter(x => x.words > 0).length || 0)
const visibleHistory = computed(() => (current.value?.history ?? []).filter(message => message.role !== 'assistant' || /[\p{L}\p{N}]/u.test(message.content)))
const lastAssistant = computed(() => [...visibleHistory.value].reverse().find(x => x.role === 'assistant'))
const editMode = computed(() => !!lastAssistant.value && current.value?.work_type === settings.work_type
  && (!!current.value?.lw.plan || !isLong.value) && (current.value?.free_edits_remaining ?? 0) > 0)
const editSection = computed(() => {
  const written = current.value?.lw.written ?? {}
  return [current.value?.lw.final ? revision.value.index : sectionIndex.value, ...Object.keys(written).map(Number)]
    .find(index => index !== undefined && written[index])
})
const creditToApply = computed(() => checkout.value?.appliedCredit ?? (applyCredit.value ? Math.min(user.value?.balance_rub ?? 0, checkout.value?.order.amount_rub ?? 0) : 0))
const remainingPrice = computed(() => (checkout.value?.order.amount_rub ?? 0) - creditToApply.value)
const referralLink = computed(() => {
  if (!user.value || !import.meta.client) return ''
  const url = new URL('/', window.location.origin)
  url.searchParams.set('ref', user.value.referral_code)
  return url.href
})
const selectedSectionText = computed(() => sectionIndex.value === undefined ? '' : current.value?.lw?.written?.[sectionIndex.value]?.[0] ?? '')
const activeConversation = computed(() => !!current.value?.history.length || (!!selectedSectionText.value && !current.value?.lw.final))
watch(() => current.value?.id, () => { sectionIndex.value = undefined })
const selectedWords = computed({
  get: () => isLong.value ? settings.total_words : settings.words,
  set: (value: number) => { if (isLong.value) settings.total_words = value; else settings.words = value }
})
const selectedPages = computed({
  get: () => Math.max(1, Math.ceil(selectedWords.value / 350)),
  set: (value: number) => { selectedWords.value = Math.max(1, Number(value) || 1) * 350 }
})

function closePanel() { mobilePanel.value = 'editor' }

function keepFocusInPanel(event: KeyboardEvent) {
  if (mobilePanel.value === 'editor') return
  const closeButton = mobilePanel.value === 'chats' ? historyClose.value : settingsClose.value
  const controls = Array.from(closeButton?.closest('aside')?.querySelectorAll<HTMLElement>(
    'a[href], button, input, select, textarea, summary'
  ) ?? []).filter(control => !control.matches(':disabled') && control.getClientRects().length)
  if (controls.length === 0) return
  const edge = event.shiftKey ? controls[0] : controls[controls.length - 1]
  if (document.activeElement !== edge) return
  event.preventDefault()
  const next = event.shiftKey ? controls[controls.length - 1] : controls[0]
  next?.focus()
}

function updateViewport() {
  historyDrawer.value = window.matchMedia('(max-width: 760px)').matches
  settingsDrawer.value = window.matchMedia('(max-width: 1180px)').matches
  if ((mobilePanel.value === 'chats' && !historyDrawer.value)
    || (mobilePanel.value === 'settings' && !settingsDrawer.value)) closePanel()

  // Safari may resize only the visual viewport when the keyboard opens.
  const viewport = window.visualViewport
  if (viewport?.scale === 1) shell.value?.style.setProperty('--workspace-height', `${viewport.height}px`)
  else shell.value?.style.removeProperty('--workspace-height')
  resizeComposer()
  if (historyDrawer.value && document.activeElement === composerInput.value) {
    composerInput.value?.form?.scrollIntoView({ block: 'nearest' })
  }
}

function resizeComposer() {
  const input = composerInput.value
  if (!input) return
  input.style.height = 'auto'
  input.style.height = `${input.scrollHeight}px`
}

watch(mobilePanel, (panel, previous) => {
  if (panel === 'chats') historyClose.value?.focus()
  else if (panel === 'settings') settingsClose.value?.focus()
  else if (previous === 'chats' && historyDrawer.value) historyTrigger.value?.focus()
  else if (previous === 'settings' && settingsDrawer.value) settingsTrigger.value?.focus()
}, { flush: 'post' })

watch([prompt, activeConversation], resizeComposer, { flush: 'post' })
watch([() => current.value?.id, () => current.value?.history.length, lastAssistant, selectedSectionText], () => {
  if (manuscript.value && activeConversation.value) manuscript.value.scrollTop = manuscript.value.scrollHeight
}, { flush: 'post' })

watch(() => !!checkout.value, (open) => {
  if (open && !checkoutDialog.value?.open) checkoutDialog.value?.showModal()
  else if (!open) checkoutDialog.value?.close()
}, { flush: 'post' })

async function showSelectedSection() {
  closePanel()
  await nextTick()
  const section = manuscript.value?.querySelector<HTMLElement>('.selected-section')
  section?.focus({ preventScroll: true })
  section?.scrollIntoView({ block: 'start' })
}

function dismissCheckout() {
  if (!busy.value) checkout.value = null
}

function messageHtml(text: string) { return md.render(text) }
function explainError(e: any) { error.value = e?.data?.detail || e?.message || 'Не удалось выполнить действие' }
async function downloadWord() {
  const chatId = current.value?.id
  if (!chatId || downloading.value) return
  downloading.value = true
  error.value = ''
  try {
    const file = await writer.downloadWord(chatId)
    if (current.value?.id !== chatId) return
    const url = URL.createObjectURL(file)
    const link = document.createElement('a')
    link.href = url
    link.download = 'work.docx'
    document.body.append(link)
    try { link.click() } finally {
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  } catch (e) {
    if (current.value?.id === chatId) explainError(e)
  } finally { downloading.value = false }
}
async function refreshList() { chats.value = await writer.chats() }
async function refreshBalance() {
  const accountId = user.value?.id
  const account = await writer.me().catch(() => null)
  if (account && user.value?.id === accountId) user.value = account
}
async function openChat(id: string) {
  if (busy.value) return
  busy.value = 'Открываю чат'
  error.value = ''
  try {
    current.value = await writer.chat(id)
    settings.work_type = current.value.work_type
    mobilePanel.value = 'editor'
  } catch (e) { explainError(e) } finally { busy.value = '' }
}
async function createChat() { if (!user.value) return openAuth(); if (busy.value) return; busy.value = 'Новый чат'; try { current.value = await writer.create(settings.work_type); await refreshList(); mobilePanel.value = 'editor' } catch (e) { explainError(e) } finally { busy.value = '' } }
async function removeChat(id: string) {
  if (busy.value || !confirm('Удалить этот чат из истории?')) return
  busy.value = 'Удаляю чат'
  error.value = ''
  try {
    await writer.remove(id)
    await refreshList()
    if (current.value?.id === id) {
      current.value = chats.value[0] ? await writer.chat(chats.value[0].id) : null
      if (current.value) settings.work_type = current.value.work_type
    }
  } catch (e) { explainError(e) } finally { busy.value = '' }
}
function openAuth(mode: 'login' | 'register' = authForm.referralCode ? 'register' : 'login') {
  authMode.value = mode
  authError.value = ''
  if (!authDialog.value?.open) authDialog.value?.showModal()
}
function setExample(type: 'Эссе' | 'Курсовая работа') {
  settings.work_type = type
  prompt.value = type === 'Эссе'
    ? 'Напиши эссе о влиянии искусственного интеллекта на образование'
    : 'Составь план курсовой работы по цифровой трансформации бизнеса'
  composerInput.value?.focus()
}
function setLiveStyle(event: Event) {
  settings.live_style_enabled = (event.target as HTMLInputElement).checked
  if (settings.live_style_enabled && !settings.live_style.trim()) {
    settings.live_style = meta.value?.live_style || ''
  }
}
async function send() {
  if (busy.value || !prompt.value.trim() || current.value?.pending_order_id) return
  if (!user.value) return openAuth()
  busy.value = 'Рассчитываю стоимость'
  error.value = ''
  settings.links = linksText.value.split('\n').map(x => x.trim()).filter(Boolean)
  const snapshot = JSON.parse(JSON.stringify(settings)) as Settings
  try {
    const topic = prompt.value.trim()
    if (!current.value) {
      const chat = await writer.create(settings.work_type)
      current.value = chat
      chats.value.unshift({ id: chat.id, title: chat.title, work_type: chat.work_type })
    }
    if (editMode.value) {
      busy.value = 'Вношу правку'
      current.value = await writer.revise(current.value.id, editSection.value, topic, snapshot)
      prompt.value = ''
      return
    }
    const order = await writer.quote(current.value.id, topic, snapshot)
    applyCredit.value = true
    offerAccepted.value = false
    checkout.value = { order, prompt: topic, settings: snapshot }
  } catch (e) { explainError(e) } finally { busy.value = '' }
}
async function payAndGenerate() {
  if (busy.value || !checkout.value || (!checkoutPaid.value && checkout.value.order.status !== 'payment_pending' && meta.value?.offer_version && !offerAccepted.value)) return
  busy.value = 'Подтверждаю заказ'
  error.value = ''
  const purchase = checkout.value
  try {
    if (!checkoutPaid.value) {
      const credit = creditToApply.value
      const result = await writer.pay(purchase.order.id, credit, meta.value?.offer_version ?? undefined)
      purchase.order = result
      if (current.value) current.value.pending_order_id = result.status === 'expired' ? null : result.id
      purchase.appliedCredit = result.credit_rub ?? credit
      if (result.confirmation_url && !['paid', 'generating', 'completed'].includes(result.status)) {
        window.location.assign(result.confirmation_url)
        return
      }
      if (!['paid', 'generating', 'completed'].includes(result.status)) {
        error.value = result.payment_status === 'canceled' ? 'Платёж отменён. Создайте новый заказ.' : 'Платёж ожидает подтверждения.'
        return
      }
      void refreshBalance()
    }
    if (purchase.order.status === 'completed') {
      current.value = await writer.chat(purchase.order.chat_id)
      checkout.value = null
      return
    }
    busy.value = ['Курсовая работа', 'Дипломная работа'].includes(purchase.settings.work_type) ? 'Составляю план' : 'Пишу ответ'
    current.value = await writer.send(purchase.order.chat_id, purchase.prompt, purchase.settings, purchase.order.id)
    sectionIndex.value = undefined
    prompt.value = ''
    checkout.value = null
    await refreshList()
  } catch (e) { explainError(e) } finally { busy.value = '' }
}
async function writeWork(indices?: number[]) {
  if (busy.value || !current.value) return
  const chatId = current.value.id
  busy.value = indices ? 'Пишу раздел' : writtenCount.value ? 'Продолжаю работу' : 'Пишу работу'
  error.value = ''
  try {
    current.value = await writer.write(chatId, settings, indices)
    await refreshList()
  } catch (e) {
    explainError(e)
    try { current.value = await writer.chat(chatId) } catch { /* Keep the generation error visible. */ }
  } finally { busy.value = '' }
}
async function revise() { if (busy.value || !current.value || !revision.value.instruction.trim()) return; busy.value = 'Переписываю раздел'; error.value = ''; try { current.value = await writer.revise(current.value.id, editSection.value, revision.value.instruction, settings); revision.value.instruction = '' } catch (e) { explainError(e) } finally { busy.value = '' } }
async function resetWork() {
  if (busy.value || !current.value || !confirm('Сбросить план и написанные разделы?')) return
  busy.value = 'Сбрасываю план'
  try {
    current.value = await writer.reset(current.value.id)
    sectionIndex.value = undefined
  } catch (e) { explainError(e) } finally { busy.value = '' }
}
async function loadMeta() {
  meta.value = await writer.meta()
  settings.model = meta.value.default_model
  if (settings.live_style_enabled && !settings.live_style.trim()) settings.live_style = meta.value.live_style
}
async function loadWorkspace(preserveDraft = false) {
  await refreshList()
  if (!preserveDraft && chats.value[0]) await openChat(chats.value[0].id)
}
async function authenticate() {
  if (authBusy.value) return
  authBusy.value = true
  authError.value = ''
  try {
    user.value = authMode.value === 'login'
      ? await writer.login(authForm.email, authForm.password)
      : await writer.register({
          email: authForm.email,
          password: authForm.password,
          privacy_accepted: authForm.privacyAccepted,
          privacy_version: meta.value?.privacy_version,
          offer_version: authForm.offerAccepted ? meta.value?.offer_version : undefined,
          referral_code: authForm.referralCode
        })
    authForm.password = ''
    authDialog.value?.close()
    try { await loadWorkspace(!!prompt.value.trim()); await restorePayment() } catch (e) { explainError(e) }
  } catch (e: any) {
    authError.value = e?.data?.detail || 'Не удалось выполнить вход или регистрацию'
  } finally { authBusy.value = false }
}
async function logout() {
  if (busy.value) return
  try {
    await writer.logout()
    user.value = null
    current.value = null
    chats.value = []
    checkout.value = null
    prompt.value = ''
    linksText.value = ''
    Object.assign(settings, initialSettings, { model: meta.value?.default_model, live_style: meta.value?.live_style })
    authForm.password = ''
  } catch (e) { explainError(e) }
}
async function deleteAccount() {
  if (busy.value || !confirm('Удалить аккаунт, все тексты и заказы без возможности восстановления?')) return
  try { await writer.deleteAccount(); await logout() } catch (e) { explainError(e) }
}

async function restorePayment(chatOrder?: string) {
  const orderId = chatOrder || checkout.value?.order.id || (typeof route.query.order === 'string' ? route.query.order : '')
  if (!user.value || !orderId || busy.value) return
  busy.value = 'Проверяю оплату'
  error.value = ''
  try {
    let order = await writer.order(orderId)
    current.value = await writer.chat(order.chat_id)
    if (order.status === 'completed' && current.value.pending_order_id === orderId) {
      order = await writer.order(orderId)
    }
    if (!order.settings || !order.prompt) throw new Error('Данные заказа недоступны')
    checkout.value = { order, settings: order.settings, prompt: order.prompt, appliedCredit: order.credit_rub }
    offerAccepted.value = true
    Object.assign(settings, order.settings)
    mobilePanel.value = 'editor'
    void refreshBalance()
  } catch (e) { explainError(e); return } finally { busy.value = '' }
  if (checkoutPaid.value) await payAndGenerate()
}

onMounted(async () => {
  updateViewport()
  window.addEventListener('resize', updateViewport)
  window.visualViewport?.addEventListener('resize', updateViewport)
  if (typeof route.query.ref === 'string') authForm.referralCode = route.query.ref.slice(0, 32)
  const results = await Promise.allSettled([loadMeta(), writer.me()])
  if (results[0].status === 'rejected') explainError(results[0].reason)
  const session = results[1]
  if (session.status === 'fulfilled') {
    user.value = session.value
    try { await loadWorkspace(); await restorePayment() } catch (e) { explainError(e) }
  } else if (session.reason?.status !== 401 && session.reason?.statusCode !== 401) {
    explainError(session.reason)
  }
  sessionLoading.value = false
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', updateViewport)
  window.visualViewport?.removeEventListener('resize', updateViewport)
})
</script>

<template>
  <dialog ref="authDialog" class="auth-card app-dialog" aria-labelledby="auth-title">
      <button type="button" class="dialog-close icon-button" aria-label="Закрыть" @click="authDialog?.close()"><Icon name="lucide:x" /></button>
      <div class="auth-brand"><span class="brand-stamp"><img class="brand-logo" src="/avtorskaya-mark.png" alt=""></span><strong>Авторская</strong></div>
      <h1 id="auth-title">{{ authMode === 'login' ? 'Войти' : 'Создать аккаунт' }}</h1>
      <p>{{ authMode === 'login' ? 'Ваши работы доступны после входа.' : 'Сохраняйте чаты и продолжайте работу с любого устройства.' }}</p>
      <form @submit.prevent="authenticate">
        <label>Email<input v-model.trim="authForm.email" type="email" autocomplete="email" required placeholder="student@example.com"></label>
        <label>Пароль<input v-model="authForm.password" type="password" :autocomplete="authMode === 'login' ? 'current-password' : 'new-password'" minlength="8" required placeholder="Не менее 8 символов"></label>
        <label v-if="authMode === 'register'" class="legal-consent"><input v-model="authForm.privacyAccepted" type="checkbox" required><span>Принимаю <NuxtLink to="/privacy" target="_blank">политику обработки персональных данных</NuxtLink></span></label>
        <template v-if="authMode === 'register'">
          <label>Реферальный код (необязательно)<input v-model.trim="authForm.referralCode" maxlength="32" autocomplete="off"></label>
          <label v-if="meta?.offer_version" class="legal-consent"><input v-model="authForm.offerAccepted" type="checkbox" required><span>Принимаю <NuxtLink to="/offer" target="_blank">условия публичной оферты</NuxtLink></span></label>
        </template>
        <div v-if="authError" class="auth-error" role="alert">{{ authError }}</div>
        <button class="auth-submit" :disabled="authBusy">{{ authBusy ? 'Подождите…' : authMode === 'login' ? 'Войти' : 'Зарегистрироваться' }}</button>
      </form>
      <button class="auth-switch text-action" @click="authMode = authMode === 'login' ? 'register' : 'login'; authError = ''">{{ authMode === 'login' ? 'Нет аккаунта? Зарегистрироваться' : 'Уже есть аккаунт? Войти' }}</button>
  </dialog>
  <div ref="shell" class="app-shell" @keydown.esc="closePanel" @keydown.tab="keepFocusInPanel">
    <div v-if="mobilePanel !== 'editor'" class="drawer-scrim" aria-hidden="true" @click="closePanel" />

    <aside
      id="history-panel"
      class="chat-rail"
      :class="{ 'drawer-open': mobilePanel === 'chats' }"
      :role="historyDrawer ? 'dialog' : undefined"
      :aria-modal="historyDrawer && mobilePanel === 'chats' ? true : undefined"
      aria-labelledby="brand-name"
      :inert="mobilePanel === 'settings'"
    >
      <div class="brand">
        <span class="brand-stamp"><img class="brand-logo" src="/avtorskaya-mark.png" alt=""></span>
        <strong id="brand-name">Авторская</strong>
        <button ref="historyClose" class="icon-button drawer-close" type="button" aria-label="Закрыть историю" @click="closePanel"><Icon name="lucide:x" /></button>
      </div>
      <button class="new-chat" :disabled="!!busy" @click="createChat"><Icon name="lucide:plus" /> Новый текст</button>

      <div v-if="error && mobilePanel === 'chats'" class="error-banner drawer-error" role="alert">
        <Icon name="lucide:circle-alert" /><span>{{ error }}</span>
        <button type="button" class="icon-button" aria-label="Скрыть сообщение об ошибке" @click="error = ''"><Icon name="lucide:x" /></button>
      </div>

      <nav class="history" aria-labelledby="history-title" :aria-busy="sessionLoading">
        <h2 id="history-title"><Icon name="lucide:history" /> История</h2>
        <div v-if="sessionLoading" class="history-loading" aria-hidden="true"><span /><span /></div>
        <p v-else-if="!chats.length" class="history-empty">{{ user ? 'Здесь появятся ваши тексты.' : 'Войдите, чтобы сохранять тексты и возвращаться к ним.' }}</p>
        <ul v-else class="chat-list">
          <li v-for="chat in chats" :key="chat.id" class="chat-row" :class="{ active: current?.id === chat.id }">
            <button class="chat-item" :aria-current="current?.id === chat.id ? 'true' : undefined" :disabled="!!busy" @click="openChat(chat.id)">
              <Icon name="lucide:file-text" />
              <span><strong :title="chat.title">{{ chat.title }}</strong><small>{{ chat.work_type }}</small></span>
            </button>
            <button type="button" class="chat-delete icon-button" :aria-label="`Удалить чат «${chat.title}»`" :disabled="!!busy" @click="removeChat(chat.id)"><Icon name="lucide:trash-2" /></button>
          </li>
        </ul>
      </nav>

      <div class="account-block">
        <template v-if="user">
          <details class="profile">
            <summary>
              <span class="profile-avatar"><Icon name="lucide:user-round" /></span>
              <span class="profile-info"><strong :title="user.email">{{ user.email }}</strong><small>Баланс <b>{{ user.balance_rub.toLocaleString('ru-RU') }} ₽</b></small></span>
              <Icon class="detail-chevron" name="lucide:chevron-down" />
            </summary>
            <div class="profile-actions">
              <details class="referral-details">
                <summary><Icon name="lucide:gift" /> Пригласить друга <Icon class="detail-chevron" name="lucide:chevron-down" /></summary>
                <p v-if="meta?.referral_reward_rub != null">{{ meta.referral_reward_rub }} ₽ на баланс после первой оплаты друга.<template v-if="meta?.payment_mode === 'mock'"> Сейчас начисления тестовые.</template></p>
                <label>Ссылка для приглашения<input readonly :value="referralLink" @focus="($event.target as HTMLInputElement).select()"></label>
                <p>Код приглашения <code>{{ user.referral_code }}</code></p>
              </details>
              <button :disabled="!!busy" @click="logout"><Icon name="lucide:log-out" /> Выйти</button>
              <button class="danger" :disabled="!!busy" @click="deleteAccount"><Icon name="lucide:user-x" /> Удалить аккаунт</button>
            </div>
          </details>
        </template>
        <button v-else-if="!sessionLoading" class="guest-login" @click="openAuth()"><Icon name="lucide:user-round" /> Войти в аккаунт</button>
        <div class="legal-links">
          <NuxtLink to="/privacy">Конфиденциальность</NuxtLink>
          <NuxtLink v-if="meta?.offer_version" to="/offer">Публичная оферта</NuxtLink>
        </div>
      </div>
    </aside>

    <main class="workspace" :inert="mobilePanel !== 'editor'">
      <header class="workspace-head">
        <div class="workspace-actions workspace-leading">
          <button ref="historyTrigger" type="button" class="icon-button history-trigger" aria-label="История" aria-controls="history-panel" :aria-expanded="mobilePanel === 'chats'" @click="mobilePanel = 'chats'"><Icon name="lucide:panel-left" /></button>
          <strong class="mobile-brand">Авторская</strong>
          <div class="workspace-status" role="status">
            <template v-if="busy">
              <Icon name="lucide:loader-circle" class="spin" />
              <span>{{ busy }}</span>
            </template>
          </div>
        </div>
        <div class="workspace-actions">
          <button v-if="lastAssistant && current" type="button" class="toolbar-action download-action" :disabled="downloading" :aria-busy="downloading" aria-label="Скачать Word" @click="downloadWord"><Icon :name="downloading ? 'lucide:loader-circle' : 'lucide:download'" :class="{ spin: downloading }" /><span>Скачать Word</span></button>
          <button type="button" class="toolbar-action help-action" aria-label="Как пользоваться" @click="guideDialog?.showModal()"><Icon name="lucide:circle-help" /><span>Как пользоваться</span></button>
          <button v-if="!user && !sessionLoading" type="button" class="toolbar-action login-action" @click="openAuth()">Войти</button>
          <button ref="settingsTrigger" type="button" class="toolbar-action settings-trigger" aria-label="Параметры" aria-controls="settings-panel" :aria-expanded="mobilePanel === 'settings'" @click="mobilePanel = 'settings'"><Icon name="lucide:sliders-horizontal" /><span>Параметры</span></button>
        </div>
      </header>

      <div class="workspace-body" :class="{ 'is-drafting': !activeConversation }">
        <section v-if="!activeConversation" class="empty-state content-column" aria-labelledby="welcome-title">
          <h1 id="welcome-title">Что нужно написать?</h1>
          <p>Опишите задачу, выберите тип и объём работы. Вы увидите стоимость до оплаты, а для курсовой или дипломной сможете проверить план и выбрать разделы.</p>
          <div class="prompt-chips">
            <button type="button" @click="setExample('Эссе')"><Icon name="lucide:file-text" /> Пример эссе <Icon name="lucide:arrow-up-right" /></button>
            <button type="button" @click="setExample('Курсовая работа')"><Icon name="lucide:book-open" /> Пример курсовой <Icon name="lucide:arrow-up-right" /></button>
          </div>
        </section>

        <section v-else ref="manuscript" class="manuscript" aria-label="Переписка и готовый текст" tabindex="0">
          <div class="content-column">
            <article v-for="(message, index) in visibleHistory" :key="index" class="message" :class="message.role">
              <div class="message-label"><Icon :name="message.role === 'user' ? 'lucide:user-round' : 'lucide:file-pen-line'" /> {{ message.role === 'user' ? 'Вы' : 'Авторская' }}</div>
              <div class="markdown" v-html="messageHtml(message.content)" />
            </article>
            <article v-if="selectedSectionText && !current?.lw.final" class="message assistant selected-section" tabindex="-1">
              <div class="message-label"><Icon name="lucide:file-check-2" /> Готовый раздел</div>
              <div class="markdown" v-html="messageHtml(selectedSectionText)" />
            </article>
          </div>
        </section>

        <div class="composer-dock">
          <div v-if="error && !checkout && mobilePanel === 'editor'" class="error-banner content-column" role="alert">
            <Icon name="lucide:circle-alert" /><span>{{ error }}</span>
            <button type="button" class="icon-button" aria-label="Скрыть сообщение об ошибке" @click="error = ''"><Icon name="lucide:x" /></button>
          </div>
          <form class="composer content-column" :aria-busy="quoting" @submit.prevent="send">
            <button v-if="current?.pending_order_id" class="text-action" type="button" :disabled="!!busy" @click="restorePayment(current.pending_order_id)">Продолжить заказ</button>
            <small v-if="lastAssistant">Бесплатных правок в чате: {{ current?.free_edits_remaining }}<template v-if="editMode && editSection !== undefined"> · {{ current?.lw.plan?.[editSection]?.title }}</template></small>
            <textarea ref="composerInput" v-model="prompt" aria-label="Задание" rows="2" :maxlength="editMode ? 10000 : 20000" :placeholder="editMode ? 'Что изменить в тексте или плане?' : isLong ? 'Тема, задание или правки к плану…' : 'Опишите тему, задачу или правки…'" @keydown.meta.enter.prevent="send" @keydown.ctrl.enter.prevent="send" />
            <div class="composer-foot">
              <span class="shortcut" aria-label="Сочетание клавиш Control или Command и Enter"><kbd>Ctrl / ⌘</kbd><span>+</span><kbd>Enter</kbd></span>
              <button class="composer-submit" type="submit" :disabled="!!busy || !prompt.trim() || !!current?.pending_order_id">
                {{ editMode ? 'Внести правку' : quoting ? 'Рассчитываем…' : 'Рассчитать стоимость' }}
                <Icon :name="quoting ? 'lucide:loader-circle' : 'lucide:arrow-up-right'" :class="{ spin: quoting }" />
              </button>
            </div>
          </form>
        </div>
      </div>
    </main>

    <aside
      id="settings-panel"
      class="settings-panel"
      :class="{ 'drawer-open': mobilePanel === 'settings' }"
      :role="settingsDrawer ? 'dialog' : undefined"
      :aria-modal="settingsDrawer && mobilePanel === 'settings' ? true : undefined"
      aria-labelledby="settings-title"
      :inert="mobilePanel === 'chats'"
    >
      <div class="settings-title">
        <div><h2 id="settings-title">Параметры</h2><p>Настройте будущий текст</p></div>
        <button ref="settingsClose" class="icon-button drawer-close" type="button" aria-label="Закрыть параметры" @click="closePanel"><Icon name="lucide:x" /></button>
        <span class="settings-mark" aria-hidden="true"><Icon name="lucide:sliders-horizontal" /></span>
      </div>
      <div v-if="error && mobilePanel === 'settings'" class="error-banner drawer-error" role="alert">
        <Icon name="lucide:circle-alert" /><span>{{ error }}</span>
        <button type="button" class="icon-button" aria-label="Скрыть сообщение об ошибке" @click="error = ''"><Icon name="lucide:x" /></button>
      </div>
      <div class="settings-content">
        <section class="settings-group" aria-labelledby="model-title">
          <h3 id="model-title"><Icon name="lucide:cpu" /> Модель</h3>
          <label>
            <select v-model="settings.model" aria-labelledby="model-title" :disabled="!meta" :aria-describedby="meta?.models?.[settings.model] ? 'model-tier' : undefined">
              <option v-if="!meta" :value="settings.model">{{ sessionLoading ? 'Загрузка…' : 'Модели недоступны' }}</option>
              <option v-for="(model, id) in meta?.models" :key="id" :value="id">{{ model.label }} — {{ model.tier }}</option>
            </select>
            <small v-if="meta?.models?.[settings.model]" id="model-tier">{{ meta.models[settings.model].tier }}. Стоимость войдёт в заказ.</small>
          </label>
        </section>
        <section class="settings-group" aria-labelledby="document-title">
          <h3 id="document-title"><Icon name="lucide:file-text" /> Документ</h3>
          <label>
            Тип работы
            <select v-model="settings.work_type" :disabled="!meta" :aria-describedby="meta ? 'work-description' : undefined">
              <option v-if="!meta">{{ settings.work_type }}</option>
              <option v-for="(_, name) in meta?.work_types" :key="name">{{ name }}</option>
            </select>
            <small v-if="meta" id="work-description">{{ meta.work_types[settings.work_type] }}</small>
          </label>
          <div class="field-row">
            <label>
              Язык
              <select v-model="settings.language" :disabled="!meta">
                <option v-if="!meta">{{ settings.language }}</option>
                <option v-for="lang in meta?.languages" :key="lang">{{ lang }}</option>
              </select>
            </label>
            <label>
              Объём, страниц
              <input v-model.number="selectedPages" type="number" min="1" :max="isLong ? 115 : 18" aria-describedby="word-count">
              <small id="word-count">≈ {{ selectedWords.toLocaleString('ru-RU') }} слов</small>
            </label>
          </div>

          <template v-if="isLong">
            <div v-if="current?.lw?.plan" class="plan-card">
              <div class="plan-head" role="status"><strong>План готов</strong><span>{{ writtenCount }}/{{ writable }} разделов</span></div>
              <ol>
                <li v-for="(item, i) in current.lw.plan" :key="i" :class="{ chapter: item.level === 1 }">
                  <span>{{ item.title }}</span><small v-if="item.words">{{ item.words }}</small>
                </li>
              </ol>
              <template v-if="!current.lw.final">
                <button class="primary-action" :disabled="!!busy" @click="writeWork()">{{ writtenCount ? 'Продолжить работу' : 'Написать по плану' }}</button>
                <label>
                  Отдельный раздел
                  <select v-model="sectionIndex" :disabled="!!busy">
                    <option :value="undefined">Выберите раздел</option>
                    <template v-for="(item, i) in current.lw.plan" :key="i">
                      <option v-if="item.words" :value="i">{{ item.title }}{{ current.lw.written?.[i] ? ' (готов)' : '' }}</option>
                    </template>
                  </select>
                </label>
                <button v-if="sectionIndex !== undefined && !selectedSectionText" class="text-action" :disabled="!!busy" @click="writeWork([sectionIndex])">Написать выбранный раздел</button>
                <button v-if="selectedSectionText" class="text-action" @click="showSelectedSection">Показать в редакторе</button>
              </template>
              <template v-else>
                <label>
                  Раздел для правки
                  <select v-model.number="revision.index">
                    <option v-for="(item, i) in current.lw.plan" v-show="item.words" :key="i" :value="i" :disabled="!item.words">{{ item.title }}</option>
                  </select>
                </label>
                <label>Что изменить<textarea v-model="revision.instruction" rows="3" /></label>
                <button class="primary-action" :disabled="!!busy || !current.free_edits_remaining || !revision.instruction.trim()" @click="revise">Переписать раздел</button>
              </template>
              <button class="text-action danger" :disabled="!!busy" @click="resetWork">Сбросить план</button>
            </div>
            <template v-else>
              <label>
                План
                <select v-model="settings.plan_mode">
                  <option value="auto">Составить автоматически</option>
                  <option value="given">У меня есть готовый</option>
                </select>
              </label>
              <label v-if="settings.plan_mode === 'given'">Ваш план<textarea v-model="settings.given_plan" rows="5" /></label>
            </template>
            <label>Данные для практической части<textarea v-model="settings.user_data" rows="4" placeholder="Показатели, выдержки, цифры…" /></label>
          </template>
        </section>
        <section class="settings-group" aria-labelledby="style-title">
          <h3 id="style-title"><Icon name="lucide:pen-line" /> Стиль</h3>
          <label class="toggle live-toggle">
            <span>Живой авторский стиль</span>
            <input :checked="settings.live_style_enabled" type="checkbox" role="switch" @change="setLiveStyle">
          </label>
          <details v-if="settings.live_style_enabled" class="setting-details">
            <summary>Промпт живого стиля <Icon class="detail-chevron" name="lucide:chevron-down" /></summary>
            <textarea v-model="settings.live_style" aria-label="Промпт живого стиля" rows="7" />
          </details>
          <details class="setting-details">
            <summary>Дополнительные настройки <Icon class="detail-chevron" name="lucide:chevron-down" /></summary>
            <label>Стиль и тон<input v-model="settings.style" placeholder="академический, живой…"></label>
            <label>Образец вашего стиля<textarea v-model="settings.style_sample" rows="4" /></label>
            <label>Дополнительные требования<textarea v-model="settings.extra" rows="3" /></label>
          </details>
        </section>
        <section class="settings-group" aria-labelledby="sources-title">
          <h3 id="sources-title"><Icon name="lucide:link" /> Источники</h3>
          <details class="setting-details">
            <summary>Поиск и ссылки <Icon class="detail-chevron" name="lucide:chevron-down" /></summary>
            <label class="toggle"><span>Веб-поиск источников</span><input v-model="settings.use_search" type="checkbox" role="switch"></label>
            <label>Ссылки, по одной в строке<textarea v-model="linksText" rows="4" placeholder="https://…" /></label>
            <label>Переработка источников — {{ settings.rewrite_level }}%<input v-model.number="settings.rewrite_level" type="range" min="50" max="100"></label>
          </details>
        </section>
      </div>
    </aside>

    <dialog ref="checkoutDialog" class="checkout-sheet app-dialog" aria-labelledby="checkout-title" @cancel.prevent="dismissCheckout" @click.self="dismissCheckout">
      <div v-if="checkout" class="checkout-content">
        <button type="button" class="dialog-close icon-button" aria-label="Закрыть" :disabled="!!busy" @click="dismissCheckout"><Icon name="lucide:x" /></button>
        <h2 id="checkout-title">{{ checkoutPaid ? 'Заказ оплачен' : 'Заказ готов к оплате' }}</h2>
        <p class="checkout-topic">{{ checkout.prompt }}</p>
        <dl class="checkout-lines">
          <div v-for="line in checkout.order.breakdown" :key="line.label"><dt><strong>{{ line.label }}</strong><small v-if="line.detail">{{ line.detail }}</small></dt><dd>{{ line.amount_rub }} ₽</dd></div>
        </dl>
        <label v-if="user?.balance_rub && !checkoutPaid" class="legal-consent"><input v-model="applyCredit" type="checkbox" :disabled="!!busy"><span>Использовать баланс (доступно {{ user.balance_rub }} ₽)</span></label>
        <div v-if="creditToApply" class="checkout-total"><span>С баланса</span><strong>{{ creditToApply }} ₽</strong></div>
        <div v-if="!checkoutPaid" class="checkout-total"><span>К оплате</span><strong>{{ remainingPrice }} ₽</strong></div>
        <div class="checkout-includes"><strong>Что входит в стоимость</strong><ul><li v-for="item in checkout.order.includes" :key="item"><Icon name="lucide:check" />{{ item }}</li></ul></div>
        <label v-if="meta?.offer_version && !checkoutPaid" class="legal-consent"><input v-model="offerAccepted" type="checkbox" :disabled="!!busy"><span>Принимаю <NuxtLink to="/offer" target="_blank">условия публичной оферты</NuxtLink></span></label>
        <div v-if="error" class="auth-error" role="alert">{{ error }}</div>
        <button class="checkout-pay" :disabled="!!busy || (!!meta?.offer_version && !offerAccepted && !checkoutPaid && checkout.order.status !== 'payment_pending') || (!checkoutPaid && checkout.order.payment_mode === 'external' && remainingPrice > 0) || checkout.order.status === 'expired'" @click="payAndGenerate">
          <Icon :name="busy ? 'lucide:loader-circle' : 'lucide:credit-card'" :class="{ spin: !!busy }" />
          {{ busy || (checkoutPaid ? 'Продолжить работу' : checkout.order.status === 'payment_pending' ? 'Перейти к оплате' : remainingPrice ? `Оплатить ${remainingPrice} ₽` : 'Оплатить с баланса') }}
        </button>
        <p v-if="checkout.order.payment_mode === 'mock'" class="checkout-note"><Icon name="lucide:flask-conical" /> Тестовый режим — деньги не списываются</p>
        <button v-if="checkout.order.status === 'payment_pending'" class="text-action" :disabled="!!busy" @click="restorePayment()">Проверить оплату</button>
        <p v-if="checkout.order.payment_mode === 'external' && remainingPrice > 0" class="checkout-note">Оплата картой пока недоступна.</p>
      </div>
    </dialog>
  </div>
  <dialog ref="guideDialog" class="app-dialog guide-dialog" aria-labelledby="guide-title">
    <button type="button" class="dialog-close icon-button" aria-label="Закрыть" @click="guideDialog?.close()"><Icon name="lucide:x" /></button>
    <h2 id="guide-title">Как подготовить работу</h2>
    <ol>
      <li><strong>Сформулируйте задачу.</strong> Укажите тему, дисциплину и требования преподавателя, чтобы результат соответствовал заданию.</li>
      <li><strong>Настройте текст.</strong> Выберите тип, язык, объём и модель. Добавьте источники или образец стиля, если хотите задать тон и опорные материалы.</li>
      <li><strong>Отправьте задание.</strong> Войдите или зарегистрируйтесь, если вы ещё не в аккаунте. Тема и параметры сохранятся при входе.</li>
      <li><strong>Проверьте заказ.</strong> Стоимость видна до оплаты. При наличии баланса его можно применить к заказу.</li>
      <li><strong>Проверьте план длинной работы.</strong> Для курсовой или дипломной можно задать свой план, добавить данные для практической части и написать всю работу или выбранный раздел.</li>
      <li><strong>Проверьте результат.</strong> Сверьте факты и источники, внесите нужные правки и скачайте текст в Word.</li>
    </ol>
  </dialog>
</template>
