import { useEffect, useRef, useState } from 'react'
import { Map, Marker, NavigationControl, Popup, setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { initialZoom, mapStyle, pilotBounds } from './config'
import { keepProviderPopupInView } from './providerPopup'
import type { TrainingLocation } from './pilot'
import { safeSourceUrl } from './pilot'
import type { ViewportBounds } from './types'

setWorkerUrl(workerUrl)

function providerPopup(group: TrainingLocation, onSelect: (id: string) => void): HTMLElement {
  const content = document.createElement('div')
  content.className = 'provider-popup-body'
  const addText = (tag: string, text: string) => {
    const element = document.createElement(tag)
    element.textContent = text
    if (tag === 'h2') {
      element.tabIndex = -1
      element.dataset.popupFocus = 'true'
    }
    content.append(element)
  }
  const addLink = (text: string, url?: string) => {
    const href = safeSourceUrl(url)
    if (!href) return
    const link = document.createElement('a')
    link.textContent = text
    link.href = href
    link.target = '_blank'
    link.rel = 'noopener noreferrer'
    content.append(link)
  }
  if (group.venues.length > 1) addText('p', 'Co-located approximate points; these are distinct venue records.')
  for (const venue of group.venues) {
    addText('h2', venue.name)
    addText('p', venue.address)
    addText('p', `${venue.coordinates?.precision.replaceAll('_', ' ')} · ${venue.coordinates?.source}. Approximate location; not a hall entrance.`)
    if (venue.coordinates) {
      addLink('Coordinate source', venue.coordinates.sourceUrl)
      if (venue.coordinates.attribution) addText('p', venue.coordinates.attribution)
      if (venue.coordinates.licenceUrl) addLink(venue.coordinates.licence ?? 'Data licence', venue.coordinates.licenceUrl)
    }
    if (venue.addressSourceUrl) addLink('Verified address source', venue.addressSourceUrl)
    addText('p', 'Confirmed regular training for:')
    const list = document.createElement('ul')
    const relations = group.relationships.filter(relation => relation.venueId === venue.id)
    for (const club of group.clubs.filter(club => relations.some(relation => relation.clubId === club.id))) {
      const entry = document.createElement('li')
      const button = document.createElement('button')
      button.type = 'button'
      button.textContent = club.name
      button.addEventListener('click', () => onSelect(club.id))
      entry.append(button)
      if (club.eligibilityNote) {
        const note = document.createElement('p')
        note.textContent = club.eligibilityNote
        entry.append(note)
      }
      list.append(entry)
    }
    content.append(list)
    for (const relation of relations) addLink('Training source', relation.sourceUrl)
  }
  return content
}

interface ClubMapProps {
  /** Initial center only; subsequent renders preserve the user's viewport. */
  center: [number, number]
  groups: TrainingLocation[]
  extentLocations: TrainingLocation[]
  onViewportChange?: (bounds: ViewportBounds) => void
  onSelectClub: (id: string) => void
  focusRequest?: { venueIds: string[] }
  selectedClub?: string
}

export default function ClubMap({ center, groups, extentLocations, onViewportChange, onSelectClub, focusRequest, selectedClub }: ClubMapProps) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<Map | null>(null)
  const initialCenter = useRef(center)
  const extentBounds: [[number, number], [number, number]] = extentLocations.length ? [
    [Math.min(...extentLocations.map(point => point.longitude)), Math.min(...extentLocations.map(point => point.latitude))],
    [Math.max(...extentLocations.map(point => point.longitude)), Math.max(...extentLocations.map(point => point.latitude))],
  ] : pilotBounds
  const initialBounds = useRef(extentBounds)
  const viewportCallback = useRef(onViewportChange)
  const selectionCallback = useRef(onSelectClub)
  const providerMarkers = useRef<globalThis.Map<string, Marker>>(new globalThis.Map())
  const [status, setStatus] = useState('Loading map…')

  useEffect(() => {
    viewportCallback.current = onViewportChange
  }, [onViewportChange])

  useEffect(() => {
    selectionCallback.current = onSelectClub
  }, [onSelectClub])

  useEffect(() => {
    if (!container.current) return
    let map: Map
    try {
      map = new Map({ container: container.current, style: mapStyle, center: initialCenter.current, zoom: initialZoom })
    } catch {
      setStatus('The map could not start. Please use a browser with WebGL enabled.')
      return
    }
    mapRef.current = map
    map.fitBounds(initialBounds.current, { padding: 45, maxZoom: 13, duration: 0 })
    map.addControl(new NavigationControl(), 'top-right')
    map.on('load', () => setStatus(''))
    map.on('error', () => setStatus('Some map content could not load. Check your connection and reload.'))

    const observer = new ResizeObserver(() => map.resize())
    observer.observe(container.current)
    return () => {
      observer.disconnect()
      map.remove()
      mapRef.current = null
    }
  }, [])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    const reportViewport = () => {
      const bounds = map.getBounds()
      viewportCallback.current?.({
        west: bounds.getWest(),
        south: bounds.getSouth(),
        east: bounds.getEast(),
        north: bounds.getNorth(),
      })
    }
    map.on('moveend', reportViewport)
    // Report real initial and moveend bounds for the optional local list filter.
    reportViewport()
    return () => { map.off('moveend', reportViewport) }
  }, [])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    // MapLibre positions and clips these markers as the viewport changes.
    const markers = groups.map((group) => {
      const button = document.createElement('button')
      button.type = 'button'
      button.className = 'club-marker'
      button.setAttribute('aria-label', `View training venue: ${group.venues.map(venue => venue.name).join(', ')}; ${group.clubs.length} clubs`)
      button.textContent = group.clubs.length === 1 ? '●' : String(group.clubs.length)
      const popup = new Popup({ anchor: 'bottom', offset: 18, maxWidth: '320px',
        className: 'provider-popup', focusAfterOpen: false })
        .setDOMContent(providerPopup(group, id => selectionCallback.current(id)))
      const marker = new Marker({ element: button })
        .setLngLat([group.longitude, group.latitude])
        .setPopup(popup)
        .addTo(map)
      // Cancel native button activation/keypress replay after focus moves into the popup.
      button.addEventListener('keydown', event => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        event.stopPropagation()
        marker.togglePopup()
      })
      keepProviderPopupInView(map, popup, button)
      group.venues.forEach(venue => providerMarkers.current.set(venue.id, marker))
      return marker
    })
    const registry = providerMarkers.current
    return () => {
      markers.forEach((marker) => marker.remove())
      registry.clear()
    }
  }, [groups])

  useEffect(() => {
    for (const group of groups) {
      const marker = providerMarkers.current.get(group.venues[0].id)
      marker?.getElement().classList.toggle('club-marker-selected', group.clubs.some(club => club.id === selectedClub))
    }
  }, [groups, selectedClub])

  useEffect(() => {
    if (!focusRequest) return
    const map = mapRef.current
    if (!map) return
    if (!focusRequest.venueIds.length) {
      map.fitBounds(initialBounds.current, { padding: 45, maxZoom: 13 })
      return
    }
    const markers = [...new Set(focusRequest.venueIds.flatMap(id => {
      const marker = providerMarkers.current.get(id)
      return marker ? [marker] : []
    }))]
    if (!markers.length) return
    const points = markers.map(marker => marker.getLngLat())
    const worldOffset = 360 * Math.round((map.getCenter().lng - points[0].lng) / 360)
    container.current?.closest('section')?.scrollIntoView({ block: 'nearest' })
    if (points.length === 1) {
      const center: [number, number] = [points[0].lng + worldOffset, points[0].lat]
      map.easeTo({ center, zoom: Math.max(map.getZoom(), 13) })
      markers[0].getPopup()?.setLngLat(center).addTo(map)
      return
    }
    map.fitBounds([
      [Math.min(...points.map(point => point.lng)) + worldOffset, Math.min(...points.map(point => point.lat))],
      [Math.max(...points.map(point => point.lng)) + worldOffset, Math.max(...points.map(point => point.lat))],
    ], { padding: 45, maxZoom: 13 })
  }, [focusRequest])

  return (
    <section className="map-area" aria-label="Regular training venue map">
      <div className="map-toolbar">
        <button type="button" className="pilot-area-button" onClick={() => mapRef.current?.fitBounds(extentBounds, { padding: 45, maxZoom: 13 })}>View all training locations</button>
      </div>
      <div className="map-surface">
        <div className="map" ref={container} />
        {status && <p className="map-status" role="status">{status}</p>}
      </div>
    </section>
  )
}
