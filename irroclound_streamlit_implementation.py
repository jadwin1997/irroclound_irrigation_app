# streamlit_irrigation_app.py
import streamlit as st
import requests
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
from datetime import datetime, timedelta

# --- API credentials ---
USERNAME = st.secrets["api"]["username"]
PASSWORD_API = st.secrets["api"]["password"]
BASE_URL = st.secrets["api"]["base_url"]

# --- Helper: compute rolling slope in 24h window ---
def compute_rolling_slope(df, avg_col, window_hours=24):
    slopes = []
    for i in range(len(df)):
        end_time = df.loc[i, "Date"]
        start_time = end_time - pd.Timedelta(hours=window_hours)
        window_df = df[(df["Date"] >= start_time) & (df["Date"] <= end_time)]
        if len(window_df) < 2:
            slopes.append(np.nan)
            continue
        x1, y1 = window_df["Date"].iloc[0], window_df[avg_col].iloc[0]
        x2, y2 = window_df["Date"].iloc[-1], window_df[avg_col].iloc[-1]
        delta_hours = (x2 - x1).total_seconds() / 3600
        slopes.append((y2 - y1) / delta_hours if delta_hours else np.nan)
    return slopes


# --- Authenticate ---
@st.cache_data(show_spinner=False)
def get_token():
    auth_response = requests.post(
        f"{BASE_URL}-token-auth/",
        json={"username": USERNAME, "password": PASSWORD_API}
    )
    if auth_response.status_code != 200:
        st.error(f"Authentication failed: {auth_response.text}")
        return None
    return auth_response.json().get("token")


# --- Fetch devices ---
@st.cache_data(show_spinner=False)
def get_devices(token):
    headers = {"Authorization": f"Token {token}"}
    response = requests.get(f"{BASE_URL}/devices/", headers=headers)
    if response.status_code != 200:
        st.error(f"Failed to get device info: {response.text}")
        return []
    return response.json()


# --- Fetch sensor data ---
def get_device_data(token, device_id, start_date, end_date):
    headers = {"Authorization": f"Token {token}"}
    url = f"{BASE_URL}/data/{device_id}/10000/?start={start_date}&end={end_date}"
    response = requests.get(url, headers=headers)
    if response.status_code != 200:
        st.error(f"Failed to get sensor data: {response.text}")
        return None
    return response.json()


# --- Main Streamlit UI ---
st.title("🌱 Irrigation Data Dashboard")

token = get_token()
if not token:
    st.stop()

devices = get_devices(token)
device_options = {d['setting']: d['id'] for d in devices}

device_name = st.selectbox("Select Device", list(device_options.keys()))
device_id = device_options[device_name]

# Date range selection
today = datetime.today().date()
default_start = today - timedelta(days=7)
start_date, end_date = st.slider(
    "Select Date Range",
    min_value=today - timedelta(days=60),
    max_value=today,
    value=(default_start, today)
)

if st.button("Fetch Data"):
    raw_data = get_device_data(token, device_id, start_date, end_date)
    if not raw_data:
        st.warning("No data found for selected range.")
        st.stop()

    # Process into DataFrame
    dates = pd.to_datetime([d["datetime"] for d in raw_data])
    s1 = [d['s1'] for d in raw_data]
    s2 = [d['s2'] for d in raw_data]
    s3 = [d['s3'] for d in raw_data]
    s4 = [d['s4'] for d in raw_data]

    avg12 = [0.5*a + 0.5*b for a, b in zip(s1, s2)]
    avg13 = [0.25*a + 0.25*b + 0.5*c for a, b, c in zip(s1, s2, s3)]
    avg14 = [0.166*a + 0.166*b + 0.33*c + 0.33*d for a, b, c, d in zip(s1, s2, s3, s4)]

    df = pd.DataFrame({
        "Date": dates,
        "S1": s1,
        "S2": s2,
        "S3": s3,
        "S4": s4,
        "Avg_S1_S2": avg12,
        "Avg_S1_S3": avg13,
        "Avg_S1_S4": avg14
    }).sort_values(by="Date").reset_index(drop=True)

    # Compute slopes
    df["Slope_Avg_S1_S2_24h"] = compute_rolling_slope(df, "Avg_S1_S2")
    df["Slope_Avg_S1_S3_24h"] = compute_rolling_slope(df, "Avg_S1_S3")
    df["Slope_Avg_S1_S4_24h"] = compute_rolling_slope(df, "Avg_S1_S4")

    # Show dataframe
    st.subheader("📊 Sensor Data")
    st.dataframe(df)

    # Plot
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.plot(df["Date"], df["S1"], label="S1")
    ax.plot(df["Date"], df["S2"], label="S2")
    ax.plot(df["Date"], df["S3"], label="S3")
    ax.plot(df["Date"], df["S4"], label="S4")
    ax.plot(df["Date"], df["Avg_S1_S2"], label="Avg S1-S2", marker="o")
    ax.plot(df["Date"], df["Avg_S1_S3"], label="Avg S1-S3", marker="o")
    ax.plot(df["Date"], df["Avg_S1_S4"], label="Avg S1-S4", marker="o")
    ax.set_title(f"{device_name} - Sensor Readings")
    ax.legend()
    st.pyplot(fig)

    # Download buttons
    st.download_button(
        "📥 Download CSV",
        data=df.to_csv(index=False),
        file_name=f"{device_name}_{start_date}_{end_date}.csv",
        mime="text/csv"
    )
