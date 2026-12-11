import { Link } from 'react-router-dom';
import { portals } from './portals';
import './App.css';

export default function Home() {
  return (
    <main className="landing-page">
      <header className="site-header">
        <Link className="brand" to="/" aria-label="Umoja Senior School home">
          <span className="brand-mark">U</span>
          <span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span>
        </Link>
        <div className="header-note"><span className="status-dot" /> A connected school community</div>
      </header>

      <section className="welcome-section">
        <div className="welcome-copy">
          <p className="eyebrow"><span /> UMOJA SENIOR SCHOOL</p>
          <h1>One school.<br />Many paths to <span>progress.</span></h1>
          <p className="welcome-description">
            A welcoming place for students, educators, and school teams to learn, plan, and work together.
          </p>
          <div className="welcome-signoff"><span className="signoff-rule" /> Choose your workspace to continue</div>
        </div>
      </section>

      <section className="portal-section" aria-labelledby="portal-heading">
        <div className="section-heading">
          <div>
            <p className="eyebrow"><span /> YOUR SCHOOL WORKSPACE</p>
            <h2 id="portal-heading">Where would you like to go?</h2>
          </div>
          <p className="section-aside">Select a portal to sign in securely</p>
        </div>
        <div className="portal-grid">
          {portals.map((portal, index) => (
            <Link className="portal-card" key={portal.slug} to={`/login/${portal.slug}`}>
              <div className="portal-card-top">
                <span className="portal-card-icon" aria-hidden="true">{portal.shortCode}</span>
                <span className="portal-number">0{index + 1}</span>
              </div>
              <h3>{portal.title}</h3>
              <p>{portal.description}</p>
              <span className="portal-link">Open portal <span aria-hidden="true">↗</span></span>
            </Link>
          ))}
        </div>
      </section>

      <footer className="site-footer">
        <span className="footer-motto">Learning together. Growing together.</span>
        <span>UMOJA SENIOR SCHOOL</span>
      </footer>
    </main>
  );
}
