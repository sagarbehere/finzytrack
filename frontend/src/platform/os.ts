// Which shortcut key the platform uses (INV-33; the board `Shortcuts.dc.html`: "On Windows and Linux, Ctrl instead of
// ⌘"). Apple systems use ⌘; every other system Ctrl.

interface NavigatorLike {
  platform?: string
  userAgentData?: { platform?: string }
}

export function isApplePlatform(nav: NavigatorLike = navigator): boolean {
  const name = nav.userAgentData?.platform ?? nav.platform ?? ''
  return /mac|iphone|ipad|ipod/i.test(name)
}

interface AgentLike extends NavigatorLike {
  userAgent?: string
}

/** The system's family, from a closed list (Copy diagnostics, S0203: never the version or the machine's name). */
export function systemName(nav: AgentLike = navigator): 'macOS' | 'Windows' | 'Linux' | 'another system' {
  const name = `${nav.userAgentData?.platform ?? nav.platform ?? ''} ${nav.userAgent ?? ''}`
  if (/mac/i.test(name)) return 'macOS'
  if (/win/i.test(name)) return 'Windows'
  if (/linux|x11/i.test(name)) return 'Linux'
  return 'another system'
}

/** The window's browser engine, from a closed list (Copy diagnostics, S0203). */
export function windowEngine(nav: AgentLike = navigator): 'Chromium' | 'Gecko' | 'WebKit' | 'another engine' {
  const agent = nav.userAgent ?? ''
  if (/Chrom(e|ium)\//.test(agent) || /Edg\//.test(agent)) return 'Chromium'
  if (/Firefox\//.test(agent)) return 'Gecko'
  if (/AppleWebKit\//.test(agent)) return 'WebKit'
  return 'another engine'
}
