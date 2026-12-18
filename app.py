import json
import re
import urllib.parse
import urllib.request
import feedparser
import gspread
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
import yfinance as yf
from google.oauth2.service_account import Credentials
import hashlib
import datetime as dt
import time
import extra_streamlit_components as stx
from datetime import datetime, timezone
from supabase import create_client

# --- Configuração da Página ---
st.set_page_config(
    page_title="Gestor Inteligente de Aportes",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)
# ================= SISTEMA DE LOGIN (SUPABASE) =================
@st.cache_resource
def conectar_supabase():
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])

def gerar_hash(senha: str) -> str:
    return hashlib.sha256(senha.encode("utf-8")).hexdigest()

def verificar_login(email: str, senha: str):
    sb = conectar_supabase()
    resp = (
        sb.table("usuarios")
        .select("*")
        .eq("email", email.strip().lower())
        .limit(1)
        .execute()
    )
    if not resp.data:
        return False, "E-mail não encontrado."

    usuario = resp.data[0]
    if usuario.get("status") != "ativo":
        return False, "Acesso bloqueado ou assinatura expirada. Entre em contato com o suporte."

    if usuario.get("senha_hash") != gerar_hash(senha):
        return False, "Senha incorreta."

    sb.table("usuarios").update(
        {"ultimo_acesso": datetime.now(timezone.utc).isoformat()}
    ).eq("id", usuario["id"]).execute()

    return True, usuario

if "usuario_logado" not in st.session_state:
    st.session_state["usuario_logado"] = None
cookie_manager = stx.CookieManager(key="gestor_cookies")
# ================= AUTO-LOGIN VIA COOKIE =================
if not st.session_state["usuario_logado"]:
    cookie_auth = cookie_manager.get("gestor_aportes_auth")
    if cookie_auth and "|" in str(cookie_auth):
        email_c, token_c = str(cookie_auth).split("|", 1)
        try:
            resp = (
                conectar_supabase()
                .table("usuarios")
                .select("*")
                .eq("email", email_c)
                .eq("status", "ativo")
                .execute()
            )
            if resp.data:
                u_cookie = resp.data[0]
                token_esperado = gerar_hash(f"{u_cookie['email']}:{u_cookie['senha_hash']}")
                if token_c == token_esperado:
                    st.session_state["usuario_logado"] = u_cookie
                    link_salvo = (u_cookie.get("link_planilha") or "").strip()
                    if link_salvo:
                        m_id = re.search(r"/d/([a-zA-Z0-9-_]+)", link_salvo)
                        st.session_state["spreadsheet_id"] = m_id.group(1) if m_id else link_salvo
                    else:
                        st.session_state["spreadsheet_id"] = ""
        except Exception:
            pass
# =========================================================
def cadastrar_novo_usuario(nome: str, email: str, senha: str):
    sb = conectar_supabase()
    email_limpo = email.strip().lower()
    nome_limpo = nome.strip()
    senha_limpa = senha.strip()

    existente = (
        sb.table("usuarios")
        .select("id")
        .eq("email", email_limpo)
        .limit(1)
        .execute()
    )
    if existente.data:
        return False, "Este e-mail já está cadastrado. Use a aba 'Entrar' para acessar."

    payload_base = {
        "nome": nome_limpo,
        "email": email_limpo,
        "senha_hash": gerar_hash(senha_limpa),
        "status": "ativo",
        "link_planilha": None,
        "ultimo_acesso": datetime.now(timezone.utc).isoformat(),
    }

    try:
        payload_com_plano = dict(payload_base)
        payload_com_plano["plano"] = "gratuito"
        resp = sb.table("usuarios").insert(payload_com_plano).execute()
    except Exception:
        try:
            resp = sb.table("usuarios").insert(payload_base).execute()
        except Exception as e:
            return False, f"Não foi possível concluir o cadastro: {e}"

    if resp.data:
        return True, resp.data[0]
    return False, "Erro inesperado ao criar a conta. Tente novamente."


if not st.session_state["usuario_logado"]:
    col_e, col_centro, col_d = st.columns([1, 2, 1])
    with col_centro:
        st.markdown("## 📈 Gestor Inteligente de Aportes")
        st.caption("Organize sua carteira e simule seus aportes com precisão matemática.")

        aba_entrar, aba_criar = st.tabs(["🔑 Entrar", "✨ Criar Conta"])

        with aba_entrar:
            with st.form("form_login"):
                email_in = st.text_input("E-mail")
                senha_in = st.text_input("Senha", type="password")
                entrar = st.form_submit_button("Entrar", type="primary", use_container_width=True)

                if entrar:
                    if not email_in or not senha_in:
                        st.warning("Preencha e-mail e senha.")
                    else:
                        ok, resultado = verificar_login(email_in, senha_in)
                        if ok:
                            st.session_state["usuario_logado"] = resultado
                            link_salvo = (resultado.get("link_planilha") or "").strip()
                            if link_salvo:
                                m_id = re.search(r"/d/([a-zA-Z0-9-_]+)", link_salvo)
                                st.session_state["spreadsheet_id"] = m_id.group(1) if m_id else link_salvo
                            else:
                                st.session_state["spreadsheet_id"] = ""
                            token_auth = gerar_hash(f"{resultado['email']}:{resultado['senha_hash']}")
                            expira_em = dt.datetime.now() + dt.timedelta(days=30)
                            cookie_manager.set(
                                "gestor_aportes_auth",
                                f"{resultado['email']}|{token_auth}",
                                expires_at=expira_em,
                            )
                            time.sleep(0.5)
                            st.rerun()
                        else:
                            st.error(resultado)

        with aba_criar:
            st.caption("Crie sua conta gratuita em segundos para conectar sua carteira.")
            with st.form("form_criar_conta"):
                nome_cad = st.text_input("Nome completo")
                email_cad = st.text_input("Seu melhor e-mail")
                senha_cad = st.text_input("Crie uma senha (mín. 6 caracteres)", type="password")
                conf_senha_cad = st.text_input("Confirmar senha", type="password")
                criar_conta = st.form_submit_button("✨ Criar Conta", type="primary", use_container_width=True)

                if criar_conta:
                    if not nome_cad.strip() or not email_cad.strip() or not senha_cad.strip() or not conf_senha_cad.strip():
                        st.warning("Preencha todos os campos para criar sua conta.")
                    elif "@" not in email_cad or "." not in email_cad:
                        st.warning("Informe um endereço de e-mail válido.")
                    elif len(senha_cad.strip()) < 6:
                        st.warning("A senha deve ter pelo menos 6 caracteres.")
                    elif senha_cad.strip() != conf_senha_cad.strip():
                        st.error("A senha e a confirmação não conferem.")
                    else:
                        ok_cad, res_cad = cadastrar_novo_usuario(nome_cad, email_cad, senha_cad)
                        if ok_cad:
                            st.session_state["usuario_logado"] = res_cad
                            st.session_state["spreadsheet_id"] = ""
                            token_auth = gerar_hash(f"{res_cad['email']}:{res_cad['senha_hash']}")
                            expira_em = dt.datetime.now() + dt.timedelta(days=30)
                            cookie_manager.set(
                                "gestor_aportes_auth",
                                f"{res_cad['email']}|{token_auth}",
                                expires_at=expira_em,
                            )
                            st.success("🎉 Conta criada com sucesso! Entrando no aplicativo...")
                            time.sleep(0.6)
                            st.rerun()
                        else:
                            st.error(res_cad)

        st.caption(
            "ℹ️ Ferramenta educacional de organização e rebalanceamento matemático. "
            "Não constitui recomendação de investimento (CVM)."
        )
    st.stop()

ADMIN_EMAIL = "phlaurentinoadv@gmail.com"
eh_admin = st.session_state["usuario_logado"].get("email", "").lower() == ADMIN_EMAIL
sidebar_aporte = st.sidebar.container()
sidebar_alertas = st.sidebar.container()
sidebar_controles = st.sidebar.container()
st.markdown(
    """
    <style>
    [data-testid="stSidebar"] [data-testid="stExpander"] summary {
        justify-content: center;
    }
    [data-testid="stSidebar"] [data-testid="stExpander"] summary p {
        text-align: center;
    }
    [data-testid="stSidebar"] button p {
        text-align: center;
        width: 100%;
    }
    </style>
    """,
    unsafe_allow_html=True,
)
plano_usuario = str(
    st.session_state["usuario_logado"].get("plano") or ("premium" if eh_admin else "gratuito")
).strip().lower()
if plano_usuario not in {"gratuito", "inteligente", "premium"}:
    plano_usuario = "premium" if eh_admin else "gratuito"

mapa_planos_badge = {
    "gratuito": ("🌱 Plano Gratuito", "#94a3b8", "rgba(148, 163, 184, 0.14)"),
    "inteligente": ("⚡ Plano Inteligente", "#38bdf8", "rgba(56, 189, 248, 0.14)"),
    "premium": ("👑 Plano Premium", "#2dd4bf", "rgba(45, 212, 191, 0.16)"),
}
badge_txt, badge_cor, badge_bg = mapa_planos_badge[plano_usuario]

with st.sidebar:
    st.divider()
    st.markdown(
        f'''
        <div style="background:{badge_bg}; border:1px solid {badge_cor}; border-radius:10px;
                    padding:8px 12px; text-align:center; margin-bottom:8px;">
            <div style="color:{badge_cor}; font-weight:700; font-size:0.9rem;">{badge_txt}</div>
            <div style="color:#cbd5e1; font-size:0.75rem; margin-top:2px;">👤 {st.session_state['usuario_logado']['nome']}</div>
        </div>
        ''',
        unsafe_allow_html=True,
    )
    if plano_usuario != "premium":
        with st.expander("⭐ Conhecer Planos / Upgrade"):
            st.markdown(
                "**🌱 Gratuito (R$ 0):** carteira básica e simulação essencial.\n\n"
                "**⚡ Inteligente (R$ 19,90/mês):** Raio-X completo, metas, simulações e alertas.\n\n"
                "**👑 Premium (R$ 39,90/mês):** simulações avançadas, comparativos completos e exportações."
            )
    modo_admin = st.toggle("🔧 Painel Admin") if eh_admin else False

    with st.expander("🔑 Alterar minha senha"):
        with st.form("form_trocar_senha"):
            senha_atual = st.text_input("Senha atual", type="password")
            nova_senha = st.text_input("Nova senha", type="password")
            confirma_senha = st.text_input("Confirmar nova senha", type="password")
            salvar_senha = st.form_submit_button("Salvar nova senha", use_container_width=True)

            if salvar_senha:
                if not senha_atual or not nova_senha or not confirma_senha:
                    st.warning("Preencha todos os campos.")
                elif gerar_hash(senha_atual.strip()) != st.session_state["usuario_logado"]["senha_hash"]:
                    st.error("Senha atual incorreta.")
                elif nova_senha.strip() != confirma_senha.strip():
                    st.error("A nova senha e a confirmação não conferem.")
                elif len(nova_senha.strip()) < 6:
                    st.warning("A nova senha deve ter pelo menos 6 caracteres.")
                else:
                    novo_hash = gerar_hash(nova_senha.strip())
                    conectar_supabase().table("usuarios").update(
                        {"senha_hash": novo_hash}
                    ).eq("id", st.session_state["usuario_logado"]["id"]).execute()
                    st.session_state["usuario_logado"]["senha_hash"] = novo_hash
                    st.success("Senha alterada com sucesso!")

    if st.button("🚪 Sair", use_container_width=True):
        try:
            cookie_manager.delete("gestor_aportes_auth")
        except Exception:
            pass
        st.session_state["usuario_logado"] = None
        st.session_state["spreadsheet_id"] = ""
        time.sleep(0.5)
        st.rerun()
    st.divider()

if eh_admin and modo_admin:
    st.title("🔧 Painel Administrativo")
    sb = conectar_supabase()

    aba_lista, aba_novo = st.tabs(["👥 Usuários Cadastrados", "➕ Novo Usuário"])

    tem_coluna_plano = True
    try:
        dados_usuarios = (
            sb.table("usuarios")
            .select("id, nome, email, status, plano, link_planilha, ultimo_acesso")
            .order("id")
            .execute()
            .data
        )
    except Exception:
        tem_coluna_plano = False
        dados_usuarios = (
            sb.table("usuarios")
            .select("id, nome, email, status, link_planilha, ultimo_acesso")
            .order("id")
            .execute()
            .data
        )
        st.info(
            "💡 Para ativar o controle de planos e promover todos os usuários atuais para Premium no Supabase, "
            "execute uma única vez no **SQL Editor** do Supabase:\n\n"
            "```sql\n"
            "ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS plano text DEFAULT 'gratuito';\n"
            "UPDATE usuarios SET plano = 'premium';\n"
            "```"
        )

    with aba_lista:
        if dados_usuarios:
            df_users = pd.DataFrame(dados_usuarios)
            st.dataframe(df_users, use_container_width=True, hide_index=True)

            if tem_coluna_plano:
                nao_premium = [u for u in dados_usuarios if str(u.get("plano") or "").lower() != "premium"]
                if nao_premium:
                    if st.button(
                        f"👑 Promover todos os {len(dados_usuarios)} usuários cadastrados para Premium",
                        use_container_width=True,
                    ):
                        ids_todos = [u["id"] for u in dados_usuarios]
                        sb.table("usuarios").update({"plano": "premium"}).in_("id", ids_todos).execute()
                        if st.session_state.get("usuario_logado"):
                            st.session_state["usuario_logado"]["plano"] = "premium"
                        st.success("Todos os usuários cadastrados foram atualizados para o plano Premium!")
                        st.rerun()

            st.subheader("Gerenciar Usuário")
            opcoes = {f"{u['nome']} ({u['email']})": u for u in dados_usuarios}
            escolha = st.selectbox("Selecione o usuário", list(opcoes.keys()))
            u_sel = opcoes[escolha]

            with st.form("form_editar_usuario"):
                novo_status = st.selectbox(
                    "Status",
                    ["ativo", "bloqueado"],
                    index=0 if u_sel["status"] == "ativo" else 1,
                )
                planos_lista = ["gratuito", "inteligente", "premium"]
                plano_atual_u = str(u_sel.get("plano") or "gratuito").lower()
                idx_p = planos_lista.index(plano_atual_u) if plano_atual_u in planos_lista else 0
                novo_plano = st.selectbox(
                    "Plano",
                    planos_lista,
                    index=idx_p,
                    disabled=not tem_coluna_plano,
                )
                novo_link = st.text_input(
                    "Link da Planilha (opcional)",
                    value=u_sel.get("link_planilha") or "",
                )
                nova_senha = st.text_input(
                    "Redefinir Senha (deixe em branco para manter a atual)",
                    type="password",
                )
                salvar = st.form_submit_button("💾 Salvar Alterações", type="primary")

                if salvar:
                    payload = {
                        "status": novo_status,
                        "link_planilha": novo_link.strip() or None,
                    }
                    if tem_coluna_plano:
                        payload["plano"] = novo_plano
                    if nova_senha.strip():
                        payload["senha_hash"] = gerar_hash(nova_senha.strip())
                    sb.table("usuarios").update(payload).eq("id", u_sel["id"]).execute()
                    st.success("Usuário atualizado com sucesso!")
                    st.rerun()

    with aba_novo:
        with st.form("form_novo_usuario"):
            nome_novo = st.text_input("Nome")
            email_novo = st.text_input("E-mail")
            senha_nova = st.text_input("Senha inicial", type="password")
            plano_novo = st.selectbox(
                "Plano inicial",
                ["gratuito", "inteligente", "premium"],
                index=0,
                disabled=not tem_coluna_plano,
            )
            link_novo = st.text_input("Link da Planilha (opcional)")
            cadastrar = st.form_submit_button("✅ Cadastrar Usuário", type="primary")

            if cadastrar:
                if not nome_novo or not email_novo or not senha_nova:
                    st.warning("Preencha nome, e-mail e senha.")
                else:
                    try:
                        payload_novo = {
                            "nome": nome_novo.strip(),
                            "email": email_novo.strip().lower(),
                            "senha_hash": gerar_hash(senha_nova.strip()),
                            "status": "ativo",
                            "link_planilha": link_novo.strip() or None,
                        }
                        if tem_coluna_plano:
                            payload_novo["plano"] = plano_novo
                        sb.table("usuarios").insert(payload_novo).execute()
                        st.success(f"Usuário {nome_novo} cadastrado com sucesso!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Erro ao cadastrar (verifique se o e-mail já existe): {e}")

    st.stop()
# ===============================================================

st.markdown(
    """
    <style>
    /* === TEMA DASHBOARD FINANCEIRO NEON === */
    .stApp {
        background-color: #070d19;
        color: #f8fafc;
    }

    /* Cards de Métricas Neon */
    div[data-testid="stMetric"] {
        background: linear-gradient(145deg, #111b2e 0%, #0b1324 100%) !important;
        border: 1px solid rgba(45, 212, 191, 0.25) !important;
        border-left: 4px solid #2dd4bf !important;
        border-radius: 14px !important;
        padding: 14px 16px !important;
        box-shadow: 0 4px 18px rgba(0, 0, 0, 0.35);
    }
    div[data-testid="stMetric"] label,
    div[data-testid="stMetric"] [data-testid="stMetricLabel"] {
        color: #94a3b8 !important;
        font-weight: 600 !important;
    }
    div[data-testid="stMetric"] [data-testid="stMetricValue"] {
        color: #f8fafc !important;
        font-weight: 700 !important;
    }

    /* Botão primário em Verde Neon */
    .stButton > button[kind="primary"] {
        background: linear-gradient(90deg, #10b981 0%, #2dd4bf 100%) !important;
        color: #06281e !important;
        border: none !important;
        font-weight: 700 !important;
        border-radius: 10px !important;
    }
    .stButton > button[kind="primary"]:hover {
        filter: brightness(1.08);
        color: #06281e !important;
    }

    /* Expanders (Caixas expansíveis) com borda Neon sutil */
    div[data-testid="stExpander"] {
        border: 1px solid rgba(45, 212, 191, 0.22) !important;
        border-radius: 12px !important;
        background-color: #0f172a !important;
    }

    /* Abas estilizadas com destaque Neon */
    button[data-baseweb="tab"][aria-selected="true"] {
        color: #2dd4bf !important;
        border-bottom-color: #2dd4bf !important;
        font-weight: 700 !important;
    }

    /* Harmonia Neon em Sliders, Checkboxes e Radio Buttons */
    div[data-testid="stSlider"] div[role="slider"] {
        background-color: #2dd4bf !important;
        border-color: #2dd4bf !important;
    }
    div[data-testid="stSlider"] [data-testid="stThumbValue"] {
        color: #2dd4bf !important;
    }
    div[data-testid="stCheckbox"] label span[data-baseweb="checkbox"] {
        accent-color: #2dd4bf !important;
    }

    /* Remove setinhas decorativas (↑) dos cards de resumo patrimonial (mantendo nos cards de mercado do topo) */
    div[data-testid="stHorizontalBlock"]:not(:first-of-type) [data-testid="stMetricDelta"] svg {
        display: none !important;
    }

/* Compacta os 3 cards de mercado do cabeçalho (Dólar, Ibovespa, CDI) */
    div[data-testid="stHorizontalBlock"]:first-of-type div[data-testid="stMetric"] {
        padding: 8px 12px !important;
        border-left-width: 4px !important;
    }
    div[data-testid="stHorizontalBlock"]:first-of-type div[data-testid="stMetric"] [data-testid="stMetricLabel"] p {
        font-size: 0.78rem !important;
    }
    div[data-testid="stHorizontalBlock"]:first-of-type div[data-testid="stMetric"] [data-testid="stMetricValue"] {
        font-size: 1.25rem !important;
        line-height: 1.15 !important;
    }
    div[data-testid="stHorizontalBlock"]:first-of-type div[data-testid="stMetric"] [data-testid="stMetricDelta"] {
        font-size: 0.72rem !important;
    }

    /* Destaca e aumenta os botões de filtro de Classes de Ativos */
    div[data-testid="stRadio"] > label p {
        font-size: 1.02rem !important;
        font-weight: 700 !important;
        color: #2dd4bf !important;
    }
    div[data-testid="stRadio"] div[role="radiogroup"] {
        gap: 10px !important;
        padding-top: 4px;
    }
    div[data-testid="stRadio"] div[role="radiogroup"] label {
        background-color: #0f172a !important;
        border: 1px solid rgba(45, 212, 191, 0.30) !important;
        border-radius: 10px !important;
        padding: 8px 14px !important;
        transition: all 0.2s ease;
    }
    div[data-testid="stRadio"] div[role="radiogroup"] label:hover {
        border-color: #2dd4bf !important;
    }
    div[data-testid="stRadio"] div[role="radiogroup"] label p {
        font-size: 0.95rem !important;
        font-weight: 600 !important;
        color: #f8fafc !important;
    }
    /* === AJUSTES ESPECÍFICOS PARA IPHONE E TELAS PEQUENAS === */
    @media (max-width: 768px) {
        /* Reduz margens laterais desperdiçadas no iPhone */
        .block-container {
            padding-top: 2.2rem !important;
            padding-left: 0.85rem !important;
            padding-right: 0.85rem !important;
            padding-bottom: 2rem !important;
        }

        /* Ajusta tamanho dos títulos para não quebrar feio no celular */
        h1 {
            font-size: 1.55rem !important;
            line-height: 1.2 !important;
        }
        h2, h3 {
            font-size: 1.2rem !important;
        }

        /* Faz as abas deslizarem horizontalmente com o dedo sem empilhar */
        div[data-baseweb="tab-list"] {
            overflow-x: auto !important;
            white-space: nowrap !important;
            flex-wrap: nowrap !important;
            -webkit-overflow-scrolling: touch;
            gap: 6px;
            padding-bottom: 4px;
        }
        button[data-baseweb="tab"] {
            font-size: 0.85rem !important;
            padding: 6px 10px !important;
            flex-shrink: 0 !important;
        }

        /* Compacta os cards de métricas no iPhone */
        div[data-testid="stMetric"] {
            padding: 10px 12px !important;
            margin-bottom: 8px !important;
        }
        div[data-testid="stMetric"] [data-testid="stMetricValue"] {
            font-size: 1.35rem !important;
        }

        /* Evita zoom automático do Safari/iOS ao clicar em campos de texto/número */
        input, select, textarea {
            font-size: 16px !important;
        }

        /* Garante que tabelas rolem suavemente para os lados sem cortar a tela */
        div[data-testid="stDataFrame"], div[data-testid="stTable"] {
            overflow-x: auto !important;
            -webkit-overflow-scrolling: touch;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown('<meta name="google" content="notranslate">', unsafe_allow_html=True)

if "ocultar_valores" not in st.session_state:
    st.session_state.ocultar_valores = False

if "spreadsheet_id" not in st.session_state:
    st.session_state.spreadsheet_id = st.query_params.get("id", "").strip()

if "modo_b3_direto" not in st.session_state:
    st.session_state.modo_b3_direto = False

WORKSHEET_PATRIMONIO = "PATRIMONIO"
WORKSHEET_ALERTAS = "Alerta de Preços"

CLASSES_VALIDAS = [
    "AÇÕES", "ACOES", "FUNDOS", "FIIS", "FII", "STOCKS", "REITS",
    "ETF EUA", "RENDA FIXA", "OUTROS", "CX BRASIL", "CX EXTERIOR"
]

SETORES_CONHECIDOS = {
    "ITUB3": "Bancos", "ITUB4": "Bancos", "ABCB4": "Bancos", "BBAS3": "Bancos",
    "BBDC3": "Bancos", "BBDC4": "Bancos", "SANB11": "Bancos", "BRSR6": "Bancos",
    "ITSA4": "Holding / Bancos",
    "EGIE3": "Energia Elétrica", "TAEE11": "Energia Elétrica", "CPLE6": "Energia Elétrica",
    "TRPL4": "Energia Elétrica", "CMIG4": "Energia Elétrica", "ENGI11": "Energia Elétrica",
    "SAPR11": "Saneamento", "SBSP3": "Saneamento", "CSMG3": "Saneamento",
    "VALE3": "Commodities (Mineração)", "PETR4": "Commodities (Petróleo)",
    "PETR3": "Commodities (Petróleo)", "PRIO3": "Commodities (Petróleo)",
    "SUZB3": "Commodities (Papel/Celulose)", "KLBN11": "Commodities (Papel/Celulose)",
    "GGBR4": "Commodities (Siderurgia)", "CSNA3": "Commodities (Siderurgia)",
    "FRAS3": "Indústria / Autopeças", "WEGE3": "Indústria / Bens de Capital",
    "GRND3": "Consumo / Calçados", "ABEV3": "Consumo / Bebidas", "CMIN3": "Commodities (Mineração)",
    "SYNE3": "Propriedades / Shoppings", "MULT3": "Shoppings", "IGTI11": "Shoppings",
    "BBSE3": "Seguros", "CXSE3": "Seguros", "PSSA3": "Seguros",
    "B3SA3": "Serviços Financeiros", "VIVT3": "Telecomunicações",
    "KO": "Consumo / Bebidas", "PEP": "Consumo / Alimentos", "PG": "Consumo Básico",
    "JNJ": "Saúde / Farmacêutica", "AAPL": "Tecnologia", "MSFT": "Tecnologia",
    "GOOGL": "Tecnologia", "NVDA": "Tecnologia / Semicondutores",
    "ENPH": "Energia Solar / Tecnologia",
    "PLD": "Logística / Galpões", "STAG": "Logística / Galpões",
    "O": "Varejo / Renda Mensal", "AMT": "Torres / Infraestrutura",
    "HGLG11": "FII Logística", "XPLG11": "FII Logística", "BTLG11": "FII Logística",
    "KNRI11": "FII Híbrido", "MXRF11": "FII Papel", "KNCR11": "FII Papel",
    "HGRU11": "FII Renda Urbana", "VISC11": "FII Shoppings", "XPML11": "FII Shoppings",
    "RBRY11": "FII Papel", "VILG11": "FII Logística",
    "ABCP11": "FII Shoppings", "PMLL11": "FII Shoppings", "GGRC11": "FII Logística", "BTHF11": "FII Multiestratégia",
    "IVVB11": "ETF S&P 500", "VOO": "ETF S&P 500", "QQQ": "ETF Tecnologia (Nasdaq)",
}


def extrair_id_planilha(texto: str) -> str:
    texto = texto.strip()
    match = re.search(r"/d/([a-zA-Z0-9-_]+)", texto)
    if match:
        return match.group(1)
    return texto


def obter_credenciais():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    if "gcp_service_account" in st.secrets:
        return Credentials.from_service_account_info(
            dict(st.secrets["gcp_service_account"]), scopes=scopes
        )
    return Credentials.from_service_account_file("credenciais.json", scopes=scopes)


def obter_email_robo() -> str:
    if "gcp_service_account" in st.secrets:
        return st.secrets["gcp_service_account"].get("client_email", "")
    return ""


def parse_numero(valor) -> float:
    if valor is None:
        return 0.0
    if isinstance(valor, (int, float)):
        return 0.0 if pd.isna(valor) else float(valor)
    texto = str(valor).strip()
    if not texto or texto in {"-", "nan", "None"}:
        return 0.0
    limpo = re.sub(r"[R$US$\s%]", "", texto)
    if "," in limpo and "." in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return 0.0


def fmt_brl(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_usd(valor: float) -> str:
    return f"US$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_pts(valor: float) -> str:
    return f"{valor:,.0f} pts".replace(",", ".")


# --- Dados de Mercado em Tempo Real (IBOV, Dólar, CDI/Selic) ---
@st.cache_data(ttl=900)
def obter_serie_cdi_bcb(dias_atras: int = 1900) -> pd.Series:
    """Busca a taxa diária oficial do CDI (Série 12 do Banco Central) e calcula o fator acumulado."""
    try:
        from datetime import datetime, timedelta
        data_fim = datetime.now().strftime("%d/%m/%Y")
        data_ini = (datetime.now() - timedelta(days=dias_atras)).strftime("%d/%m/%Y")
        url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json&dataInicial={data_ini}&dataFinal={data_fim}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            dados = json.loads(resp.read().decode())
        if not dados:
            return pd.Series(dtype=float)
        df_cdi = pd.DataFrame(dados)
        df_cdi["data"] = pd.to_datetime(df_cdi["data"], format="%d/%m/%Y")
        df_cdi["taxa_diaria"] = df_cdi["valor"].astype(float) / 100.0
        df_cdi = df_cdi.sort_values("data").set_index("data")
        return df_cdi["taxa_diaria"]
    except Exception:
        return pd.Series(dtype=float)


def ticker_para_yahoo(ativo: str, classe: str) -> str:
    tk = ativo.upper().strip()
    if classe in {"STOCKS", "REITS", "ETF EUA"}:
        return tk
    if re.match(r"^[A-Z]{4}\d{1,2}$", tk):
        return f"{tk}.SA"
    return ""


@st.cache_data(ttl=3600)
def obter_historico_comparativo(periodo: str, tickers_pesos: tuple, pct_cdi: float = 100.0) -> pd.DataFrame:
    mapa_periodos = {
        "1D": ("5d", "15m", 10),
        "5D (1 Semana)": ("5d", "1h", 15),
        "1 Mês": ("1mo", "1d", 45),
        "6 Meses": ("6mo", "1d", 200),
        "1 Ano": ("1y", "1d", 380),
        "5 Anos": ("5y", "1wk", 1850),
        "10 Anos": ("10y", "1mo", 3700),
        "Máximo": ("max", "1mo", 7500),
    }
    yf_period, yf_interval, dias_bcb = mapa_periodos.get(periodo, ("6mo", "1d", 200))

    # 1. Busca Ibovespa
    try:
        ibov_df = yf.download("^BVSP", period=yf_period, interval=yf_interval, progress=False, auto_adjust=True)
        if isinstance(ibov_df.columns, pd.MultiIndex):
            ibov_serie = ibov_df["Close"].iloc[:, 0]
        else:
            ibov_serie = ibov_df["Close"]
        ibov_serie = ibov_serie.dropna()
        if getattr(ibov_serie.index, "tz", None) is not None:
            ibov_serie.index = ibov_serie.index.tz_localize(None)
        if periodo == "1D" and len(ibov_serie) > 0:
            ultimo_dia = ibov_serie.index[-1].date()
            ibov_serie = ibov_serie[ibov_serie.index.date == ultimo_dia]
    except Exception:
        ibov_serie = pd.Series(dtype=float)

    if ibov_serie.empty:
        return pd.DataFrame()

    idx_ref = ibov_serie.index
    df_res = pd.DataFrame(index=idx_ref)
    df_res["Ibovespa (%)"] = ((ibov_serie / ibov_serie.iloc[0]) - 1.0) * 100.0

    # 2. Busca Carteira Ponderada
    if tickers_pesos:
        lista_tks = [t for t, _ in tickers_pesos]
        pesos_map = {t: p for t, p in tickers_pesos}
        try:
            hist_ativos = yf.download(lista_tks, period=yf_period, interval=yf_interval, progress=False, auto_adjust=True)
            if isinstance(hist_ativos.columns, pd.MultiIndex):
                closes = hist_ativos["Close"]
            else:
                closes = hist_ativos[["Close"]].rename(columns={"Close": lista_tks[0]})

            if getattr(closes.index, "tz", None) is not None:
                closes.index = closes.index.tz_localize(None)

            closes = closes.reindex(idx_ref).ffill().bfill()

            soma_ponderada = pd.Series(0.0, index=idx_ref)
            peso_valido_total = 0.0
            for tk, peso in pesos_map.items():
                if tk in closes.columns and closes[tk].notna().any():
                    serie_tk = closes[tk].dropna()
                    if not serie_tk.empty and serie_tk.iloc[0] > 0:
                        ret_tk = (closes[tk] / closes[tk].iloc[0]) - 1.0
                        soma_ponderada = soma_ponderada.add(ret_tk.fillna(0.0) * peso, fill_value=0.0)
                        peso_valido_total += peso

            if peso_valido_total > 0:
                df_res["Minha Carteira (%)"] = (soma_ponderada / peso_valido_total) * 100.0
        except Exception:
            pass

    # 3. Busca CDI Diário do Banco Central em fatias de até 5 anos para evitar bloqueio da API
    try:
        dt_fim = pd.Timestamp.now().normalize()
        dt_inicio_total = min(idx_ref[0].normalize(), dt_fim - pd.Timedelta(days=dias_bcb))
        partes_cdi = []
        cursor_ini = dt_inicio_total

        while cursor_ini <= dt_fim:
            cursor_fim = min(cursor_ini + pd.Timedelta(days=1800), dt_fim)
            url_bcb = (
                f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados?formato=json"
                f"&dataInicial={cursor_ini.strftime('%d/%m/%Y')}&dataFinal={cursor_fim.strftime('%d/%m/%Y')}"
            )
            req = urllib.request.Request(url_bcb, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                dados_bcb = json.loads(resp.read().decode("utf-8"))
            if dados_bcb:
                partes_cdi.append(pd.DataFrame(dados_bcb))
            cursor_ini = cursor_fim + pd.Timedelta(days=1)

        if partes_cdi:
            df_cdi = pd.concat(partes_cdi, ignore_index=True).drop_duplicates(subset=["data"])
            df_cdi["data"] = pd.to_datetime(df_cdi["data"], format="%d/%m/%Y")
            df_cdi["fator"] = 1.0 + (df_cdi["valor"].astype(float) / 100.0) * (pct_cdi / 100.0)
            df_cdi = df_cdi.set_index("data").sort_index()

            cdi_alinhado = df_cdi["fator"].reindex(idx_ref.normalize(), fill_value=1.0)
            if len(cdi_alinhado) > 0:
                cdi_alinhado.iloc[0] = 1.0
            cdi_acum = (cdi_alinhado.cumprod() - 1.0) * 100.0
            df_res[f"CDI / CDB ({pct_cdi:.0f}%)"] = cdi_acum.values
    except Exception:
        pass

    return df_res
    # 2. Histórico da Carteira (Backtest ponderado pelos ativos atuais)
    try:
        series_ativos = {}
        pesos_validos = {}
        for tk_yf, peso in tickers_pesos:
            if not tk_yf or peso <= 0:
                continue
            h_at = yf.Ticker(tk_yf).history(period=yf_period, interval=yf_interval)
            if not h_at.empty and len(h_at) >= 2:
                s_at = h_at["Close"].dropna()
                s_at.index = pd.to_datetime(s_at.index).tz_localize(None)
                base_at = float(s_at.iloc[0])
                if base_at > 0:
                    series_ativos[tk_yf] = ((s_at / base_at) - 1.0) * 100.0
                    pesos_validos[tk_yf] = peso

        if series_ativos:
            df_ativos = pd.DataFrame(series_ativos).reindex(df_res.index).ffill().bfill()
            soma_p = sum(pesos_validos.values())
            carteira_serie = sum(df_ativos[tk] * (pesos_validos[tk] / soma_p) for tk in series_ativos)
            df_res["Minha Carteira (%)"] = carteira_serie
    except Exception:
        pass

    # 3. Histórico do CDI / CDB (Banco Central)
    try:
        s_cdi = obter_serie_cdi_bcb(dias_atras=dias_bcb)
        if not s_cdi.empty:
            datas_norm = df_res.index.normalize()
            datas_unicas = sorted(datas_norm.unique())
            if len(datas_unicas) >= 2:
                s_cdi_filtrada = s_cdi[(s_cdi.index >= datas_unicas[0]) & (s_cdi.index <= datas_unicas[-1])]
                if not s_cdi_filtrada.empty:
                    fator_acum = (1.0 + s_cdi_filtrada * (pct_cdi / 100.0)).cumprod()
                    fator_acum = (fator_acum / float(fator_acum.iloc[0]) - 1.0) * 100.0
                    mapa_dia = fator_acum.reindex(datas_unicas).ffill().fillna(0.0)
                    df_res[f"CDI / CDB ({pct_cdi:.0f}%)"] = [float(mapa_dia.loc[d]) for d in datas_norm]
    except Exception:
        pass

    return df_res
@st.cache_data(ttl=86400)
def obter_fundamentos_b3() -> dict:
    """Busca indicadores fundamentalistas, Graham, Bazin, Margem Líquida e Vacância no Fundamentus (cache 24h)."""
    import io
    import math

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    dados = {}

    def _limpar_num(val):
        if pd.isna(val):
            return None
        if isinstance(val, (int, float)):
            return float(val)
        s = str(val).replace("%", "").replace(".", "").replace(",", ".").strip()
        try:
            return float(s)
        except Exception:
            return None

    # 1. Ações (P/L, P/VP, DY, ROE, Margem Líquida, Graham e Bazin)
    try:
        req = urllib.request.Request("https://www.fundamentus.com.br/resultado.php", headers=headers)
        with urllib.request.urlopen(req, timeout=12) as resp:
            html_acoes = resp.read().decode("iso-8859-1", errors="ignore")
        df_ac = pd.read_html(io.StringIO(html_acoes), decimal=",", thousands=".")[0]

        for _, row in df_ac.iterrows():
            tk = str(row.get("Papel", "")).strip().upper()
            if not tk:
                continue

            cot = _limpar_num(row.get("Cotação"))
            pl = _limpar_num(row.get("P/L"))
            pvp = _limpar_num(row.get("P/VP"))
            dy = _limpar_num(row.get("Div.Yield"))
            roe = _limpar_num(row.get("ROE"))
            mrg_liq = _limpar_num(row.get("Mrg. Líq."))

            # Preço Teto (Método Bazin - meta de 6% a.a.)
            bazin = (cot * (dy / 100.0) / 0.06) if (cot and dy and cot > 0 and dy > 0) else None

            # Preço Justo (Fórmula de Graham: sqrt(22.5 * LPA * VPA))
            graham = None
            if cot and pl and pvp and cot > 0 and pl > 0 and pvp > 0:
                lpa = cot / pl
                vpa = cot / pvp
                graham = math.sqrt(22.5 * lpa * vpa)

            dados[tk] = {
                "Tipo": "Ação",
                "Cotação": cot,
                "P/L": pl,
                "P/VP": pvp,
                "DY (%)": dy,
                "ROE (%)": roe,
                "Margem Líq. (%)": mrg_liq,
                "Vacância (%)": None,
                "Preço Teto (Bazin)": bazin,
                "Preço Justo (Graham)": graham,
            }
    except Exception:
        pass

    # 2. FIIs (P/VP, DY, Vacância Média e Bazin)
    try:
        req = urllib.request.Request("https://www.fundamentus.com.br/fii_resultado.php", headers=headers)
        with urllib.request.urlopen(req, timeout=12) as resp:
            html_fii = resp.read().decode("iso-8859-1", errors="ignore")
        df_fii = pd.read_html(io.StringIO(html_fii), decimal=",", thousands=".")[0]

        for _, row in df_fii.iterrows():
            tk = str(row.get("Papel", "")).strip().upper()
            if not tk:
                continue

            cot = _limpar_num(row.get("Cotação"))
            pvp = _limpar_num(row.get("P/VP"))
            dy = _limpar_num(row.get("Dividend Yield"))
            vacancia = _limpar_num(row.get("Vacância Média"))

            dados[tk] = {
                "Tipo": "FII",
                "Cotação": cot,
                "P/L": None,
                "P/VP": pvp,
                "DY (%)": dy,
                "ROE (%)": None,
                "Margem Líq. (%)": None,
                "Vacância (%)": vacancia,
                "Preço Teto (Bazin)": None,
                "Preço Justo (Graham)": None,
            }
    except Exception:
        pass

    return dados
    # 2. Fundos Imobiliários - FIIs (P/VP, DY)
    try:
        req = urllib.request.Request("https://www.fundamentus.com.br/fii_resultado.php", headers=headers)
        with urllib.request.urlopen(req, timeout=12) as resp:
            html_fii = resp.read().decode("iso-8859-1", errors="ignore")
        df_fii = pd.read_html(io.StringIO(html_fii), decimal=",", thousands=".")[0]
        for _, row in df_fii.iterrows():
            tk = str(row.get("Papel", "")).strip().upper()
            if tk:
                dados[tk] = {
                    "Tipo": "FII",
                    "P/L": None,
                    "P/VP": _limpar_num(row.get("P/VP")),
                    "DY (%)": _limpar_num(row.get("Dividend Yield")),
                    "ROE (%)": None,
                }
    except Exception:
        pass

    return dados
@st.cache_data(ttl=86400)
def obter_dy_internacional(tickers_eua: tuple, descontar_ir_eua: bool = True) -> dict:
    """Calcula o DY (12m) em % de Stocks, REITs e ETFs dos EUA via Yahoo Finance (cache 24h)."""
    resultado = {}
    fator_liquido = 0.70 if descontar_ir_eua else 1.0

    for tk in tickers_eua:
        tk_limpo = str(tk).strip().upper()
        if not tk_limpo:
            continue
        try:
            ativo_yf = yf.Ticker(tk_limpo)
            divs = ativo_yf.dividends
            if divs is None or divs.empty:
                continue

            limite_12m = pd.Timestamp.now(tz=divs.index.tz) - pd.DateOffset(months=12)
            soma_divs_12m = float(divs[divs.index >= limite_12m].sum())
            if soma_divs_12m <= 0:
                continue

            hist = ativo_yf.history(period="5d")
            if hist.empty:
                continue
            preco_atual = float(hist["Close"].iloc[-1])
            if preco_atual > 0:
                dy_pct = (soma_divs_12m / preco_atual) * 100.0 * fator_liquido
                resultado[tk_limpo] = round(dy_pct, 2)
        except Exception:
            continue

    return resultado


@st.cache_data(ttl=86400)
def obter_agenda_proventos(lista_ativos: tuple) -> list:
    """Busca meses de pagamento e último provento (Data-Com) via yfinance (cache 24h)."""
    meses_pt = {
        1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun",
        7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez"
    }
    resultados = []

    for tk_orig, classe in lista_ativos:
        tk_limpo = str(tk_orig).strip().upper()
        if not tk_limpo or "RENDA FIXA" in str(classe).upper():
            continue

        # Adiciona .SA automaticamente para ativos da B3 (Ações e FIIs)
        eh_b3 = any(c in str(classe).upper() for c in ["AÇÕES", "ACOES", "FUNDOS", "FII"])
        tk_yf = f"{tk_limpo}.SA" if (eh_b3 and not tk_limpo.endswith(".SA")) else tk_limpo

        try:
            divs = yf.Ticker(tk_yf).dividends
            if divs is None or divs.empty:
                continue

            limite_12m = pd.Timestamp.now(tz=divs.index.tz) - pd.DateOffset(months=12)
            divs_12m = divs[divs.index >= limite_12m]

            if divs_12m.empty:
                continue

            meses_unicos = sorted(divs_12m.index.month.unique())
            if len(meses_unicos) >= 10:
                freq_txt = "Mensal (todo mês)"
            else:
                freq_txt = ", ".join(meses_pt[m] for m in meses_unicos)

            ultima_data = divs_12m.index[-1]
            ultimo_val = float(divs_12m.iloc[-1])
            moeda = "R$" if tk_yf.endswith(".SA") else "US$"

            resultados.append({
                "Ativo": tk_limpo,
                "Classe": classe,
                "Meses de Pagamento": freq_txt,
                "Última Data-Com": ultima_data.strftime("%d/%m/%Y"),
                "Último Valor": f"{moeda} {ultimo_val:.4f}",
            })
        except Exception:
            continue

    return resultados
@st.cache_data(ttl=86400)
def obter_ipca_periodo(dias: int = 365) -> float:
    """Busca o IPCA acumulado no período (em %) direto da API do Banco Central (série 433)."""
    try:
        from datetime import datetime, timedelta
        import json

        dt_fim = datetime.now()
        dt_ini = dt_fim - timedelta(days=max(dias, 35))
        url = (
            "https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados"
            f"?formato=json&dataInicial={dt_ini.strftime('%d/%m/%Y')}&dataFinal={dt_fim.strftime('%d/%m/%Y')}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            dados = json.loads(resp.read().decode("utf-8"))

        fator = 1.0
        for item in dados:
            fator *= 1.0 + (float(item["valor"]) / 100.0)
        return (fator - 1.0) * 100.0
    except Exception:
        return 4.5  # Fallback conservador anual caso a API do BCB oscile

@st.cache_data(ttl=600)
def obter_indicadores_mercado():
    dados = {
        "dolar_val": 0.0, "dolar_var": 0.0,
        "ibov_val": 0.0, "ibov_var": 0.0,
        "cdi_12m": 0.0, "selic_meta": 0.0,
    }
    try:
        tk_ibov = yf.Ticker("^BVSP").history(period="5d")
        if len(tk_ibov) >= 2:
            atual = float(tk_ibov["Close"].iloc[-1])
            ant = float(tk_ibov["Close"].iloc[-2])
            dados["ibov_val"] = atual
            dados["ibov_var"] = ((atual - ant) / ant) * 100
        elif len(tk_ibov) == 1:
            dados["ibov_val"] = float(tk_ibov["Close"].iloc[-1])
    except Exception:
        pass

    try:
        tk_usd = yf.Ticker("BRL=X").history(period="5d")
        if len(tk_usd) >= 2:
            atual = float(tk_usd["Close"].iloc[-1])
            ant = float(tk_usd["Close"].iloc[-2])
            dados["dolar_val"] = atual
            dados["dolar_var"] = ((atual - ant) / ant) * 100
        elif len(tk_usd) == 1:
            dados["dolar_val"] = float(tk_usd["Close"].iloc[-1])
    except Exception:
        pass

    # Busca Selic Meta e CDI acumulado 12m direto da API oficial do Banco Central (SGS)
    try:
        url_selic = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados/ultimos/1?formato=json"
        req = urllib.request.Request(url_selic, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            res_selic = json.loads(resp.read().decode())
            if res_selic:
                dados["selic_meta"] = float(res_selic[0]["valor"])
    except Exception:
        pass

    try:
        url_cdi = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.4391/dados/ultimos/12?formato=json"
        req = urllib.request.Request(url_cdi, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            res_cdi = json.loads(resp.read().decode())
            if res_cdi:
                fator = 1.0
                for m in res_cdi:
                    fator *= (1.0 + float(m["valor"]) / 100.0)
                dados["cdi_12m"] = (fator - 1.0) * 100.0
    except Exception:
        pass

    return dados

@st.cache_data(ttl=600)
def buscar_noticias_rss(consulta: str, limite: int = 8, dias: int = 7):
    # Adiciona o filtro temporal (when:7d) para trazer apenas matérias da última semana
    query_com_tempo = f"{consulta} when:{dias}d"
    query_encoded = urllib.parse.quote(query_com_tempo)
    url = f"https://news.google.com/rss/search?q={query_encoded}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
    noticias = []
    try:
        feed = feedparser.parse(url)
        # Ordena da notícia mais recente para a mais antiga
        entradas_ordenadas = sorted(
            feed.entries,
            key=lambda e: e.published_parsed if hasattr(e, "published_parsed") and e.published_parsed else (0,),
            reverse=True,
        )
        for entry in entradas_ordenadas[:limite]:
            titulo_limpo = entry.title.rsplit(" - ", 1)[0] if " - " in entry.title else entry.title
            fonte = entry.source.title if hasattr(entry, "source") and hasattr(entry.source, "title") else "Mercado Financeiro"
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                p = entry.published_parsed
                publicado = f"{p.tm_mday:02d}/{p.tm_mon:02d}/{p.tm_year} às {p.tm_hour:02d}:{p.tm_min:02d}"
            else:
                publicado = entry.published[:16] if hasattr(entry, "published") else ""
            noticias.append({
                "titulo": titulo_limpo,
                "fonte": fonte,
                "link": entry.link,
                "data": publicado,
            })
    except Exception:
        pass
    return noticias


def inferir_setor(ativo: str, classe: str, setor_planilha: str = "") -> str:
    if setor_planilha and setor_planilha not in {"-", "0", "0,00"}:
        return setor_planilha
    ticker = ativo.upper().strip()
    if ticker in SETORES_CONHECIDOS:
        return SETORES_CONHECIDOS[ticker]
    if "IPCA" in ticker or "SELIC" in ticker or "TESOURO" in ticker or classe == "RENDA FIXA":
        return "Tesouro Direto / Renda Fixa"
    if classe == "FUNDOS":
        return "Fundo Imobiliário (FII)"
    if classe == "REITS":
        return "Real Estate (EUA)"
    if "ETF" in classe:
        return "Fundo de Índice (ETF)"
    return "Diversos"


def mapear_classe_b3(nome_aba: str, ticker: str) -> str:
    aba = nome_aba.upper()
    tk = ticker.upper()
    if "TESOURO" in aba or "RENDA FIXA" in aba or "TESOURO" in tk:
        return "RENDA FIXA"
    if "FUNDO" in aba or "FII" in aba or (tk.endswith("11") and tk not in {"IVVB11", "BOVA11", "SMAL11", "HASH11", "NASD11"}):
        return "FUNDOS"
    if "ETF" in aba or tk in {"IVVB11", "BOVA11", "SMAL11", "HASH11", "NASD11"}:
        return "ETF BRASIL"
    if "BDR" in aba or tk.endswith("34") or tk.endswith("35"):
        return "BDRS"
    return "AÇÕES"


def traduzir_codigo_b3(ticker: str, raw_prod: str) -> str:
    tk = ticker.upper().strip()
    prod = raw_prod.upper().strip()
    if tk.startswith("BRSTNCNTB"):
        return f"TESOURO IPCA+ ({tk[-4:]})"
    if tk.startswith("BRSTNCNTF"):
        return f"TESOURO PREFIXADO ({tk[-4:]})"
    if tk.startswith("BRSTNCLTN"):
        return f"TESOURO PREFIXADO LTN ({tk[-4:]})"
    if tk.startswith("BRSTNCLF"):
        return f"TESOURO SELIC ({tk[-4:]})"
    if "TESOURO" in prod:
        return prod.split(" - ")[-1].strip() if " - " in prod else prod
    return tk


def ler_excel_b3(arquivo_upload) -> pd.DataFrame:
    excel = pd.ExcelFile(arquivo_upload)
    consolidado = {}

    for aba in excel.sheet_names:
        if any(p in aba.upper() for p in ["OPÇÕES", "OPCOES", "TERMO", "FUTURO", "GARANTIA"]):
            continue

        df_raw = excel.parse(aba, header=None)
        if df_raw.empty:
            continue

        idx_header = None
        for i, row in df_raw.iterrows():
            vals = [str(v).strip().upper() for v in row.values]
            if any("PRODUTO" in v or "CÓDIGO" in v or "CODIGO" in v for v in vals) and any("VALOR" in v or "QUANTIDADE" in v for v in vals):
                idx_header = i
                break

        if idx_header is None:
            continue

        headers = [str(v).strip().upper() for v in df_raw.iloc[idx_header].values]
        col_cod = next((i for i, h in enumerate(headers) if "CÓDIGO" in h or "CODIGO" in h), -1)
        col_prod = next((i for i, h in enumerate(headers) if "PRODUTO" in h), -1)
        col_qtd = next((i for i, h in enumerate(headers) if "QUANTIDADE" in h and "DISPON" not in h and "INDISPON" not in h), -1)
        if col_qtd == -1:
            col_qtd = next((i for i, h in enumerate(headers) if "QUANTIDADE" in h), -1)
        col_preco = next((i for i, h in enumerate(headers) if "FECHAMENTO" in h or "PREÇO" in h or "PRECO" in h or "UNIT" in h), -1)
        col_valor = next((i for i, h in enumerate(headers) if "VALOR ATUALIZADO" in h or "VALOR TOTAL" in h or "SALDO" in h), -1)
        if col_valor == -1:
            col_valor = next((i for i, h in enumerate(headers) if "VALOR" in h), -1)

        if col_valor == -1:
            continue

        for _, row in df_raw.iloc[idx_header + 1:].iterrows():
            raw_cod = str(row.iloc[col_cod]).strip() if col_cod != -1 else ""
            raw_prod = str(row.iloc[col_prod]).strip() if col_prod != -1 else ""

            if raw_cod and raw_cod.lower() not in {"nan", "none", "-", ""}:
                ticker_bruto = raw_cod.split("-")[0].strip().upper()
            elif raw_prod and raw_prod.lower() not in {"nan", "none", "-", ""}:
                if " - " in raw_prod:
                    parte_esq = raw_prod.split(" - ")[0].strip().upper()
                    ticker_bruto = parte_esq if len(parte_esq) <= 12 and " " not in parte_esq else raw_prod.strip()
                else:
                    ticker_bruto = raw_prod.strip()
            else:
                continue

            if any(p in ticker_bruto.upper() for p in ["TOTAL", "SUBTOTAL", "CONSOLIDADO"]):
                continue

            valor_atual = parse_numero(row.iloc[col_valor])
            qtd = parse_numero(row.iloc[col_qtd]) if col_qtd != -1 else 0.0
            cotacao = parse_numero(row.iloc[col_preco]) if col_preco != -1 else 0.0

            if valor_atual <= 0.01:
                continue

            ticker = traduzir_codigo_b3(ticker_bruto, raw_prod)

            if cotacao == 0 and qtd > 0 and valor_atual > 0:
                cotacao = round(valor_atual / qtd, 2)

            classe = mapear_classe_b3(aba, ticker)

            if ticker in consolidado:
                consolidado[ticker]["Valor Atual (R$)"] += valor_atual
                consolidado[ticker]["Quantidade"] += qtd
                if cotacao > 0:
                    consolidado[ticker]["Cotação (R$)"] = cotacao
            else:
                consolidado[ticker] = {
                    "Classe": classe,
                    "Ativo": ticker,
                    "Setor": inferir_setor(ticker, classe),
                    "Quantidade": qtd,
                    "Valor Atual (R$)": valor_atual,
                    "Cotação (R$)": cotacao,
                }

    df_b3 = pd.DataFrame(list(consolidado.values()))
    if df_b3.empty:
        return df_b3

    total_pat = df_b3["Valor Atual (R$)"].sum()
    df_b3["Peso Atual (%)"] = ((df_b3["Valor Atual (R$)"] / total_pat) * 100).round(2) if total_pat > 0 else 0.0
    peso_padrao = round(100.0 / len(df_b3), 2)
    df_b3["Peso Ideal (%)"] = peso_padrao
    df_b3["Sinal (%)"] = df_b3.apply(
        lambda r: round((r["Peso Atual (%)"] / r["Peso Ideal (%)"]) * 100, 0) if r["Peso Ideal (%)"] > 0 else 100.0,
        axis=1,
    )
    df_b3["Anotações"] = ""
    return df_b3


def aplicar_perfil_metas(df: pd.DataFrame, arquivo_metas) -> pd.DataFrame:
    try:
        dados = json.load(arquivo_metas)
        metas = dados.get("metas", {})
        for idx, row in df.iterrows():
            tk = row["Ativo"].upper().strip()
            if tk in metas:
                df.at[idx, "Peso Ideal (%)"] = float(metas[tk].get("peso_ideal", row["Peso Ideal (%)"]))
                df.at[idx, "Anotações"] = str(metas[tk].get("anotacoes", ""))
                if metas[tk].get("setor"):
                    df.at[idx, "Setor"] = str(metas[tk]["setor"])
        df["Sinal (%)"] = df.apply(
            lambda r: round((r["Peso Atual (%)"] / r["Peso Ideal (%)"]) * 100, 0) if r["Peso Ideal (%)"] > 0 else 100.0,
            axis=1,
        )
    except Exception:
        pass
    return df


def exportar_perfil_metas(df: pd.DataFrame) -> str:
    metas = {}
    for _, row in df.iterrows():
        tk = row["Ativo"].upper().strip()
        metas[tk] = {
            "peso_ideal": float(row["Peso Ideal (%)"]),
            "anotacoes": str(row["Anotações"]),
            "setor": str(row["Setor"]),
        }
    return json.dumps({"metas": metas}, ensure_ascii=False, indent=2)

def gerar_formula_googlefinance(ativo: str, classe: str) -> str:
    tk = ativo.upper().strip()
    if classe in {"STOCKS", "REITS", "ETF EUA"}:
        return f'=IFERROR(GOOGLEFINANCE("{tk}"; "price") * $D$1; 0)'
    if re.match(r"^[A-Z]{4}\d{1,2}$", tk):
        return f'=IFERROR(GOOGLEFINANCE("BVMF:{tk}"; "price"); 0)'
    return ""


def salvar_b3_no_google_sheets(spreadsheet_id: str, df: pd.DataFrame):
    creds = obter_credenciais()
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(spreadsheet_id)

    # 1. Cria ou limpa a aba PATRIMONIO
    try:
        sheet_pat = spreadsheet.worksheet(WORKSHEET_PATRIMONIO)
        sheet_pat.clear()
    except Exception:
        sheet_pat = spreadsheet.add_worksheet(title=WORKSHEET_PATRIMONIO, rows=200, cols=12)

    linhas_pat = [
        ["DÓLAR", "", "COTAÇÃO", '=IFERROR(GOOGLEFINANCE("CURRENCY:USDBRL"); 5,50)', "IBOV", '=IFERROR(GOOGLEFINANCE("INDEXBVMF:IBOV"); 0)'],
        ["", "", "", "", "", ""],
        ["CLASSE", "ATIVO", "SETOR", "QTD", "COTAÇÃO", "TOTAL", "PESO ATUAL (%)", "PESO IDEAL (%)", "SINAL (%)", "ANOTAÇÕES"],
    ]

    df_ord = df.sort_values(by=["Classe", "Ativo"]).reset_index(drop=True)
    linha_inicio_dados = 4
    linha_fim_dados = linha_inicio_dados + len(df_ord) - 1

    for idx, row in df_ord.iterrows():
        r_num = linha_inicio_dados + idx
        classe = str(row["Classe"]).upper().strip()
        ativo = str(row["Ativo"]).upper().strip()
        setor = str(row["Setor"]).strip()
        qtd = float(row.get("Quantidade", 0.0))
        cotacao_manual = float(row.get("Cotação (R$)", 0.0))
        peso_ideal = float(row.get("Peso Ideal (%)", 0.0))
        anotacoes = str(row.get("Anotações", ""))

        formula_cot = gerar_formula_googlefinance(ativo, classe)
        celula_cot = formula_cot if formula_cot else cotacao_manual

        # Se não tiver quantidade (ex: Renda Fixa), grava o valor atual direto
        if qtd > 0:
            celula_total = f"=D{r_num}*E{r_num}"
        else:
            celula_total = float(row.get("Valor Atual (R$)", 0.0))

        celula_peso_atual = f"=IFERROR((F{r_num}/SUM($F${linha_inicio_dados}:$F${linha_fim_dados}))*100; 0)"
        celula_sinal = f"=IFERROR((G{r_num}/H{r_num})*100; 100)"

        linhas_pat.append([
            classe,
            ativo,
            setor,
            qtd,
            celula_cot,
            celula_total,
            celula_peso_atual,
            peso_ideal,
            celula_sinal,
            anotacoes,
        ])

    sheet_pat.update(range_name="A1", values=linhas_pat, value_input_option="USER_ENTERED")

    # 2. Cria a aba Alerta de Preços se ainda não existir
    try:
        spreadsheet.worksheet(WORKSHEET_ALERTAS)
    except Exception:
        sheet_alerta = spreadsheet.add_worksheet(title=WORKSHEET_ALERTAS, rows=100, cols=6)
        linhas_alerta = [
            ["Ativo", "Cotação atual", "Abaixo de:", "Acima de:"],
        ]
        for idx, row in df_ord.iterrows():
            r_pat = linha_inicio_dados + idx
            linhas_alerta.append([
                str(row["Ativo"]).upper().strip(),
                f"={WORKSHEET_PATRIMONIO}!E{r_pat}",
                "",
                "",
            ])
        sheet_alerta.update(range_name="A1", values=linhas_alerta, value_input_option="USER_ENTERED")
@st.cache_data(ttl=300)
def carregar_dados_planilha(spreadsheet_id: str):
    creds = obter_credenciais()
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(spreadsheet_id)

    sheet_pat = spreadsheet.worksheet(WORKSHEET_PATRIMONIO)
    linhas = sheet_pat.get_all_values()

    meta_info = {
        "titulo_planilha": spreadsheet.title,
        "dolar": 0.0,
        "ibov": 0.0,
        "custo_total": 0.0,
        "alertas_estrategia": [],
    }

    if len(linhas) > 0:
        row0 = linhas[0]
        if len(row0) > 3:
            meta_info["dolar"] = parse_numero(row0[3])
        for idx, cell in enumerate(row0):
            if "IBOV" in cell.upper() and idx + 1 < len(row0):
                val_ibov = parse_numero(row0[idx + 1])
                if val_ibov > 0:
                    meta_info["ibov"] = val_ibov
            if "ATENÇÃO" in cell.upper() or "ATENCAO" in cell.upper():
                meta_info["alertas_estrategia"].append(cell.strip())

    for r_top in linhas[:4]:
        for idx, cell in enumerate(r_top):
            if "CUSTO" in cell.upper():
                val = parse_numero(cell.split("=")[-1]) if "=" in cell else (parse_numero(r_top[idx + 1]) if idx + 1 < len(r_top) else 0.0)
                if val > 0:
                    meta_info["custo_total"] = val
            if "INVESTIMENTOS + CAIXA" in cell.upper() or "CAIXA + SALDO" in cell.upper():
                val_tot = parse_numero(cell.split("=")[-1]) if "=" in cell else (parse_numero(r_top[idx + 1]) if idx + 1 < len(r_top) else 0.0)
                if val_tot > 0:
                    meta_info["patrimonio_com_caixa"] = val_tot                    

    idx_header = next(
        (i for i, row in enumerate(linhas) if any("ATIVO" in c.upper() for c in row) and any("PESO IDEAL" in c.upper() for c in row)),
        None
    )
    if idx_header is None:
        return pd.DataFrame(), pd.DataFrame(), meta_info

    headers = [h.strip().upper() for h in linhas[idx_header]]

    def achar_col(termo):
        for idx, h in enumerate(headers):
            if termo in h:
                return idx
        return -1

    col_ativo = achar_col("ATIVO")
    col_setor = achar_col("SETOR") if achar_col("SETOR") != -1 else achar_col("SEGMENTO")
    col_total = achar_col("TOTAL")
    col_cotacao = achar_col("COTAÇÃO") if achar_col("COTAÇÃO") != -1 else achar_col("COTACAO")
    col_peso_atual = achar_col("PESO ATUAL")
    col_peso_ideal = achar_col("PESO IDEAL")
    col_sinal = achar_col("SINAL")
    col_notas = achar_col("ANOTA")

    registros = []
    classe_atual = None

    for row in linhas[idx_header + 1:]:
        texto_inicio = " ".join(c.strip().upper() for c in row[:4])

        for c in CLASSES_VALIDAS:
            if c in texto_inicio:
                if c == "ACOES":
                    classe_atual = "AÇÕES"
                elif c in ("FIIS", "FII"):
                    classe_atual = "FUNDOS"
                else:
                    classe_atual = c
                break

        if not classe_atual or col_ativo == -1 or len(row) <= col_ativo:
            continue

        ativo = row[col_ativo].strip()
        if not ativo or ativo.upper() in {"ATIVO", "TOTAL", "SUBTOTAL", "0,00", "-"}:
            continue

        peso_ideal = parse_numero(row[col_peso_ideal]) if col_peso_ideal != -1 and len(row) > col_peso_ideal else 0.0
        total = parse_numero(row[col_total]) if col_total != -1 and len(row) > col_total else 0.0

        if peso_ideal == 0 and total == 0:
            continue

        cotacao = parse_numero(row[col_cotacao]) if col_cotacao != -1 and len(row) > col_cotacao else 0.0
        peso_atual = parse_numero(row[col_peso_atual]) if col_peso_atual != -1 and len(row) > col_peso_atual else 0.0
        sinal = parse_numero(row[col_sinal]) if col_sinal != -1 and len(row) > col_sinal else 0.0
        notas = row[col_notas].strip() if col_notas != -1 and len(row) > col_notas else ""
        setor_raw = row[col_setor].strip() if col_setor != -1 and len(row) > col_setor else ""

        registros.append({
            "Classe": classe_atual,
            "Ativo": ativo,
            "Setor": inferir_setor(ativo, classe_atual, setor_raw),
            "Valor Atual (R$)": total,
            "Cotação (R$)": cotacao,
            "Peso Atual (%)": peso_atual,
            "Peso Ideal (%)": peso_ideal,
            "Sinal (%)": sinal,
            "Anotações": notas,
        })

    df_carteira = pd.DataFrame(registros)

    alertas_lista = []
    try:
        sheet_alertas = spreadsheet.worksheet(WORKSHEET_ALERTAS)
        linhas_alerta = sheet_alertas.get_all_values()
        idx_h_alerta = next(
            (i for i, r in enumerate(linhas_alerta) if any("ATIVO" in c.upper() or "TICKER" in c.upper() for c in r)),
            None
        )
        if idx_h_alerta is not None:
            h_alerta = [c.strip().upper() for c in linhas_alerta[idx_h_alerta]]
            c_at = next((i for i, h in enumerate(h_alerta) if "ATIVO" in h or "TICKER" in h), -1)
            c_teto = next((i for i, h in enumerate(h_alerta) if "ABAIXO" in h or "TETO" in h or "ALVO" in h or "MÁX" in h or "MAX" in h), -1)
            c_atual = next((i for i, h in enumerate(h_alerta) if "ATUAL" in h or "COTA" in h or "PREÇO" in h or "PRECO" in h), -1)

            if c_at != -1 and c_teto != -1:
                for r in linhas_alerta[idx_h_alerta + 1:]:
                    if len(r) <= max(c_at, c_teto):
                        continue
                    tk = r[c_at].strip().upper()
                    teto = parse_numero(r[c_teto])
                    cot_alerta = parse_numero(r[c_atual]) if c_atual != -1 and len(r) > c_atual else 0.0
                    if tk and teto > 0:
                        alertas_lista.append({"Ativo": tk, "Preço Teto (R$)": teto, "Cotação Aba Alerta": cot_alerta})
    except Exception:
        pass

    df_alertas = pd.DataFrame(alertas_lista)
    return df_carteira, df_alertas, meta_info


def preparar_dados_equilibrio(df: pd.DataFrame, valor_aporte: float):
    patrimonio_atual = df["Valor Atual (R$)"].sum()
    patrimonio_futuro = patrimonio_atual + valor_aporte

    df_calc = df.copy()
    df_calc["Bloqueado"] = df_calc["Anotações"].str.lower().str.contains("não aportar|nao aportar", na=False)
    df_calc["Meta Equilíbrio (R$)"] = patrimonio_futuro * (df_calc["Peso Ideal (%)"] / 100.0)
    df_calc["Diferença Equilíbrio (R$)"] = df_calc["Meta Equilíbrio (R$)"] - df_calc["Valor Atual (R$)"]
    df_calc["Déficit (R$)"] = df_calc["Diferença Equilíbrio (R$)"].clip(lower=0)

    def status_texto(row):
        if row["Bloqueado"]:
            return "⛔ Não aportar"
        if row["Diferença Equilíbrio (R$)"] > 10:
            return f"🟢 Comprar ({fmt_brl(row['Diferença Equilíbrio (R$)'])})"
        elif row["Diferença Equilíbrio (R$)"] < -10:
            return f"🟡 Acima do ideal ({fmt_brl(abs(row['Diferença Equilíbrio (R$)']))})"
        return "✅ Equilibrado"

    df_calc["Ação para Equilíbrio"] = df_calc.apply(status_texto, axis=1)
    return df_calc


def calcular_sugestao_aporte(
    df_calc: pd.DataFrame,
    valor_aporte: float,
    max_ativos: int,
    classes_selecionadas: list,
    apenas_cota_inteira: bool,
    objetivo: str = "⚖️ Equilibrar carteira",
    fundamentos_map: dict = None,
):
    elegiveis = df_calc[
        (~df_calc["Bloqueado"])
        & (df_calc["Classe"].isin(classes_selecionadas))
        & (df_calc["Déficit (R$)"] > 0)
        & (df_calc["Peso Ideal (%)"] > 0)
    ].copy()

    if apenas_cota_inteira:
        elegiveis = elegiveis[(elegiveis["Cotação (R$)"] == 0) | (elegiveis["Cotação (R$)"] <= valor_aporte)]

    if elegiveis.empty:
        return elegiveis

    if objetivo == "💰 Buscar mais renda":
        f_map = fundamentos_map or {}
        def _score_renda(row):
            tk = str(row["Ativo"]).replace(".SA", "").strip().upper()
            dy = (f_map.get(tk) or {}).get("DY (%)")
            bonus_classe = 4.0 if str(row["Classe"]).upper() in {"FUNDOS", "REITS", "RENDA FIXA"} else 0.0
            return (float(dy) if dy is not None else 0.0) + bonus_classe

        elegiveis["_score_obj"] = elegiveis.apply(_score_renda, axis=1)
        selecionados = elegiveis.sort_values(
            by=["_score_obj", "Sinal (%)", "Déficit (R$)"], ascending=[False, True, False]
        ).head(max_ativos)
    elif objetivo == "🚀 Priorizar crescimento":
        elegiveis["_score_obj"] = elegiveis["Classe"].apply(
            lambda c: 1 if str(c).upper() in {"AÇÕES", "STOCKS", "ETF EUA", "ETF BRASIL"} else 0
        )
        selecionados = elegiveis.sort_values(
            by=["_score_obj", "Sinal (%)", "Déficit (R$)"], ascending=[False, True, False]
        ).head(max_ativos)
    else:
        selecionados = elegiveis.sort_values(by=["Sinal (%)", "Déficit (R$)"], ascending=[True, False]).head(max_ativos)

    if selecionados.empty:
        return selecionados

    soma_deficit = selecionados["Déficit (R$)"].sum()
    selecionados["Aporte Sugerido (R$)"] = ((selecionados["Déficit (R$)"] / soma_deficit) * valor_aporte).round(2)
    selecionados["Qtd Estimada"] = selecionados.apply(
        lambda r: int(r["Aporte Sugerido (R$)"] // r["Cotação (R$)"]) if r["Cotação (R$)"] > 0 else 1,
        axis=1,
    )
    return selecionados


oculto = st.session_state.ocultar_valores
email_robo = obter_email_robo()
mercado_live = obter_indicadores_mercado()
if st.session_state.spreadsheet_id:
    st.query_params["id"] = st.session_state.spreadsheet_id

# --- Tela inicial caso nenhuma fonte tenha sido conectada ainda ---
if not st.session_state.spreadsheet_id and not st.session_state.modo_b3_direto:
    st.markdown('<h1 translate="no">📈 Gestor Inteligente de Aportes</h1>', unsafe_allow_html=True)

    # Painel de Indicadores de Mercado logo na entrada
    k1, k2, k3 = st.columns(3)
    with k1:
        val_d = mercado_live["dolar_val"]
        var_d = mercado_live["dolar_var"]
        st.metric("💵 Dólar Comercial", fmt_brl(val_d) if val_d > 0 else "—", f"{var_d:+.2f}% hoje" if val_d > 0 else None)
    with k2:
        val_i = mercado_live["ibov_val"]
        var_i = mercado_live["ibov_var"]
        st.metric("🇧🇷 Ibovespa (IBOV)", fmt_pts(val_i) if val_i > 0 else "—", f"{var_i:+.2f}% hoje" if val_i > 0 else None)
    with k3:
        cdi_v = mercado_live["cdi_12m"]
        selic_v = mercado_live["selic_meta"]
        st.metric("🏦 CDI (Últ. 12m)", f"{cdi_v:.2f}%".replace(".", ",") if cdi_v > 0 else "—", f"Selic Meta: {selic_v:.2f}% a.a.".replace(".", ",") if selic_v > 0 else None)

    st.divider()
    st.write("Escolha como deseja carregar a sua carteira de investimentos:")

    col_op1, col_op2 = st.columns(2)

    with col_op1:
        st.subheader("📤 Opção 1: Extrato Oficial da B3 (Excel)")
        st.caption("Baixe o extrato de **Posição** em Excel no portal `investidor.b3.com.br` e envie aqui:")
        arquivo_b3_inicial = st.file_uploader("1. Arraste o arquivo posicao-....xlsx da B3:", type=["xlsx"], key="b3_init")
        arquivo_metas_inicial = st.file_uploader("2. (Opcional) Carregar arquivo de metas salvo (.json):", type=["json"], key="metas_init")
        if arquivo_b3_inicial is not None:
            df_lido = ler_excel_b3(arquivo_b3_inicial)
            if df_lido.empty:
                st.error("Não foi possível identificar ativos nesse arquivo. Certifique-se de exportar a aba 'Posição' em Excel na B3.")
            else:
                if arquivo_metas_inicial is not None:
                    df_lido = aplicar_perfil_metas(df_lido, arquivo_metas_inicial)
                st.session_state.df_b3_custom = df_lido
                st.session_state.modo_b3_direto = True
                st.rerun()

    with col_op2:
        st.subheader("📊 Opção 2: Planilha Google Sheets")
        if email_robo:
            st.caption("1. Compartilhe sua planilha como **Leitor** com:")
            st.code(email_robo, language=None)
        link_inicial = st.text_input("2. Cole o link ou ID da planilha Google Sheets:")
        if st.button("Conectar Planilha", type="primary"):
            id_limpo = extrair_id_planilha(link_inicial)
            if id_limpo:
                st.session_state.spreadsheet_id = id_limpo
                if st.session_state.get("usuario_logado"):
                    conectar_supabase().table("usuarios").update(
                        {"link_planilha": st.session_state.spreadsheet_id}
                    ).eq("id", st.session_state["usuario_logado"]["id"]).execute()
                    st.session_state["usuario_logado"]["link_planilha"] = st.session_state.spreadsheet_id
                st.rerun()

    st.stop()

# --- Barra Lateral ---
with sidebar_controles:
    st.header("⚙️ Controles do Aporte")

    rotulo_olho = "👁️ Mostrar Patrimônio" if oculto else "🙈 Ocultar Patrimônio"
    if st.button(rotulo_olho, use_container_width=True):
        st.session_state.ocultar_valores = not st.session_state.ocultar_valores
        st.rerun()

    if st.session_state.spreadsheet_id:
        if st.button("🔄 Atualizar Planilha Agora", use_container_width=True, type="primary"):
            st.cache_data.clear()
            st.rerun()

    with st.expander("📤 Atualizar Saldos via Excel da B3"):
        st.caption("Envie o arquivo **Posição (.xlsx)** da Área do Investidor B3 para atualizar valores e cotações:")
        arquivo_b3_side = st.file_uploader("Selecionar Excel da B3", type=["xlsx"], key="b3_side")
        if arquivo_b3_side is not None:
            df_b3_novo = ler_excel_b3(arquivo_b3_side)
            if not df_b3_novo.empty:
                st.session_state.df_b3_upload = df_b3_novo
                st.success(f"{len(df_b3_novo)} ativos lidos da B3!")

    with st.expander("🔗 Trocar Fonte / Planilha"):
        if st.button("Voltar à tela inicial de conexão", use_container_width=True):
            st.session_state.spreadsheet_id = ""
            st.session_state.modo_b3_direto = False
            st.session_state.pop("df_b3_custom", None)
            st.session_state.pop("df_b3_upload", None)
            st.rerun()

with sidebar_aporte:   
    valor_aporte = st.number_input(
        "💰 Quanto vai aportar hoje? (R$)",
        min_value=0.0,
        value=0.0,
        step=100.0,
        format="%.2f",
    )

    max_ativos = st.slider(
        "🎯 Dividir aporte em quantos ativos?",
        min_value=1,
        max_value=12,
        value=5,
        help="Digite o valor do aporte e aperte Enter (ou clique fora da caixa) para calcular.",
    )

    apenas_acessiveis = st.checkbox(
        "Ignorar ativos com cotação maior que o aporte",
        value=True,
    )

# --- Carregamento e Mesclagem de Dados ---
df_alertas = pd.DataFrame()
meta_info = {"titulo_planilha": "Extrato Oficial B3 (Excel)", "dolar": 0.0, "ibov": 0.0, "custo_total": 0.0, "alertas_estrategia": []}

if st.session_state.modo_b3_direto:
    df_carteira = st.session_state.df_b3_custom.copy()
else:
    try:
        df_carteira, df_alertas, meta_info = carregar_dados_planilha(st.session_state.spreadsheet_id)
    except Exception as e:
        st.error(
            f"Não foi possível ler a planilha.\n\n"
            f"Verifique se ela foi compartilhada como Leitor com **{email_robo}**.\n\n"
            f"Detalhe técnico: {e}"
        )
        if st.button("Voltar"):
            st.session_state.spreadsheet_id = ""
            st.rerun()
        st.stop()

    if "df_b3_upload" in st.session_state and not st.session_state.df_b3_upload.empty:
        mapa_b3 = st.session_state.df_b3_upload.set_index("Ativo").to_dict("index")
        for idx, row in df_carteira.iterrows():
            tk = row["Ativo"].upper().strip()
            if tk in mapa_b3:
                df_carteira.at[idx, "Valor Atual (R$)"] = mapa_b3[tk]["Valor Atual (R$)"]
                if mapa_b3[tk]["Cotação (R$)"] > 0:
                    df_carteira.at[idx, "Cotação (R$)"] = mapa_b3[tk]["Cotação (R$)"]
        total_atualizado = df_carteira["Valor Atual (R$)"].sum()
        if total_atualizado > 0:
            df_carteira["Peso Atual (%)"] = ((df_carteira["Valor Atual (R$)"] / total_atualizado) * 100).round(2)
            df_carteira["Sinal (%)"] = df_carteira.apply(
                lambda r: round((r["Peso Atual (%)"] / r["Peso Ideal (%)"]) * 100, 0) if r["Peso Ideal (%)"] > 0 else 100.0,
                axis=1,
            )
        meta_info["titulo_planilha"] += " + Saldos B3"

if df_carteira.empty:
    st.warning("Nenhum ativo encontrado na carteira.")
    st.stop()

todas_classes = sorted(df_carteira["Classe"].unique().tolist())

# --- Cruzamento e Edição de Preço Teto ---
if "tetos_manuais" not in st.session_state:
    st.session_state.tetos_manuais = {}

# Carrega tetos vindos da aba 'Alerta de Preços' da planilha, se houver
if not df_alertas.empty:
    for _, r_al in df_alertas.iterrows():
        tk_al = str(r_al["Ativo"]).upper().strip()
        if tk_al and tk_al not in st.session_state.tetos_manuais:
            st.session_state.tetos_manuais[tk_al] = float(r_al["Preço Teto (R$)"])

ativos_oportunidade = []
for _, row in df_carteira.iterrows():
    tk = str(row["Ativo"]).upper().strip()
    preco_atual = float(row["Cotação (R$)"])
    bloqueado = "não aportar" in str(row["Anotações"]).lower() or "nao aportar" in str(row["Anotações"]).lower()
    teto = st.session_state.tetos_manuais.get(tk, 0.0)

    if teto > 0 and preco_atual > 0 and preco_atual <= teto and not bloqueado:
        margem = ((teto - preco_atual) / teto) * 100
        ativos_oportunidade.append({
            "Ativo": tk,
            "Setor": row["Setor"],
            "Preço Atual": preco_atual,
            "Preço Teto (R$)": teto,
            "Margem (%)": margem,
        })

df_oportunidades = pd.DataFrame(ativos_oportunidade)
if not df_oportunidades.empty:
    df_oportunidades = df_oportunidades.sort_values(by="Margem (%)", ascending=False)
dolar_usar = mercado_live["dolar_val"] if mercado_live["dolar_val"] > 0 else meta_info["dolar"]
ibov_usar = mercado_live["ibov_val"] if mercado_live["ibov_val"] > 0 else meta_info["ibov"]

with sidebar_alertas:
    if dolar_usar > 0 and valor_aporte > 0:
        aporte_usd = valor_aporte / dolar_usar
        st.caption(f"💵 Equivalente em câmbio hoje: **{fmt_usd(aporte_usd)}**")
    st.divider()
    st.markdown("### 🔔 Centrais de Alerta")
    if "painel_alerta_ativo" not in st.session_state:
        st.session_state["painel_alerta_ativo"] = None

    if st.button(
        "🚨 Alerta Pré-Aporte (Carteira Geral)",
        type="primary",
        use_container_width=True,
    ):
        st.session_state["painel_alerta_ativo"] = (
            None if st.session_state["painel_alerta_ativo"] == "pre_aporte" else "pre_aporte"
        )

    qtd_oport = len(df_oportunidades) if ("df_oportunidades" in locals() and not df_oportunidades.empty) else 0
    if st.button(
        f"🔔 Alertas de Preço-Teto ({qtd_oport})",
        use_container_width=True,
    ):
        st.session_state["painel_alerta_ativo"] = (
            None if st.session_state["painel_alerta_ativo"] == "compras" else "compras"
        )

    with st.expander("🎯 Configurar Preço-Teto Manual"):
        ativo_teto_sel = st.selectbox(
            "Escolha o ativo:",
            options=sorted(df_carteira["Ativo"].unique().tolist()),
            key="sel_teto_manual",
        )
        teto_atual_sel = st.session_state.tetos_manuais.get(ativo_teto_sel, 0.0)
        novo_teto = st.number_input(
            "Preço-Teto desejado (R$):",
            min_value=0.0,
            value=float(teto_atual_sel),
            step=0.50,
            format="%.2f",
            key="input_teto_manual",
        )
        if st.button("Salvar Preço-Teto", use_container_width=True):
            if novo_teto > 0:
                st.session_state.tetos_manuais[ativo_teto_sel] = novo_teto
            else:
                st.session_state.tetos_manuais.pop(ativo_teto_sel, None)
            st.rerun()

# --- Cabeçalho e Indicadores de Mercado ---
primeiro_nome = str(st.session_state["usuario_logado"].get("nome", "Investidor")).strip().split()[0]
agora_str = datetime.now().strftime("%d/%m/%Y às %H:%M")

col_titulo, col_dolar, col_ibov, col_cdi = st.columns([2.4, 1, 1, 1])
with col_titulo:
    st.markdown(
        f'<h1 translate="no" style="margin-bottom:0;">Olá, <span style="color:#2dd4bf;">{primeiro_nome}</span>!</h1>',
        unsafe_allow_html=True,
    )
    st.caption(
        f"Seu próximo aporte começa com uma boa decisão. • "
        f"Fonte: **{meta_info['titulo_planilha']}** • ✅ Atualizado em {agora_str}"
    )
with col_dolar:
    if dolar_usar > 0:
        delta_d = f"{mercado_live['dolar_var']:+.2f}%" if mercado_live["dolar_val"] > 0 else "Planilha"
        st.metric("💵 Dólar", fmt_brl(dolar_usar), delta_d)
with col_ibov:
    if ibov_usar > 0:
        delta_i = f"{mercado_live['ibov_var']:+.2f}%" if mercado_live["ibov_val"] > 0 else "Planilha"
        st.metric("🇧🇷 Ibovespa", fmt_pts(ibov_usar), delta_i)
with col_cdi:
    if mercado_live["cdi_12m"] > 0:
        st.metric("🏦 CDI (Últ. 12m)", f"{mercado_live['cdi_12m']:.2f}%".replace(".", ","), f"Selic {mercado_live['selic_meta']:.2f}%".replace(".", ","))

if meta_info["alertas_estrategia"]:
    st.warning(" • ".join(meta_info["alertas_estrategia"]))

# Se entrou pelo Excel da B3, permite editar e salvar/carregar o arquivo de metas (.json)
if st.session_state.modo_b3_direto:
    with st.expander("⚖️ Definir e Salvar Metas / Pesos Ideais da Carteira", expanded=False):
        st.caption("Edite a coluna **Peso Ideal (%)** conforme sua estratégia e baixe o arquivo de metas para reutilizar nos próximos meses:")
        df_editado = st.data_editor(
            st.session_state.df_b3_custom[["Classe", "Ativo", "Setor", "Valor Atual (R$)", "Cotação (R$)", "Peso Atual (%)", "Peso Ideal (%)", "Anotações"]],
            use_container_width=True,
            hide_index=True,
            disabled=["Classe", "Ativo", "Valor Atual (R$)", "Peso Atual (%)"],
        )
        soma_pesos = df_editado["Peso Ideal (%)"].sum()
        st.caption(f"Soma atual dos Pesos Ideais: **{soma_pesos:.1f}%**")

        col_b1, col_b2, col_b3 = st.columns([1, 1, 2])
        with col_b1:
            if st.button("✅ Aplicar Metas na Tela", use_container_width=True):
                df_editado["Sinal (%)"] = df_editado.apply(
                    lambda r: round((r["Peso Atual (%)"] / r["Peso Ideal (%)"]) * 100, 0) if r["Peso Ideal (%)"] > 0 else 100.0,
                    axis=1,
                )
                st.session_state.df_b3_custom = df_editado
                st.rerun()
        with col_b2:
            json_metas = exportar_perfil_metas(df_editado)
            st.download_button(
                label="💾 Baixar Minhas Metas (.json)",
                data=json_metas,
                file_name="minhas_metas_aportes.json",
                mime="application/json",
                use_container_width=True,
            )
        with col_b3:
            arquivo_metas_topo = st.file_uploader("Carregar metas salvas (.json):", type=["json"], key="metas_topo", label_visibility="collapsed")
            if arquivo_metas_topo is not None:
                df_atualizado_metas = aplicar_perfil_metas(st.session_state.df_b3_custom.copy(), arquivo_metas_topo)
                st.session_state.df_b3_custom = df_atualizado_metas
                st.rerun()

st.markdown("**Selecione a Classe de Ativos para filtrar:**")
opcoes_botoes = ["TODAS AS CLASSES"] + todas_classes
classe_botao = st.radio(
    "Filtro rápido de classe",
    options=opcoes_botoes,
    horizontal=True,
    label_visibility="collapsed",
)
if st.session_state.modo_b3_direto:
    with st.expander("☁️ Salvar sua carteira na nuvem (Nunca mais precise baixar arquivo da B3 todo mês)", expanded=False):
            st.info(
                "💡 **Por que fazer isso?** Enviando o arquivo da B3 agora, o sistema cria uma planilha inteligente na sua conta do Google. "
                "Depois disso, suas cotações passam a atualizar sozinhas todos os dias!"
            )

            st.markdown(
                """
                **Siga estes 4 passos simples (leva menos de 1 minuto):**

                1. **Crie uma planilha vazia:** Clique no link 👉 **[sheets.new](https://sheets.new)** (isso abre uma planilha em branco no seu Google Drive).
                2. **Copie o e-mail do nosso robô:** Clique no ícone de copiar no quadradinho abaixo:
                """
            )

            if email_robo:
                st.code(email_robo, language=None)

            st.markdown(
                """
                3. **Dê permissão ao robô:** Lá na planilha que você abriu, clique no botão azul **Compartilhar** (canto superior direito), cole o e-mail acima, mude a opção ao lado de *Leitor* para **Editor** ⚠️ e clique em **Enviar**.
                4. **Conecte aqui:** Copie o endereço (link) lá do topo do navegador da sua planilha, cole na caixa abaixo e clique no botão verde:
                """
            )

            link_destino_b3 = st.text_input(
                "🔗 Cole aqui o link da sua planilha Google:",
                placeholder="https://docs.google.com/spreadsheets/d/...",
                key="link_salvar_b3_nuvem",
            )

            if st.button("🚀 Criar Minha Planilha Inteligente Agora", type="primary", use_container_width=True):
                id_dest = extrair_id_planilha(link_destino_b3)
                if not id_dest:
                    st.warning("⚠️ O link parece incompleto. Copie todo o endereço da barra do navegador da sua planilha e cole acima.")
                else:
                    try:
                        with st.spinner("Montando sua carteira na nuvem com cotações automáticas..."):
                            salvar_b3_no_google_sheets(id_dest, st.session_state.df_b3_custom)
                        st.cache_data.clear()
                        st.session_state.spreadsheet_id = id_dest
                        st.session_state.modo_b3_direto = False
                        st.success("✅ Pronto! Sua carteira já está salva na nuvem e atualizando sozinha.")
                        st.rerun()
                    except Exception as e:
                        st.error(
                            "❌ **Não consegui acessar sua planilha.**\n\n"
                            "Confira se você clicou em **Compartilhar** na planilha, colou o e-mail do robô e selecionou a opção **Editor** (se deixar como *Leitor*, ele não consegue escrever seus ativos lá dentro)."
                        )
classes_filtradas = todas_classes if classe_botao == "TODAS AS CLASSES" else [classe_botao]

df_equilibrio = preparar_dados_equilibrio(df_carteira, valor_aporte)
df_visao_classe = df_equilibrio[df_equilibrio["Classe"].isin(classes_filtradas)]

patrimonio_filtrado = df_visao_classe["Valor Atual (R$)"].sum()
deficit_classe = df_visao_classe[~df_visao_classe["Bloqueado"]]["Déficit (R$)"].sum()
mais_atrasado = df_visao_classe[~df_visao_classe["Bloqueado"]].sort_values("Sinal (%)")

# Cálculo da Aderência às Metas (0 a 100)
desvio_total = (df_visao_classe["Peso Atual (%)"] - df_visao_classe["Peso Ideal (%)"]).abs().sum()
nota_aderencia = max(0, min(100, round(100 - (desvio_total / 2.0))))
if nota_aderencia >= 85:
    status_aderencia = "Excelente aderência"
elif nota_aderencia >= 70:
    status_aderencia = "Boa distribuição"
elif nota_aderencia >= 50:
    status_aderencia = "Atenção ao equilíbrio"
else:
    status_aderencia = "Carteira desbalanceada"

m1, m2, m3, m4 = st.columns(4)

valor_pat_exibir = "R$ ••••••" if oculto else fmt_brl(patrimonio_filtrado)
if classe_botao == "TODAS AS CLASSES" and meta_info["custo_total"] > 0:
    lucro_geral = patrimonio_filtrado - meta_info["custo_total"]
    pct_lucro = (lucro_geral / meta_info["custo_total"]) * 100
    sub_pat_exibir = f"•••••• ({pct_lucro:+.1f}% vs. custo)" if oculto else f"{fmt_brl(lucro_geral)} ({pct_lucro:+.1f}% vs. custo)"
else:
    sub_pat_exibir = f"{len(df_visao_classe)} ativos"

pat_com_caixa = float(meta_info.get("patrimonio_com_caixa", 0.0))
if classe_botao == "TODAS AS CLASSES" and pat_com_caixa > 0:
    base_invest = float(df_visao_classe["Valor Atual (R$)"].sum())
    valor_caixa = max(0.0, pat_com_caixa - base_invest) if base_invest > 0 else 0.0
    if not oculto:
        valor_pat_exibir = fmt_brl(pat_com_caixa)
        if valor_caixa > 0:
            sub_pat_exibir = f"{sub_pat_exibir} • Caixa: {fmt_brl(valor_caixa)}"
m1.metric(f"Patrimônio ({classe_botao})", valor_pat_exibir, sub_pat_exibir, delta_color="off")

valor_def_exibir = "R$ ••••••" if oculto else fmt_brl(deficit_classe)
m2.metric("Necessário para Equilíbrio", valor_def_exibir, "Soma do déficit da seleção", delta_color="off")

m3.metric(
    "🛡️ Aderência às Metas",
    f"{nota_aderencia}/100",
    status_aderencia,
    delta_color="off",
    help="Mede matematicamente o quanto os pesos atuais estão próximos das metas definidas por você.",
)

if not mais_atrasado.empty:
    top_ativo = mais_atrasado.iloc[0]
    sinal_fmt = f"{top_ativo['Sinal (%)']:.0f}%"
    falta_fmt = fmt_brl(top_ativo["Déficit (R$)"])
    m4.metric("Mais Atrasado na Seleção", top_ativo["Ativo"], f"Sinal: {sinal_fmt} | Falta {falta_fmt}", delta_color="off")

st.divider()

# --- Abas de Navegação ---

aba_sugestao, aba_equilibrio, aba_evolucao, aba_graficos, aba_mapa, aba_mercado = st.tabs([
    "🎯 Aporte Sugerido",
    "⚖️ Raio-X por Ativo",
    "📈 Evolução & Benchmark",
    "📊 Gráficos",
    "🗺️ Mapa de Calor B3",
    "📰 Notícias & Analistas",
])

with aba_sugestao:
    if valor_aporte <= 0:
        st.info("👈 Informe quanto deseja aportar no campo **'💰 Quanto vai aportar hoje? (R$)'** no menu lateral e aperte **Enter** (ou clique fora da caixa) para calcular a divisão ideal.")
        painel_ativo = st.session_state.get("painel_alerta_ativo")

        if painel_ativo == "pre_aporte":
            st.divider()
            col_t, col_f = st.columns([5, 1])
            col_t.subheader("🚨 Central Pré-Aporte — Dificuldade Momentânea / Atenção")
            if col_f.button("✖ Fechar", key="fechar_pre_aporte"):
                st.session_state["painel_alerta_ativo"] = None
                st.rerun()

            df_base_alerta = (
                df_equilibrio if "df_equilibrio" in locals()
                else (df_exibir if "df_exibir" in locals() else df_carteira)
            )
            fund_alerta = obter_fundamentos_b3()

            if fund_alerta and not df_base_alerta.empty:
                alertas_criticos = []
                oportunidades = []

                tickers_unicos = (
                    df_base_alerta[df_base_alerta["Valor Atual (R$)"] > 0]["Ativo"]
                    .astype(str)
                    .str.replace(".SA", "", regex=False)
                    .str.strip()
                    .str.upper()
                    .unique()
                )

                for tk in sorted(tickers_unicos):
                    if tk not in fund_alerta:
                        continue
                    info = fund_alerta[tk]
                    tipo = info.get("Tipo", "Ação")
                    cot = info.get("Cotação")
                    pl = info.get("P/L")
                    pvp = info.get("P/VP")
                    dy = info.get("DY (%)")
                    roe = info.get("ROE (%)")
                    mrg = info.get("Margem Líq. (%)")
                    vac = info.get("Vacância (%)")
                    bazin = info.get("Preço Teto (Bazin)")
                    graham = info.get("Preço Justo (Graham)")

                    motivos_fund = []
                    motivos_preco = []
                    explicacoes = []

                    if tipo == "Ação":
                        if pl is not None and pl <= 0:
                            motivos_fund.append(f"Prejuízo (P/L {pl:.1f})")
                            explicacoes.append(
                                f"**Prejuízo (P/L {pl:.1f}):** A empresa teve prejuízo líquido nos últimos 12 meses. Verifique se foi um evento pontual (não recorrente) ou queda operacional."
                            )
                        elif pl is not None and pl > 20:
                            motivos_fund.append(f"P/L esticado ({pl:.1f})")
                            explicacoes.append(
                                f"**P/L esticado ({pl:.1f}x):** O mercado está pagando mais de 20 anos de lucro atual. Exige crescimento forte para justificar o preço."
                            )

                        if roe is not None and roe < 10.0:
                            motivos_fund.append(f"ROE baixo ({roe:.1f}%)")
                            explicacoes.append(
                                f"**ROE baixo ({roe:.1f}%):** Retorno sobre o patrimônio abaixo de 10% indica rentabilidade pressionada frente à renda fixa."
                            )

                        if mrg is not None and 0 < mrg < 5.0:
                            motivos_fund.append(f"Margem comprimida ({mrg:.1f}%)")
                            explicacoes.append(
                                f"**Margem comprimida ({mrg:.1f}%):** Sobra pouco lucro líquido de cada real vendido; a empresa tem menos folga contra custos ou juros altos."
                            )

                        if dy is not None and dy < 6.0:
                            motivos_fund.append(f"DY < 6% ({dy:.1f}%)")
                            explicacoes.append(
                                f"**DY abaixo de 6% ({dy:.1f}%):** Pelo método Bazin, o dividendo dos últimos 12 meses está abaixo do mínimo ideal (6%) para uma carteira focada em renda."
                            )

                        acima_bazin = cot is not None and bazin is not None and bazin > 0 and cot > bazin
                        acima_graham = cot is not None and graham is not None and graham > 0 and cot > graham
                        if acima_bazin and acima_graham:
                            motivos_preco.append(f"Acima de Bazin (R$ {bazin:.2f}) e Graham (R$ {graham:.2f})")
                            explicacoes.append(
                                f"**Sem margem de segurança (Bazin e Graham):** A cotação atual (R$ {cot:.2f}) supera tanto o Preço-Teto de Bazin (R$ {bazin:.2f}) quanto o Valor Intrínseco de Graham (R$ {graham:.2f})."
                            )
                        elif acima_bazin:
                            motivos_preco.append(f"Acima do Teto Bazin (R$ {bazin:.2f})")
                            explicacoes.append(
                                f"**Acima do Teto Bazin:** Cotação atual (R$ {cot:.2f}) acima de R$ {bazin:.2f}. Comprar acima do teto reduz o retorno em dividendos esperado."
                            )
                        elif acima_graham:
                            motivos_preco.append(f"Acima do Justo Graham (R$ {graham:.2f})")
                            explicacoes.append(
                                f"**Acima do Justo Graham:** Cotação atual (R$ {cot:.2f}) acima do valor intrínseco estimado (R$ {graham:.2f}), reduzindo a margem de segurança."
                            )

                    else:  # FII
                        if vac is not None and vac > 10.0:
                            motivos_fund.append(f"Vacância alta ({vac:.1f}%)")
                            explicacoes.append(
                                f"**Vacância alta ({vac:.1f}%):** Mais de 10% dos imóveis estão vazios, o que pode pressionar os dividendos futuros."
                            )
                        if dy is not None and dy < 8.0:
                            motivos_fund.append(f"DY baixo ({dy:.1f}%)")
                            explicacoes.append(
                                f"**DY baixo ({dy:.1f}%):** Rendimento anual abaixo de 8% para um FII; avalie se compensa frente a outros fundos ou títulos isentos."
                            )
                        if pvp is not None and pvp < 0.75:
                            motivos_fund.append(f"Desconto extremo P/VP ({pvp:.2f}) — checar risco")
                            explicacoes.append(
                                f"**Desconto extremo (P/VP {pvp:.2f}):** Cota negociada com mais de 25% de desconto sobre o valor patrimonial. Pode ser oportunidade, mas exige checar inadimplência, vacância ou risco de crédito."
                            )
                        elif pvp is not None and pvp > 1.05:
                            motivos_preco.append(f"P/VP caro ({pvp:.2f})")
                            explicacoes.append(
                                f"**Ágio no P/VP ({pvp:.2f}):** Você pagaria mais de 5% acima do valor patrimonial dos imóveis/CRIs do fundo."
                            )

                    todos_motivos = motivos_fund + motivos_preco
                    if motivos_fund:
                        alertas_criticos.append((tk, tipo, "🔴", todos_motivos, explicacoes))
                    elif motivos_preco:
                        alertas_criticos.append((tk, tipo, "🟡", todos_motivos, explicacoes))
                    else:
                        oportunidades.append(f"**{tk}** ({tipo})")

                if alertas_criticos:
                    alertas_criticos.sort(key=lambda x: 0 if x[2] == "🔴" else 1)
                    st.warning(
                        f"**{len(alertas_criticos)} ativo(s)** com ponto de atenção antes do aporte "
                        f"(🔴 Fundamentos pressionados | 🟡 Apenas preço acima do teto):"
                    )
                    cols_alerta = st.columns(2)
                    for idx_a, (tk, tipo, icone, motivos, explicacoes) in enumerate(alertas_criticos):
                        with cols_alerta[idx_a % 2]:
                            st.markdown(f"{icone} **{tk}** *({tipo})*")
                            st.caption(" • ".join(motivos))
                            with st.expander("💡 Entender o alerta", expanded=False):
                                for exp in explicacoes:
                                    st.markdown(f"- {exp}")
                else:
                    st.success("✅ Nenhum ativo da carteira B3 com alerta de fundamentos no momento!")

                if oportunidades:
                    with st.expander(f"🟢 Liberados para Aporte ({len(oportunidades)})", expanded=False):
                        st.caption(", ".join(oportunidades))

            with st.expander("🏢 Metas por Segmento (Plano FIIs)", expanded=False):
                metas_fii = {
                    "FII Papel": 30.0,
                    "FII Logística": 30.0,
                    "FII Shoppings": 25.0,
                    "FII Renda Urbana": 15.0,
                }
                df_so_fiis = df_base_alerta[
                    df_base_alerta["Setor"].astype(str).str.contains("FII", case=False, na=False)
                    | df_base_alerta["Classe"].astype(str).str.upper().isin(["FUNDOS", "FIIS", "FII"])
                ]
                total_fiis = float(df_so_fiis["Valor Atual (R$)"].sum()) if not df_so_fiis.empty else 0.0
                if total_fiis > 0:
                    por_setor = df_so_fiis.groupby("Setor")["Valor Atual (R$)"].sum().to_dict()
                    for seg, meta_pct in metas_fii.items():
                        atual_pct = (float(por_setor.get(seg, 0.0)) / total_fiis) * 100.0
                        diff = atual_pct - meta_pct
                        icone_s = "🟢 Aportar" if diff <= -2.0 else ("🔴 Pausar" if diff >= 2.0 else "✅ Na meta")
                        st.caption(f"**{seg}:** {atual_pct:.1f}% (Meta: {meta_pct:.0f}%) — {icone_s}")
                st.caption("**Transição:** Avaliar saída de `ABCP11`/`GGRC11`; pausar Logística/Shoppings; focar em Papel (`RBRY11` + High Grade) e `HGRU11`.")

        elif painel_ativo == "compras":
            st.divider()
            col_t, col_f = st.columns([5, 1])
            col_t.subheader("🔔 Alertas de Preço-Teto — Ativos abaixo do limite configurado")
            if col_f.button("✖ Fechar", key="fechar_compras"):
                st.session_state["painel_alerta_ativo"] = None
                st.rerun()

            if df_oportunidades.empty:
                st.info("Nenhum ativo abaixo do preço-teto no momento.")
            else:
                cols_op = st.columns(3)
                for idx_o, (_, item) in enumerate(df_oportunidades.iterrows()):
                    with cols_op[idx_o % 3]:
                        st.success(
                            f"**{item['Ativo']}** ({item['Setor']})\n\n"
                            f"Atual: **{fmt_brl(item['Preço Atual'])}** | Teto: {fmt_brl(item['Preço Teto (R$)'])}\n\n"
                            f"Desconto: **{item['Margem (%)']:.1f}%** abaixo do teto"
                        )
    else:
        objetivo_aporte = st.radio(
            "🎯 Qual é o seu objetivo com este aporte?",
            options=["⚖️ Equilibrar carteira", "💰 Buscar mais renda", "🚀 Priorizar crescimento"],
            horizontal=True,
        )
        fund_para_sim = obter_fundamentos_b3() if objetivo_aporte == "💰 Buscar mais renda" else None
        sugestao = calcular_sugestao_aporte(
            df_equilibrio,
            valor_aporte,
            max_ativos,
            classes_filtradas,
            apenas_acessiveis,
            objetivo=objetivo_aporte,
            fundamentos_map=fund_para_sim,
        )

        if sugestao.empty:
            st.info("Nenhum ativo com déficit encontrado nessa classe para o valor informado.")
        else:
            st.subheader(f"✨ Divisão Sugerida para {fmt_brl(valor_aporte)} ({classe_botao})")

            cols_cards = st.columns(min(len(sugestao), 4))
            for idx, (_, row) in enumerate(sugestao.head(4).iterrows()):
                with cols_cards[idx]:
                    st.success(
                        f"**{row['Ativo']}** • *{row['Setor']}*\n\n"
                        f"### {fmt_brl(row['Aporte Sugerido (R$)'])}\n"
                        f"Qtd: **{row['Qtd Estimada']} un.** | Cotação: {fmt_brl(row['Cotação (R$)'])}"
                    )

            # --- Simulador Inteligente: Antes x Depois ---
            st.divider()
            st.markdown("#### 🔄 Simulação da Carteira: Antes x Depois do Aporte")
            df_sim = df_equilibrio.copy()
            mapa_aportes = sugestao.set_index("Ativo")["Aporte Sugerido (R$)"].to_dict()
            df_sim["Aporte (R$)"] = df_sim["Ativo"].map(mapa_aportes).fillna(0.0)
            df_sim["Valor Após Aporte (R$)"] = df_sim["Valor Atual (R$)"] + df_sim["Aporte (R$)"]
            pat_apos = df_sim["Valor Após Aporte (R$)"].sum()
            df_sim["Peso Após Aporte (%)"] = (
                ((df_sim["Valor Após Aporte (R$)"] / pat_apos) * 100).round(2) if pat_apos > 0 else 0.0
            )

            desvio_antes_geral = (df_sim["Peso Atual (%)"] - df_sim["Peso Ideal (%)"]).abs().sum()
            nota_antes_geral = max(0, min(100, round(100 - (desvio_antes_geral / 2.0))))
            desvio_depois_geral = (df_sim["Peso Após Aporte (%)"] - df_sim["Peso Ideal (%)"]).abs().sum()
            nota_depois_geral = max(0, min(100, round(100 - (desvio_depois_geral / 2.0))))

            resumo_sim = (
                df_sim.groupby("Classe", as_index=False)[["Peso Atual (%)", "Peso Após Aporte (%)", "Peso Ideal (%)"]]
                .sum()
                .sort_values("Peso Ideal (%)", ascending=False)
            )

            col_sim1, col_sim2 = st.columns([3, 2])
            with col_sim1:
                st.dataframe(
                    resumo_sim,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Peso Atual (%)": st.column_config.NumberColumn("Atual (%)", format="%.1f%%"),
                        "Peso Após Aporte (%)": st.column_config.NumberColumn("Após Aporte (%)", format="%.1f%%"),
                        "Peso Ideal (%)": st.column_config.NumberColumn("Meta (%)", format="%.1f%%"),
                    },
                )
            with col_sim2:
                st.info(
                    f"**Por que essa sugestão? ({objetivo_aporte})**\n\n"
                    f"✅ **Aderência às Metas:** vai de **{nota_antes_geral}/100** para **{nota_depois_geral}/100**\n\n"
                    f"✅ **Critério aplicado:** respeita as suas metas e o objetivo selecionado\n\n"
                    f"✅ **Diversificação:** distribui o aporte em **{len(sugestao)}** ativo(s) elegível(is)\n\n"
                    f"*Simulação matemática baseada exclusivamente nas suas metas. Não é recomendação de investimento.*"
                )

            fig_sim = go.Figure()
            fig_sim.add_trace(go.Bar(
                x=resumo_sim["Classe"],
                y=resumo_sim["Peso Atual (%)"],
                name="Atual (%)",
                marker_color="#64748b",
            ))
            fig_sim.add_trace(go.Bar(
                x=resumo_sim["Classe"],
                y=resumo_sim["Peso Após Aporte (%)"],
                name="Após Aporte (%)",
                marker_color="#2dd4bf",
            ))
            fig_sim.add_trace(go.Bar(
                x=resumo_sim["Classe"],
                y=resumo_sim["Peso Ideal (%)"],
                name="Meta (%)",
                marker_color="#38bdf8",
            ))
            fig_sim.update_layout(
                barmode="group",
                height=310,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#e2e8f0"),
                margin=dict(t=25, b=15, l=10, r=10),
                yaxis=dict(title="Participação (%)", gridcolor="rgba(148,163,184,0.15)"),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_sim, use_container_width=True)

            st.divider()
            st.markdown("#### Detalhamento Completo da Ordem")
            st.dataframe(
                sugestao[[
                    "Classe", "Ativo", "Setor", "Sinal (%)", "Peso Atual (%)",
                    "Peso Ideal (%)", "Déficit (R$)", "Aporte Sugerido (R$)", "Qtd Estimada"
                ]],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Sinal (%)": st.column_config.ProgressColumn("Sinal (%)", format="%d%%", min_value=0, max_value=150),
                    "Peso Atual (%)": st.column_config.NumberColumn(format="%.2f%%"),
                    "Peso Ideal (%)": st.column_config.NumberColumn(format="%.2f%%"),
                    "Déficit (R$)": st.column_config.NumberColumn("Falta p/ Equilíbrio", format="R$ %.2f"),
                    "Aporte Sugerido (R$)": st.column_config.NumberColumn("⭐ Aporte Sugerido", format="R$ %.2f"),
                    "Qtd Estimada": st.column_config.NumberColumn(format="%d un."),
                },
            )

            csv = sugestao.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
            st.download_button(
                label="📥 Baixar Lista de Compras (CSV)",
                data=csv,
                file_name="aporte_sugerido.csv",
                mime="text/csv",
            )

with aba_equilibrio:
    st.subheader(f"⚖️ Raio-X da Carteira: {classe_botao}")
    st.caption("Visão enxuta dos seus ativos: peso atual vs. ideal, diferença em pontos percentuais e valor necessário para equilíbrio.")

    df_exibir = df_visao_classe.sort_values(by=["Déficit (R$)", "Sinal (%)"], ascending=[False, True]).copy()
    df_exibir["Diferença (%)"] = (df_exibir["Peso Atual (%)"] - df_exibir["Peso Ideal (%)"]).round(2)

    def _rotulo_situacao(row):
        if row["Bloqueado"]:
            return "⛔ Bloqueado"
        if row["Diferença Equilíbrio (R$)"] > 10:
            return "🟡 Abaixo da Meta"
        if row["Diferença Equilíbrio (R$)"] < -10:
            return "🔵 Acima da Meta"
        return "🟢 Equilibrado"

    df_exibir["Situação"] = df_exibir.apply(_rotulo_situacao, axis=1)

    filtro_sit = st.radio(
        "Filtrar por situação:",
        options=["Todos", "🟡 Abaixo da Meta", "🔵 Acima da Meta", "🟢 Equilibrado", "⛔ Bloqueado"],
        horizontal=True,
    )
    df_raiox_view = df_exibir if filtro_sit == "Todos" else df_exibir[df_exibir["Situação"] == filtro_sit]

    st.dataframe(
        df_raiox_view[[
            "Ativo", "Classe", "Peso Atual (%)", "Peso Ideal (%)",
            "Diferença (%)", "Déficit (R$)", "Situação"
        ]],
        use_container_width=True,
        hide_index=True,
        column_config={
            "Peso Atual (%)": st.column_config.NumberColumn(format="%.2f%%"),
            "Peso Ideal (%)": st.column_config.NumberColumn(format="%.2f%%"),
            "Diferença (%)": st.column_config.NumberColumn("Diferença", format="%+.2f%%"),
            "Déficit (R$)": st.column_config.NumberColumn("Valor p/ Equilíbrio", format="R$ %.2f"),
        },
    )

    with st.expander("🔍 Ver detalhes completos (Setor, Valor Atual, Valor Ideal e Anotações)", expanded=False):
        st.dataframe(
            df_raiox_view[[
                "Ativo", "Setor", "Valor Atual (R$)", "Meta Equilíbrio (R$)", "Ação para Equilíbrio", "Anotações"
            ]],
            use_container_width=True,
            hide_index=True,
            column_config={
                "Valor Atual (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                "Meta Equilíbrio (R$)": st.column_config.NumberColumn("Valor Ideal (R$)", format="R$ %.2f"),
            },
        )
    st.divider()
    st.subheader("📊 Indicadores Fundamentalistas B3 (Fundamentus)")
    st.caption("Múltiplos atualizados diariamente para Ações e FIIs da sua carteira:")

    fundamentos_map = obter_fundamentos_b3()
    if fundamentos_map:
        linhas_fund = []
        alertas_compra = []

        for _, r_at in df_exibir.iterrows():
            tk_limpo = str(r_at.get("Ativo", "")).replace(".SA", "").strip().upper()
            if tk_limpo in fundamentos_map:
                info_f = fundamentos_map[tk_limpo]
                tipo = info_f.get("Tipo", "Ação")
                cot = info_f.get("Cotação")
                pl = info_f.get("P/L")
                pvp = info_f.get("P/VP")
                dy = info_f.get("DY (%)")
                roe = info_f.get("ROE (%)")
                mrg = info_f.get("Margem Líq. (%)")
                vac = info_f.get("Vacância (%)")
                bazin = info_f.get("Preço Teto (Bazin)")
                graham = info_f.get("Preço Justo (Graham)")

                # --- Motor de Score (Nível 1) ---
                nota = 0.0
                abaixo_teto = False

                if tipo == "Ação":
                    if pl is not None and 0 < pl <= 12:
                        nota += 2.0
                    elif pl is not None and 12 < pl <= 18:
                        nota += 1.0

                    if pvp is not None and 0 < pvp <= 1.5:
                        nota += 2.0
                    elif pvp is not None and 1.5 < pvp <= 2.5:
                        nota += 1.0

                    if dy is not None and dy >= 6.0:
                        nota += 2.0
                    elif dy is not None and dy >= 4.0:
                        nota += 1.0

                    if roe is not None and roe >= 15.0:
                        nota += 2.0
                    elif roe is not None and roe >= 10.0:
                        nota += 1.0

                    # Margem líquida (bancos vêm com 0.0% no Fundamentus; não penaliza se ROE >= 12%)
                    if mrg is not None and mrg >= 10.0:
                        nota += 1.0
                    elif (mrg is None or mrg == 0.0) and roe is not None and roe >= 12.0:
                        nota += 1.0

                    # Desconto frente ao Preço-Teto (Bazin) ou Preço Justo (Graham)
                    if cot and bazin and cot < bazin:
                        abaixo_teto = True
                        nota += 1.0
                    elif cot and graham and cot < graham:
                        nota += 1.0

                    if nota >= 7.0 and abaixo_teto:
                        sinal = "🟢 Abaixo do Teto (Bazin)"
                        alertas_compra.append(
                            f"**{tk_limpo}** (Ação | Nota {nota:.1f}) — Cotação R$ {cot:.2f} abaixo do Teto Bazin R$ {bazin:.2f}"
                        )
                    elif nota >= 7.0:
                        sinal = "🟢 Bons Fundamentos"
                        alertas_compra.append(
                            f"**{tk_limpo}** (Ação | Nota {nota:.1f}) — Fundamentos sólidos para acompanhar"
                        )
                    elif nota >= 4.0:
                        sinal = "🟡 Atenção"
                    else:
                        sinal = "🔴 Alerta"

                else:  # FII
                    if pvp is not None and 0 < pvp <= 1.0:
                        nota += 4.0
                        abaixo_teto = True
                    elif pvp is not None and 1.0 < pvp <= 1.05:
                        nota += 2.0

                    if dy is not None and dy >= 10.0:
                        nota += 3.0
                    elif dy is not None and dy >= 8.0:
                        nota += 2.0
                    elif dy is not None and dy >= 6.0:
                        nota += 1.0

                    if vac is None:
                        nota += 2.0  # FII de papel / sem vacância física informada
                    elif vac <= 5.0:
                        nota += 3.0
                    elif vac <= 12.0:
                        nota += 1.5

                    if nota >= 7.0 and abaixo_teto:
                        sinal = "🟢 P/VP ≤ 1 (Critério Objetivo)"
                        alertas_compra.append(
                            f"**{tk_limpo}** (FII | Nota {nota:.1f}) — Descontado com P/VP {pvp:.2f} e DY {dy:.2f}%"
                        )
                    elif nota >= 7.0:
                        sinal = "🟢 Bons Fundamentos"
                    elif nota >= 4.0:
                        sinal = "🟡 Atenção"
                    else:
                        sinal = "🔴 Alerta"

                linhas_fund.append({
                    "Ativo": tk_limpo,
                    "Categoria": tipo,
                    "Nota": round(nota, 1),
                    "Sinal": sinal,
                    "Cotação": cot,
                    "Teto Bazin (R$)": bazin,
                    "Justo Graham (R$)": graham,
                    "P/L": pl,
                    "P/VP": pvp,
                    "DY 12m (%)": dy,
                    "ROE (%)": roe,
                    "Margem Líq. (%)": mrg,
                    "Vacância (%)": vac,
                })

        if linhas_fund:
            # --- Painel de Alertas de Compra ---
            alertas_unicos = list(dict.fromkeys(alertas_compra))
            if alertas_unicos:
                st.success(
                    "🔔 **Ativos nos Critérios Objetivos (Fundamentos & Preço-Teto):**\n\n"
                    + "\n".join(f"- {al}" for al in alertas_unicos)
                )
            else:
                st.info("Nenhum ativo filtrado atingiu pontuação ≥ 7,0 nos critérios objetivos no momento.")

            df_fund_view = (
                pd.DataFrame(linhas_fund)
                .drop_duplicates(subset=["Ativo"])
                .sort_values(by="Nota", ascending=False)
            )
            st.dataframe(
                df_fund_view,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Nota": st.column_config.NumberColumn("Nota (0-10)", format="%.1f"),
                    "Cotação": st.column_config.NumberColumn("Cotação", format="R$ %.2f"),
                    "Teto Bazin (R$)": st.column_config.NumberColumn("Teto Bazin (6%)", format="R$ %.2f"),
                    "Justo Graham (R$)": st.column_config.NumberColumn("Justo Graham", format="R$ %.2f"),
                    "P/L": st.column_config.NumberColumn("P/L", format="%.2f"),
                    "P/VP": st.column_config.NumberColumn("P/VP", format="%.2f"),
                    "DY 12m (%)": st.column_config.NumberColumn("DY (12m)", format="%.2f%%"),
                    "ROE (%)": st.column_config.NumberColumn("ROE", format="%.2f%%"),
                    "Margem Líq. (%)": st.column_config.NumberColumn("Mrg. Líq.", format="%.2f%%"),
                    "Vacância (%)": st.column_config.NumberColumn("Vacância", format="%.2f%%"),
                },
            )
        else:
            st.info("Nenhum ativo da B3 (Ação ou FII) selecionado no filtro atual.")
    else:
        st.warning("Não foi possível carregar a tabela do Fundamentus no momento.")
    st.divider()
    st.subheader("📅 Calendário de Proventos (Últimos 12 meses)")
    st.caption("Meses recorrentes de pagamento (Data-Com via Yahoo Finance) organizados em calendário:")

    pares_ativos = tuple(
        sorted(set(zip(df_exibir["Ativo"].astype(str), df_exibir["Classe"].astype(str))))
    )
    with st.spinner("Montando calendário de proventos..."):
        dados_prov = obter_agenda_proventos(pares_ativos)

    if dados_prov:
        ordem_meses = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
        nomes_completos = {
            "Jan": "Janeiro", "Fev": "Fevereiro", "Mar": "Março", "Abr": "Abril",
            "Mai": "Maio", "Jun": "Junho", "Jul": "Julho", "Ago": "Agosto",
            "Set": "Setembro", "Out": "Outubro", "Nov": "Novembro", "Dez": "Dezembro"
        }

        mapa_meses = {m: [] for m in ordem_meses}
        linhas_matriz = []

        for item in dados_prov:
            ativo = item["Ativo"]
            freq = item["Meses de Pagamento"]
            meses_ativo = ordem_meses if "Mensal" in freq else [m.strip() for m in freq.split(",") if m.strip() in ordem_meses]

            linha_m = {"Ativo": ativo, "Último Valor": item["Último Valor"]}
            for m in ordem_meses:
                if m in meses_ativo:
                    mapa_meses[m].append(ativo)
                    linha_m[m] = "💰"
                else:
                    linha_m[m] = "—"
            linhas_matriz.append(linha_m)

        # 1. Calendário Visual em grade (3 linhas x 4 colunas)
        for i in range(0, 12, 4):
            cols_cal = st.columns(4)
            for j, mes_sigla in enumerate(ordem_meses[i:i + 4]):
                ativos_mes = sorted(set(mapa_meses[mes_sigla]))
                with cols_cal[j]:
                    with st.container(border=True):
                        st.markdown(f"**🗓️ {nomes_completos[mes_sigla]}** ({len(ativos_mes)})")
                        if ativos_mes:
                            st.caption(", ".join(ativos_mes))
                        else:
                            st.caption("Sem proventos previstos")

        # 2. Matriz Anual (Ativo x Meses)
        with st.expander("📋 Ver Matriz Completa (Ativo x Mês) e Última Data-Com", expanded=False):
            st.dataframe(pd.DataFrame(linhas_matriz), use_container_width=True, hide_index=True)
            st.dataframe(pd.DataFrame(dados_prov), use_container_width=True, hide_index=True)
    else:
        st.info("Nenhum histórico de proventos encontrado para os ativos filtrados.")
with aba_evolucao:
    st.subheader("📈 Evolução Comparativa: Carteira vs. Ibovespa vs. CDI / CDB")
    st.caption("Rentabilidade acumulada (%) partindo da base 0% no início do período selecionado.")

    col_per, col_cdi_pct, col_checks = st.columns([2, 1, 2])
    with col_per:
        periodo_sel = st.radio(
            "Período:",
            options=["1D", "5D (1 Semana)", "1 Mês", "6 Meses", "1 Ano", "5 Anos", "10 Anos", "Máximo"],
            index=3,
            horizontal=True,
        )
    with col_cdi_pct:
        pct_cdi_sel = st.number_input(
            "Taxa CDI / CDB (%):",
            min_value=50.0,
            max_value=200.0,
            value=100.0,
            step=5.0,
            format="%.0f",
            help="Use 100% para CDI/Selic pura ou 110%/120% para simular um CDB.",
        )
    with col_checks:
        st.write("Séries visíveis:")
        c_chk1, c_chk2, c_chk3 = st.columns(3)
        mostrar_carteira = c_chk1.checkbox("Carteira", value=True)
        mostrar_ibov = c_chk2.checkbox("Ibovespa", value=True)
        mostrar_cdi = c_chk3.checkbox("CDI/CDB", value=True)

    df_top_ativos = df_carteira[df_carteira["Valor Atual (R$)"] > 0].sort_values("Valor Atual (R$)", ascending=False).head(25)
    tickers_tupla = tuple(
        (ticker_para_yahoo(r["Ativo"], r["Classe"]), float(r["Valor Atual (R$)"]))
        for _, r in df_top_ativos.iterrows()
    )

    with st.spinner("Calculando evolução histórica e buscando taxas do Banco Central..."):
        df_comp = obter_historico_comparativo(periodo_sel, tickers_tupla, pct_cdi_sel)

    if df_comp.empty:
        st.warning("Não foi possível carregar os dados históricos para este período no momento.")
    else:
        col_cdi_nome = f"CDI / CDB ({pct_cdi_sel:.0f}%)"
        colunas_plotar = []
        if mostrar_carteira and "Minha Carteira (%)" in df_comp.columns:
            colunas_plotar.append("Minha Carteira (%)")
        if mostrar_ibov and "Ibovespa (%)" in df_comp.columns:
            colunas_plotar.append("Ibovespa (%)")
        if mostrar_cdi and col_cdi_nome in df_comp.columns:
            colunas_plotar.append(col_cdi_nome)

        k_c1, k_c2, k_c3 = st.columns(3)
        if "Minha Carteira (%)" in df_comp.columns:
            val_c = float(df_comp["Minha Carteira (%)"].iloc[-1])
            k_c1.metric("💼 Minha Carteira", f"{val_c:+.2f}%".replace(".", ","))
        if "Ibovespa (%)" in df_comp.columns:
            val_i = float(df_comp["Ibovespa (%)"].iloc[-1])
            k_c2.metric("🇧🇷 Ibovespa", f"{val_i:+.2f}%".replace(".", ","))
        if col_cdi_nome in df_comp.columns:
            val_cdi = float(df_comp[col_cdi_nome].iloc[-1])
            k_c3.metric(f"🏦 {col_cdi_nome}", f"{val_cdi:+.2f}%".replace(".", ","))

        if colunas_plotar:
            fig_evol = go.Figure()
            cores_mapa = {
                "Minha Carteira (%)": "#00C49A",
                "Ibovespa (%)": "#4A6FE3",
                col_cdi_nome: "#FFB020",
            }
            for col_nome in colunas_plotar:
                fig_evol.add_trace(go.Scatter(
                    x=df_comp.index,
                    y=df_comp[col_nome],
                    mode="lines",
                    name=col_nome,
                    line=dict(width=3 if "Carteira" in col_nome else 2.2, color=cores_mapa.get(col_nome)),
                    hovertemplate="%{y:+.2f}%<extra>" + col_nome + "</extra>",
                ))

            fig_evol.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.5)
            fig_evol.update_layout(
                height=450,
                hovermode="x unified",
                margin=dict(t=20, b=20, l=10, r=10),
                yaxis=dict(title="Rentabilidade Acumulada (%)", ticksuffix="%"),
                xaxis=dict(title=""),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_evol, use_container_width=True)
            st.caption("ℹ️ *A curva 'Minha Carteira' reflete o desempenho histórico ponderado dos ativos listados atualmente na sua carteira (ações, FIIs, stocks, REITs e ETFs), comparado à pontuação oficial do Ibovespa e ao CDI diário acumulado do Banco Central.*")
    if "df_comp" in locals() and df_comp is not None and not df_comp.empty:
        st.divider()
        st.subheader("🛡️ Módulo de Risco & Rentabilidade Real")

        # Identifica automaticamente a coluna da carteira no gráfico de evolução
        col_carteira = next(
            (c for c in df_comp.columns if "CARTEIRA" in str(c).upper()),
            df_comp.columns[0],
        )
        serie_cart = pd.to_numeric(df_comp[col_carteira], errors="coerce").dropna()

        if len(serie_cart) > 5:
            # Converte evolução acumulada (%) em retornos diários
            fator_diario = 1.0 + (serie_cart / 100.0)
            retornos_diarios = fator_diario.pct_change().dropna()

            vol_anual = float(retornos_diarios.std() * (252 ** 0.5) * 100.0)
            ret_total_pct = float(serie_cart.iloc[-1])

            # Dias corridos do período analisado para buscar o IPCA equivalente
            dias_periodo = max((serie_cart.index[-1] - serie_cart.index[0]).days, 30)
            ipca_periodo = obter_ipca_periodo(dias_periodo)

            # Rentabilidade Real (Fórmula de Fisher)
            rent_real_pct = (((1.0 + ret_total_pct / 100.0) / (1.0 + ipca_periodo / 100.0)) - 1.0) * 100.0

            # Índice de Sharpe simplificado (usando taxa livre de risco anual ~13.75% ou CDI do período)
            ret_anualizado = ((1.0 + ret_total_pct / 100.0) ** (365.0 / dias_periodo) - 1.0) * 100.0
            taxa_livre_risco = 13.75
            sharpe = (ret_anualizado - taxa_livre_risco) / vol_anual if vol_anual > 0 else 0.0

            c_r1, c_r2, c_r3, c_r4 = st.columns(4)
            c_r1.metric("Volatilidade Anual", f"{vol_anual:.2f}%", help="Mede a oscilação da carteira no período.")
            c_r2.metric(
                "Índice de Sharpe",
                f"{sharpe:.2f}",
                "Bom (> 1.0)" if sharpe >= 1.0 else ("Neutro" if sharpe >= 0 else "Abaixo do CDI"),
                delta_color="normal" if sharpe >= 0 else "off",
            )
            c_r3.metric("IPCA no Período", f"{ipca_periodo:.2f}%")
            c_r4.metric(
                "Ganho Real (acima IPCA)",
                f"{rent_real_pct:.2f}%",
                "Acima da inflação" if rent_real_pct > 0 else "Abaixo da inflação",
                delta_color="normal" if rent_real_pct > 0 else "off",
            )

            # --- DIAGNÓSTICO AUTOMÁTICO DE RISCO & RENTABILIDADE ---
            if vol_anual < 10:
                txt_vol = f"**Oscilação baixa ({vol_anual:.2f}%):** sua carteira está se comportando de forma defensiva, com pouca variação diária."
            elif vol_anual <= 18:
                txt_vol = f"**Oscilação moderada ({vol_anual:.2f}%):** nível saudável para uma carteira mista de Ações e FIIs (abaixo da volatilidade típica do Ibovespa)."
            else:
                txt_vol = f"**Oscilação alta ({vol_anual:.2f}%):** a carteira está sofrendo variações mais fortes no período, exigindo estômago para quedas pontuais."

            if sharpe >= 1.0:
                txt_sharpe = f"**Eficiência excelente (Sharpe {sharpe:.2f}):** você está sendo muito bem remunerado pelo risco que correu acima do CDI."
            elif sharpe > 0:
                txt_sharpe = f"**Eficiência positiva (Sharpe {sharpe:.2f}):** a carteira superou o CDI, compensando o risco assumido."
            else:
                txt_sharpe = f"**Abaixo do CDI no período (Sharpe {sharpe:.2f}):** no recorte atual, a renda fixa livre de risco (CDI) rendeu mais que a carteira. Isso é comum em fases de queda da bolsa ou abertura de juros — observe se o período analisado é curto."

            if rent_real_pct > 0:
                txt_real = f"**Ganho real positivo (+{rent_real_pct:.2f}% acima do IPCA de {ipca_periodo:.2f}%):** seu patrimônio cresceu acima da inflação, aumentando seu poder de compra."
            else:
                txt_real = f"**Perda real momentânea ({rent_real_pct:.2f}% frente ao IPCA de {ipca_periodo:.2f}%):** a variação da cota ficou abaixo da inflação neste recorte. Lembre-se de avaliar junto com os **proventos reinvestidos** e o horizonte de longo prazo."

            if rent_real_pct > 0 and sharpe > 0:
                st.success(f"🧭 **Leitura da Carteira:** {txt_vol}\n\n• {txt_sharpe}\n\n• {txt_real}")
            elif rent_real_pct <= 0 and sharpe <= 0:
                st.warning(f"🧭 **Leitura da Carteira:** {txt_vol}\n\n• {txt_sharpe}\n\n• {txt_real}")
            else:
                st.info(f"🧭 **Leitura da Carteira:** {txt_vol}\n\n• {txt_sharpe}\n\n• {txt_real}")

            with st.expander("📘 O que significa cada indicador?", expanded=False):
                st.markdown(
                    "- **Volatilidade Anual:** mede o quanto o valor da sua carteira sobe e desce. Quanto menor, mais estável.\n"
                    "- **Índice de Sharpe:** mostra se o risco valeu a pena frente ao CDI. Acima de `0` bateu o CDI; acima de `1,0` é considerado excelente.\n"
                    "- **IPCA no Período:** inflação oficial acumulada no intervalo analisado.\n"
                    "- **Ganho Real (acima do IPCA):** o quanto seu dinheiro realmente cresceu em poder de compra depois de descontar a inflação."
                )
with aba_graficos:
    resumo_valores = (
        df_equilibrio.groupby("Classe")[["Valor Atual (R$)", "Déficit (R$)", "Peso Atual (%)", "Peso Ideal (%)"]]
        .sum()
        .reset_index()
        .sort_values("Peso Ideal (%)", ascending=False)
    )

    col_g1, col_g2 = st.columns([3, 2])

    with col_g1:
        st.subheader("Comparativo: Peso Atual vs. Peso Ideal (%)")
        fig_bar = go.Figure()
        fig_bar.add_trace(go.Bar(
            x=resumo_valores["Classe"],
            y=resumo_valores["Peso Atual (%)"],
            name="Peso Atual (%)",
            marker_color="#00C49A",
            text=resumo_valores["Peso Atual (%)"].apply(lambda v: f"{v:.1f}%"),
            textposition="outside",
        ))
        fig_bar.add_trace(go.Bar(
            x=resumo_valores["Classe"],
            y=resumo_valores["Peso Ideal (%)"],
            name="Peso Ideal (%)",
            marker_color="#4A6FE3",
            text=resumo_valores["Peso Ideal (%)"].apply(lambda v: f"{v:.1f}%"),
            textposition="outside",
        ))
        fig_bar.update_layout(
            barmode="group",
            height=420,
            margin=dict(t=30, b=20, l=10, r=10),
            yaxis=dict(title="Percentual (%)", range=[0, max(resumo_valores["Peso Atual (%)"].max(), resumo_valores["Peso Ideal (%)"].max()) * 1.2]),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig_bar, use_container_width=True)

    with col_g2:
        st.subheader("Distribuição por Classe (R$)")
        fig_donut = px.pie(
            resumo_valores[resumo_valores["Valor Atual (R$)"] > 0],
            values="Valor Atual (R$)",
            names="Classe",
            hole=0.5,
            color_discrete_sequence=px.colors.qualitative.Set2,
        )
        fig_donut.update_traces(textposition="inside", textinfo="percent+label")
        fig_donut.update_layout(
            height=420,
            margin=dict(t=30, b=20, l=10, r=10),
            showlegend=False,
        )
        st.plotly_chart(fig_donut, use_container_width=True)

    st.divider()

    st.subheader(f"🏭 Exposição por Setor ({classe_botao})")
    resumo_setor = (
        df_visao_classe[df_visao_classe["Valor Atual (R$)"] > 0]
        .groupby("Setor")[["Valor Atual (R$)", "Peso Atual (%)", "Peso Ideal (%)"]]
        .sum()
        .reset_index()
        .sort_values("Valor Atual (R$)", ascending=True)
    )
    if not resumo_setor.empty:
        fig_setor = px.bar(
            resumo_setor,
            x="Peso Atual (%)",
            y="Setor",
            orientation="h",
            text=resumo_setor["Peso Atual (%)"].apply(lambda v: f"{v:.1f}%"),
            color="Peso Atual (%)",
            color_continuous_scale="Tealgrn",
        )
        fig_setor.update_traces(textposition="outside")
        fig_setor.update_layout(
            height=max(320, len(resumo_setor) * 32),
            margin=dict(t=10, b=20, l=10, r=40),
            coloraxis_showscale=False,
            xaxis=dict(title="Participação na Carteira (%)", range=[0, resumo_setor["Peso Atual (%)"].max() * 1.2]),
            yaxis=dict(title=""),
        )
        st.plotly_chart(fig_setor, use_container_width=True)
    st.divider()
    st.subheader("🎯 Radar de Concentração (Setor e Classe)")

    if "df_exibir" in locals() and not df_exibir.empty:
        total_sel = float(df_exibir["Valor Atual (R$)"].sum())
        if total_sel > 0:
            col_rad1, col_rad2 = st.columns(2)

            with col_rad1:
                df_setor = (
                    df_exibir.groupby("Setor", as_index=False)["Valor Atual (R$)"]
                    .sum()
                    .sort_values("Valor Atual (R$)", ascending=False)
                )
                df_setor["Peso (%)"] = (df_setor["Valor Atual (R$)"] / total_sel) * 100.0
                alertas_setor = df_setor[df_setor["Peso (%)"] > 25.0]
                if not alertas_setor.empty:
                    msgs = [f"**{r['Setor']}** ({r['Peso (%)']:.1f}%)" for _, r in alertas_setor.iterrows()]
                    st.warning("⚠️ Concentração > 25% por Setor: " + ", ".join(msgs))
                else:
                    st.success("✅ Boa diversificação setorial (nenhum setor acima de 25%).")

            with col_rad2:
                df_cls = (
                    df_exibir.groupby("Classe", as_index=False)["Valor Atual (R$)"]
                    .sum()
                    .sort_values("Valor Atual (R$)", ascending=False)
                )
                df_cls["Peso (%)"] = (df_cls["Valor Atual (R$)"] / total_sel) * 100.0
                alertas_cls = df_cls[df_cls["Peso (%)"] > 50.0]
                if not alertas_cls.empty:
                    msgs_c = [f"**{r['Classe']}** ({r['Peso (%)']:.1f}%)" for _, r in alertas_cls.iterrows()]
                    st.info("ℹ️ Concentração > 50% em uma Classe: " + ", ".join(msgs_c))
                else:
                    st.success("✅ Equilíbrio saudável entre classes de ativos.")

    st.divider()
    st.subheader("💸 Simulador de Renda Passiva (Projeção de Dividendos)")
    st.caption("Simule o crescimento do patrimônio e da renda mensal em dividendos reinvestindo os proventos:")

    pat_inicial_sim = float(df_exibir["Valor Atual (R$)"].sum()) if ("df_exibir" in locals() and not df_exibir.empty) else 10000.0

    descontar_ir_eua = st.checkbox(
        "Descontar 30% de imposto na fonte sobre dividendos dos EUA (Stocks, REITs e ETFs)",
        value=True,
    )

    # Calcula o DY médio ponderado real da carteira (B3 via Fundamentus + Exterior via Yahoo Finance)
    dy_padrao = 8.5
    origem_dy = "estimativa padrão"
    try:
        fund_sim = obter_fundamentos_b3()
        if "df_exibir" in locals() and not df_exibir.empty:
            classes_eua = {"STOCKS", "REITS", "ETF EUA"}
            tks_eua = tuple(sorted(set(
                df_exibir[df_exibir["Classe"].isin(classes_eua)]["Ativo"]
                .astype(str).str.strip().str.upper()
            )))
            dy_eua_map = obter_dy_internacional(tks_eua, descontar_ir_eua) if tks_eua else {}

            soma_val_dy = 0.0
            soma_pesos_dy = 0.0
            tem_eua_valido = False
            for _, r_sim in df_exibir.iterrows():
                tk_s = str(r_sim.get("Ativo", "")).replace(".SA", "").strip().upper()
                cls_s = str(r_sim.get("Classe", "")).upper()
                val_s = float(r_sim.get("Valor Atual (R$)", 0.0))
                if val_s <= 0:
                    continue

                dy_at = None
                if cls_s in classes_eua:
                    dy_at = dy_eua_map.get(tk_s)
                    if dy_at is not None and dy_at > 0:
                        tem_eua_valido = True
                elif fund_sim and tk_s in fund_sim:
                    dy_at = fund_sim[tk_s].get("DY (%)")

                if dy_at is not None and dy_at > 0:
                    soma_val_dy += val_s * float(dy_at)
                    soma_pesos_dy += val_s

            if soma_pesos_dy > 0:
                dy_real = round(soma_val_dy / soma_pesos_dy, 2)
                dy_padrao = min(max(dy_real, 2.0), 15.0)
                escopo_txt = "B3 + Exterior" if tem_eua_valido else "carteira B3"
                origem_dy = f"média ponderada real ({escopo_txt}): {dy_real:.2f}%"
    except Exception:
        pass

    cs1, cs2, cs3 = st.columns(3)
    aporte_mensal = cs1.number_input("Aporte Mensal (R$)", min_value=0.0, value=1000.0, step=100.0)
    dy_anual_sim = cs2.slider(
        f"DY Médio Anual (%) — {origem_dy}",
        min_value=2.0,
        max_value=15.0,
        value=float(dy_padrao),
        step=0.1,
    )
    anos_sim = cs3.slider("Horizonte (Anos)", min_value=1, max_value=30, value=10)

    taxa_mensal = (1.0 + dy_anual_sim / 100.0) ** (1.0 / 12.0) - 1.0
    saldo = pat_inicial_sim
    projecao = []
    for ano in range(1, anos_sim + 1):
        for _ in range(12):
            saldo = saldo * (1.0 + taxa_mensal) + aporte_mensal
        renda_mensal_est = (saldo * (dy_anual_sim / 100.0)) / 12.0
        projecao.append({
            "Ano": f"Ano {ano:02d}",
            "Patrimônio Projetado (R$)": round(saldo, 2),
            "Renda Passiva Mensal (R$)": round(renda_mensal_est, 2),
        })

    df_proj = pd.DataFrame(projecao)
    mp1, mp2 = st.columns(2)
    mp1.metric(f"Patrimônio em {anos_sim} anos", f"R$ {df_proj.iloc[-1]['Patrimônio Projetado (R$)']:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    mp2.metric(f"Renda Passiva Mensal no Ano {anos_sim}", f"R$ {df_proj.iloc[-1]['Renda Passiva Mensal (R$)']:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))

    st.bar_chart(df_proj.set_index("Ano")[["Renda Passiva Mensal (R$)"]])
with aba_mapa:
    st.subheader("🗺️ Mapa de Calor das Ações — B3 / Ibovespa (Tempo Real)")
    st.caption("Passe o mouse sobre os blocos para ver a variação diária de cada empresa e setor da bolsa brasileira.")

    tradingview_html = """
    <div class="tradingview-widget-container" style="height:600px;width:100%;">
      <div class="tradingview-widget-container__widget" style="height:100%;width:100%;"></div>
      <script type="text/javascript" src="https://s3.tradingview.com/external-embedding/embed-widget-stock-heatmap.js" async>
      {
        "exchanges": ["BMFBOVESPA"],
        "dataSource": "IBOV",
        "grouping": "sector",
        "blockSize": "market_cap_basic",
        "blockColor": "change",
        "locale": "br",
        "symbolUrl": "",
        "colorTheme": "dark",
        "hasTopBar": true,
        "isDataSetEnabled": true,
        "isZoomEnabled": true,
        "hasSymbolTooltip": true,
        "isMonoSize": false,
        "width": "100%",
        "height": "600"
      }
      </script>
    </div>
    """
    components.html(tradingview_html, height=620)

with aba_mercado:
    col_news, col_analistas = st.columns(2)

    with col_news:
        st.subheader("📰 Principais Notícias de Investimentos Hoje")
        st.caption("Atualizado automaticamente com as manchetes do mercado financeiro:")
        noticias_dia = buscar_noticias_rss("Ibovespa bolsa de valores ações dividendos mercado financeiro", limite=15)
        if not noticias_dia:
            st.info("Não foi possível carregar as notícias no momento.")
        else:
            fontes_bloqueadas = ["estadão", "estadao", "valor econômico", "valor economico", "folha", "exame", "o globo"]
            for n in noticias_dia:
                if any(b in n["fonte"].lower() for b in fontes_bloqueadas):
                    continue
                st.markdown(f"**[{n['titulo']}]({n['link']})**\n\n*{n['fonte']} • {n['data']}*")
                st.divider()

    with col_analistas:
        st.subheader("🏦 Radar & Recomendações dos Analistas (Brasil)")
        st.caption("Relatórios recentes de casas de análise (BTG, XP, Itaú BBA, Genial, Safra, Ágora):")

        ativos_carteira_lista = sorted(df_carteira["Ativo"].unique().tolist())
        filtro_ativo = st.selectbox(
            "Filtrar recomendações para um ativo específico da sua carteira (ou Geral):",
            options=["CARTEIRAS RECOMENDADAS (GERAL)"] + ativos_carteira_lista,
        )

        filtro_abertos = " -site:estadao.com.br -site:valor.globo.com -site:folha.uol.com.br -site:exame.com -site:oglobo.globo.com"

        if filtro_ativo == "CARTEIRAS RECOMENDADAS (GERAL)":
            query_analistas = "(carteira recomendada OR recomendação) (ações OR dividendos OR FIIs) (BTG OR XP OR Itaú OR Genial OR Safra)" + filtro_abertos
        else:
            ticker_limpo = filtro_ativo.replace(".SA", "")
            query_analistas = f"{ticker_limpo} (recomendação OR preço-alvo OR análise OR BTG OR XP OR Itaú OR Genial)" + filtro_abertos

        recomendacoes = buscar_noticias_rss(query_analistas, limite=12)
        fontes_bloqueadas = ["estadão", "estadao", "e-investidor", "einvestidor", "valor econômico", "valor economico", "folha", "exame", "o globo"]
        recomendacoes_abertas = [
            r for r in recomendacoes
            if not any(b in r["fonte"].lower() or b in r["link"].lower() for b in fontes_bloqueadas)
        ]

        if not recomendacoes_abertas:
            st.info("Nenhuma recomendação recente em portais abertos encontrada para essa busca.")
        else:
            for r in recomendacoes_abertas[:6]:
                st.markdown(f"**[{r['titulo']}]({r['link']})**\n\n*{r['fonte']} • {r['data']}*")
                st.divider()
# ================= GUIA EDUCACIONAL: BAZIN & GRAHAM =================
st.divider()
with st.expander("📘 Entenda os Alertas de Pré-Compra: Métodos Bazin e Graham"):
    col_bazin, col_graham = st.columns(2)

    with col_bazin:
        st.markdown("### 💰 Método Décio Bazin (Preço Teto)")
        st.markdown(
            """
            Focado em **renda passiva e dividendos**. A proposta de Décio Bazin é comprar ações
            que paguem, no mínimo, **6% de Dividend Yield ao ano** sobre o valor investido.

            * **Fórmula do Preço Teto:**
              `Preço Teto = Dividendo Médio Anual ÷ 0,06`
            * **Como ler no alerta:** quando a cotação atual está **abaixo do Preço Teto**,
              significa que, mantendo o histórico de proventos, o ativo oferece um retorno
              em dividendos superior a 6% ao ano.
            """
        )

    with col_graham:
        st.markdown("### 📊 Método Benjamin Graham (Valor Intrínseco)")
        st.markdown(
            """
            Focado em **Value Investing (comprar barato com margem de segurança)**. Benjamin Graham
            combina lucro e patrimônio para estimar o "preço justo" de uma empresa sólida.

            * **Fórmula do Preço Justo:**
              `Preço Justo = √(22,5 × LPA × VPA)`
              *(onde **LPA** é o Lucro por Ação e **VPA** é o Valor Patrimonial por Ação)*
            * **Como ler no alerta:** quando a cotação atual está **abaixo do Preço Justo**
              (especialmente com uma margem de segurança), o ativo pode estar descontado
              em relação aos seus fundamentos.
            """
        )

    st.caption(
        "💡 *Nota:* Ambos os métodos são filtros quantitativos para estudo inicial e não substituem "
        "a análise qualitativa da empresa (endividamento, governança, setor e consistência dos lucros)."
    )
# ======================================================================



# ================= AVISO LEGAL (COMPLIANCE CVM) =================
st.divider()
st.markdown(
    """
    <div style="text-align: center; color: #888888; font-size: 0.80rem; padding: 10px 0;">
        <strong>Aviso Legal:</strong> O <strong>Gestor Inteligente de Aportes</strong> é uma ferramenta exclusivamente educacional
        e de organização pessoal de dados. As informações, cálculos, indicadores e sugestões de balanceamento exibidos
        não constituem recomendação de compra, venda ou manutenção de ativos financeiros, tampouco consultoria ou análise
        de valores mobiliários nos termos da regulamentação da CVM. Decisões de investimento são de inteira responsabilidade do usuário.
    </div>
    """,
    unsafe_allow_html=True,
)
# ================================================================
