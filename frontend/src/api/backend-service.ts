import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  DrillReceiptView,
  DrillReport,
  EntryRow,
  OverviewResult,
  PageResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

async function drillJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const payload = (await response.json()) as T & { detail?: string; ok?: boolean; message?: string }
  if (!response.ok) {
    throw new Error(payload?.detail || payload?.message || '演练缺档接口返回错误')
  }
  return payload
}

export function loadDrillReport(ref: string): Promise<DrillReport> {
  return drillJson<DrillReport>(`/api/drill/${encodeURIComponent(ref)}/report`)
}

export function loadDrillReceipt(receiptRef: string): Promise<DrillReceiptView> {
  return drillJson<DrillReceiptView>(`/api/drill/receipts/${encodeURIComponent(receiptRef)}`)
}

export function openDrillReceipts(ref: string): Promise<{ ok: boolean; message: string }> {
  return drillJson(`/api/drill/${encodeURIComponent(ref)}/receipts`, { method: 'POST' })
}

export function submitDrillSupplement(
  ref: string,
  payload: Record<string, string | number>,
): Promise<ActionResult> {
  return drillJson<ActionResult>(`/api/drill/${encodeURIComponent(ref)}/supplements`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function acceptDrillAudit(
  ref: string,
  payload: Record<string, string> = {},
): Promise<ActionResult> {
  return drillJson<ActionResult>(`/api/drill/${encodeURIComponent(ref)}/audit`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function signoffDrill(
  ref: string,
  payload: Record<string, string> = {},
): Promise<ActionResult> {
  return drillJson<ActionResult>(`/api/drill/${encodeURIComponent(ref)}/signoff`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
