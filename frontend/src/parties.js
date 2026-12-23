import { ref, watch } from 'vue'
import { account, loadAccount } from './account'
import { del, get, patch, post } from './api'

// 저장한 파티. 비회원은 이 브라우저 (localStorage), 회원은 계정 (서버)에 둔다.
// 로그인하면 브라우저에 있던 파티를 계정으로 옮긴다. 못 옮긴 것 (20개가 넘을 때 등)은 브라우저에 그대로 남는다
const KEY = 'partypick.parties'
const API = '/api/v1/saved-parties'
export const MAX_PARTIES = 20
export const parties = ref([])
export const invited = ref([]) // 다른 사람이 나를 파티원으로 넣고 보이게 한 파티 (회원만)
export const partyError = ref('')
// 목록은 추천 화면 아래와 오른쪽 칸 두 곳에 있다. 누른 파티를 wanted에 두면 추천 화면이 열고, 연 파티의 id를 openedId에 둔다
export const wanted = ref(null)
export const openedId = ref(null)
export const starter = ref('') // 홈 첫 화면에서 넣은 내 스팀 ID

function local() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY))
    return Array.isArray(v) ? v : []
  } catch { return [] }
}
const setLocal = (v) => localStorage.setItem(KEY, JSON.stringify(v))

async function load() {
  partyError.value = ''
  if (!account.value) return ([parties.value, invited.value] = [local(), []])
  try {
    for (const p of local().reverse()) { // 오래된 것부터 옮겨야 순서가 그대로다
      try {
        await post(API, p)
        setLocal(local().filter((x) => x.id !== p.id))
      } catch (e) { partyError.value = `이 브라우저의 파티를 다 옮기지 못했어요. ${e.message}` }
    }
    const d = await get(API)
    ;[parties.value, invited.value] = [d.data, d.invited]
  } catch (e) { [parties.value, invited.value, partyError.value] = [[], [], e.message] }
}

// 한 번에 하나씩만 불러온다 (겹치면 같은 파티를 두 번 옮긴다)
let running = Promise.resolve()
export const refreshParties = () => (running = running.then(load))
// 스팀 프로필을 등록하면 초대받은 파티가 생길 수 있어서 그때도 다시 부른다
watch(() => (account.value === undefined ? undefined : account.value && `${account.value.username} ${account.value.steam_profile}`), (who) => {
  if (who === undefined) loadAccount()
  else refreshParties()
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

// change: { name } 또는 { shared } (친구 계정에도 이 결과 보여 주기, 회원만)
export async function changeParty(id, change) {
  if (account.value) await patch(`${API}/${id}`, change)
  else setLocal(local().map((x) => (x.id === id ? { ...x, ...change } : x)))
  parties.value = parties.value.map((x) => (x.id === id ? { ...x, ...change } : x))
}

// 내 파티는 지우고, 초대받은 파티는 내 목록에서만 숨긴다 (서버가 구분한다)
export async function removeParty(p) {
  if (account.value) await del(`${API}/${p.id}`)
  else setLocal(local().filter((x) => x.id !== p.id))
  parties.value = parties.value.filter((x) => x.id !== p.id)
  invited.value = invited.value.filter((x) => x.id !== p.id)
  if (openedId.value === p.id) openedId.value = null
}
