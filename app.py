import json
import requests
import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(page_title="householdGDP – Háztartási GDP és Fiskális Kalkulátor", layout="wide")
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
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 1. Saját háztartás GDP-elemzése",
    "⚖️ 2. Háztartások összehasonlítása & Export",
    "🏛️ 3. Államháztartási adó- és különadóhatás",
    "🌍 4. Nemzetközi PPP-összevetés (Élő API)",
    "📈 5. Decilistáblázat & Top 1%"
])


# --- 1. FÜL ---
with tab1:
    total_gdp_huf = df_custom["Éves GDP-hozzájárulás (Ft)"].sum()
    total_gdp_ppp = df_custom["Éves GDP (PPP $)"].sum()
    expected_gdp_huf = GDP_PER_CAPITA_HUF * num_members
    ratio_to_avg = (total_gdp_huf / expected_gdp_huf) * 100
    ppm_share = (total_gdp_huf / TOTAL_GDP_HUF) * 1_000_000

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Éves GDP-hozzájárulás", f"{total_gdp_huf / 1_000_000:.2f} M Ft")
    c2.metric("GDP-hozzájárulás (PPP)", f"{total_gdp_ppp:,.0f} Intl $")
    c3.metric("Országos átlaghoz képest", f"{ratio_to_avg:.1f}%", delta=f"{ratio_to_avg - 100:.1f}% vs. átlag")
    c4.metric("Részesedés a magyar GDP-ből", f"{ppm_share:.2f} ppm")
        # --- ÁTLINKELT GIVEWELL DALY & SROI MODUL ---
    st.divider()
    st.subheader("❤️ Társadalmi megtérülés (GiveWell DALY & SROI integráció)")

    daly_val = float(st.query_params.get("daly", 98.66))
    sroi_net_m = float(st.query_params.get("sroi_net_m", 3179.83))
    donation_m = float(st.query_params.get("donation_m", 1.31))
    sroi_ratio = float(st.query_params.get("sroi_ratio", 2428.4))

    hh_gdp_m = total_gdp_huf / 1_000_000
    social_to_gdp_mult = sroi_net_m / hh_gdp_m if hh_gdp_m > 0 else 0

    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Éves GiveWell DALY", f"{daly_val:.2f} év", help="Egészségben megélt életévek nyeresége")
    s2.metric("Nettó társadalmi érték", f"+{sroi_net_m:,.2f} M Ft", delta=f"Ráfordítás: {donation_m:.2f} M Ft")
    s3.metric("Portfólió SROI arány", f"1 : {sroi_ratio:,.1f}")
    s4.metric("Társadalmi érték / Háztartási GDP", f"{social_to_gdp_mult:.1f}x", help="Hányszorosa a társadalmi haszon a háztartás éves GDP-hozzájárulásának")


    st.divider()
    col_l, col_r = st.columns([1.2, 1])
    with col_l:
        df_active = df_custom[df_custom["Éves GDP-hozzájárulás (Ft)"] > 0].copy()
        df_active["GDP (M Ft)"] = df_active["Éves GDP-hozzájárulás (Ft)"] / 1_000_000
        if not df_active.empty:
            fig1 = px.bar(df_active, x="Családtag", y="GDP (M Ft)", color="Hivatás / Szektor", text_auto=".2f", title="Egyéni GDP-hozzájárulás a háztartáson belül (M Ft/év)")
            st.plotly_chart(fig1, use_container_width=True)
    with col_r:
        comp_avg = pd.DataFrame({
            "Kategória": [custom_hh_name, f"Országos átlag ({num_members} fő)"],
            "Éves GDP (M Ft)": [total_gdp_huf / 1_000_000, expected_gdp_huf / 1_000_000]
        })
        fig2 = px.bar(comp_avg, x="Kategória", y="Éves GDP (M Ft)", color="Kategória", text_auto=".2f", title="Összevetés a létszámarányos országos átlaggal")
        st.plotly_chart(fig2, use_container_width=True)

    st.dataframe(df_custom[["Családtag", "Hivatás / Szektor", "Típus", "Havi bruttó (Ft)", "Éves szuperbruttó (Ft)", "Éves GDP-hozzájárulás (Ft)", "Éves GDP (PPP $)"]].style.format("{:,.0f}", subset=["Havi bruttó (Ft)", "Éves szuperbruttó (Ft)", "Éves GDP-hozzájárulás (Ft)", "Éves GDP (PPP $)"]), use_container_width=True)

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
