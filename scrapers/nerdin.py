"""
Scraper Nerdin (`https://www.nerdin.com.br`).
Portal brasileiro 100% focado em vagas de TI com grande volume de Remoto, PJ e Infraestrutura.
"""

import logging
import re
from typing import List
from urllib.parse import quote
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)


class NerdinScraper(BaseScraper):
    portal_name = "Nerdin"
    metodo_coleta = "HTML Paginado"
    url_base = "https://www.nerdin.com.br"

    def _parse_listagem(self, html: str, vistos: set) -> list:
        soup = BeautifulSoup(html, "html.parser")
        vagas = []
        links = soup.find_all("a", href=re.compile(r"vaga_emprego/vaga-.*\.php"))

        for a in links:
            try:
                href = a.get("href", "").strip()
                url = href if href.startswith("http") else f"{self.url_base}/{href.lstrip('/')}"
                if url in vistos:
                    continue
                vistos.add(url)

                # Sobe na árvore DOM até encontrar o container completo do card da vaga
                card = a
                for _ in range(5):
                    if card.parent and len(card.parent.get_text(" ", strip=True)) < 1200:
                        card = card.parent
                        if any(k in card.get_text(" ", strip=True).lower() for k in ["home office", "remoto", "presencial", "híbrido", "pj", "clt"]):
                            break
                    else:
                        break

                texto_card = card.get_text(" | ", strip=True)
                titulo_el = card.find(["h2", "h3", "h4", "strong"])
                titulo = titulo_el.get_text(" ", strip=True) if titulo_el else ""
                if not titulo or len(titulo) < 4 or "quero essa vaga" in titulo.lower():
                    # Extrai do slug da URL (ex.: vaga-analista-de-suporte-101515.php)
                    slug = href.split("/")[-1].replace(".php", "")
                    slug = re.sub(r"^vaga-", "", slug)
                    slug = re.sub(r"-\d+$", "", slug)
                    titulo = slug.replace("-", " ").title()

                badge_contrato = ""
                if re.search(r"\bpj\b", texto_card, re.IGNORECASE) and re.search(r"\bclt\b", texto_card, re.IGNORECASE):
                    badge_contrato = "CLT ou PJ"
                elif re.search(r"\bpj\b", texto_card, re.IGNORECASE):
                    badge_contrato = "PJ"
                elif re.search(r"\bfreelancer\b", texto_card, re.IGNORECASE):
                    badge_contrato = "Freelancer"
                elif re.search(r"\bclt\b", texto_card, re.IGNORECASE):
                    badge_contrato = "CLT"

                badge_mod = ""
                if re.search(r"home\s*office|remot[oa]", texto_card, re.IGNORECASE):
                    badge_mod = "Remoto"
                elif re.search(r"h[ií]brid[oa]", texto_card, re.IGNORECASE):
                    badge_mod = "Híbrido"
                elif re.search(r"presencial", texto_card, re.IGNORECASE):
                    badge_mod = "Presencial"

                # Extrai nome da empresa se houver
                linhas = [l.strip() for l in texto_card.split("|") if l.strip() and len(l.strip()) > 2]
                empresa = "Nerdin"
                for l in linhas:
                    ll = l.lower()
                    if ll != titulo.lower() and not any(
                        x in ll for x in [
                            "quero essa vaga", "home office", "remoto", "clt", "pj",
                            "publicada", "r$", "salário", "salario", "combinar", "presencial", "híbrido", "hibrido"
                        ]
                    ):
                        empresa = l[:60]
                        break

                vagas.append(self.formatar_vaga(
                    id_vaga=url,
                    titulo=titulo,
                    empresa=empresa,
                    localizacao=badge_mod or "Remoto - Brasil",
                    descricao=texto_card,
                    badge_contrato=badge_contrato,
                    badge_modalidade=badge_mod,
                ))
            except Exception:
                continue
        return vagas

    def coletar(self, queries: List[str], max_paginas: int = 5, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()

        # 1. Páginas dedicadas de Home Office e Infraestrutura de TI
        rotas = [
            f"{self.url_base}/vagas-home-office.php",
            f"{self.url_base}/vagas-infraestrutura-ti.php",
            f"{self.url_base}/vagas-desenvolvedor-sistemas.php",
        ]
        for rota in rotas:
            for page in range(1, min(max_paginas, 4) + 1):
                url = f"{rota}?pagina={page}" if page > 1 else rota
                resp = self.request_safe(url)
                if not resp or resp.status_code != 200:
                    break
                novas = self._parse_listagem(resp.text, vistos)
                if not novas:
                    break
                vagas.extend(novas)
                self.pausa_educada(0.25, 0.6)

        # 2. Buscas por palavra-chave
        for termo in [
            "RPA", "UiPath", "Power Automate", "Automacao Python",
            "Sustentacao", "SRE", "Suporte", "Service Desk", "Help Desk", "NOC",
        ]:
            url = f"{self.url_base}/vagas.php?CodigoCargo=0&CodigoCidade=0&PalavraChave={quote(termo)}"
            resp = self.request_safe(url)
            if not resp or resp.status_code != 200:
                continue
            vagas.extend(self._parse_listagem(resp.text, vistos))
            self.pausa_educada(0.2, 0.5)

        return ScraperResult(
            portal=self.portal_name,
            status="OK",
            vagas=vagas,
            observacao=f"HTML TI/Home Office ({len(vagas)} brutas)",
        )
