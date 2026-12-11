import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';

// Common Header for all PDFs
const addHeader = (doc, title) => {
  doc.setFontSize(22);
  doc.setFont('times', 'bold');
  doc.text('UMOJA SENIOR SCHOOL', 105, 20, { align: 'center' });
  
  doc.setFontSize(10);
  doc.setFont('helvetica', 'normal');
  doc.text('P.O. Box 12345, Nairobi, Kenya | info@umojaschool.ac.ke', 105, 27, { align: 'center' });
  
  doc.setDrawColor(0);
  doc.line(14, 32, 196, 32); // Horizontal line
  
  doc.setFontSize(16);
  doc.setFont('times', 'bold');
  doc.text(title, 105, 42, { align: 'center' });
};

export const generateReceiptPDF = (payment, student) => {
  const doc = new jsPDF();
  addHeader(doc, 'OFFICIAL FEE RECEIPT');

  doc.setFontSize(11);
  doc.setFont('helvetica', 'normal');
  
  // Student Details
  doc.text(`Receipt No: ${payment.receipt_number || 'N/A'}`, 14, 55);
  doc.text(`Date: ${payment.payment_date}`, 14, 62);
  doc.text(`Student: ${student.first_name} ${student.last_name}`, 14, 69);
  doc.text(`Admission No: ${student.admission_number}`, 14, 76);

  // Payment Box
  doc.setDrawColor(0);
  doc.rect(14, 85, 182, 30);
  doc.setFontSize(12);
  doc.setFont('helvetica', 'bold');
  doc.text(`Amount Paid: KSh ${payment.amount}`, 20, 100);
  doc.setFont('helvetica', 'normal');
  doc.text(`Method: ${payment.payment_method}`, 120, 100);
  doc.text(`Reference: ${payment.transaction_reference || 'N/A'}`, 20, 110);

  doc.setFontSize(10);
  doc.text('Received with thanks.', 14, 130);
  doc.text('_________________________', 14, 160);
  doc.text('Bursar Signature', 14, 166);

  doc.save(`Receipt_${payment.receipt_number || student.admission_number}.pdf`);
};

export const generateFeeStatementPDF = (statement) => {
  const doc = new jsPDF();
  addHeader(doc, 'FEE STATEMENT');

  doc.setFontSize(11);
  doc.text(`Student: ${statement.student.first_name} ${statement.student.last_name}`, 14, 55);
  doc.text(`Admission No: ${statement.student.admission_number}`, 14, 62);
  doc.text(`Class: ${statement.student.school_class_name || 'N/A'}`, 14, 69);

  // Table Data
  const tableRows = statement.rows.map(row => [
    row.date,
    row.ref,
    row.description,
    row.charge !== '0.00' ? row.charge : '-',
    row.payment !== '0.00' ? row.payment : '-'
  ]);

  autoTable(doc, {
    startY: 80,
    head: [['Date', 'Ref', 'Description', 'Charge (KSh)', 'Payment (KSh)']],
    body: tableRows,
    theme: 'striped',
    headStyles: { fillColor: [30, 58, 138] }, // Umoja Blue
  });

  const finalY = doc.lastAutoTable.finalY + 10;
  
  doc.setFont('helvetica', 'bold');
  doc.text(`Total Charges: KSh ${statement.total_charges}`, 14, finalY);
  doc.text(`Total Payments: KSh ${statement.total_payments}`, 14, finalY + 7);
  doc.setFontSize(14);
  doc.text(`Closing Balance: KSh ${statement.closing_balance}`, 14, finalY + 16);

  doc.save(`Statement_${statement.student.admission_number}.pdf`);
};

export const generateReportCardPDF = (reportData) => {
  const doc = new jsPDF();
  addHeader(doc, 'ACADEMIC REPORT CARD');

  doc.setFontSize(11);
  doc.setFont('helvetica', 'normal');
  doc.text(`Student: ${reportData.student}`, 14, 55);
  doc.text(`Term: ${reportData.term_name}`, 14, 62);
  doc.text(`Year: 2026`, 14, 69);

  const tableRows = reportData.results.map(r => [
    r.subject,
    r.score,
    r.grade
  ]);

  autoTable(doc, {
    startY: 80,
    head: [['Subject', 'Score (%)', 'Grade']],
    body: tableRows,
    theme: 'grid',
    headStyles: { fillColor: [128, 0, 32] }, // Umoja Maroon
  });

  const finalY = doc.lastAutoTable.finalY + 20;
  
  doc.setFont('helvetica', 'bold');
  doc.text('Class Teacher Comments:', 14, finalY);
  doc.setFont('helvetica', 'normal');
  doc.text('A commendable performance. Keep up the good work.', 14, finalY + 7);

  doc.setFont('helvetica', 'bold');
  doc.text('Principal Signature:', 14, finalY + 30);
  doc.text('_________________________', 14, finalY + 38);

  doc.save(`ReportCard_${reportData.term_name.replace(' ', '_')}.pdf`);
};

export const generateFeeStructurePDF = (structures, year) => {
  const doc = new jsPDF();
  addHeader(doc, `FEE STRUCTURE - ${year}`);

  const tableRows = structures.map(s => [
    s.grade,
    `KSh ${s.amount}`
  ]);

  autoTable(doc, {
    startY: 55,
    head: [['Grade', 'Termly Amount']],
    body: tableRows,
    theme: 'grid',
  });

  doc.save(`Fee_Structure_${year}.pdf`);
};
export const generateStudentFeeStructurePDF = (structure, student) => {
  const doc = new jsPDF();
  addHeader(doc, 'OFFICIAL FEE STRUCTURE');

  doc.setFontSize(11);
  doc.setFont('helvetica', 'normal');
  doc.text(`Student Name: ${student.first_name} ${student.last_name}`, 14, 55);
  doc.text(`Admission No: ${student.admission_number}`, 14, 62);
  doc.text(`Class: ${student.school_class_name || 'Grade ' + structure.grade}`, 14, 69);
  doc.text(`Academic Year: ${structure.academic_year}`, 14, 76);

  autoTable(doc, {
    startY: 90,
    head: [['Grade', 'Required Fee (KSh)']],
    body: [[`Grade ${structure.grade}`, structure.amount]],
    theme: 'grid',
    headStyles: { fillColor: [128, 0, 32] }, // Umoja Maroon
  });

  const finalY = doc.lastAutoTable.finalY + 20;
  
  doc.setFont('helvetica', 'bold');
  doc.text('Payment Instructions:', 14, finalY);
  doc.setFont('helvetica', 'normal');
  doc.text('1. Pay via M-Pesa using the Paybill number provided by the school.', 14, finalY + 7);
  doc.text('2. Indicate your Admission Number as the Account Number.', 14, finalY + 14);
  doc.text('3. You can also pay via the Student Portal using the "Pay Fees" tab.', 14, finalY + 21);

  doc.save(`FeeStructure_${student.admission_number}.pdf`);
};

export const generatePurchaseOrderPDF = (purchaseOrder, supplier, documentType = 'LPO') => {
  const isInvoice = documentType === 'invoice';
  const title = isInvoice ? 'MATERIALS INVOICE' : 'LOCAL PURCHASE ORDER';
  const doc = new jsPDF();
  addHeader(doc, title);

  doc.setFontSize(11);
  doc.setFont('helvetica', 'normal');
  doc.text(`LPO No: ${purchaseOrder.order_number}`, 14, 55);
  doc.text(`Date: ${purchaseOrder.order_date}`, 14, 62);
  doc.text(`Supplier: ${supplier?.name || purchaseOrder.supplier_name || '—'}`, 14, 69);
  doc.text(`Phone: ${supplier?.phone || '—'}`, 14, 76);
  doc.text(`Email: ${supplier?.email || '—'}`, 14, 83);

  autoTable(doc, {
    startY: 94,
    head: [['Material', 'Unit', 'Quantity', 'Unit price (KSh)', 'Amount (KSh)']],
    body: (purchaseOrder.lines || []).map((line) => [
      line.item_name,
      line.unit_of_measure || '—',
      line.quantity,
      line.unit_price,
      line.line_total,
    ]),
    theme: 'grid',
    headStyles: { fillColor: [128, 0, 32] },
  });

  const finalY = doc.lastAutoTable.finalY + 12;
  doc.setFont('helvetica', 'bold');
  doc.text(`Total: KSh ${purchaseOrder.total_amount}`, 14, finalY);
  doc.setFont('helvetica', 'normal');
  doc.text(`Status: ${purchaseOrder.status}`, 14, finalY + 8);
  doc.text('Authorized by: __________________________', 14, finalY + 28);
  doc.text('Supplier signature: ______________________', 14, finalY + 42);

  const prefix = isInvoice ? 'Materials_Invoice' : 'LPO';
  doc.save(`${prefix}_${purchaseOrder.order_number}.pdf`);
};