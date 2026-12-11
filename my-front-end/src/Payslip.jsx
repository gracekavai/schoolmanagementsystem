export default function Payslip({ data, onClose }) {
  if (!data) return null;

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
      <div className="bg-white w-150 shadow-2xl rounded-lg overflow-hidden border border-gray-300">
        
        {/* Header */}
        <div className="bg-blue-900 text-white p-6 text-center">
          <h1 className="text-3xl font-serif tracking-widest">UMOJA</h1>
          <h2 className="text-sm uppercase tracking-widest">Senior School</h2>
          <hr className="my-3 border-blue-700" />
          <p className="text-xs uppercase tracking-widest">Employee Payslip</p>
        </div>

        {/* Employee Details */}
        <div className="p-6">
          <table className="w-full text-sm mb-6">
            <tbody>
              <tr>
                <td className="text-gray-500 py-1">Employee</td>
                <td className="font-bold text-right">{data.staff_name}</td>
              </tr>
              <tr>
                <td className="text-gray-500 py-1">Job Title</td>
                <td className="font-bold text-right">{data.job_title}</td>
              </tr>
              <tr>
                <td className="text-gray-500 py-1">Pay Period</td>
                <td className="font-bold text-right">{data.period_name}</td>
              </tr>
            </tbody>
          </table>

          <div className="border-t border-gray-300"></div>

          {/* Earnings */}
          <div className="my-4">
            <h3 className="font-bold text-gray-800 mb-2">Earnings</h3>
            <div className="flex justify-between text-sm py-1">
              <span>Basic Salary</span>
              <span>KSh {data.basic_salary}</span>
            </div>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>Allowances</span>
              <span>KSh {data.allowances}</span>
            </div>
            <div className="flex justify-between font-bold text-sm py-2">
              <span>Gross Salary</span>
              <span>KSh {data.gross_salary}</span>
            </div>
          </div>

          {/* Deductions */}
          <div className="my-4">
            <h3 className="font-bold text-gray-800 mb-2">Deductions</h3>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>PAYE</span>
              <span>KSh {data.paye}</span>
            </div>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>NSSF</span>
              <span>KSh {data.nssf}</span>
            </div>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>SHIF</span>
              <span>KSh {data.shif}</span>
            </div>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>Housing Levy</span>
              <span>KSh {data.housing_levy}</span>
            </div>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>Additional Pension</span>
              <span>KSh {data.pension_contribution}</span>
            </div>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>Post-retirement Medical</span>
              <span>KSh {data.post_retirement_medical}</span>
            </div>
            <div className="flex justify-between text-sm py-1 border-b pb-2">
              <span>Other Deductions</span>
              <span>KSh {data.other_deductions}</span>
            </div>
          </div>

          {/* Net Salary */}
          <div className="bg-gray-100 p-4 mt-6 border border-gray-300 flex justify-between items-center">
            <span className="font-bold text-gray-800">NET SALARY PAYABLE</span>
            <span className="text-xl font-bold text-blue-900">KSh {data.net_salary}</span>
          </div>
          
          <p className="text-[10px] text-gray-500 text-center mt-4">
            Statutory amounts are calculated from the employee details recorded for this payroll period. Verify deductions before approval.
          </p>
        </div>

        {/* Action */}
        <div className="bg-gray-50 p-4 border-t flex justify-end">
          <button onClick={onClose} className="px-4 py-2 bg-gray-200 text-gray-800 rounded font-bold hover:bg-gray-300">
            Close
          </button>
          <button onClick={() => window.print()} className="ml-2 px-4 py-2 bg-blue-600 text-white rounded font-bold hover:bg-blue-700">
            Print
          </button>
        </div>
      </div>
    </div>
  );
}