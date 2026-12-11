import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import api from './api'; // Import your custom API client
import { generatePurchaseOrderPDF } from './pdfGenerator';

const initialOrderLine = () => ({ item: '', quantity: '1', unit_price: '' });
const getRows = (payload) => Array.isArray(payload) ? payload : payload?.results || [];
const getApiErrorMessage = (requestError, fallback) => {
  const data = requestError.response?.data;
  if (typeof data?.detail === 'string') return data.detail;
  if (typeof data?.error === 'string') return data.error;
  if (data && typeof data === 'object') {
    const messages = Object.entries(data).flatMap(([field, value]) => (
      (Array.isArray(value) ? value : [value]).map((message) => `${field}: ${message}`)
    ));
    if (messages.length) return messages.join(' ');
  }
  return fallback;
};
const workspaceDate = new Intl.DateTimeFormat(undefined, {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
}).format(new Date());

function localDateValue() {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 10);
}

export default function Stores() {
  const [profile, setProfile] = useState(null);
  const [items, setItems] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [purchaseOrders, setPurchaseOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  // Form states
  const [newItem, setNewItem] = useState({ name: '', category: 'STATIONERY', unit_of_measure: 'Pcs' });
  const [newSupplier, setNewSupplier] = useState({ name: '', phone: '', email: '' });
  const [newOrder, setNewOrder] = useState({
    supplier: '',
    order_date: localDateValue(),
    lines: [initialOrderLine()],
  });
  const [showItemModal, setShowItemModal] = useState(false);
  const [showSupplierModal, setShowSupplierModal] = useState(false);
  const [showOrderForm, setShowOrderForm] = useState(false);
  const [activeSection, setActiveSection] = useState('overview');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);

  const fetchData = useCallback(async () => {
    try {
      const [profileResponse, itemsResponse, suppliersResponse, ordersResponse] = await Promise.all([
        api.get('/auth/me/'),
        api.get('/inventory/items/'),
        api.get('/inventory/suppliers/'),
        api.get('/inventory/purchase-orders/'),
      ]);
      const role = String(profileResponse.data.role || '').toUpperCase();
      if (!profileResponse.data.is_superuser && !['PROCUREMENT', 'STORE_KEEPER'].includes(role)) {
        navigate('/login/stores', { replace: true });
        return;
      }
      setProfile(profileResponse.data);
      setItems(getRows(itemsResponse.data));
      setSuppliers(getRows(suppliersResponse.data));
      setPurchaseOrders(getRows(ordersResponse.data));
    } catch (requestError) {
      if (requestError.response?.status === 401 || requestError.response?.status === 403) {
        navigate('/login/stores', { replace: true });
      } else {
        console.error('Failed to load stores data.', requestError);
        setError(requestError.response?.data?.detail || 'Could not load inventory, suppliers, and purchase orders.');
      }
    } finally {
      setLoading(false);
    }
  }, [navigate]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  const handleAddItem = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    setNotice('');
    try {
      await api.post('/inventory/items/', newItem);
      setShowItemModal(false);
      setNewItem({ name: '', category: 'STATIONERY', unit_of_measure: 'Pcs' });
      setNotice('Inventory item added.');
      await fetchData();
    } catch (requestError) {
      console.error('Failed to add inventory item.', requestError);
      setError(getApiErrorMessage(requestError, 'Failed to add item.'));
    } finally {
      setSaving(false);
    }
  };

  const handleAddSupplier = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    setNotice('');
    try {
      await api.post('/inventory/suppliers/', newSupplier);
      setShowSupplierModal(false);
      setNewSupplier({ name: '', phone: '', email: '' });
      setNotice('Supplier added.');
      await fetchData();
    } catch (requestError) {
      console.error('Failed to add supplier.', requestError);
      setError(getApiErrorMessage(requestError, 'Failed to add supplier.'));
    } finally {
      setSaving(false);
    }
  };

  const updateOrderLine = (index, field, value) => {
    setNewOrder((current) => ({
      ...current,
      lines: current.lines.map((line, lineIndex) => (
        lineIndex === index ? { ...line, [field]: value } : line
      )),
    }));
  };

  const handleCreateOrder = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    setNotice('');
    const payload = {
      supplier: Number(newOrder.supplier),
      order_date: newOrder.order_date,
      lines: newOrder.lines.map((line) => ({
        item: Number(line.item),
        quantity: Number(line.quantity),
        unit_price: line.unit_price,
      })),
    };
    try {
      const response = await api.post('/inventory/purchase-orders/', payload);
      setPurchaseOrders((current) => [response.data, ...current]);
      setShowOrderForm(false);
      setNewOrder({ supplier: '', order_date: localDateValue(), lines: [initialOrderLine()] });
      setNotice(`LPO ${response.data.order_number} created.`);
    } catch (requestError) {
      console.error('Failed to create local purchase order.', requestError);
      setError(getApiErrorMessage(requestError, 'Failed to create the LPO. Check the supplier and material lines.'));
    } finally {
      setSaving(false);
    }
  };

  const handleLogout = async () => {
    try {
      await api.post('/auth/logout/');
      navigate('/');
    } catch (requestError) {
      console.error('Failed to sign out of stores workspace.', requestError);
      setError('Unable to sign out right now. Please try again.');
    }
  };

  const draftOrderTotal = newOrder.lines.reduce(
    (total, line) => total + (Number(line.quantity) || 0) * (Number(line.unit_price) || 0),
    0,
  );

  if (loading) return <div className="p-8 text-center text-gray-500">Loading stores data...</div>;

  return (
    <main className="workspace-page staff-page">
      <header className="staff-header">
        <Link className="brand" to="/" aria-label="Umoja Senior School home">
          <span className="brand-mark">U</span>
          <span className="brand-copy"><strong>UMOJA</strong><span>SENIOR SCHOOL</span></span>
        </Link>
        <div className="staff-account">
          <span className="staff-profile">
            <span className="staff-profile-avatar">{profile?.username?.slice(0, 1).toUpperCase() || 'U'}</span>
            <span><strong>{profile?.username || 'Stores team'}</strong><small>{profile?.role?.replaceAll('_', ' ') || 'STORES'}</small></span>
          </span>
          <button type="button" onClick={handleLogout}>Sign out</button>
        </div>
      </header>

      <div className="workspace-layout">
        <aside className="workspace-sidebar">
          <p>STORES WORKSPACE</p>
          <nav aria-label="Stores workspace navigation">
            <a className={activeSection === 'overview' ? 'is-active' : ''} href="#overview" onClick={() => setActiveSection('overview')}><span>OV</span>Overview<b aria-hidden="true">›</b></a>
            <a className={activeSection === 'purchase-orders' ? 'is-active' : ''} href="#purchase-orders" onClick={() => setActiveSection('purchase-orders')}><span>PO</span>Purchase orders<b aria-hidden="true">›</b></a>
            <a className={activeSection === 'inventory' ? 'is-active' : ''} href="#inventory" onClick={() => setActiveSection('inventory')}><span>IN</span>Inventory items<b aria-hidden="true">›</b></a>
            <a className={activeSection === 'suppliers' ? 'is-active' : ''} href="#suppliers" onClick={() => setActiveSection('suppliers')}><span>SU</span>Suppliers<b aria-hidden="true">›</b></a>
          </nav>
          <div className="workspace-sidebar-foot"><span /> Stores & procurement</div>
        </aside>

        <section className="workspace-main">
          <div className="workspace-welcome">
            <div>
              <p className="finance-eyebrow"><span /> STORES & PROCUREMENT</p>
              <h1>Inventory workspace</h1>
              <p>Manage materials, supplier details, purchase orders, and printable documents.</p>
            </div>
            <div className="workspace-date">
              {workspaceDate}
              <span><i /> Stores workspace</span>
            </div>
          </div>

          <div className="workspace-stat-grid">
            <article><span className="workspace-stat-icon">IN</span><div><p>Inventory items</p><strong>{items.length}</strong><small>Materials in catalogue</small></div></article>
            <article><span className="workspace-stat-icon is-gold">SU</span><div><p>Suppliers</p><strong>{suppliers.length}</strong><small>Registered suppliers</small></div></article>
            <article><span className="workspace-stat-icon is-green">PO</span><div><p>Purchase orders</p><strong>{purchaseOrders.length}</strong><small>Local purchase orders</small></div></article>
            <article><span className="workspace-stat-icon is-blue">AC</span><div><p>Active materials</p><strong>{items.filter((item) => item.is_active).length}</strong><small>Available for LPOs</small></div></article>
          </div>

        {error && !showItemModal && !showSupplierModal && <div className="workspace-alert is-error" role="alert">{error}</div>}
        {notice && <div className="workspace-alert" role="status">{notice}</div>}

        {/* Action Bar */}
        <div className="workspace-panel" id="overview">
          <div className="workspace-section-heading">
            <div><h2>Inventory dashboard</h2><p>Manage materials, suppliers, purchase orders, and invoices.</p></div>
            <div className="stores-action-buttons">
              <button type="button" onClick={() => { setShowOrderForm((visible) => !visible); setActiveSection('purchase-orders'); }} className="workspace-primary-button">
                + Create LPO
              </button>
              <button type="button" onClick={() => { setError(''); setShowSupplierModal(true); }} className="workspace-secondary-button">
                + Add Supplier
              </button>
              <button type="button" onClick={() => { setError(''); setShowItemModal(true); }} className="workspace-secondary-button">
                + Add Item
              </button>
            </div>
          </div>
        </div>

        {showOrderForm && (
          <form onSubmit={handleCreateOrder} className="workspace-form-card">
            <div className="workspace-form-heading">
              <div>
                <h2 className="text-lg font-bold text-gray-800">New local purchase order</h2>
                <p className="text-sm text-gray-500">Select the supplier and list each material, quantity, and unit price.</p>
              </div>
              <button type="button" onClick={() => setShowOrderForm(false)} className="workspace-secondary-button">Close</button>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                Supplier
                <select
                  required
                  value={newOrder.supplier}
                  onChange={(event) => setNewOrder((current) => ({ ...current, supplier: event.target.value }))}
                  className="w-full border p-2 rounded"
                >
                  <option value="" disabled>Select supplier</option>
                  {suppliers.filter((supplier) => supplier.is_active).map((supplier) => (
                    <option key={supplier.id} value={supplier.id}>{supplier.name}</option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1 text-sm font-medium text-gray-700">
                LPO date
                <input
                  type="date"
                  required
                  value={newOrder.order_date}
                  onChange={(event) => setNewOrder((current) => ({ ...current, order_date: event.target.value }))}
                  className="w-full border p-2 rounded"
                />
              </label>
            </div>
            <div className="space-y-3">
              <div className="flex justify-between items-center">
                <h3 className="font-semibold text-gray-800">Materials</h3>
                <button
                  type="button"
                  onClick={() => setNewOrder((current) => ({ ...current, lines: [...current.lines, initialOrderLine()] }))}
                  className="workspace-text-button"
                  disabled={!items.some((item) => item.is_active)}
                >
                  + Add material
                </button>
              </div>
              {newOrder.lines.map((line, index) => (
                <div className="grid gap-3 items-end md:grid-cols-12" key={`order-line-${index}`}>
                  <label className="grid gap-1 text-sm text-gray-700 md:col-span-5">
                    Item
                    <select
                      required
                      value={line.item}
                      onChange={(event) => updateOrderLine(index, 'item', event.target.value)}
                      className="w-full border p-2 rounded"
                    >
                      <option value="" disabled>Select material</option>
                      {items.filter((item) => item.is_active).map((item) => (
                        <option key={item.id} value={item.id}>{item.name} · {item.unit_of_measure}</option>
                      ))}
                    </select>
                  </label>
                  <label className="grid gap-1 text-sm text-gray-700 md:col-span-2">
                    Quantity
                    <input
                      type="number"
                      min="1"
                      step="1"
                      required
                      value={line.quantity}
                      onChange={(event) => updateOrderLine(index, 'quantity', event.target.value)}
                      className="w-full border p-2 rounded"
                    />
                  </label>
                  <label className="grid gap-1 text-sm text-gray-700 md:col-span-3">
                    Unit price (KSh)
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      required
                      value={line.unit_price}
                      onChange={(event) => updateOrderLine(index, 'unit_price', event.target.value)}
                      className="w-full border p-2 rounded"
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => setNewOrder((current) => ({
                      ...current,
                      lines: current.lines.length > 1
                        ? current.lines.filter((_, lineIndex) => lineIndex !== index)
                        : current.lines,
                    }))}
                    className="text-sm text-red-700 underline md:col-span-2"
                    disabled={newOrder.lines.length === 1}
                  >
                    Remove
                  </button>
                </div>
              ))}
            </div>
            <p className="text-right font-semibold text-gray-800">
              Estimated total: KSh {draftOrderTotal.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </p>
            {!suppliers.some((supplier) => supplier.is_active) && (
              <p className="text-sm text-amber-800">Add an active supplier before creating an LPO.</p>
            )}
            {!items.some((item) => item.is_active) && (
              <p className="text-sm text-amber-800">Add active inventory items before adding order lines.</p>
            )}
            <div className="workspace-form-actions">
              <button type="button" onClick={() => setShowOrderForm(false)} className="workspace-secondary-button">Cancel</button>
              <button
                type="submit"
                disabled={saving || !suppliers.some((supplier) => supplier.is_active) || !items.some((item) => item.is_active)}
                className="workspace-primary-button"
              >
                {saving ? 'Creating…' : 'Create LPO'}
              </button>
            </div>
          </form>
        )}

        <section className="workspace-panel" id="purchase-orders">
          <div className="workspace-section-heading">
            <div>
              <h2>Local purchase orders</h2>
              <p>Download print-ready LPOs and materials invoices.</p>
            </div>
            <span className="workspace-status draft">{purchaseOrders.length} orders</span>
          </div>
          {purchaseOrders.length === 0 ? (
            <div className="p-8 text-center text-gray-500">
              <p className="font-semibold">No purchase orders yet.</p>
              <p className="text-sm mt-1">Create an LPO to request materials from a registered supplier.</p>
            </div>
          ) : (
            <div className="divide-y">
              {purchaseOrders.map((order) => {
                const supplier = suppliers.find((entry) => entry.id === order.supplier);
                return (
                  <article key={order.id} className="p-5">
                    <div className="flex flex-wrap justify-between gap-4">
                      <div>
                        <h3 className="font-bold text-gray-800">{order.order_number}</h3>
                        <p className="text-sm text-gray-600">{supplier?.name || order.supplier_name} · {order.order_date}</p>
                        <p className="text-xs text-gray-500 mt-1">{order.lines?.length || 0} material lines</p>
                      </div>
                      <div className="text-right">
                        <strong className="text-gray-800">KSh {Number(order.total_amount || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong>
                        <p className="text-xs text-gray-500">{order.status}</p>
                        <div className="flex flex-wrap justify-end gap-2 mt-3">
                          <button
                            type="button"
                            onClick={() => generatePurchaseOrderPDF(order, supplier, 'LPO')}
                            className="workspace-secondary-button"
                          >
                            Download LPO PDF
                          </button>
                          <button
                            type="button"
                            onClick={() => generatePurchaseOrderPDF(order, supplier, 'invoice')}
                            className="workspace-primary-button"
                          >
                            Download materials invoice PDF
                          </button>
                        </div>
                      </div>
                    </div>
                    {order.lines?.length > 0 && (
                      <div className="overflow-x-auto mt-4">
                        <table className="w-full text-left text-sm">
                          <thead className="text-xs uppercase text-gray-500">
                            <tr>
                              <th className="py-2 pr-3">Material</th>
                              <th className="py-2 px-3">Unit</th>
                              <th className="py-2 px-3 text-right">Quantity</th>
                              <th className="py-2 px-3 text-right">Unit price</th>
                              <th className="py-2 pl-3 text-right">Line total</th>
                            </tr>
                          </thead>
                          <tbody>
                            {order.lines.map((line) => (
                              <tr key={line.id} className="border-t">
                                <td className="py-2 pr-3">{line.item_name}</td>
                                <td className="py-2 px-3">{line.unit_of_measure || '—'}</td>
                                <td className="py-2 px-3 text-right">{line.quantity}</td>
                                <td className="py-2 px-3 text-right">{line.unit_price}</td>
                                <td className="py-2 pl-3 text-right">{line.line_total}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {/* Inventory Table */}
        <div className="workspace-panel" id="inventory">
          <div className="workspace-section-heading">
            <div><h2>Inventory materials</h2><p>Maintain the active catalogue used in supplier orders.</p></div>
          </div>
          <table className="w-full text-left border-collapse">
            <thead className="bg-gray-100 text-gray-600 text-sm uppercase">
              <tr>
                <th className="p-4 border-b">Item Name</th>
                <th className="p-4 border-b">Category</th>
                <th className="p-4 border-b">Unit</th>
                <th className="p-4 border-b">Status</th>
              </tr>
            </thead>
            <tbody className="text-gray-700">
              {items.length === 0 ? (
                <tr>
                  <td colSpan="4" className="p-8 text-center text-gray-400 italic">No items in inventory yet. Click "Add Item" to start.</td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr key={item.id} className="border-b hover:bg-gray-50">
                    <td className="p-4 font-medium">{item.name}</td>
                    <td className="p-4 text-sm">{item.category}</td>
                    <td className="p-4 text-sm">{item.unit_of_measure}</td>
                    <td className="p-4">
                      <span className={`px-2 py-1 rounded text-xs font-bold ${item.is_active ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
                        {item.is_active ? 'ACTIVE' : 'INACTIVE'}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Suppliers Summary */}
        <div className="workspace-panel" id="suppliers">
          <div className="workspace-section-heading"><h2>Supplier details</h2></div>
          <div className="flex flex-wrap gap-4">
            {suppliers.length === 0 ? (
              <p className="text-gray-400 italic text-sm">No suppliers registered.</p>
            ) : (
              suppliers.map(s => (
                <div key={s.id} className="border border-gray-200 rounded p-3 min-w-50 bg-gray-50">
                  <p className="font-bold text-gray-800">{s.name}</p>
                  <p className="text-sm text-gray-600">{s.phone || 'No phone number'}</p>
                  <p className="text-sm text-gray-600">{s.email || 'No email address'}</p>
                </div>
              ))
            )}
          </div>
        </div>
        </section>
      </div>

      {/* Add Item Modal */}
      {showItemModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center">
          <div className="bg-white p-6 rounded-lg shadow-xl w-96">
            <h3 className="text-lg font-bold mb-4">Add New Item</h3>
            {error && <div className="workspace-alert is-error" role="alert">{error}</div>}
            <form onSubmit={handleAddItem} className="space-y-4">
              <div>
                <label className="block text-sm text-gray-700">Item Name</label>
                <input required type="text" value={newItem.name} onChange={e => setNewItem({...newItem, name: e.target.value})} 
                  className="w-full border p-2 rounded" placeholder="e.g. A4 Printing Paper" />
              </div>
              <div>
                <label className="block text-sm text-gray-700">Category</label>
                <select value={newItem.category} onChange={e => setNewItem({...newItem, category: e.target.value})} className="w-full border p-2 rounded">
                  <option value="STATIONERY">Stationery</option>
                  <option value="BOOKS">Books</option>
                  <option value="FOOD">Food</option>
                  <option value="UNIFORM">Uniform</option>
                  <option value="LAB">Lab Equipment</option>
                  <option value="OTHER">Other</option>
                </select>
              </div>
              <div>
                <label className="block text-sm text-gray-700">Unit of Measure</label>
                <input required type="text" value={newItem.unit_of_measure} onChange={e => setNewItem({...newItem, unit_of_measure: e.target.value})} 
                  className="w-full border p-2 rounded" placeholder="e.g. Ream, Box, Pcs" />
              </div>
              <div className="flex justify-end gap-2 mt-4">
                <button type="button" onClick={() => setShowItemModal(false)} className="workspace-secondary-button">Cancel</button>
                <button type="submit" disabled={saving} className="workspace-primary-button">{saving ? 'Saving…' : 'Save Item'}</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Add Supplier Modal */}
      {showSupplierModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center">
          <div className="bg-white p-6 rounded-lg shadow-xl w-96">
            <h3 className="text-lg font-bold mb-4">Add New Supplier</h3>
            {error && <div className="workspace-alert is-error" role="alert">{error}</div>}
            <form onSubmit={handleAddSupplier} className="space-y-4">
              <div>
                <label className="block text-sm text-gray-700">Supplier Name</label>
                <input required type="text" value={newSupplier.name} onChange={e => setNewSupplier({...newSupplier, name: e.target.value})} 
                  className="w-full border p-2 rounded" placeholder="e.g. Text Book Centre" />
              </div>
              <div>
                <label className="block text-sm text-gray-700">Phone</label>
                <input type="text" value={newSupplier.phone} onChange={e => setNewSupplier({...newSupplier, phone: e.target.value})} 
                  className="w-full border p-2 rounded" />
              </div>
              <div>
                <label className="block text-sm text-gray-700">Email</label>
                <input type="email" value={newSupplier.email} onChange={e => setNewSupplier({...newSupplier, email: e.target.value})} 
                  className="w-full border p-2 rounded" />
              </div>
              <div className="flex justify-end gap-2 mt-4">
                <button type="button" onClick={() => setShowSupplierModal(false)} className="workspace-secondary-button">Cancel</button>
                <button type="submit" disabled={saving} className="workspace-primary-button">{saving ? 'Saving…' : 'Save Supplier'}</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </main>
  );
}