import streamlit as st
import sqlite3
import pandas as pd
import uuid

# ---------------------------
# UI CONFIG (BLOOMBERG STYLE)
# ---------------------------
st.set_page_config(layout="wide")

st.markdown("""
<style>
div.stButton > button {
    width: 100%;
    border-radius: 6px;
    height: 40px;
    font-weight: 600;
}
.block-container {
    padding-top: 1rem;
}
.card {
    padding: 15px;
    border-radius: 10px;
    background-color: #0e1117;
    border: 1px solid #2c2f36;
    margin-bottom: 10px;
}
</style>
""", unsafe_allow_html=True)

# ---------------------------
# DB SETUP
# ---------------------------
conn = sqlite3.connect("fx_app.db", check_same_thread=False)
c = conn.cursor()

# Quotes Table
c.execute('''
CREATE TABLE IF NOT EXISTS quotes (
    id TEXT,
    branch_id TEXT,
    ho_id TEXT,
    customer_name TEXT,
    amount REAL,
    buy_ccy TEXT,
    sell_ccy TEXT,
    funding_rate REAL,
    payer_ac TEXT,
    receiver_ac TEXT,
    remarks TEXT,
    status TEXT
)
''')

# Rates Table (WITH CURRENCY)
c.execute('''
CREATE TABLE IF NOT EXISTS rates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    buy_ccy TEXT,
    sell_ccy TEXT,
    buy_rate REAL,
    sell_rate REAL,
    buy_margin REAL,
    sell_margin REAL,
    all_in_buy REAL,
    all_in_sell REAL,
    mid_rate REAL
)
''')

# Deals Table
c.execute('''
CREATE TABLE IF NOT EXISTS deals (
    deal_id TEXT,
    parent_id TEXT,
    type TEXT,
    amount REAL,
    rate REAL,
    buy_ccy TEXT,
    sell_ccy TEXT
)
''')

conn.commit()

# ---------------------------
# HELPERS
# ---------------------------
def get_latest_rate(buy_ccy, sell_ccy):
    query = f"""
    SELECT * FROM rates
    WHERE buy_ccy = '{buy_ccy}' AND sell_ccy = '{sell_ccy}'
    ORDER BY id DESC LIMIT 1
    """
    return pd.read_sql(query, conn)

def create_deals(row):
    parent_id = str(uuid.uuid4())

    rate_df = get_latest_rate(row['buy_ccy'], row['sell_ccy'])
    if rate_df.empty:
        st.error("No rate found for currency pair!")
        return

    internal_rate = rate_df['mid_rate'].values[0]

    # Customer Deal
    c.execute('''
    INSERT INTO deals VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (str(uuid.uuid4()), parent_id, "CUSTOMER",
          row['amount'], row['funding_rate'],
          row['buy_ccy'], row['sell_ccy']))

    # Funding Deal
    c.execute('''
    INSERT INTO deals VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (str(uuid.uuid4()), parent_id, "FUNDING",
          row['amount'], internal_rate,
          row['sell_ccy'], row['buy_ccy']))

    # Parent
    c.execute('''
    INSERT INTO deals VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (parent_id, parent_id, "PARENT",
          row['amount'], 0,
          row['buy_ccy'], row['sell_ccy']))

    conn.commit()

# ---------------------------
# SIDEBAR
# ---------------------------
st.sidebar.title("FX Merchant App")
page = st.sidebar.radio("Navigation", [
    "Quote Entry",
    "Accept Entry",
    "Internal Rate",
    "Deals View"
])

currencies = ["USD","JPY","GBP","INR","VND","EUR","KRW","CNY"]
accounts = ["GL1001","GL1002","GL1003","GL1004","GL1005"]

# ---------------------------
# SCREEN 1: QUOTE ENTRY
# ---------------------------
if page == "Quote Entry":
    st.title("📄 Quote Entry")

    col1, col2, col3 = st.columns(3)
    branch_id = col1.text_input("Branch ID")
    ho_id = col2.text_input("HO ID")
    customer_name = col3.text_input("Customer Name")

    col4, col5, col6 = st.columns(3)
    amount = col4.number_input("Amount", min_value=0.0)
    buy_ccy = col5.selectbox("Buy Currency", currencies)
    sell_ccy = col6.selectbox("Sell Currency", currencies)

    col7, col8, col9 = st.columns(3)
    funding_rate = col7.number_input("Funding Rate")
    payer_ac = col8.selectbox("Payer A/C", accounts)
    receiver_ac = col9.selectbox("Receiver A/C", accounts)

    remarks = st.text_area("Remarks")

    if st.button("💾 Save Quote"):
        status = "Pending"
        if amount < 5000:
            status = "Accepted"

        c.execute('''
        INSERT INTO quotes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (str(uuid.uuid4()), branch_id, ho_id, customer_name,
              amount, buy_ccy, sell_ccy, funding_rate,
              payer_ac, receiver_ac, remarks, status))

        conn.commit()
        st.success(f"Quote Saved! Status: {status}")

# ---------------------------
# SCREEN 2: ACCEPT ENTRY
# ---------------------------
elif page == "Accept Entry":
    st.title("✅ Accept Entry")

    df = pd.read_sql("SELECT * FROM quotes", conn)
    pending_df = df[df["status"].isin(["Pending","Modified"])]

    if not pending_df.empty:
        for _, row in pending_df.iterrows():

            st.markdown('<div class="card">', unsafe_allow_html=True)

            colA, colB, colC, colD = st.columns(4)
            colA.metric("Amount", row['amount'])
            colB.metric("Pair", f"{row['buy_ccy']}/{row['sell_ccy']}")
            colC.metric("Customer", row['customer_name'])
            colD.metric("Status", row['status'])

            st.write(f"Branch: {row['branch_id']} | HO: {row['ho_id']}")
            st.write(f"Funding Rate: {row['funding_rate']}")

            col1, col2, col3 = st.columns(3)

            if col1.button("✅ Accept", key=row['id']):
                c.execute("UPDATE quotes SET status='Accepted' WHERE id=?",(row['id'],))
                conn.commit()
                create_deals(row)
                st.success("Accepted & Deals Created")

            if col2.button("✏️ Modify", key="m"+row['id']):
                c.execute("UPDATE quotes SET status='Modified' WHERE id=?",(row['id'],))
                conn.commit()
                st.warning("Sent back to Branch")

            if col3.button("❌ Reject", key="r"+row['id']):
                c.execute("UPDATE quotes SET status='Rejected' WHERE id=?",(row['id'],))
                conn.commit()
                st.error("Rejected")

            st.markdown('</div>', unsafe_allow_html=True)
    else:
        st.info("No Pending Quotes")

# ---------------------------
# SCREEN 3: INTERNAL RATE
# ---------------------------
elif page == "Internal Rate":
    st.title("📊 Internal Spot Rate")

    col0, col00 = st.columns(2)
    buy_ccy = col0.selectbox("Buy Currency", currencies, key="rate_buy")
    sell_ccy = col00.selectbox("Sell Currency", currencies, key="rate_sell")

    col1, col2, col3, col4 = st.columns(4)
    buy_rate = col1.number_input("Buy Rate")
    sell_rate = col2.number_input("Sell Rate")
    buy_margin = col3.number_input("Buy Margin")
    sell_margin = col4.number_input("Sell Margin")

    all_in_buy = buy_rate + buy_margin
    all_in_sell = sell_rate + sell_margin
    mid_rate = (all_in_buy + all_in_sell) / 2

    st.write(f"All-in Buy: {all_in_buy}")
    st.write(f"All-in Sell: {all_in_sell}")
    st.write(f"Mid Rate: {mid_rate}")

    if st.button("💾 Save Rate"):
        c.execute('''
        INSERT INTO rates (buy_ccy, sell_ccy, buy_rate, sell_rate,
                           buy_margin, sell_margin,
                           all_in_buy, all_in_sell, mid_rate)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (buy_ccy, sell_ccy, buy_rate, sell_rate,
              buy_margin, sell_margin,
              all_in_buy, all_in_sell, mid_rate))

        conn.commit()
        st.success("Rate Saved")

    st.subheader("Rate History")
    df = pd.read_sql("SELECT * FROM rates", conn)
    st.dataframe(df)

# ---------------------------
# SCREEN 4: DEALS VIEW
# ---------------------------
elif page == "Deals View":
    st.title("📈 Deals (Reciprocal Engine)")

    df = pd.read_sql("SELECT * FROM deals", conn)

    if not df.empty:
        for parent_id, group in df.groupby("parent_id"):
            st.markdown(f"### 🔗 Parent Deal: {parent_id}")

            col1, col2, col3 = st.columns(3)

            for i, (_, row) in enumerate(group.iterrows()):
                col = [col1, col2, col3][i % 3]

                col.metric(
                    label=row['type'],
                    value=f"{row['buy_ccy']}/{row['sell_ccy']}",
                    delta=f"Rate: {row['rate']}"
                )
    else:
        st.info("No Deals Yet")