import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import api from './api'
import { portals } from './portals'
import './App.css'

export default function Login() {
  const { role } = useParams()
  const portal = portals.find((item) => item.slug === role)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const navigate = useNavigate()
  const isStudent = portal?.slug === 'student'

  if (!portal) {
    return (
      <main className="login-page">
        <section className="login-card">
          <Link className="brand login-brand" to="/">
            <span className="brand-mark">U</span>
            <span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span>
          </Link>
          <p className="eyebrow">PORTAL NOT FOUND</p>
          <h1>Let’s get you to the right place.</h1>
          <Link className="login-submit back-home" to="/">Return to the home page</Link>
        </section>
      </main>
    )
  }

  const handleLogin = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)

    try {
      const credentials = isStudent
        ? { student_name: username.trim().replace(/\s+/g, ' '), admission_number: password.trim() }
        : { username: username.trim(), password }
      const response = await api.post('/auth/login/', credentials)
      const accountRole = String(response.data.role || '').trim().toUpperCase()
      const isSuperuser = response.data.is_superuser === true

      if (portal.slug === 'student' && isSuperuser) {
        setError('Superuser accounts cannot access the student portal.')
        return
      }

      if (!isSuperuser && !portal.roleValues.includes(accountRole)) {
        setError(`This account does not have access to the ${portal.title.toLowerCase()} portal.`)
        return
      }

      if (portal.slug === 'student') {
        navigate('/portal')
        return
      }

      navigate(`/workspace/${portal.slug}`)
    } catch (requestError) {
      const responseData = requestError.response?.data
      const message = responseData?.error || responseData?.detail
      const responseStatus = requestError.response?.status
      if (responseStatus === 401 && isStudent) {
        setError('We couldn’t match an active student account. Check your full name as recorded at admission (including any middle name) and your admission number.')
      } else if (responseStatus === 404) {
        setError('The sign-in service could not be found. Please contact the school office.')
      } else if (responseStatus >= 500) {
        setError('The sign-in service is temporarily unavailable. Please try again in a moment.')
      } else if (!requestError.response) {
        setError('We couldn’t reach the sign-in service. Check your connection and try again.')
      } else {
        setError(typeof message === 'string' ? message : 'We couldn’t sign you in. Check your details and try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="login-page">
      <div className="login-decoration" aria-hidden="true">
        <span className="decoration-circle circle-one" />
        <span className="decoration-circle circle-two" />
        <span className="decoration-word">UMOJA</span>
      </div>
      <section className="login-card">
        <Link className="brand login-brand" to="/" aria-label="Umoja Senior School home">
          <span className="brand-mark">U</span>
          <span className="brand-copy">
            <strong>UMOJA</strong>
            <span>SENIOR SCHOOL</span>
          </span>
        </Link>
        <Link className="back-link" to="/">← All portals</Link>

        <div className="login-heading">
          <p className="eyebrow">{portal.title.toUpperCase()} PORTAL</p>
          <h1>Welcome back.</h1>
          <p>{portal.welcome} Sign in to continue.</p>
        </div>

        {error && <div className="login-message login-error" role="alert">{error}</div>}

        <form onSubmit={handleLogin} className="login-form">
          <label htmlFor="username">{isStudent ? 'Name as entered on admission' : 'Username'}</label>
          <input
            id="username"
            autoComplete={isStudent ? 'name' : 'username'}
            type="text"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            placeholder={isStudent ? 'Enter your full registered name' : 'Enter your username'}
            spellCheck={false}
            required
          />

          <div className="password-label">
            <label htmlFor="password">{isStudent ? 'Admission number' : 'Password'}</label>
            <span>{isStudent ? 'Use the number exactly as issued' : 'Secure sign in'}</span>
          </div>
          <input
            id="password"
            autoComplete={isStudent ? 'off' : 'current-password'}
            type={isStudent ? 'text' : 'password'}
            inputMode={isStudent ? 'text' : undefined}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder={isStudent ? 'e.g. adm/001/01' : 'Enter your password'}
            spellCheck={false}
            required
          />

          <p className="login-hint">{portal.credentialHint}</p>
          <button type="submit" className="login-submit" disabled={submitting}>
            {submitting ? 'Signing in...' : `Sign in to ${portal.title}`}
            {!submitting && <span aria-hidden="true">→</span>}
          </button>
        </form>

        <p className="login-footer">
          Having trouble accessing your account? Contact the school office.
        </p>
      </section>
    </main>
  )
}
