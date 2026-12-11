import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import api from './api';

export default function Activities() {
  const [activities, setActivities] = useState([]);
  const [advances, setAdvances] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const navigate = useNavigate();

  // Form states
  const [newActivity, setNewActivity] = useState({ name: '', activity_type: 'TRIP', date: new Date().toISOString().split('T')[0] });
  const [newAdvance, setNewAdvance] = useState({ activity: '', staff_name: '', amount: '', issue_date: new Date().toISOString().split('T')[0] });
  
  // Receipts state for a selected advance
  const [selectedAdvance, setSelectedAdvance] = useState(null);
  const [receipts, setReceipts] = useState([]);
  const [newReceipt, setNewReceipt] = useState({ description: '', amount: '', receipt_date: new Date().toISOString().split('T')[0] });

  const [showActivityModal, setShowActivityModal] = useState(false);
  const [showAdvanceModal, setShowAdvanceModal] = useState(false);

  useEffect(() => {
    fetchData();
  }, []);

  const fetchData = async () => {
    try {
      const [actRes, advRes] = await Promise.all([
        api.get('/activities/'),
        api.get('/activities/advances/')
      ]);
      setActivities(actRes.data.results || actRes.data);
      setAdvances(advRes.data.results || advRes.data);
    } catch (err) {
      if (err.response?.status === 401 || err.response?.status === 403) {
        navigate('/');
      } else {
        setError('Failed to load activities data.');
      }
    } finally {
      setLoading(false);
    }
  };

  const handleAddActivity = async (e) => {
    e.preventDefault();
    try {
      await api.post('/activities/', newActivity);
      setShowActivityModal(false);
      setNewActivity({ name: '', activity_type: 'TRIP', date: new Date().toISOString().split('T')[0] });
      fetchData();
    } catch (err) {
      alert('Failed to add activity.');
    }
  };

  const handleAddAdvance = async (e) => {
    e.preventDefault();
    try {
      await api.post('/activities/advances/', newAdvance);
      setShowAdvanceModal(false);
      setNewAdvance({ activity: '', staff_name: '', amount: '', issue_date: new Date().toISOString().split('T')[0] });
      fetchData();
    } catch (err) {
      alert('Failed to add advance.');
    }
  };

  const handleIssueAdvance = async (id) => {
    if (!window.confirm("Are you sure you want to issue this advance? This will post to the General Ledger.")) return;
    try {
      await api.post(`/activities/advances/${id}/issue/`);
      fetchData();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to issue advance.');
    }
  };

  const handleOpenSettle = (adv) => {
    setSelectedAdvance(adv);
    setReceipts(adv.receipts || []);
  };

  const handleAddReceipt = async (e) => {
    e.preventDefault();
    try {
      await api.post('/activities/receipts/', { ...newReceipt, advance: selectedAdvance.id });
      // Refresh the specific advance
      const res = await api.get(`/activities/advances/${selectedAdvance.id}/`);
      setSelectedAdvance(res.data);
      setReceipts(res.data.receipts);
      setNewReceipt({ description: '', amount: '', receipt_date: new Date().toISOString().split('T')[0] });
    } catch (err) {
      alert('Failed to add receipt.');
    }
  };

  const handleSettleAdvance = async () => {
    if (!window.confirm("Are you sure you want to settle this advance? This will post to the General Ledger.")) return;
    try {
      await api.post(`/activities/advances/${selectedAdvance.id}/settle/`);
      setSelectedAdvance(null);
      fetchData();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to settle advance.');
    }
  };

  if (loading) return <div className="p-8 text-center text-gray-500">Loading activities...</div>;

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <header className="bg-blue-900 text-white p-4 flex justify-between items-center">
        <div className="flex items-center gap-4">
          <h1 className="text-xl font-bold">Umoja Senior School</h1>
          <span className="text-sm bg-blue-800 px-2 py-1 rounded">Activities & Imprest</span>
        </div>
        <button onClick={() => navigate('/')} className="bg-blue-700 px-3 py-1 rounded hover:bg-blue-600 text-sm">
          Sign out
        </button>
      </header>

      <main className="max-w-6xl mx-auto p-6 space-y-8">
        {error && <div className="bg-red-100 text-red-700 p-4 rounded-lg">{error}</div>}

        {/* Action Bar */}
        <div className="flex justify-between items-center bg-white p-4 rounded-lg shadow">
          <div>
            <h2 className="text-xl font-bold text-gray-800">Activities Dashboard</h2>
            <p className="text-sm text-gray-500">Manage trips, games, and staff advances.</p>
          </div>
          <div className="flex gap-2">
            <button onClick={() => setShowActivityModal(true)} className="bg-white border border-gray-300 text-gray-700 px-4 py-2 rounded hover:bg-gray-50">
              + New Activity
            </button>
            <button onClick={() => setShowAdvanceModal(true)} className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700">
              + Issue Advance
            </button>
          </div>
        </div>

        {/* Advances Table */}
        <div className="bg-white rounded-lg shadow overflow-hidden">
          <table className="w-full text-left border-collapse">
            <thead className="bg-gray-100 text-gray-600 text-sm uppercase">
              <tr>
                <th className="p-4 border-b">Staff Name</th>
                <th className="p-4 border-b">Activity</th>
                <th className="p-4 border-b">Amount (KSh)</th>
                <th className="p-4 border-b">Date</th>
                <th className="p-4 border-b">Status</th>
                <th className="p-4 border-b">Actions</th>
              </tr>
            </thead>
            <tbody className="text-gray-700">
              {advances.length === 0 ? (
                <tr><td colSpan="6" className="p-8 text-center text-gray-400 italic">No advances issued yet.</td></tr>
              ) : (
                advances.map((adv) => (
                  <tr key={adv.id} className="border-b hover:bg-gray-50">
                    <td className="p-4 font-medium">{adv.staff_name}</td>
                    <td className="p-4 text-sm">{adv.activity_name}</td>
                    <td className="p-4 font-bold text-red-600">{adv.amount}</td>
                    <td className="p-4 text-sm">{adv.issue_date}</td>
                    <td className="p-4">
                      <span className={`px-2 py-1 rounded text-xs font-bold ${adv.status === 'OPEN' ? 'bg-yellow-100 text-yellow-800' : 'bg-green-100 text-green-800'}`}>
                        {adv.status}
                      </span>
                    </td>
                    <td className="p-4">
                      {adv.status === 'OPEN' && !adv.journal_entry ? (
                        <button onClick={() => handleIssueAdvance(adv.id)} className="text-white bg-blue-600 px-3 py-1 rounded text-sm hover:bg-blue-700">
                          Issue Funds
                        </button>
                      ) : adv.status === 'OPEN' ? (
                        <button onClick={() => handleOpenSettle(adv)} className="text-white bg-green-600 px-3 py-1 rounded text-sm hover:bg-green-700">
                          Settle
                        </button>
                      ) : (
                        <span className="text-gray-400 text-sm">Settled</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </main>

      {/* Add Activity Modal */}
      {showActivityModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center">
          <div className="bg-white p-6 rounded-lg shadow-xl w-96">
            <h3 className="text-lg font-bold mb-4">Create Activity</h3>
            <form onSubmit={handleAddActivity} className="space-y-4">
              <div>
                <label className="block text-sm text-gray-700">Activity Name</label>
                <input required type="text" value={newActivity.name} onChange={e => setNewActivity({...newActivity, name: e.target.value})} 
                  className="w-full border p-2 rounded" placeholder="e.g. Nairobi Music Festival" />
              </div>
              <div>
                <label className="block text-sm text-gray-700">Type</label>
                <select value={newActivity.activity_type} onChange={e => setNewActivity({...newActivity, activity_type: e.target.value})} className="w-full border p-2 rounded">
                  <option value="TRIP">School Trip</option>
                  <option value="GAMES">Sports/Games</option>
                  <option value="PRAYER">Prayer Day</option>
                  <option value="OTHER">Other</option>
                </select>
              </div>
              <div>
                <label className="block text-sm text-gray-700">Date</label>
                <input required type="date" value={newActivity.date} onChange={e => setNewActivity({...newActivity, date: e.target.value})} 
                  className="w-full border p-2 rounded" />
              </div>
              <div className="flex justify-end gap-2 mt-4">
                <button type="button" onClick={() => setShowActivityModal(false)} className="px-4 py-2 border rounded text-gray-600 hover:bg-gray-100">Cancel</button>
                <button type="submit" className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700">Save</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Add Advance Modal */}
      {showAdvanceModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center">
          <div className="bg-white p-6 rounded-lg shadow-xl w-96">
            <h3 className="text-lg font-bold mb-4">Issue Advance</h3>
            <form onSubmit={handleAddAdvance} className="space-y-4">
              <div>
                <label className="block text-sm text-gray-700">Select Activity</label>
                <select required value={newAdvance.activity} onChange={e => setNewAdvance({...newAdvance, activity: e.target.value})} className="w-full border p-2 rounded">
                  <option value="">-- Choose --</option>
                  {activities.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-sm text-gray-700">Staff Name</label>
                <input required type="text" value={newAdvance.staff_name} onChange={e => setNewAdvance({...newAdvance, staff_name: e.target.value})} 
                  className="w-full border p-2 rounded" placeholder="e.g. Mr. Otieno" />
              </div>
              <div>
                <label className="block text-sm text-gray-700">Amount (KSh)</label>
                <input required type="number" step="0.01" value={newAdvance.amount} onChange={e => setNewAdvance({...newAdvance, amount: e.target.value})} 
                  className="w-full border p-2 rounded" placeholder="e.g. 20000" />
              </div>
              <div>
                <label className="block text-sm text-gray-700">Date</label>
                <input required type="date" value={newAdvance.issue_date} onChange={e => setNewAdvance({...newAdvance, issue_date: e.target.value})} 
                  className="w-full border p-2 rounded" />
              </div>
              <div className="flex justify-end gap-2 mt-4">
                <button type="button" onClick={() => setShowAdvanceModal(false)} className="px-4 py-2 border rounded text-gray-600 hover:bg-gray-100">Cancel</button>
                <button type="submit" className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700">Save Draft</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Settle Advance Modal */}
      {selectedAdvance && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center">
          <div className="bg-white p-6 rounded-lg shadow-xl w-125">
            <h3 className="text-lg font-bold mb-2">Settle Advance: {selectedAdvance.staff_name}</h3>
            <p className="text-sm text-gray-500 mb-4">Total Advance: KSh {selectedAdvance.amount}</p>
            
            <div className="mb-4 bg-gray-50 p-4 rounded border">
              <h4 className="font-bold text-sm mb-2">Receipts Entered:</h4>
              {receipts.length === 0 ? (
                <p className="text-xs text-gray-400 italic">No receipts entered yet.</p>
              ) : (
                <ul className="space-y-2">
                  {receipts.map(r => (
                    <li key={r.id} className="flex justify-between text-sm">
                      <span>{r.description}</span>
                      <span className="font-bold">KSh {r.amount}</span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="border-t mt-2 pt-2 flex justify-between text-sm font-bold">
                <span>Unspent Cash to Return:</span>
                <span className="text-green-600">
                  KSh {selectedAdvance.amount - receipts.reduce((sum, r) => sum + parseFloat(r.amount), 0)}
                </span>
              </div>
            </div>

            <form onSubmit={handleAddReceipt} className="space-y-3 mb-6">
              <h4 className="font-bold text-sm">Add Receipt</h4>
              <input required type="text" placeholder="Description (e.g. Bus Hire)" value={newReceipt.description} onChange={e => setNewReceipt({...newReceipt, description: e.target.value})} className="w-full border p-2 rounded text-sm" />
              <div className="flex gap-2">
                <input required type="number" step="0.01" placeholder="Amount" value={newReceipt.amount} onChange={e => setNewReceipt({...newReceipt, amount: e.target.value})} className="w-full border p-2 rounded text-sm" />
                <button type="submit" className="bg-gray-800 text-white px-4 rounded text-sm hover:bg-gray-700">Add</button>
              </div>
            </form>

            <div className="flex justify-end gap-2 mt-4 border-t pt-4">
              <button type="button" onClick={() => setSelectedAdvance(null)} className="px-4 py-2 border rounded text-gray-600 hover:bg-gray-100">Cancel</button>
              <button onClick={handleSettleAdvance} className="px-4 py-2 bg-green-600 text-white rounded hover:bg-green-700">Settle & Post to GL</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}