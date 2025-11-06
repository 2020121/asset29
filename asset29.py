import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
from io import BytesIO

st.set_page_config(page_title="Investment Asset Class Analyzer", layout="wide")

st.title("Investment Asset Class Analyzer")
st.markdown("A Streamlit app that generates an asset-allocation plan based on risk tolerance and investment horizon. Code is suitable for GitHub + Streamlit Cloud deployment.")

# --- Sidebar inputs ---
st.sidebar.header("Investor inputs")
age = st.sidebar.number_input("Current age", min_value=18, max_value=100, value=30)
retirement_age = st.sidebar.number_input("Retirement age / target age", min_value=age+1, max_value=100, value=60)
horizon_years = retirement_age - age

investable_amount = st.sidebar.number_input("Total investable amount (₹)", min_value=0.0, value=100000.0, step=1000.0, format="%.2f")
monthly_contrib = st.sidebar.number_input("Monthly contribution (₹)", min_value=0.0, value=0.0, step=500.0, format="%.2f")

risk = st.sidebar.selectbox("Risk tolerance", ["Conservative", "Moderate", "Aggressive"])

preferred = st.sidebar.multiselect("Preferred asset types (optional)", ["Equity", "Debt", "Gold", "Real Estate", "Cash/Short-term"], default=["Equity", "Debt"])

constraints = st.sidebar.text_area("Constraints / preferences (liquidity, low fees, tax efficiency)")

st.sidebar.markdown("---")
file = st.sidebar.file_uploader("Upload Excel/CSV with columns: asset,risk,reward,time,percentage (optional)", type=["csv", "xlsx"])

# --- Helper allocation logic ---
BASE_ALLOC = {
    "Conservative": {"Equity": 0.30, "Debt": 0.55, "Gold": 0.05, "Real Estate": 0.05, "Cash/Short-term": 0.05},
    "Moderate":     {"Equity": 0.55, "Debt": 0.30, "Gold": 0.05, "Real Estate": 0.05, "Cash/Short-term": 0.05},
    "Aggressive":   {"Equity": 0.80, "Debt": 0.10, "Gold": 0.05, "Real Estate": 0.03, "Cash/Short-term": 0.02}
}

EXPECTED_RETURNS = {"Equity": 0.10, "Debt": 0.06, "Gold": 0.05, "Real Estate": 0.08, "Cash/Short-term": 0.035}

# Adjust allocation slightly by horizon

def adjust_by_horizon(allocation, years):
    a = allocation.copy()
    # If horizon < 5 yrs, move 10% from equity -> debt/cash
    if years < 5:
        shift = min(a.get("Equity",0), 0.10)
        a["Equity"] -= shift
        a["Debt"] += shift * 0.6
        a["Cash/Short-term"] += shift * 0.4
    # If horizon > 20 yrs, move 5% from debt -> equity
    if years >= 20:
        shift = min(a.get("Debt",0), 0.05)
        a["Debt"] -= shift
        a["Equity"] += shift
    # Normalize
    total = sum(a.values())
    for k in a:
        a[k] = a[k] / total
    return a

# Respect user preferred asset types (boost or zero-out)
def respect_preferences(allocation, preferred_list):
    a = allocation.copy()
    if preferred_list:
        # boost preferred by small factor and reduce others proportionally
        boost_targets = set(preferred_list)
        boost_factor = 1.12
        for k in a:
            if k in boost_targets:
                a[k] *= boost_factor
        # normalize
        total = sum(a.values())
        for k in a:
            a[k] = a[k] / total
    return a

# Apply base
alloc = BASE_ALLOC[risk]
alloc = adjust_by_horizon(alloc, horizon_years)
alloc = respect_preferences(alloc, preferred)

# If file uploaded, attempt to incorporate simple user percentages
if file is not None:
    try:
        if file.name.endswith('.csv'):
            df_upload = pd.read_csv(file)
        else:
            df_upload = pd.read_excel(file)
        st.sidebar.success('File read successfully')
        # If the file contains 'percentage' column, prefer those weights (normalize)
        if 'percentage' in df_upload.columns:
            user_weights = df_upload.groupby('asset')['percentage'].sum().to_dict()
            # convert percentages to fractions if provided as whole numbers
            s = sum(user_weights.values())
            if s > 0:
                user_alloc = {k: v / s for k, v in user_weights.items()}
                # merge with existing allocation keys
                # keep only supported asset classes
                supported = set(alloc.keys())
                merged = {k: user_alloc.get(k, 0.0) for k in supported}
                # if user provided only subset, mix 70% user + 30% system
                final = {k: 0.7 * merged.get(k, 0) + 0.3 * alloc.get(k, 0) for k in alloc}
                alloc = final
    except Exception as e:
        st.sidebar.error(f"Failed to read uploaded file: {e}")

# Build result table
assets = list(alloc.keys())
weights = [alloc[a] for a in assets]
amounts = [w * investable_amount for w in weights]
expected_return = [EXPECTED_RETURNS[a] for a in assets]

results = pd.DataFrame({
    'Asset': assets,
    'Weight (%)': [round(w*100,2) for w in weights],
    'Allocated amount (₹)': [round(x,2) for x in amounts],
    'Expected annual return (%)': [round(r*100,2) for r in expected_return]
})

# Display main
col1, col2 = st.columns((2,1))
with col1:
    st.header("Recommended allocation")
    st.dataframe(results.style.format({ 'Allocated amount (₹)': '₹{:,.2f}' }))
    st.markdown("**Portfolio rationale:**")
    st.write(f"Risk profile: **{risk}** — investment horizon: **{horizon_years} years**.")
    st.write("Allocation adjusts equity share down for short horizons and up for long horizons. Preferences were applied to boost selected asset types.")

    # Show pie chart
    fig = px.pie(results, names='Asset', values='Weight (%)', title='Allocation by Asset (%)', hole=0.35)
    st.plotly_chart(fig, use_container_width=True)

with col2:
    st.header("Portfolio snapshot")
    total_expected_return = sum(np.array(weights) * np.array([EXPECTED_RETURNS[a] for a in assets]))
    st.metric("Weighted expected annual return (%)", f"{total_expected_return*100:.2f}%")
    st.write("---")
    st.subheader("Inputs summary")
    st.write({
        'Age': age,
        'Target age': retirement_age,
        'Horizon (yrs)': horizon_years,
        'Investable amount (₹)': f'₹{investable_amount:,.2f}',
        'Monthly contribution (₹)': f'₹{monthly_contrib:,.2f}',
        'Risk tolerance': risk,
        'Preferences': preferred,
        'Constraints': constraints
    })

# Simple projection table (lump sum + monthly contributions)
def project_value(lump, monthly, years, annual_return):
    r = annual_return
    # monthly compounding approximation
    if monthly > 0:
        fv_monthly = monthly * (((1 + r/12)**(years*12) - 1) / (r/12))
    else:
        fv_monthly = 0
    fv_lump = lump * (1 + r)**years
    return fv_lump + fv_monthly

if st.button("Show 1/3/5/10 year projection for portfolio"):
    years_list = [1, 3, 5, 10]
    proj_rows = []
    for y in years_list:
        # compute portfolio level return
        port_r = sum([alloc[a] * EXPECTED_RETURNS[a] for a in assets])
        fv = project_value(investable_amount, monthly_contrib, y, port_r)
        proj_rows.append({'Years': y, 'Projected portfolio value (₹)': round(fv,2), 'Assumed annual return (%)': round(port_r*100,2)})
    df_proj = pd.DataFrame(proj_rows)
    st.table(df_proj)

# Download allocation as CSV
csv_buf = BytesIO()
results.to_csv(csv_buf, index=False)
csv_buf.seek(0)
st.download_button("Download allocation CSV", data=csv_buf, file_name="allocation.csv", mime='text/csv')

st.markdown("---")
st.caption("This tool gives illustrative allocations and projections. It does not constitute financial advice. Consider consulting a licensed financial advisor for personalised planning.")
