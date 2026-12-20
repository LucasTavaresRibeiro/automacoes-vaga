"""
Registro central de todos os scrapers modulares do Job Hunter AI.
Ordem de execução: prioriza APIs JSON rápidas e portais de nicho PJ/TI/Remoto.
"""

from typing import List, Type
from scrapers.base import BaseScraper
from scrapers.vagaspj import VagasPJScraper
from scrapers.solides import SolidesScraper
from scrapers.gupy import GupyScraper
from scrapers.remotar import RemotarScraper
from scrapers.apinfo import APInfoScraper
from scrapers.programathor import ProgramaThorScraper
from scrapers.nerdin import NerdinScraper
from scrapers.geekhunter import GeekHunterScraper
from scrapers.trampos import TramposScraper
from scrapers.linkedin import LinkedInScraper
from scrapers.infojobs import InfoJobsScraper
from scrapers.catho import CathoScraper
from scrapers.freelas99 import Freelas99Scraper
from scrapers.workana import WorkanaScraper
from scrapers.ats_publicos import ATSPublicosScraper
from scrapers.vagascom import VagasComScraper
from scrapers.indeed import IndeedScraper
from scrapers.jooble import JoobleScraper

# Portais ativos na coleta padrão (ordenados por estabilidade e aderência PJ/Remoto)
SCRAPERS_ATIVOS: List[Type[BaseScraper]] = [
    # Originais otimizados (HTTP/JSON puro)
    VagasPJScraper,
    SolidesScraper,
    GupyScraper,
    LinkedInScraper,
    # Prioridade 1 — TI / PJ / Remoto BR
    RemotarScraper,
    APInfoScraper,
    ProgramaThorScraper,
    NerdinScraper,
    GeekHunterScraper,
    TramposScraper,
    # Prioridade 2 — Alto Volume BR
    InfoJobsScraper,
    CathoScraper,
    # Prioridade 3 — Freelancer / Projetos
    Freelas99Scraper,
    WorkanaScraper,
    # Prioridade 4 — ATS Públicos (Greenhouse / Lever)
    ATSPublicosScraper,
]

# Portais em monitoramento/espera por bloqueio anti-bot (Cloudflare 403),
# mantidos isolados caso queira habilitar/testar novamente no futuro
SCRAPERS_BLOQUEADOS_ESPERA: List[Type[BaseScraper]] = [
    VagasComScraper,
    IndeedScraper,
    JoobleScraper,
]

TODOS_PORTAIS_NOMES: List[str] = [
    cls.portal_name for cls in SCRAPERS_ATIVOS
]
