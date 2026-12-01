import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.graph_objects as go

st.set_page_config(page_title="Stock Analyzer Pro", page_icon="📈", layout="wide")

# ---------------- FUNÇÕES ----------------
@st.cache_data(ttl=3600, show_spinner=False)
def carregar_dados(symbol):
    t = yf.Ticker(symbol)
    return t.info, t.financials, t.balance_sheet, t.cashflow, t.history(period="5y")


def extrair_linha(df, nomes):
    if df is None or df.empty:
        return pd.Series(dtype=float)
    for n in nomes:
        if n in df.index:
            return df.loc[n].dropna().sort_index()
    return pd.Series(dtype=float)


def fmt(num, moeda=""):
    if num is None or pd.isna(num):
        return "N/D"
    a = abs(num)
    for lim, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if a >= lim:
            return f"{num/lim:.2f}{suf} {moeda}".strip()
    return f"{num:,.2f} {moeda}".strip()


def mult(v):
    return f"{v:.1f}x" if isinstance(v, (int, float)) and v == v else "N/D"


def pct(v):
    return f"{v*100:.1f}%" if isinstance(v, (int, float)) and v == v else "N/D"


def dcf(fcf0, cresc, wacc, g, divida_liq, n_acoes):
    if wacc <= g or fcf0 <= 0 or not n_acoes:
        return None, []
    proj, vp_tot, f = [], 0.0, fcf0
    for ano in range(1, 6):
        f *= 1 + cresc
        vp = f / (1 + wacc) ** ano
        vp_tot += vp
        proj.append({"Ano": f"Ano {ano}", "FCF Projetado": f, "Valor Presente": vp})
    vt = f * (1 + g) / (wacc - g)
    ev = vp_tot + vt / (1 + wacc) ** 5
    return max(0, (ev - divida_liq) / n_acoes), proj


def barras(titulo, series, cores):
    fig = go.Figure()
    for (nome, s), c in zip(series, cores):
        if not s.empty:
            fig.add_trace(go.Bar(x=[str(d.year) for d in s.index], y=s.values, name=nome, marker_color=c))
    fig.update_layout(title=titulo, barmode="group", template="plotly_dark", height=340,
                      margin=dict(l=10, r=10, t=40, b=10))
    return fig


# ---------------- SIDEBAR ----------------
st.sidebar.title("🔍 Pesquisa de Ativo")
ticker = st.sidebar.text_input(
    "Símbolo (Ticker)", "SON.LS",
    help="AAPL, MSFT, NVDA, SON.LS (Sonae), EDP.LS, EGL.LS, BCP.LS"
).upper().strip()

st.sidebar.markdown("---")
st.sidebar.subheader("⚙️ Parâmetros DCF")
base_fcf = st.sidebar.radio("FCF base", ["Último ano", "Média 3 anos"], horizontal=True)
cresc = st.sidebar.slider("Crescimento anual FCF (5 anos) %", -5.0, 30.0, 8.0, 0.5) / 100
wacc = st.sidebar.slider("Taxa de desconto (WACC) %", 5.0, 18.0, 9.5, 0.5) / 100
g = st.sidebar.slider("Crescimento perpétuo %", 0.0, 5.0, 2.5, 0.25) / 100
margem = st.sidebar.slider("Margem de segurança %", 0, 50, 20, 5) / 100

if not ticker:
    st.warning("Insira um ticker na barra lateral.")
    st.stop()

# ---------------- CARREGAMENTO ----------------
with st.spinner(f"A obter dados de {ticker}..."):
    try:
        info, income, balance, cashflow, hist = carregar_dados(ticker)
    except Exception as e:
        st.error(f"Erro ao carregar dados: {e}")
        st.stop()

preco = info.get("currentPrice") or info.get("regularMarketPrice")
if not info or preco is None:
    st.error("Ticker não encontrado ou sem dados disponíveis.")
    st.stop()

moeda = info.get("currency", "EUR")
if moeda == "GBp":  # LSE cota em pence
    preco, moeda = preco / 100, "GBP"
    if not hist.empty:
        hist = hist.assign(Close=hist["Close"] / 100)

nome = info.get("longName", ticker)
setor = info.get("sector", "N/D")
is_fin = setor == "Financial Services"

# ---------------- SÉRIES ----------------
receita = extrair_linha(income, ["Total Revenue", "Operating Revenue"])
ebit = extrair_linha(income, ["EBIT", "Operating Income"])
lucro = extrair_linha(income, ["Net Income", "Net Income Common Stockholders"])
fcf = extrair_linha(cashflow, ["Free Cash Flow"])
ocf = extrair_linha(cashflow, ["Operating Cash Flow"])
capex = extrair_linha(cashflow, ["Capital Expenditure"])
divida = extrair_linha(balance, ["Total Debt"])
caixa = extrair_linha(balance, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"])
patrim = extrair_linha(balance, ["Stockholders Equity", "Total Equity Gross Minority Interest"])
acoes = extrair_linha(balance, ["Ordinary Shares Number", "Share Issued"])

if fcf.empty and not ocf.empty and not capex.empty:
    fcf = (ocf + capex).dropna()

ult = lambda s, fb=0: s.iloc[-1] if not s.empty else fb
d_total = ult(divida, info.get("totalDebt") or 0)
d_caixa = ult(caixa, info.get("totalCash") or 0)
divida_liq = d_total - d_caixa
n_acoes = info.get("sharesOutstanding") or ult(acoes, 0)

fcf_ult = ult(fcf)
fcf_base = fcf.tail(3).mean() if (base_fcf == "Média 3 anos" and not fcf.empty) else fcf_ult

cap_inv = ult(patrim) + max(0, divida_liq)
roic = (ult(ebit) * 0.75 / cap_inv * 100) if cap_inv > 0 else 0

ebitda = info.get("ebitda")
div_ebitda = divida_liq / ebitda if ebitda and ebitda > 0 else None

dy = (info.get("dividendRate") / preco) if info.get("dividendRate") and preco else 0

# ---------------- CABEÇALHO ----------------
c1, c2 = st.columns([3, 1])
c1.title(f"{nome} ({ticker})")
c1.caption(f"**Setor:** {setor} | **Indústria:** {info.get('industry', 'N/D')} | **Moeda:** {moeda}")
c2.metric("Preço Atual", f"{preco:.2f} {moeda}")

if is_fin:
    st.info("⚠️ Empresa financeira: dívida líquida, FCF e DCF não são adequados. Usa P/E, P/B, ROE e dividendos.")

tab1, tab2, tab3, tab4 = st.tabs(["📊 Resumo", "📈 Evolução", "🧮 DCF", "📋 Demonstrações"])

# ---------------- TAB 1 ----------------
with tab1:
    a = st.columns(4)
    a[0].metric("Market Cap", fmt(info.get("marketCap"), moeda))
    a[1].metric("P/E (Trailing / Forward)", f"{mult(info.get('trailingPE'))} / {mult(info.get('forwardPE'))}")
    a[2].metric("EV / EBITDA", mult(info.get("enterpriseToEbitda")))
    a[3].metric("Dividend Yield", f"{dy*100:.2f}%")

    b = st.columns(4)
    b[0].metric("ROIC estimado", f"{roic:.1f}%")
    b[1].metric("ROE", pct(info.get("returnOnEquity")))
    b[2].metric("Margem Operacional", pct(info.get("operatingMargins")))
    b[3].metric("Dív. Líquida / EBITDA", f"{div_ebitda:.2f}x" if div_ebitda is not None else "N/D")

    d = st.columns(4)
    d[0].metric("P/B", mult(info.get("priceToBook")))
    d[1].metric("Margem Líquida", pct(info.get("profitMargins")))
    d[2].metric("Cresc. Receita", pct(info.get("revenueGrowth")))
    d[3].metric("Beta", f"{info['beta']:.2f}" if info.get("beta") else "N/D")

    if not hist.empty:
        st.subheader("Cotação (5 anos)")
        h = hist.copy()
        h["MA200"] = h["Close"].rolling(200).mean()
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=h.index, y=h["Close"], name="Fecho", line=dict(color="#00D4AA", width=2),
                                 fill="tozeroy", fillcolor="rgba(0,212,170,0.1)"))
        fig.add_trace(go.Scatter(x=h.index, y=h["MA200"], name="Média 200d", line=dict(color="#F59E0B", width=1.5)))
        fig.update_layout(template="plotly_dark", height=350, margin=dict(l=10, r=10, t=10, b=10),
                          yaxis_title=f"Preço ({moeda})")
        st.plotly_chart(fig, use_container_width=True)

        lo, hi = info.get("fiftyTwoWeekLow"), info.get("fiftyTwoWeekHigh")
        if lo and hi and moeda == "GBP":
            lo, hi = lo / 100, hi / 100
        if lo and hi and hi > lo:
            st.caption(f"Intervalo 52 semanas: {lo:.2f} – {hi:.2f} {moeda}")
            st.progress(min(max((preco - lo) / (hi - lo), 0.0), 1.0))

    with st.expander("📝 Descrição do negócio"):
        st.write(info.get("longBusinessSummary", "Sem descrição disponível."))

# ---------------- TAB 2 ----------------
with tab2:
    x, y = st.columns(2)
    x.plotly_chart(barras("Receita vs. Lucro Líquido", [("Receita", receita), ("Lucro Líquido", lucro)],
                          ["#3B82F6", "#10B981"]), use_container_width=True)
    y.plotly_chart(barras("Free Cash Flow", [("FCF", fcf)], ["#00D4AA"]), use_container_width=True)

    z, w = st.columns(2)
    z.plotly_chart(barras("Dívida Total vs. Caixa", [("Dívida", divida), ("Caixa", caixa)],
                          ["#F59E0B", "#06B6D4"]), use_container_width=True)
    fs = go.Figure()
    if not acoes.empty:
        fs.add_trace(go.Scatter(x=[str(d.year) for d in acoes.index], y=acoes.values,
                                mode="lines+markers", line=dict(color="#A855F7", width=3)))
    fs.update_layout(title="Nº de Ações (recompras vs. diluição)", template="plotly_dark", height=340,
                     margin=dict(l=10, r=10, t=40, b=10))
    w.plotly_chart(fs, use_container_width=True)

# ---------------- TAB 3 ----------------
with tab3:
    st.subheader("DCF – Fluxos de Caixa Descontados")
    if is_fin:
        st.warning("DCF não aplicável a bancos/seguradoras.")
    elif fcf_base <= 0:
        st.warning(f"FCF base negativo ou nulo ({fmt(fcf_base, moeda)}). DCF não fiável.")
    elif wacc <= g:
        st.error("WACC tem de ser superior ao crescimento perpétuo.")
    elif not n_acoes:
        st.error("Número de ações indisponível.")
    else:
        vj, proj = dcf(fcf_base, cresc, wacc, g, divida_liq, n_acoes)
        alvo = vj * (1 - margem)
        pot = (vj / preco - 1) * 100 if preco else 0

        m = st.columns(4)
        m[0].metric("FCF base", fmt(fcf_base, moeda))
        m[1].metric("Valor Justo / Ação", f"{vj:.2f} {moeda}", f"{pot:+.1f}% vs atual")
        m[2].metric(f"Preço Alvo (-{int(margem*100)}%)", f"{alvo:.2f} {moeda}")
        m[3].metric("Dívida Líquida", fmt(divida_liq, moeda))

        if preco <= alvo:
            st.success("✅ Preço abaixo do alvo com margem de segurança.")
        elif preco <= vj:
            st.info("🟡 Abaixo do valor justo, mas sem a margem de segurança desejada.")
        else:
            st.error("🔴 Preço acima do valor justo estimado.")

        if vj > preco * 5 or vj < preco / 5:
            st.warning("Valor justo muito distante do preço: verifica unidades (ações vs. demonstrações) e pressupostos.")

        dfp = pd.DataFrame(proj)
        for c in ("FCF Projetado", "Valor Presente"):
            dfp[c] = dfp[c].apply(lambda v: fmt(v, moeda))
        st.table(dfp)

        st.subheader("Sensibilidade: valor justo por ação")
        waccs = [wacc + d for d in (-0.02, -0.01, 0, 0.01, 0.02)]
        gs = [g + d for d in (-0.01, -0.005, 0, 0.005, 0.01)]
        linhas = {}
        for w_ in waccs:
            linhas[f"WACC {w_*100:.1f}%"] = [
                (dcf(fcf_base, cresc, w_, g_, divida_liq, n_acoes)[0] if g_ >= 0 else None) for g_ in gs
            ]
        sens = pd.DataFrame(linhas, index=[f"g {x*100:.2f}%" for x in gs]).T
        st.dataframe(sens.style.format("{:.2f}", na_rep="–"), use_container_width=True)

# ---------------- TAB 4 ----------------
with tab4:
    tipo = st.selectbox("Demonstração:", ["Demonstração de Resultados", "Balanço", "Fluxos de Caixa"])
    df = {"Demonstração de Resultados": income, "Balanço": balance, "Fluxos de Caixa": cashflow}[tipo]
    st.dataframe(df, use_container_width=True)
    if df is not None and not df.empty:
        st.download_button("⬇️ Exportar CSV", df.to_csv().encode("utf-8"), f"{ticker}_{tipo}.csv", "text/csv")

st.caption("Dados: Yahoo Finance via yfinance. Apenas informativo, não constitui aconselhamento financeiro.")
