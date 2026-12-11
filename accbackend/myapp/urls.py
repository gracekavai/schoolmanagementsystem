from django.urls import include, path
from rest_framework.routers import DefaultRouter
from profiles import portal_views
from academics import views as academic_views
from inventory import views as inventory_views
from activities import views as activity_views
from payroll import views as payroll_views

from . import mpesa_views, views


router = DefaultRouter()

# Existing entities (unchanged URLs)
router.register('classes', views.SchoolClassViewSet, basename='classes')
router.register('students', views.StudentViewSet, basename='students')
router.register('fee-structures', views.FeeStructureViewSet, basename='fee-structures')
router.register('academics/assessments', academic_views.AssessmentViewSet, basename='assessments')
router.register('academics/terms', academic_views.AcademicTermViewSet, basename='academic-terms')
router.register('academics/grade-subjects', academic_views.GradeSubjectViewSet, basename='grade-subjects')
router.register('academics/assessment-types', academic_views.AssessmentTypeViewSet, basename='assessment-types')
router.register('academics/attendance', academic_views.AttendanceViewSet, basename='academic-attendance')


# Charges/payments: use the accounting-aware subclasses.
router.register('charges', views.FeeChargeAccountingViewSet, basename='charges')
router.register('payments', views.FeePaymentAccountingViewSet, basename='payments')

# New GL endpoints
router.register('accounts', views.ChartOfAccountViewSet, basename='accounts')
router.register('financial-years', views.FinancialYearViewSet, basename='financial-years')
router.register('periods', views.AccountingPeriodViewSet, basename='periods')
router.register('system-mappings', views.SystemAccountMappingViewSet, basename='system-mappings')
router.register('payment-methods', views.PaymentMethodAccountViewSet, basename='payment-methods')
router.register('journals', views.JournalEntryViewSet, basename='journals')
router.register('inventory/suppliers', inventory_views.SupplierViewSet, basename='suppliers')
router.register('inventory/items', inventory_views.ItemViewSet, basename='items')
router.register('inventory/purchase-orders', inventory_views.PurchaseOrderViewSet, basename='purchase-orders')
router.register('inventory/stock-issues', inventory_views.StockIssueViewSet, basename='stock-issues')
router.register('activities/advances', activity_views.ImprestAdvanceViewSet, basename='imprest-advances')
router.register('activities/receipts', activity_views.ExpenseReceiptViewSet, basename='expense-receipts')
router.register('activities', activity_views.ActivityViewSet, basename='activities')
router.register('payroll/staff', payroll_views.StaffViewSet, basename='payroll-staff')
router.register('payroll/runs', payroll_views.PayrollRunViewSet, basename='payroll-runs')
router.register('payroll/payslips', payroll_views.PayslipViewSet, basename='payroll-payslips')


urlpatterns = [
    # Auth endpoints → /api/auth/login/, /api/auth/me/, etc.
    path('auth/', include('profiles.urls')),

    # Reports
    path('reports/trial-balance/', views.TrialBalanceView.as_view(), name='trial-balance'),
    path('reports/balance-sheet/', views.BalanceSheetView.as_view(), name='balance-sheet'),
    path('reports/income-statement/', views.IncomeStatementView.as_view(), name='income-statement'),
    path('reports/cashbook/', views.CashbookView.as_view(), name='cashbook'),
    path('cash-transfers/', views.CashTransferView.as_view(), name='cash-transfer'),
    path('reports/journal-register/', views.JournalRegisterView.as_view(), name='journal-register'),
    path('reports/student-statement/<int:student_id>/', views.StudentStatementView.as_view(), name='student-statement'),
    path('reports/outstanding-by-student/', views.OutstandingByStudentView.as_view(), name='outstanding-by-student'),
    path('reports/outstanding-by-class/', views.OutstandingByClassView.as_view(), name='outstanding-by-class'),
    path('reports/fee-collection/', views.FeeCollectionView.as_view(), name='fee-collection'),

    path('academics/class-results/', academic_views.ClassResultsView.as_view(), name='academic-class-results'),
    path('portal/me/', portal_views.PortalMeView.as_view(), name='portal-me'),
    path('portal/me/statement/', portal_views.PortalStatementView.as_view(), name='portal-statement'),
    path('portal/me/payments/', portal_views.PortalPaymentsView.as_view(), name='portal-payments'),
    path('portal/me/outstanding/', portal_views.PortalOutstandingView.as_view(), name='portal-outstanding'),
    path('portal/me/report-card/', academic_views.PortalReportCardViewSet.as_view({'get': 'view'}), name='portal-report-card'),
    path('portal/me/attendance/', academic_views.PortalAttendanceView.as_view(), name='portal-attendance'),

    path('', include(router.urls)),
    path('mpesa/pay/', mpesa_views.initiate_stk_push, name='mpesa-pay'),
    path('mpesa/callback/', mpesa_views.mpesa_callback, name='mpesa-callback'),
    path('bursar/bulk-invoice/', views.api_bulk_invoice, name='bulk-invoice'),
    path('bursar/petty-cash/', views.api_petty_cash, name='petty-cash'),
    path('portal/me/fee-structure/', portal_views.PortalFeeStructureView.as_view(), name='portal-fee-structure'),
]