import streamlit as st
import pandas as pd
from pathlib import Path
import plotly.express as px
import sqlite3
import os

# -----------------------------
# Настройки
# -----------------------------
DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
DB_FILE = DATA_DIR / "bets.db"

COLUMNS = ["id", "date", "bookmaker", "category", "odds", "stake", "result", "comment"]

BOOKMAKER_OPTIONS = ["Fonbet", "Winline", "Betboom", "Другое"]
CATEGORY_OPTIONS = ["Dota 2", "Футбол Стата", "Другое"]
RESULT_OPTIONS = ["win", "lose", "void"]

st.set_page_config(
    page_title="Bet Tracker",
    page_icon="📊",
    layout="wide"
)

st.title("Bet Tracker")
st.caption("Локальное приложение для учёта ставок и анализа статистики")

# CSS для уменьшения отступов и выравнивания
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1rem;
    }

    div[data-testid="column"] h4 {
        margin-top: 0rem;
        margin-bottom: 0.4rem;
    }

    .stDataFrame {
        margin-top: 0rem;
    }
    </style>
    """,
    unsafe_allow_html=True
)

# -----------------------------
# SQLite helpers
# -----------------------------
def get_connection():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    DATA_DIR.mkdir(exist_ok=True)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS bets (
            id INTEGER PRIMARY KEY,
            date TEXT NOT NULL,
            bookmaker TEXT NOT NULL,
            category TEXT NOT NULL,
            odds REAL NOT NULL,
            stake REAL NOT NULL,
            result TEXT NOT NULL,
            comment TEXT
        )
    """)
    conn.commit()
    conn.close()

def normalize_columns(df):
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = None
    return df[COLUMNS]

def load_data():
    init_db()
    conn = get_connection()
    try:
        df = pd.read_sql_query("SELECT id, date, bookmaker, category, odds, stake, result, comment FROM bets", conn)
    finally:
        conn.close()

    if df.empty:
        return pd.DataFrame(columns=COLUMNS)

    df = normalize_columns(df)
    df["id"] = pd.to_numeric(df["id"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["odds"] = pd.to_numeric(df["odds"], errors="coerce")
    df["stake"] = pd.to_numeric(df["stake"], errors="coerce")
    df["result"] = df["result"].astype(str).str.lower().str.strip()
    df["bookmaker"] = df["bookmaker"].astype(str).str.strip()
    df["category"] = df["category"].astype(str).str.strip()
    df["comment"] = df["comment"].astype(str)

    df = df.sort_values(["date", "id"], kind="mergesort").reset_index(drop=True)
    return df

def calc_pnl(row):
    if row["result"] == "win":
        return row["stake"] * (row["odds"] - 1)
    elif row["result"] == "lose":
        return -row["stake"]
    elif row["result"] == "void":
        return 0
    return 0

def enrich_df(df):
    if df.empty:
        return df
    df = df.copy()
    df = df.sort_values(["date", "id"], kind="mergesort").reset_index(drop=True)
    df["pnl"] = df.apply(calc_pnl, axis=1)
    df["cum_pnl"] = df["pnl"].cumsum()
    df["month"] = df["date"].dt.to_period("M").astype(str)
    df["day"] = df["date"].dt.date
    return df

def next_id(df):
    if df.empty or "id" not in df.columns:
        return 1
    valid_ids = pd.to_numeric(df["id"], errors="coerce").dropna()
    return int(valid_ids.max()) + 1 if len(valid_ids) else 1

def save_data(df):
    init_db()
    df_to_save = df.copy()
    df_to_save = normalize_columns(df_to_save)

    df_to_save["id"] = pd.to_numeric(df_to_save["id"], errors="coerce").astype("Int64")
    df_to_save["date"] = pd.to_datetime(df_to_save["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    df_to_save["odds"] = pd.to_numeric(df_to_save["odds"], errors="coerce")
    df_to_save["stake"] = pd.to_numeric(df_to_save["stake"], errors="coerce")

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM bets")
        conn.commit()

        rows = []
        for _, row in df_to_save.iterrows():
            if pd.isna(row["id"]) or pd.isna(row["date"]):
                continue
            rows.append((
                int(row["id"]),
                row["date"],
                row["bookmaker"],
                row["category"],
                float(row["odds"]),
                float(row["stake"]),
                row["result"],
                row["comment"] if pd.notna(row["comment"]) else ""
            ))

        cur.executemany("""
            INSERT INTO bets (id, date, bookmaker, category, odds, stake, result, comment)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)
        conn.commit()
    finally:
        conn.close()

# -----------------------------
# Инициализация данных
# -----------------------------
df = load_data()
df = enrich_df(df)

# -----------------------------
# Сайдбар: добавление ставки
# -----------------------------
st.sidebar.header("Добавить ставку вручную")

with st.sidebar.form("add_bet_form", clear_on_submit=True):
    date = st.date_input("Дата")
    bookmaker = st.selectbox("Букмекер", BOOKMAKER_OPTIONS, key="bookmaker_add")
    category = st.selectbox("Категория", CATEGORY_OPTIONS, key="category_add")
    odds = st.number_input("Коэффициент", min_value=1.0, value=1.85, step=0.01)
    stake = st.number_input("Ставка", min_value=0.0, value=10000.0, step=1000.0)
    result = st.selectbox("Результат", RESULT_OPTIONS)
    comment = st.text_input("Комментарий", value="")

    submitted = st.form_submit_button("Добавить")

    if submitted:
        new_row = pd.DataFrame([{
            "id": next_id(df),
            "date": pd.to_datetime(date),
            "bookmaker": bookmaker,
            "category": category,
            "odds": odds,
            "stake": stake,
            "result": result,
            "comment": comment
        }])

        df_new = pd.concat([df[COLUMNS], new_row], ignore_index=True)
        df_new = df_new.sort_values(["date", "id"], kind="mergesort").reset_index(drop=True)
        save_data(df_new)
        st.success("Ставка добавлена. Обнови страницу.")
        st.stop()

# -----------------------------
# Импорт файла
# -----------------------------
st.sidebar.header("Импорт ставок")
uploaded_file = st.sidebar.file_uploader("Загрузить CSV или Excel", type=["csv", "xlsx"])

if uploaded_file is not None:
    if uploaded_file.name.endswith(".csv"):
        import_df = pd.read_csv(uploaded_file)
    else:
        import_df = pd.read_excel(uploaded_file)

    import_df = normalize_columns(import_df)

    if import_df["id"].isna().all():
        import_df["id"] = range(next_id(df), next_id(df) + len(import_df))

    import_df["id"] = pd.to_numeric(import_df["id"], errors="coerce")
    import_df["date"] = pd.to_datetime(import_df["date"], errors="coerce")
    import_df["odds"] = pd.to_numeric(import_df["odds"], errors="coerce")
    import_df["stake"] = pd.to_numeric(import_df["stake"], errors="coerce")

    if st.sidebar.button("Сохранить импортированные данные"):
        if len(df) > 0:
            combined = pd.concat([df[COLUMNS], import_df], ignore_index=True)
        else:
            combined = import_df
        combined = combined.sort_values(["date", "id"], kind="mergesort").reset_index(drop=True)
        save_data(combined)
        st.sidebar.success("Данные импортированы. Обнови страницу.")
        st.stop()

# -----------------------------
# Фильтры
# -----------------------------
st.subheader("Фильтры")

if df.empty:
    st.info("Пока нет данных. Добавь ставку вручную или импортируй CSV/XLSX.")
    st.stop()

min_date = df["date"].min().date()
max_date = df["date"].max().date()

col1, col2, col3 = st.columns(3)

with col1:
    date_range = st.date_input("Период", value=(min_date, max_date), min_value=min_date, max_value=max_date)

with col2:
    bookmakers = ["Все"] + BOOKMAKER_OPTIONS
    selected_bookmaker = st.selectbox("Букмекер", bookmakers)

with col3:
    categories = ["Все"] + CATEGORY_OPTIONS
    selected_category = st.selectbox("Категория", categories)

filtered = df.copy()

if isinstance(date_range, tuple) and len(date_range) == 2:
    start_date, end_date = date_range
    filtered = filtered[(filtered["date"].dt.date >= start_date) & (filtered["date"].dt.date <= end_date)]

if selected_bookmaker != "Все":
    filtered = filtered[filtered["bookmaker"] == selected_bookmaker]

if selected_category != "Все":
    filtered = filtered[filtered["category"] == selected_category]

filtered = enrich_df(filtered)

# -----------------------------
# Метрики
# -----------------------------
total_bets = len(filtered)
wins = (filtered["result"] == "win").sum()
losses = (filtered["result"] == "lose").sum()
voids = (filtered["result"] == "void").sum()
total_stake = filtered["stake"].sum()
total_profit = filtered["pnl"].sum()
roi = (total_profit / total_stake * 100) if total_stake else 0
win_rate = (wins / (wins + losses) * 100) if (wins + losses) else 0

m1, m2, m3, m4, m5, m6 = st.columns(6)
m1.metric("Ставок", f"{total_bets}")
m2.metric("Побед", f"{wins}")
m3.metric("Проигрышей", f"{losses}")
m4.metric("Возвратов", f"{voids}")
m5.metric("Прибыль", f"{total_profit:.0f}")
m6.metric("ROI", f"{roi:.2f}%")

st.metric("Win rate", f"{win_rate:.2f}%")

# -----------------------------
# Динамика прибыли за игровой день
# -----------------------------
st.subheader("Динамика прибыли за игровой день")

day_dates = sorted(filtered["date"].dt.date.unique(), reverse=True)

if not day_dates:
    st.info("Нет данных для выбранных фильтров.")
else:
    selected_day = st.selectbox("Выбери дату", day_dates)

    day_df = filtered[filtered["date"].dt.date == selected_day].copy()
    day_df = day_df.sort_values(["date", "id"], kind="mergesort").reset_index(drop=True)
    day_df["cum_pnl"] = day_df["pnl"].cumsum()

    day_df_display = day_df[["pnl", "category", "bookmaker"]].copy()
    day_df_display = day_df_display.rename(columns={
        "pnl": "Прибыль",
        "category": "Категория",
        "bookmaker": "Букмекер"
    })

    def color_pnl(val):
        if pd.isna(val):
            return ""
        if val > 0:
            return "background-color: #d9f2d9"
        elif val < 0:
            return "background-color: #f8d7da"
        return ""

    styled_day_df = (
        day_df_display
        .style
        .map(color_pnl, subset=["Прибыль"])
        .format({"Прибыль": "{:.0f}"})
    )

    col_table, col_chart = st.columns([2, 3])

    with col_table:
        st.markdown("#### Таблица")
        st.dataframe(styled_day_df, use_container_width=True)

    with col_chart:
        st.markdown("#### График")
        fig_day = px.line(
            day_df,
            x="id",
            y="cum_pnl",
            markers=True,
            title=""
        )
        fig_day.update_layout(
            template="plotly_white",
            xaxis_title="Порядковый номер ставки",
            yaxis_title="Накопительная прибыль",
            margin=dict(t=20, l=20, r=20, b=20),
            height=470
        )
        st.plotly_chart(fig_day, use_container_width=True)

# -----------------------------
# Накопительная прибыль по ставкам
# -----------------------------
st.subheader("Накопительная прибыль по ставкам")

filtered_by_id = filtered.sort_values("id", kind="mergesort").reset_index(drop=True)
filtered_by_id["cum_pnl_by_id"] = filtered_by_id["pnl"].cumsum()

fig_cum_by_id = px.line(
    filtered_by_id,
    x="id",
    y="cum_pnl_by_id",
    markers=True,
    title="Накопительная прибыль по ставкам (с учётом фильтров)"
)
fig_cum_by_id.update_layout(
    template="plotly_white",
    xaxis_title="ID ставки",
    yaxis_title="Накопительная прибыль"
)
st.plotly_chart(fig_cum_by_id, use_container_width=True)

# -----------------------------
# Аналитика
# -----------------------------
st.subheader("Аналитика")

left, right = st.columns(2)

with left:
    monthly = filtered.groupby("month", as_index=False)["pnl"].sum()
    fig2 = px.bar(monthly, x="month", y="pnl", title="Прибыль по месяцам")
    fig2.update_layout(template="plotly_white", xaxis_title="Месяц", yaxis_title="Прибыль")
    st.plotly_chart(fig2, use_container_width=True)

with right:
    by_category = filtered.groupby("category", as_index=False)["pnl"].sum().sort_values("pnl", ascending=False)
    fig3 = px.bar(by_category, x="category", y="pnl", title="Прибыль по категориям")
    fig3.update_layout(template="plotly_white", xaxis_title="Категория", yaxis_title="Прибыль")
    st.plotly_chart(fig3, use_container_width=True)

left2, right2 = st.columns(2)

with left2:
    result_counts = filtered["result"].value_counts().reset_index()
    result_counts.columns = ["result", "count"]
    fig4 = px.pie(result_counts, names="result", values="count", title="Распределение результатов")
    st.plotly_chart(fig4, use_container_width=True)

with right2:
    fig1 = px.line(
        filtered.sort_values(["date", "id"], kind="mergesort"),
        x="date",
        y="cum_pnl",
        title="Динамика накопительной прибыли",
        markers=True
    )
    fig1.update_layout(template="plotly_white", xaxis_title="Дата", yaxis_title="Прибыль")
    st.plotly_chart(fig1, use_container_width=True)

# -----------------------------
# Таблица ставок
# -----------------------------
st.subheader("Ставки")

table_df = filtered[["id", "date", "bookmaker", "category", "odds", "stake", "result", "pnl", "cum_pnl", "comment"]].copy()

st.dataframe(
    table_df.style.format({
        "odds": "{:.2f}",
        "stake": "{:.0f}",
        "pnl": "{:.0f}",
        "cum_pnl": "{:.0f}"
    }),
    use_container_width=True
)

# -----------------------------
# Экспорт
# -----------------------------
st.subheader("Экспорт")

col_exp1, col_exp2 = st.columns(2)

with col_exp1:
    csv_bytes = filtered.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Скачать CSV",
        data=csv_bytes,
        file_name="filtered_bets.csv",
        mime="text/csv"
    )

with col_exp2:
    output_xlsx = "filtered_bets.xlsx"
    with pd.ExcelWriter(output_xlsx, engine="openpyxl") as writer:
        filtered.to_excel(writer, index=False)
    with open(output_xlsx, "rb") as f:
        st.download_button(
            "Скачать Excel",
            data=f,
            file_name="filtered_bets.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )