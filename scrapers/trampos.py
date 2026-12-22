"""
Scraper Trampos.co via API JSON oficial (`https://trampos.co/api/v2/opportunities`).
Forte em tecnologia, digital, PJ e projetos freelancer.
"""

import logging
from typing import List
from urllib.parse import quote

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class TramposScraper(BaseScraper):
    portal_name = "Trampos.co"
    metodo_coleta = "API JSON v2"
    url_api = "https://trampos.co/api/v2/opportunities"

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        # Busca páginas de TI e freelancer/PJ
        rotas = [
            f"{self.url_api}?ct[]=ti",
            f"{self.url_api}?tp[]=freelance",
            f"{self.url_api}?tr=rpa",
            f"{self.url_api}?tr=uipath",
            f"{self.url_api}?tr=sustentacao",
            f"{self.url_api}?tr=sre",
            f"{self.url_api}?tr=suporte",
            f"{self.url_api}?tr=service-desk",
        ]

        for base_url in rotas:
            for page in range(1, min(max_paginas, 3) + 1):
                url = f"{base_url}&page={page}"
                resp = self.request_safe(url)
                if not resp or resp.status_code != 200:
                    break
                try:
                    dados = resp.json()
                except Exception:
                    break
                opps = dados.get("opportunities") or []
                if not opps:
                    break

                for opp in opps:
                    oid = opp.get("id")
                    if not oid or oid in vistos:
                        continue
                    vistos.add(oid)

                    pub_at = opp.get("published_at") or ""
                    if not self.dentro_da_janela(pub_at, janela_dias):
                        continue

                    titulo = (opp.get("name") or "").strip()
                    if not titulo:
                        continue

                    comp = opp.get("company") or {}
                    empresa = (comp.get("name") if isinstance(comp, dict) else "") or "Trampos.co"
                    tipo_nome = opp.get("type_name") or ""
                    city = opp.get("city") or ""
                    state = opp.get("state") or ""
                    hybrid = opp.get("hybrid")
                    badges = " ".join(str(b) for b in (opp.get("badges") or []))

                    link = f"https://trampos.co/oportunidades/{oid}"
                    loc = f"{city} - {state}".strip(" -") or "Brasil"

                    badge_mod = "Híbrido" if hybrid else (
                        "Remoto" if "remoto" in f"{loc} {titulo} {badges}".lower() else ""
                    )
                    badge_contrato = "Freelancer" if "freela" in tipo_nome.lower() else ""

                    vagas.append(self.formatar_vaga(
                        id_vaga=link,
                        titulo=titulo,
                        empresa=empresa,
                        localizacao=loc,
                        descricao=f"{titulo} | Tipo: {tipo_nome} | Categoria: {opp.get('category_name', '')} | {loc} | {badges}",
                        badge_contrato=badge_contrato,
                        badge_modalidade=badge_mod,
                        data_publicacao=pub_at[:10],
                    ))

                self.pausa_educada(0.2, 0.5)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"API JSON v2 ({len(vagas)} brutas)",
        )
