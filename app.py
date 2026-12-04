import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(page_title="Háztartási GDP-hozzájárulás Kalkulátor", layout="wide")
st.title("🏠 Háztartási GDP-hozzájárulás és PPP Kalkulátor")
st.markdown("Add meg a háztartás tagjainak hivatását és havi bruttó bérét, és nézd meg, mekkora a család tényleges GDP-hozzájárulása!")

# Makrogazdasági alapadatok (Magyarország, 2026-2027-es referencia)
TOTAL_GDP_HUF = 95_000_000_000_000  # ~95 000 Mrd Ft
POPULATION = 9_580_000
GDP_PER_CAPITA_HUF = TOTAL_GDP_HUF / POPULATION
PPP_RATE = 185.0  # HUF / nemzetközi dollár (PPP)

# Hivatások / szektorok és a hozzájuk tartozó ágazati bérhányad (Labor Share)
# Minél alacsonyabb a bérhányad, annál nagyobb a tőke/profit multiplikátor a GDP-ben
SECTORS = {
    "Pedagógus / Oktatás (állami)": {"labor_share": 0.95, "type": "Állami szektor"},
    "Orvos / Egészségügyi dolgozó (állami)": {"labor_share": 0.95, "type": "Állami szektor"},
    "Rendvédelem / Honvédelem / Igazságszolgáltatás": {"labor_share": 0.98, "type": "Állami szektor"},
    "Közigazgatás / Köztisztviselő": {"labor_share": 0.98, "type": "Állami szektor"},
    "IT / Szoftverfejlesztés / Telekommunikáció": {"labor_share": 0.52, "type": "Versenyszféra"},
    "Feldolgozóipar / Mérnök / Autóipar": {"labor_share": 0.48, "type": "Versenyszféra"},
    "Pénzügy / Bank / Biztosítás": {"labor_share": 0.42, "type": "Versenyszféra"},
    "Kereskedelem / Szolgáltatások / Vendéglátás": {"labor_share": 0.62, "type": "Versenyszféra"},
    "Építőipar": {"labor_share": 0.55, "type": "Versenyszféra"},
    "Egyéni vállalkozó / Szabadúszó": {"labor_share": 0.70, "type": "Versenyszféra"},
    "Nyugdíjas / Tanuló / Eltartott (nincs aktív bér)": {"labor_share": 1.00, "type": "Nem aktív"},
}

# Oldalsáv: Háztartás összeállítása
st.sidebar.header("👨‍👩‍👧‍👦 Háztartás összetétele")
num_members = st.sidebar.number_input("Háztartás teljes létszáma (fő):", min_value=1, max_value=10, value=3)

members_data = []
for i in range(int(num_members)):
    st.sidebar.subheader(f"{i+1}. családtag")
    role = st.sidebar.selectbox(f"Hivatás / szektor ({i+1}. fő):", list(SECTORS.keys()), index=0 if i==0 else (4 if i==1 else 10), key=f"role_{i}")
    default_wage = 750_000 if i == 0 else (1_100_000 if i == 1 else 0)
    gross_monthly = st.sidebar.number_input(f"Havi bruttó bér (Ft) ({i+1}. fő):", min_value=0, max_value=20_000_000, value=default_wage, step=50_000, key=f"wage_{i}")
    
    annual_supergross = gross_monthly * 12 * 1.13  # +13% munkáltatói szocho
    labor_share = SECTORS[role]["labor_share"]
    gdp_contribution_huf = annual_supergross / labor_share if gross_monthly > 0 else 0
    
    members_data.append({
        "Családtag": f"{i+1}. fő",
        "Hivatás / Szektor": role,
        "Típus": SECTORS[role]["type"],
        "Havi bruttó bér (Ft)": gross_monthly,
        "Éves szuperbruttó bérköltség (Ft)": annual_supergross,
        "Ágazati bérhányad": f"{int(labor_share*100)}%",
        "Éves GDP-hozzájárulás (Ft)": gdp_contribution_huf,
        "Éves GDP-hozzájárulás (PPP $)": gdp_contribution_huf / PPP_RATE
    })

df_hh = pd.DataFrame(members_data)

# Fő mutatók kiszámítása
total_hh_gdp_huf = df_hh["Éves GDP-hozzájárulás (Ft)"].sum()
total_hh_gdp_ppp = df_hh["Éves GDP-hozzájárulás (PPP $)"].sum()
expected_hh_gdp_huf = GDP_PER_CAPITA_HUF * num_members
ratio_to_avg = (total_hh_gdp_huf / expected_hh_gdp_huf) * 100
share_of_national_gdp_ppm = (total_hh_gdp_huf / TOTAL_GDP_HUF) * 1_000_000  # milliomod rész (ppm)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Háztartás éves GDP-hozzájárulása", f"{total_hh_gdp_huf / 1_000_000:.2f} M Ft")
col2.metric("Háztartás GDP-hozzájárulása (PPP)", f"{total_hh_gdp_ppp:,.0f} Intl $")
col3.metric("Országos létszámarányos átlaghoz képest", f"{ratio_to_avg:.1f}%", delta=f"{ratio_to_avg - 100:.1f}% vs. átlag")
col4.metric("Részesedés a magyar GDP-ből", f"{share_of_national_gdp_ppm:.2f} ppm", help="Milliomod rész a teljes magyar GDP-ből")

st.divider()

# Vizualizáció és táblázat
left, right = st.columns([1.2, 1])

with left:
    st.subheader("📊 Családtagok GDP-hozzájárulása (M Ft / év)")
    df_chart = df_hh[df_hh["Éves GDP-hozzájárulás (Ft)"] > 0].copy()
    df_chart["GDP (M Ft)"] = df_chart["Éves GDP-hozzájárulás (Ft)"] / 1_000_000
    if not df_chart.empty:
        fig = px.bar(
            df_chart,
            x="Családtag",
            y="GDP (M Ft)",
            color="Hivatás / Szektor",
            text_auto=".2f",
            title="Egyéni GDP-hozzájárulás megoszlása a háztartáson belül"
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Adj meg legalább egy aktív keresőt a grafikon megjelenítéséhez!")

with right:
    st.subheader("⚖️ Összevetés az országos átlaggal")
    comp_df = pd.DataFrame({
        "Kategória": ["Saját háztartás (tényleges)", f"Országos átlag ({num_members} főre vetítve)"],
        "Éves GDP (M Ft)": [total_hh_gdp_huf / 1_000_000, expected_hh_gdp_huf / 1_000_000]
    })
    fig2 = px.bar(comp_df, x="Kategória", y="Éves GDP (M Ft)", color="Kategória", text_auto=".2f")
    st.plotly_chart(fig2, use_container_width=True)

st.subheader("📋 Részletes háztartási bontás")
st.dataframe(
    df_hh.style.format({
        "Havi bruttó bér (Ft)": "{:,.0f}",
        "Éves szuperbruttó bérköltség (Ft)": "{:,.0f}",
        "Éves GDP-hozzájárulás (Ft)": "{:,.0f}",
        "Éves GDP-hozzájárulás (PPP $)": "{:,.0f}"
    }),
    use_container_width=True
)
