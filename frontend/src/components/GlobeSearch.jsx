import { useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router-dom"
import Icon from "./Icon"
import { findCountryLocation } from "@/lib/earthMaps"
import { findStateLocation, suggestPlaces } from "@/lib/regions"
import { useApi } from "@/lib/profile"
import { usePlayer } from "@/lib/player"
import { itemFromTrack, itemFromVideo, playItem } from "@/lib/library"
import { useRegion } from "@/lib/region"

export default function GlobeSearch({ onLocate }) {
  const api = useApi()
  const player = usePlayer()
  const navigate = useNavigate()
  const { setRegion } = useRegion()
  const [query, setQuery] = useState("")
  const [open, setOpen] = useState(false)
  const [music, setMusic] = useState(null)
  const box = useRef(null)
  const q = query.trim()
  const places = suggestPlaces(q)

  useEffect(() => {
    setMusic(null)
    if (q.length < 2) return
    const t = setTimeout(() => {
      api(`/search?q=${encodeURIComponent(q)}`).then((r) => r.json()).then(setMusic).catch(() => setMusic({ songs: [], releases: [] }))
    }, 450)
    return () => clearTimeout(t)
  }, [q, api])

  useEffect(() => {
    const onDoc = (e) => { if (!box.current?.contains(e.target)) setOpen(false) }
    document.addEventListener("pointerdown", onDoc)
    return () => document.removeEventListener("pointerdown", onDoc)
  }, [])

  function goPlace(p) {
    const loc = (p.state && findStateLocation(p.state)) || findCountryLocation(p.country)
    if (loc) onLocate({ ...loc, key: Date.now() })
    setRegion({ country: p.country, state: p.state })
    setQuery(p.state || p.country)
    setOpen(false)
  }
  const play = (item) => { playItem(player, item); setOpen(false) }
  const songs = [...(music?.releases || []).slice(0, 2).map(itemFromTrack), ...(music?.songs || []).slice(0, 4).map(itemFromVideo)]

  return (
    <div className="globe-search-wrap" ref={box}>
      <form className="globe-search" data-testid="globe-search-form" role="search"
        onSubmit={(e) => { e.preventDefault(); if (places[0]) goPlace(places[0]); else if (q) navigate(`/search?q=${encodeURIComponent(q)}`) }}>
        <input type="search" aria-label="Search the globe" placeholder="Search the Globe" value={query} autoComplete="off"
          data-testid="globe-search-input" onFocus={() => setOpen(true)} onChange={(e) => { setQuery(e.target.value); setOpen(true) }} />
        <Icon name="search" />
      </form>
      {open && q.length >= 2 && (
        <div className="gs-drop" data-testid="globe-search-dropdown">
          {places.length > 0 && <p className="gs-label">Places</p>}
          {places.map((p) => (
            <button key={p.label} type="button" className="gs-row" onClick={() => goPlace(p)} data-testid="globe-search-place">
              <span className="gs-dot tone-teal" /><strong>{p.label}</strong>
            </button>
          ))}
          <p className="gs-label">Songs &amp; artists</p>
          {!music ? <p className="gs-muted">Searching…</p> : songs.length === 0 ? <p className="gs-muted">No songs found.</p> : songs.map((it) => (
            <button key={`${it.kind}-${it.ref_id}`} type="button" className="gs-row" onClick={() => play(it)} data-testid="globe-search-song">
              {it.artwork ? <img src={it.artwork} alt="" /> : <span className="gs-dot tone-orange" />}
              <span><strong>{it.title}</strong><em>{it.artist}</em></span>
            </button>
          ))}
          <button type="button" className="gs-all" onClick={() => navigate(`/search?q=${encodeURIComponent(q)}`)} data-testid="globe-search-see-all">
            See all results for “{q}”
          </button>
        </div>
      )}
    </div>
  )
}
