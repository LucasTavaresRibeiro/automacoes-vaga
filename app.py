import base64
import json
import os
import sqlite3
import pandas as pd
import requests
import streamlit as st

from config.keywords import (
    INCLUIR_VAGAS_INGLES_PADRAO,
    JANELA_DIAS_PADRAO,
    MAX_PAGINAS_PADRAO,
)
from core.contract_classifier import detectar_categoria, detectar_modalidade
from core.deduplicator import normalizar_url, gerar_chave_dedup
from CPTMR import orquestrar_sistema
from database.db_manager import JobDatabase, identificar_portal_por_url
from scrapers.registry import TODOS_PORTAIS_NOMES

st.set_page_config(page_title="Job Hunter AI", layout="wide", page_icon="🎯")

st.title("🤖 Job Hunter - Painel de Vagas")
st.markdown("Curador multi-portais focado em vagas **PJ, Cooperado, Freelancer & Temporário** (Remoto Brasil).")

# Ordem de prioridade de exibição por regime de contratação
ORDEM_REGIME = {
    "PJ": 1,
    "Cooperado": 2,
    "Freelancer / Autônomo": 3,
    "Temporário": 4,
    "CLT ou PJ": 5,
    "Indefinido": 6,
}

OPCOES_REGIME = [
    "PJ",
    "Cooperado",
    "Freelancer / Autônomo",
    "Temporário",
    "CLT ou PJ",
    "Indefinido",
]

OPCOES_CATEGORIA = [
    "RPA / UiPath",
    "Sustentação",
    "Suporte / HelpDesk",
    "Infraestrutura / Redes",
    "Sistemas / TI",
]


def sincronizar_db_github() -> tuple[bool, str]:
    """
    Se GITHUB_TOKEN estiver configurado nos Secrets do Streamlit Cloud (ou no .env),
    faz o commit automático do banco_vagas.db direto no GitHub para nunca perder marcações.
    """
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        try:
            token = st.secrets.get("GITHUB_TOKEN")
        except Exception:
            token = None
    if not token:
        return False, "GITHUB_TOKEN não configurado."

    repo = "LucasTavaresRibeiro/automacoes-vaga"
    path = "banco_vagas.db"
    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    try:
        r_get = requests.get(url, headers=headers, timeout=15)
        sha = r_get.json().get("sha") if r_get.status_code == 200 else None
        with open(path, "rb") as f:
            content_b64 = base64.b64encode(f.read()).decode("utf-8")
        payload = {
            "message": "chore(ui): salva candidaturas e lixeira pelo painel Streamlit",
            "content": content_b64,
            "branch": "main",
        }
        if sha:
            payload["sha"] = sha
        r_put = requests.put(url, headers=headers, json=payload, timeout=20)
        if r_put.status_code in [200, 201]:
            return True, "Salvo no GitHub com sucesso!"
        return False, f"Erro GitHub ({r_put.status_code})"
    except Exception as e:
        return False, str(e)


def load_data() -> tuple[pd.DataFrame, dict | None]:
    try:
        db = JobDatabase()
        db.inicializar_banco()
        relatorio = db.obter_ultimo_relatorio()
        conn = sqlite3.connect("banco_vagas.db")
        df = pd.read_sql_query(
            """
            SELECT
                ID_Vaga, Titulo, Empresa, Localizacao, Descricao, Data_Coleta, Status,
                Portal, Tipo_Contrato, Modalidade, Categoria, Score_Aderencia,
                Outras_Fontes, Data_Publicacao
            FROM vagas
            """,
            conn,
        )
        conn.close()
        if not df.empty:
            df["Portal"] = df.apply(
                lambda r: r["Portal"] if pd.notna(r["Portal"]) and str(r["Portal"]).strip() else identificar_portal_por_url(r["ID_Vaga"]),
                axis=1,
            )
            df["Tipo_Contrato"] = df["Tipo_Contrato"].fillna("Indefinido").replace("", "Indefinido")
            df["Modalidade"] = df.apply(
                lambda r: r["Modalidade"] if pd.notna(r["Modalidade"]) and str(r["Modalidade"]).strip() else detectar_modalidade("", str(r["Localizacao"] or ""), str(r["Titulo"] or ""), str(r["Descricao"] or ""), str(r["Portal"] or "")),
                axis=1,
            )
            df["Categoria"] = df.apply(
                lambda r: r["Categoria"] if pd.notna(r["Categoria"]) and str(r["Categoria"]).strip() else detectar_categoria(str(r["Titulo"] or ""), str(r["Descricao"] or "")),
                axis=1,
            )
            df["Score_Aderencia"] = pd.to_numeric(df["Score_Aderencia"], errors="coerce").fillna(50).astype(int)
            df["Outras_Fontes"] = df["Outras_Fontes"].fillna("")
            df["Data_Publicacao"] = df["Data_Publicacao"].fillna("")
        return df, relatorio
    except Exception as e:
        st.error(f"Erro ao carregar banco: {e}")
        return pd.DataFrame(), None


def atualizar_status_vagas_lote(ids_vagas: list, novo_status: str) -> None:
    if not ids_vagas:
        return
    try:
        conn = sqlite3.connect("banco_vagas.db")
        cursor = conn.cursor()
        for id_vaga in ids_vagas:
            cursor.execute("UPDATE vagas SET Status = ? WHERE ID_Vaga = ?", (novo_status, id_vaga))
        conn.commit()
        conn.close()
        sincronizar_db_github()
    except Exception as e:
        st.error(f"Erro ao atualizar: {e}")


# ==========================================
# SIDEBAR - PAINEL DE CONTROLE
# ==========================================
st.sidebar.header("Painel de Controle")

with st.sidebar.expander("⚙️ Configurações de Coleta", expanded=False):
    janela_dias_cfg = st.slider("Janela de busca (dias)", min_value=7, max_value=45, value=JANELA_DIAS_PADRAO, step=1)
    max_paginas_cfg = st.slider("Profundidade (páginas/portal)", min_value=1, max_value=8, value=MAX_PAGINAS_PADRAO, step=1)
    incluir_vagas_ingles_cfg = st.checkbox(
        "🌍 Incluir vagas internacionais em inglês (RemoteOK, Remotive, Himalayas, WWR)",
        value=INCLUIR_VAGAS_INGLES_PADRAO,
        help="Desligado por padrão para manter o foco 100% em vagas brasileiras (PT-BR).",
    )

if st.sidebar.button("🚀 Rodar Robô de Coleta", type="primary", use_container_width=True):
    with st.sidebar.status("Executando varredura multi-portais...", expanded=True) as status_box:
        log_placeholder = st.empty()

        def atualizar_progresso(msg: str):
            log_placeholder.markdown(f"**Status:** {msg}")

        resultado = orquestrar_sistema(
            callback_progresso=atualizar_progresso,
            max_paginas=max_paginas_cfg,
            janela_dias=janela_dias_cfg,
            incluir_vagas_ingles=incluir_vagas_ingles_cfg,
        )
        sincronizar_db_github()
        status_box.update(
            label=f"✅ Concluído! +{resultado['novas']} novas | {resultado['clt_puro']} CLT bloqueadas | {resultado['encerradas']} encerradas",
            state="complete",
            expanded=False,
        )
    st.rerun()

if st.sidebar.button("🔎 Verificar Vagas Encerradas", use_container_width=True):
    with st.sidebar.status("Auditando links, regime, modalidade e data (máx 45 dias)...", expanded=True) as status_box:
        db = JobDatabase()
        db.inicializar_banco()
        stats = db.auditar_vagas_encerradas(max_dias=45, remover_invalidas=False)
        sincronizar_db_github()
        limpas = stats["removidas_clt"] + stats["removidas_modalidade"] + stats["removidas_antigas"] + stats["removidas_quebradas"]
        status_box.update(
            label=(
                f"✔️ Auditoria: {stats['encerradas']} encerrada(s) | "
                f"{limpas} CLT/Híbrido/Antiga removida(s) | "
                f"{stats['ativas']} ativa(s) | {stats['nao_verificadas']} não verif."
            ),
            state="complete",
            expanded=False,
        )
    st.rerun()

df, ultimo_relatorio = load_data()

# ==========================================
# MÉTRICAS PRINCIPAIS
# ==========================================
if df.empty:
    st.warning("Nenhuma vaga encontrada ainda. Clique em **'🚀 Rodar Robô de Coleta'** na barra lateral!")
else:
    status_ativos = ["Coletada", "Aberta", "Analisada"]
    total_ativas = len(df[df["Status"].isin(status_ativos)])
    total_aplicadas = len(df[df["Status"] == "Candidatado"])
    total_descartadas = len(df[df["Status"] == "Descartada"])
    total_encerradas = len(df[df["Status"] == "Encerrada"])

    col_a, col_b, col_c, col_d = st.columns(4)
    col_a.metric("🟢 Vagas na Fila", total_ativas)
    col_b.metric("✅ Candidatadas", total_aplicadas)
    col_c.metric("🗑️ Lixeira (Descartadas)", total_descartadas)
    col_d.metric("🚫 Encerradas", total_encerradas)

    # Relatório compacto da última coleta
    if ultimo_relatorio:
        tot = ultimo_relatorio.get("totais") or {}
        dt_exec = ultimo_relatorio.get("data_execucao", "")
        dur = ultimo_relatorio.get("duracao_segundos", 0)
        with st.expander(
            f"📊 Relatório da Última Coleta ({dt_exec} • {dur}s) — "
            f"+{tot.get('novas', 0)} novas | {tot.get('brutas', 0)} brutas | "
            f"{tot.get('clt_puro', 0)} CLT descartadas",
            expanded=False,
        ):
            portais_rel = ultimo_relatorio.get("portais") or []
            if portais_rel:
                df_rel = pd.DataFrame(portais_rel)
                df_rel = df_rel.rename(columns={
                    "portal": "Portal",
                    "status": "Status",
                    "brutas": "Brutas",
                    "descartadas_clt": "Descart. CLT",
                    "descartadas_ruido": "Descart. Ruído/Mod.",
                    "ignoradas_dup": "Dup./Histórico",
                    "novas": "Novas na Fila",
                    "observacao": "Observação",
                })
                cols_rel = ["Portal", "Status", "Brutas", "Descart. CLT", "Descart. Ruído/Mod.", "Dup./Histórico", "Novas na Fila", "Observação"]
                cols_rel = [c for c in cols_rel if c in df_rel.columns]
                st.dataframe(df_rel[cols_rel], use_container_width=True, hide_index=True)

    tab1, tab2, tab3, tab4 = st.tabs([
        "📋 Fila de Vagas Abertas",
        "✅ Minhas Candidaturas",
        "🗑️ Lixeira (Sem Interesse)",
        "🚫 Vagas Encerradas",
    ])

    with tab1:
        st.subheader("Vagas Ativas para Avaliar")
        st.caption(
            "💡 Prioridade automática: **PJ / Cooperado / Freelancer / Temporário** com maior aderência no topo. "
            "Marque **✅ Candidatou?**, **🗑️ Lixeira?** ou **🚫 Encerrada?** para mover e bloquear retorno."
        )

        df_ativas_base = df[df["Status"].isin(status_ativos)].copy()

        # Portais dinâmicos (todos os configurados + quaisquer encontrados na fila)
        portais_disp = sorted(set(TODOS_PORTAIS_NOMES) | set(df_ativas_base["Portal"].unique().tolist()))

        if "filtro_portais_sel" not in st.session_state:
            st.session_state["filtro_portais_sel"] = portais_disp
        else:
            # Garante que portais novos entrem automaticamente
            st.session_state["filtro_portais_sel"] = [
                p for p in st.session_state["filtro_portais_sel"] if p in portais_disp
            ]

        f_col1, f_col2 = st.columns([2, 3])
        with f_col1:
            termo = st.text_input("🔎 Buscar por título, empresa ou palavra-chave")
        with f_col2:
            p_sub1, p_sub2, p_sub3 = st.columns([6, 1, 1])
            with p_sub2:
                st.write("")
                st.write("")
                if st.button("Todos", key="btn_portais_todos", use_container_width=True):
                    st.session_state["filtro_portais_sel"] = portais_disp
                    st.rerun()
            with p_sub3:
                st.write("")
                st.write("")
                if st.button("Limpar", key="btn_portais_limpar", use_container_width=True):
                    st.session_state["filtro_portais_sel"] = []
                    st.rerun()
            with p_sub1:
                portais_sel = st.multiselect(
                    "🌐 Filtrar Portal",
                    options=portais_disp,
                    key="filtro_portais_sel",
                )

        f_col3, f_col4, f_col5 = st.columns([3, 3, 2])
        with f_col3:
            regimes_disp = [r for r in OPCOES_REGIME if r in set(df_ativas_base["Tipo_Contrato"].unique()) or r != ""]
            ocultar_indefinido = False
        with f_col5:
            st.write("")
            ocultar_indefinido = st.checkbox("Ocultar 'Indefinido' (só PJ/Não-CLT confirmadas)", value=False)
        with f_col3:
            default_regimes = [r for r in regimes_disp if not (ocultar_indefinido and r == "Indefinido")]
            regimes_sel = st.multiselect(
                "📄 Regime / Contrato",
                options=regimes_disp,
                default=default_regimes,
            )
        with f_col4:
            cats_sel = st.multiselect(
                "🏷️ Área / Categoria",
                options=OPCOES_CATEGORIA,
                default=OPCOES_CATEGORIA,
            )

        df_fila = df_ativas_base[
            df_ativas_base["Portal"].isin(portais_sel)
            & df_ativas_base["Tipo_Contrato"].isin(regimes_sel)
            & df_ativas_base["Categoria"].isin(cats_sel)
        ].copy()

        if termo:
            df_fila = df_fila[
                df_fila["Titulo"].str.contains(termo, case=False, na=False)
                | df_fila["Empresa"].str.contains(termo, case=False, na=False)
                | df_fila["Descricao"].str.contains(termo, case=False, na=False)
            ]

        # Ordenação inteligente: Prioridade de regime -> Score -> Data mais recente
        df_fila["_ordem_regime"] = df_fila["Tipo_Contrato"].map(ORDEM_REGIME).fillna(99)
        df_fila = df_fila.sort_values(
            by=["_ordem_regime", "Score_Aderencia", "Data_Coleta"],
            ascending=[True, False, False],
        )

        st.markdown(f"**Exibindo {len(df_fila)} de {len(df_ativas_base)} vaga(s) ativa(s)**")

        if not df_fila.empty:
            df_view = df_fila[
                ["Titulo", "Empresa", "Portal", "Tipo_Contrato", "Modalidade", "Categoria", "Score_Aderencia", "ID_Vaga", "Data_Publicacao", "Data_Coleta", "Outras_Fontes"]
            ].copy()
            df_view.insert(0, "Candidatou?", False)
            df_view.insert(1, "Lixeira?", False)
            df_view.insert(2, "Encerrada?", False)

            edited_df = st.data_editor(
                df_view,
                use_container_width=True,
                hide_index=True,
                disabled=[
                    "Titulo", "Empresa", "Portal", "Tipo_Contrato", "Modalidade",
                    "Categoria", "Score_Aderencia", "ID_Vaga", "Data_Publicacao", "Data_Coleta", "Outras_Fontes"
                ],
                column_config={
                    "Candidatou?": st.column_config.CheckboxColumn("✅ Candidatou?", default=False),
                    "Lixeira?": st.column_config.CheckboxColumn("🗑️ Lixeira?", default=False),
                    "Encerrada?": st.column_config.CheckboxColumn("🚫 Encerrada?", default=False),
                    "Titulo": st.column_config.TextColumn("Vaga", width="large"),
                    "Empresa": st.column_config.TextColumn("Empresa", width="medium"),
                    "Portal": st.column_config.TextColumn("Portal", width="small"),
                    "Tipo_Contrato": st.column_config.TextColumn("Regime", width="small"),
                    "Modalidade": st.column_config.TextColumn("Modalidade", width="small"),
                    "Categoria": st.column_config.TextColumn("Área", width="small"),
                    "Score_Aderencia": st.column_config.ProgressColumn(
                        "Score", min_value=0, max_value=100, format="%d%%", width="small"
                    ),
                    "ID_Vaga": st.column_config.LinkColumn("Link", display_text="Acessar Vaga"),
                    "Data_Publicacao": st.column_config.TextColumn("Publicada em", width="small"),
                    "Data_Coleta": st.column_config.DatetimeColumn("Coletada em", format="DD/MM/YYYY HH:mm"),
                    "Outras_Fontes": st.column_config.TextColumn("Também em", width="small"),
                },
            )

            ids_candidatadas = edited_df[edited_df["Candidatou?"] == True]["ID_Vaga"].tolist()
            ids_lixeira = edited_df[edited_df["Lixeira?"] == True]["ID_Vaga"].tolist()
            ids_encerradas = edited_df[edited_df["Encerrada?"] == True]["ID_Vaga"].tolist()

            if ids_candidatadas or ids_lixeira or ids_encerradas:
                atualizar_status_vagas_lote(ids_candidatadas, "Candidatado")
                atualizar_status_vagas_lote(ids_lixeira, "Descartada")
                atualizar_status_vagas_lote(ids_encerradas, "Encerrada")
                st.rerun()
        else:
            st.info("Nenhuma vaga ativa corresponde aos filtros atuais.")

    with tab2:
        st.subheader(f"✅ Minhas Candidaturas ({total_aplicadas})")
        df_aplicadas = df[df["Status"] == "Candidatado"].copy().sort_values(by="Data_Coleta", ascending=False)

        if not df_aplicadas.empty:
            df_view_app = df_aplicadas[["Titulo", "Empresa", "Portal", "Tipo_Contrato", "ID_Vaga", "Data_Coleta"]].copy()
            df_view_app.insert(0, "Restaurar p/ Fila?", False)
            edited_app = st.data_editor(
                df_view_app,
                use_container_width=True,
                hide_index=True,
                disabled=["Titulo", "Empresa", "Portal", "Tipo_Contrato", "ID_Vaga", "Data_Coleta"],
                column_config={
                    "Restaurar p/ Fila?": st.column_config.CheckboxColumn("↩️ Voltar p/ Fila?"),
                    "Tipo_Contrato": st.column_config.TextColumn("Regime"),
                    "ID_Vaga": st.column_config.LinkColumn("Link da Vaga", display_text="Acessar Vaga"),
                },
                key="editor_candidatadas",
            )
            ids_restaurar = edited_app[edited_app["Restaurar p/ Fila?"] == True]["ID_Vaga"].tolist()
            if ids_restaurar:
                atualizar_status_vagas_lote(ids_restaurar, "Aberta")
                st.rerun()
        else:
            st.info("Você ainda não marcou nenhuma vaga como candidatada.")

    with tab3:
        st.subheader(f"🗑️ Lixeira — Sem Interesse ({total_descartadas})")
        st.caption("Vagas nesta aba ficam bloqueadas permanentemente para o robô nunca mais trazê-las de volta.")
        df_lixeira = df[df["Status"] == "Descartada"].copy().sort_values(by="Data_Coleta", ascending=False)
        if not df_lixeira.empty:
            df_view_lix = df_lixeira[["Titulo", "Empresa", "Portal", "Tipo_Contrato", "ID_Vaga", "Data_Coleta"]].copy()
            df_view_lix.insert(0, "Restaurar p/ Fila?", False)
            edited_lix = st.data_editor(
                df_view_lix,
                use_container_width=True,
                hide_index=True,
                disabled=["Titulo", "Empresa", "Portal", "Tipo_Contrato", "ID_Vaga", "Data_Coleta"],
                column_config={
                    "Restaurar p/ Fila?": st.column_config.CheckboxColumn("↩️ Restaurar p/ Fila?"),
                    "Tipo_Contrato": st.column_config.TextColumn("Regime"),
                    "ID_Vaga": st.column_config.LinkColumn("Link da Vaga", display_text="Acessar Vaga"),
                },
                key="editor_lixeira",
            )
            ids_rest_lix = edited_lix[edited_lix["Restaurar p/ Fila?"] == True]["ID_Vaga"].tolist()
            if ids_rest_lix:
                atualizar_status_vagas_lote(ids_rest_lix, "Aberta")
                st.rerun()
        else:
            st.info("Sua lixeira está vazia.")

    with tab4:
        st.subheader(f"🚫 Vagas Encerradas / Expiradas ({total_encerradas})")
        df_enc = df[df["Status"] == "Encerrada"].copy().sort_values(by="Data_Coleta", ascending=False)
        if not df_enc.empty:
            st.dataframe(
                df_enc[["Titulo", "Empresa", "Portal", "ID_Vaga", "Data_Coleta"]],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "ID_Vaga": st.column_config.LinkColumn("Link da Vaga", display_text="Acessar Vaga")
                },
            )
        else:
            st.info("Nenhuma vaga marcada como encerrada no momento.")

# ==========================================
# SIDEBAR - SINCRONIZAÇÃO E VAGA AVULSA (PRESERVADOS)
# ==========================================
st.sidebar.markdown("---")
st.sidebar.subheader("💾 Salvar Minhas Marcações")

if st.sidebar.button("☁️ Sincronizar com GitHub", use_container_width=True):
    ok, msg = sincronizar_db_github()
    if ok:
        st.sidebar.success(msg)
    else:
        st.sidebar.warning(f"{msg} Use a opção abaixo para copiar/baixar e enviar no chat!")

if not df.empty:
    df_salvas = df[df["Status"].isin(["Candidatado", "Descartada", "Encerrada"])][
        ["ID_Vaga", "Titulo", "Empresa", "Status", "Data_Coleta"]
    ]
    resumo_json = df_salvas.to_json(orient="records", force_ascii=False, indent=2)
    with st.sidebar.expander("📋 Copiar marcações p/ colar aqui no chat"):
        st.caption("Copie o bloco abaixo e cole no chat quando quiser salvar manualmente:")
        st.code(resumo_json, language="json")

st.sidebar.markdown("---")
st.sidebar.subheader("➕ Vaga de Fora?")
nova_vaga_url = st.sidebar.text_input("Cole o link da vaga extra")
if st.sidebar.button("Salvar no Histórico", type="secondary", use_container_width=True):
    if nova_vaga_url:
        try:
            conn = sqlite3.connect("banco_vagas.db")
            cursor = conn.cursor()

            portal_ext = identificar_portal_por_url(nova_vaga_url)
            dominio = portal_ext
            if "gupy.io" in nova_vaga_url:
                d = nova_vaga_url.split("//")[-1].split(".")[0]
                if d != "portal":
                    dominio = d.capitalize()

            cursor.execute(
                """
                INSERT INTO vagas (
                    ID_Vaga, Titulo, Empresa, Localizacao, Descricao, Data_Coleta, Status,
                    Portal, Tipo_Contrato, Modalidade, Categoria, Score_Aderencia, URL_Normalizada, Chave_Dedup
                )
                VALUES (?, ?, ?, ?, ?, datetime('now'), ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    nova_vaga_url.strip(),
                    "Vaga Adicionada Manualmente",
                    dominio,
                    "Remoto",
                    "Adicionada via Link",
                    "Candidatado",
                    portal_ext,
                    "PJ",
                    "Remoto",
                    "Sistemas / TI",
                    80,
                    normalizar_url(nova_vaga_url.strip()),
                    gerar_chave_dedup("Vaga Adicionada Manualmente", dominio),
                ),
            )
            conn.commit()
            conn.close()
            sincronizar_db_github()
            st.sidebar.success("Adicionada ao histórico!")
            st.rerun()
        except sqlite3.IntegrityError:
            st.sidebar.warning("Vaga já existe no banco.")
        except Exception as e:
            st.sidebar.error(f"Erro: {e}")
