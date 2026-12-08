interface OwnerVerification {
  type: 'owner_verified'
  checkedAt: string
}
export interface PilotClub {
  id: string
  name: string
  associationId: string
  website?: string | null
  officialEntries?: { type: 'website' | 'facebook_page' | 'facebook_group' | 'association_profile'; url: string }[]
  sourceUrl?: string
  ownerVerified?: OwnerVerification
  checkedAt: string
  trainingInvestigationStatus?: string
  eligibilityNote?: string | null
}
export interface PilotVenue {
  id: string
  name: string
  address: string
  suburb?: string
  addressSourceUrl?: string
  coordinates?: {
    longitude: number
    latitude: number
    source: string
    sourceUrl?: string
    ownerVerified?: OwnerVerification
    precision: string
    matchedAddress?: string
    sourceType?: string
    verificationStatus?: string
    checkedAt?: string
    attribution?: string
    licence?: string
    licenceUrl?: string
  } | null
}
export interface ClubVenue {
  id: string
  clubId: string
  venueId: string
  activityType: string
  evidenceStatus: string
  sourceUrl?: string
  ownerVerified?: OwnerVerification
  sourceDate?: string | null
  checkedAt: string
}
export interface Pilot {
  associations: { id: string; name: string; sourceUrl?: string; ownerVerified?: OwnerVerification }[]
  clubs: PilotClub[]
  venues: PilotVenue[]
  clubVenues: ClubVenue[]
  summary: { checkedAt: string; gnafStatus?: string; coordinateAttribution?: string }
}
export interface TrainingLocation {
  id: string
  longitude: number
  latitude: number
  venues: PilotVenue[]
  clubs: PilotClub[]
  relationships: ClubVenue[]
}
export function safeSourceUrl(value?: string | null): string | undefined {
  if (!value) return undefined
  try {
    const url = new URL(value)
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : undefined
  } catch { return undefined }
}
export function officialClubLinks(club: PilotClub): { url: string; label: string }[] {
  const labels = {
    website: 'Club website', facebook_page: 'Facebook Page', facebook_group: 'Facebook Group',
    association_profile: 'Association club profile',
  }
  const links: { url: string; label: string }[] = []
  const seen = new Set<string>()
  const add = (href: string | null | undefined, label: string) => {
    const url = safeSourceUrl(href)
    if (!url) return
    const key = url.replace(/\/(?=[?#]|$)/, '')
    if (seen.has(key)) return
    seen.add(key)
    links.push({ url, label })
  }
  for (const entry of club.officialEntries ?? []) {
    if (!Object.prototype.hasOwnProperty.call(labels, entry.type)) continue
    const href = safeSourceUrl(entry.url)
    if (!href) continue
    const isSchoolSite = entry.type === 'website' && new URL(href).hostname.endsWith('.edu.au')
    add(href, isSchoolSite ? 'School website' : labels[entry.type])
  }
  if (!links.length) {
    const href = safeSourceUrl(club.website)
    if (href) {
      const url = new URL(href)
      const path = url.pathname.toLowerCase()
      const facebook = ['www.facebook.com', 'facebook.com', 'm.facebook.com'].includes(url.hostname)
      const legacyContactOrRegistration = /\/(contact(?:-us)?|register|registration|signup|userregistration)(?:\/|$)/.test(path)
        || url.hostname.startsWith('registration.')
      if (facebook) add(href, path.startsWith('/groups/') ? labels.facebook_group : labels.facebook_page)
      else if (!legacyContactOrRegistration && href !== safeSourceUrl(club.sourceUrl)) {
        add(href, url.hostname.endsWith('.edu.au') ? 'School website'
          : url.hostname === new URL(safeSourceUrl(club.sourceUrl) ?? href).hostname ? 'Association club information' : labels.website)
      }
    }
  }
  add(club.sourceUrl, 'Association affiliation')
  return links
}
export function confirmedVenues(pilot: Pilot, clubId: string): PilotVenue[] {
  const ids = new Set(pilot.clubVenues.filter(relation => relation.clubId === clubId &&
    relation.evidenceStatus === 'confirmed_regular' && relation.activityType === 'regular_team_training').map(relation => relation.venueId))
  return pilot.venues.filter(venue => ids.has(venue.id))
}
export function trainingLocations(pilot: Pilot, clubs = pilot.clubs): TrainingLocation[] {
  const groups = new Map<string, TrainingLocation>()
  for (const club of clubs) {
    for (const venue of confirmedVenues(pilot, club.id)) {
      const point = venue.coordinates
      if (!point || !Number.isFinite(point.longitude) || !Number.isFinite(point.latitude) ||
        point.longitude < 138 || point.longitude > 154 || point.latitude < -29.2 || point.latitude > -9 ||
        !point.precision || (!safeSourceUrl(point.sourceUrl) && !ownerVerified(point.ownerVerified))) continue
      const key = `${point.longitude},${point.latitude}`
      const group = groups.get(key) ?? { id: venue.id, longitude: point.longitude, latitude: point.latitude,
        venues: [], clubs: [], relationships: [] }
      if (!group.venues.some(item => item.id === venue.id)) group.venues.push(venue)
      if (!group.clubs.some(item => item.id === club.id)) group.clubs.push(club)
      for (const relation of pilot.clubVenues.filter(item => item.clubId === club.id && item.venueId === venue.id &&
        item.evidenceStatus === 'confirmed_regular' && item.activityType === 'regular_team_training')) {
        if (!group.relationships.some(item => item.id === relation.id)) group.relationships.push(relation)
      }
      groups.set(key, group)
    }
  }
  return [...groups.values()]
}
export function searchPilot(pilot: Pilot, query: string, associationId = ''): PilotClub[] {
  const text = query.trim().toLocaleLowerCase()
  return pilot.clubs.filter(club => (!associationId || club.associationId === associationId) && [club.name, ...confirmedVenues(pilot, club.id)
    .flatMap(venue => [venue.name, venue.address, venue.suburb ?? ''])]
    .some(value => value.toLocaleLowerCase().includes(text)))
}
export function parsePilot(value: unknown): Pilot {
  const pilot = value as Pilot
  if (!pilot || !Array.isArray(pilot.associations) || !Array.isArray(pilot.clubs) ||
    !Array.isArray(pilot.venues) || !Array.isArray(pilot.clubVenues) || !pilot.summary?.checkedAt ||
    pilot.clubs.some(club => !club.id || !club.name || (!club.sourceUrl && !ownerVerified(club.ownerVerified))) ||
    pilot.venues.some(venue => !venue.id || !venue.name || typeof venue.address !== 'string')) {
    throw new Error('The club data could not be read. Run npm run data:combined to rebuild it.')
  }
  return pilot
}

function ownerVerified(value?: OwnerVerification): boolean {
  return value?.type === 'owner_verified' && typeof value.checkedAt === 'string'
}
