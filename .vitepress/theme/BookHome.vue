<script setup>
import { computed } from 'vue'
import { useData, withBase } from 'vitepress'
const { theme } = useData()
const book = theme.value.book
const chapters = computed(() => book.summary.parts.filter(p => /^第/.test(p.text)))
const appendix = computed(() => book.summary.parts.find(p => p.text === '附录'))
const split = t => { const m = t.match(/^(第 \d+ 章|附录 [A-Z])\s+(.+)$/); return m ? [m[1], m[2]] : ['', t] }
</script>

<template>
  <div class="book">
    <header>
      <p class="series">无人机通信链路工程师丛书 · 第一卷</p>
      <h1>链路 101</h1>
      <p class="sub">低慢小无人机通信链路入门</p>
      <p class="series">{{ book.author }} 著</p>
      <p class="lead">一架无人机能飞多远，为什么会断链，该从哪里改起。用对数和一张链路预算表，把这三个问题算清楚。每章配一个能动手做的实验。</p>
      <p class="act">
        <a class="go" :href="withBase('/part1/ch01')">从第 1 章开始读</a>
        <a :href="withBase('/preface')">前言</a>
        <a :href="book.repoUrl">配套代码</a>
      </p>
    </header>

    <section id="toc">
      <h2>目录</h2>
      <div v-for="p in chapters" :key="p.text" class="part">
        <h3>{{ p.text }}</h3>
        <ol>
          <li v-for="c in p.items" :key="c.text">
            <a v-if="c.released" :href="withBase(c.link)"><b>{{ split(c.text)[0] }}</b><span>{{ split(c.text)[1] }}</span></a>
            <div v-else><b>{{ split(c.text)[0] }}</b><span>{{ split(c.text)[1] }}</span><small>待发布</small></div>
          </li>
        </ol>
      </div>
      <div v-if="appendix" class="part">
        <h3>附录</h3>
        <ol>
          <li v-for="c in appendix.items" :key="c.text">
            <a v-if="c.released" :href="withBase(c.link)"><b>{{ split(c.text)[0] }}</b><span>{{ split(c.text)[1] }}</span></a>
          </li>
        </ol>
      </div>
    </section>
  </div>
</template>

<style scoped>
.book { max-width: 880px; margin: 0 auto; padding: 72px 24px 48px; }
.series { color: var(--vp-c-text-2); font-size: 15px; }
h1 { font-size: clamp(48px, 9vw, 84px); line-height: 1.1; font-weight: 700; margin: 10px 0 6px; }
.sub { font-size: clamp(20px, 3.4vw, 28px); line-height: 1.4; font-weight: 500; }
.lead { max-width: 36em; margin-top: 22px; font-size: 17px; line-height: 1.85; color: var(--vp-c-text-2); }
.act { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 26px; margin-top: 30px; }
.act a { color: var(--vp-c-brand-1); font-weight: 500; padding: 8px 0; }
.act a:hover { text-decoration: underline; text-underline-offset: 4px; }
.act .go { background: var(--vp-c-brand-3); color: #fff; padding: 10px 22px; border-radius: 6px; }
.act .go:hover { background: var(--vp-c-brand-2); text-decoration: none; }
#toc { margin-top: 76px; scroll-margin-top: 80px; }
h2 { font-size: 26px; font-weight: 700; margin-bottom: 8px; }
.part { display: grid; grid-template-columns: 220px 1fr; gap: 0 28px; padding: 22px 0; border-top: 1px solid var(--vp-c-divider); }
h3 { font-size: 16px; font-weight: 600; line-height: 1.6; padding-top: 8px; }
ol { list-style: none; margin: 0; padding: 0; }
li > * { display: flex; align-items: baseline; gap: 14px; padding: 8px 0; line-height: 1.6; }
b { flex: 0 0 5em; font-weight: 400; color: var(--vp-c-text-2); font-variant-numeric: tabular-nums; }
li a span { font-weight: 500; }
li a:hover span { color: var(--vp-c-brand-1); text-decoration: underline; text-underline-offset: 4px; }
li div { color: var(--vp-c-text-2); }
small { margin-left: auto; font-size: 13px; white-space: nowrap; }
@media (max-width: 640px) { .book { padding-top: 44px; } #toc { margin-top: 52px; } .part { grid-template-columns: 1fr; } }
</style>
