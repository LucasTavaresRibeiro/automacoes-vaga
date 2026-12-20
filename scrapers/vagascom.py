"""
Scraper Vagas.com.br (HTTP puro com detecção limpa de Cloudflare 403).
"""

import logging
import re
from typing import List
from bs4 import BeautifulSoup

from core.deduplicator import remover_acentos
from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class VagasComScraper(BaseScraper):
    portal_name = "Vagas.com"
    metodo_coleta = "HTML HTTP"
    url_base = "https://www.vagas.com.br/vagas-de-"

    def coletar(self, queries: List[str], max_paginas: int = 3, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        for termo in queries[:8]:
            slug = re.sub(r"[^a-z0-9]+", "-", remover_acentos(termo).lower()).strip("-")
            url = f"{self.url_base}{slug}?m%5B%5D=100%25+Home+Office"
            resp = self.request_safe(url, retries=1)
            if not resp or resp.status_code in (403, 429) or "just a moment" in (resp.text or "").lower():
                return ScraperResult(
                    portal=self.portal_name,
                    status="Bloqueado",
                    vagas=vagas,
                    observacao=f"Bloqueio Cloudflare/anti-bot (HTTP {resp.status_code if resp else 'timeout'}) no acesso HTTP direto",
                )
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            cartoes = soup.find_all("li", class_=re.compile(r"vaga"))
            for cartao in cartoes:
                link_el = cartao.select_one("a.link-detalhes-vaga, a[href*='/vagas/v']")
                if not link_el:
                    continue
                href = link_el.get("href", "")
                full_url = f"https://www.vagas.com.br{href}" if href.startswith("/") else href
                if not full_url or full_url in vistos:
                    continue
                vistos.add(full_url)

                titulo = (link_el.get("title") or link_el.get_text(" ", strip=True)).strip()
                emp_el = cartao.select_one(".emprVaga, .empresa")
                empresa = emp_el.get_text(strip=True) if emp_el else "Vagas.com.br"
                texto = cartao.get_text(" ", strip=True)
                vagas.append(self.formatar_vaga(
                    id_vaga=full_url,
                    titulo=titulo,
                    empresa=empresa,
                    localizacao="Remoto - Brasil",
                    descricao=texto,
                    badge_modalidade="Remoto",
                ))
            self.pausa_educada(0.3, 0.6)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML HTTP ({len(vagas)} brutas)",
        )
