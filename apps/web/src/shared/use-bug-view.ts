import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

export function useBugView() {
  const route = useRoute()
  const router = useRouter()
  const selectedBugId = ref<number | null>(null)
  const viewOpen = ref(false)

  watch(() => route.query.bug, (value, previous) => {
    const id = typeof value === 'string' && /^[1-9]\d*$/.test(value) ? Number(value) : 0
    if (id && Number.isSafeInteger(id)) {
      selectedBugId.value = id
      viewOpen.value = true
    }
    else if (previous) {
      viewOpen.value = false
    }
  }, { immediate: true })

  watch(viewOpen, (open) => {
    if (!open && route.query.bug === String(selectedBugId.value))
      void router.replace({ query: { ...route.query, bug: undefined }, hash: route.hash })
  })

  return { selectedBugId, viewOpen }
}
