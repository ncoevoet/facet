import type { Size } from '../directives/zoom-math';

/** A picture panel in CSS pixels, with the screen pixels each one covers. */
export interface CanvasBox extends Size {
  dpr: number;
}

export function measureBox(element: HTMLElement): CanvasBox {
  return { width: element.clientWidth, height: element.clientHeight, dpr: window.devicePixelRatio || 1 };
}

export function sameBox(a: CanvasBox | null | undefined, b: CanvasBox | null | undefined): boolean {
  return a?.width === b?.width && a?.height === b?.height && a?.dpr === b?.dpr;
}
