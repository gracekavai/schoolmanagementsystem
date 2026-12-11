import { useEffect, useMemo, useState } from 'react';
import { getFeeRegister } from '../api';

const currency = new Intl.NumberFormat(undefined, {
  style: 'currency',
  currency: 'KES',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatDate(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

export default function FeeRegister() {
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    let isCurrent = true;

    const loadRecords = async () => {
      setLoading(true);
      setError('');
      try {
        const data = await getFeeRegister();
        const rows = Array.isArray(data) ? data : data?.results || data?.rows || [];
        if (isCurrent) setRecords(Array.isArray(rows) ? rows : []);
      } catch (requestError) {
        console.error('Failed to load fee register.', requestError);
        if (isCurrent) setError('We couldn’t load the fee register. Check your connection and try again.');
      } finally {
        if (isCurrent) setLoading(false);
      }
    };

    void loadRecords();
    return () => {
      isCurrent = false;
    };
  }, [retryCount]);

  const filteredRecords = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();
    if (!normalizedQuery) return records;
    return records.filter((fee) => (
      [fee.id, fee.student_name, fee.description, fee.posting_status, fee.journal_entry_number]
        .some((value) => String(value || '').toLowerCase().includes(normalizedQuery))
    ));
  }, [records, query]);

  const totalAmount = useMemo(
    () => records.reduce((total, fee) => total + (Number(fee.amount) || 0), 0),
    [records],
  );
  const postedCount = records.filter((fee) => fee.posting_status === 'POSTED').length;

  return (
    <section className="finance-page">
      <div className="finance-page-heading">
        <div>
          <p className="finance-eyebrow"><span /> STUDENT ACCOUNTS</p>
          <h1>Fee register</h1>
          <p className="finance-page-description">Keep track of student charges and their posting status.</p>
        </div>
        <div className="finance-date-card">
          <span>UPDATED</span>
          <strong>{new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}</strong>
        </div>
      </div>

      <div className="finance-stat-grid">
        <article className="finance-stat-card">
          <span className="finance-stat-icon">FR</span>
          <div><p>Total records</p><strong>{records.length}</strong></div>
        </article>
        <article className="finance-stat-card">
          <span className="finance-stat-icon finance-stat-icon-green">OK</span>
          <div><p>Posted charges</p><strong>{postedCount}</strong></div>
        </article>
        <article className="finance-stat-card">
          <span className="finance-stat-icon finance-stat-icon-gold">KES</span>
          <div><p>Recorded charges</p><strong>{currency.format(totalAmount)}</strong></div>
        </article>
      </div>

      <section className="finance-panel">
        <div className="finance-panel-heading">
          <div>
            <h2>All fee charges</h2>
            <p>Search by student, description, status, or journal number.</p>
          </div>
          <label className="finance-search">
            <span aria-hidden="true">⌕</span>
            <input
              type="search"
              aria-label="Search fee charges"
              placeholder="Search fee charges"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
        </div>

        {error ? (
          <div className="finance-state finance-state-error" role="alert">
            <strong>Fee register unavailable</strong>
            <p>{error}</p>
            <button type="button" onClick={() => setRetryCount((count) => count + 1)}>Try again</button>
          </div>
        ) : loading ? (
          <div className="finance-state" role="status">Loading fee charges…</div>
        ) : records.length === 0 ? (
          <div className="finance-state">
            <span className="finance-empty-mark">FR</span>
            <strong>No fee charges yet</strong>
            <p>New student fee charges will be listed here.</p>
          </div>
        ) : filteredRecords.length === 0 ? (
          <div className="finance-state">No charges match “{query}”. Try another search.</div>
        ) : (
          <div className="finance-table-wrap">
            <table className="finance-table fee-register-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Student</th>
                  <th>Description</th>
                  <th className="is-numeric">Amount</th>
                  <th>Status</th>
                  <th>Date</th>
                  <th>Journal no.</th>
                </tr>
              </thead>
              <tbody>
                {filteredRecords.map((fee, index) => (
                  <tr key={fee.id ?? index}>
                    <td><span className="finance-code">#{fee.id ?? '—'}</span></td>
                    <td className="finance-primary-cell">{fee.student_name || '—'}</td>
                    <td>{fee.description || '—'}</td>
                    <td className="is-numeric">{currency.format(Number(fee.amount) || 0)}</td>
                    <td>
                      <span className={`finance-status-pill${fee.posting_status === 'POSTED' ? ' is-posted' : ''}`}>
                        <span />{fee.posting_status || 'Pending'}
                      </span>
                    </td>
                    <td>{formatDate(fee.created_at)}</td>
                    <td>{fee.journal_entry_number || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {!loading && !error && records.length > 0 && (
          <div className="finance-table-footer">
            Showing {filteredRecords.length} of {records.length} charges
          </div>
        )}
      </section>
    </section>
  );
}
