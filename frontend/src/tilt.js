// v-tilt: 마우스를 따라 카드가 3D로 살짝 기울고 빛이 지나간다 (포켓몬 홀로 카드 느낌).
// 터치 화면이나 '동작 줄이기'를 켠 사람에게는 붙이지 않는다
const off = matchMedia('(hover: none), (prefers-reduced-motion: reduce)')
const MAX = 12 // 최대 기울기 (도)

export default {
  mounted(el, binding) {
    if (off.matches || binding.value === false) return   // v-tilt="false"면 붙이지 않는다
    el.classList.add('tilt')
    el.addEventListener('pointermove', (e) => {
      const r = el.getBoundingClientRect()
      const x = (e.clientX - r.left) / r.width
      const y = (e.clientY - r.top) / r.height
      el.style.setProperty('--rx', `${(0.5 - y) * MAX}deg`)
      el.style.setProperty('--ry', `${(x - 0.5) * MAX}deg`)
      el.style.setProperty('--mx', `${x * 100}%`)
      el.style.setProperty('--my', `${y * 100}%`)
    })
    el.addEventListener('pointerleave', () => ['--rx', '--ry'].forEach((k) => el.style.removeProperty(k)))
  },
}
