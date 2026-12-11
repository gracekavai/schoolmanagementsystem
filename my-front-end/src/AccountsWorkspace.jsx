import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import api from './api';
import PayrollWorkspace from './PayrollWorkspace';
import './App.css';

const sections = [
  { id: 'overview', label: 'Overview', short: 'OV' },
  { id: 'students', label: 'Students', short: 'ST' },
  { id: 'charges', label: 'Fee charges', short: 'CH' },
  { id: 'payments', label: 'Payments', short: 'PM' },
  { id: 'transfers', label: 'Cash transfers', short: 'CT' },
  { id: 'payroll', label: 'Payroll', short: 'PR' },
  { id: 'reports', label: 'Reports', short: 'RP' },
  { id: 'journals', label: 'Journal', short: 'JL' },
  { id: 'setup', label: 'School setup', short: 'SC' },
];

const reportOptions = [
  { id: 'trial-balance', label: 'Trial balance', endpoint: '/reports/trial-balance/' },
  { id: 'balance-sheet', label: 'Balance sheet', endpoint: '/reports/balance-sheet/' },
  { id: 'outstanding-students', label: 'Outstanding by student', endpoint: '/reports/outstanding-by-student/' },
  { id: 'outstanding-classes', label: 'Outstanding by class', endpoint: '/reports/outstanding-by-class/' },
  { id: 'fee-collection', label: 'Fee collection', endpoint: '/reports/fee-collection/' },
  { id: 'cashbook', label: 'Cashbook', endpoint: '/reports/cashbook/' },
  { id: 'income-statement', label: 'Income statement', endpoint: '/reports/income-statement/' },
];

const asOfReportIds = new Set([
  'trial-balance',
  'balance-sheet',
  'outstanding-students',
  'outstanding-classes',
]);

function getRows(payload) {
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload?.results)) return payload.results;
  if (Array.isArray(payload?.rows)) return payload.rows;
  return [];
}

function showValue(value) {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'object') return value.name || value.account_name || JSON.stringify(value);
  return String(value);
}

function getErrorMessage(error) {
  const data = error.response?.data;
  if (typeof data?.detail === 'string') return data.detail;
  if (typeof data?.error === 'string') return data.error;
  if (data && typeof data === 'object') {
    const message = Object.entries(data)
      .map(([field, messages]) => `${field.replaceAll('_', ' ')}: ${Array.isArray(messages) ? messages.join(', ') : messages}`)
      .join(' · ');
    if (message) return message;
  }
  return error.message || 'Something went wrong. Please try again.';
}

function RecordTable({ rows, columns, emptyMessage }) {
  if (!rows.length) return <div className="workspace-empty">{emptyMessage}</div>;
  return (
    <div className="workspace-table-wrap" role="region" aria-label="Records" tabIndex="0">
      <table className="workspace-table">
        <thead><tr>{columns.map(([key, label]) => <th key={key} scope="col">{label}</th>)}</tr></thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={row.id ?? row.admission_number ?? index}>
              {columns.map(([key]) => <td key={key}>{showValue(row[key])}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function formatReportAmount(value) {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return showValue(value);
  return `KSh ${amount.toLocaleString('en-KE', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function ReportMetrics({ items }) {
  if (!items.length) return null;
  return (
    <div className="workspace-report-metrics">
      {items.map(({ label, value, format }) => (
        <div className="workspace-report-metric" key={label}>
          <span>{label}</span>
          <strong>{format === 'number' ? Number(value).toLocaleString() : formatReportAmount(value)}</strong>
        </div>
      ))}
    </div>
  );
}

function ReportBalanceSection({ title, rows }) {
  return (
    <section className="workspace-report-subsection">
      <h3>{title}</h3>
      <RecordTable
        rows={rows}
        columns={[
          ['account_code', 'Code'],
          ['account_name', 'Account'],
          ['balance', 'Balance (KSh)'],
        ]}
        emptyMessage={`No ${title.toLowerCase()} balances.`}
      />
    </section>
  );
}

function PageTitle({ eyebrow, title, description, action }) {
  return (
    <div className="workspace-page-title">
      <div><p className="finance-eyebrow"><span /> {eyebrow}</p><h1>{title}</h1><p>{description}</p></div>
      {action}
    </div>
  );
}

export default function AccountsWorkspace() {
  const today = new Date().toISOString().slice(0, 10);
  const monthStart = `${today.slice(0, 7)}-01`;
  const [profile, setProfile] = useState(null);
  const [activeSection, setActiveSection] = useState('overview');
  const [activeForm, setActiveForm] = useState('');
  const [records, setRecords] = useState({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reportId, setReportId] = useState('trial-balance');
  const [reportAsOf, setReportAsOf] = useState(today);
  const [report, setReport] = useState(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState('');

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const endpoints = [
        ['profile', '/auth/me/'],
        ['students', '/students/'],
        ['classes', '/classes/'],
        ['feeStructures', '/fee-structures/'],
        ['charges', '/charges/'],
        ['payments', '/payments/'],
        ['accounts', '/accounts/'],
        ['financialYears', '/financial-years/'],
        ['periods', '/periods/'],
        ['paymentMethods', '/payment-methods/'],
        ['journals', '/journals/'],
      ];
      const responses = await Promise.all(endpoints.map(([, endpoint]) => api.get(endpoint)));
      const nextRecords = Object.fromEntries(endpoints.map(([key], index) => [key, responses[index].data]));
      setProfile(nextRecords.profile);
      setRecords(nextRecords);
    } catch (requestError) {
      console.error('Failed to load accounting workspace.', requestError);
      setError(getErrorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const students = getRows(records.students);
  const charges = getRows(records.charges);
  const payments = getRows(records.payments);
  const classes = getRows(records.classes);
  const feeStructures = getRows(records.feeStructures);
  const journals = getRows(records.journals);
  const accounts = getRows(records.accounts);
  const paymentMethods = getRows(records.paymentMethods);
  const cashAccountIds = new Set(
    paymentMethods.filter((mapping) => mapping.is_active).map((mapping) => String(mapping.account)),
  );
  const cashAccounts = accounts.filter((account) => (
    account.is_active
    && account.account_type === 'ASSET'
    && cashAccountIds.has(String(account.id))
  ));
  const cashTransfers = journals.filter((entry) => entry.source_type === 'CASH_TRANSFER');
  const setupRows = useMemo(() => [
    { title: 'School classes', rows: getRows(records.classes), columns: [['grade', 'Grade'], ['stream', 'Stream']] },
    { title: 'Fee structures', rows: getRows(records.feeStructures), columns: [['grade', 'Grade'], ['academic_year', 'Academic year'], ['amount', 'Amount (KSh)']] },
    { title: 'Chart of accounts', rows: getRows(records.accounts), columns: [['account_code', 'Code'], ['account_name', 'Account'], ['account_type', 'Type'], ['normal_balance', 'Normal balance']] },
    { title: 'Financial years', rows: getRows(records.financialYears), columns: [['name', 'Name'], ['start_date', 'Start'], ['end_date', 'End'], ['is_active', 'Active'], ['is_closed', 'Closed']] },
    { title: 'Accounting periods', rows: getRows(records.periods), columns: [['name', 'Period'], ['financial_year_name', 'Financial year'], ['start_date', 'Start'], ['end_date', 'End'], ['status', 'Status']] },
    { title: 'Payment methods', rows: getRows(records.paymentMethods), columns: [['payment_method', 'Method'], ['account_code', 'Account code'], ['is_active', 'Active']] },
  ], [records]);

  const balances = useMemo(() => students.reduce((summary, student) => {
    const amount = Number(student.balance) || 0;
    return { total: summary.total + amount, owing: summary.owing + (amount > 0 ? 1 : 0) };
  }, { total: 0, owing: 0 }), [students]);

  const submitRecord = async (event, endpoint, label, transform = (form) => form) => {
    event.preventDefault();
    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      const formValues = Object.fromEntries(new FormData(event.currentTarget).entries());
      await api.post(endpoint, transform(formValues));
      setNotice(label === 'Student'
        ? 'Student admitted. Their portal login is ready: use their registered name and admission number.'
        : `${label} saved successfully.`);
      setActiveForm('');
      await loadWorkspace();
    } catch (requestError) {
      console.error(`Failed to save ${label.toLowerCase()}.`, requestError);
      setError(getErrorMessage(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const runReport = async (event) => {
    event.preventDefault();
    const selected = reportOptions.find((option) => option.id === reportId);
    const formValues = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    if (asOfReportIds.has(reportId)) {
      params.set('as_of', String(formValues.get('as_of')));
    } else if (['cashbook', 'income-statement', 'fee-collection'].includes(reportId)) {
      params.set('start', String(formValues.get('start')));
      params.set('end', String(formValues.get('end')));
    }
    setReportLoading(true);
    setReportError('');
    try {
      const response = await api.get(`${selected.endpoint}${params.size ? `?${params.toString()}` : ''}`);
      setReport(response.data);
    } catch (requestError) {
      console.error('Failed to load selected finance report.', requestError);
      setReportError(getErrorMessage(requestError));
    } finally {
      setReportLoading(false);
    }
  };

  const identity = profile?.username || 'Accounts team';
  const isAllowed = profile?.is_superuser === true
    || ['BURSAR', 'SCHOOL_ADMIN', 'PRINCIPAL'].includes(profile?.role);
  const visibleSections = sections.filter((section) => (
    section.id !== 'payroll' || profile?.role === 'BURSAR' || profile?.is_superuser === true
  ));

  if (loading) {
    return <main className="staff-loading"><div className="staff-loading-card"><span className="staff-loading-mark">U</span><span className="staff-loading-spinner" /><strong>Preparing your accounts workspace</strong><p>Loading students, transactions, and reports…</p></div></main>;
  }

  if (!isAllowed || error && !profile) {
    return (
      <main className="staff-page">
        <header className="staff-header"><Link className="brand" to="/"><span className="brand-mark">U</span><span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span></Link></header>
        <div className="workspace-access-error"><strong>{isAllowed ? 'Workspace unavailable' : 'Access not available'}</strong><p>{error || 'Your account does not have access to the accounts workspace.'}</p><Link to="/">Return to portals</Link></div>
      </main>
    );
  }

  return (
    <main className="workspace-page staff-page">
      <header className="staff-header">
        <Link className="brand" to="/" aria-label="Umoja Senior School home"><span className="brand-mark">U</span><span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span></Link>
        <div className="staff-account">
          <span className="staff-profile"><span className="staff-profile-avatar">{identity.slice(0, 1).toUpperCase()}</span><span><strong>{identity}</strong><small>{profile.role.replaceAll('_', ' ')}</small></span></span>
          <button type="button" onClick={async () => { try { await api.post('/auth/logout/'); window.location.assign('/'); } catch (logoutError) { setError(getErrorMessage(logoutError)); } }}>Sign out</button>
        </div>
      </header>

      <div className="workspace-layout">
        <aside className="workspace-sidebar">
          <p>ACCOUNTS WORKSPACE</p>
          <nav aria-label="Accounts workspace navigation">
            {visibleSections.map((section) => (
              <button type="button" key={section.id} className={activeSection === section.id ? 'is-active' : ''} onClick={() => { setActiveSection(section.id); setActiveForm(''); setError(''); setNotice(''); }}>
                <span>{section.short}</span>{section.label}<b aria-hidden="true">›</b>
              </button>
            ))}
          </nav>
          <div className="workspace-sidebar-foot"><span /> Secure school finance</div>
        </aside>

        <section className="workspace-main">
          <div className="workspace-welcome">
            <div><p className="finance-eyebrow"><span /> FINANCE & ADMINISTRATION</p><h1>{activeSection === 'overview' ? `Welcome, ${identity}` : sections.find((item) => item.id === activeSection)?.label}</h1><p>Manage student accounts and school finances with confidence.</p></div>
            <div className="workspace-date">{new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}<span><i /> System connected</span></div>
          </div>

          {(error || notice) && <div className={`workspace-alert${error ? ' is-error' : ''}`} role={error ? 'alert' : 'status'}>{error || notice}</div>}

          {activeSection === 'payroll' && <PayrollWorkspace />}

          {activeSection === 'overview' && (
            <>
              <div className="workspace-stat-grid">
                <article><span className="workspace-stat-icon">ST</span><div><p>Enrolled students</p><strong>{students.length}</strong><small>Student records</small></div></article>
                <article><span className="workspace-stat-icon is-gold">BL</span><div><p>Outstanding balance</p><strong>KSh {balances.total.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong><small>{balances.owing} accounts with a balance</small></div></article>
                <article><span className="workspace-stat-icon is-green">PM</span><div><p>Payments recorded</p><strong>{payments.length}</strong><small>All-time payment records</small></div></article>
                <article><span className="workspace-stat-icon is-blue">CH</span><div><p>Fee charges</p><strong>{charges.length}</strong><small>All-time charges</small></div></article>
              </div>
              <div className="workspace-section-heading"><div><h2>Quick actions</h2><p>Common tasks for your finance office</p></div></div>
              <div className="workspace-action-grid">
                {[
                  ['students', 'Admit a student', 'Create a student record and class placement.', 'ST'],
                  ['charges', 'Post a fee charge', 'Add a charge to a student account.', 'CH'],
                  ['payments', 'Record a payment', 'Post a payment and issue a receipt reference.', 'PM'],
                  ['reports', 'View financial reports', 'Review balances, collection, and cash movement.', 'RP'],
                ].map(([section, title, description, icon]) => (
                  <button type="button" key={section} onClick={() => { setActiveSection(section); setActiveForm(section === 'students' || section === 'charges' || section === 'payments' ? section : ''); }}>
                    <span>{icon}</span><strong>{title}</strong><small>{description}</small><b aria-hidden="true">→</b>
                  </button>
                ))}
              </div>
              <section className="workspace-panel"><div className="workspace-section-heading"><div><h2>Recent payments</h2><p>Latest student payments on record</p></div><button type="button" className="workspace-text-button" onClick={() => setActiveSection('payments')}>View all →</button></div><RecordTable rows={payments.slice(0, 5)} columns={[['student_name', 'Student'], ['amount', 'Amount (KSh)'], ['payment_method', 'Method'], ['payment_date', 'Date'], ['posting_status', 'Status']]} emptyMessage="No payments have been recorded yet." /></section>
            </>
          )}

          {activeSection === 'students' && (
            <>
              <PageTitle eyebrow="STUDENT RECORDS" title="Students" description="Admit learners and keep class and account details up to date." action={<button type="button" className="workspace-primary-button" onClick={() => setActiveForm(activeForm === 'students' ? '' : 'students')}>+ Admit student</button>} />
              {activeForm === 'students' && (
                <form className="workspace-form-card" onSubmit={(event) => submitRecord(event, '/students/', 'Student', (values) => ({ ...values, school_class: Number(values.school_class), is_active: event.currentTarget.elements.is_active.checked }))}>
                  <div className="workspace-form-heading"><div><h2>New student</h2><p>Enter the student’s admission details.</p></div><button type="button" aria-label="Close form" onClick={() => setActiveForm('')}>×</button></div>
                  <div className="workspace-form-grid">
                    <label>Admission number<input name="admission_number" required /></label>
                    <label>First name<input name="first_name" required /></label>
                    <label>Middle name<input name="middle_name" /></label>
                    <label>Last name<input name="last_name" required /></label>
                    <label>Class<select name="school_class" required defaultValue=""><option value="" disabled>Select a class</option>{classes.map((schoolClass) => <option key={schoolClass.id} value={schoolClass.id}>Grade {schoolClass.grade}{schoolClass.stream ? ` · ${schoolClass.stream}` : ''}</option>)}</select></label>
                    <label>Admission date<input name="admission_date" type="date" defaultValue={today} required /></label>
                    <label>Opening balance (KSh)<input name="opening_balance" type="number" min="0" step="0.01" defaultValue="0.00" /></label>
                    <label className="workspace-checkbox"><input name="is_active" type="checkbox" value="true" defaultChecked /> Active student</label>
                  </div>
                  <div className="workspace-form-actions"><button type="button" className="workspace-secondary-button" onClick={() => setActiveForm('')}>Cancel</button><button type="submit" className="workspace-primary-button" disabled={submitting}>{submitting ? 'Saving…' : 'Save student'}</button></div>
                </form>
              )}
              <section className="workspace-panel"><div className="workspace-section-heading"><div><h2>Student register</h2><p>{students.length} students in the system</p></div></div><RecordTable rows={students} columns={[['admission_number', 'Admission no.'], ['first_name', 'First name'], ['middle_name', 'Middle name'], ['last_name', 'Last name'], ['school_class_name', 'Class'], ['balance', 'Balance (KSh)'], ['is_active', 'Status']]} emptyMessage="No students are registered yet." /></section>
            </>
          )}

          {activeSection === 'charges' && (
            <>
              <PageTitle eyebrow="STUDENT ACCOUNTS" title="Fee charges" description="Create and post charges directly to a student account." action={<button type="button" className="workspace-primary-button" onClick={() => setActiveForm(activeForm === 'charges' ? '' : 'charges')}>+ New charge</button>} />
              {activeForm === 'charges' && (
                <form className="workspace-form-card" onSubmit={(event) => submitRecord(event, '/charges/create-and-post/', 'Fee charge', (values) => ({ ...values, student: Number(values.student), fee_structure: values.fee_structure ? Number(values.fee_structure) : null }))}>
                  <div className="workspace-form-heading"><div><h2>Post a student charge</h2><p>The charge will be posted to the general ledger.</p></div><button type="button" aria-label="Close form" onClick={() => setActiveForm('')}>×</button></div>
                  <div className="workspace-form-grid">
                    <label>Student<select name="student" required defaultValue=""><option value="" disabled>Select a student</option>{students.map((student) => <option key={student.id} value={student.id}>{student.admission_number} · {student.first_name} {student.last_name}</option>)}</select></label>
                    <label>Description<input name="description" maxLength="200" required placeholder="e.g. Term 1 tuition" /></label>
                    <label>Amount (KSh)<input name="amount" type="number" min="0.01" step="0.01" required /></label>
                    <label>Charge date<input name="charge_date" type="date" defaultValue={today} required /></label>
                    <label>Fee structure<select name="fee_structure" defaultValue=""><option value="">No linked fee structure</option>{feeStructures.map((fee) => <option key={fee.id} value={fee.id}>Grade {fee.grade} · {fee.academic_year} · KSh {fee.amount}</option>)}</select></label>
                  </div>
                  <div className="workspace-form-actions"><button type="button" className="workspace-secondary-button" onClick={() => setActiveForm('')}>Cancel</button><button type="submit" className="workspace-primary-button" disabled={submitting}>{submitting ? 'Posting…' : 'Post charge'}</button></div>
                </form>
              )}
              <section className="workspace-panel"><div className="workspace-section-heading"><div><h2>Charge register</h2><p>{charges.length} fee charges recorded</p></div></div><RecordTable rows={charges} columns={[['student_name', 'Student'], ['description', 'Description'], ['amount', 'Amount (KSh)'], ['charge_date', 'Date'], ['posting_status', 'Status'], ['journal_entry_number', 'Journal no.']]} emptyMessage="No charges have been posted yet." /></section>
            </>
          )}

          {activeSection === 'payments' && (
            <>
              <PageTitle eyebrow="CASH RECEIPTS" title="Payments" description="Record student payments and create a linked accounting entry." action={<button type="button" className="workspace-primary-button" onClick={() => setActiveForm(activeForm === 'payments' ? '' : 'payments')}>+ Record payment</button>} />
              {activeForm === 'payments' && (
                <form className="workspace-form-card" onSubmit={(event) => submitRecord(event, '/payments/create-and-post/', 'Payment', (values) => ({ ...values, student: Number(values.student) }))}>
                  <div className="workspace-form-heading"><div><h2>Record a payment</h2><p>Confirm the student and payment reference before posting.</p></div><button type="button" aria-label="Close form" onClick={() => setActiveForm('')}>×</button></div>
                  <div className="workspace-form-grid">
                    <label>Student<select name="student" required defaultValue=""><option value="" disabled>Select a student</option>{students.map((student) => <option key={student.id} value={student.id}>{student.admission_number} · {student.first_name} {student.last_name}</option>)}</select></label>
                    <label>Amount received (KSh)<input name="amount" type="number" min="0.01" step="0.01" required /></label>
                    <label>Payment method<select name="payment_method" required defaultValue="CASH"><option value="CASH">Cash</option><option value="MPESA">M-Pesa</option><option value="BANK">Bank transfer</option><option value="CHEQUE">Cheque</option><option value="OTHER">Other</option></select></label>
                    <label>Payment date<input name="payment_date" type="date" defaultValue={today} required /></label>
                    <label>Transaction reference<input name="transaction_reference" maxLength="100" placeholder="M-Pesa code or bank reference" /></label>
                    <label>Receipt number<input name="receipt_number" maxLength="50" placeholder="Optional" /></label>
                    <label className="workspace-form-span">Description<input name="description" maxLength="200" placeholder="Optional payment note" /></label>
                  </div>
                  <div className="workspace-form-actions"><button type="button" className="workspace-secondary-button" onClick={() => setActiveForm('')}>Cancel</button><button type="submit" className="workspace-primary-button" disabled={submitting}>{submitting ? 'Posting…' : 'Post payment'}</button></div>
                </form>
              )}
              <section className="workspace-panel"><div className="workspace-section-heading"><div><h2>Payment register</h2><p>{payments.length} payments recorded</p></div></div><RecordTable rows={payments} columns={[['receipt_number', 'Receipt'], ['student_name', 'Student'], ['amount', 'Amount (KSh)'], ['payment_method', 'Method'], ['transaction_reference', 'Reference'], ['payment_date', 'Date'], ['posting_status', 'Status'], ['journal_entry_number', 'Journal no.']]} emptyMessage="No payments have been recorded yet." /></section>
            </>
          )}

          {activeSection === 'transfers' && (
            <>
              <PageTitle
                eyebrow="CASH MANAGEMENT"
                title="Cash and bank transfers"
                description="Move funds between mapped cash and bank accounts. Each transfer posts both sides to the general ledger and cash book."
              />
              {cashAccounts.length < 2 && (
                <p className="workspace-alert" role="status">
                  Map at least two active asset accounts to payment methods in School Setup before recording transfers.
                </p>
              )}
              <form
                className="workspace-form-card"
                onSubmit={(event) => submitRecord(
                  event,
                  '/cash-transfers/',
                  'Cash transfer',
                  (values) => ({
                    source_account: Number(values.source_account),
                    destination_account: Number(values.destination_account),
                    amount: values.amount,
                    transfer_date: values.transfer_date,
                    memo: values.memo.trim(),
                    external_reference: values.external_reference.trim(),
                  }),
                )}
              >
                <div className="workspace-form-heading">
                  <div><h2>Record a transfer</h2><p>Cash to bank: debit Bank, credit Cash. Bank to cash: debit Cash, credit Bank.</p></div>
                </div>
                <div className="workspace-form-grid">
                  <label>From account
                    <select name="source_account" required defaultValue="">
                      <option value="" disabled>Select source account</option>
                      {cashAccounts.map((account) => (
                        <option key={account.id} value={account.id}>{account.account_code} · {account.account_name}</option>
                      ))}
                    </select>
                  </label>
                  <label>To account
                    <select name="destination_account" required defaultValue="">
                      <option value="" disabled>Select destination account</option>
                      {cashAccounts.map((account) => (
                        <option key={account.id} value={account.id}>{account.account_code} · {account.account_name}</option>
                      ))}
                    </select>
                  </label>
                  <label>Amount (KSh)<input name="amount" type="number" min="0.01" step="0.01" required /></label>
                  <label>Transfer date<input name="transfer_date" type="date" defaultValue={today} required /></label>
                  <label>Reference<input name="external_reference" maxLength="100" placeholder="Bank slip or transaction reference" /></label>
                  <label>Memo<input name="memo" maxLength="255" required placeholder="e.g. Cash deposit to operating bank" /></label>
                </div>
                <div className="workspace-form-actions">
                  <button type="submit" className="workspace-primary-button" disabled={submitting || cashAccounts.length < 2}>
                    {submitting ? 'Posting transfer…' : 'Post transfer'}
                  </button>
                </div>
              </form>
              <section className="workspace-panel">
                <div className="workspace-section-heading">
                  <div><h2>Transfer register</h2><p>{cashTransfers.length} posted cash/bank transfers</p></div>
                </div>
                <RecordTable
                  rows={cashTransfers}
                  columns={[
                    ['entry_number', 'Journal no.'],
                    ['entry_date', 'Date'],
                    ['memo', 'Description'],
                    ['external_reference', 'Reference'],
                    ['total_debits', 'Amount (KSh)'],
                    ['status', 'Status'],
                  ]}
                  emptyMessage="No cash or bank transfers have been posted."
                />
              </section>
            </>
          )}

          {activeSection === 'reports' && (
            <>
              <PageTitle eyebrow="FINANCIAL INSIGHT" title="Reports" description="Explore account balances, collections, and cash movements." />
              <form className="workspace-report-form" onSubmit={runReport}>
                <label>Report<select value={reportId} onChange={(event) => { setReportId(event.target.value); setReport(null); }}><optgroup label="Balance reports"><option value="trial-balance">Trial balance</option><option value="balance-sheet">Balance sheet</option><option value="outstanding-students">Outstanding by student</option><option value="outstanding-classes">Outstanding by class</option></optgroup><optgroup label="Date range reports"><option value="fee-collection">Fee collection</option><option value="cashbook">Cashbook</option><option value="income-statement">Income statement</option></optgroup></select></label>
                {asOfReportIds.has(reportId) && (
                  <label>As of date
                    <input
                      type="date"
                      name="as_of"
                      value={reportAsOf}
                      onChange={(event) => setReportAsOf(event.target.value)}
                      required
                    />
                  </label>
                )}
                {['cashbook', 'income-statement', 'fee-collection'].includes(reportId) && <><label>From<input type="date" name="start" defaultValue={monthStart} required /></label><label>To<input type="date" name="end" defaultValue={today} required /></label></>}
                <button className="workspace-primary-button" type="submit" disabled={reportLoading}>{reportLoading ? 'Loading…' : 'Run report'}</button>
              </form>
              {reportError && <p className="workspace-alert is-error" role="alert">{reportError}</p>}
              {report && (() => {
                const rows = getRows(report.rows || report);
                let columns = [];
                let printableRows = rows;
                let emptyMessage = 'No report rows for this period.';
                let metrics = [];

                if (reportId === 'trial-balance') {
                  columns = [
                    ['account_code', 'Code'],
                    ['account_name', 'Account'],
                    ['account_type', 'Type'],
                    ['debit', 'Debit (KSh)'],
                    ['credit', 'Credit (KSh)'],
                  ];
                  metrics = [
                    { label: 'Total debits', value: report.total_debits },
                    { label: 'Total credits', value: report.total_credits },
                  ];
                } else if (reportId === 'income-statement') {
                  printableRows = [
                    ...(report.income_rows || []).map((row) => ({ ...row, category: 'Income' })),
                    ...(report.expense_rows || []).map((row) => ({ ...row, category: 'Expense' })),
                  ];
                  columns = [
                    ['category', 'Category'],
                    ['account_code', 'Code'],
                    ['account_name', 'Account'],
                    ['amount', 'Amount (KSh)'],
                  ];
                  metrics = [
                    { label: 'Total income', value: report.total_income },
                    { label: 'Total expenses', value: report.total_expense },
                    { label: 'Net profit', value: report.net_profit },
                  ];
                } else if (reportId === 'fee-collection') {
                  printableRows = Object.entries(report.by_method || {}).map(([method, amount]) => ({
                    payment_method: method.replaceAll('_', ' '),
                    amount: formatReportAmount(amount),
                  }));
                  columns = [
                    ['payment_method', 'Payment method'],
                    ['amount', 'Collected (KSh)'],
                  ];
                  metrics = [{ label: 'Total collected', value: report.total }];
                } else if (reportId === 'outstanding-students') {
                  columns = [
                    ['admission_number', 'Admission no.'],
                    ['name', 'Student'],
                    ['school_class', 'Class'],
                    ['balance', 'Balance (KSh)'],
                  ];
                  metrics = [
                    { label: 'Students with balances', value: rows.length, format: 'number' },
                    { label: 'Net student balance', value: rows.reduce((total, row) => total + Number(row.balance || 0), 0) },
                  ];
                } else if (reportId === 'outstanding-classes') {
                  columns = [
                    ['class', 'Class'],
                    ['students', 'Students'],
                    ['total', 'Balance (KSh)'],
                  ];
                  metrics = [
                    { label: 'Classes', value: rows.length, format: 'number' },
                    { label: 'Net class balance', value: rows.reduce((total, row) => total + Number(row.total || 0), 0) },
                  ];
                } else if (reportId === 'cashbook') {
                  columns = [
                    ['date', 'Date'],
                    ['entry_number', 'Entry no.'],
                    ['account', 'Account'],
                    ['description', 'Description'],
                    ['receipt_in', 'Received (KSh)'],
                    ['payment_out', 'Paid (KSh)'],
                  ];
                }

                const dateDescription = report.as_of
                  ? `As of ${report.as_of}`
                  : report.start && report.end
                    ? `${report.start} — ${report.end}`
                    : asOfReportIds.has(reportId)
                      ? `As of ${reportAsOf}`
                      : 'Report results';

                if (reportId === 'balance-sheet') {
                  const balanceRows = (accountRows, normalSide) => (accountRows || []).map((row) => ({
                    account_code: row.account_code,
                    account_name: row.account_name,
                    balance: formatReportAmount(normalSide === 'debit'
                      ? Number(row.debit || 0) - Number(row.credit || 0)
                      : Number(row.credit || 0) - Number(row.debit || 0)),
                  }));
                  const equityRows = balanceRows(report.equity, 'credit');
                  equityRows.push({
                    account_code: '—',
                    account_name: 'Unclosed net profit',
                    balance: formatReportAmount(report.net_profit_for_period),
                  });
                  return (
                    <section className="workspace-panel">
                      <div className="workspace-section-heading">
                        <div><h2>Balance sheet</h2><p>{dateDescription}</p></div>
                      </div>
                      <ReportMetrics items={[
                        { label: 'Total assets', value: report.total_assets },
                        { label: 'Total liabilities', value: report.total_liabilities },
                        { label: 'Total equity', value: report.total_equity },
                        { label: 'Unclosed net profit', value: report.net_profit_for_period },
                      ]} />
                      <div className="workspace-report-groups">
                        <ReportBalanceSection title="Assets" rows={balanceRows(report.assets, 'debit')} />
                        <ReportBalanceSection title="Liabilities" rows={balanceRows(report.liabilities, 'credit')} />
                        <ReportBalanceSection title="Equity" rows={equityRows} />
                      </div>
                    </section>
                  );
                }

                return (
                  <section className="workspace-panel">
                    <div className="workspace-section-heading">
                      <div><h2>{reportOptions.find((option) => option.id === reportId)?.label}</h2><p>{dateDescription}</p></div>
                    </div>
                    <ReportMetrics items={metrics} />
                    <RecordTable rows={printableRows} columns={columns} emptyMessage={emptyMessage} />
                  </section>
                );
              })()}
              {!report && !reportLoading && !reportError && <div className="workspace-empty workspace-report-empty">Choose a report and run it to view live financial data.</div>}
            </>
          )}

          {activeSection === 'journals' && (
            <>
              <PageTitle eyebrow="GENERAL LEDGER" title="Journal entries" description="Review the accounting entries generated by posted charges and payments." />
              <section className="workspace-panel"><div className="workspace-section-heading"><div><h2>Journal register</h2><p>{journals.length} entries</p></div></div><RecordTable rows={journals} columns={[['entry_number', 'Entry no.'], ['entry_date', 'Date'], ['memo', 'Memo'], ['source_type', 'Source'], ['status', 'Status'], ['total_debits', 'Debits'], ['total_credits', 'Credits']]} emptyMessage="No journal entries are available yet." /></section>
            </>
          )}

          {activeSection === 'setup' && (
            <>
              <PageTitle eyebrow="SCHOOL CONFIGURATION" title="School setup" description="Reference records used across student accounts and financial reporting." />
              <div className="workspace-setup-grid">{setupRows.map((item) => <section className="workspace-panel" key={item.title}><div className="workspace-section-heading"><div><h2>{item.title}</h2><p>{item.rows.length} records</p></div></div><RecordTable rows={item.rows.slice(0, 6)} columns={item.columns} emptyMessage="No setup records available." /></section>)}</div>
            </>
          )}
        </section>
      </div>
    </main>
  );
}
