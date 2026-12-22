"""
Scraper Sólides via API JSON oficial (`https://vagas.solides.com.br/api/vacancies`).
Paginado com `take=50` para máxima velocidade e cobertura.
"""

import logging
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class SolidesScraper(BaseScraper):
    portal_name = "Sólides"
    metodo_coleta = "API JSON Oficial"
    url_api = "https://vagas.solides.com.br/api/vacancies"

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        termos_solides = [
            "RPA", "UiPath", "Power Automate", "Automação Python",
            "Sustentação", "SRE", "Suporte", "Service Desk", "Help Desk",
            "NOC", "Windows Server",
        ]

        for termo in termos_solides:
            for page in range(1, min(max_paginas, 4) + 1):
                url = f"{self.url_api}?page={page}&take=25&jobsType=remoto&title={quote(termo)}"
                resp = self.request_safe(url)
                if not resp or resp.status_code != 200:
                    break

                try:
                    dados = resp.json()
                except Exception:
                    break

                itens = dados.get("data") or []
                if not itens:
                    break

                for item in itens:
                    try:
                        if item.get("isDisabled") or item.get("pcdOnly"):
                            continue

                        vid = item.get("id")
                        if not vid or vid in vistos:
                            continue
                        vistos.add(vid)

                        created_at = item.get("createdAt") or ""
                        if not self.dentro_da_janela(created_at, janela_dias):
                            continue

                        titulo = (item.get("title") or "").strip()
                        if not titulo:
                            continue

                        empresa = (item.get("companyName") or "Sólides").strip()
                        slug = item.get("slug") or "vaga"
                        link = f"https://vagas.solides.com.br/vaga/{vid}/{slug}"

                        contratos = [
                            c.get("name", "") for c in (item.get("recruitmentContractType") or []) if c.get("name")
                        ]
                        badge_contrato = ", ".join(contratos)

                        desc_raw = item.get("description") or ""
                        desc_limpa = BeautifulSoup(desc_raw, "html.parser").get_text(" ", strip=True)
                        modalidade_raw = item.get("jobType") or "remoto"

                        vagas.append(self.formatar_vaga(
                            id_vaga=link,
                            titulo=titulo,
                            empresa=empresa,
                            localizacao="Remoto - Brasil",
                            descricao=f"{titulo} | Contratos: {badge_contrato} | {desc_limpa}",
                            badge_contrato=badge_contrato,
                            badge_modalidade="Remoto" if "remoto" in modalidade_raw.lower() else modalidade_raw,
                            data_publicacao=created_at[:10],
                        ))
                    except Exception:
                        continue

                total_pages = dados.get("totalPages", 1)
                if page >= total_pages:
                    break
                self.pausa_educada(0.15, 0.35)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"API JSON oficial paginada ({len(vagas)} brutas)",
        )
