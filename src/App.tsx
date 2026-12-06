import { useCallback, useEffect, useMemo, useState } from 'react'
import { SourceLink } from './SourceLink'
import ClubMap from './ClubMap'
import { confirmedVenues, officialClubLinks, parsePilot, searchPilot, trainingLocations } from './pilot'
import type { Pilot } from './pilot'

export default function App() {
  const [pilot, setPilot] = useState<Pilot>()
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [associationId, setAssociationId] = useState('')
  const [selectedClub, setSelectedClub] = useState<string>()
  const [clubFocus, setClubFocus] = useState<{ id: string }>()
  const [focusRequest, setFocusRequest] = useState<{ venueIds: string[] }>()
  useEffect(() => {
    const controller = new AbortController()
    fetch(`${import.meta.env.BASE_URL}data/v2/combined/pilot.json`, { signal: controller.signal })
      .then(async response => {
        if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) {
          throw new Error('Club data is unavailable. Run npm run data:combined, then reload.')
        }
        return response.json()
      })
      .then(data => setPilot(parsePilot(data)))
      .catch((reason: Error) => { if (reason.name !== 'AbortError') setError(reason.message) })
    return () => controller.abort()
  }, [])
  const results = useMemo(() => pilot ? searchPilot(pilot, query, associationId) : [], [pilot, query, associationId])
  // Shared-venue popups retain all associated clubs during a club-name search.
  const allLocations = useMemo(() => pilot ? trainingLocations(pilot) : [], [pilot])
  const associationLocations = useMemo(() => pilot ? trainingLocations(pilot, pilot.clubs.filter(club => !associationId || club.associationId === associationId)) : [], [pilot, associationId])
  const groups = useMemo(() => associationLocations.filter(group => group.clubs.some(club => results.some(result => result.id === club.id))), [associationLocations, results])
  const selectClub = useCallback((id: string) => {
    setQuery('')
    setSelectedClub(id)
    setClubFocus({ id })
  }, [])
  useEffect(() => {
    if (!clubFocus) return
    const entry = document.getElementById(clubFocus.id)
    entry?.scrollIntoView({ block: 'nearest' })
    entry?.focus({ preventScroll: true })
  }, [clubFocus])
  const mappedClubs = new Set(allLocations.flatMap(group => group.clubs.map(club => club.id))).size

  return <main className="app">
    <header><div><p className="eyebrow">BASKETBALL · GREATER BRISBANE</p><h1>Youth Sports Finder</h1></div><span className="pilot-badge">Community basketball</span></header>
    <div className="information">
      <p>Find affiliated junior clubs and their <strong>confirmed regular training venues</strong>.</p>
      <p>Checked: {pilot?.summary.checkedAt.slice(0, 10) ?? 'Loading…'}. School/campus and property points are approximate, not hall entrances. Training locations may vary by team and age group. Contact the club for current arrangements.</p>
      <p className="source-note">Coverage is incomplete. Clubs without verified locations stay in the list. {pilot?.summary.gnafStatus && `G-NAF: ${pilot.summary.gnafStatus}. `}{pilot?.associations.map(association => <span key={association.id}> · <SourceLink url={association.sourceUrl}>{association.name} directory</SourceLink></span>)}</p>
      {pilot?.summary.coordinateAttribution && <p className="source-note">{pilot.summary.coordinateAttribution}</p>}
    </div>
    {error ? <p role="alert" className="data-error">{error}</p> : !pilot ? <p role="status" className="location-loading">Loading club directory…</p> :
      <div className="map-results">
        <ClubMap center={[153.0251, -27.4698]} extentLocations={allLocations} groups={groups} onSelectClub={selectClub} focusRequest={focusRequest} selectedClub={selectedClub} />
        <section className="provider-panel" aria-label="Affiliated junior clubs">
          <h2>Affiliated junior clubs</h2>
          <p>{pilot.clubs.length} clubs · {allLocations.length} training locations · {pilot.clubs.length - mappedClubs} clubs awaiting verified locations</p>
          <label htmlFor="association-filter">Association</label>
          <select id="association-filter" value={associationId} onChange={event => { setAssociationId(event.target.value); setSelectedClub(undefined); setFocusRequest(undefined) }}>
            <option value="">All Associations</option>
            {pilot.associations.map(association => <option key={association.id} value={association.id}>{association.name}</option>)}
          </select>
          <label htmlFor="club-search">Search club, venue or suburb</label>
          <input id="club-search" type="search" placeholder="Try Rockets or Runcorn" value={query} onChange={event => { setQuery(event.target.value); setSelectedClub(undefined) }} />
          <p role="status">{results.length} matching clubs</p>
          {(query || associationId || selectedClub) && <button className="text-button" type="button" onClick={() => {
            setQuery(''); setAssociationId(''); setSelectedClub(undefined); setFocusRequest({ venueIds: [] })
          }}>Reset filters</button>}
          {!allLocations.length && <p className="empty-state">No reliably located training venues yet. The club directory remains available.</p>}
          {!results.length && <p>No clubs match. Clear search to see all affiliated clubs.</p>}
          <ul className="provider-list" aria-label="Junior clubs">
            {results.map(club => {
              const venues = confirmedVenues(pilot, club.id)
              const mappedVenues = venues.filter(venue => venue.coordinates)
              return <li key={club.id} id={club.id} tabIndex={-1} className={`provider-entry${selectedClub === club.id ? ' selected' : ''}`}>
                <h3>{club.name}</h3>
                <p className="association-name">{pilot.associations.find(association => association.id === club.associationId)?.name}</p>
                {club.eligibilityNote && <p className="eligibility-note">{club.eligibilityNote}</p>}
                {!venues.length && <p className="mapping-state">{club.trainingInvestigationStatus === 'not_investigated' ? 'Training venues not investigated. Contact the club for current arrangements.' : 'Regular training venue not yet verified. Contact the club for current arrangements.'}</p>}
                {venues.length > 0 && !mappedVenues.length && <p className="mapping-state">Confirmed training · map location pending</p>}
                <div className="provider-links">
                  {officialClubLinks(club).map(link => <SourceLink key={link.url} url={link.url}>{link.label}</SourceLink>)}
                </div>
                {mappedVenues.length > 0 && <button className="show-venue" type="button" onClick={() => {
                  setSelectedClub(club.id)
                  setFocusRequest({ venueIds: mappedVenues.map(venue => venue.id) })
                }}>Show club on map</button>}
              </li>
            })}
          </ul>
        </section>
      </div>}
  </main>
}
