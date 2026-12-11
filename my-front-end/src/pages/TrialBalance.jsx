import { useEffect, useMemo, useState } from 'react';
import { getTrialBalance } from '../api';

const money = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export default function TrialBalance() {
  const [accounts, setAccounts] = useState([]);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    let isCurrent = true;

    const loadAccounts = async () => {
      setLoading(true);
      setError('');
      try {
        const data = await getTrialBalance();
        const rows = Array.isArray(data) ? data : data?.results || data?.rows || [];
        if (isCurrent) {
          setReport(data);
          setAccounts(Array.isArray(rows) ? rows : []);
        }
      } catch (requestError) {
        console.error('Failed to load trial balance.', requestError);
        if (isCurrent) setError('We couldn’t load the trial balance. Check your connection and try again.');
      } finally {
        if (isCurrent) setLoading(false);
      }
    };

    void loadAccounts();
    return () => {
      isCurrent = false;
    };
  }, [retryCount]);

  const filteredAccounts = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();
    if (!normalizedQuery) return accounts;
    return accounts.filter((account) => (
      [account.account_code, account.account_name, account.account_type]
        .some((value) => String(value || '').toLowerCase().includes(normalizedQuery))
    ));
  }, [accounts, query]);

  const totals = useMemo(() => accounts.reduce((result, account) => ({
    debit: result.debit + (Number(account.debit) || 0),
    credit: result.credit + (Number(account.credit) || 0),
  }), { debit: 0, credit: 0 }), [accounts]);

  return (
    <section className="finance-page">
      <div className="finance-page-heading">
        <div>
          <p className="finance-eyebrow"><span /> FINANCIAL REPORTS</p>
          <h1>Trial balance</h1>
          <p className="finance-page-description">A clear view of account balances and the health of your books.</p>
        </div>
        <div className="finance-date-card">
          <span>REPORT DATE</span>
          <strong>{report?.as_of || new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}</strong>
        </div>
      </div>

      <div className="finance-stat-grid">
        <article className="finance-stat-card">
          <span className="finance-stat-icon">AC</span>
          <div><p>Accounts listed</p><strong>{accounts.length}</strong></div>
        </article>
        <article className="finance-stat-card">
          <span className="finance-stat-icon finance-stat-icon-green">DR</span>
          <div><p>Total debits</p><strong>{money.format(totals.debit)}</strong></div>
        </article>
        <article className="finance-stat-card">
          <span className="finance-stat-icon finance-stat-icon-gold">CR</span>
          <div><p>Total credits</p><strong>{money.format(totals.credit)}</strong></div>
        </article>
      </div>

      <section className="finance-panel">
        <div className="finance-panel-heading">
          <div>
            <h2>Account balances</h2>
            <p>Review debits and credits across the chart of accounts.</p>
          </div>
          <label className="finance-search">
            <span aria-hidden="true">⌕</span>
            <input
              type="search"
              aria-label="Search accounts"
              placeholder="Search accounts"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
        </div>

        {error ? (
          <div className="finance-state finance-state-error" role="alert">
            <strong>Report unavailable</strong>
            <p>{error}</p>
            <button type="button" onClick={() => setRetryCount((count) => count + 1)}>Try again</button>
          </div>
        ) : loading ? (
          <div className="finance-state" role="status">Loading account balances…</div>
        ) : accounts.length === 0 ? (
          <div className="finance-state">
            <span className="finance-empty-mark">TB</span>
            <strong>No account balances yet</strong>
            <p>When transactions are available, they’ll appear here.</p>
          </div>
        ) : filteredAccounts.length === 0 ? (
          <div className="finance-state">No accounts match “{query}”. Try another search.</div>
        ) : (
          <div className="finance-table-wrap">
            <table className="finance-table">
              <thead>
                <tr>
                  <th>Account code</th>
                  <th>Account name</th>
                  <th>Account type</th>
                  <th className="is-numeric">Debit</th>
                  <th className="is-numeric">Credit</th>
                </tr>
              </thead>
              <tbody>
                {filteredAccounts.map((account, index) => (
                  <tr key={account.account_code || `${account.account_name}-${index}`}>
                      <td><span className="finance-code">{account.account_code || '—'}</span></td>
                      <td className="finance-primary-cell">{account.account_name || 'Unnamed account'}</td>
                      <td><span className="finance-type-pill">{account.account_type || '—'}</span></td>
                    <td className="is-numeric">{money.format(Number(account.debit) || 0)}</td>
                    <td className="is-numeric">{money.format(Number(account.credit) || 0)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th colSpan="3">Total</th>
                  <th className="is-numeric">{money.format(totals.debit)}</th>
                  <th className="is-numeric">{money.format(totals.credit)}</th>
                </tr>
              </tfoot>
            </table>
          </div>
        )}
        {!loading && !error && accounts.length > 0 && (
          <div className="finance-table-footer">
            Showing {filteredAccounts.length} of {accounts.length} accounts
          </div>
        )}
      </section>
    </section>
  );
}
