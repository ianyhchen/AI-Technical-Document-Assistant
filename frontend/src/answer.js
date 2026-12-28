let toTraditionalChinese

const citation = /(?<!\w)\[(?:(?:source(?:[ \t]+number)?|來源)[ \t]+)?(\d+(?:[ \t]*[,，、][ \t]*\d+)*)\](?!\()/gi
const citationHeading = /^[ \t]*(?:\\?#{1,6}[ \t]*)?(?:\*\*)?(?:引用來源|參考來源|來源編號|以上資料來源如下|痕[跡迹]|sources?|supporting citations?)(?:\*\*)?[ \t]*[:：]?(?:\*\*)?[ \t]*(?=\[|$)/im

function repeatsExcerpts(text, sources) {
  const blocks = [...text.matchAll(/^[ \t]*\[(\d+)\][ \t]*/gm)]
  if (blocks.length < 2 || blocks[0].index !== 0) return false

  const comparable = (value) => toTraditionalChinese(value)
    .replace(/^#{1,6}[ \t]+.*$/gm, '')
    .replace(/[^\p{L}\p{N}]/gu, '')

  return blocks.every((block, index) => {
    const source = sources[Number(block[1]) - 1]
    if (!source) return false
    let excerpt = text.slice(block.index + block[0].length, blocks[index + 1]?.index).trim()
    const title = toTraditionalChinese(source.citation)
    if (excerpt.startsWith(title + '\n')) excerpt = excerpt.slice(title.length).trimStart()
    return Boolean(excerpt) && comparable(excerpt) === comparable(source.text)
  })
}

export async function presentAnswer(answer, sources) {
  if (!toTraditionalChinese) {
    const { default: OpenCC } = await import('opencc-js/cn2t')
    toTraditionalChinese = OpenCC.Converter({ from: 'cn', to: 'tw' })
  }

  const text = toTraditionalChinese(answer).trim().replace(/^\[(?:answer|回答)\][ \t]*/i, '')
  if (repeatsExcerpts(text, sources)) return { text: '', citedSources: [] }

  const heading = citationHeading.exec(text)
  const body = heading ? text.slice(0, heading.index) : text
  const numbers = new Set()
  const removeCitation = (_, group) => {
    const valid = group.split(/[,，、]/).map(Number).filter((n) => n >= 1 && n <= sources.length)
    for (const n of valid) numbers.add(n)
    return ''
  }
  const prose = body.split(/(```[\s\S]*?```|`[^\n`]+`)/g)
    .map((part, index) => index % 2 ? part : part.replace(citation, removeCitation))
    .join('')
    .replace(/[ \t]+$/gm, '')
    .trim()
  if (heading) text.slice(heading.index + heading[0].length).replace(citation, removeCitation)

  return { text: prose, citedSources: prose ? [...numbers] : [] }
}
