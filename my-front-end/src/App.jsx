import { Navigate, Route, Routes } from 'react-router-dom';
import AccountsWorkspace from './AccountsWorkspace';
import AcademicsWorkspace from './AcademicsWorkspace';
import Home from './Home';
import Layout from './Layout';
import Login from './Login';
import Portal from './Portal';
import StaffPortal from './StaffPortal';
import Stores from './stores';
import TrialBalance from './pages/TrialBalance';
import FeeRegister from './pages/FeeRegister';

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/login/:role" element={<Login />} />
      <Route path="/portal/*" element={<Portal />} />
      <Route path="/workspace/accounts/*" element={<AccountsWorkspace />} />
      <Route path="/workspace/academics/*" element={<AcademicsWorkspace />} />
      <Route path="/workspace/stores/*" element={<Stores />} />
      <Route path="/workspace/:role/*" element={<StaffPortal />} />
      <Route path="/finance" element={<Layout />}>
        <Route index element={<Navigate to="/finance/trial-balance" replace />} />
        <Route path="trial-balance" element={<TrialBalance />} />
        <Route path="fee-register" element={<FeeRegister />} />
        <Route path="general-ledger" element={<div className="finance-placeholder"><h1>General ledger</h1><p>Journal activity and account balances are available in your accounting workspace.</p></div>} />
        <Route path="cashbook" element={<div className="finance-placeholder"><h1>Cashbook</h1><p>Cash movement reports are available in your accounting workspace.</p></div>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
