// The clipboard (S0203: Copy diagnostics). The web API; the desktop window (WebKit) allows it during the press that
// asked for it. A refusal, or no clipboard at all, answers false and never throws: the caller then shows the text for
// the user to copy (no "copied" claim it cannot back).

export async function copyText(text: string): Promise<boolean> {
  try {
    // A page that is not a secure context has no clipboard at all (the property is missing, whatever the types say).
    if (!('clipboard' in navigator)) return false
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}
