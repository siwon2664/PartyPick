// 추천 이유의 "그룹원 1"을 닉네임으로 바꾸고, 뒤에 붙은 조사를 이름에 맞춘다 (은/는, 과/와 …)
const PAIRS = [['은', '는'], ['이', '가'], ['을', '를'], ['과', '와'], ['이랑', '랑'], ['으로', '로']]
const BLOCK_DIGIT = '013678' // 영 일 삼 육 칠 팔: 받침 있음
const BLOCK_LETTER = 'lmnr' // 엘 엠 엔 알

function lastSound(name) {
  const c = name.trim().slice(-1).toLowerCase()
  const code = c.charCodeAt(0) - 0xac00
  if (code >= 0 && code < 11172) return { block: code % 28 > 0, l: code % 28 === 8 }
  return { block: !!c && (BLOCK_DIGIT + BLOCK_LETTER).includes(c), l: !!c && '178lr'.includes(c) }
}

function josa(name, j) {
  const pair = PAIRS.find((p) => p.includes(j))
  if (!pair) return j ?? ''
  const { block, l } = lastSound(name)
  return pair[block && !(pair[0] === '으로' && l) ? 0 : 1]
}

export function withNames(text, nameOf) {
  return text
    // "그룹원 1, 2" → "그룹원 1, 그룹원 2" ("그룹원 1, 2명"의 2는 그대로)
    .replace(/그룹원\s*\d(?:\s*(?:,|·|와|과|및)\s*\d(?![\d명인시개]))+/g, (m) => m.replace(/그룹원\s*/, '').replace(/\d/g, '그룹원 $&'))
    .replace(/그룹원\s*(\d)(?!\d)(?:(이랑|으로|은|는|이|가|을|를|과|와|랑|로)(?![가-힣]))?/g, (m, n, j) => {
      const name = nameOf(n - 1)
      return name ? name + josa(name, j) : m
    })
}
