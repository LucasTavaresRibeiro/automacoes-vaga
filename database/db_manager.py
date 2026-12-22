import json
import logging
import sqlite3
import requests
from typing import Dict, Any, List, Tuple, Optional
from datetime import datetime

from core.deduplicator import normalizar_url, gerar_chave_dedup
from core.contract_classifier import classificar_vaga
from core.live_validator import (
    MAX_DIAS_VAGA,
    auditar_urls_em_lote,
    data_dentro_da_janela,
    verificar_url_ao_vivo,
)

logger = logging.getLogger(__name__)


def identificar_portal_por_url(url: str) -> str:
    u = str(url or "").lower()
    if "gupy.io" in u:
        return "Gupy"
    if "vagaspj.com.br" in u or "adzuna.com.br" in u:
        return "VagasPJ"
    if "vagas.com.br" in u:
        return "Vagas.com"
    if "solides" in u:
        return "Sólides"
    if "infojobs.com.br" in u:
        return "InfoJobs"
    if "programathor.com.br" in u:
        return "ProgramaThor"
    if "linkedin.com" in u:
        return "LinkedIn"
    if "apinfo.com" in u:
        return "APInfo"
    if "nerdin.com.br" in u:
        return "Nerdin"
    if "geekhunter.com" in u:
        return "GeekHunter"
    if "remotar.com.br" in u:
        return "Remotar"
    if "trampos.co" in u:
        return "Trampos.co"
    if "catho.com.br" in u:
        return "Catho"
    if "indeed.com" in u:
        return "Indeed"
    if "jooble.org" in u:
        return "Jooble"
    if "talent.com" in u:
        return "Talent.com"
    if "empregos.com.br" in u:
        return "Empregos.com.br"
    if "99freelas.com.br" in u:
        return "99Freelas"
    if "workana.com" in u:
        return "Workana"
    if "guiadeti.com.br" in u:
        return "Guia de TI"
    if "github.com/" in u and "/issues/" in u:
        return "GitHub Vagas"
    if "bebee.com" in u:
        return "beBee"
    if any(c in u for c in ["pasqualisolution.com.br", "randstad.com.br", "roberthalf.com", "foursys.com.br"]):
        return "Consultorias TI"
    if any(g in u for g in ["remoteok.com", "remotive.com", "himalayas.app", "weworkremotely.com"]):
        return "Internacional (EN)"
    if any(ats in u for ats in [
        "greenhouse.io", "lever.co", "workable.com", "inhire.app", "quickin.io",
        "pandape.", "reachr.com.br", "recrutei.com.br", "abler.com.br", "jobconvo.com", "mindsight.com.br"
    ]):
        return "ATS Públicos"
    return "Outro"


class JobDatabase:
    def __init__(self, db_path: str = "banco_vagas.db") -> None:
        """Inicializa a conexão com o banco SQLite."""
        self.db_path = db_path
        self.conn = None
        self._conectar()

    def _conectar(self):
        try:
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            logger.info("Conectado ao banco SQLite local com sucesso.")
        except Exception as e:
            logger.error("Erro ao conectar no SQLite: %s", e)
            raise

    def inicializar_banco(self) -> None:
        """
        Cria tabelas se não existirem e aplica migrações não-destrutivas de colunas.
        PRESERVA 100% dos registros históricos (Candidatado, Descartada, Encerrada).
        """
        try:
            cursor = self.conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS vagas (
                    ID_Vaga TEXT PRIMARY KEY,
                    Titulo TEXT,
                    Empresa TEXT,
                    Localizacao TEXT,
                    Descricao TEXT,
                    Data_Coleta TEXT,
                    Score_IA INTEGER,
                    Analise_IA TEXT,
                    Status TEXT
                )
            ''')

            # Migração não-destrutiva de novas colunas
            cursor.execute("PRAGMA table_info(vagas)")
            colunas_existentes = {row["name"] for row in cursor.fetchall()}

            novas_colunas = {
                "Portal": "TEXT",
                "Tipo_Contrato": "TEXT",
                "Modalidade": "TEXT",
                "Categoria": "TEXT",
                "Score_Aderencia": "INTEGER",
                "URL_Normalizada": "TEXT",
                "Chave_Dedup": "TEXT",
                "Outras_Fontes": "TEXT",
                "Data_Publicacao": "TEXT",
            }
            for col, tipo in novas_colunas.items():
                if col not in colunas_existentes:
                    cursor.execute(f"ALTER TABLE vagas ADD COLUMN {col} {tipo}")

            # Índices para deduplicação instantânea
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_vagas_url_norm ON vagas(URL_Normalizada)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_vagas_chave_dedup ON vagas(Chave_Dedup)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_vagas_status ON vagas(Status)")

            # Tabela de relatório da última coleta (sincroniza junto com banco_vagas.db)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS relatorio_coleta (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    Data_Execucao TEXT,
                    Resumo_JSON TEXT
                )
            ''')

            self.conn.commit()
            self._backfill_chaves_historico()
            logger.info("Estrutura do banco de dados verificada/migrada sem perdas.")
        except Exception as e:
            logger.error("Erro ao inicializar o banco: %s", e)
            raise

    def _backfill_chaves_historico(self) -> None:
        """
        Preenche URL_Normalizada, Chave_Dedup e Portal nos registros existentes
        (sem alterar Status nem deletar NENHUM registro histórico).
        """
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT ID_Vaga, Titulo, Empresa, Portal, URL_Normalizada, Chave_Dedup "
            "FROM vagas WHERE URL_Normalizada IS NULL OR URL_Normalizada = '' OR Portal IS NULL OR Portal = ''"
        )
        linhas = cursor.fetchall()
        if not linhas:
            return
        for row in linhas:
            url_norm = normalizar_url(row["ID_Vaga"])
            chave = gerar_chave_dedup(row["Titulo"] or "", row["Empresa"] or "")
            portal = row["Portal"] or identificar_portal_por_url(row["ID_Vaga"])
            cursor.execute(
                "UPDATE vagas SET URL_Normalizada = ?, Chave_Dedup = ?, Portal = ? WHERE ID_Vaga = ?",
                (url_norm, chave, portal, row["ID_Vaga"]),
            )
        self.conn.commit()

    def buscar_duplicata(self, id_vaga: str, titulo: str = "", empresa: str = "") -> Optional[Dict[str, Any]]:
        """
        Verifica duplicidade em TODAS as abas (Aberta, Coletada, Analisada, Candidatado, Descartada, Encerrada)
        por:
          1. ID_Vaga exato
          2. URL_Normalizada (sem UTMs/params de tracking)
          3. Chave_Dedup (título normalizado + empresa normalizada)
        """
        cursor = self.conn.cursor()
        url_norm = normalizar_url(id_vaga)

        cursor.execute(
            "SELECT ID_Vaga, Status, Portal, Outras_Fontes FROM vagas WHERE ID_Vaga = ? OR URL_Normalizada = ? LIMIT 1",
            (id_vaga, url_norm),
        )
        row = cursor.fetchone()
        if row:
            return dict(row)

        chave = gerar_chave_dedup(titulo, empresa)
        if chave:
            cursor.execute(
                "SELECT ID_Vaga, Status, Portal, Outras_Fontes FROM vagas WHERE Chave_Dedup = ? LIMIT 1",
                (chave,),
            )
            row = cursor.fetchone()
            if row:
                return dict(row)

        return None

    def _registrar_outra_fonte(self, id_existente: str, portal_novo: str, portal_atual: str, outras_atuais: str) -> None:
        if not portal_novo or portal_novo == portal_atual:
            return
        existentes = [p.strip() for p in (outras_atuais or "").split(",") if p.strip()]
        if portal_novo not in existentes:
            existentes.append(portal_novo)
            cursor = self.conn.cursor()
            cursor.execute(
                "UPDATE vagas SET Outras_Fontes = ? WHERE ID_Vaga = ?",
                (", ".join(existentes), id_existente),
            )
            self.conn.commit()

    def validar_vaga(self, vaga: dict) -> bool:
        """Mantido por retrocompatibilidade; delega para o novo classificador central."""
        portal = vaga.get("Portal") or identificar_portal_por_url(vaga.get("ID_Vaga", ""))
        res = classificar_vaga(
            titulo=vaga.get("Titulo", ""),
            descricao=vaga.get("Descricao", ""),
            localizacao=vaga.get("Localizacao", ""),
            portal=portal,
            badge_contrato=vaga.get("Badge_Contrato", ""),
            badge_modalidade=vaga.get("Badge_Modalidade", ""),
            exigir_remoto=True,
        )
        return res.aprovada

    def vaga_existe(self, id_vaga: str) -> bool:
        return self.buscar_duplicata(id_vaga) is not None

    def salvar_vaga_classificada(
        self,
        dados_vaga: Dict[str, Any],
        exigir_remoto: bool = True,
    ) -> Tuple[str, Optional[Dict[str, Any]]]:
        """
        Pipeline completo de ingestão de uma vaga:
        1. Checa duplicidade contra TODO o banco (incluindo Candidatado, Descartada, Encerrada).
        2. Classifica regime (descarta CLT Puro), área (anti-ruído), modalidade e calcula score.
        3. Salva no SQLite com metadados completos.

        Retorna (resultado, detalhes):
          resultado in {"SALVA", "DUPLICADA", "CLT_PURO", "RUIDO_AREA", "MODALIDADE", "EXTERIOR", "ENCERRADA", "ERRO"}
        """
        id_vaga = str(dados_vaga.get("ID_Vaga") or "").strip()
        if not id_vaga:
            return "ERRO", None

        titulo = (dados_vaga.get("Titulo") or "").strip()
        empresa = (dados_vaga.get("Empresa") or "Não identificada").strip()
        portal = dados_vaga.get("Portal") or identificar_portal_por_url(id_vaga)

        # 1. Deduplicação contra todo o histórico (protege 100% os 95 registros marcados)
        dup = self.buscar_duplicata(id_vaga, titulo, empresa)
        if dup:
            # Se a vaga duplicada está ativa na fila, anota que também apareceu neste portal
            if dup.get("Status") in ("Aberta", "Coletada", "Analisada"):
                self._registrar_outra_fonte(
                    dup["ID_Vaga"], portal, dup.get("Portal") or "", dup.get("Outras_Fontes") or ""
                )
            return "DUPLICADA", None

        # 1b. Trava rígida de janela máxima (45 dias)
        data_pub = str(dados_vaga.get("Data_Publicacao") or "").strip()
        if data_pub and not data_dentro_da_janela(data_pub, max_dias=MAX_DIAS_VAGA):
            return "ANTIGA", None

        # 2. Classificador rigoroso PJ/Não-CLT + Anti-ruído + 100% Remoto + Score
        cls = classificar_vaga(
            titulo=titulo,
            descricao=dados_vaga.get("Descricao", ""),
            localizacao=dados_vaga.get("Localizacao", ""),
            portal=portal,
            badge_contrato=dados_vaga.get("Badge_Contrato", ""),
            badge_modalidade=dados_vaga.get("Badge_Modalidade", ""),
            exigir_remoto=exigir_remoto,
            empresa=empresa,
            url=id_vaga,
        )

        if not cls.aprovada:
            return cls.motivo_rejeicao or "RUIDO_AREA", None

        # 2b. Validação ao vivo na página de destino para portais agregadores / ATS que ocultam CLT,
        # Híbrido/Presencial, link 404 (ex.: Tessa/Remotar), data >45d ou idioma estrangeiro
        tipo_final = cls.tipo_contrato
        u_low = id_vaga.lower()
        precisa_validar_live = (
            portal in ("Remotar", "Nerdin", "Sólides", "GeekHunter", "Catho", "Guia de TI", "ATS Públicos")
            or any(dom in u_low for dom in ("gupy.io", ".inhire.app/", "solides.com.br", "recrut.ai", "recrutei.com.br", "nerdin.com.br"))
        )
        if precisa_validar_live:
            live = verificar_url_ao_vivo(id_vaga, max_dias=MAX_DIAS_VAGA, timeout=10)
            if live.estado == "CLT_EFETIVO":
                return "CLT_PURO", None
            if live.estado == "HIBRIDO_PRESENCIAL":
                return "MODALIDADE", None
            if live.estado == "EXTERIOR":
                return "EXTERIOR", None
            if live.estado == "IDIOMA":
                return "IDIOMA", None
            if live.estado == "ANTIGA":
                return "ANTIGA", None
            if live.estado == "QUEBRADA_OU_ENCERRADA":
                return "ENCERRADA", None
            if live.tipo_contrato_real and tipo_final == "Indefinido":
                tipo_final = live.tipo_contrato_real
            if live.data_publicacao_real and not data_pub:
                data_pub = live.data_publicacao_real

        # 3. Inserção segura
        url_norm = normalizar_url(id_vaga)
        chave_dedup = gerar_chave_dedup(titulo, empresa)

        try:
            cursor = self.conn.cursor()
            cursor.execute('''
                INSERT INTO vagas (
                    ID_Vaga, Titulo, Empresa, Localizacao, Descricao, Data_Coleta,
                    Score_IA, Analise_IA, Status,
                    Portal, Tipo_Contrato, Modalidade, Categoria,
                    Score_Aderencia, URL_Normalizada, Chave_Dedup, Outras_Fontes, Data_Publicacao
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                id_vaga,
                titulo,
                empresa,
                dados_vaga.get("Localizacao", cls.modalidade),
                dados_vaga.get("Descricao", ""),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                None,
                None,
                "Aberta",
                portal,
                tipo_final,
                cls.modalidade,
                cls.categoria,
                cls.score_aderencia,
                url_norm,
                chave_dedup,
                "",
                data_pub,
            ))
            self.conn.commit()
            return "SALVA", {
                "tipo_contrato": cls.tipo_contrato,
                "modalidade": cls.modalidade,
                "categoria": cls.categoria,
                "score": cls.score_aderencia,
            }
        except sqlite3.IntegrityError:
            return "DUPLICADA", None
        except Exception as e:
            logger.error("Erro ao salvar a vaga %s: %s", id_vaga, e)
            return "ERRO", None

    def salvar_vaga(self, dados_vaga: Dict[str, Any]) -> bool:
        """Compatibilidade com código legado."""
        res, _ = self.salvar_vaga_classificada(dados_vaga)
        return res == "SALVA"

    def limpar_vagas_invalidas(self) -> int:
        """
        Proteção de histórico: NUNCA remove vagas de Candidatado, Descartada ou Encerrada.
        Mantida como no-op seguro na inicialização do app para não causar surpresas.
        """
        return 0

    def salvar_relatorio_coleta(self, relatorio: Dict[str, Any]) -> None:
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "INSERT INTO relatorio_coleta (Data_Execucao, Resumo_JSON) VALUES (?, ?)",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), json.dumps(relatorio, ensure_ascii=False)),
            )
            # Mantém apenas os últimos 10 relatórios para o banco ficar leve
            cursor.execute(
                "DELETE FROM relatorio_coleta WHERE id NOT IN (SELECT id FROM relatorio_coleta ORDER BY id DESC LIMIT 10)"
            )
            self.conn.commit()
        except Exception as e:
            logger.error("Erro ao salvar relatório de coleta: %s", e)

    def obter_ultimo_relatorio(self) -> Optional[Dict[str, Any]]:
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT Data_Execucao, Resumo_JSON FROM relatorio_coleta ORDER BY id DESC LIMIT 1")
            row = cursor.fetchone()
            if not row:
                return None
            dados = json.loads(row["Resumo_JSON"])
            dados["data_execucao"] = row["Data_Execucao"]
            return dados
        except Exception:
            return None

    def verificar_vaga_ativa_url(self, url: str) -> Tuple[str, str]:
        """Delega para o validador profundo ao vivo (nunca marca 403/429/5xx/timeout como encerrada)."""
        live = verificar_url_ao_vivo(url, max_dias=MAX_DIAS_VAGA)
        if live.estado == "QUEBRADA_OU_ENCERRADA":
            return "ENCERRADA", live.motivo
        if live.estado == "NAO_VERIFICADO":
            return "NAO_VERIFICADO", live.motivo
        return "ATIVA", live.motivo

    def auditar_vagas_encerradas(self, max_dias: int = MAX_DIAS_VAGA, remover_invalidas: bool = True) -> Dict[str, int]:
        """
        Checkup completo e concorrente das vagas ATIVAS na fila ('Coletada', 'Aberta', 'Analisada'):
        1. Revalida data (máx 45 dias) e regras rígidas (zero Híbrido/Presencial/CLT).
        2. Testa ao vivo todas as URLs em paralelo (detectando 404/quebradas/encerradas,
           Efetivo/CLT oculto na Gupy/página real, Híbrido/Presencial real e > 45 dias).
        3. Ignora erros temporários (403/429/5xx/timeout) sem falso positivo.
        4. NUNCA toca em vagas de 'Candidatado', 'Descartada' ou 'Encerrada'.
        """
        stats = {
            "encerradas": 0,
            "removidas_clt": 0,
            "removidas_modalidade": 0,
            "removidas_antigas": 0,
            "removidas_quebradas": 0,
            "ativas": 0,
            "nao_verificadas": 0,
        }
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "SELECT ID_Vaga, Titulo, Empresa, Descricao, Localizacao, Portal, Tipo_Contrato, Data_Publicacao "
                "FROM vagas WHERE Status IN ('Coletada', 'Aberta', 'Analisada')"
            )
            vagas = [dict(r) for r in cursor.fetchall()]
            if not vagas:
                return stats

            # Passo 1: Filtro offline rápido (BairesDev, data > 45 dias, Híbrido/Presencial/Não informado, CLT puro)
            candidatas_live = []
            for v in vagas:
                url = v["ID_Vaga"]
                dpub = v.get("Data_Publicacao") or ""
                if dpub and not data_dentro_da_janela(dpub, max_dias=max_dias):
                    cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (url,))
                    stats["removidas_antigas"] += 1
                    continue

                cls = classificar_vaga(
                    titulo=v.get("Titulo") or "",
                    descricao=v.get("Descricao") or "",
                    localizacao=v.get("Localizacao") or "",
                    portal=v.get("Portal") or identificar_portal_por_url(url),
                    badge_contrato=v.get("Tipo_Contrato") if v.get("Tipo_Contrato") != "Indefinido" else "",
                    exigir_remoto=True,
                    empresa=v.get("Empresa") or "",
                    url=url,
                )
                if not cls.aprovada:
                    cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (url,))
                    if cls.motivo_rejeicao == "CLT_PURO":
                        stats["removidas_clt"] += 1
                    elif cls.motivo_rejeicao == "MODALIDADE":
                        stats["removidas_modalidade"] += 1
                    else:
                        stats["removidas_quebradas"] += 1
                    continue

                candidatas_live.append(v)

            self.conn.commit()

            # Passo 2: Validação ao vivo concorrente das URLs restantes
            urls = [v["ID_Vaga"] for v in candidatas_live]
            resultados = auditar_urls_em_lote(urls, max_dias=max_dias, max_workers=12)

            for v in candidatas_live:
                url = v["ID_Vaga"]
                res = resultados.get(url)
                if not res:
                    stats["nao_verificadas"] += 1
                    continue

                if res.estado == "QUEBRADA_OU_ENCERRADA":
                    if remover_invalidas:
                        cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (url,))
                        stats["removidas_quebradas"] += 1
                    else:
                        cursor.execute(
                            "UPDATE vagas SET Status = 'Encerrada', Analise_IA = ? WHERE ID_Vaga = ?",
                            (res.motivo, url),
                        )
                        stats["encerradas"] += 1
                elif res.estado == "CLT_EFETIVO":
                    cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (url,))
                    stats["removidas_clt"] += 1
                elif res.estado == "HIBRIDO_PRESENCIAL":
                    cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (url,))
                    stats["removidas_modalidade"] += 1
                elif res.estado in ("EXTERIOR", "IDIOMA"):
                    cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (url,))
                    stats["removidas_quebradas"] += 1
                elif res.estado == "ANTIGA":
                    cursor.execute("DELETE FROM vagas WHERE ID_Vaga = ?", (url,))
                    stats["removidas_antigas"] += 1
                elif res.estado == "ATIVA":
                    # Atualiza metadados reais descobertos (ex.: Data_Publicacao ou Tipo_Contrato real)
                    if res.tipo_contrato_real and (v.get("Tipo_Contrato") in (None, "", "Indefinido")):
                        cursor.execute(
                            "UPDATE vagas SET Tipo_Contrato = ? WHERE ID_Vaga = ?",
                            (res.tipo_contrato_real, url),
                        )
                    if res.data_publicacao_real and not v.get("Data_Publicacao"):
                        cursor.execute(
                            "UPDATE vagas SET Data_Publicacao = ? WHERE ID_Vaga = ?",
                            (res.data_publicacao_real, url),
                        )
                    stats["ativas"] += 1
                else:
                    stats["nao_verificadas"] += 1

            self.conn.commit()
            return stats
        except Exception as e:
            logger.error("Erro ao auditar vagas encerradas: %s", e)
            return stats

    def obter_vagas_sem_score(self) -> List[Dict[str, Any]]:
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM vagas WHERE Score_IA IS NULL OR Score_IA = ''")
            return [dict(linha) for linha in cursor.fetchall()]
        except Exception as e:
            logger.error("Erro ao buscar vagas sem score: %s", e)
            return []

    def atualizar_score(self, id_vaga: str, score: int, justificativa: str) -> bool:
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "UPDATE vagas SET Score_IA = ?, Analise_IA = ?, Status = ? WHERE ID_Vaga = ?",
                (score, justificativa, "Analisada", id_vaga),
            )
            self.conn.commit()
            return True
        except Exception as e:
            logger.error("Erro ao salvar o score para a vaga %s: %s", id_vaga, e)
            return False

    def obter_todas_vagas(self) -> List[Dict[str, Any]]:
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM vagas")
            return [dict(linha) for linha in cursor.fetchall()]
        except Exception as e:
            logger.error("Erro ao buscar todas as vagas: %s", e)
            return []

    def __del__(self):
        if self.conn:
            self.conn.close()
