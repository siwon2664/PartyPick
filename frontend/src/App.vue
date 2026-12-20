<template>
  <main>
    <header>
      <h1>파티픽</h1>
      <nav>
        <RouterLink to="/">홈</RouterLink>
        <RouterLink to="/party">파티 추천</RouterLink>
        <RouterLink to="/me">내 추천</RouterLink>
        <RouterLink to="/trends">트렌드</RouterLink>
      </nav>
    </header>
    <RouterView />
  </main>
</template>
