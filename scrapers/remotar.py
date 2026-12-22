"""
Scraper Remotar via API JSON oficial (`https://api.remotar.com.br/jobs`).
Catálogo brasileiro de vagas 100% remotas (~1.800+ vagas ativas, 50 por página).
"""

import logging
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class RemotarScraper(BaseScraper):
    portal_name = "Remotar"
    metodo_coleta = "API JSON Oficial (100% Remoto)"
    url_api = "https://api.remotar.com.br/jobs"

    def _processar_itens(self, itens: list, vistos: set, janela_dias: int) -> list:
        vagas = []
        for item in itens:
            try:
                if item.get("expired") or not item.get("active", True):
                    continue
                jid = item.get("id")
                if not jid or jid in vistos:
                    continue
                vistos.add(jid)

                created_at = item.get("createdAt") or ""
                if not self.dentro_da_janela(created_at, janela_dias):
                    continue

                titulo = (item.get("title") or "").strip()
                if not titulo:
                    continue

                comp = item.get("company") or {}
                empresa = (
                    item.get("companyDisplayName")
                    or comp.get("name")
                    or "Remotar"
                ).strip()

                ext_link = (item.get("externalLink") or "").strip()
                url = ext_link if ext_link.startswith("http") else f"https://remotar.com.br/job/{jid}"

                desc_html = f"{item.get('subtitle') or ''} {item.get('description') or ''} {item.get('moreInfos') or ''}"
                desc_limpa = BeautifulSoup(desc_html, "html.parser").get_text(" ", strip=True)

                tags = [t.get("name", "") for t in (item.get("jobTags") or []) if isinstance(t, dict)]
                cats = [c.get("name", "") for c in (item.get("jobCategories") or []) if isinstance(c, dict)]
                extras = " ".join(tags + cats)

                vagas.append(self.formatar_vaga(
                    id_vaga=url,
                    titulo=titulo,
                    empresa=empresa,
                    localizacao="Remoto - Brasil",
                    descricao=f"{titulo} | {extras} | {desc_limpa}",
                    badge_modalidade="Remoto",
                    data_publicacao=created_at[:10],
                ))
            except Exception:
                continue
        return vagas

    def coletar(self, queries: List[str], max_paginas: int = 6, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        # 1. Varre as páginas mais recentes do catálogo completo (50 vagas/pág)
        for page in range(1, max(max_paginas, 6) + 1):
            url = f"{self.url_api}?page={page}"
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
            vagas.extend(self._processar_itens(itens, vistos, janela_dias))
            # Se a última vaga da página já saiu da janela temporal, para de paginar
            ultimo_created = itens[-1].get("createdAt")
            if ultimo_created and not self.dentro_da_janela(ultimo_created, janela_dias):
                break
            self.pausa_educada(0.2, 0.45)

        # 2. Buscas específicas na API Remotar por termos estratégicos
        for termo in [
            "RPA", "UiPath", "Power Automate", "Automação Python",
            "Sustentação", "SRE", "Suporte", "Service Desk", "Help Desk",
            "NOC", "Windows Server",
        ]:
            url = f"{self.url_api}?search={quote(termo)}&page=1"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                continue
            try:
                itens = resp.json().get("data") or []
                vagas.extend(self._processar_itens(itens, vistos, janela_dias))
            except Exception:
                continue
            self.pausa_educada(0.15, 0.35)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"API JSON oficial 100% remoto ({len(vagas)} brutas)",
        )
