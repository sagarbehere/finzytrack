// The shell's pure parts (S0175): the sidebar width (CAP-UI-SIDEBAR-RESIZE: 200-500 px, persisted, keyboard
// resizable for INV-33), the page search (pages only until account and transaction search exist), the sidebar's
// roving focus (↑/↓ between the pages, INV-33), and what counts as typing in a field.
import { describe, expect, it } from 'vitest'

import { PAGES, SETTINGS } from '../../../../src/app/shell/pages'
import { matchDashboards, matchPages } from '../../../../src/app/shell/search'
import { rovingIndex } from '../../../../src/components/app/roving'
import {
  clampWidth,
  createSidebarWidth,
  DEFAULT_WIDTH,
  MAX_WIDTH,
  MIN_WIDTH,
  widthAfterKey,
} from '../../../../src/app/shell/sidebarWidth'
import { isTypingTarget } from '../../../../src/components/app/typing'
import type { Storage } from '../../../../src/platform/storage'

const memory = (data: Record<string, unknown> = {}): Storage => ({
  read: (k) => data[k],
  write: (k, v) => {
    data[k] = v
  },
  remove: (k) => {
    data[k] = undefined
  },
})

describe('[CAP-UI-NAV] the pages', () => {
  it("are v0.3's areas in its order with its paths, Query dropped (visual-language §5, S0220), Activity at ⌘7 (S0252), then Settings", () => {
    expect(PAGES.map((p) => [p.label, p.path, p.key])).toEqual([
      ['Dashboards', '/dashboards', '1'],
      ['Import', '/import', '2'],
      ['Transactions', '/transactions', '3'],
      ['Accounts', '/accounts', '4'],
      ['Budgets', '/budgets', '5'],
      ['Investments', '/investments', '6'],
      ['Activity', '/activity', '7'],
      ['AI Assistant', '/assistant', '8'],
    ])
    expect([SETTINGS.label, SETTINGS.path, SETTINGS.key]).toEqual(['Settings', '/settings', ','])
    // Each page has its one line of description for the page header, written without a full stop.
    for (const page of [...PAGES, SETTINGS]) expect(page.description, page.id).toMatch(/^[A-Z][^.]+[^.\s]$/)
  })
})

describe('[CAP-UI-SIDEBAR-RESIZE] the sidebar width', () => {
  it('stays between 200 and 500 px', () => {
    expect([MIN_WIDTH, DEFAULT_WIDTH, MAX_WIDTH]).toEqual([200, 240, 500])
    expect(clampWidth(10)).toBe(200)
    expect(clampWidth(9999)).toBe(500)
    expect(clampWidth(321.6)).toBe(322)
    expect(clampWidth(Number.NaN)).toBe(240)
  })

  it('moves by 16 px with ←/→, to the ends with Home/End, and back to the default with Enter', () => {
    expect(widthAfterKey(240, 'ArrowRight')).toBe(256)
    expect(widthAfterKey(240, 'ArrowLeft')).toBe(224)
    expect(widthAfterKey(205, 'ArrowLeft')).toBe(200)
    expect(widthAfterKey(240, 'Home')).toBe(200)
    expect(widthAfterKey(240, 'End')).toBe(500)
    expect(widthAfterKey(400, 'Enter')).toBe(240)
    expect(widthAfterKey(240, 'a')).toBeNull()
  })

  it('starts from the stored width, keeps a bad one out, and stores only on commit', () => {
    const data: Record<string, unknown> = { 'sidebar-width': 300 }
    const width = createSidebarWidth(memory(data))
    expect(width.px.value).toBe(300)
    width.set(9999)
    expect(width.px.value).toBe(500)
    expect(data['sidebar-width']).toBe(300) // a drag stores on release, not on every move
    width.commit()
    expect(data['sidebar-width']).toBe(500)
    expect(createSidebarWidth(memory({ 'sidebar-width': 'wide' })).px.value).toBe(240)
    expect(createSidebarWidth(memory({ 'sidebar-width': 50 })).px.value).toBe(200)
  })
})

describe('[CAP-UI-GLOBAL-SEARCH] the page search', () => {
  it('finds pages by any part of their name, ignoring case, in sidebar order, Settings included', () => {
    expect(matchPages('budg').map((p) => p.id)).toEqual(['budgets'])
    expect(matchPages('ACC').map((p) => p.id)).toEqual(['accounts'])
    expect(matchPages('in').map((p) => p.id)).toEqual(['investments', 'settings'])
    expect(matchPages('set').map((p) => p.id)).toEqual(['settings'])
    expect(matchPages('act').map((p) => p.id)).toEqual(['transactions', 'activity']) // S0252
    expect(matchPages('  query ').map((p) => p.id)).toEqual([]) // Query left the sidebar (S0220)
    expect(matchPages('nothing like it')).toEqual([])
  })

  it('S2538: finds dashboards by title once something is typed', () => {
    const all = [
      { id: 'y', title: 'Year Summary' },
      { id: 't', title: 'Travel' },
    ]
    expect(matchDashboards(' year', all)).toEqual([{ id: 'y', label: 'Dashboards › Year Summary' }])
    expect(matchDashboards(' ', all)).toEqual([])
  })

  it('lists every page for an empty query', () => {
    expect(matchPages('').length).toBe(9)
  })
})

describe('[INV-33] roving focus in the sidebar', () => {
  it('moves with ↑/↓, wraps at the ends, and jumps with Home/End', () => {
    expect(rovingIndex(0, 'ArrowDown', 8)).toBe(1)
    expect(rovingIndex(7, 'ArrowDown', 8)).toBe(0)
    expect(rovingIndex(0, 'ArrowUp', 8)).toBe(7)
    expect(rovingIndex(3, 'Home', 8)).toBe(0)
    expect(rovingIndex(3, 'End', 8)).toBe(7)
    expect(rovingIndex(3, 'ArrowRight', 8)).toBeNull()
    expect(rovingIndex(3, 'Tab', 8)).toBeNull()
  })
})

describe('[INV-33] typing in a field', () => {
  const el = (html: string): Element => {
    const host = document.createElement('div')
    host.innerHTML = html
    const first = host.firstElementChild
    if (!first) throw new Error('no element')
    return first
  }

  it('is a text input, a text area, a select or editable content', () => {
    for (const html of [
      '<input>',
      '<input type="search">',
      '<input type="text">',
      '<input type="number">',
      '<textarea></textarea>',
      '<select></select>',
      '<div contenteditable="true"></div>',
      '<div role="combobox"></div>',
      '<div role="textbox"></div>',
    ])
      expect(isTypingTarget(el(html)), html).toBe(true)
  })

  it('is not a button, a link, a checkbox or the page', () => {
    for (const html of ['<button></button>', '<a href="/">x</a>', '<input type="checkbox">', '<div></div>'])
      expect(isTypingTarget(el(html)), html).toBe(false)
    expect(isTypingTarget(null)).toBe(false)
  })
})
