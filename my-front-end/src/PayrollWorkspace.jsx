import { useState, useEffect } from 'react';
import api from './api';
import Payslip from './Payslip';

function localDateValue() {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 10);
}

export default function PayrollWorkspace() {
  const [payrolls, setPayrolls] = useState([]);
  const [staff, setStaff] = useState([]);
  const [financialYears, setFinancialYears] = useState([]);
  const [financialYearId, setFinancialYearId] = useState('');
  const [periodName, setPeriodName] = useState(() => new Intl.DateTimeFormat(undefined, {
    month: 'long',
    year: 'numeric',
  }).format(new Date()));
  const [selectedPayroll, setSelectedPayroll] = useState(null);
  const [payslips, setPayslips] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [showNewRunForm, setShowNewRunForm] = useState(false);
  const [showStaffForm, setShowStaffForm] = useState(false);
  const [staffSubmitting, setStaffSubmitting] = useState(false);
  const [generatingPayslips, setGeneratingPayslips] = useState(false);
  const [savingPayslip, setSavingPayslip] = useState(false);
  const [editingPayslip, setEditingPayslip] = useState(null);
  const [staffForm, setStaffForm] = useState(() => ({
    name: '',
    staff_type: 'BOM_TEACHER',
    phone: '',
    job_title: '',
    basic_salary: '',
    start_date: localDateValue(),
    is_tax_resident: true,
    nssf_exempt: false,
  }));
  const [payslipForm, setPayslipForm] = useState({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  // State for viewing a specific payslip
  const [viewingPayslip, setViewingPayslip] = useState(null);

  useEffect(() => {
    const loadPayrollWorkspace = async () => {
      setLoading(true);
      setError('');
      try {
        const [payrollResponse, financialYearResponse, staffResponse] = await Promise.all([
          api.get('/payroll/runs/'),
          api.get('/financial-years/'),
          api.get('/payroll/staff/'),
        ]);
        const payrollData = payrollResponse.data.results || payrollResponse.data;
        const financialYearData = financialYearResponse.data.results || financialYearResponse.data;
        const staffData = staffResponse.data.results || staffResponse.data;
        const years = Array.isArray(financialYearData) ? financialYearData : [];
        setPayrolls(Array.isArray(payrollData) ? payrollData : []);
        setStaff(Array.isArray(staffData) ? staffData : []);
        setFinancialYears(years);
        const availableYear = years.find((year) => year.is_active && !year.is_closed)
          || years.find((year) => !year.is_closed);
        if (availableYear) setFinancialYearId(String(availableYear.id));
      } catch (requestError) {
        console.error('Failed to load payroll workspace.', requestError);
        setError(
          requestError.response?.data?.detail
          || requestError.response?.data?.error
          || 'Unable to load payroll periods and financial years.',
        );
      } finally {
        setLoading(false);
      }
    };

    void loadPayrollWorkspace();
  }, []);

  const fetchPayrolls = async () => {
    try {
      const res = await api.get('/payroll/runs/');
      const data = res.data.results || res.data;
      setPayrolls(Array.isArray(data) ? data : []);
    } catch (requestError) {
      console.error('Failed to refresh payroll runs.', requestError);
      setError(
        requestError.response?.data?.detail
        || requestError.response?.data?.error
        || 'Unable to refresh payroll runs.',
      );
    } finally {
      setLoading(false);
    }
  };

  const handleCreatePayrollRun = async (event) => {
    event.preventDefault();
    if (!periodName.trim() || !financialYearId) {
      setError('Enter a payroll period and select a financial year.');
      return;
    }

    setSubmitting(true);
    setError('');
    setMessage('');
    try {
      const response = await api.post('/payroll/runs/', {
        period_name: periodName.trim(),
        financial_year: Number(financialYearId),
      });
      const payroll = response.data;
      setPayrolls((current) => [payroll, ...current]);
      setSelectedPayroll(payroll.id);
      setPayslips([]);
      setShowNewRunForm(false);
      setMessage(`Payroll run for ${payroll.period_name} was created as a draft.`);
    } catch (requestError) {
      console.error('Failed to create payroll run.', requestError);
      const responseData = requestError.response?.data;
      setError(
        responseData?.detail
        || responseData?.error
        || Object.entries(responseData || {})
          .map(([field, messages]) => `${field}: ${Array.isArray(messages) ? messages.join(', ') : messages}`)
          .join(' · ')
        || 'Unable to create the payroll run. Please try again.',
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleAddStaff = async (event) => {
    event.preventDefault();
    setStaffSubmitting(true);
    setError('');
    setMessage('');
    try {
      const response = await api.post('/payroll/staff/', {
        ...staffForm,
        name: staffForm.name.trim(),
        phone: staffForm.phone.trim(),
        job_title: staffForm.job_title.trim(),
      });
      setStaff((current) => [...current, response.data].sort((first, second) => first.name.localeCompare(second.name)));
      setStaffForm({
        name: '',
        staff_type: 'BOM_TEACHER',
        phone: '',
        job_title: '',
        basic_salary: '',
        start_date: localDateValue(),
        is_tax_resident: true,
        nssf_exempt: false,
      });
      setShowStaffForm(false);
      setMessage(`${response.data.name} and their salary contract were saved.`);
    } catch (requestError) {
      const data = requestError.response?.data;
      setError(
        data?.detail
        || data?.error
        || Object.entries(data || {})
          .map(([field, messages]) => `${field}: ${Array.isArray(messages) ? messages.join(', ') : messages}`)
          .join(' · ')
        || 'Unable to save this staff member. Please try again.',
      );
    } finally {
      setStaffSubmitting(false);
    }
  };

  const loadPayslips = async (payrollId) => {
    try {
      const res = await api.get(`/payroll/payslips/?payroll_run=${payrollId}`);
      setPayslips(res.data.results || res.data);
      setSelectedPayroll(payrollId);
    } catch (requestError) {
      console.error('Failed to load payslips.', requestError);
      setError('Failed to load payslips for this payroll period.');
    }
  };

  const handleGeneratePayslips = async (payrollId) => {
    setGeneratingPayslips(true);
    setError('');
    setMessage('');
    try {
      const response = await api.post(`/payroll/runs/${payrollId}/generate_payslips/`, {});
      setMessage(response.data.message);
      await Promise.all([loadPayslips(payrollId), fetchPayrolls()]);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to generate payslips for this payroll run.');
    } finally {
      setGeneratingPayslips(false);
    }
  };

  const beginPayslipEdit = (payslip) => {
    setEditingPayslip(payslip);
    setPayslipForm({
      allowances: payslip.allowances || '0.00',
      pension_contribution: payslip.pension_contribution || '0.00',
      mortgage_interest: payslip.mortgage_interest || '0.00',
      post_retirement_medical: payslip.post_retirement_medical || '0.00',
      insurance_premiums: payslip.insurance_premiums || '0.00',
      other_deductions: payslip.other_deductions || '0.00',
    });
  };

  const handleSavePayslip = async (event) => {
    event.preventDefault();
    if (!editingPayslip) return;
    setSavingPayslip(true);
    setError('');
    setMessage('');
    try {
      const response = await api.patch(`/payroll/payslips/${editingPayslip.id}/`, payslipForm);
      setPayslips((current) => current.map((payslip) => (
        payslip.id === response.data.id ? response.data : payslip
      )));
      setEditingPayslip(null);
      setMessage(`Payroll for ${response.data.staff_name} was recalculated.`);
      await fetchPayrolls();
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to save the payroll details.');
    } finally {
      setSavingPayslip(false);
    }
  };

  const handleApprove = async (payrollId) => {
    if (!window.confirm("Are you sure? This will post Salary Expenses to the General Ledger and cannot be undone.")) return;
    
    try {
      const res = await api.post(`/payroll/runs/${payrollId}/approve_and_post/`);
      setMessage(res.data.message);
      await fetchPayrolls();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Failed to approve payroll.');
    }
  };

  if (loading) return <div className="p-8 text-center">Loading Payroll...</div>;

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex justify-between items-center">
        <div>
          <h1 className="text-2xl font-bold text-gray-800">Staff Payroll</h1>
          <p className="text-sm text-gray-500">Manage BOM staff salaries and generate payslips.</p>
        </div>
        <button
          type="button"
          onClick={() => {
            setShowNewRunForm((visible) => !visible);
            setError('');
            setMessage('');
          }}
          className="bg-blue-600 text-white px-4 py-2 rounded shadow hover:bg-blue-700"
        >
          + New Payroll Run
        </button>
      </div>

      {error && (
        <div className="bg-red-100 border-l-4 border-red-500 p-4 text-red-700" role="alert">
          {error}
        </div>
      )}

      {message && (
        <div className="bg-green-100 border-l-4 border-green-500 text-green-700 p-4">
          {message}
        </div>
      )}

      <section className="rounded bg-white p-5 shadow-sm">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-gray-800">Staff and salary contracts</h2>
            <p className="text-sm text-gray-500">Add staff and their monthly basic salary before generating payroll.</p>
          </div>
          <button
            type="button"
            className="rounded bg-blue-600 px-4 py-2 text-white hover:bg-blue-700"
            onClick={() => setShowStaffForm((visible) => !visible)}
          >
            {showStaffForm ? 'Cancel' : '+ Add staff member'}
          </button>
        </div>

        {showStaffForm && (
          <form className="mb-5 rounded border border-gray-200 bg-gray-50 p-4" onSubmit={handleAddStaff}>
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                Staff name
                <input required maxLength={150} value={staffForm.name} onChange={(event) => setStaffForm({ ...staffForm, name: event.target.value })} />
              </label>
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                Staff category
                <select value={staffForm.staff_type} onChange={(event) => setStaffForm({ ...staffForm, staff_type: event.target.value })}>
                  <option value="TSC">TSC Teacher</option>
                  <option value="BOM_TEACHER">BOM Teacher</option>
                  <option value="BOM_SUPPORT">BOM Support Staff</option>
                </select>
              </label>
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                Phone
                <input type="tel" maxLength={20} value={staffForm.phone} onChange={(event) => setStaffForm({ ...staffForm, phone: event.target.value })} />
              </label>
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                Job title
                <input required maxLength={100} value={staffForm.job_title} onChange={(event) => setStaffForm({ ...staffForm, job_title: event.target.value })} />
              </label>
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                Monthly basic salary (KSh)
                <input type="number" min="0.01" step="0.01" required value={staffForm.basic_salary} onChange={(event) => setStaffForm({ ...staffForm, basic_salary: event.target.value })} />
              </label>
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                Contract start date
                <input type="date" required value={staffForm.start_date} onChange={(event) => setStaffForm({ ...staffForm, start_date: event.target.value })} />
              </label>
            </div>
            <div className="mt-4 flex flex-wrap gap-5 text-sm text-gray-700">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={staffForm.is_tax_resident} onChange={(event) => setStaffForm({ ...staffForm, is_tax_resident: event.target.checked })} />
                Kenyan tax resident (eligible for personal relief)
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={staffForm.nssf_exempt} onChange={(event) => setStaffForm({ ...staffForm, nssf_exempt: event.target.checked })} />
                Exempt from employee NSSF
              </label>
            </div>
            <div className="mt-4 flex justify-end">
              <button type="submit" disabled={staffSubmitting} className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-60">
                {staffSubmitting ? 'Saving…' : 'Save staff and contract'}
              </button>
            </div>
          </form>
        )}

        {staff.length === 0 ? (
          <p className="rounded border border-dashed p-5 text-center text-sm text-gray-500">No staff have been added yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b bg-gray-50 text-gray-600">
                <tr><th className="p-3">Name</th><th className="p-3">Category / title</th><th className="p-3">Phone</th><th className="p-3">Monthly basic (KSh)</th><th className="p-3">Status</th></tr>
              </thead>
              <tbody className="divide-y">
                {staff.map((member) => (
                  <tr key={member.id}>
                    <td className="p-3 font-medium">{member.name}</td>
                    <td className="p-3">{member.staff_type.replaceAll('_', ' ')} · {member.job_title || 'No active contract'}</td>
                    <td className="p-3">{member.phone || '—'}</td>
                    <td className="p-3">{member.basic_salary ? Number(member.basic_salary).toLocaleString() : '—'}</td>
                    <td className="p-3">{member.is_active ? 'Active' : 'Inactive'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {showNewRunForm && (
        <form className="rounded border border-gray-200 bg-white p-5 shadow-sm" onSubmit={handleCreatePayrollRun}>
          <h2 className="mb-4 text-lg font-bold text-gray-800">Create payroll run</h2>
          <div className="grid gap-4 md:grid-cols-2">
            <label className="grid gap-1 text-sm font-medium text-gray-700">
              Payroll period
              <input
                type="text"
                maxLength={50}
                value={periodName}
                onChange={(event) => setPeriodName(event.target.value)}
                placeholder="e.g. December 2026"
                required
              />
            </label>
            <label className="grid gap-1 text-sm font-medium text-gray-700">
              Financial year
              <select
                value={financialYearId}
                onChange={(event) => setFinancialYearId(event.target.value)}
                required
              >
                <option value="" disabled>Select financial year</option>
                {financialYears.filter((year) => !year.is_closed).map((year) => (
                  <option key={year.id} value={year.id}>{year.name}</option>
                ))}
              </select>
            </label>
          </div>
          {!financialYears.some((year) => !year.is_closed) && (
            <p className="mt-3 text-sm text-red-700" role="alert">
              Create an open financial year in School Setup before starting payroll.
            </p>
          )}
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" className="rounded border px-4 py-2" onClick={() => setShowNewRunForm(false)}>
              Cancel
            </button>
            <button
              type="submit"
              className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-60"
              disabled={submitting || !financialYears.some((year) => !year.is_closed)}
            >
              {submitting ? 'Creating…' : 'Create draft payroll'}
            </button>
          </div>
        </form>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Payroll Runs List */}
        <div className="md:col-span-1 bg-white rounded shadow overflow-hidden">
          <h2 className="bg-gray-50 p-4 font-bold border-b text-sm text-gray-700">Payroll Periods</h2>
          <ul className="divide-y divide-gray-100">
            {payrolls.length === 0 ? (
              <li className="p-4 text-gray-500 italic text-sm">No payrolls created yet.</li>
            ) : (
              payrolls.map(p => (
                <li 
                  key={p.id} 
                  className={`p-4 cursor-pointer hover:bg-blue-50 transition ${selectedPayroll === p.id ? 'bg-blue-50 border-l-4 border-blue-600' : ''}`}
                  onClick={() => loadPayslips(p.id)}
                >
                  <div className="flex justify-between items-center mb-1">
                    <strong className="text-gray-800">{p.period_name}</strong>
                    <span className={`text-xs px-2 py-1 rounded font-bold ${p.status === 'PAID' ? 'bg-green-100 text-green-700' : 'bg-yellow-100 text-yellow-700'}`}>
                      {p.status}
                    </span>
                  </div>
                  <div className="text-xs text-gray-500">
                    Gross: KSh {p.total_gross} | Net: KSh {p.total_net}
                  </div>
                </li>
              ))
            )}
          </ul>
        </div>

        {/* Payslips Details */}
        <div className="md:col-span-2 bg-white rounded shadow overflow-hidden">
          <div className="bg-gray-50 p-4 border-b flex justify-between items-center">
            <h2 className="font-bold text-sm text-gray-700">Payslips for Selected Period</h2>
            {selectedPayroll && payrolls.find(p => p.id === selectedPayroll)?.status === 'DRAFT' && (
              <button
                type="button"
                onClick={() => handleGeneratePayslips(selectedPayroll)}
                disabled={generatingPayslips || staff.length === 0}
                className="rounded bg-blue-600 px-4 py-1.5 text-sm text-white shadow hover:bg-blue-700 disabled:opacity-60"
              >
                {generatingPayslips ? 'Calculating…' : 'Generate payslips'}
              </button>
            )}
            {selectedPayroll && payrolls.find(p => p.id === selectedPayroll)?.status === 'DRAFT' && (
              <button 
                onClick={() => handleApprove(selectedPayroll)}
                className="bg-green-600 text-white text-sm px-4 py-1.5 rounded hover:bg-green-700 shadow"
              >
                Approve & Post to GL
              </button>
            )}
          </div>
          
          {!selectedPayroll ? (
            <div className="p-12 text-center text-gray-400">Select a payroll period to view payslips.</div>
          ) : payslips.length === 0 ? (
            <div className="p-12 text-center text-gray-400">No staff added to this payroll yet.</div>
          ) : (
            <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-white text-gray-500 border-b">
                <tr>
                  <th className="p-3">Staff Name</th>
                  <th className="p-3">Gross (KSh)</th>
                  <th className="p-3">Allowances</th>
                  <th className="p-3">PAYE</th>
                  <th className="p-3">NSSF</th>
                  <th className="p-3">SHIF</th>
                  <th className="p-3">Housing levy</th>
                  <th className="p-3">Total deductions</th>
                  <th className="p-3">Net Pay</th>
                  <th className="p-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {payslips.map(ps => (
                  <tr key={ps.id} className="hover:bg-gray-50">
                    <td className="p-3 font-medium text-gray-800">{ps.staff_name}</td>
                    <td className="p-3">{Number(ps.gross_salary).toLocaleString()}</td>
                    <td className="p-3">{Number(ps.allowances).toLocaleString()}</td>
                    <td className="p-3">{Number(ps.paye).toLocaleString()}</td>
                    <td className="p-3">{Number(ps.nssf).toLocaleString()}</td>
                    <td className="p-3">{Number(ps.shif).toLocaleString()}</td>
                    <td className="p-3">{Number(ps.housing_levy).toLocaleString()}</td>
                    <td className="p-3 text-red-600">-{Number(ps.total_deductions).toLocaleString()}</td>
                    <td className="p-3 font-bold text-green-700">{ps.net_salary}</td>
                    <td className="p-3">
                      <button 
                        onClick={() => setViewingPayslip(ps)}
                        className="text-blue-600 hover:underline font-medium"
                      >
                        View Slip
                      </button>
                      {payrolls.find(p => p.id === selectedPayroll)?.status === 'DRAFT' && (
                        <button type="button" onClick={() => beginPayslipEdit(ps)} className="ml-3 text-blue-600 hover:underline font-medium">
                          Edit
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          )}
        </div>
      </div>

      <p className="text-xs text-gray-500">
        Statutory amounts use the configured Kenyan PAYE bands and relief, NSSF, SHIF, and Affordable Housing Levy rules. Verify employee eligibility, applicable deductions, and rates effective for the payroll period with your payroll adviser before approval.
      </p>

      {editingPayslip && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black bg-opacity-50 p-4">
          <form className="w-full max-w-2xl space-y-4 rounded-lg bg-white p-6 shadow-xl" onSubmit={handleSavePayslip}>
            <div>
              <h2 className="text-xl font-bold text-gray-800">Edit pay details</h2>
              <p className="text-sm text-gray-500">{editingPayslip.staff_name} · statutory deductions recalculate when saved</p>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              {[
                ['allowances', 'Monthly taxable allowances'],
                ['pension_contribution', 'Additional pension contribution'],
                ['mortgage_interest', 'Mortgage interest for PAYE relief'],
                ['post_retirement_medical', 'Post-retirement medical contribution'],
                ['insurance_premiums', 'Qualifying insurance premiums'],
                ['other_deductions', 'Other deductions'],
              ].map(([field, label]) => (
                <label key={field} className="grid gap-1 text-sm font-medium text-gray-700">
                  {label} (KSh)
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={payslipForm[field]}
                    onChange={(event) => setPayslipForm((current) => ({ ...current, [field]: event.target.value }))}
                  />
                </label>
              ))}
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" className="rounded border px-4 py-2" onClick={() => setEditingPayslip(null)}>Cancel</button>
              <button type="submit" disabled={savingPayslip} className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-60">
                {savingPayslip ? 'Recalculating…' : 'Save and recalculate'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Payslip Modal */}
      {viewingPayslip && (
        <Payslip 
          data={viewingPayslip} 
          onClose={() => setViewingPayslip(null)} 
        />
      )}
    </div>
  );
}