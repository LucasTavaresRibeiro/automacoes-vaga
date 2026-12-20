"""
Orquestrador Central do Job Hunter AI (Multi-Plataformas Modular).
- Executa cada portal em bloco try/except independente com timeout.
- Aplica deduplicação inteligente contra todas as abas (incluindo histórico protegido).
- Classifica cada vaga com o filtro rígido PJ/Não-CLT e calcula score de aderência.
- Gera e persiste relatório detalhado por portal no SQLite.
"""

import logging
import time
from typing import Any, Callable, Dict, List, Optional
from dotenv import load_dotenv

from config.keywords import (
    INCLUIR_VAGAS_INGLES_PADRAO,
    JANELA_DIAS_PADRAO,
    MAX_PAGINAS_PADRAO,
    QUERIES_PRINCIPAIS,
)
from database.db_manager import JobDatabase
from scrapers.registry import (
    SCRAPERS_ATIVOS,
    SCRAPERS_BLOQUEADOS_ESPERA,
    SCRAPERS_INTERNACIONAIS_OPCIONAIS,
)
import notificacao_email

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def orquestrar_sistema(
    callback_progresso: Optional[Callable[[str], None]] = None,
    queries: Optional[List[str]] = None,
    max_paginas: int = MAX_PAGINAS_PADRAO,
    janela_dias: int = JANELA_DIAS_PADRAO,
    incluir_vagas_ingles: bool = INCLUIR_VAGAS_INGLES_PADRAO,
    incluir_bloqueados: bool = False,
    portais_filtro: Optional[List[str]] = None,
    auditar_encerradas: bool = True,
    db_path: str = "banco_vagas.db",
) -> Dict[str, Any]:
    def reportar(msg: str) -> None:
        logger.info(msg)
        if callback_progresso:
            callback_progresso(msg)

    inicio = time.time()
    reportar("🚀 Iniciando Job Hunter AI (Coleta Multi-Plataformas PJ & Remoto)...")

    db = JobDatabase(db_path=db_path)
    db.inicializar_banco()

    # Limita janela máxima a 45 dias (conforme regra rígida)
    janela_dias = min(janela_dias, 45)

    # 1. Auditoria segura de vagas encerradas (somente fila ativa; nunca altera histórico)
    stats_enc = {"encerradas": 0, "ativas": 0, "nao_verificadas": 0}
    if auditar_encerradas:
        reportar("🔎 Auditando vagas ativas (links, CLT/Efetivo, Híbrido/Presencial e limite de 45 dias)...")
        stats_enc = db.auditar_vagas_encerradas(max_dias=45, remover_invalidas=True)
        if stats_enc.get("encerradas", 0) > 0:
            reportar(f"🚫 {stats_enc['encerradas']} vaga(s) marcada(s) como Encerrada.")

    # 2. Seleção dos scrapers
    lista_classes = list(SCRAPERS_ATIVOS)
    if incluir_vagas_ingles:
        lista_classes.extend(SCRAPERS_INTERNACIONAIS_OPCIONAIS)
    if incluir_bloqueados:
        lista_classes.extend(SCRAPERS_BLOQUEADOS_ESPERA)
    if portais_filtro:
        filtro_set = set(portais_filtro)
        lista_classes = [cls for cls in lista_classes if cls.portal_name in filtro_set]

    termos = queries or QUERIES_PRINCIPAIS
    total_portais = len(lista_classes)

    relatorio_portais: List[Dict[str, Any]] = []
    totais = {
        "novas": 0,
        "brutas": 0,
        "clt_puro": 0,
        "ruido": 0,
        "duplicadas": 0,
        "encerradas": stats_enc["encerradas"],
        "nao_verificadas": stats_enc["nao_verificadas"],
    }

    # 3. Execução isolada de cada portal
    for idx, scraper_cls in enumerate(lista_classes, start=1):
        portal_nome = scraper_cls.portal_name
        reportar(f"🌐 [{idx}/{total_portais}] Coletando em {portal_nome}...")

        entrada_relatorio = {
            "portal": portal_nome,
            "metodo": scraper_cls.metodo_coleta,
            "status": "OK",
            "brutas": 0,
            "descartadas_clt": 0,
            "descartadas_ruido": 0,
            "ignoradas_dup": 0,
            "novas": 0,
            "observacao": "",
        }

        scraper = None
        try:
            scraper = scraper_cls()
            resultado = scraper.coletar(
                queries=termos,
                max_paginas=max_paginas,
                janela_dias=janela_dias,
            )
            entrada_relatorio["status"] = resultado.status
            entrada_relatorio["observacao"] = resultado.observacao
            entrada_relatorio["brutas"] = len(resultado.vagas)
            totais["brutas"] += len(resultado.vagas)

            for vaga in resultado.vagas:
                status_save, _ = db.salvar_vaga_classificada(vaga, exigir_remoto=True)
                if status_save == "SALVA":
                    entrada_relatorio["novas"] += 1
                    totais["novas"] += 1
                elif status_save == "CLT_PURO":
                    entrada_relatorio["descartadas_clt"] += 1
                    totais["clt_puro"] += 1
                elif status_save == "DUPLICADA":
                    entrada_relatorio["ignoradas_dup"] += 1
                    totais["duplicadas"] += 1
                else:
                    # RUIDO_AREA, MODALIDADE, EXTERIOR, ENCERRADA
                    entrada_relatorio["descartadas_ruido"] += 1
                    totais["ruido"] += 1

            reportar(
                f"✅ {portal_nome}: {entrada_relatorio['brutas']} brutas → "
                f"+{entrada_relatorio['novas']} novas | "
                f"{entrada_relatorio['descartadas_clt']} CLT | "
                f"{entrada_relatorio['ignoradas_dup']} dup/hist."
            )
        except Exception as e:
            logger.error("Erro isolado no portal %s: %s", portal_nome, e)
            entrada_relatorio["status"] = "Erro"
            entrada_relatorio["observacao"] = f"Exceção: {type(e).__name__}: {str(e)[:120]}"
        finally:
            if scraper:
                scraper.fechar()

        relatorio_portais.append(entrada_relatorio)

    duracao = round(time.time() - inicio, 1)
    relatorio_completo = {
        "duracao_segundos": duracao,
        "janela_dias": janela_dias,
        "max_paginas": max_paginas,
        "totais": totais,
        "portais": relatorio_portais,
    }
    db.salvar_relatorio_coleta(relatorio_completo)

    reportar(
        f"🏁 Coleta finalizada em {duracao}s! "
        f"+{totais['novas']} novas vagas na fila | "
        f"{totais['clt_puro']} CLT bloqueadas | "
        f"{totais['duplicadas']} duplicadas/histórico."
    )

    try:
        notificacao_email.enviar_relatorio_email()
    except Exception as e:
        logger.warning("Envio de e-mail ignorado: %s", e)

    return {
        "novas": totais["novas"],
        "encerradas": totais["encerradas"],
        "clt_puro": totais["clt_puro"],
        "brutas": totais["brutas"],
        "duplicadas": totais["duplicadas"],
        "relatorio": relatorio_completo,
    }


if __name__ == "__main__":
    orquestrar_sistema()
