from decimal import Decimal, ROUND_HALF_UP


CENT = Decimal('0.01')
ZERO = Decimal('0.00')
NSSF_RATE = Decimal('0.06')
NSSF_TIER_II_LIMIT = Decimal('72000.00')
SHIF_RATE = Decimal('0.0275')
SHIF_MINIMUM = Decimal('300.00')
HOUSING_LEVY_RATE = Decimal('0.015')
PERSONAL_RELIEF = Decimal('2400.00')
INSURANCE_RELIEF_RATE = Decimal('0.15')
INSURANCE_RELIEF_LIMIT = Decimal('5000.00')

PAYE_BANDS = (
    (Decimal('24000.00'), Decimal('0.10')),
    (Decimal('8333.00'), Decimal('0.25')),
    (Decimal('467667.00'), Decimal('0.30')),
    (Decimal('300000.00'), Decimal('0.325')),
    (None, Decimal('0.35')),
)
PENSION_DEDUCTION_LIMIT = Decimal('30000.00')
MORTGAGE_INTEREST_LIMIT = Decimal('30000.00')
POST_RETIREMENT_MEDICAL_LIMIT = Decimal('15000.00')


def _round_money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _calculate_income_tax(taxable_income):
    remaining = max(Decimal(taxable_income), ZERO)
    tax = ZERO
    for band_limit, rate in PAYE_BANDS:
        taxable_in_band = remaining if band_limit is None else min(remaining, band_limit)
        tax += taxable_in_band * rate
        remaining -= taxable_in_band
        if remaining <= ZERO:
            break
    return tax


def calculate_payroll(
    *,
    gross_salary,
    is_tax_resident=True,
    nssf_exempt=False,
    pension_contribution=ZERO,
    mortgage_interest=ZERO,
    post_retirement_medical=ZERO,
    insurance_premiums=ZERO,
    other_deductions=ZERO,
):
    gross = _round_money(gross_salary)
    pension = _round_money(pension_contribution)
    mortgage = _round_money(mortgage_interest)
    medical = _round_money(post_retirement_medical)
    premiums = _round_money(insurance_premiums)
    other = _round_money(other_deductions)

    nssf = ZERO if nssf_exempt else _round_money(min(gross, NSSF_TIER_II_LIMIT) * NSSF_RATE)
    shif = ZERO if gross <= ZERO else _round_money(max(gross * SHIF_RATE, SHIF_MINIMUM))
    housing_levy = _round_money(gross * HOUSING_LEVY_RATE)

    allowable_pension = min(nssf + pension, PENSION_DEDUCTION_LIMIT)
    taxable_income = max(
        gross
        - allowable_pension
        - shif
        - housing_levy
        - min(mortgage, MORTGAGE_INTEREST_LIMIT)
        - min(medical, POST_RETIREMENT_MEDICAL_LIMIT),
        ZERO,
    )
    personal_relief = PERSONAL_RELIEF if is_tax_resident else ZERO
    insurance_relief = min(
        premiums * INSURANCE_RELIEF_RATE,
        INSURANCE_RELIEF_LIMIT,
    )
    paye = _round_money(max(
        _calculate_income_tax(taxable_income) - personal_relief - insurance_relief,
        ZERO,
    ))
    deductions = paye + nssf + shif + housing_levy + pension + medical + other

    return {
        'paye': paye,
        'nssf': nssf,
        'shif': shif,
        'housing_levy': housing_levy,
        'net_salary': _round_money(gross - deductions),
    }
