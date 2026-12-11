import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import api from './api'
import { portals } from './portals'
import './App.css'

function getRows(payload) {
  if (Array.isArray(payload)) return payload
  if (!payload || typeof payload !== 'object') return []

  if (Array.isArray(payload.results)) return payload.results
  if (Array.isArray(payload.rows)) {
    if (payload.rows.length) return payload.rows
    const summary = Object.fromEntries(
      Object.entries(payload).filter(([key, value]) => key !== 'rows' && value !== null && typeof value !== 'object'),
    )
    return Object.keys(summary).length ? [summary] : []
  }

  return [payload]
}

function formatValue(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function ResourcePanel({ resource }) {
  const [query, setQuery] = useState('')

  if (resource.error) {
    return (
      <section className="staff-resource staff-resource-failed">
        <div className="staff-resource-heading">
          <div><span className="staff-resource-kicker">SCHOOL DATA</span><h2>{resource.title}</h2></div>
          <span className="staff-resource-count">Unavailable</span>
        </div>
        <p className="staff-resource-error" role="alert">{resource.error}</p>
      </section>
    )
  }

  const rows = getRows(resource.data)
  const columns = [...new Set(rows.flatMap((row) => (
    row && typeof row === 'object' ? Object.keys(row) : ['value']
  )))]
  const visibleRows = query.trim()
    ? rows.filter((row) => columns.some((column) => formatValue(row?.[column] ?? (column === 'value' ? row : null))
      .toLowerCase().includes(query.trim().toLowerCase())))
    : rows

  return (
    <section className="staff-resource">
      <div className="staff-resource-heading">
        <div>
          <span className="staff-resource-kicker">SCHOOL DATA</span>
          <h2>{resource.title}</h2>
        </div>
        <span className="staff-resource-count">{rows.length} {rows.length === 1 ? 'record' : 'records'}</span>
      </div>
      {rows.length === 0 ? (
        <div className="staff-empty">
          <span className="staff-empty-mark" aria-hidden="true">+</span>
          <div><strong>Nothing to show just yet</strong><p>Records will appear here when they’re available.</p></div>
        </div>
      ) : (
        <>
          {rows.length > 4 && (
            <label className="staff-search">
              <span aria-hidden="true">⌕</span>
              <input
                type="search"
                aria-label={`Search ${resource.title.toLowerCase()}`}
                placeholder={`Search ${resource.title.toLowerCase()}`}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </label>
          )}
          {visibleRows.length > 0 ? (
            <div className="staff-table-wrap" role="region" aria-label={`${resource.title} records`} tabIndex="0">
              <table className="staff-table">
                <thead>
                  <tr>
                    {columns.map((column) => (
                      <th key={column} scope="col">{column.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map((row, index) => (
                    <tr key={row?.id ?? index}>
                      {columns.map((column) => (
                        <td key={column}>{formatValue(row?.[column] ?? (column === 'value' ? row : null))}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="staff-no-match">No records match “{query}”. Try another search.</p>
          )}
          {rows.length > 0 && <p className="staff-table-hint">Scroll horizontally to view all fields</p>}
        </>
      )}
    </section>
  )
}

export default function StaffPortal() {
  const { role: portalSlug } = useParams()
  const portal = portals.find((item) => item.slug === portalSlug)
  const [profile, setProfile] = useState(null)
  const [resources, setResources] = useState([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [loggingOut, setLoggingOut] = useState(false)
  const navigate = useNavigate()

  useEffect(() => {
    let isCurrent = true

    const loadWorkspace = async () => {
      if (!portal || portal.slug === 'student') {
        setError('This workspace is not available.')
        setLoading(false)
        return
      }

      try {
        const profileResponse = await api.get('/auth/me/')
        if (!isCurrent) return

        const userRole = String(profileResponse.data.role || '').trim().toUpperCase()
        if (!profileResponse.data.is_superuser && !portal.roleValues.includes(userRole)) {
          setError(`Your account does not have access to the ${portal.title.toLowerCase()} portal.`)
          setLoading(false)
          return
        }

        setProfile(profileResponse.data)

        const loadedResources = await Promise.all(
          portal.resources.map(async (resource) => {
            try {
              const response = await api.get(resource.endpoint)
              return { ...resource, data: response.data }
            } catch (requestError) {
              if (requestError.response?.status === 401) throw requestError
              console.error(`Failed to load ${resource.title.toLowerCase()}.`, requestError)
              const detail = requestError.response?.data?.detail
              return {
                ...resource,
                error: typeof detail === 'string' ? detail : `Could not load ${resource.title.toLowerCase()}.`,
              }
            }
          }),
        )

        if (isCurrent) setResources(loadedResources)
      } catch (requestError) {
        if (!isCurrent) return
        if (requestError.response?.status === 401 || requestError.response?.status === 403) {
          navigate(`/login/${portalSlug}`)
          return
        }
        console.error('Failed to connect to the school backend.', requestError)
        setError('Could not connect to the school backend. Check that the backend is running and try again.')
      } finally {
        if (isCurrent) setLoading(false)
      }
    }

    void loadWorkspace()

    return () => {
      isCurrent = false
    }
  }, [navigate, portal, portalSlug])

  const handleLogout = async () => {
    setLoggingOut(true)
    setError('')
    try {
      await api.post('/auth/logout/')
      navigate('/')
    } catch (requestError) {
      console.error('Failed to log out.', requestError)
      setError('Unable to log out right now. Please try again.')
    } finally {
      setLoggingOut(false)
    }
  }

  if (loading) {
    return (
      <main className="staff-loading">
        <div className="staff-loading-card">
          <span className="staff-loading-mark">U</span>
          <span className="staff-loading-spinner" />
          <strong>Preparing your workspace</strong>
          <p>Connecting securely to your school data…</p>
        </div>
      </main>
    )
  }

  return (
    <main className="staff-page">
      <header className="staff-header">
        <Link className="brand" to="/" aria-label="Umoja Senior School home">
          <span className="brand-mark">U</span>
          <span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span>
        </Link>
        <div className="staff-account">
          {profile && (
            <span className="staff-profile">
              <span className="staff-profile-avatar">{profile.username?.slice(0, 1).toUpperCase() || 'U'}</span>
              <span><strong>{profile.username}</strong><small>{profile.role.replaceAll('_', ' ')}</small></span>
            </span>
          )}
          <button type="button" onClick={handleLogout} disabled={loggingOut}>
            {loggingOut ? 'Signing out…' : 'Sign out'}
          </button>
        </div>
      </header>

      <section className="staff-content">
        <div className="staff-hero">
          <div className="staff-hero-copy">
            <p className="eyebrow"><span /> {portal?.title.toUpperCase() || 'SCHOOL'} WORKSPACE</p>
            <h1>Welcome{profile?.username ? `, ${profile.username}` : ''}<span>.</span></h1>
            <p className="staff-intro">Your school workspace, all in one place. Here’s what’s happening today.</p>
          </div>
          <div className="staff-connected-card">
            <span className="staff-connected-icon" aria-hidden="true">✓</span>
            <div><strong>Workspace connected</strong><span>School data is up to date</span></div>
            <span className="staff-connected-dot" />
          </div>
        </div>

        {error && <p className="staff-error" role="alert">{error}</p>}

        {portal?.slug === 'stores' && !error && (
          <div className="staff-notice" role="status">
            <span className="staff-notice-icon" aria-hidden="true">i</span>
            <p>Your account is connected, but inventory data isn’t available yet. Once the stores endpoints are enabled, your stock and supplies will appear here.</p>
          </div>
        )}

        {portal?.slug === 'admin' && !error && (
          <nav className="staff-shortcuts" aria-label="Administrative workspaces">
            <Link to="/workspace/accounts">
              <span>AC</span><strong>Accounts & admissions</strong>
              <small>Manage student records, fee activity, and financial reports.</small>
              <b aria-hidden="true">→</b>
            </Link>
            <Link to="/workspace/academics">
              <span>ED</span><strong>Academics</strong>
              <small>Set up assessments, enter marks, and publish results.</small>
              <b aria-hidden="true">→</b>
            </Link>
          </nav>
        )}

        {resources.length > 0 && (
          <div className="staff-resource-grid">
            {resources.map((resource) => (
              <ResourcePanel key={resource.endpoint} resource={resource} />
            ))}
          </div>
        )}
      </section>
    </main>
  )
}
