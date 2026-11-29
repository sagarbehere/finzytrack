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
