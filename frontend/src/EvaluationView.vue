<script setup>
import { computed, onMounted, ref } from 'vue'
import { loadEvaluation } from './api.js'

const report = ref(null)
const state = ref('loading')
const errorMessage = ref('')
const selectedK = ref(3)
const strategies = [
  ['dense', 'Dense'],
  ['bm25', 'BM25'],
  ['hybrid', 'Hybrid RRF'],
  ['hybrid_rerank', 'Hybrid + Cross-Encoder'],
]
const rows = computed(() =>
  strategies.flatMap(([key, label]) => {
    const metrics = report.value?.metrics?.[key]?.[selectedK.value]
    return metrics ? [{ label, metrics }] : []
  }),
)

async function refresh() {
  state.value = 'loading'
  errorMessage.value = ''
  try {
    report.value = await loadEvaluation()
    const options = report.value?.settings?.top_k ?? []
    if (!options.includes(selectedK.value)) selectedK.value = options[0]
    state.value = 'ready'
  } catch (error) {
    if (error.status === 404) {
      state.value = 'empty'
    } else {
      errorMessage.value = error.message
      state.value = 'error'
    }
  }
}

onMounted(refresh)
</script>

<template>
  <section>
    <h1>檢索評估</h1>
    <div class="panel">
      <p v-if="state === 'loading'" class="notice" role="status">正在讀取評估報告…</p>
      <div v-else-if="state === 'error'">
        <p class="notice error" role="alert">{{ errorMessage }}</p>
        <button class="primary" type="button" @click="refresh">重新讀取</button>
      </div>
      <div v-else-if="state === 'empty'" class="empty">
        <p>目前沒有可讀取的評估報告。</p>
        <button type="button" @click="refresh">重新讀取</button>
      </div>
      <template v-else>
        <div class="evaluation-header">
          <p v-if="report?.settings?.question_count" class="empty">
            {{ report.settings.question_count }} 題 · {{ report.settings.document_count }} 份文件
          </p>
          <label v-if="report?.settings?.top_k?.length" for="top-k">
            評估 K
            <select id="top-k" v-model.number="selectedK">
              <option v-for="k in report.settings.top_k" :key="k" :value="k">{{ k }}</option>
            </select>
          </label>
        </div>
        <div v-if="rows.length" class="table-wrap">
          <table>
            <caption>四種檢索策略的實測指標</caption>
            <thead>
              <tr>
                <th scope="col">策略</th>
                <th scope="col">Hit Rate@{{ selectedK }}</th>
                <th scope="col">Recall@{{ selectedK }}</th>
                <th scope="col">MRR@{{ selectedK }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.label">
                <th scope="row">{{ row.label }}</th>
                <td>{{ row.metrics.hit_rate.toFixed(4) }}</td>
                <td>{{ row.metrics.recall.toFixed(4) }}</td>
                <td>{{ row.metrics.mrr.toFixed(4) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="empty">目前沒有這個 K 的指標。</p>
      </template>
    </div>
  </section>
</template>
