import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.express as px

st.set_page_config(page_title="Carteira", page_icon="💼", layout="wide")
st.title("💼 Carteira e Watchlist")


@st.cache_data(ttl=900, show_spinner=False)
def cotacao(ticker):
    try:
        t = yf.Ticker(ticker)
        h = t.history(period="1y")["Close"].dropna()
        if h.empty:
            return None
        try:
            moeda = t.fast_info["currency"]
        except Exception:
            moeda = "EUR"
        k = 0.01 if moeda == "GBp" else 1.0
        if moeda == "GBp":
            moeda = "GBP"
        ant = h.iloc[-2] if len(h) > 1 else h.iloc[-1]
        return {
            "preco": float(h.iloc[-1]) * k,
            "ant": float(ant) * k,
            "ano": float(h.iloc[-1] / h.iloc[0] - 1),
            "moeda": moeda,
        }
    except Exception:
        return None


@st.cache_data(ttl=900, show_spinner=False)
def fx_eur(moeda):
    if moeda == "EUR":
        return 1.0
    try:
        h = yf.Ticker(f"{moeda}EUR=X").history(period="5d")["Close"].dropna()
        return float(h.iloc[-1])
    except Exception:
        return None


def ler_carteira():
    raw = st.query_params.get("c", "")
    linhas = []
    for item in raw.split(";"):
        p = item.split(":")
        if len(p) == 3:
            try:
                linhas.append({"Ticker": p[0].upper(), "Quantidade": float(p[1]), "Preço médio": float(p[2])})
            except ValueError:
                pass
    df = pd.DataFrame(linhas, columns=["Ticker", "Quantidade", "Preço médio"])
    return df.astype({"Ticker": str, "Quantidade": float, "Preço médio": float})


def guardar(df):
    itens = []
    for _, r in df.iterrows():
        t = "" if pd.isna(r["Ticker"]) else str(r["Ticker"]).strip().upper()
        q = 0 if pd.isna(r["Quantidade"]) else r["Quantidade"]
        pm = 0 if pd.isna(r["Preço médio"]) else r["Preço médio"]
        if t and q > 0:
            itens.append(f"{t}:{q:g}:{pm:g}")
    st.query_params["c"] = ";".join(itens)


tab1, tab2 = st.tabs(["💼 Carteira", "⭐ Watchlist"])

# ---------------- CARTEIRA ----------------
with tab1:
    st.caption("Escreve o ticker, a quantidade e o preço médio de compra (na moeda da ação). "
               "Toca na linha vazia no fim para acrescentar ativos.")
    base = ler_carteira()
    ed = st.data_editor(
        base, num_rows="dynamic", use_container_width=True, key="ed_carteira",
        column_config={
            "Ticker": st.column_config.TextColumn("Ticker"),
            "Quantidade": st.column_config.NumberColumn("Quantidade", min_value=0.0, format="%g"),
            "Preço médio": st.column_config.NumberColumn("Preço médio", min_value=0.0, format="%.2f"),
        },
    )

    if st.button("💾 Guardar carteira"):
        guardar(ed)
        st.success("Guardada no link desta página. Adiciona a página aos favoritos ou ao ecrã "
                   "inicial para manteres a carteira.")

    linhas, erros = [], []
    for _, r in ed.iterrows():
        t = "" if pd.isna(r["Ticker"]) else str(r["Ticker"]).strip().upper()
        q = r["Quantidade"]
        pm = 0 if pd.isna(r["Preço médio"]) else r["Preço médio"]
        if not t or pd.isna(q) or q <= 0:
            continue
        c = cotacao(t)
        f = fx_eur(c["moeda"]) if c else None
        if not c or f is None:
            erros.append(t)
            continue
        valor = q * c["preco"] * f
        custo = q * pm * f
        linhas.append({
            "Ticker": t, "Qtd": q, "Preço": c["preco"], "Moeda": c["moeda"],
            "Valor (€)": valor, "Custo (€)": custo,
            "Ganho (€)": valor - custo,
            "Ganho (%)": (valor / custo - 1) * 100 if custo > 0 else None,
            "Hoje (€)": q * (c["preco"] - c["ant"]) * f,
        })

    if erros:
        st.warning("Sem dados para: " + ", ".join(erros) + ". Confirma os tickers (ex.: SON.LS, AAPL).")

    if linhas:
        res = pd.DataFrame(linhas)
        total = res["Valor (€)"].sum()
        custo_t = res["Custo (€)"].sum()
        ganho = total - custo_t
        ganho_pct = (total / custo_t - 1) * 100 if custo_t > 0 else 0
        hoje = res["Hoje (€)"].sum()
        res["Peso (%)"] = res["Valor (€)"] / total * 100

        m1, m2 = st.columns(2)
        m1.metric("Valor total", f"{total:,.2f} €")
        m2.metric("Investido", f"{custo_t:,.2f} €")
        m3, m4 = st.columns(2)
        m3.metric("Ganho / Perda", f"{ganho:+,.2f} €", f"{ganho_pct:+.1f}%")
        m4.metric("Variação hoje", f"{hoje:+,.2f} €")

        mostrar = res.drop(columns=["Custo (€)"])
        st.dataframe(
            mostrar.style.format({
                "Qtd": "{:g}", "Preço": "{:.2f}", "Valor (€)": "{:,.2f}",
                "Ganho (€)": "{:+,.2f}", "Ganho (%)": "{:+.1f}",
                "Hoje (€)": "{:+,.2f}", "Peso (%)": "{:.1f}",
            }, na_rep="–"),
            hide_index=True, use_container_width=True,
        )

        fig = px.pie(res, names="Ticker", values="Valor (€)", hole=0.5)
        fig.update_layout(template="plotly_dark", height=350, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Valores convertidos para euros à taxa de câmbio de hoje (inclui o custo). "
                   "Dados do Yahoo Finance, podem ter atraso.")
    else:
        st.info("Ainda sem ativos. Preenche a tabela acima.")

# ---------------- WATCHLIST ----------------
with tab2:
    atual = st.query_params.get("w", "")
    txt = st.text_input("Tickers a seguir (separados por vírgula)", atual,
                        placeholder="AAPL, MSFT, EDP.LS")
    if st.button("💾 Guardar watchlist"):
        st.query_params["w"] = txt.replace(" ", "").upper()
        st.success("Guardada no link desta página.")

    tickers = []
    for x in txt.replace(" ", "").upper().split(","):
        if x and x not in tickers:
            tickers.append(x)

    rows = []
    for t in tickers:
        c = cotacao(t)
        if c:
            rows.append({
                "Ticker": t, "Preço": c["preco"], "Moeda": c["moeda"],
                "Hoje (%)": (c["preco"] / c["ant"] - 1) * 100 if c["ant"] else None,
                "1 ano (%)": c["ano"] * 100,
            })
        else:
            rows.append({"Ticker": t, "Preço": None, "Moeda": "?", "Hoje (%)": None, "1 ano (%)": None})
    if rows:
        st.dataframe(
            pd.DataFrame(rows).style.format(
                {"Preço": "{:.2f}", "Hoje (%)": "{:+.2f}", "1 ano (%)": "{:+.1f}"}, na_rep="–"),
            hide_index=True, use_container_width=True,
        )
