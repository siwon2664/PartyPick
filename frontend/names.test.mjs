// node frontend/names.test.mjs
import assert from 'node:assert'
import { withNames } from './src/names.js'

const w = (t) => withNames(t, (i) => ['siwon2664', '박상범', 'DDD', '칠'][i])
assert.equal(w('그룹원 1은 전략을, 그룹원 2가 액션을 좋아해요'), 'siwon2664는 전략을, 박상범이 액션을 좋아해요')
assert.equal(w('그룹원 1과 그룹원 2의 취향'), 'siwon2664와 박상범의 취향')
assert.equal(w('그룹원 1, 2, 3 모두'), 'siwon2664, 박상범, DDD 모두')
assert.equal(w('그룹원 4으로 그룹원 2에게'), '칠로 박상범에게')
assert.equal(w('그룹원 9와 그룹원 모두, 그룹원 1, 2명이'), '그룹원 9와 그룹원 모두, siwon2664, 2명이')
console.log('ok')
