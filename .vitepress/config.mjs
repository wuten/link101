import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitepress'
import cjkFriendly from 'markdown-it-cjk-friendly'
import book from './book.config.mjs'
import { readSummary, toSidebar } from './summary.mjs'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const summary = readSummary(root)
const repoUrl = `https://github.com/${book.github}/${book.repo}`

export default defineConfig({
  lang: 'zh-CN',
  title: '链路 101',
  description: '低慢小无人机通信链路入门。无人机通信链路工程师丛书第一卷，免费在线阅读。',
  base: book.base,
  cleanUrls: true,
  lastUpdated: true,
  srcExclude: ['SUMMARY.md', 'LICENSE.md', 'DEPLOY.md', 'code/**', 'tools/**'],
  rewrites: {
    'README.md': 'preface.md',
    ':part(part\\d+)/README.md': ':part/index.md'
  },
  sitemap: { hostname: book.host + book.base },
  head: [
    ['link', { rel: 'icon', type: 'image/svg+xml', href: book.base + 'favicon.svg' }],
    ['meta', { name: 'author', content: book.author }],
    ['meta', { property: 'og:type', content: 'book' }],
    ['meta', { property: 'og:locale', content: 'zh_CN' }]
  ],
  transformPageData(page) {
    page.frontmatter.head ??= []
    page.frontmatter.head.push(['meta', { property: 'og:title', content: `${page.title} | 链路 101` }])
  },
  markdown: {
    image: { lazyLoading: true },
    config(md) {
      // “**……。**这种”之类中文标点后的加粗，标准规则识别不了
      md.use(cjkFriendly)
      // 正文里的 `code/chNN/xxx` 自动链接到仓库；尚未发布的文件保持原样
      const inline = md.renderer.rules.code_inline
      md.renderer.rules.code_inline = (tokens, i, ...rest) => {
        const html = inline(tokens, i, ...rest)
        const p = tokens[i].content
        if (!/^code\/[\w./-]+$/.test(p) || !fs.existsSync(path.join(root, p))) return html
        const kind = fs.statSync(path.join(root, p)).isDirectory() ? 'tree' : 'blob'
        return `<a href="${repoUrl}/${kind}/main/${p}" target="_blank" rel="noreferrer">${html}</a>`
      }
    }
  },
  themeConfig: {
    book: { ...book, repoUrl, summary },
    nav: [
      { text: '目录', link: '/#toc' },
      { text: '速算法则', link: '/appendix/c' },
      { text: '教学机参数', link: '/qihang-1' },
      ...(book.blog ? [{ text: '作者主页', link: book.blog }] : [])
    ],
    sidebar: toSidebar(summary),
    socialLinks: [{ icon: 'github', link: repoUrl }],
    outline: { level: [2, 3], label: '本章内容' },
    docFooter: { prev: '上一页', next: '下一页' },
    lastUpdated: { text: '最后更新', formatOptions: { dateStyle: 'medium' } },
    editLink: {
      pattern: `${repoUrl}/issues/new?title=${encodeURIComponent('勘误：')}:path`,
      text: '报告本页错误'
    },
    footer: {
      message: '文字与图片以 <a href="https://creativecommons.org/licenses/by-nc-nd/4.0/deed.zh-hans">CC BY-NC-ND 4.0</a> 发布，代码以 MIT 发布',
      copyright: `© 2026 ${book.author}`
    },
    returnToTopLabel: '回到顶部', sidebarMenuLabel: '目录', darkModeSwitchLabel: '深色模式',
    lightModeSwitchTitle: '切换到浅色', darkModeSwitchTitle: '切换到深色',
    notFound: { title: '没有这一页', quote: '这一章可能还没有发布，请从目录进入。', linkText: '返回首页' },
    search: {
      provider: 'local',
      options: {
        miniSearch: {
          options: {
            // 中文没有空格：汉字按相邻两字切分，英文和数字按词切分
            tokenize(text) {
              const out = []
              for (const m of text.toLowerCase().matchAll(/[\u4e00-\u9fff]+|[a-z0-9]+(?:[.\-][a-z0-9]+)*/g)) {
                const s = m[0]
                if (s.charCodeAt(0) < 0x4e00 || s.length < 3) out.push(s)
                else for (let i = 0; i < s.length - 1; i++) out.push(s.slice(i, i + 2))
              }
              return out
            }
          },
          searchOptions: { combineWith: 'AND', fuzzy: false, prefix: true, boost: { title: 4, titles: 1, text: 2 } }
        },
        translations: {
          button: { buttonText: '搜索', buttonAriaLabel: '搜索' },
          modal: {
            displayDetails: '显示详细列表', resetButtonTitle: '清除', backButtonTitle: '关闭',
            noResultsText: '没有找到', footer: { selectText: '打开', navigateText: '切换', closeText: '关闭' }
          }
        }
      }
    }
  }
})
