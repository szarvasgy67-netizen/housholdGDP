import json
import requests
import streamlit as st
import streamlit as st

# --- EGYSZERŰ JELSZAVAS VÉDELEM ---
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    pwd = st.text_input("Add meg a belépési jelszót:", type="password")
    if pwd == st.secrets["APP_PASSWORD"]:
        st.session_state.authenticated = True
        st.rerun()
    st.stop()

import pandas as pd
import plotly.express as px

st.set_page_config(page_title="householdGDP – Háztartási GDP és Fiskális Kalkulátor", layout="wide")
st.info(
    "ℹ️ **Jogi és AI tájékoztató:** © 2026 Minden jog fenntartva. Ez az alkalmazás mesterséges intelligencia (AI) közreműködésével készült (EU AI Act). "
    "A megjelenő GDP, DALY és közgazdaságtani számítások kizárólag tájékoztató, kutatási és oktatási célokat szolgálnak, "
    "nem minősülnek hivatalos egészségügyi, adóügyi vagy pénzügyi tanácsadásnak."
)
st.title("🏠 householdGDP – Háztartási GDP-hozzájárulás és Költségvetési Hatás")
st.markdown("Modellezd egy háztartás tényleges GDP-hozzájárulását (forintban és PPP-alapon), hasonlítsd össze más családmodellekkel és európai országokkal, és nézd meg a költségvetési visszaáramlást!")


# Makrogazdasági alapadatok (Magyarország, 2026-2027-es referencia)
TOTAL_GDP_HUF = 95_000_000_000_000
POPULATION = 9_580_000
GDP_PER_CAPITA_HUF = TOTAL_GDP_HUF / POPULATION
PPP_RATE = 185.0  # HUF / nemzetközi dollár (PPP)

# Országok (Eurostat háztartásméret + bér-multiplikátor + fallback PPP GDP/fő)
COUNTRY_META = {
    "HUN": {"name": "Magyarország", "hh_size": 2.30, "wage_mult": 1.00, "fallback_gdp_pc": 48_200},
    "POL": {"name": "Lengyelország", "hh_size": 2.84, "wage_mult": 1.15, "fallback_gdp_pc": 52_800},
    "CZE": {"name": "Csehország", "hh_size": 2.32, "wage_mult": 1.25, "fallback_gdp_pc": 57_500},
    "SVN": {"name": "Szlovénia", "hh_size": 2.45, "wage_mult": 1.38, "fallback_gdp_pc": 58_100},
    "AUT": {"name": "Ausztria", "hh_size": 2.18, "wage_mult": 2.15, "fallback_gdp_pc": 74_500},
}

# Hivatások / szektorok és ágazati bérhányad (Labor Share)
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

@st.cache_data(ttl=86400)
def fetch_latest_ppp_gdp():
    codes = ";".join(COUNTRY_META.keys())
    url = f"https://worldbank.org{codes}/indicator/NY.GDP.PCAP.PP.CD?format=json&mrv=1"
    result = {}
    try:
        resp = requests.get(url, timeout=6).json()
        for item in resp[1]:
            iso = item["countryiso3code"]
            if item["value"] is not None:
                result[iso] = (float(item["value"]), item["date"])
    except Exception:
        pass
    return result

def calculate_household_metrics(hh_name, members_list, eff_szja=0.125, cons_share=0.85, avg_vat=0.20, extra_tax_pass=0.025):
    rows = []
    for idx, m in enumerate(members_list):
        role = m["role"]
        gross_m = m["gross_monthly"]
        sector_info = SECTORS.get(role, {"labor_share": 0.65, "type": "Versenyszféra"})
        
        annual_gross = gross_m * 12
        employer_szocho = annual_gross * 0.13
        annual_supergross = annual_gross + employer_szocho
        
        gdp_huf = annual_supergross / sector_info["labor_share"] if gross_m > 0 else 0
        
        employee_tb = annual_gross * 0.185
        employee_szja = annual_gross * eff_szja
        net_annual = annual_gross - employee_tb - employee_szja
        
        # Fogyasztási adók + áthárított ágazati különadók (kisker, tranzakciós illeték)
        spent_amount = net_annual * cons_share
        indirect_vat = spent_amount * avg_vat
        indirect_extra = spent_amount * extra_tax_pass
        total_tax_return = employer_szocho + employee_tb + employee_szja + indirect_vat + indirect_extra
        
        state_wage_cost = annual_supergross if sector_info["type"] == "Állami szektor" else 0
        net_fiscal_impact = total_tax_return - state_wage_cost
        
        rows.append({
            "Háztartás": hh_name,
            "Családtag": f"{idx+1}. fő",
            "Hivatás / Szektor": role,
            "Típus": sector_info["type"],
            "Havi bruttó (Ft)": gross_m,
            "Éves szuperbruttó (Ft)": annual_supergross,
            "Éves GDP-hozzájárulás (Ft)": gdp_huf,
            "Éves GDP (PPP $)": gdp_huf / PPP_RATE,
            "Éves nettó bér (Ft)": net_annual,
            "Közvetlen adó+járulék (Ft)": employer_szocho + employee_tb + employee_szja,
            "ÁFA és fogyasztási adó (Ft)": indirect_vat,
            "Áthárított különadók (Ft)": indirect_extra,
            "Összes adó-visszaáramlás (Ft)": total_tax_return,
            "Nettó államháztartási egyenleg (Ft)": net_fiscal_impact
        })
    return pd.DataFrame(rows)

if "saved_households" not in st.session_state:
    st.session_state.saved_households = {
        "Minta 1: Közszféra (Orvos + Pedagógus + 1 gyerek)": [
            {"role": "Orvos / Egészségügyi dolgozó (állami)", "gross_monthly": 1_500_000},
            {"role": "Pedagógus / Oktatás (állami)", "gross_monthly": 750_000},
            {"role": "Nyugdíjas / Tanuló / Eltartott (nincs aktív bér)", "gross_monthly": 0},
        ],
        "Minta 2: Versenyszféra (IT mérnök + Bankár + 1 gyerek)": [
            {"role": "IT / Szoftverfejlesztés / Telekommunikáció", "gross_monthly": 1_500_000},
            {"role": "Pénzügy / Bank / Biztosítás", "gross_monthly": 750_000},
            {"role": "Nyugdíjas / Tanuló / Eltartott (nincs aktív bér)", "gross_monthly": 0},
        ],
        "Minta 3: Kereskedelem + Ipar (2 kereső + 2 gyerek)": [
            {"role": "Feldolgozóipar / Mérnök / Autóipar", "gross_monthly": 850_000},
            {"role": "Kereskedelem / Szolgáltatások / Vendéglátás", "gross_monthly": 550_000},
            {"role": "Nyugdíjas / Tanuló / Eltartott (nincs aktív bér)", "gross_monthly": 0},
            {"role": "Nyugdíjas / Tanuló / Eltartott (nincs aktív bér)", "gross_monthly": 0},
        ],
    }

# Oldalsáv
st.sidebar.header("👨‍👩‍👧‍👦 Saját háztartás beállítása")
custom_hh_name = st.sidebar.text_input("Háztartás elnevezése:", value="Saját háztartás")
num_members = st.sidebar.number_input("Háztartás létszáma (fő):", min_value=1, max_value=10, value=3)

st.sidebar.markdown("---")
st.sidebar.subheader("⚙️ Adózási és különadó-paraméterek")
eff_szja = st.sidebar.slider("Effektív SZJA kulcs (%):", 0.0, 15.0, 12.5, 0.5) / 100
cons_share = st.sidebar.slider("Nettó bér elköltött hányada (%):", 50, 100, 85, 5) / 100
avg_vat = st.sidebar.slider("Átlagos ÁFA-tartalom (%):", 10, 27, 20, 1) / 100
extra_tax_pass = st.sidebar.slider("Áthárított különadók (kisker, tranzakciós %):", 0.0, 6.0, 2.5, 0.5) / 100

custom_members = []
st.sidebar.markdown("---")
for i in range(int(num_members)):
    st.sidebar.subheader(f"{i+1}. családtag")
    default_idx = 0 if i == 0 else (4 if i == 1 else 10)
    default_wage = 750_000 if i == 0 else (1_100_000 if i == 1 else 0)
    role = st.sidebar.selectbox(f"Hivatás ({i+1}. fő):", list(SECTORS.keys()), index=default_idx, key=f"role_{i}")
    gross_m = st.sidebar.number_input(f"Havi bruttó bér (Ft) ({i+1}. fő):", min_value=0, max_value=20_000_000, value=default_wage, step=50_000, key=f"wage_{i}")
    custom_members.append({"role": role, "gross_monthly": gross_m})

if st.sidebar.button("💾 Mentés az összehasonlításba"):
    st.session_state.saved_households[custom_hh_name] = custom_members
    st.sidebar.success(f"'{custom_hh_name}' elmentve!")

df_custom = calculate_household_metrics(custom_hh_name, custom_members, eff_szja, cons_share, avg_vat, extra_tax_pass)
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📊 1. Saját háztartás",
    "⚖️ 2. Családmodellek",
    "🏛️ 3. Költségvetés",
    "🌍 4. Nemzetközi (PPP)",
    "📈 5. Decilistáblázat",
    "⏳ 6. Kumulatív életút GDP"
])


# --- 1. FÜL ---
with tab1:
    total_gdp_huf = df_custom["Éves GDP-hozzájárulás (Ft)"].sum()
    total_gdp_ppp = df_custom["Éves GDP (PPP $)"].sum()
    expected_gdp_huf = GDP_PER_CAPITA_HUF * num_members
    rel_to_avg = (total_gdp_huf / expected_gdp_huf) * 100 if expected_gdp_huf > 0 else 0
    ppm_gdp = (total_gdp_huf / TOTAL_GDP_HUF) * 1_000_000

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Éves GDP-hozzájárulás", f"{total_gdp_huf / 1_000_000:.2f} M Ft")
    m2.metric("GDP-hozzájárulás (PPP)", f"{total_gdp_ppp:,.0f} Intl $")
    m3.metric("Országos átlaghoz képest", f"{rel_to_avg:.1f}%", f"{rel_to_avg - 100:+.1f}% vs. átlag")
    m4.metric("Részesedés a magyar GDP-ből", f"{ppm_gdp:.2f} ppm")

    st.divider()
    st.subheader("❤️ Társadalmi megtérülés (GiveWell DALY & SROI integráció)")

    daly_val = float(st.query_params.get("daly", 98.66))
    sroi_net_m = float(st.query_params.get("sroi_net_m", 3179.83))
    donation_m = float(st.query_params.get("donation_m", 1.31))
    sroi_ratio = float(st.query_params.get("sroi_ratio", 2428.4))

    if "daly" in st.query_params:
        st.caption(f"✅ Élő adat átvéve a GiveWell DALY kalkulátorból (Háztartás: **{custom_hh_name}**)")
    else:
        st.caption(f"ℹ️ GiveWell-portfólió referenciaértékek (Háztartás: **{custom_hh_name}**)")

    hh_gdp_m = total_gdp_huf / 1_000_000
    social_to_gdp_mult = sroi_net_m / hh_gdp_m if hh_gdp_m > 0 else 0

    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Éves GiveWell DALY", f"{daly_val:.2f} év", help="Egészségben megélt életévek nyeresége")
    s2.metric("Nettó társadalmi érték", f"+{sroi_net_m:,.2f} M Ft", delta=f"Ráfordítás: {donation_m:.2f} M Ft")
    s3.metric("Portfólió SROI arány", f"1 : {sroi_ratio:,.1f}")
    s4.metric("Társadalmi érték / Háztartási GDP", f"{social_to_gdp_mult:.1f}x", help="Hányszorosa a társadalmi haszon a háztartás éves GDP-hozzájárulásának")

# --- 2. FÜL ---
with tab2:
    st.subheader("⚖️ Családmodellek összehasonlítása, mentése és visszatöltése")
    exp_col1, exp_col2, exp_col3 = st.columns([1, 1, 1.5])
    all_hh_dict = {custom_hh_name: custom_members}
    all_hh_dict.update(st.session_state.saved_households)

    with exp_col1:
        json_data = json.dumps(all_hh_dict, ensure_ascii=False, indent=2)
        st.download_button("📥 Mentés (JSON)", data=json_data, file_name="household_gdp_models.json", mime="application/json")
    with exp_col3:
        uploaded_file = st.file_uploader("📤 Korábbi JSON visszatöltése", type=["json"], label_visibility="collapsed")
        if uploaded_file is not None:
            st.session_state.saved_households.update(json.load(uploaded_file))
            st.success("Sikeresen betöltve!")

    summary_rows = []
    for name, m_list in all_hh_dict.items():
        df_temp = calculate_household_metrics(name, m_list, eff_szja, cons_share, avg_vat, extra_tax_pass)
        size = len(m_list)
        gdp_sum = df_temp["Éves GDP-hozzájárulás (Ft)"].sum()
        summary_rows.append({
            "Háztartás neve": name,
            "Létszám (fő)": size,
            "Havi össz. bruttó (Ft)": df_temp["Havi bruttó (Ft)"].sum(),
            "Éves GDP-hozzájárulás (M Ft)": gdp_sum / 1_000_000,
            "Éves GDP (PPP $)": df_temp["Éves GDP (PPP $)"].sum(),
            "Egy főre jutó GDP (M Ft)": (gdp_sum / size) / 1_000_000,
            "Éves adó-visszaáramlás (M Ft)": df_temp["Összes adó-visszaáramlás (Ft)"].sum() / 1_000_000
        })

    df_summary = pd.DataFrame(summary_rows)
    with exp_col2:
        st.download_button("📊 Export (CSV)", data=df_summary.to_csv(index=False).encode("utf-8-sig"), file_name="household_gdp_summary.csv", mime="text/csv")

    fig_comp = px.bar(df_summary, x="Háztartás neve", y=["Éves GDP-hozzájárulás (M Ft)", "Éves adó-visszaáramlás (M Ft)"], barmode="group", text_auto=".2f", title="Háztartások éves GDP-hozzájárulása és adóbefizetése (M Ft / év)")
    st.plotly_chart(fig_comp, use_container_width=True)
    st.dataframe(df_summary.style.format({"Havi össz. bruttó (Ft)": "{:,.0f}", "Éves GDP-hozzájárulás (M Ft)": "{:.2f}", "Éves GDP (PPP $)": "{:,.0f}", "Egy főre jutó GDP (M Ft)": "{:.2f}", "Éves adó-visszaáramlás (M Ft)": "{:.2f}"}), use_container_width=True)

# --- 3. FÜL ---
with tab3:
    st.subheader("🏛️ Mennyi folyik vissza a központi költségvetésbe?")
    tot_supergross = df_custom["Éves szuperbruttó (Ft)"].sum()
    tot_net = df_custom["Éves nettó bér (Ft)"].sum()
    tot_direct = df_custom["Közvetlen adó+járulék (Ft)"].sum()
    tot_vat = df_custom["ÁFA és fogyasztási adó (Ft)"].sum()
    tot_extra = df_custom["Áthárított különadók (Ft)"].sum()
    tot_fiscal = df_custom["Nettó államháztartási egyenleg (Ft)"].sum()

    f1, f2, f3, f4 = st.columns(4)
    f1.metric("Éves szuperbruttó bérköltség", f"{tot_supergross / 1_000_000:.2f} M Ft")
    f2.metric("Közvetlen adó + járulék", f"{tot_direct / 1_000_000:.2f} M Ft")
    f3.metric("ÁFA + áthárított különadók", f"{(tot_vat + tot_extra) / 1_000_000:.2f} M Ft")
    f4.metric("Nettó költségvetési egyenleg", f"{tot_fiscal / 1_000_000:+.2f} M Ft")

    breakdown_df = pd.DataFrame({
        "Tétel": ["Nettó elkölthető jövedelem", "Közvetlen adók (SZJA + TB + Szocho)", "ÁFA és jövedéki adók", "Áthárított ágazati különadók"],
        "Összeg (M Ft / év)": [(tot_net - tot_vat - tot_extra) / 1_000_000, tot_direct / 1_000_000, tot_vat / 1_000_000, tot_extra / 1_000_000]
    })
    fig_pie = px.pie(breakdown_df, names="Tétel", values="Összeg (M Ft / év)", hole=0.4, title="A háztartás teljes bérköltségének fiskális megoszlása")
    st.plotly_chart(fig_pie, use_container_width=True)

# --- 4. FÜL ---
with tab4:
    st.subheader("🌍 Hogyan teljesít a háztartásod régiós és osztrák összevetésben (PPP)?")
    live_wb = fetch_latest_ppp_gdp()
    intl_rows = []
    for iso, meta in COUNTRY_META.items():
        gdp_pc, year_label = live_wb.get(iso, (meta["fallback_gdp_pc"], "2025 est."))
        avg_hh_gdp_ppp = gdp_pc * meta["hh_size"]
        simulated_own_ppp = total_gdp_ppp * meta["wage_mult"]
        intl_rows.append({
            "Ország": f"{meta['name']} ({year_label})",
            "Országos átlag háztartás (PPP $)": round(avg_hh_gdp_ppp, 0),
            "Saját háztartás jelenlegi teljesítménye (PPP $)": round(total_gdp_ppp, 0),
            "Saját háztartás helyi bérszínvonalon (PPP $)": round(simulated_own_ppp, 0),
            "Saját arány a helyi átlaghoz (%)": round((total_gdp_ppp / avg_hh_gdp_ppp) * 100, 1)
        })

    df_intl = pd.DataFrame(intl_rows)
    fig_intl = px.bar(df_intl, x="Ország", y=["Országos átlag háztartás (PPP $)", "Saját háztartás jelenlegi teljesítménye (PPP $)", "Saját háztartás helyi bérszínvonalon (PPP $)"], barmode="group", text_auto=",.0f", title="Háztartási GDP-hozzájárulás nemzetközi összehasonlítása (PPP $)")
    st.plotly_chart(fig_intl, use_container_width=True)
    st.dataframe(df_intl, use_container_width=True)
# --- 5. FÜL: DECILISTÁBLÁZAT & TOP 1% ---
with tab5:
    st.subheader("📈 Magyar háztartások PPP GDP-hozzájárulási decilistáblázata (Top 5% és Top 1% bontással)")
    st.markdown("A táblázat a 4,15 millió magyar háztartás teljes GDP-hozzájárulási eloszlását mutatja be (2026-os becslés, 185 Ft/Intl $ PPP-rátán).")

    decile_data = [
        {"Réteg": "1. decilis (alsó 10%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 2.80, "Belépő küszöb (M Ft)": 0.0, "GDP-részesedés (%)": 1.2},
        {"Réteg": "2. decilis (10–20%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 5.20, "Belépő küszöb (M Ft)": 4.0, "GDP-részesedés (%)": 2.3},
        {"Réteg": "3. decilis (20–30%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 7.80, "Belépő küszöb (M Ft)": 6.5, "GDP-részesedés (%)": 3.4},
        {"Réteg": "4. decilis (30–40%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 10.60, "Belépő küszöb (M Ft)": 9.2, "GDP-részesedés (%)": 4.6},
        {"Réteg": "5. decilis (40–50% – Medián)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 13.80, "Belépő küszöb (M Ft)": 12.1, "GDP-részesedés (%)": 6.0},
        {"Réteg": "6. decilis (50–60%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 17.50, "Belépő küszöb (M Ft)": 15.6, "GDP-részesedés (%)": 7.6},
        {"Réteg": "7. decilis (60–70%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 21.80, "Belépő küszöb (M Ft)": 19.5, "GDP-részesedés (%)": 9.5},
        {"Réteg": "8. decilis (70–80%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 27.50, "Belépő küszöb (M Ft)": 24.4, "GDP-részesedés (%)": 12.0},
        {"Réteg": "9. decilis (80–90%)", "Háztartások aránya (%)": 10.0, "Átlag GDP (M Ft)": 36.80, "Belépő küszöb (M Ft)": 31.5, "GDP-részesedés (%)": 16.1},
        {"Réteg": "10. decilis – alsó fele (90–95%)", "Háztartások aránya (%)": 5.0, "Átlag GDP (M Ft)": 54.00, "Belépő küszöb (M Ft)": 44.0, "GDP-részesedés (%)": 11.8},
        {"Réteg": "Top 5% – Top 1% (95–99%)", "Háztartások aránya (%)": 4.0, "Átlag GDP (M Ft)": 88.50, "Belépő küszöb (M Ft)": 66.0, "GDP-részesedés (%)": 15.4},
        {"Réteg": "Top 1% (felső 1%)", "Háztartások aránya (%)": 1.0, "Átlag GDP (M Ft)": 230.00, "Belépő küszöb (M Ft)": 122.0, "GDP-részesedés (%)": 10.1},
    ]

    df_dec = pd.DataFrame(decile_data)
    df_dec["Átlag GDP (PPP $)"] = (df_dec["Átlag GDP (M Ft)"] * 1_000_000) / PPP_RATE
    df_dec["Belépő küszöb (PPP $)"] = (df_dec["Belépő küszöb (M Ft)"] * 1_000_000) / PPP_RATE

    # Saját háztartás besorolása
    own_gdp_m = total_gdp_huf / 1_000_000
    matched_tier = "1. decilis (alsó 10%)"
    for _, row in df_dec.iterrows():
        if own_gdp_m >= row["Belépő küszöb (M Ft)"]:
            matched_tier = row["Réteg"]

    st.success(f"🏆 **A saját háztartásod ({own_gdp_m:.2f} M Ft / {total_gdp_ppp:,.0f} PPP $) besorolása:** `{matched_tier}`")

    fig_dec = px.bar(
        df_dec,
        x="Réteg",
        y="Átlag GDP (PPP $)",
        text_auto=",.0f",
        color="GDP-részesedés (%)",
        title="Háztartások átlagos éves GDP-hozzájárulása rétegenként (PPP $)"
    )
    fig_dec.add_hline(
        y=total_gdp_ppp,
        line_dash="dash",
        line_color="red",
        annotation_text=f"Saját háztartás: {total_gdp_ppp:,.0f} PPP $",
        annotation_position="top left"
    )
    st.plotly_chart(fig_dec, use_container_width=True)

    st.dataframe(
        df_dec[["Réteg", "Háztartások aránya (%)", "Belépő küszöb (M Ft)", "Belépő küszöb (PPP $)", "Átlag GDP (M Ft)", "Átlag GDP (PPP $)", "GDP-részesedés (%)"]].style.format({
            "Háztartások aránya (%)": "{:.1f}%",
            "Belépő küszöb (M Ft)": "{:.2f}",
            "Belépő küszöb (PPP $)": "{:,.0f}",
            "Átlag GDP (M Ft)": "{:.2f}",
            "Átlag GDP (PPP $)": "{:,.0f}",
            "GDP-részesedés (%)": "{:.1f}%"
        }),
        use_container_width=True
    )
st.divider()

# --- 6. FÜL: EDDIGI KUMULATÍV ÉLETÚT GDP (6 PÁLYAMÓDOSÍTÁSI ARCHETÍPUSSAL, 2026-IG) ---
with tab6:
    st.subheader("⏳ Eddigi kumulatív életút PPP GDP (pályamódosítási archetípusokkal, 2026-ig)")
    st.markdown(
        "Csak az **eddig lezárult éveket** vizsgáljuk 2026-ig. Válaszd ki a jellemző **pályamódosítási irányt**, "
        "és a modell az adott karrierszakaszokra jellemző adóékkel és ágazati bérhányaddal számolja vissza a teljes életút PPP GDP-t."
    )

    CURRENT_YEAR = 2026

    CAREER_SHIFT_TYPES = {
        "1. Alkalmazott → Magánzó / Projektmenedzsment + kis bérbeadó": {
            "p1_role": "IT / Szoftverfejlesztés / Telekommunikáció",
            "p2_role": "Magánzó / Projektmenedzsment + kis bérbeadó",
            "desc": "Alkalmazotti adóékből (~52%) kedvezőbb egyéni/bérbeadói adózásba (~80%) és tőkeintenzív vegyes tevékenységbe váltás."
        },
        "2. Közszféra → Versenyszféra": {
            "p1_role": "Pedagógus / Oktatás (állami)",
            "p2_role": "IT / Szoftverfejlesztés / Telekommunikáció",
            "desc": "Magas munkahányadú (95%) állami szektorból tőkeintenzív (45–55% bérhányadú) piaci szektorba való átlépés."
        },
        "3. Alkalmazott → Egyéni vállalkozó / Szabadúszó (KATA / Átalányadó)": {
            "p1_role": "Kereskedelem / Szolgáltatások / Vendéglátás",
            "p2_role": "Egyéni vállalkozó / Szabadúszó",
            "desc": "Klasszikus munkaviszonyból kedvező adózású egyéni szolgáltatói vagy szabadúszó pályára lépés."
        },
        "4. Versenyszféra → Közszféra / Non-profit": {
            "p1_role": "Pénzügy / Bank / Biztosítás",
            "p2_role": "Pedagógus / Oktatás (állami)",
            "desc": "Piaci szektorból oktatásba, egészségügybe vagy államigazgatásba való átlépés (tőkehányad megszűnése)."
        },
        "5. Fizikai / Kereskedelmi szektor → Magas hozzáadott értékű szellemi ágazat": {
            "p1_role": "Kereskedelem / Szolgáltatások / Vendéglátás",
            "p2_role": "Feldolgozóipar / Mérnök / Autóipar",
            "desc": "Alacsonyabb tőkeintenzitású szolgáltatásból/kereskedelemből mérnöki, IT vagy pénzügyi területre váltás."
        },
        "6. Külföldi munkavállalás (Nyugat-EU) → Hazatérés (vagy fordítva)": {
            "p1_role": "Külföldi munkavállalás (Nyugat-EU átlag)",
            "p2_role": "Magánzó / Projektmenedzsment + kis bérbeadó",
            "desc": "Nyugat-európai progresszív adóék (~58% nettó/szuperbruttó) és magasabb termelékenység kombinációja a hazai szakasszal."
        },
        "7. Egyéni szektorválasztás (szabadon állítható 1. és 2. szakasz)": {
            "p1_role": "Kereskedelem / Szolgáltatások / Vendéglátás",
            "p2_role": "IT / Szoftverfejlesztés / Telekommunikáció",
            "desc": "Bármely két szektor szabad kombinációja."
        }
    }

    LOCAL_SECTORS = dict(SECTORS)
    LOCAL_SECTORS["Magánzó / Projektmenedzsment + kis bérbeadó"] = {"labor_share": 0.45, "type": "Magánzó"}
    LOCAL_SECTORS["Külföldi munkavállalás (Nyugat-EU átlag)"] = {"labor_share": 0.56, "type": "Külföldi"}

    h_col1, h_col2 = st.columns(2)
    with h_col1:
        hh_avg_age = st.number_input(
            "Háztartás tagjainak eddigi átlagéletkora (év):",
            min_value=1,
            max_value=100,
            value=42,
            step=1,
            help="Erre az eddig leélt életszakaszra osztjuk vissza a kumulatív PPP GDP-t."
        )
    with h_col2:
        st.info(f"📅 **Vizsgált időhorizont vége:** {CURRENT_YEAR} (csak múltbeli és idei tényadatok)")

    def get_sector_net_to_supergross(year, sector_name):
        if "Magánzó" in sector_name:
            return 0.80
        elif "Egyéni vállalkozó" in sector_name:
            return 0.72
        elif "Külföldi" in sector_name:
            return 0.58
        if year <= 1998:
            return 0.44
        elif year <= 2010:
            return 0.47
        elif year <= 2016:
            return 0.515
        elif year <= 2021:
            return 0.555
        else:
            return (1.0 - (0.185 + eff_szja)) / 1.13

    st.markdown("### 👤 Keresőnkénti eddigi életút, pályamódosítás és életszakaszok")

    earners = [(i, m) for i, m in enumerate(custom_members) if "Nyugdíjas" not in m["role"]]
    if not earners:
        earners = [(0, custom_members[0])]

    available_roles = [r for r in LOCAL_SECTORS.keys() if "Nyugdíjas" not in r]
    earner_life_rows = []
    e_cols = st.columns(len(earners))

    for col_idx, (member_idx, member_data) in enumerate(earners):
        current_role = member_data["role"]

        with e_cols[col_idx]:
            st.markdown(f"#### {member_idx + 1}. fő: {current_role.split('(')[0].strip()}")

            start_yr = st.number_input(
                f"Pályakezdés éve ({member_idx + 1}. fő):",
                min_value=1965,
                max_value=CURRENT_YEAR,
                value=2002 if col_idx == 0 else 2005,
                step=1,
                key=f"start_yr_{member_idx}"
            )
            total_span = max(1, CURRENT_YEAR - int(start_yr) + 1)

            gyes_years = st.number_input(
                f"GYES / GYED évek ({member_idx + 1}. fő):",
                min_value=0.0,
                max_value=float(total_span),
                value=2.0 if col_idx == 1 else 0.0,
                step=0.5,
                key=f"gyes_{member_idx}"
            )
            unemp_sick_years = st.number_input(
                f"Munkanélküli / Betegség évek ({member_idx + 1}. fő):",
                min_value=0.0,
                max_value=float(total_span),
                value=0.5,
                step=0.5,
                key=f"unemp_{member_idx}"
            )
            startup_years = st.number_input(
                f"Vállalkozási próbálkozások (nem munkanélküli) évek ({member_idx + 1}. fő):",
                min_value=0.0,
                max_value=float(total_span),
                value=1.0 if col_idx == 0 else 0.0,
                step=0.5,
                key=f"startup_{member_idx}"
            )

            non_standard_years = gyes_years + unemp_sick_years + startup_years
            active_paid_years = max(0.0, float(total_span) - non_standard_years)

            if non_standard_years > total_span:
                st.error("⚠️ A kieső/speciális évek összege meghaladja az eltelt éveket!")

            st.success(f"✅ Tényleges jövedelemmel elért évek: **{active_paid_years:.1f} év** ({start_yr}–{CURRENT_YEAR})")

            has_career_shift = st.checkbox(
                f"Volt pályamódosítás / szektorváltás ({member_idx + 1}. fő)",
                value=(col_idx == 0),
                key=f"shift_{member_idx}"
            )
            if has_career_shift and total_span > 2:
                shift_type = st.selectbox(
                    f"Pályamódosítás jellege ({member_idx + 1}. fő):",
                    options=list(CAREER_SHIFT_TYPES.keys()),
                    index=0 if col_idx == 0 else 1,
                    key=f"shift_type_{member_idx}"
                )
                preset = CAREER_SHIFT_TYPES[shift_type]
                st.caption(f"ℹ️ {preset['desc']}")

                shift_year = st.number_input(
                    f"Pályamódosítás éve ({member_idx + 1}. fő):",
                    min_value=int(start_yr) + 1,
                    max_value=CURRENT_YEAR,
                    value=min(CURRENT_YEAR, int(start_yr) + max(1, total_span // 2)),
                    step=1,
                    key=f"shift_yr_{member_idx}"
                )

                default_p1_idx = available_roles.index(preset["p1_role"]) if preset["p1_role"] in available_roles else 0
                default_p2_idx = available_roles.index(preset["p2_role"]) if preset["p2_role"] in available_roles else 0

                prev_role = st.selectbox(
                    f"1. szakasz szektora ({start_yr}–{shift_year}):",
                    options=available_roles,
                    index=default_p1_idx,
                    key=f"prev_role_{member_idx}"
                )
                post_role = st.selectbox(
                    f"2. szakasz szektora ({shift_year}–{CURRENT_YEAR}):",
                    options=available_roles,
                    index=default_p2_idx,
                    key=f"post_role_{member_idx}"
                )

                net_p1_m = st.number_input(
                    f"1. szakasz ({start_yr}–{shift_year}) nettó PPP (M Ft):",
                    min_value=0.0,
                    max_value=10_000.0,
                    value=110.0,
                    step=5.0,
                    key=f"net_p1_{member_idx}"
                )
                net_p2_m = st.number_input(
                    f"2. szakasz ({shift_year}–{CURRENT_YEAR}) nettó PPP (M Ft):",
                    min_value=0.0,
                    max_value=10_000.0,
                    value=160.0,
                    step=5.0,
                    key=f"net_p2_{member_idx}"
                )
                net_ppp_m_huf = net_p1_m + net_p2_m

                years_p1 = list(range(int(start_yr), int(shift_year) + 1))
                years_p2 = list(range(int(shift_year), CURRENT_YEAR + 1))

                n2sg_p1 = sum(get_sector_net_to_supergross(y, prev_role) for y in years_p1) / len(years_p1)
                n2sg_p2 = sum(get_sector_net_to_supergross(y, post_role) for y in years_p2) / len(years_p2)

                ls_p1 = LOCAL_SECTORS[prev_role]["labor_share"]
                ls_p2 = LOCAL_SECTORS[post_role]["labor_share"]

                est_gyes_net_m = min(net_p1_m * 0.3, gyes_years * 2.2)
                mkt_net_p1 = max(0.0, net_p1_m - est_gyes_net_m)

                gdp_p1 = (mkt_net_p1 / n2sg_p1) / ls_p1 if n2sg_p1 > 0 else 0.0
                gdp_p2 = (net_p2_m / n2sg_p2) / ls_p2 if n2sg_p2 > 0 else 0.0
                gdp_m_huf = gdp_p1 + gdp_p2 + (startup_years * 1.5)
                career_desc = f"{prev_role.split('(')[0].strip()} → {post_role.split('(')[0].strip()} ({shift_year})"
            else:
                net_ppp_m_huf = st.number_input(
                    f"Eddigi kumulatív nettó PPP bevétel (M Ft) – {member_idx + 1}. fő:",
                    min_value=0.0,
                    max_value=10_000.0,
                    value=180.0,
                    step=5.0,
                    key=f"net_huf_past_{member_idx}"
                )
                span_list = list(range(int(start_yr), CURRENT_YEAR + 1))
                avg_n2sg = sum(get_sector_net_to_supergross(y, current_role) for y in span_list) / len(span_list)
                ls_curr = LOCAL_SECTORS[current_role]["labor_share"]

                est_gyes_net_m = min(net_ppp_m_huf * 0.25, gyes_years * 2.2)
                mkt_net = max(0.0, net_ppp_m_huf - est_gyes_net_m)
                gdp_m_huf = ((mkt_net / avg_n2sg) / ls_curr if avg_n2sg > 0 else 0.0) + (startup_years * 1.5)
                career_desc = current_role.split('(')[0].strip()

            earner_life_rows.append({
                "Családtag": f"{member_idx + 1}. fő",
                "Karrierív / Pályamódosítás": career_desc,
                "Pályakezdés": int(start_yr),
                "Eltelt évek": total_span,
                "Jövedelemmel elért évek": active_paid_years,
                "GYES/GYED (év)": gyes_years,
                "Munkanélküli/Beteg (év)": unemp_sick_years,
                "Vállalkozási próba (év)": startup_years,
                "Eddigi nettó PPP (M Ft)": net_ppp_m_huf,
                "Eddigi GDP (M Ft)": gdp_m_huf,
                "Eddigi GDP (Intl $)": (gdp_m_huf * 1_000_000) / PPP_RATE
            })

    df_past = pd.DataFrame(earner_life_rows)

    tot_paid_years = df_past["Jövedelemmel elért évek"].sum()
    tot_elapsed_years = df_past["Eltelt évek"].sum()
    tot_net_m_huf = df_past["Eddigi nettó PPP (M Ft)"].sum()
    tot_gdp_m_huf = df_past["Eddigi GDP (M Ft)"].sum()

    tot_net_intl = (tot_net_m_huf * 1_000_000) / PPP_RATE
    tot_gdp_intl = (tot_gdp_m_huf * 1_000_000) / PPP_RATE

    pc_net_m_huf = tot_net_m_huf / num_members if num_members > 0 else 0
    pc_gdp_m_huf = tot_gdp_m_huf / num_members if num_members > 0 else 0
    pc_gdp_intl = tot_gdp_intl / num_members if num_members > 0 else 0
    annual_past_pc_gdp_intl = pc_gdp_intl / hh_avg_age if hh_avg_age > 0 else 0

    st.divider()
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "Jövedelemmel elért évek (össz.)",
        f"{tot_paid_years:.1f} év",
        f"Összes eltelt keresői évből: {tot_elapsed_years:.0f} év"
    )
    k2.metric(
        "Eddigi kumulatív nettó (M Ft)",
        f"{tot_net_m_huf:,.1f} M Ft",
        f"Fejenként: {pc_net_m_huf:,.1f} M Ft/fő"
    )
    k3.metric(
        "Eddigi kumulatív GDP (M Ft)",
        f"{tot_gdp_m_huf:,.1f} M Ft",
        f"{tot_gdp_intl:,.0f} Intl $ (Fejenként: {pc_gdp_intl:,.0f} $)"
    )
    k4.metric(
        "Eddigi életszakasz PPP GDP/fő/év",
        f"{annual_past_pc_gdp_intl:,.0f} Intl $/év",
        f"Leélt {hh_avg_age} év átlaga ({(annual_past_pc_gdp_intl / COUNTRY_META['HUN']['fallback_gdp_pc']) * 100:.1f}% vs. mai HU)"
    )

    st.markdown("#### 📋 Eddigi életút összesítő (Háztartás vs. Fejenként)")
    df_past_summary = pd.DataFrame([
        {
            "Mutató": "Eddigi nettó PPP jövedelem",
            "Háztartás összesen (M Ft)": round(tot_net_m_huf, 2),
            "Fejenként összesen (M Ft)": round(pc_net_m_huf, 2),
            "Háztartás összesen (Intl $)": round(tot_net_intl, 0),
            "Fejenként összesen (Intl $)": round(tot_net_intl / num_members, 0),
            f"Eddigi éves átlag / fő ({hh_avg_age} év, Intl $)": round((tot_net_intl / num_members) / hh_avg_age, 0),
        },
        {
            "Mutató": "Eddigi előállított GDP",
            "Háztartás összesen (M Ft)": round(tot_gdp_m_huf, 2),
            "Fejenként összesen (M Ft)": round(pc_gdp_m_huf, 2),
            "Háztartás összesen (Intl $)": round(tot_gdp_intl, 0),
            "Fejenként összesen (Intl $)": round(pc_gdp_intl, 0),
            f"Eddigi éves átlag / fő ({hh_avg_age} év, Intl $)": round(annual_past_pc_gdp_intl, 0),
        }
    ])
    st.dataframe(df_past_summary, use_container_width=True)

    st.markdown("#### 👤 Keresőnkénti karrierív- és teljesítménytáblázat")
    st.dataframe(df_past.style.format({
        "Jövedelemmel elért évek": "{:.1f}",
        "GYES/GYED (év)": "{:.1f}",
        "Munkanélküli/Beteg (év)": "{:.1f}",
        "Vállalkozási próba (év)": "{:.1f}",
        "Eddigi nettó PPP (M Ft)": "{:,.2f}",
        "Eddigi GDP (M Ft)": "{:,.2f}",
        "Eddigi GDP (Intl $)": "{:,.0f}"
    }), use_container_width=True)
