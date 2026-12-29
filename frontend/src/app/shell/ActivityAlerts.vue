<script setup lang="ts">
// The open workspace's Activity alerts in the band and the bell (S0257; S-U2 Part A "The band and the bell", board 1;
// CAP-NOTIFY-SERVER, CAP-NOTIFY-PANEL): one per open, as the shell mounts it keyed by the workspace (INV-28), drawing
// `features/activity`'s view (`useActivityAlerts`).
// - **The band:** one data notice with "Review" and **no Dismiss** (the design's decision: it leaves when the change is
//   reviewed or a person undoes it, one key away (an AI's undo leaves it: S0310, BL-0525); a Dismiss would hide a
//   broken balance that is still broken). Review opens the
//   change's own page when the line tells of one change (S0263, BL-0448), else Activity filtered to the changes that
//   broke a reconciled balance and are not reviewed. Withdrawn when the view has
//   no line (none left, or the read failed) and when the open ends.
// - **The bell:** one entry per change, notified the first time this open sees it, never again (a repeat would mark it
//   unread); it stays as the history (the shell clears the bell at a switch, as for every entry).
// - **A failed read** (S1027, the UX red team's UX-2; owner, 2026-12-19: "Neutral line"): a line of its own in the band,
//   "Couldn’t check for AI changes that need a look." with Retry, neutral (`info`), ranked with the data notices, no
//   Dismiss; it leaves once a read answers. The bell is told once per failure (not at each retry that fails again).
//   The alert line is never shown with it: the view of a failed read is empty (nothing from an older read).
import { onScopeDispose, watch } from 'vue'
import { useRouter } from 'vue-router'

import { changeRoute, REVIEW_QUERY, useActivityAlerts } from '../../features/activity'
import { useNotices } from '../notices'

const props = defineProps<{
  /** The open workspace's registry key. */
  ws: string
}>()
const notices = useNotices()
const router = useRouter()
const alerts = useActivityAlerts(props.ws)
const view = alerts.view
const id = `activity-alerts:${props.ws}`
const failedId = `activity-alerts-unread:${props.ws}`
const told = new Set<string>()
/** The failure line's words (S1027; owner, 2026-12-19: "Neutral line"). */
const CANNOT_CHECK = 'Couldn’t check for AI changes that need a look.'

watch(
  alerts.failed,
  (failed, was) => {
    if (!failed) {
      notices.withdraw(failedId)
      return
    }
    notices.show({
      id: failedId,
      tone: 'info',
      rank: 'data',
      title: CANNOT_CHECK,
      body: '',
      dismissible: false,
      action: {
        label: 'Retry',
        run: () => {
          alerts.retry()
        },
      },
    })
    if (was !== true) notices.notify({ id: failedId, tone: 'info', title: CANNOT_CHECK })
  },
  { immediate: true },
)

watch(
  view,
  (v) => {
    if (v.band === null) notices.withdraw(id)
    else
      notices.show({
        id,
        tone: 'warning',
        rank: 'data',
        title: v.band.title,
        body: v.band.body,
        dismissible: false,
        action: {
          label: 'Review',
          run: () => {
            const one = v.band?.changeId ?? null
            void router.push(
              one === null
                ? { path: `/w/${props.ws}/activity`, query: { ...REVIEW_QUERY } }
                : changeRoute(props.ws, one),
            )
          },
        },
      })
    for (const e of v.entries) {
      if (told.has(e.changeId)) continue
      told.add(e.changeId)
      notices.notify({ id: `${id}:${e.changeId}`, tone: 'warning', title: e.title, body: e.body })
    }
  },
  { immediate: true },
)
onScopeDispose(() => {
  notices.withdraw(id)
  notices.withdraw(failedId)
})
</script>

<template>
  <span hidden />
</template>
