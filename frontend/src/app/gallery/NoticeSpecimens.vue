<script setup lang="ts">
// The gallery's notice band and bell (S0207, BL-0331), the states of the notices mock-up the owner picked on
// 2026-12-02 (P1a-P5a): the band with one, three and five notices (P3a: three, then "2 more notices", shown in place),
// the load-errors notice whose Show details opens the dialog of the first 100 errors (P1a; here 120, so it says "the
// first 100 of 120"; no Learn more, P2a), a failed focus check in the server's words (P5a), and the bell's list
// unread, read and empty (P4a; a press opens an entry's details), and the bell button with its popover. S0212: the
// open's drive notices (a USB stick on macOS; a Windows share, both notices, beside the others), in the server's words. Each specimen has its own store and a fixed clock
// (EP-10). Every word, file and number is invented (INV-23).
import { ref } from 'vue'

import type { LedgerErrorsData } from '../../api/schemas'
import { parseUntrustedText } from '../../domain/brands'
import { isApplePlatform } from '../../platform/os'
import { createNotices, type BandNotice, type Notices } from '../notices'
import { driveBandNotices } from '../notices/driveNotices'
import { loadErrorsTitle } from '../notices/ledgerErrors'
import LedgerErrorsDialog from '../shell/LedgerErrorsDialog.vue'
import NoticeBand from '../shell/NoticeBand.vue'
import NotificationsButton from '../shell/NotificationsButton.vue'
import NotificationPanel from '../shell/NotificationPanel.vue'
import NoticeStore from './NoticeStore.vue'

const MESSAGES = [
  "Invalid reference to unknown account 'Assets:Bank:Savings'",
  'Transaction does not balance: (-12.40 USD)',
  "Balance failed for 'Assets:Bank:Checking': expected 4210.55 USD != accumulated 4198.15 USD",
  "Duplicate open directive for 'Liabilities:CreditCard'",
  'Syntax error, unexpected NUMBER',
]
const FILES = ['main.beancount', '2026/03.beancount', '2026/04.beancount', 'prices.beancount']
const TOTAL = 120
const errors: LedgerErrorsData = {
  total: TOTAL,
  errors: Array.from({ length: 100 }, (_, i) => ({
    id: i + 1,
    source_file: parseUntrustedText(`/books/Household/${FILES[i % FILES.length] ?? 'main.beancount'}`),
    line_number: 10 + i * 7,
    message: parseUntrustedText(MESSAGES[i % MESSAGES.length] ?? ''),
    error_type: 'ValidationError',
  })),
}
const detailsOpen = ref(false)

const loadErrors: BandNotice = {
  id: 'load-errors',
  tone: 'warning',
  rank: 'data',
  title: loadErrorsTitle(TOTAL),
  body: 'Finzytrack shows what it could read.',
  action: {
    label: 'Show details',
    run: () => {
      detailsOpen.value = true
    },
  },
}
const failedCheck: BandNotice = {
  id: 'focus-check',
  tone: 'warning',
  rank: 'data',
  title: 'Finzytrack could not show the latest version of your ledger.',
  body: 'Beancount cannot load your ledger (main.beancount). Fix the ledger until bean-check passes, then refresh.',
}
const lost: BandNotice = {
  id: 'lost',
  tone: 'warning',
  rank: 'data',
  title: 'Unsaved changes in Household were lost.',
  body: 'The window was closed or reloaded before they were saved.',
}
const undone = (name: string): BandNotice => ({
  id: `undone-${name}`,
  tone: 'info',
  rank: 'data',
  title: `Finzytrack undid an interrupted save in ${name}.`,
  body: '',
})

function band(list: BandNotice[]): Notices {
  const notices = createNotices(50, () => 0)
  for (const n of list) notices.show(n)
  return notices
}
const one = band([loadErrors])
const three = band([loadErrors, lost, undone('Household')])
const five = band([loadErrors, lost, undone('Household'), undone('Travel'), failedCheck])
const check = band([failedCheck])
// S0212 (BL-0166): the open's drive notices, in the words the server sends (`save_text`, engine-jobs §11)
const DRIVE_WORDS = {
  drive:
    "This drive (for example a USB stick or network share) can't replace files in one safe step. Finzytrack still " +
    'keeps a backup of every save, but if another program changes the same file while Finzytrack is saving it ' +
    "(usually less than a second, longer for a large file or a slow drive), that program's change can be lost. For " +
    "full protection, keep your ledger on your computer's own disk.",
  windows:
    "On Windows, Finzytrack can't replace a file in one safe step. It still keeps a backup of every save, but if " +
    'another program changes the same file while Finzytrack is saving it (usually less than a second, longer for a ' +
    "large file or a slow drive), that program's change can be lost. Close other programs that edit your ledger " +
    'while you save in Finzytrack.',
  share:
    'Your ledger is on a network drive. If the file server crashes or loses power right after a save, that save, or ' +
    'part of it, can be lost, and a file can even go missing. Finzytrack keeps the previous version in its backup on ' +
    "this computer. For full protection, keep your ledger on your computer's own disk.",
}
const usb = band(driveBandNotices('gallery', [{ key: 'save.best_effort_drive', text: DRIVE_WORDS.drive }]))
// Shown in the order the shell's band receives them (the open's answer brings the drive notices, then the load errors
// are read, then a focus check fails); the band puts the data notices first (S0212 fix round 2; owner, 2026-12-03:
// "Data notices first (Recommended)"), so the share's notice folds behind "1 more notice"
const share = band([
  ...driveBandNotices('gallery', [
    { key: 'save.best_effort_windows', text: DRIVE_WORDS.windows },
    { key: 'save.best_effort_share', text: DRIVE_WORDS.share },
  ]),
  loadErrors,
  failedCheck,
])

// 14:20 to 14:32 on an invented day, in the viewer's time zone
const DAY = 1_796_000_000_000
const at = (minute: number) => DAY + minute * 60_000
function bell(read: boolean): Notices {
  let minute = 0
  const notices = createNotices(50, () => at(minute))
  const add = (m: number, n: Parameters<Notices['notify']>[0]) => {
    minute = m
    notices.notify(n)
  }
  add(0, {
    id: 'c',
    tone: 'error',
    title: 'Could not read the transactions.',
    body: 'Try again in a moment.',
    facts: { code: 'ENGINE_UNAVAILABLE', reference: '5c61a0f9' },
  })
  add(1, { id: 's', tone: 'success', title: 'Prices updated' })
  add(11, {
    id: 'b',
    tone: 'warning',
    title: 'Your ledger kept changing while Finzytrack read it.',
    body: 'Wait until it stops, then try again.',
    facts: { code: 'LEDGER_CHANGING', reference: 'b20e4d17' },
  })
  add(12, {
    id: 'a',
    tone: 'error',
    title: 'Could not update the accounts.',
    body: 'Try again. If it happens again, copy the diagnostics and report a problem.',
    facts: { code: 'ENGINE_STOPPED', reference: '7f3a91c2' },
  })
  if (read) notices.markAllRead()
  else {
    notices.markRead('c')
    notices.markRead('s')
  }
  return notices
}
const unread = bell(false)
const read = bell(true)
const empty = createNotices()
const copyKey = isApplePlatform() ? '⌘C' : 'Ctrl+C'
</script>

<template>
  <section aria-labelledby="g-notices" class="flex flex-col gap-4 rounded-xl bg-card p-5 shadow-card md:col-span-2">
    <h3 id="g-notices" class="font-semibold">Notices and the bell</h3>
    <div class="flex flex-col gap-4">
      <section aria-labelledby="g-notices-one" class="overflow-hidden rounded-lg border border-border">
        <h4 id="g-notices-one" class="px-3 py-1.5 text-xs font-semibold text-muted-foreground">
          One notice: the load errors, with Show details
        </h4>
        <NoticeStore :notices="one"><NoticeBand /></NoticeStore>
      </section>
      <section aria-labelledby="g-notices-three" class="overflow-hidden rounded-lg border border-border">
        <h4 id="g-notices-three" class="px-3 py-1.5 text-xs font-semibold text-muted-foreground">Three notices</h4>
        <NoticeStore :notices="three"><NoticeBand /></NoticeStore>
      </section>
      <section aria-labelledby="g-notices-five" class="overflow-hidden rounded-lg border border-border">
        <h4 id="g-notices-five" class="px-3 py-1.5 text-xs font-semibold text-muted-foreground">
          Five notices: three, then "2 more notices"
        </h4>
        <NoticeStore :notices="five"><NoticeBand /></NoticeStore>
      </section>
      <section aria-labelledby="g-notices-usb" class="overflow-hidden rounded-lg border border-border">
        <h4 id="g-notices-usb" class="px-3 py-1.5 text-xs font-semibold text-muted-foreground">
          A ledger on a USB stick (macOS, Linux): saves are best effort
        </h4>
        <NoticeStore :notices="usb"><NoticeBand /></NoticeStore>
      </section>
      <section aria-labelledby="g-notices-share" class="overflow-hidden rounded-lg border border-border">
        <h4 id="g-notices-share" class="px-3 py-1.5 text-xs font-semibold text-muted-foreground">
          A ledger on a Windows network share, with load errors and a failed check: data notices first, then "1 more
          notice"
        </h4>
        <NoticeStore :notices="share"><NoticeBand /></NoticeStore>
      </section>
      <section aria-labelledby="g-notices-check" class="overflow-hidden rounded-lg border border-border">
        <h4 id="g-notices-check" class="px-3 py-1.5 text-xs font-semibold text-muted-foreground">
          A focus check that failed, in the server's words
        </h4>
        <NoticeStore :notices="check"><NoticeBand /></NoticeStore>
      </section>
    </div>
    <div class="grid gap-4 lg:grid-cols-3">
      <section aria-labelledby="g-bell-unread" class="overflow-hidden rounded-xl bg-popover shadow-card">
        <h4 id="g-bell-unread" class="px-3 pt-2 text-xs font-semibold text-muted-foreground">The bell: 2 unread</h4>
        <NoticeStore :notices="unread"><NotificationPanel /></NoticeStore>
      </section>
      <section aria-labelledby="g-bell-read" class="overflow-hidden rounded-xl bg-popover shadow-card">
        <h4 id="g-bell-read" class="px-3 pt-2 text-xs font-semibold text-muted-foreground">The bell: all read</h4>
        <NoticeStore :notices="read"><NotificationPanel /></NoticeStore>
      </section>
      <section aria-labelledby="g-bell-empty" class="overflow-hidden rounded-xl bg-popover shadow-card">
        <h4 id="g-bell-empty" class="px-3 pt-2 text-xs font-semibold text-muted-foreground">The bell: empty</h4>
        <NoticeStore :notices="empty"><NotificationPanel /></NoticeStore>
      </section>
    </div>
    <section aria-labelledby="g-bell-button" class="flex items-center gap-3">
      <h4 id="g-bell-button" class="text-xs font-semibold text-muted-foreground">The bell as the top bar has it</h4>
      <NoticeStore :notices="unread"><NotificationsButton /></NoticeStore>
    </section>
    <LedgerErrorsDialog v-model:open="detailsOpen" :errors="errors" workspace="Household" :copy-key="copyKey" />
  </section>
</template>
