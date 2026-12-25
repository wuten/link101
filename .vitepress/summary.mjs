// 读 SUMMARY.md 生成侧栏：文件存在的章节可点击，不存在的显示为“待发布”
import fs from 'node:fs'
import path from 'node:path'

export function readSummary(root) {
  const front = [], parts = []
  let part = null
  for (const line of fs.readFileSync(path.join(root, 'SUMMARY.md'), 'utf8').split('\n')) {
    const h = line.match(/^##\s+(.+)$/)
    if (h) { part = { text: h[1].trim(), items: [] }; parts.push(part); continue }
    const m = line.match(/^(\s*)\*\s+\[(.+?)\]\((.+?)\)/)
    if (!m) continue
    const [, , text, file] = m
    const released = fs.existsSync(path.join(root, file))
    const link = '/' + file.replace(/README\.md$/, file === 'README.md' ? 'preface' : '').replace(/\.md$/, '')
    const item = { text, file, released, link }
    if (!part) front.push(item)
    else if (/README\.md$/.test(file)) part.link = released ? link : null
    else part.items.push(item)
  }
  return { front, parts }
}

export function toSidebar({ front, parts }) {
  const one = i => i.released ? { text: i.text, link: i.link }
    : { text: `<span class="unreleased">${i.text}<small>待发布</small></span>` }
  return [
    { text: '开始', items: front.map(one) },
    ...parts.map(p => ({
      text: p.text,
      collapsed: !p.items.some(i => i.released),
      ...(p.link ? { link: p.link } : {}),
      items: p.items.map(one)
    }))
  ]
}
