<script setup>
import { ref } from 'vue'
import BenchmarkView from './BenchmarkView.vue'
import ChatView from './ChatView.vue'
import EvaluationView from './EvaluationView.vue'

const activeView = ref('Chat')
const views = ['Chat', 'Evaluation', 'Benchmark']
</script>

<template>
  <header class="site-header">
    <div class="shell header-content">
      <div class="brand">技術文件助手</div>
      <nav aria-label="主要導覽">
        <button
          v-for="view in views"
          :key="view"
          type="button"
          :aria-current="activeView === view ? 'page' : undefined"
          @click="activeView = view"
        >
          {{ view }}
        </button>
      </nav>
    </div>
  </header>

  <main class="shell">
    <ChatView v-show="activeView === 'Chat'" />
    <EvaluationView v-if="activeView === 'Evaluation'" />
    <BenchmarkView v-else-if="activeView === 'Benchmark'" />
  </main>
</template>
