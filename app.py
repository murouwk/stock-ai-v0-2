import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Stock AI v0.4 – Signal-Helfer (DE)", layout="wide")
st.title("Stock AI v0.4 – Signal- & Risiko-Helfer")
st.caption("Für steuereinfache Broker (Trade Republic, Scalable, Smartbroker+). Keine Anlageberatung.")

# --- Sidebar: Einstellungen ---
st.sidebar.header("1. Dein Broker & Depot")
broker = st.sidebar.selectbox(
    "Broker (für Gebühren)",
    [
        "Trade Republic (1,00 €)",
        "Scalable Capital (0,99 €)",
        "Smartbroker+ (0,00 € / 4,00 €)",
        "Sonstiger / Eigener Wert",
    ],
)
default_fee = {
    "Trade Republic (1,00 €)": 2.0,
    "Scalable Capital (0,99 €)": 1.98,
    "Smartbroker+ (0,00 € / 4,00 €)": 0.0,
}.get(broker, 5.0)
fee_euro = st.sidebar.number_input(
    "Geschätzte Kosten Kauf+Verkauf (€)", min_value=0.0, value=default_fee, step=0.5
)

depot_euro = st.sidebar.number_input("Depotgröße (€)", min_value=500.0, value=10000.0, step=500.0)
risk_pct = st.sidebar.slider("Max. Verlust pro Trade (%)", 0.25, 3.0, 1.0, step=0.25)
stop_pct = st.sidebar.slider("Stop-Loss-Abstand (%)", 2.0, 15.0, 5.0, step=0.5)

st.sidebar.header("2. Filter & Watchlist")
min_conf = st.sidebar.slider("Mindest-Konfidenz für Signal (%)", 50, 90, 65, step=5)
watchlist_input = st.sidebar.text_area(
    "Aktien-Watchlist (Xetra-Kürzel, mit Komma)",
    value="SAP.DE, SIE.DE, ALV.DE, BMW.DE, DTE.DE",
)
period = st.sidebar.selectbox("Datenzeitraum", ["6mo", "1y", "2y"], index=1)


@st.cache_data(ttl=900)
def analyze_stock(symbol: str, period_str: str):
    df = yf.download(symbol, period=period_str, interval="1d", auto_adjust=True, progress=False)
    if df is None or df.empty:
        return None, None, "Keine Daten"
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna(subset=["Close"]).copy()
    if len(df) < 60 or (df["Close"] <= 0).any():
        return None, None, "Zu wenig / ungültige Daten"

    close = df["Close"]
    sma_20 = close.rolling(20).mean()
    sma_50 = close.rolling(50).mean()
    ret_10 = close.pct_change(10)
    vol_20 = close.pct_change().rolling(20).std() * np.sqrt(252)

    trend_score = np.where(close > sma_20, 1, -1) + np.where(sma_20 > sma_50, 1, -1)
    mom_score = np.clip(ret_10 * 10, -1.5, 1.5)
    raw_score = trend_score + mom_score

    vol_penalty = np.clip((vol_20.iloc[-1] - 0.25) * 40, 0, 20) if pd.notna(vol_20.iloc[-1]) else 10
    confidence = float(np.clip(55 + abs(raw_score.iloc[-1]) * 12 - vol_penalty, 50, 95))
    last_price = float(close.iloc[-1])

    if confidence < min_conf:
        signal = "KEIN TRADE"
    elif raw_score.iloc[-1] > 0.8:
        signal = "KAUFEN"
    elif raw_score.iloc[-1] < -0.8:
        signal = "MEIDEN / VERKAUFEN"
    else:
        signal = "NEUTRAL"

    info = {
        "Ticker": symbol,
        "Kurs (€)": round(last_price, 2),
        "Signal": signal,
        "Konfidenz (%)": round(confidence, 1),
        "SMA20": sma_20,
        "SMA50": sma_50,
    }
    return df, info, None


# --- Watchlist auswerten ---
symbols = [s.strip().upper() for s in watchlist_input.split(",") if s.strip()]
results = []
data_map = {}

for sym in symbols:
    df_s, info_s, err_s = analyze_stock(sym, period)
    if err_s:
        results.append({"Ticker": sym, "Kurs (€)": None, "Signal": f"Fehler: {err_s}", "Konfidenz (%)": None})
    else:
        results.append({k: info_s[k] for k in ["Ticker", "Kurs (€)", "Signal", "Konfidenz (%)"]})
        data_map[sym] = (df_s, info_s)

st.subheader("1. Watchlist-Übersicht")
st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)

# --- Detail-Ansicht & Order-Karte ---
valid_symbols = list(data_map.keys())
if not valid_symbols:
    st.error("Keine gültigen Aktiendaten geladen. Prüfe deine Ticker in der Sidebar.")
    st.stop()

st.subheader("2. Detail-Check & Order-Karte für deine Broker-App")
selected = st.selectbox("Aktie auswählen", valid_symbols)
df_sel, info_sel = data_map[selected]
last_price = info_sel["Kurs (€)"]

max_loss_euro = depot_euro * (risk_pct / 100.0)
risk_per_share = last_price * (stop_pct / 100.0)
shares = int(max(0, (max_loss_euro - fee_euro) // risk_per_share)) if risk_per_share > 0 else 0
pos_value = shares * last_price
max_pos_cap = depot_euro * 0.35

if pos_value > max_pos_cap and last_price > 0:
    shares = int(max_pos_cap // last_price)
    pos_value = shares * last_price

stop_price = last_price * (1 - stop_pct / 100.0)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Signal", info_sel["Signal"])
c2.metric("Konfidenz", f"{info_sel['Konfidenz (%)']:.1f} %")
c3.metric("Stückzahl (Empfehlung)", f"{shares} Stk.", delta=f"ca. {pos_value:.0f} €")
c4.metric("Stop-Loss setzen bei", f"{stop_price:.2f} €", delta=f"-{stop_pct:.1f} %")

if info_sel["Signal"] == "KAUFEN":
    st.success(
        f"**Order-Check für {broker.split(' (')[0]}:** "
        f"Kauf von **{shares}x {selected}** (ca. {pos_value:.0f} €). "
        f"Danach direkt eine Stop-Loss-Order bei **{stop_price:.2f} €** setzen. "
        f"Maximaler Verlust inkl. Gebühren: ~{max_loss_euro:.2f} €."
    )
else:
    st.warning(
        f"**Aktuell kein Kaufsignal ({info_sel['Signal']}).** "
        "Führe in deiner Broker-App jetzt keinen Kauf aus."
    )

chart_df = pd.DataFrame({
    "Kurs (€)": df_sel["Close"],
    "Trend 20T": info_sel["SMA20"],
    "Trend 50T": info_sel["SMA50"],
})
st.line_chart(chart_df.tail(180))