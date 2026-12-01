// The popup layer (L9.M-6; S0200; visual-language §15). A popup (a tooltip, later a help popover) is drawn in the
// layer of the landmark or dialog it belongs to: one element (`data-slot="ft-popups"`) that the landmark or dialog gives,
// outside any scroller inside it. So the popup stays inside its landmark (axe's `region` rule) and inside its dialog
// (a modal dialog hides and blocks everything outside it), and no scroller or transformed card clips it. Reka's
// popper places it with `position: fixed`, which escapes an `overflow` ancestor unless that ancestor or one inside it
// makes a containing block (a `transform`, `filter` or `contain`): the M7 dashboard grid places its cards with a
// transform and clips them.
// The nearest layer is found through the component tree (`inject`), so every dialog gives its own: a dialog opened from
// `main` is drawn at the end of the page, and its popups must not be sent back into `main`. With no layer given, a
// popup is drawn in place.
import { inject, provide, type InjectionKey, type Ref } from 'vue'

const layerKey: InjectionKey<Readonly<Ref<HTMLElement | null>>> = Symbol('ft-popup-layer')

export function providePopupLayer(layer: Readonly<Ref<HTMLElement | null>>): void {
  provide(layerKey, layer)
}

/** The element of the nearest popup layer, or null (draw in place) when none is given or it is not mounted yet. */
export function usePopupLayer(): Readonly<Ref<HTMLElement | null>> | null {
  return inject(layerKey, null)
}
