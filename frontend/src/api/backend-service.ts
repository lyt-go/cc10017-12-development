import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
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

// ---- 参数统计复核取证 ----

export type ComparableOccurrence = {
  id: number
  status: string
  abnormal: boolean
  ['测试编号']: string
  ['测试钻孔']: string
  ['测试类型']: string
  ['测试深度(m)']: string
  ['测试结果']?: string
  ['备注说明']?: string
  occurrence_depth: number | null
  depth_delta: number | null
  within_tolerance: boolean
  same_project: boolean
  same_borehole: boolean
  same_test_type: boolean
  project: string | null
  abnormal_marked: boolean
  jump_level: boolean
  disposition: string
  count_allowed: boolean
  bucket: string
  reason: string
  query_url: string
}

export type ComparablesResult = {
  borehole: string
  test_type: string
  project: string | null
  reference_depth: number
  tolerance: number
  total: number
  counts: { comparable: number; explanation: number; rejected: number }
  items: ComparableOccurrence[]
}

export type EvidenceDocument = {
  id: number
  evidence_no: string
  borehole: string
  test_type: string
  project: string | null
  reference_depth: number
  tolerance: number
  selected_occurrence_ids: number[]
  combination: {
    occurrence_count: number
    same_project: boolean
    same_borehole: boolean
    same_test_type: boolean
    valid: boolean
  }
  selected_occurrences: ComparableOccurrence[]
  comparables: ComparableOccurrence[]
  new_matches: ComparableOccurrence[]
  abnormal_explanations: ComparableOccurrence[]
  rejected_occurrences: ComparableOccurrence[]
  pair_reusable: boolean
  can_reuse_pair: boolean
  verdict: string
  decision_required: boolean
  decision_options: string[]
  recommendation: string
  valid: boolean
  errors: string[]
  statistic_id: number | null
  historical_statistic: {
    statistic_id: number
    status: string
    published: boolean
    ['统计范围']?: string
    ['参数名称']?: string
    ['样本数量']?: number
    reference_depth: number | null
    adopted_occurrence_ids: number[]
    adopted_occurrences: Record<string, unknown>[]
  } | null
}

export type StatReceipt = {
  id: number
  receipt_no: string
  statistic_id: number
  evidence_id: number
  evidence_no: string
  borehole: string
  test_type: string
  reference_depth: number
  tolerance: number
  sample_count: number
  sample_count_previous: number | null
  history_checked: boolean
  adopted_occurrence_ids: number[]
  adopted_occurrences: {
    id: number
    ['测试编号']: string
    ['测试钻孔']: string
    ['测试类型']: string
    ['测试深度(m)']: string
    ['测试结果']?: string
    occurrence_depth: number | null
    depth_delta: number | null
    disposition: string
    reason: string
    query_url: string
  }[]
}

export async function findComparables(params: {
  borehole: string
  test_type: string
  depth: string
  tolerance?: string
  project?: string
}): Promise<ComparablesResult> {
  const query = new URLSearchParams(
    Object.fromEntries(Object.entries(params).filter(([, value]) => value)),
  ).toString()
  const response = await request(`/api/in_situ_test/comparables?${query}`)
  if (!response.ok) throw new Error(await errorDetail(response, '可比测次查询失败'))
  return await response.json()
}

export async function createEvidence(values: Record<string, unknown>): Promise<ActionResult> {
  const response = await request('/api/parameter_stat/comparison_evidence', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function listEvidence(): Promise<{ items: EvidenceDocument[]; total: number }> {
  const response = await request('/api/parameter_stat/comparison_evidence')
  if (!response.ok) throw new Error('对照取证单读取失败')
  return await response.json()
}

export async function reviewStat(
  statId: number,
  body: { evidence_id: number; adopted_occurrence_ids: number[]; reference_depth?: number },
): Promise<ActionResult> {
  const response = await request(`/api/parameter_stat/${statId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action: '复核通过', ...body }),
  })
  return await response.json()
}

export async function getReceipt(statId: number): Promise<StatReceipt | null> {
  const response = await request(`/api/parameter_stat/${statId}/receipt`)
  if (response.status === 404) return null
  if (!response.ok) throw new Error('统计回执读取失败')
  return await response.json()
}

export async function getEntry(key: string, id: number): Promise<EntryRow> {
  const response = await request(`/api/${key}/${id}`)
  if (!response.ok) throw new Error(await errorDetail(response, '记录查询失败'))
  return await response.json()
}

async function errorDetail(response: Response, fallback: string): Promise<string> {
  try {
    const body = await response.json()
    return String(body.detail ?? fallback)
  } catch {
    return fallback
  }
}
