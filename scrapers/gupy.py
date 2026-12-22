"""
Scraper Gupy 100% HTTP/JSON via Next.js SSR (__NEXT_DATA__).
Busca diretamente os tipos não-CLT (PJ, Freelancer, Temporário, Terceirizado) em modo Remoto
para maximizar volume PJ sem desperdiçar páginas com vagas CLT efetivas.
"""

import json
import logging
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class GupyScraper(BaseScraper):
    portal_name = "Gupy"
    metodo_coleta = "HTTP SSR (__NEXT_DATA__)"

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        erros = 0

        # Filtro de tipos não-CLT nativo da Gupy (PJ, Freelancer, Temporário, Terceirizado)
        tipos_nao_clt = (
            "&type[]=vacancy_type_legal_entity"
            "&type[]=vacancy_type_freelancer"
            "&type[]=vacancy_type_temporary"
            "&type[]=vacancy_type_outsource"
        )

        termos_gupy = [
            "RPA", "UiPath", "Power Automate", "Automação Python",
            "Sustentação", "SRE", "Suporte", "Service Desk", "Help Desk",
            "NOC", "Windows Server",
        ]

        for termo in termos_gupy:
            termo_enc = quote(termo)
            # 1) Busca filtrada direto para tipos não-CLT + Remoto
            for page in range(1, min(max_paginas, 4) + 1):
                url = (
                    f"https://portal.gupy.io/job-search/"
                    f"term={termo_enc}&workplaceTypes[]=remote{tipos_nao_clt}&page={page}"
                )
                resp = self.request_safe(url)
                if not resp or resp.status_code != 200:
                    erros += 1
                    break

                try:
                    soup = BeautifulSoup(resp.text, "html.parser")
                    script_nd = soup.find("script", id="__NEXT_DATA__")
                    if not script_nd or not script_nd.string:
                        break
                    data = json.loads(script_nd.string)
                    job_list = data.get("props", {}).get("pageProps", {}).get("initialJobList", {})
                    itens = job_list.get("data") or []
                    if not itens:
                        break

                    for item in itens:
                        job_url = (item.get("jobUrl") or "").strip()
                        if not job_url or job_url in vistos:
                            continue
                        vistos.add(job_url)

                        pub_date = item.get("publishedDate") or ""
                        if not self.dentro_da_janela(pub_date, janela_dias):
                            continue

                        titulo = (item.get("name") or "").strip()
                        empresa = (item.get("careerPageName") or "Gupy").strip()
                        tipo_oficial = (item.get("type") or "").strip()
                        workplace = (item.get("workplaceType") or "remote").strip()
                        desc = (item.get("description") or "").strip()
                        cidade = item.get("city") or ""
                        estado = item.get("state") or ""
                        loc = f"{cidade} - {estado}".strip(" -") or "Remoto - Brasil"

                        if item.get("disabilities") is True and "exclusiv" in titulo.lower():
                            continue

                        badge_mod = "Remoto" if workplace == "remote" else workplace
                        vagas.append(self.formatar_vaga(
                            id_vaga=job_url,
                            titulo=titulo,
                            empresa=empresa,
                            localizacao=f"Remoto ({loc})" if workplace == "remote" else loc,
                            descricao=f"{titulo} | Tipo: {tipo_oficial} | {desc}",
                            badge_contrato=tipo_oficial,
                            badge_modalidade=badge_mod,
                            data_publicacao=pub_date[:10],
                        ))

                    pag = job_list.get("pagination") or {}
                    total = pag.get("total", 0)
                    offset = pag.get("offset", 0)
                    limit = pag.get("limit", 12)
                    if offset + limit >= total:
                        break
                except Exception as e:
                    logger.warning("[Gupy] Erro parsing '%s' p.%d: %s", termo, page, e)
                    erros += 1
                    break

                self.pausa_educada(0.15, 0.35)

        status = "OK" if vagas or erros == 0 else ("Parcial" if vagas else "Erro")
        return ScraperResult(
            portal=self.portal_name,
            status=status,
            vagas=vagas,
            observacao=f"HTTP SSR filtrado PJ/Temp/Freela ({len(vagas)} brutas)",
        )
