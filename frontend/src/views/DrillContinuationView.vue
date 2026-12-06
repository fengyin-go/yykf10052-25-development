<template>
  <section class="page" data-module="drill">
    <header class="page-head">
      <div>
        <h2>演练缺档续办</h2>
        <p class="page-desc">
          报告缺页时由值班员开出缺档回条并交回补档，审计员凭原回条接办，
          补档结果同步到待审清单，全部缺页补齐后才可以签收。
        </p>
      </div>
      <div class="page-actions">
        <label class="filter-item">
          <span>选择演练</span>
          <select v-model="selectedRef" data-testid="drill-select" @change="reload">
            <option v-for="item in drills" :key="item.演练编号" :value="item.演练编号">
              {{ item.演练编号 }} · {{ item.status }}
            </option>
          </select>
        </label>
        <button class="btn" type="button" data-testid="drill-open-receipts" :disabled="busy" @click="openReceipts">
          开出缺档回条
        </button>
        <button class="btn" type="button" data-testid="drill-refresh" @click="reload">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" role="alert" class="error-text" data-testid="drill-error">
      {{ errorMessage }}
    </p>
    <p v-if="notice" role="status" data-testid="drill-notice">{{ notice }}</p>

    <p v-if="state === 'loading'">正在读取演练报告…</p>

    <template v-if="report">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">演练状态</span>
          <strong class="stat-value">{{ report.drill.status }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">已收 / 应收页</span>
          <strong class="stat-value">{{ report.drill.已收页数 }} / {{ report.drill.应收页数 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">缺口页</span>
          <strong class="stat-value" data-testid="drill-missing">
            {{ report.missing_pages.length ? report.missing_pages.join('、') : '无' }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">待审清单</span>
          <strong class="stat-value">{{ openReviews.length }}</strong>
        </article>
      </div>

      <div class="drill-grid">
        <section class="drill-panel">
          <h3>报告页面与采用情况</h3>
          <div class="table-scroll"><table class="data-table">
            <thead>
              <tr>
                <th>页号</th><th>来源</th><th>读数</th><th>批准编号</th><th>采用</th><th>收件时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="page in report.pages" :key="page.id" :data-testid="`drill-page-${page.id}`">
                <td>{{ page.页号 }}</td>
                <td>{{ page.来源 }}</td>
                <td>{{ page.读数 }}</td>
                <td>{{ page.批准编号 }}</td>
                <td>
                  <span :class="page.采用 ? 'badge active' : 'badge'">
                    {{ page.采用 ? '采用' : '候选' }}
                  </span>
                </td>
                <td>{{ page.收件时间 }}</td>
              </tr>
              <tr v-if="!report.pages.length">
                <td colspan="6" class="empty-state">还没有收到任何页面</td>
              </tr>
            </tbody>
          </table></div>
        </section>

        <section class="drill-panel">
          <h3>缺档回条</h3>
          <div class="receipt-list">
            <article
              v-for="receipt in report.receipts"
              :key="receipt.id"
              class="receipt-card"
              :data-testid="`drill-receipt-${receipt.回条编号}`"
            >
              <header>
                <strong>{{ receipt.回条编号 }}</strong>
                <span class="badge" :class="receipt.状态 === '已签收' ? 'done' : 'open'">{{ receipt.状态 }}</span>
              </header>
              <dl>
                <dt>缺口页</dt><dd>第 {{ receipt.页号 || '—' }} 页</dd>
                <dt>采用批准</dt><dd>{{ receipt.采用批准编号 || '—' }}</dd>
                <dt>采用读数</dt><dd>{{ receipt.采用读数 === '' ? '—' : receipt.采用读数 }}</dd>
                <dt>审计编号</dt><dd>{{ receipt.审计编号 || '—' }}</dd>
              </dl>
              <div class="page-actions">
                <button class="btn" type="button" @click="loadReceiptDetail(receipt.回条编号)">回查回条</button>
                <button class="btn" type="button" @click="startSupplement(receipt.页号)">交回补档</button>
                <button class="btn" type="button" :disabled="busy" @click="startAudit(receipt.回条编号)">审计接办</button>
                <button class="btn primary" type="button" :disabled="busy" @click="startSignoff(receipt.回条编号)">签收</button>
              </div>
            </article>
            <p v-if="!report.receipts.length" class="empty-state">当前没有缺档回条</p>
          </div>
        </section>
      </div>

      <section class="drill-panel">
        <h3>待审清单</h3>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr><th>清单编号</th><th>页号</th><th>回条编号</th><th>采用批准编号</th><th>采用读数</th><th>状态</th><th>同步时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in report.reviews" :key="item.清单编号">
              <td>{{ item.清单编号 }}</td>
              <td>{{ item.页号 }}</td>
              <td>{{ item.回条编号 }}</td>
              <td>{{ item.采用批准编号 || '—' }}</td>
              <td>{{ item.采用读数 === '' ? '—' : item.采用读数 }}</td>
              <td>{{ item.状态 }}</td>
              <td>{{ item.同步时间 }}</td>
            </tr>
            <tr v-if="!report.reviews.length">
              <td colspan="7" class="empty-state">还没有同步待审结果</td>
            </tr>
          </tbody>
        </table></div>
      </section>

      <section class="drill-panel">
        <h3>审计记录</h3>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr><th>审计编号</th><th>操作时间</th><th>操作详情</th><th>负责人</th><th>状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in report.audits" :key="item.审计编号">
              <td>{{ item.审计编号 }}</td>
              <td>{{ item.操作时间 }}</td>
              <td>{{ item.操作详情 }}</td>
              <td>{{ item.负责人 }}</td>
              <td>{{ item.status }}</td>
            </tr>
            <tr v-if="!report.audits.length">
              <td colspan="5" class="empty-state">审计尚未接办</td>
            </tr>
          </tbody>
        </table></div>
      </section>

      <section v-if="receiptDetail" class="drill-panel" data-testid="drill-receipt-detail">
        <h3>回条回查 · {{ receiptDetail.receipt.回条编号 }}</h3>
        <p class="page-desc">
          每一份批准补件都单独列出；采用项是签收前最晚收到的有效补件。
        </p>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr><th>页号</th><th>来源</th><th>读数</th><th>批准编号</th><th>采用</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in receiptDetail.candidates" :key="item.id">
              <td>{{ item.页号 }}</td>
              <td>{{ item.来源 }}</td>
              <td>{{ item.读数 }}</td>
              <td>{{ item.批准编号 }}</td>
              <td>{{ item.采用 ? '采用' : '未采用' }}</td>
            </tr>
          </tbody>
        </table></div>
      </section>

      <footer class="page-foot">
        <span>演练编号：{{ report.report }} · 值班员：{{ report.drill.值班员 }}</span>
        <span>{{ report.complete ? '缺页已补齐' : `仍缺第 ${report.missing_pages.join('、')} 页` }}</span>
      </footer>
    </template>

    <div v-if="activeAction" class="modal-backdrop" data-testid="drill-modal">
      <form class="modal" @submit.prevent="submitAction">
        <h3>{{ actionTitle }}</h3>

        <template v-if="activeAction === 'supplement'">
          <label class="create-field">
            <span>页号</span>
            <input v-model="form.页号" data-testid="drill-form-page" :readonly="!!form.receipt" />
          </label>
          <label class="create-field">
            <span>来源</span>
            <select v-model="form.来源" data-testid="drill-form-source">
              <option v-for="source in sourcesForPage" :key="source" :value="source">{{ source }}</option>
            </select>
          </label>
          <label class="create-field">
            <span>可观察读数</span>
            <input v-model="form.读数" data-testid="drill-form-reading" />
          </label>
          <label class="create-field">
            <span>内容指纹（可选，用于识别重传）</span>
            <input v-model="form.内容指纹" data-testid="drill-form-fingerprint" />
          </label>
          <p v-if="approvalHint" class="page-desc">{{ approvalHint }}</p>
        </template>

        <template v-else>
          <label class="create-field">
            <span>回条编号</span>
            <input v-model="form.回条编号" data-testid="drill-form-receipt" />
          </label>
          <label class="create-field">
            <span>备注</span>
            <input v-model="form.备注" data-testid="drill-form-remark" />
          </label>
        </template>

        <p v-if="actionError" role="alert" class="error-text">{{ actionError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="closeAction">取消</button>
          <button class="btn primary" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '确认' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  acceptDrillAudit,
  listEntries,
  loadDrillReceipt,
  loadDrillReport,
  openDrillReceipts,
  signoffDrill,
  submitDrillSupplement,
} from '@/api/backend-service'
import type { DrillReceiptView, DrillReport } from '@/data/types'

const drills = ref<{ 演练编号: string; 演练名称: string; status: string; 缺页: string }[]>([])
const selectedRef = ref('B4')
const report = ref<DrillReport | null>(null)
const receiptDetail = ref<DrillReceiptView | null>(null)
const state = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')
const notice = ref('')
const busy = ref(false)
const openReviews = computed(() => (report.value?.reviews ?? []).filter((item) => item.状态 !== '已签收'))

type ActionKind = 'supplement' | 'audit' | 'signoff' | null
const activeAction = ref<ActionKind>(null)
const actionError = ref('')
const form = ref<Record<string, string>>({})

const actionTitle = computed(() => ({
  supplement: '交回补档',
  audit: '审计接办',
  signoff: '签收',
}[activeAction.value ?? 'audit']))

const sourcesForPage = computed(() => {
  if (!report.value) return []
  const page = Number(form.value.页号)
  const sources = report.value.approvals
    .filter((item) => item.页号 === page)
    .map((item) => item.来源)
  return Array.from(new Set(sources))
})

const approvalHint = computed(() => {
  if (!report.value) return ''
  const page = Number(form.value.页号)
  return report.value.approvals
    .filter((item) => item.页号 === page)
    .map((item) => `${item.来源} 批准 ${item.批准编号}（有效 ${item.有效下限}~${item.有效上限}）`)
    .join('；')
})

async function loadDrills() {
  const page = await listEntries('drill')
  drills.value = page.items as unknown as typeof drills.value
  if (!drills.value.some((item) => item.演练编号 === selectedRef.value)) {
    selectedRef.value = drills.value[0]?.演练编号 ?? ''
  }
}

async function reload() {
  state.value = 'loading'
  errorMessage.value = ''
  notice.value = ''
  receiptDetail.value = null
  try {
    await loadDrills()
    report.value = await loadDrillReport(selectedRef.value)
    state.value = 'ready'
  } catch (error) {
    state.value = 'error'
    errorMessage.value = error instanceof Error ? error.message : '演练报告读取失败'
  }
}

async function loadReceiptDetail(receiptRef: string) {
  errorMessage.value = ''
  try {
    receiptDetail.value = await loadDrillReceipt(receiptRef)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回条回查失败'
  }
}

function closeAction() {
  activeAction.value = null
  actionError.value = ''
  form.value = {}
}

function startSupplement(page: number | '') {
  actionError.value = ''
  form.value = { 页号: page === '' ? '' : String(page), 来源: '', 读数: '', 内容指纹: '' }
  activeAction.value = 'supplement'
}

function startAudit(receiptRef: string) {
  actionError.value = ''
  form.value = { 回条编号: receiptRef, 备注: '' }
  activeAction.value = 'audit'
}

function startSignoff(receiptRef: string) {
  actionError.value = ''
  form.value = { 回条编号: receiptRef, 备注: '' }
  activeAction.value = 'signoff'
}

async function submitAction() {
  if (!report.value) return
  busy.value = true
  actionError.value = ''
  notice.value = ''
  try {
    let result: { ok: boolean; message: string }
    if (activeAction.value === 'supplement') {
      result = await submitDrillSupplement(report.value.report, {
        页号: form.value.页号,
        来源: form.value.来源,
        读数: form.value.读数,
        内容指纹: form.value.内容指纹,
      })
    } else if (activeAction.value === 'audit') {
      result = await acceptDrillAudit(report.value.report, {
        回条编号: form.value.回条编号,
        备注: form.value.备注,
      })
    } else {
      result = await signoffDrill(report.value.report, {
        回条编号: form.value.回条编号,
        备注: form.value.备注,
      })
    }
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    closeAction()
    await refreshKeepSelection()
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

async function refreshKeepSelection() {
  const keep = selectedRef.value
  try {
    await loadDrills()
    selectedRef.value = keep
    report.value = await loadDrillReport(keep)
    if (receiptDetail.value) {
      receiptDetail.value = await loadDrillReceipt(receiptDetail.value.receipt.回条编号)
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '演练报告读取失败'
  }
}

async function openReceipts() {
  if (!report.value) return
  busy.value = true
  actionError.value = ''
  try {
    const result = await openDrillReceipts(report.value.report)
    notice.value = result.message
    await refreshKeepSelection()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '开出回条失败'
  } finally {
    busy.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.drill-grid { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 14px; }
.drill-panel { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-top: 14px; }
.drill-panel h3 { margin: 0 0 10px; font-size: 15px; }
.receipt-list { display: flex; flex-direction: column; gap: 10px; }
.receipt-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px; }
.receipt-card header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.receipt-card dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 8px; font-size: 12px; margin: 0 0 8px; }
.receipt-card dt { color: var(--muted); }
.receipt-card dd { margin: 0; }
.badge { font-size: 11px; border-radius: 999px; padding: 1px 8px; background: #eef2f7; }
.badge.active { background: #dce9cc; color: #163e32; }
.badge.open { background: #fde8d7; color: #8a4a12; }
.badge.done { background: #dce9cc; color: #163e32; }
.filter-item select { font: inherit; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; }
@media (max-width: 980px) { .drill-grid { grid-template-columns: 1fr; } }
</style>
