import { ref, watch } from 'vue'
import { account, loadAccount } from './account'
import { del, get, patch, post } from './api'

// 저장한 파티. 비회원은 이 브라우저 (localStorage), 회원은 계정 (서버)에 둔다.
// 로그인하면 브라우저에 있던 파티를 계정으로 옮긴다. 못 옮긴 것 (20개가 넘을 때 등)은 브라우저에 그대로 남는다
const KEY = 'partypick.parties'
const API = '/api/v1/saved-parties'
export const MAX_PARTIES = 20
export const parties = ref([])
export const partyError = ref('')
// 목록은 추천 화면 아래와 오른쪽 칸 두 곳에 있다. 누른 파티를 wanted에 두면 추천 화면이 열고, 연 파티의 id를 openedId에 둔다
export const wanted = ref(null)
export const openedId = ref(null)

function local() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY))
    return Array.isArray(v) ? v : []
  } catch { return [] }
}
const setLocal = (v) => localStorage.setItem(KEY, JSON.stringify(v))

async function load() {
  partyError.value = ''
  if (!account.value) return (parties.value = local())
  parties.value = []
  try {
    for (const p of local().reverse()) { // 오래된 것부터 옮겨야 순서가 그대로다
      try {
        await post(API, p)
        setLocal(local().filter((x) => x.id !== p.id))
      } catch (e) { partyError.value = `이 브라우저의 파티를 다 옮기지 못했어요. ${e.message}` }
    }
    parties.value = (await get(API)).data
  } catch (e) { partyError.value = e.message }
}

// 한 번에 하나씩만 불러온다 (겹치면 같은 파티를 두 번 옮긴다)
let running = Promise.resolve()
watch(() => (account.value === undefined ? undefined : account.value?.username ?? null), (who) => {
  if (who === undefined) loadAccount()
  else running = running.then(load)
}, { immediate: true })

export async function saveParty(p) {
  if (account.value) {
    const { data } = await post(API, p)
    parties.value = [data, ...parties.value]
    return data
  }
  const list = local()
  if (list.length >= MAX_PARTIES) throw new Error(`파티는 ${MAX_PARTIES}개까지 저장할 수 있어요. 안 쓰는 파티를 지워 주세요`)
  setLocal([{ ...p, id: `${Date.now()}` }, ...list])
  parties.value = local()
  return parties.value[0]
}

export async function renameParty(id, name) {
  if (account.value) await patch(`${API}/${id}`, { name })
  else setLocal(local().map((x) => (x.id === id ? { ...x, name } : x)))
  parties.value = parties.value.map((x) => (x.id === id ? { ...x, name } : x))
}

export async function removeParty(p) {
  if (account.value) await del(`${API}/${p.id}`)
  else setLocal(local().filter((x) => x.id !== p.id))
  parties.value = parties.value.filter((x) => x.id !== p.id)
  if (openedId.value === p.id) openedId.value = null
}
