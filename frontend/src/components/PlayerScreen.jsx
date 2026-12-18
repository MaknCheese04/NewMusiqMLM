import { Outlet } from "react-router-dom"
import Sidebar from "./Sidebar"
import { PlayerProvider } from "@/lib/player"
import { LibraryProvider } from "@/lib/library"
import { RegionProvider } from "@/lib/region"
import { SlotProvider } from "@/lib/slot"

function Shell() {
  return (
    <main className="player-page" data-testid="player-page">
      <Sidebar />
      <section className="now-playing">
        <Outlet />
      </section>
    </main>
  )
}

export default function PlayerScreen() {
  return (
    <PlayerProvider><LibraryProvider><RegionProvider><SlotProvider><Shell /></SlotProvider></RegionProvider></LibraryProvider></PlayerProvider>
  )
}
