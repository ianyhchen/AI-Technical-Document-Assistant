<script setup>
import { computed, onMounted, ref } from 'vue'
import { loadBenchmark } from './api.js'

const report = ref(null)
const state = ref('loading')
const errorMessage = ref('')
const inputTokens = ref(1024)
const rows = computed(() =>
  (report.value?.summary ?? []).filter(row => row.input_tokens === inputTokens.value),
)

function format(value, digits = 1) {
  return Number.isFinite(value) ? value.toFixed(digits) : '—'
}

async function refresh() {
  state.value = 'loading'
  errorMessage.value = ''
  try {
    report.value = await loadBenchmark()
    const lengths = report.value.settings.input_lengths
    if (!lengths.includes(inputTokens.value)) inputTokens.value = lengths[0]
    state.value = report.value.summary.length ? 'ready' : 'empty'
  } catch (error) {
    state.value = error.status === 404 ? 'empty' : 'error'
    errorMessage.value = error.message
  }
}

onMounted(refresh)
</script>

<template>
  <section>
    <h1>推論基準</h1>
    <div class="panel">
      <p v-if="state === 'loading'" class="notice" role="status">正在讀取推論報告…</p>
      <div v-else-if="state === 'error'">
        <p class="notice error" role="alert">{{ errorMessage }}</p>
        <button type="button" @click="refresh">重新讀取</button>
      </div>
      <div v-else-if="state === 'empty'" class="empty">
        <p>目前沒有可讀取的推論報告。</p>
        <button type="button" @click="refresh">重新讀取</button>
      </div>
      <template v-else>
        <div class="evaluation-header">
          <p>{{ report.settings.runtime }} {{ report.settings.runtime_version }} · {{ report.settings.model }}</p>
          <label for="benchmark-input">
            輸入 tokens
            <select id="benchmark-input" v-model.number="inputTokens">
              <option v-for="length in report.settings.input_lengths" :key="length" :value="length">
                {{ length }}
              </option>
            </select>
          </label>
        </div>
        <p v-if="!report.complete" class="notice" role="status">本次量測尚未完成。</p>
        <div v-if="rows.length" class="table-wrap">
          <table>
            <caption>輸入 {{ inputTokens }} tokens 的冷暖請求</caption>
            <thead>
              <tr>
                <th scope="col">並行</th>
                <th scope="col">狀態</th>
                <th scope="col">成功／請求</th>
                <th scope="col">TTFT p50（ms）</th>
                <th scope="col">TTFT p95（ms）</th>
                <th scope="col">TPOT p50（ms/token）</th>
                <th scope="col">整組輸出 tokens/s</th>
                <th scope="col">錯誤率</th>
                <th scope="col">Ollama GPU 配置（GiB）</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.concurrency + row.state">
                <th scope="row">{{ row.concurrency }}</th>
                <td>{{ row.state === 'cold' ? '冷啟動' : '已載入' }}</td>
                <td>{{ row.successful }} / {{ row.requests }}</td>
                <td>{{ format(row.ttft_ms.p50, 0) }}</td>
                <td>{{ format(row.ttft_ms.p95, 0) }}</td>
                <td>{{ format(row.tpot_ms.p50) }}</td>
                <td>{{ format(row.system_output_tokens_per_second) }}</td>
                <td>{{ format(row.error_rate * 100) }}%</td>
                <td>{{ format(row.ollama_size_vram_bytes_max === null ? null : row.ollama_size_vram_bytes_max / 2 ** 30, 2) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="empty">此輸入長度目前沒有量測結果。</p>
      </template>
    </div>
  </section>
</template>
