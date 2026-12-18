import { createContext, useContext, useEffect, useState } from "react"
import { createPortal } from "react-dom"
import { useApi } from "@/lib/profile"

const SlotContext = createContext(null)

export function SlotProvider({ children }) {
  const [el, setEl] = useState(null)
  const [tone, setTone] = useState("ink")
  return <SlotContext.Provider value={{ el, setEl, tone, setTone }}>{children}</SlotContext.Provider>
}

export const useSlot = () => useContext(SlotContext)

// Renders children into the left side panel of the shell.
export function SideSlot({ tone = "ink", children }) {
  const slot = useSlot()
  const setTone = slot.setTone
  useEffect(() => { setTone(tone); return () => setTone("ink") }, [tone, setTone])
  return slot.el ? createPortal(children, slot.el) : null
}

export function SideTitle({ children, testId = "side-title" }) {
  return (
    <>
      <h2 className="loc-title" data-testid={testId}>{children}</h2>
      <div className="loc-rule" aria-hidden="true" />
    </>
  )
}

export const songKey = (title, artist) => `${(artist || "").toLowerCase().replace(/[^a-z0-9]/g, "")}|${(title || "").toLowerCase().replace(/[^a-z0-9]/g, "")}`

export function songPath(s) {
  const p = new URLSearchParams({ title: s.title || "", artist: s.artist || s.artist_name || "" })
  if (s.track_id || s.kind === "track") p.set("track", s.track_id || s.ref_id || s.id)
  return `/song?${p}`
}

const covers = new Map()
export function useCover(title, artist, initial = "") {
  const api = useApi()
  const key = songKey(title, artist)
  const [cover, setCover] = useState(initial || covers.get(key) || "")
  useEffect(() => {
    if (initial || !title) return
    if (covers.has(key)) return setCover(covers.get(key))
    let alive = true
    api(`/songs/cover?title=${encodeURIComponent(title)}&artist=${encodeURIComponent(artist || "")}`).then((r) => r.json())
      .then((d) => { if (d.cover) covers.set(key, d.cover); if (alive) setCover(d.cover) }).catch(() => {})
    return () => { alive = false }
  }, [api, key, title, artist, initial])
  return cover
}
