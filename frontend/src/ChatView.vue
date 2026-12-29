<script setup>
import { ref } from 'vue'
import { presentAnswer } from './answer.js'
import { generateAnswer, searchDocuments, uploadDocument } from './api.js'

const file = ref(null)
const upload = ref({ state: 'idle', message: '' })
const draft = ref('')
const chatState = ref('idle')
const chatError = ref('')
const result = ref(null)
function selectFile(event) {
  file.value = event.target.files[0] ?? null
  upload.value = { state: 'idle', message: '' }
}

async function submitUpload() {
  if (!file.value || upload.value.state === 'loading') return
  upload.value = { state: 'loading', message: '正在匯入並建立索引…' }
  try {
    const document = await uploadDocument(file.value)
    upload.value = {
      state: 'success',
      message: `已匯入 ${document.filename}，建立 ${document.chunk_count} 個片段。`,
    }
  } catch (error) {
    upload.value = { state: 'error', message: `匯入失敗：${error.message}` }
  }
}

async function submitQuestion() {
  const question = draft.value.trim()
  if (!question || chatState.value === 'searching' || chatState.value === 'generating') return
  result.value = null
  chatError.value = ''
  chatState.value = 'searching'

  try {
    const sources = await searchDocuments(question)
    if (!sources.length) {
      chatState.value = 'empty'
      return
    }

    chatState.value = 'generating'
    const { answer, citation_numbers } = await generateAnswer(question, sources)
    const { text, citedSources } = await presentAnswer(answer, sources, citation_numbers)
    result.value = { question, answer: text, citedSources, sources }
    chatState.value = 'success'
  } catch (error) {
    const step = chatState.value === 'searching' ? '搜尋' : '生成'
    chatError.value = `${step}失敗：${error.message}`
    chatState.value = 'error'
  }
}
</script>

<template>
  <section>
    <h1>文件問答</h1>
    <div class="chat-layout">
      <section class="panel">
        <h2>上傳文件</h2>
        <form @submit.prevent="submitUpload">
          <label for="source-file">選擇 Markdown、TXT 或 PDF</label>
          <input
            id="source-file"
            type="file"
            accept=".md,.txt,.pdf"
            :disabled="upload.state === 'loading'"
            @change="selectFile"
          >
          <button class="primary" :disabled="!file || upload.state === 'loading'">
            建立索引
          </button>
        </form>
        <p v-if="upload.state === 'error'" class="notice error" role="alert">{{ upload.message }}</p>
        <p v-else-if="upload.message" class="notice" role="status">{{ upload.message }}</p>
      </section>

      <section class="panel">
        <h2>詢問文件</h2>
        <form @submit.prevent="submitQuestion">
          <label for="question">問題</label>
          <textarea id="question" v-model="draft" rows="3" placeholder="例如：如何確認服務已上線？" />
          <button
            class="primary"
            :disabled="!draft.trim() || chatState === 'searching' || chatState === 'generating'"
          >
            送出問題
          </button>
        </form>

        <p v-if="chatState === 'searching'" class="notice" role="status">正在搜尋來源…</p>
        <p v-else-if="chatState === 'generating'" class="notice" role="status">正在根據來源生成回答…</p>
        <p v-else-if="chatState === 'error'" class="notice error" role="alert">{{ chatError }}</p>
        <p v-else-if="chatState === 'empty'" class="notice empty" role="status">
          沒有找到來源片段。請先匯入文件，或試著調整問題。
        </p>
        <p v-else-if="chatState === 'idle'" class="notice empty">送出問題後，回答與來源會顯示在這裡。</p>

        <div v-if="result" class="result" aria-live="polite">
          <section class="question-block" aria-labelledby="submitted-question">
            <h3 id="submitted-question">你的問題</h3>
            <p class="passage">{{ result.question }}</p>
          </section>
          <section class="answer-block" aria-labelledby="model-answer">
            <h3 id="model-answer">模型回答</h3>
            <p v-if="result.answer" class="passage">{{ result.answer }}</p>
            <p v-else class="empty">模型只回傳了來源內容。你可以查看下方原文，或調整問題後再試。</p>
            <footer v-if="result.answer" class="answer-citations">
              <template v-if="result.citedSources.length">
                <strong>引用來源</strong>
                <ul>
                  <li v-for="number in result.citedSources" :key="number">
                    [{{ number }}] {{ result.sources[number - 1].citation }}
                  </li>
                </ul>
              </template>
              <template v-else-if="result.sources.length === 1">
                <strong>本次提供給模型的來源</strong>
                <ul><li>[1] {{ result.sources[0].citation }}</li></ul>
              </template>
              <span v-else>模型未標註引用。</span>
            </footer>
          </section>
          <section class="source-block" aria-labelledby="reference-sources">
            <h3 id="reference-sources">參考來源</h3>
            <p class="empty">點開下列來源，可查看本次提供給模型的原文。</p>
            <ol class="sources" role="list">
              <li v-for="(source, index) in result.sources" :key="source.chunk_id">
                <details>
                  <summary><strong>[{{ index + 1 }}]</strong> {{ source.citation }}</summary>
                  <p class="passage source-text">{{ source.text }}</p>
                </details>
              </li>
            </ol>
          </section>
        </div>
      </section>
    </div>
  </section>
</template>
