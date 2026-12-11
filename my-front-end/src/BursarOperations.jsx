import { useState, useEffect } from 'react';
import api from './api';
import { generateFeeStructurePDF } from './pdfGenerator';

export default function BursarOperations() {
  const [classes, setClasses] = useState([]);
  const [accounts, setAccounts] = useState([]);
  
// Inside the component:
const handleDownloadStructure = () => {
  // Assuming you fetched the fee structures from the API
  generateFeeStructurePDF(feeStructures, '2026');
};

<button onClick={handleDownloadStructure} className="bg-blue-600 text-white px-4 py-2 rounded">
  Download Fee Structure PDF
</button>
  
  const [invoiceData, setInvoiceData] = useState({ school_class_id: '', amount: '', description: 'Term Fees', charge_date: new Date().toISOString().split('T')[0] });
  const [pettyData, setPettyData] = useState({ expense_account_id: '', amount: '', description: '', expense_date: new Date().toISOString().split('T')[0] });
  
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    // Load classes and expense accounts for dropdowns
    Promise.all([api.get('/classes/'), api.get('/accounts/?account_type=EXPENSE')]).then(([clsRes, accRes]) => {
      setClasses(clsRes.data.results || clsRes.data);
      setAccounts(accRes.data.results || accRes.data);
    });
  }, []);

  const handleBulkInvoice = async (e) => {
    e.preventDefault();
    setMessage(''); setError('');
    try {
      const res = await api.post('/bursar/bulk-invoice/', invoiceData);
      setMessage(res.data.message);
      if (res.data.errors.length > 0) setError(`Some failed: ${res.data.errors.join(', ')}`);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to generate invoices.');
    }
  };

  const handlePettyCash = async (e) => {
    e.preventDefault();
    setMessage(''); setError('');
    try {
      const res = await api.post('/bursar/petty-cash/', pettyData);
      setMessage(res.data.message);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to record expense.');
    }
  };

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-8">
      <h1 className="text-2xl font-bold text-gray-800">Bursar Operations</h1>

      {message && <div className="bg-green-100 text-green-800 p-4 rounded">{message}</div>}
      {error && <div className="bg-red-100 text-red-800 p-4 rounded">{error}</div>}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
        
        {/* BULK INVOICING */}
        <div className="bg-white p-6 rounded shadow border-t-4 border-blue-500">
          <h2 className="font-bold text-lg mb-4">Bulk Invoice a Class</h2>
          <p className="text-sm text-gray-500 mb-4">Instantly charge every student in a class and post to the GL.</p>
          <form onSubmit={handleBulkInvoice} className="space-y-4">
            <div>
              <label className="block text-sm font-medium">Select Class</label>
              <select required value={invoiceData.school_class_id} onChange={e => setInvoiceData({...invoiceData, school_class_id: e.target.value})} className="w-full border p-2 rounded mt-1">
                <option value="">-- Choose Class --</option>
                {classes.map(c => <option key={c.id} value={c.id}>{c.grade} {c.stream}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium">Amount per Student (KSh)</label>
              <input required type="number" value={invoiceData.amount} onChange={e => setInvoiceData({...invoiceData, amount: e.target.value})} className="w-full border p-2 rounded mt-1" />
            </div>
            <div>
              <label className="block text-sm font-medium">Description</label>
              <input required type="text" value={invoiceData.description} onChange={e => setInvoiceData({...invoiceData, description: e.target.value})} className="w-full border p-2 rounded mt-1" />
            </div>
            <button type="submit" className="w-full bg-blue-600 text-white py-2 rounded hover:bg-blue-700 font-bold">Generate Invoices</button>
          </form>
        </div>

        {/* PETTY CASH */}
        <div className="bg-white p-6 rounded shadow border-t-4 border-orange-500">
          <h2 className="font-bold text-lg mb-4">Record Petty Cash</h2>
          <p className="text-sm text-gray-500 mb-4">Record small expenses and deduct from Cash.</p>
          <form onSubmit={handlePettyCash} className="space-y-4">
            <div>
              <label className="block text-sm font-medium">Expense Category</label>
              <select required value={pettyData.expense_account_id} onChange={e => setPettyData({...pettyData, expense_account_id: e.target.value})} className="w-full border p-2 rounded mt-1">
                <option value="">-- Choose Expense Account --</option>
                {accounts.map(a => <option key={a.id} value={a.id}>{a.account_name}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium">Amount (KSh)</label>
              <input required type="number" value={pettyData.amount} onChange={e => setPettyData({...pettyData, amount: e.target.value})} className="w-full border p-2 rounded mt-1" />
            </div>
            <div>
              <label className="block text-sm font-medium">Description</label>
              <input required type="text" value={pettyData.description} onChange={e => setPettyData({...pettyData, description: e.target.value})} className="w-full border p-2 rounded mt-1" placeholder="e.g. Bought chalk" />
            </div>
            <button type="submit" className="w-full bg-orange-600 text-white py-2 rounded hover:bg-orange-700 font-bold">Post Expense to GL</button>
          </form>
        </div>

      </div>
    </div>
  );
}