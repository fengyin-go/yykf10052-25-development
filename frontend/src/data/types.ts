/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type DrillPage = {
  id: number
  演练编号: string
  报告编号: string
  页号: number
  内容指纹: string
  读数: number
  来源: string
  批准编号: string
  采用: boolean
  状态: string
  收件时间: string
}

export type DrillApproval = {
  批准编号: string
  演练编号: string
  页号: number
  来源: string
  读数: number
  有效下限: number
  有效上限: number
  状态: string
}

export type DrillReceipt = {
  id: number
  回条编号: string
  演练编号: string
  报告编号: string
  页号: number | ''
  状态: string
  采用批准编号: string
  采用读数: number | ''
  值班员: string
  开出时间: string
  补档时间: string
  签收时间: string
  审计编号: string
}

export type DrillAudit = {
  审计编号: string
  操作时间: string
  操作类型: string
  操作详情: string
  负责人: string
  附注: string
  status: string
}

export type DrillReview = {
  清单编号: string
  页号: number
  回条编号: string
  采用批准编号: string
  采用读数: number | ''
  状态: string
  同步时间: string
}

export type DrillDrill = {
  id: number
  status: string
  演练编号: string
  演练名称: string
  报告编号: string
  应收页数: number
  已收页数: number
  缺页: string
  值班员: string
  负责人: string
}

export type DrillReport = {
  drill: DrillDrill
  report: string
  pages: DrillPage[]
  approvals: DrillApproval[]
  receipts: DrillReceipt[]
  reviews: DrillReview[]
  audits: DrillAudit[]
  received_pages: number[]
  missing_pages: number[]
  complete: boolean
  adoptions: Record<string, DrillPage | null>
}

export type DrillReceiptView = {
  receipt: DrillReceipt
  candidates: DrillPage[]
  adopted: DrillPage | null
  reviews: DrillReview[]
  audit: DrillAudit | null
}
