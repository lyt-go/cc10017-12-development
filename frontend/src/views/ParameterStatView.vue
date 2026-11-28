<template>
  <section class="page" data-module="parameter_stat">
    <header class="page-head">
      <div>
        <h2>参数统计</h2>
        <p class="page-desc">
          对试验数据分层统计；同孔原位测试需相互校核时，先按测试类型和深度查找可比测次并生成对照取证单，
          复核时按实际采用的测次重新核定样本数量。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记统计成果
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <form class="filter-bar" @submit.prevent="loadStats">
      <label class="filter-item">
        <span>统计范围</span>
        <input v-model="statFilter" data-testid="filter-stat-range" placeholder="按统计范围检索" />
      </label>
      <button class="btn" type="submit">查询</button>
      <button class="btn ghost" type="button" @click="statFilter = ''; loadStats()">重置条件</button>
      <button class="btn" type="button" @click="showCreate = true">登记统计成果</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th>统计范围</th>
          <th>参数名称</th>
          <th>样本数量</th>
          <th>参考深度(m)</th>
          <th>采用测次</th>
          <th>当前状态</th>
          <th>复核与回执</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in statsRows"
          :key="String(row.id)"
          :data-testid="`stat-row-${row.id}`"
          :data-status="String(row.status)"
        >
          <td>{{ row['统计范围'] }}</td>
          <td>{{ row['参数名称'] }}</td>
          <td>{{ row['样本数量'] }}</td>
          <td>{{ row['参考深度(m)'] ?? '—' }}</td>
          <td>{{ row['采用测次'] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              class="link"
              type="button"
              :data-testid="`prepare-review-${row.id}`"
              @click="startReview(row)"
            >
              送复核
            </button>
            <button
              class="link"
              type="button"
              :data-testid="`view-receipt-${row.id}`"
              @click="viewReceipt(Number(row.id))"
            >
              查看回执
            </button>
          </td>
        </tr>
        <tr v-if="!statsRows.length">
          <td colspan="7" class="empty-state">暂无参数统计成果</td>
        </tr>
      </tbody>
    </table>

    <p v-if="errorMessage" class="error-text" data-testid="review-error">{{ errorMessage }}</p>

    <!-- 可比测次查询 -->
    <section class="review-card">
      <h3>① 查找同孔可比测次</h3>
      <p class="review-hint">
        组合中的两条记录必须属于同工程同一钻孔及同试验类型；补报的第三次即使命中容许误差，
        也要在取证单上由统计员确认是否沿用原组合。
      </p>
      <form class="analysis-form" @submit.prevent="searchComparables">
        <label>
          <span>测试钻孔</span>
          <input v-model="lookup.borehole" data-testid="lookup-borehole" placeholder="ZK-A1" required />
        </label>
        <label>
          <span>测试类型</span>
          <input v-model="lookup.test_type" data-testid="lookup-type" placeholder="标准贯入试验" required />
        </label>
        <label>
          <span>参考深度(m)</span>
          <input v-model="lookup.depth" data-testid="lookup-depth" placeholder="12.00" required />
        </label>
        <label>
          <span>容许误差(m)</span>
          <input v-model="lookup.tolerance" data-testid="lookup-tolerance" placeholder="0.05" />
        </label>
        <button class="btn primary" data-testid="lookup-submit" type="submit">查找可比测次</button>
      </form>

      <div v-if="comparables" class="lookup-result" data-testid="lookup-result">
        <p class="review-meta">
          {{ comparables.borehole }} · {{ comparables.test_type }} ·
          参考深度 {{ comparables.reference_depth }}m · 容许误差 ±{{ comparables.tolerance }}m ·
          工程 {{ comparables.project ?? '未关联' }}
        </p>
        <p class="review-meta">
          可计 {{ comparables.counts.comparable }} 笔 / 仅解释 {{ comparables.counts.explanation }} 笔 /
          拒绝 {{ comparables.counts.rejected }} 笔
        </p>
        <table class="data-table">
          <thead>
            <tr>
              <th>选入组合</th>
              <th>测试编号</th>
              <th>深度(m)</th>
              <th>偏差(m)</th>
              <th>判别</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in comparables.items"
              :key="item.id"
              :data-testid="`comparable-${item.id}`"
              :data-bucket="item.bucket"
            >
              <td>
                <input
                  type="checkbox"
                  :disabled="!item.count_allowed"
                  :data-testid="`select-${item.id}`"
                  :checked="selectedIds.includes(item.id)"
                  @change="toggleSelect(item)"
                />
              </td>
              <td>{{ item['测试编号'] }}</td>
              <td>{{ item.occurrence_depth ?? '—' }}</td>
              <td>{{ item.depth_delta ?? '—' }}</td>
              <td>{{ item.disposition }}</td>
              <td class="reason-cell">{{ item.reason }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 对照取证单 -->
    <section class="review-card">
      <h3>② 生成对照取证单</h3>
      <p class="review-hint">已选 {{ selectedIds.length }} 笔测次（组合须为两条）。</p>
      <div class="page-actions">
        <button
          class="btn primary"
          data-testid="create-evidence"
          type="button"
          :disabled="!lookup.borehole || !lookup.test_type || !lookup.depth"
          @click="submitEvidence"
        >
          生成对照取证单
        </button>
        <span v-if="evidencedIds.length" class="review-meta">
          已锁定组合：{{ evidencedIds.join('、') }}
        </span>
      </div>

      <div v-if="evidence" class="evidence-block" data-testid="evidence-block">
        <h4>取证单 {{ evidence.evidence_no }}</h4>
        <p data-testid="evidence-verdict">
          组合：{{ evidence.combination.same_project ? '同工程' : '跨工程' }} /
          {{ evidence.combination.same_borehole ? '同钻孔' : '跨钻孔' }} /
          {{ evidence.combination.same_test_type ? '同试验类型' : '跨试验类型' }}；
          {{ evidence.valid ? '组合成立' : '组合不成立' }}。
          {{ evidence.verdict }}。{{ evidence.recommendation }}
        </p>
        <p v-if="evidence.errors.length" class="error-text">{{ evidence.errors.join('；') }}</p>

        <div class="evidence-grid">
          <div>
            <strong>补报且命中容许误差的测次</strong>
            <ul>
              <li v-for="item in evidence.new_matches" :key="item.id">
                {{ item['测试编号'] }} · {{ item['测试深度(m)'] }}m · {{ item.disposition }}
              </li>
              <li v-if="!evidence.new_matches.length" class="review-meta">无</li>
            </ul>
          </div>
          <div>
            <strong>异常标记（仅作解释）</strong>
            <ul>
              <li v-for="item in evidence.abnormal_explanations" :key="item.id">
                {{ item['测试编号'] }} · {{ item['测试深度(m)'] }}m · {{ item.reason }}
              </li>
              <li v-if="!evidence.abnormal_explanations.length" class="review-meta">无</li>
            </ul>
          </div>
          <div>
            <strong>拒绝计入的测次</strong>
            <ul>
              <li v-for="item in evidence.rejected_occurrences" :key="item.id">
                {{ item['测试编号'] }} · {{ item['测试深度(m)'] }}m · {{ item.disposition }}
              </li>
              <li v-if="!evidence.rejected_occurrences.length" class="review-meta">无</li>
            </ul>
          </div>
        </div>

        <div v-if="evidence.decision_required" class="decision-row">
          <strong>本次能否沿用原组合？</strong>
          <button
            class="btn"
            data-testid="decision-keep"
            type="button"
            :disabled="!evidence!.can_reuse_pair"
            @click="decision = '沿用原组合'; adoptedIds = [...evidence!.selected_occurrence_ids]"
          >
            沿用原组合
          </button>
          <button
            class="btn"
            data-testid="decision-return"
            type="button"
            @click="decision = '退回核对新测次'"
          >
            退回核对新测次
          </button>
          <span class="review-meta">当前选择：{{ decision || '未选择' }}</span>
        </div>

        <p v-if="evidence.historical_statistic" class="review-meta" data-testid="evidence-history">
          历史统计 {{ evidence.historical_statistic.statistic_id }}（{{ evidence.historical_statistic.status }}）：
          参考深度 {{ evidence.historical_statistic.reference_depth ?? '—' }}m，
          原始采用测次 {{ evidence.historical_statistic.adopted_occurrence_ids.join('、') || '—' }}
          <span v-if="evidence.historical_statistic.published">（已发布，不能替换历史依据）</span>
        </p>
      </div>
    </section>

    <!-- 送复核 -->
    <section class="review-card">
      <h3>③ 参数统计复核</h3>
      <form class="analysis-form" @submit.prevent="submitReview">
        <label>
          <span>统计成果 id</span>
          <input v-model="reviewForm.statId" data-testid="review-stat-id" required />
        </label>
        <label>
          <span>对照取证单 id</span>
          <input v-model="reviewForm.evidenceId" data-testid="review-evidence-id" required />
        </label>
        <label class="wide-field">
          <span>实际采用测次 id（逗号分隔，按实际入样核定）</span>
          <input v-model="reviewForm.adoptedIds" data-testid="review-adopted-ids" />
        </label>
        <label>
          <span>参考深度(m)</span>
          <input v-model="reviewForm.referenceDepth" data-testid="review-reference-depth" />
        </label>
        <button class="btn primary" data-testid="review-submit" type="submit">复核通过</button>
      </form>
      <p v-if="reviewMessage" :class="reviewOk ? 'review-meta' : 'error-text'" data-testid="review-message">
        {{ reviewMessage }}
      </p>

      <div v-if="receipt" class="receipt-block" data-testid="receipt-block">
        <h4>统计回执 {{ receipt.receipt_no }}</h4>
        <p class="review-meta">
          统计成果 {{ receipt.statistic_id }} · 取证单 {{ receipt.evidence_no }} ·
          {{ receipt.borehole }} {{ receipt.test_type }} ·
          参考深度 {{ receipt.reference_depth }}m ±{{ receipt.tolerance }}m
        </p>
        <p class="review-meta">
          样本数量：{{ receipt.sample_count_previous ?? '—' }} → {{ receipt.sample_count }} 笔
          <span v-if="receipt.history_checked">（按已发布历史依据核对）</span>
        </p>
        <table class="data-table">
          <thead>
            <tr>
              <th>测次 id</th>
              <th>测试编号</th>
              <th>深度(m)</th>
              <th>偏差(m)</th>
              <th>判别</th>
              <th>逐笔查询</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in receipt.adopted_occurrences"
              :key="item.id"
              :data-testid="`receipt-occurrence-${item.id}`"
            >
              <td>{{ item.id }}</td>
              <td>{{ item['测试编号'] }}</td>
              <td>{{ item['测试深度(m)'] }}</td>
              <td>{{ item.depth_delta }}</td>
              <td>{{ item.disposition }}</td>
              <td>
                <button class="link" type="button" @click="queryOccurrence(item.id)">
                  查询原位测试
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="occurrenceDetail" class="occurrence-detail" data-testid="occurrence-detail">
        <h4>原位测试 {{ occurrenceDetail['测试编号'] }}</h4>
        <dl class="dag-detail">
          <dt>测试钻孔</dt>
          <dd>{{ occurrenceDetail['测试钻孔'] }}</dd>
          <dt>测试类型</dt>
          <dd>{{ occurrenceDetail['测试类型'] }}</dd>
          <dt>测试深度(m)</dt>
          <dd>{{ occurrenceDetail['测试深度(m)'] }}</dd>
          <dt>测试结果</dt>
          <dd>{{ occurrenceDetail['测试结果'] || '—' }}</dd>
          <dt>状态</dt>
          <dd>{{ occurrenceDetail.status }}</dd>
          <dt>异常标记</dt>
          <dd>{{ occurrenceDetail.abnormal ? '是' : '否' }}</dd>
        </dl>
      </div>
    </section>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记统计成果</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit">确认登记</button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条参数统计记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  createEvidence,
  findComparables,
  getEntry,
  getReceipt,
  listEntries,
  reviewStat,
  type ComparableOccurrence,
  type ComparablesResult,
  type EvidenceDocument,
  type StatReceipt,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const createFields = ['统计范围', '参数名称', '样本数量', '参考深度(m)', '采用测次', '统计人', '备注说明']

const statsRows = ref<EntryRow[]>([])
const total = ref(0)
const statFilter = ref('')
const errorMessage = ref('')
const showCreate = ref(false)
const createValues = ref<Record<string, string>>({})

const lookup = ref({ borehole: 'ZK-A1', test_type: '标准贯入试验', depth: '12.00', tolerance: '0.05' })
const comparables = ref<ComparablesResult | null>(null)
const selectedIds = ref<number[]>([])
const evidencedIds = ref<number[]>([])
const evidence = ref<EvidenceDocument | null>(null)
const decision = ref('')

const reviewForm = ref({ statId: '4', evidenceId: '', adoptedIds: '', referenceDepth: '12.00' })
const reviewStatId = ref<number | null>(null)
const adoptedIds = ref<number[]>([])
const reviewMessage = ref('')
const reviewOk = ref(false)
const receipt = ref<StatReceipt | null>(null)
const occurrenceDetail = ref<EntryRow | null>(null)

const stats = computed(() => [
  { label: '统计总数', value: total.value },
  { label: '已复核统计', value: statsRows.value.filter((row) => row.status === '已复核').length },
  { label: '待统计项目', value: statsRows.value.filter((row) => row.status === '需修正').length },
])

function toggleSelect(item: ComparableOccurrence) {
  if (!item.count_allowed) return
  selectedIds.value = selectedIds.value.includes(item.id)
    ? selectedIds.value.filter((id) => id !== item.id)
    : [...selectedIds.value, item.id]
}

async function loadStats() {
  errorMessage.value = ''
  try {
    const payload = await listEntries('parameter_stat', statFilter.value ? { 统计范围: statFilter.value } : {})
    statsRows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '统计成果读取失败'
  }
}

async function searchComparables() {
  errorMessage.value = ''
  try {
    comparables.value = await findComparables({
      borehole: lookup.value.borehole,
      test_type: lookup.value.test_type,
      depth: lookup.value.depth,
      tolerance: lookup.value.tolerance,
      project: '',
    })
    selectedIds.value = []
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '可比测次查询失败'
  }
}

async function submitEvidence() {
  errorMessage.value = ''
  try {
    const result = await createEvidence({
      borehole: lookup.value.borehole,
      test_type: lookup.value.test_type,
      reference_depth: Number(lookup.value.depth),
      tolerance: lookup.value.tolerance ? Number(lookup.value.tolerance) : undefined,
      selected_occurrence_ids: selectedIds.value,
      statistic_id: reviewForm.value.statId ? Number(reviewForm.value.statId) : undefined,
    })
    const document = result.document as unknown as EvidenceDocument | undefined
    if (document) {
      evidence.value = document
      reviewForm.value.evidenceId = String(document.id)
      evidencedIds.value = document.selected_occurrence_ids
      adoptedIds.value = [...document.selected_occurrence_ids]
      reviewForm.value.adoptedIds = adoptedIds.value.join(',')
      reviewForm.value.referenceDepth = String(document.reference_depth)
    }
    reviewMessage.value = result.message
    reviewOk.value = result.ok
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '取证单生成失败'
  }
}

function startReview(row: EntryRow) {
  reviewStatId.value = Number(row.id)
  reviewForm.value.statId = String(row.id)
  reviewForm.value.referenceDepth = String(row['参考深度(m)'] ?? lookup.value.depth)
  if (row.status === '已复核') {
    // 已发布统计：按冻结的原始测次核对，不允许替换历史依据。
    reviewForm.value.adoptedIds = String(row['采用测次'] ?? '')
    decision.value = '沿用原组合'
  }
}

async function submitReview() {
  reviewMessage.value = ''
  reviewOk.value = false
  errorMessage.value = ''
  const statId = Number(reviewForm.value.statId)
  const ids = reviewForm.value.adoptedIds
    .split(/[,，、\s]+/)
    .map((part) => Number(part.trim()))
    .filter((value) => Number.isFinite(value) && value > 0)
  try {
    const result = await reviewStat(statId, {
      evidence_id: Number(reviewForm.value.evidenceId),
      adopted_occurrence_ids: ids,
      ...(reviewForm.value.referenceDepth
        ? { reference_depth: Number(reviewForm.value.referenceDepth) } : {}),
    })
    reviewOk.value = result.ok
    reviewMessage.value = result.message
    await loadStats()
    if (result.ok) {
      receipt.value = await getReceipt(statId)
    }
  } catch (error) {
    reviewMessage.value = error instanceof Error ? error.message : '复核失败'
  }
}

async function viewReceipt(statId: number) {
  errorMessage.value = ''
  try {
    receipt.value = await getReceipt(statId)
    if (!receipt.value) {
      errorMessage.value = `统计成果 ${statId} 尚无复核回执`
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执读取失败'
  }
}

async function queryOccurrence(id: number) {
  errorMessage.value = ''
  try {
    occurrenceDetail.value = await getEntry('in_situ_test', id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '原位测试查询失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFields.map((field) => [field, '']))
  showCreate.value = true
}

async function submitCreate() {
  errorMessage.value = ''
  try {
    const result = await createEntry('parameter_stat', createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await loadStats()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  }
}

onMounted(loadStats)
</script>

<style scoped>
.review-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; margin-top: 16px; }
.review-card h3 { margin: 0 0 6px; font-size: 15px; }
.review-hint { color: var(--muted); font-size: 12px; margin: 0 0 10px; }
.review-meta { color: var(--muted); font-size: 12px; margin: 6px 0; }
.lookup-result { margin-top: 10px; }
.reason-cell { font-size: 12px; color: var(--muted); }
.evidence-block { margin-top: 12px; border-top: 1px dashed var(--border); padding-top: 10px; }
.evidence-block h4 { margin: 0 0 6px; }
.evidence-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin: 8px 0; }
.evidence-grid ul { margin: 4px 0 0; padding-left: 18px; font-size: 12px; }
.decision-row { display: flex; gap: 8px; align-items: center; margin: 8px 0; flex-wrap: wrap; }
.receipt-block { margin-top: 14px; border-top: 1px dashed var(--border); padding-top: 10px; }
.occurrence-detail { margin-top: 12px; border-top: 1px dashed var(--border); padding-top: 10px; }
.wide-field { flex: 1; min-width: 240px; }
</style>
