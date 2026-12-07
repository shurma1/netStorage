import { useSyncExternalStore } from "react"

const mobileWidth = "(width < 48rem)"

function subscribe(onChange: () => void) {
  const media = window.matchMedia(mobileWidth)
  media.addEventListener("change", onChange)
  return () => media.removeEventListener("change", onChange)
}

function isMobile() {
  return window.matchMedia(mobileWidth).matches
}

export function useIsMobile() {
  return useSyncExternalStore(subscribe, isMobile, () => false)
}
