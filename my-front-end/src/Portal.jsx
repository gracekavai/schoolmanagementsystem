import {
  generateReceiptPDF,
  generateFeeStatementPDF,
  generateReportCardPDF,
  generateStudentFeeStructurePDF,
} from './pdfGenerator';
import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import api from './api';
import './App.css';

const navigation = [
  { id: 'home', title: 'Home', icon: 'HM', path: '/portal' },
  { id: 'performance', title: 'Academic performance', icon: 'AP', path: '/portal/performance' },
  { id: 'attendance', title: 'Attendance calendar', icon: 'AT', path: '/portal/attendance' },
  { id: 'fee-statement', title: 'Fee statement', icon: 'FS', path: '/portal/fee-statement' },
  { id: 'balance', title: 'Fee balance', icon: 'FB', path: '/portal/balance' },
  { id: 'payments', title: 'Fee payments', icon: 'FP', path: '/portal/payments' },
  { id: 'fee-structure', title: 'Fee structure', icon: 'FSTR', path: '/portal/fee-structure' }
];

function formatAmount(value) {
  const amount = Number(value);
  return Number.isFinite(amount)
    ? amount.toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })
    : '0.00';
}

function EmptyState({ children }) {
  return (
    <div className="student-empty">
      <span className="student-empty-mark" aria-hidden="true">—</span>
      {children}
    </div>
  );
}

export default function Portal() {
  const [data, setData] = useState(null);
  const [statement, setStatement] = useState(null);
  const [feeStructure, setFeeStructure] = useState(null);
  const [payments, setPayments] = useState([]);
  
  // Academic state
  const [results, setResults] = useState(null);
  const [loadingResults, setLoadingResults] = useState(false);
  const [resultsError, setResultsError] = useState('');
  const [availableTerms, setAvailableTerms] = useState([]);
  const [selectedTerm, setSelectedTerm] = useState('');
  const [attendanceRecords, setAttendanceRecords] = useState([]);
  const [attendanceMonth, setAttendanceMonth] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [loadingAttendance, setLoadingAttendance] = useState(true);
  const [attendanceError, setAttendanceError] = useState('');

  // General state
  const [loading, setLoading] = useState(true);
  const [loggingOut, setLoggingOut] = useState(false);
  const [error, setError] = useState('');

  // M-Pesa payment state
  const [payAmount, setPayAmount] = useState('');
  const [payPhone, setPayPhone] = useState('');
  const [isPaying, setIsPaying] = useState(false);
  const [paymentStatus, setPaymentStatus] = useState('');

  const navigate = useNavigate();
  const location = useLocation();

  const section =
    navigation.find((item) => item.path === location.pathname)?.id || 'home';

  // Fetch initial portal data and available terms for the dropdown
  useEffect(() => {
    let isCurrent = true;

    const loadPortal = async () => {
      try {
        const feeStructureResponse = await api.get('/portal/me/fee-structure/');
        if (isCurrent) setFeeStructure(feeStructureResponse.data);
      } catch (requestError) {
        if (!isCurrent) return;
        if (requestError.response?.status !== 404) {
          console.error('Unable to load the student fee structure.', requestError);
          setError('We couldn’t load your fee structure. Please try again.');
        }
      }

      if (!isCurrent) return;

      try {
        const [profileRes, termsRes] = await Promise.all([
          api.get('/portal/me/'),
          api.get('/academics/terms/').catch(() => ({ data: [] })) // Fail gracefully if no terms
        ]);
        
        if (!isCurrent) return;
        setData(profileRes.data);
        
        // Populate terms dropdown
        const terms = termsRes.data.results || termsRes.data || [];
        setAvailableTerms(terms);
        if (terms.length > 0) setSelectedTerm(terms[0].id);

      } catch (requestError) {
        if (!isCurrent) return;
        if (requestError.response?.status === 401 || requestError.response?.status === 403) {
          navigate('/login/student', { replace: true });
        } else {
          setError('We couldn’t connect to your student account. Please try again.');
        }
      }

      if (isCurrent) {
        const [statementResult, paymentResult] = await Promise.allSettled([
          api.get('/portal/me/statement/'),
          api.get('/portal/me/payments/'),
        ]);

        if (!isCurrent) return;

        if (statementResult.status === 'fulfilled') setStatement(statementResult.value.data);
        if (paymentResult.status === 'fulfilled') {
          const paymentData = paymentResult.value.data;
          setPayments(Array.isArray(paymentData) ? paymentData : paymentData?.results || []);
        }
      }

      if (isCurrent) setLoading(false);
    };

    void loadPortal();

    return () => {
      isCurrent = false;
    };
  }, [navigate]);

  useEffect(() => {
    let isCurrent = true;
    const year = attendanceMonth.getFullYear();
    const month = attendanceMonth.getMonth() + 1;

    const loadAttendance = async () => {
      setLoadingAttendance(true);
      setAttendanceError('');
      try {
        const response = await api.get(
          `/portal/me/attendance/?year=${year}&month=${month}`,
        );
        if (isCurrent) {
          setAttendanceRecords(Array.isArray(response.data) ? response.data : []);
        }
      } catch (requestError) {
        if (isCurrent) {
          console.error('Unable to load student attendance.', requestError);
          setAttendanceError('We couldn’t load your attendance. Please try again.');
        }
      } finally {
        if (isCurrent) setLoadingAttendance(false);
      }
    };

    void loadAttendance();
    return () => {
      isCurrent = false;
    };
  }, [attendanceMonth]);

  const fetchResults = async (event) => {
    event.preventDefault();
    if (!selectedTerm) {
      setResultsError('Please select a term.');
      return;
    }

    setResultsError('');
    setResults(null);
    setLoadingResults(true);

    try {
      const response = await api.get(`/portal/me/report-card/?term_id=${selectedTerm}`);
      setResults(response.data);
    } catch (requestError) {
      setResultsError(
        requestError.response?.data?.error || 'Results are unavailable for this term right now.'
      );
    } finally {
      setLoadingResults(false);
    }
  };

  // FIXED M-PESA HANDLER WITH POLLING
  const handlePay = async (event) => {
    event.preventDefault();
    if (!payAmount || Number(payAmount) <= 0 || !payPhone.trim()) {
      setPaymentStatus('Please enter a valid amount and phone number.');
      return;
    }

    setIsPaying(true);
    setPaymentStatus('📲 Sending prompt to your phone...');

    try {
      await api.post('/mpesa/pay/', {
        student_id: data.student.id,
        phone: payPhone.trim(),
        amount: payAmount,
      });

      setPaymentStatus('📲 Prompt sent! Please check your phone and enter your M-Pesa PIN.');
      setPayAmount('');

      // Start polling every 3 seconds to see if the balance updates
      let attempts = 0;
      const interval = setInterval(async () => {
        attempts++;
        try {
          const res = await api.get('/portal/me/');
          // If the balance changed, the payment went through!
          if (res.data.balance !== data.balance) {
            setData(res.data);
            const [statementResult, paymentsResult] = await Promise.allSettled([
              api.get('/portal/me/statement/'),
              api.get('/portal/me/payments/'),
            ]);
            if (statementResult.status === 'fulfilled') {
              setStatement(statementResult.value.data);
            } else {
              console.error('Unable to refresh the fee statement after payment.', statementResult.reason);
            }
            if (paymentsResult.status === 'fulfilled') {
              const paymentData = paymentsResult.value.data;
              setPayments(Array.isArray(paymentData) ? paymentData : paymentData?.results || []);
            } else {
              console.error('Unable to refresh payment history after payment.', paymentsResult.reason);
            }
            setPaymentStatus('✅ Payment received successfully! Your balance is updated.');
            setIsPaying(false);
            clearInterval(interval);
            setTimeout(() => setPaymentStatus(''), 10000);
          }
        } catch (err) {
          console.error("Polling error", err);
        }

        if (attempts > 40) { // 2 minutes timeout
          clearInterval(interval);
          setIsPaying(false);
          setPaymentStatus('⚠️ Timeout. If you paid, please refresh the page to see the updated balance.');
        }
      }, 3000);

    } catch (err) {
      setPaymentStatus(err.response?.data?.error || '❌ Failed to initiate payment.');
      setIsPaying(false);
    }
  };

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await api.post('/auth/logout/');
      navigate('/', { replace: true });
    } catch (requestError) {
      setError('Unable to sign out right now. Please try again.');
    } finally {
      setLoggingOut(false);
    }
  };

  if (loading) {
    return (
      <main className="student-loading">
        <span className="staff-loading-mark">U</span>
        <span className="staff-loading-spinner" />
        <strong>Loading your student portal…</strong>
      </main>
    );
  }

  if (!data) return null; // Handled by navigate in useEffect

  const student = data.student || {};
  const fullName = [student.first_name, student.middle_name, student.last_name].filter(Boolean).join(' ') || 'Student';
  const currentBalance = Number(data.balance) || 0;
  const statementRows = statement?.rows || [];
  const attendanceYear = attendanceMonth.getFullYear();
  const attendanceMonthIndex = attendanceMonth.getMonth();
  const attendanceMonthLabel = new Intl.DateTimeFormat(undefined, {
    month: 'long',
    year: 'numeric',
  }).format(attendanceMonth);
  const attendanceOffset = new Date(attendanceYear, attendanceMonthIndex, 1).getDay();
  const attendanceDaysInMonth = new Date(attendanceYear, attendanceMonthIndex + 1, 0).getDate();
  const attendanceByDate = Object.fromEntries(
    attendanceRecords.map((record) => [record.date, record]),
  );
  const attendanceCalendarCells = [
    ...Array.from({ length: attendanceOffset }, () => null),
    ...Array.from({ length: attendanceDaysInMonth }, (_, index) => index + 1),
  ];

  return (
    <div className="student-portal">
      <header className="student-header">
        <Link className="brand" to="/" aria-label="Umoja Senior School home">
          <span className="brand-mark">U</span>
          <span className="brand-copy">
            <strong>UMOJA</strong>
            <span>SENIOR SCHOOL</span>
          </span>
        </Link>

        <div className="student-header-right">
          <span className="student-portal-label"><span /> STUDENT PORTAL</span>
          <span className="student-header-divider" />
          <span className="student-welcome-name">
            Welcome, {student.first_name || 'Student'}
          </span>
          <button type="button" onClick={handleLogout} disabled={loggingOut} className="student-logout">
            {loggingOut ? 'Signing out…' : 'Sign out'}
          </button>
        </div>
      </header>

      <div className="student-app-layout">
        <aside className="student-sidebar">
          <p>MY SCHOOL</p>
          <nav aria-label="Student portal navigation">
            {navigation.map((item) => (
              <Link
                key={item.id}
                to={item.path}
                className={section === item.id ? 'is-active' : ''}
                aria-current={section === item.id ? 'page' : undefined}
              >
                <span>{item.icon}</span>
                {item.title}
                <b aria-hidden="true">›</b>
              </Link>
            ))}
          </nav>
        </aside>

        <main className="student-content">
          {error && <p className="student-alert" role="alert">{error}</p>}

          {section === 'home' && (
            <>
              <section className="student-hero">
                <div>
                  <p className="eyebrow"><span /> YOUR SCHOOL, YOUR PROGRESS</p>
                  <h1>Welcome, <em>{fullName}</em>.</h1>
                  <p>Your learning and school account, all together in one place.</p>
                </div>
              </section>

              <section className="student-summary-grid">
                <article className={`student-balance-card${currentBalance > 0 ? ' has-balance' : ' is-clear'}`}>
                  <div className="student-card-label">
                    <span className="student-card-icon">KSh</span>
                    <span>FEE ACCOUNT</span>
                  </div>
                  <p>Current fee balance</p>
                  <strong>KSh {formatAmount(data.balance)}</strong>
                </article>
              </section>
            </>
          )}
          {section === 'fee-structure' && (
  <section className="student-panel student-page-panel">
    <div className="student-panel-heading">
      <div>
        <span className="student-panel-kicker">REQUIRED FEES</span>
        <h2>My fee structure</h2>
        <p>The official fee structure for your grade.</p>
      </div>
      {feeStructure && (
        <button 
          onClick={() => generateStudentFeeStructurePDF(feeStructure, student)}
          className="student-secondary-button"
        >
          Download PDF
        </button>
      )}
    </div>

    {!feeStructure ? (
      <EmptyState>The fee structure for your grade has not been published yet.</EmptyState>
    ) : (
      <div className="student-fee-structure">
        <div className="student-fee-row">
          <span>Grade</span>
          <strong>{student.school_class_name || `Grade ${feeStructure.grade}`}</strong>
        </div>
        <div className="student-fee-row">
          <span>Academic year</span>
          <strong>{feeStructure.academic_year}</strong>
        </div>
        <div className="student-fee-row is-total">
          <span>Termly amount</span>
          <strong>KSh {formatAmount(feeStructure.amount)}</strong>
        </div>
      </div>
    )}
  </section>
)}

          {section === 'performance' && (
            <section className="student-panel student-page-panel">
              <div className="student-panel-heading">
                <div>
                  <span className="student-panel-kicker">ACADEMIC PROGRESS</span>
                  <h2>Academic performance</h2>
                </div>
              </div>

              {/* FIXED DROPDOWN FOR TERMS */}
              <form className="student-results-form" onSubmit={fetchResults}>
                <div>
                  <label htmlFor="term-id">Academic term</label>
                  <select
                    id="term-id"
                    value={selectedTerm}
                    onChange={(e) => setSelectedTerm(e.target.value)}
                    className="student-term-select"
                    required
                  >
                    <option value="" disabled>Select a term</option>
                    {availableTerms.map((term) => (
                      <option key={term.id} value={term.id}>
                        Term {term.term_number} ({term.financial_year_name || '2026'})
                      </option>
                    ))}
                  </select>
                </div>
                <button type="submit" className="student-primary-button" disabled={loadingResults}>
                  {loadingResults ? 'Loading…' : 'View results'}
                </button>
              </form>

              {resultsError && <p className="student-alert" role="alert">{resultsError}</p>}

              {results && (
                results.results.length === 0
                  ? <EmptyState>No published results for this term yet.</EmptyState>
                  : (
                    <>
                      <div className="student-results-summary">
                        <div>
                          <span>Student</span>
                          <strong>{results.student || fullName}</strong>
                        </div>
                        <div>
                          <span>Academic term</span>
                          <strong>{results.term_name || `Term ${selectedTerm}`}</strong>
                        </div>
                        <button
                          type="button"
                          className="student-secondary-button"
                          onClick={() => generateReportCardPDF(results)}
                        >
                          Download report card
                        </button>
                      </div>
                      <div className="student-table-wrap">
                        <table className="student-table">
                          <thead>
                            <tr>
                              <th>Subject</th>
                              <th className="student-centered">Score</th>
                              <th className="student-centered">Grade</th>
                            </tr>
                          </thead>
                          <tbody>
                            {results.results.map((result, index) => (
                              <tr key={`${result.subject}-${index}`}>
                                <td className="student-subject">{result.subject}</td>
                                <td className="student-centered">{result.score}</td>
                                <td className="student-centered"><span className="student-grade">{result.grade}</span></td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )
              )}
            </section>
          )}

          {section === 'attendance' && (
            <section className="student-panel student-page-panel">
              <div className="student-panel-heading">
                <div>
                  <span className="student-panel-kicker">DAILY CLASS REGISTER</span>
                  <h2>Attendance calendar</h2>
                  <p>Attendance recorded for you by the Academics team.</p>
                </div>
              </div>

              <div className="student-attendance-toolbar">
                <button
                  type="button"
                  className="student-secondary-button"
                  aria-label="Previous month"
                  onClick={() => setAttendanceMonth((current) => new Date(
                    current.getFullYear(),
                    current.getMonth() - 1,
                    1,
                  ))}
                >
                  Previous
                </button>
                <h3 aria-live="polite">{attendanceMonthLabel}</h3>
                <button
                  type="button"
                  className="student-secondary-button"
                  aria-label="Next month"
                  onClick={() => setAttendanceMonth((current) => new Date(
                    current.getFullYear(),
                    current.getMonth() + 1,
                    1,
                  ))}
                >
                  Next
                </button>
              </div>

              {attendanceError && <p className="student-alert" role="alert">{attendanceError}</p>}

              <div className={`student-attendance-calendar${loadingAttendance ? ' is-loading' : ''}`} aria-label={`${attendanceMonthLabel} attendance`}>
                {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((day) => (
                  <div className="student-calendar-weekday" key={day}>{day}</div>
                ))}
                {attendanceCalendarCells.map((day, index) => {
                  if (day === null) {
                    return <div className="student-calendar-day is-empty" key={`empty-${index}`} aria-hidden="true" />;
                  }
                  const dateKey = `${attendanceYear}-${String(attendanceMonthIndex + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
                  const record = attendanceByDate[dateKey];
                  const statusLabel = record
                    ? record.status.charAt(0) + record.status.slice(1).toLowerCase()
                    : 'No record';
                  return (
                    <div
                      className={`student-calendar-day${record ? ` is-${record.status.toLowerCase()}` : ''}`}
                      key={dateKey}
                      title={record?.remarks ? `${statusLabel}: ${record.remarks}` : statusLabel}
                      aria-label={`${dateKey}: ${statusLabel}${record?.remarks ? `, ${record.remarks}` : ''}`}
                    >
                      <span className="student-calendar-date">{day}</span>
                      {record && <span className="student-calendar-status">{statusLabel}</span>}
                    </div>
                  );
                })}
              </div>

              <div className="student-attendance-legend" aria-label="Attendance status legend">
                {[
                  ['present', 'Present'],
                  ['absent', 'Absent'],
                  ['late', 'Late'],
                  ['excused', 'Excused'],
                ].map(([statusName, label]) => (
                  <span key={statusName}><i className={`is-${statusName}`} />{label}</span>
                ))}
              </div>
              {!loadingAttendance && !attendanceError && attendanceRecords.length === 0 && (
                <p className="student-attendance-note">
                  No attendance records have been entered for this month. Days without a marker have no recorded attendance.
                </p>
              )}
            </section>
          )}

          {section === 'fee-statement' && (
            <section className="student-panel student-page-panel">
              <div className="student-panel-heading">
                <div>
                  <span className="student-panel-kicker">ACCOUNT ACTIVITY</span>
                  <h2>My fee statement</h2>
                  <p>A clear record of your school charges and payments.</p>
                </div>
                {statement && (
                  <button
                    type="button"
                    className="student-secondary-button"
                    onClick={() => generateFeeStatementPDF(statement)}
                  >
                    Download PDF
                  </button>
                )}
              </div>
              {!statement ? (
                <EmptyState>Your fee statement is not available right now.</EmptyState>
              ) : (
                <>
                  <div className="student-statement-summary">
                    <div><span>Opening balance</span><strong>KSh {formatAmount(statement.opening_balance)}</strong></div>
                    <div><span>Total charges</span><strong>KSh {formatAmount(statement.total_charges)}</strong></div>
                    <div><span>Total payments</span><strong>KSh {formatAmount(statement.total_payments)}</strong></div>
                    <div className="is-balance"><span>Closing balance</span><strong>KSh {formatAmount(statement.closing_balance)}</strong></div>
                  </div>
                  {statementRows.length > 0 ? (
                    <div className="student-table-wrap">
                      <table className="student-table">
                        <thead>
                          <tr>
                            <th>Date</th>
                            <th>Reference</th>
                            <th>Description</th>
                            <th className="student-numeric">Charge</th>
                            <th className="student-numeric">Payment</th>
                          </tr>
                        </thead>
                        <tbody>
                          {statementRows.map((row, index) => (
                            <tr key={`${row.ref}-${index}`}>
                              <td>{row.date}</td>
                              <td className="student-reference">{row.ref}</td>
                              <td>{row.description}</td>
                              <td className="student-numeric">{Number(row.charge) ? `KSh ${formatAmount(row.charge)}` : '—'}</td>
                              <td className="student-numeric student-payment">{Number(row.payment) ? `KSh ${formatAmount(row.payment)}` : '—'}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <EmptyState>No fee transactions have been recorded yet.</EmptyState>
                  )}
                </>
              )}
            </section>
          )}

          {section === 'balance' && (
            <section className="student-panel student-page-panel">
              <div className="student-panel-heading">
                <div>
                  <span className="student-panel-kicker">ACCOUNT OVERVIEW</span>
                  <h2>My fee balance</h2>
                  <p>Your current outstanding school fees.</p>
                </div>
              </div>
              <div className="student-balance-detail">
                <span>Current balance</span>
                <strong>KSh {formatAmount(data.balance)}</strong>
                <p>{Number(data.balance) > 0 ? 'This amount is currently due.' : 'Your fee account is up to date.'}</p>
              </div>
              {statement && (
                <div className="student-statement-summary">
                  <div><span>Opening balance</span><strong>KSh {formatAmount(statement.opening_balance)}</strong></div>
                  <div><span>Charges</span><strong>KSh {formatAmount(statement.total_charges)}</strong></div>
                  <div><span>Payments</span><strong>KSh {formatAmount(statement.total_payments)}</strong></div>
                </div>
              )}
            </section>
          )}

          {section === 'payments' && (
            <section className="student-panel student-page-panel">
              <div className="student-panel-heading">
                <div>
                  <span className="student-panel-kicker">PAYMENT HISTORY</span>
                  <h2>My fee payments</h2>
                </div>
              </div>

              <div className="student-mpesa-payment">
                <h3>Pay school fees using M-Pesa</h3>
                {paymentStatus && (
                  <div
                    className={`student-payment-status${
                      paymentStatus.includes('✅') ? ' is-success' :
                      paymentStatus.includes('❌') || paymentStatus.includes('⚠️') ? ' is-error' : ' is-pending'
                    }`}
                    role="status"
                  >
                    {paymentStatus}
                  </div>
                )}

                <form onSubmit={handlePay}>
                  <label htmlFor="pay-phone">
                    M-Pesa phone number
                    <input
                      id="pay-phone"
                      type="tel"
                      value={payPhone}
                      onChange={(event) => setPayPhone(event.target.value)}
                      placeholder="e.g. 0712 345 678"
                      required
                    />
                  </label>
                  <label htmlFor="pay-amount">
                    Amount to pay
                    <div className="student-amount-input">
                      <span>KSh</span>
                      <input
                        id="pay-amount"
                        type="number"
                        min="1"
                        step="1"
                        value={payAmount}
                        onChange={(event) => setPayAmount(event.target.value)}
                        placeholder="Enter amount"
                        required
                      />
                    </div>
                  </label>
                  <button type="submit" className="student-primary-button" disabled={isPaying}>
                    {isPaying ? 'Waiting for PIN...' : 'Pay with M-Pesa'}
                  </button>
                </form>
              </div>
              {payments.length > 0 ? (
                <div className="student-table-wrap">
                  <table className="student-table">
                    <thead>
                      <tr>
                        <th>Receipt</th>
                        <th>Date</th>
                        <th>Method</th>
                        <th className="student-numeric">Amount</th>
                        <th><span className="sr-only">Receipt download</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {payments.map((payment, index) => (
                        <tr key={payment.id ?? index}>
                          <td className="student-reference">{payment.receipt_number || '—'}</td>
                          <td>{payment.payment_date || '—'}</td>
                          <td>{payment.payment_method || '—'}</td>
                          <td className="student-numeric student-payment">KSh {formatAmount(payment.amount)}</td>
                          <td className="student-numeric">
                            <button
                              type="button"
                              className="student-table-action"
                              onClick={() => generateReceiptPDF(payment, student)}
                            >
                              Download receipt
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <EmptyState>No payments have been recorded yet.</EmptyState>
              )}
            </section>
          )}
        </main>
      </div>
    </div>
  );
}