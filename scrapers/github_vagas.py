"""
Scraper GitHub Issues (API oficial) nos repositórios brasileiros de vagas de TI:
`backend-br/vagas` e repositórios irmãos listados no README oficial.
Filtra issues abertas recentes priorizando labels PJ / Remoto / Freelancer.
"""

import logging
import os
import re
from typing import List

from scrapers.base import BaseScraper, ScraperResult

logger = logging.getLogger(__name__)

# Repositórios brasileiros oficiais linkados no README de backend-br/vagas
GITHUB_VAGAS_REPOS: List[str] = [
    "backend-br/vagas",
    "pydevbr/vagas",
    "dotnetdevbr/vagas",
    "nodejsdevbr/vagas",
    "phpdevbr/vagas",
    "chatbotbr/vagas",
    "qa-brasil/vagas",
    "CangaceirosDevels/vagas_de_emprego",
    "rafaelsilva81/githubvagasbrasil",
    "frontendbr/vagas",
]


class GitHubVagasScraper(BaseScraper):
    portal_name = "GitHub Vagas"
    metodo_coleta = "GitHub REST API (Issues)"

    def coletar(self, queries: List[str], max_paginas: int = 2, janela_dias: int = 30) -> ScraperResult:
        vagas = []
        vistos = set()
        rate_limited = False

        headers = {"Accept": "application/vnd.github+json"}
        gh_token = os.getenv("GITHUB_TOKEN")
        if gh_token:
            headers["Authorization"] = f"Bearer {gh_token}"

        for repo in GITHUB_VAGAS_REPOS:
            url = f"https://api.github.com/repos/{repo}/issues?state=open&sort=created&direction=desc&per_page=30"
            resp = self.request_safe(url, headers=headers, retries=1, timeout=12)
            if not resp:
                continue
            if resp.status_code in (403, 429):
                rate_limited = True
                break
            if resp.status_code != 200:
                continue

            try:
                issues = resp.json()
                if not isinstance(issues, list):
                    continue
            except Exception:
                continue

            for issue in issues:
                try:
                    # Ignora Pull Requests
                    if "pull_request" in issue:
                        continue
                    html_url = (issue.get("html_url") or "").strip()
                    if not html_url or html_url in vistos:
                        continue

                    created_at = issue.get("created_at") or ""
                    if not self.dentro_da_janela(created_at, janela_dias):
                        continue

                    vistos.add(html_url)
                    titulo = (issue.get("title") or "").strip()
                    body = (issue.get("body") or "")[:3000]
                    labels = [lb.get("name", "") for lb in (issue.get("labels") or []) if isinstance(lb, dict)]
                    labels_str = ", ".join(labels)

                    # Extrai empresa do padrão comum "[Remoto] Cargo @ Empresa" ou "na Empresa"
                    empresa = f"GitHub ({repo.split('/')[0]})"
                    m_emp = re.search(r"(?:@|\bna\s+|\bno\s+)([A-Za-z0-9À-ÿ&.\- ]{2,40})$", titulo)
                    if m_emp:
                        empresa = m_emp.group(1).strip()

                    badge_contrato = ""
                    lb_low = labels_str.lower()
                    if "pj" in lb_low and "clt" in lb_low:
                        badge_contrato = "CLT ou PJ"
                    elif "pj" in lb_low:
                        badge_contrato = "PJ"
                    elif "freela" in lb_low:
                        badge_contrato = "Freelancer"
                    elif "clt" in lb_low:
                        badge_contrato = "CLT"

                    badge_mod = ""
                    if "remoto" in lb_low or "home office" in lb_low or "remoto" in titulo.lower():
                        badge_mod = "Remoto"
                    elif "híbrido" in lb_low or "hibrido" in lb_low:
                        badge_mod = "Híbrido"
                    elif "presencial" in lb_low:
                        badge_mod = "Presencial"

                    vagas.append(self.formatar_vaga(
                        id_vaga=html_url,
                        titulo=titulo,
                        empresa=empresa,
                        localizacao=badge_mod or "Brasil",
                        descricao=f"{titulo} | Repo: {repo} | Labels: {labels_str} | {body}",
                        badge_contrato=badge_contrato,
                        badge_modalidade=badge_mod,
                        data_publicacao=created_at[:10],
                    ))
                except Exception:
                    continue

            self.pausa_educada(0.15, 0.35)

        status = "Parcial" if (rate_limited and vagas) else ("Bloqueado" if rate_limited else "OK")
        return ScraperResult(
            portal=self.portal_name,
            status=status,
            vagas=vagas,
            observacao=f"GitHub Issues API ({len(GITHUB_VAGAS_REPOS)} repos BR, {len(vagas)} brutas)",
        )
