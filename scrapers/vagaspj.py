"""
Scraper VagasPJ via API JSON oficial (`/buscar-vagas/kelly/chat`) com sessão CSRF.
Foco nativo em vagas PJ remotas no Brasil.
"""

import logging
import re
from typing import List

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class VagasPJScraper(BaseScraper):
    portal_name = "VagasPJ"
    metodo_coleta = "API JSON (Kelly Chat)"
    url_base = "https://www.vagaspj.com.br/buscar-vagas"
    url_api = "https://www.vagaspj.com.br/buscar-vagas/kelly/chat"

    def _obter_csrf(self) -> str:
        resp = self.request_safe(self.url_base)
        if not resp or resp.status_code != 200:
            return ""
        match = re.search(r'csrf:\s*"([^"]+)"', resp.text)
        return match.group(1) if match else ""

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        csrf = self._obter_csrf()
        if not csrf:
            return ScraperResult(
                portal=self.portal_name,
                status="Erro",
                vagas=[],
                observacao="Não foi possível obter CSRF token inicial",
            )

        vagas = []
        vistos = set()
        headers = {
            "X-CSRF-TOKEN": csrf,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
            "Referer": self.url_base,
        }

        termos_vpj = [
            "RPA", "UiPath", "Power Automate", "Automação Python",
            "Sustentação", "SRE", "Suporte", "Service Desk", "Help Desk",
            "NOC", "Windows Server",
        ]

        for termo in termos_vpj:
            payload = {
                "message": f"Quero vagas de {termo} remoto",
                "channel": "vagas",
                "filtros": {"cargo": termo, "tipo": "Remoto", "nivel": "Todas"},
                "start_new": True,
            }
            resp = self.request_safe(self.url_api, method="POST", json=payload, headers=headers, timeout=20)
            if not resp or resp.status_code != 200:
                continue

            try:
                dados = resp.json()
            except Exception:
                continue

            for card in dados.get("vagas_cards") or []:
                try:
                    url = (card.get("url") or "").strip()
                    if url.startswith("/"):
                        url = f"https://www.vagaspj.com.br{url}"
                    elif not url and card.get("id"):
                        url = f"https://www.vagaspj.com.br/vaga-externa/{card.get('id')}/"
                    if not url or url in vistos:
                        continue
                    vistos.add(url)

                    tipo = (card.get("tipo") or "").strip()
                    titulo = (card.get("nome") or "").strip()
                    if not titulo:
                        continue
                    empresa = (card.get("empresa") or "VagasPJ").strip()
                    resumo = (card.get("resumo") or "").strip()
                    salario = (card.get("salario") or "").strip()
                    nivel = (card.get("nivel") or "").strip()

                    vagas.append(self.formatar_vaga(
                        id_vaga=url,
                        titulo=titulo,
                        empresa=empresa,
                        localizacao=card.get("local") or tipo or "Remoto - Brasil",
                        descricao=f"{titulo} | PJ | Modelo: {tipo} | Nível: {nivel} | Salário: {salario} | {resumo}",
                        badge_contrato="PJ",
                        badge_modalidade=tipo or "Remoto",
                    ))
                except Exception:
                    continue

            self.pausa_educada(0.2, 0.45)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"API JSON Kelly ({len(vagas)} brutas)",
        )
